#!/usr/bin/env python3
"""Ask one question to several models and watch each answer stream live, with speed + RAM.

  make compare Q="What does error E04 mean?"                       # all installed chat models, from your docs
  make compare Q="..." COMPARE_MODELS="qwen3:1.7b qwen3.5:0.8b"    # chosen models
  make compare Q="Tell me a joke" DOCS=0                           # plain chat, no documents
Models run one after another (the previous one is unloaded) so speed and RAM are measured fairly.
"""
import argparse, json, os, subprocess, sys, time, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pi-server"))
import rag  # noqa: E402

B, DIM, GREEN, CYAN, END = "\033[1m", "\033[2m", "\033[32m", "\033[36m", "\033[0m"


def api(path, body=None):
    req = urllib.request.Request(rag.OLLAMA + path, json.dumps(body).encode() if body is not None else None,
                                 {"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=900)


def chat_models():
    with api("/api/tags") as r:
        models = [m for m in json.load(r)["models"] if "embed" not in m["name"]]
    return [m["name"] for m in sorted(models, key=lambda m: m["size"])]


def unload_except(keep):
    with api("/api/ps") as r:
        for m in json.load(r)["models"]:
            if m["name"] not in keep:
                api("/api/generate", {"model": m["name"], "keep_alive": 0}).close()


def runner_ram_mb():
    out = subprocess.run(["ps", "-C", "llama-server", "-o", "rss="], capture_output=True, text=True).stdout.split()
    return sum(int(x) for x in out) // 1024


def stream(model, messages, options):
    body = {"model": model, "stream": True, "think": False, "messages": messages, "options": options,
            "keep_alive": "2m"}
    try:
        return api("/api/chat", body)
    except urllib.error.HTTPError as e:
        if "think" in e.read().decode(errors="ignore").lower():
            body.pop("think")
            return api("/api/chat", body)
        raise


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("question")
    ap.add_argument("-m", "--models", default=os.environ.get("COMPARE_MODELS", ""))
    ap.add_argument("--no-docs", action="store_true", default=os.environ.get("DOCS", "1") == "0")
    a = ap.parse_args()
    models = a.models.replace(",", " ").split() or chat_models()

    if a.no_docs:
        messages, options, sources = [{"role": "user", "content": a.question}], {"num_predict": 300}, []
    else:
        ctx, hits = rag.context(a.question)
        if not ctx:
            sys.exit("No document index: run  make index   (or add DOCS=0 for plain chat)")
        messages, options = rag.build_messages(a.question, ctx), rag.GEN_OPTIONS
        sources = sorted({h["src"] for h in hits})
        print(f"{DIM}Documents sent to every model: {', '.join(sources)}{END}")

    results = []
    for model in models:
        unload_except({rag.EMBED_MODEL, rag.EMBED_MODEL + ":latest"})
        print(f"\n{B}{CYAN}━━ {model} ━━{END}  {DIM}(loading…){END}")
        t0, first, n, text = time.time(), None, 0, ""
        try:
            with stream(model, messages, options) as r:
                for line in r:
                    d = json.loads(line)
                    if "error" in d:
                        raise RuntimeError(d["error"])
                    piece = d.get("message", {}).get("content", "")
                    if piece:
                        if first is None:
                            first = time.time() - t0
                        print(piece, end="", flush=True)
                        text += piece
                    if d.get("done"):
                        n = d.get("eval_count", 0)
                        gen_s = d.get("eval_duration", 1) / 1e9
                        load_s = d.get("load_duration", 0) / 1e9
        except Exception as e:
            print(f"\n  !! {e}")
            continue
        total, tps, ram = time.time() - t0, n / max(gen_s, 1e-9), runner_ram_mb()
        print(f"\n{GREEN}  first word {first or 0:.1f}s (load {load_s:.1f}s) · {tps:.1f} tok/s · total {total:.1f}s · "
              f"RAM {ram} MB{END}")
        results.append((model, first or 0, tps, total, ram))
    unload_except({rag.EMBED_MODEL, rag.EMBED_MODEL + ":latest"})

    if len(results) > 1:
        print(f"\n{B}{'model':42} 1st word   tok/s   total    RAM{END}")
        for m, f, t, tot, ram in results:
            print(f"{m:42} {f:6.1f}s  {t:6.1f}  {tot:6.1f}s  {ram:5} MB")
        print(f"{DIM}Check the answers above for correctness; for scored tests use: make eval{END}")


if __name__ == "__main__":
    main()
