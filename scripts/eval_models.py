#!/usr/bin/env python3
"""Accuracy + speed + RAM test of models answering from your docs (same code path as the chat).

  python3 scripts/eval_models.py                                  # MODELS from .env, example question set
  python3 scripts/eval_models.py -m "qwen3.5:2b llama3.2:1b" -e tests/eval/private/brd.json -v

Question set (JSON):  {"docs": "docs/examples", "questions": [
    {"q": "...", "facts": [["monday"], ["15:00", "3 pm"]]},   # every group must match (any word of it)
    {"q": "...", "unanswerable": true},                         # model must say it's not in the docs
    {"q": "...", "facts": [["6 months"]], "evidence": "region: USA"}]}  # optional: text search must find
Writes results/eval-<date>.csv. Models are unloaded between runs so RAM numbers are per model.
"""
import argparse, csv, datetime, json, os, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pi-server"))
import rag  # noqa: E402

REFUSAL = ("don't find", "do not find", "not in your documents", "not in the documents", "not in the context",
           "no information", "not mentioned", "not provided", "cannot find", "can't find", "not specified",
           "does not mention", "doesn't mention", "not available in", "does not contain", "doesn't contain",
           "do not contain", "not contain", "no mention", "not include", "does not specify", "doesn't specify",
           "not stated", "not explicitly", "no details", "not given")


def ollama(path, body):
    return rag._post(path, body)


def runner_ram_mb():
    out = subprocess.run(["ps", "-C", "llama-server", "-o", "rss="], capture_output=True, text=True).stdout.split()
    return sum(int(x) for x in out) // 1024


def unload_all(keep=()):
    for m in ollama_ps():
        if m not in keep:
            ollama("/api/generate", {"model": m, "keep_alive": 0})


def ollama_ps():
    import urllib.request
    with urllib.request.urlopen(rag.OLLAMA + "/api/ps", timeout=10) as r:
        return [m["name"] for m in json.load(r)["models"]]


def ensure_index(docs):
    """Separate index per question set in .run/, rebuilt when any doc is newer."""
    docs = os.path.join(ROOT, docs)
    name = os.path.basename(os.path.normpath(docs))
    idx = os.path.join(ROOT, ".run", f"eval-index-{name}.json")
    os.makedirs(os.path.dirname(idx), exist_ok=True)
    newest = max((os.path.getmtime(os.path.join(r, f)) for r, _, fs in os.walk(docs, followlinks=True) for f in fs),
                 default=0)
    rag.DOCS, rag.INDEX = docs, idx
    if not os.path.exists(idx) or os.path.getmtime(idx) < newest:
        rag.build_index()
    rag._cache.update(mtime=None, items=[])


def norm(s):
    return s.lower().replace("’", "'").replace("–", "-")


def judge(item, answer):
    a = norm(answer)
    refused = any(r in a for r in REFUSAL)
    if item.get("unanswerable"):
        return refused
    return all(any(norm(w) in a for w in group) for group in item["facts"])


def chat(model, messages):
    body = {"model": model, "stream": False, "think": False, "keep_alive": "5m",
            "messages": messages, "options": rag.GEN_OPTIONS}
    try:
        return ollama("/api/chat", body)
    except Exception as e:  # models without a thinking mode may reject the "think" flag
        if "think" not in str(e).lower():
            raise
        body.pop("think")
        return ollama("/api/chat", body)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-m", "--models", default=os.environ.get("MODELS", rag.CHAT_MODEL))
    ap.add_argument("-e", "--eval", action="append", help="question set JSON (repeatable)")
    ap.add_argument("-v", "--verbose", action="store_true", help="print every answer")
    args = ap.parse_args()
    sets = args.eval or [os.path.join(ROOT, "tests/eval/example-faq.json")]
    models = args.models.replace(",", " ").split()

    # retrieval check (model-independent): is the needed fact in the context at all?
    prepared = []
    for path in sets:
        spec = json.load(open(path))
        ensure_index(spec["docs"])
        items = []
        for it in spec["questions"]:
            ctx, _ = rag.context(it["q"])
            it["ctx"] = ctx or ""
            if it.get("evidence"):  # text that must be retrieved, when the answer is phrased differently
                it["retrieved"] = norm(it["evidence"]) in norm(it["ctx"])
            else:
                it["retrieved"] = it.get("unanswerable") or all(any(norm(w) in norm(it["ctx"]) for w in g) for g in it["facts"])
            items.append(it)
        hit = sum(i["retrieved"] for i in items)
        print(f"{os.path.basename(path)}: {len(items)} questions, search found the needed text for {hit}/{len(items)}")
        for i in items:
            if not i["retrieved"]:
                print(f"   search miss: {i['q']}")
        prepared.append((path, items))

    rows = []
    for model in models:
        unload_all(keep=[rag.EMBED_MODEL, rag.EMBED_MODEL + ":latest"])
        ok = refuse_ok = n_ans = n_unans = 0
        by_type = {}
        first, total, gen_tps, ram = [], [], [], 0
        try:
            for path, items in prepared:
                for it in items:
                    t = time.time()
                    r = chat(model, rag.build_messages(it["q"], it["ctx"]))
                    total.append(time.time() - t)
                    first.append((r.get("load_duration", 0) + r.get("prompt_eval_duration", 0)) / 1e9)
                    gen_tps.append(r.get("eval_count", 0) / max(r.get("eval_duration", 1) / 1e9, 1e-9))
                    ram = max(ram, runner_ram_mb())
                    answer = r["message"]["content"].strip()
                    good = judge(it, answer)
                    t_ok, t_n = by_type.get(it.get("type", "other"), (0, 0))
                    by_type[it.get("type", "other")] = (t_ok + good, t_n + 1)
                    if it.get("unanswerable"):
                        n_unans += 1; refuse_ok += good
                    else:
                        n_ans += 1; ok += good
                    if args.verbose or not good:
                        mark = "✓" if good else "✗"
                        print(f"  {mark} [{model}] {it['q']}\n      → {answer[:160].replace(chr(10), ' ')}")
        except Exception as e:
            print(f"!! {model}: {e}")
            continue
        first_tok = sorted(first)[len(first) // 2]  # median (first call includes load time)
        row = dict(model=model, correct=f"{ok}/{n_ans}", refusals=f"{refuse_ok}/{n_unans}",
                   score=round(100 * (ok + refuse_ok) / max(n_ans + n_unans, 1)),
                   first_word_s=round(first_tok, 1), avg_total_s=round(sum(total) / len(total), 1),
                   gen_tok_s=round(sorted(gen_tps)[len(gen_tps) // 2], 1), ram_mb=ram)
        row["by_type"] = " ".join(f"{t}:{o}/{n}" for t, (o, n) in sorted(by_type.items()))
        rows.append(row)
        print(f"== {model}: score {row['score']}%  correct {row['correct']}  refusals {row['refusals']}  "
              f"first word {row['first_word_s']}s  avg {row['avg_total_s']}s  {row['gen_tok_s']} tok/s  RAM {ram} MB")
        unload_all(keep=[rag.EMBED_MODEL, rag.EMBED_MODEL + ":latest"])

    if rows:
        rows.sort(key=lambda r: (-r["score"], r["avg_total_s"]))
        os.makedirs(os.path.join(ROOT, "results"), exist_ok=True)
        out = os.path.join(ROOT, "results", f"eval-{datetime.date.today()}.csv")
        new = not os.path.exists(out)
        with open(out, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            if new:
                w.writeheader()
            w.writerows(rows)
        print(f"\n{'model':40} score  correct  refuse  1st-word  avg    tok/s  RAM")
        for r in rows:
            print(f"{r['model']:40} {r['score']:4}%  {r['correct']:>7}  {r['refusals']:>6}  {r['first_word_s']:6}s  "
                  f"{r['avg_total_s']:5}s  {r['gen_tok_s']:5}  {r['ram_mb']} MB")
        print("\nBy question type (correct/total):")
        for r in rows:
            print(f"  {r['model']:40} {r['by_type']}")
        print(f"Saved: {out}")


if __name__ == "__main__":
    main()
