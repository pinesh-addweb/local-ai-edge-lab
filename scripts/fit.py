#!/usr/bin/env python3
"""make fit: find the best local model for YOUR documents on THIS machine.

  1. checks the machine (CPU, AVX, free RAM) and which models fit in RAM
  2. writes test questions from your own documents (+ a few that are NOT in them)
  3. scores each model: correct answers, "not found" instead of making things up, speed, RAM
  4. picks the winner (fastest model within FIT_TOLERANCE points of the best score) and saves it to .env

  python3 scripts/fit.py                          # docs from RAG_DOCS (.env) or ./docs, installed models
  python3 scripts/fit.py --docs ~/notes -n 20     # other docs, more questions
  python3 scripts/fit.py --pull --clean           # also download recommended models that fit, delete losers

Questions are cached in .run/fit-questions-*.json: edit them, or copy them to tests/eval/private/ for make eval.
"""
import argparse, datetime, glob, hashlib, json, os, random, re, sys, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pi-server"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import rag  # noqa: E402
import eval_models as ev  # noqa: E402
from ram import MIN_FREE_MB, ram_need_mb  # noqa: E402

# Small models worth trying on weak hardware: (name, approx. download size in bytes)
CATALOG = [("qwen3:0.6b", 0.52e9), ("gemma3:1b", 0.82e9), ("qwen3.5:0.8b", 1.3e9), ("qwen3:1.7b", 1.4e9),
           ("llama3.2:3b", 2.0e9), ("granite4.1:3b", 2.1e9), ("qwen3:4b", 2.5e9)]
TOLERANCE = int(os.environ.get("FIT_TOLERANCE", "5"))      # score points a faster model may be behind the best
MAX_WAIT = float(os.environ.get("FIT_MAX_WAIT", "40"))     # seconds to first word; slower models only win alone
# Questions a document set almost never answers: a good model says "not found" instead of inventing
NOT_IN_DOCS = ["What is the name of the CEO's pet dog?",
               "What was the exact attendance at the 1994 company picnic?",
               "What is the fax number of the Antarctica branch office?",
               "Which football club sponsors the night-shift cafeteria?"]
GEN_PROMPT = ("Write ONE question that a user of these documents might ask and that the TEXT below answers, "
              "plus the short answer copied from the TEXT (at most 8 words: a number, name, command, date or "
              "short phrase). Do not put the answer in the question. Reply only as JSON: "
              '{{"question": "...", "answer": "..."}}\n\nTEXT (from {src}):\n{text}')


# ── 1. machine ──────────────────────────────────────────────────────────────
def _read(path):
    try:
        with open(path, errors="ignore") as f:
            return f.read()
    except OSError:
        return ""


def hardware():
    cpuinfo = _read("/proc/cpuinfo")
    cpu = next((l.split(":", 1)[1].strip() for l in cpuinfo.splitlines()
                if l.startswith(("model name", "Model"))), "unknown CPU")
    board = _read("/proc/device-tree/model").strip("\x00\n ")
    flags = set(next((l.split(":", 1)[1].split() for l in cpuinfo.splitlines() if l.startswith(("flags", "Features"))), []))
    mem = {l.split(":")[0]: int(l.split()[1]) // 1024 for l in _read("/proc/meminfo").splitlines() if l.split()}
    temps = [int(_read(p) or 0) / 1000 for p in glob.glob("/sys/class/thermal/thermal_zone*/temp")]
    simd = "AVX2" if "avx2" in flags else "AVX" if "avx" in flags else "NEON" if ("asimd" in flags or "neon" in flags) else "none"
    return dict(cpu=board or cpu, cores=os.cpu_count() or 1, simd=simd, ram_total_mb=mem.get("MemTotal", 0),
                ram_free_mb=mem.get("MemAvailable", 0), temp_c=round(max(temps)) if temps else None)


def fits(size_bytes, free_mb, min_free=MIN_FREE_MB):
    """Same rule as the chat's RAM guard: model + overhead must leave MIN_FREE_MB for the system."""
    return free_mb - ram_need_mb(size_bytes) >= min_free


# ── 2. models ───────────────────────────────────────────────────────────────
def _get(path):
    with urllib.request.urlopen(rag.OLLAMA + path, timeout=15) as r:
        return json.load(r)


def installed_models():
    return {m["name"]: m["size"] for m in _get("/api/tags")["models"] if "embed" not in m["name"]}


def plan_models(installed, free_mb, wanted=None):
    """(to_test, to_download, too_big) — names only."""
    if wanted:
        test = [m for m in wanted if m in installed]
        return test, [m for m in wanted if m not in installed], []
    test = sorted((m for m, s in installed.items() if fits(s, free_mb)), key=installed.get)
    big = sorted(m for m, s in installed.items() if not fits(s, free_mb))
    have = {m.split(":latest")[0] for m in installed}
    pull = [m for m, s in CATALOG if m not in have and fits(s, free_mb)]
    return test, pull, big


def pull(model):
    print(f"   downloading {model} ...", flush=True)
    req = urllib.request.Request(rag.OLLAMA + "/api/pull", json.dumps({"model": model}).encode())
    last = 0
    with urllib.request.urlopen(req, timeout=3600) as r:
        for line in r:
            d = json.loads(line)
            if d.get("error"):
                raise RuntimeError(d["error"])
            if d.get("total") and time.time() - last > 10:
                print(f"     {d.get('completed', 0) * 100 // d['total']}%", flush=True)
                last = time.time()


def delete(model):
    req = urllib.request.Request(rag.OLLAMA + "/api/delete", json.dumps({"model": model}).encode(), method="DELETE")
    urllib.request.urlopen(req, timeout=60).close()


# ── 3. questions from your documents ────────────────────────────────────────
def pick_chunks(items, n, seed=42):
    """Spread over files: round-robin through each file's chunks (skipping tiny ones), shuffled per file."""
    rnd, by_src = random.Random(seed), {}
    for it in items:
        if len(it["text"]) >= 150:
            by_src.setdefault(it["src"], []).append(it)
    for lst in by_src.values():
        rnd.shuffle(lst)
    srcs, out = sorted(by_src), []
    while len(out) < n and any(by_src.values()):
        for s in srcs:
            if by_src[s] and len(out) < n:
                out.append(by_src[s].pop())
    return out


def _parse_pair(raw):
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        d = json.loads(m.group(0)) if m else None
    except ValueError:
        d = None
    if not isinstance(d, dict):
        return None, None
    return str(d.get("question", "")).strip(), str(d.get("answer", "")).strip()


def good_pair(q, a, text, seen=()):
    """Keep only grounded, checkable questions: short answer found in the text, not given away by the question."""
    if len(q) < 12 or not a or len(a.split()) > 12 or q.lower() in seen:
        return False
    if ev.overlap(a, text) < 0.8:      # answer must come from the text (no invented facts)
        return False
    return ev.overlap(a, q) < 0.5      # the question must not contain the answer


def generate_questions(n, model, items):
    out, seen = [], set()
    for ch in pick_chunks(items, n * 2):
        if len([q for q in out if not q.get("unanswerable")]) >= n:
            break
        body = {"model": model, "stream": False, "think": False, "format": "json", "keep_alive": "5m",
                "options": {"temperature": 0.3, "num_predict": 120},
                "messages": [{"role": "user", "content": GEN_PROMPT.format(src=ch["src"], text=ch["text"][:1200])}]}
        try:
            r = ev.ollama("/api/chat", body)
        except Exception as e:
            if "think" not in str(e).lower():
                raise
            body.pop("think")
            r = ev.ollama("/api/chat", body)
        q, a = _parse_pair(r["message"]["content"])
        if q and good_pair(q, a, ch["text"], seen):
            seen.add(q.lower())
            out.append({"q": q, "answer": a, "type": "generated", "src": ch["src"]})
            print(f"   {len(out):2}. {q}  →  {a}", flush=True)
    return out


def load_or_make_questions(docs, n, gen_model):
    tag = hashlib.sha1(f"{os.path.abspath(docs)}|{n}".encode()).hexdigest()[:8]
    path = os.path.join(ROOT, ".run", f"fit-questions-{tag}.json")
    if os.path.exists(path):
        print(f"Using saved questions: {os.path.relpath(path, ROOT)} (delete it to write new ones)")
        return json.load(open(path))["questions"], path
    rag._cache.update(mtime=None, items=[])
    with open(rag.INDEX) as f:
        items = json.load(f)["items"]
    print(f"Writing {n} test questions from your documents with {gen_model} ...")
    t = time.time()
    qs = generate_questions(n, gen_model, items)
    ev.unload_all()
    qs += [{"q": q, "unanswerable": True, "type": "not-in-docs"} for q in NOT_IN_DOCS[:max(2, n // 4)]]
    with open(path, "w") as f:
        json.dump({"docs": os.path.abspath(docs), "generated_by": gen_model, "questions": qs}, f, indent=1)
    print(f"   {len(qs)} questions in {time.time() - t:.0f}s, saved to {os.path.relpath(path, ROOT)}")
    return qs, path


# ── 4. winner ───────────────────────────────────────────────────────────────
def _frac(s):
    a, b = (int(x) for x in s.split("/"))
    return a / b if b else 1.0


def pick_winner(rows, tolerance=TOLERANCE, max_wait=MAX_WAIT):
    """Fastest model that is (a) not too slow, (b) never worse at saying "not found" than the best one,
    (c) within `tolerance` points of the best score."""
    if not rows:
        return None
    pool = [r for r in rows if r["first_word_s"] <= max_wait] or rows
    honest = max(_frac(r["refusals"]) for r in pool)
    pool = [r for r in pool if _frac(r["refusals"]) >= honest]
    best = max(r["score"] for r in pool)
    pool = [r for r in pool if r["score"] >= best - tolerance]
    return min(pool, key=lambda r: (r["avg_total_s"], -r["score"]))


def save_env(model):
    env, example = os.path.join(ROOT, ".env"), os.path.join(ROOT, ".env.example")
    text = _read(env) or _read(example)
    if os.path.exists(env):
        _write_private(env + ".bak", text)  # a copy of .env holds the same passwords and tokens
    if re.search(r"(?m)^MODEL=", text):
        text = re.sub(r"(?m)^MODEL=.*$", f"MODEL={model}", text)
    else:
        text += f"\nMODEL={model}\n"
    m = re.search(r'(?m)^MODELS="?([^"\n]*)"?$', text)
    if m and model not in m.group(1).split():
        text = text.replace(m.group(0), 'MODELS="' + " ".join([model] + m.group(1).split()) + '"')
    _write_private(env, text)


def _write_private(path, text):
    """Write a file only you can read (600), as settings.write_env does for .env: it may hold secrets."""
    tmp = path + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        f.write(text)
    os.replace(tmp, path)
    os.chmod(path, 0o600)  # also an older file that was readable by others


def report(hw, docs, n_chunks, questions, rows, winner, skipped):
    n_gen = sum(1 for q in questions if not q.get("unanswerable"))
    lines = [f"# make fit result ({datetime.date.today()})", "",
             f"- **Machine:** {hw['cpu']}, {hw['cores']} threads, {hw['simd']}, "
             f"{hw['ram_free_mb']} / {hw['ram_total_mb']} MB RAM free"
             + (f", {hw['temp_c']} °C" if hw["temp_c"] else ""),
             f"- **Docs:** {docs} ({n_chunks} chunks)",
             f"- **Questions:** {n_gen} written from your docs + {len(questions) - n_gen} that are not in them", "",
             "| Model | Score | Correct | Says \"not found\" | First word | Avg answer | RAM |",
             "|---|---|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: (-r["score"], r["avg_total_s"])):
        star = " **← winner**" if winner and r["model"] == winner["model"] else ""
        lines.append(f"| {r['model']}{star} | {r['score']}% | {r['correct']} | {r['refusals']} | "
                     f"{r['first_word_s']} s | {r['avg_total_s']} s | {r['ram_mb']} MB |")
    if skipped:
        lines += ["", "Not tested (too big for the free RAM): " + ", ".join(skipped)]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--docs", default=os.environ.get("RAG_DOCS") or os.path.join(ROOT, "docs"))
    ap.add_argument("-n", type=int, default=int(os.environ.get("FIT_QUESTIONS", "20")), help="questions to write")
    ap.add_argument("--models", help="test only these (space separated)")
    ap.add_argument("--pull", action="store_true", help="download recommended models that fit")
    ap.add_argument("--clean", action="store_true", help="delete models downloaded by this run that lost")
    ap.add_argument("--no-save", action="store_true", help="don't write the winner to .env")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    hw = hardware()
    print(f"Machine: {hw['cpu']} · {hw['cores']} threads · {hw['simd']} · "
          f"RAM {hw['ram_free_mb']} MB free of {hw['ram_total_mb']} MB"
          + (f" · {hw['temp_c']} °C" if hw["temp_c"] else ""))
    if hw["temp_c"] and hw["temp_c"] >= 90:
        print("   ! CPU is very hot: speed numbers will be lower than usual")

    ev.unload_all()  # measure free RAM without other chat models loaded
    free = hardware()["ram_free_mb"]
    installed = installed_models()
    wanted = args.models.replace(",", " ").split() if args.models else None
    test, to_pull, too_big = plan_models(installed, free, wanted)
    pulled = []
    if to_pull and (args.pull or wanted):
        for m in to_pull:
            try:
                pull(m)
                pulled.append(m)
                test.append(m)
            except Exception as e:
                print(f"   ! {m}: {e}")
    elif to_pull:
        print("Also worth trying (fit in your RAM, not downloaded): " + ", ".join(to_pull)
              + "\n   → make fit PULL=1 CLEAN=1   (downloads them, deletes the losers afterwards)")
    if too_big:
        print("Skipped (too big for the free RAM): " + ", ".join(too_big))
    if not test:
        sys.exit("No chat model fits in the free RAM. Close some apps, or: make fit PULL=1 (small models).")
    print("Testing: " + ", ".join(test))

    ev.ensure_index(args.docs)
    with open(rag.INDEX) as f:
        n_chunks = len(json.load(f)["items"])
    if n_chunks == 0:
        sys.exit(f"No readable documents in {args.docs}")
    gen_model = os.environ.get("FIT_GEN_MODEL") or (rag.CHAT_MODEL if rag.CHAT_MODEL in test
                                                   else max(test, key=lambda m: installed.get(m, 0)))
    questions, qpath = load_or_make_questions(args.docs, args.n, gen_model)
    if sum(1 for q in questions if not q.get("unanswerable")) < 3:
        sys.exit("Could not write enough questions from these documents (too short, or the model failed).")
    items = ev.prepare(questions, "your docs")

    rows = []
    for m in test:
        print(f"\nScoring {m} ...", flush=True)
        r = ev.run_model(m, items, args.verbose)
        if r:
            rows.append(r)
    if not rows:
        sys.exit("No model finished the test.")
    winner = pick_winner(rows)

    text = report(hw, args.docs, n_chunks, questions, rows, winner, too_big)
    os.makedirs(os.path.join(ROOT, "results"), exist_ok=True)
    out = os.path.join(ROOT, "results", f"fit-{datetime.date.today()}.md")
    with open(out, "w") as f:
        f.write(text)
    ev.save_rows(rows, "fit")
    print("\n" + text)
    if winner["first_word_s"] > MAX_WAIT:
        print(f"! Every model needs over {MAX_WAIT:.0f}s to the first word here: try fewer apps open, RAG_K=1, "
              "or a smaller model (make fit PULL=1).")
    if not args.no_save:
        save_env(winner["model"])
        print(f"Saved MODEL={winner['model']} to .env (old copy: .env.bak). Apply with: make restart")
    if args.clean:
        for m in pulled:
            if m != winner["model"]:
                delete(m)
                print(f"   deleted {m} (lost)")
    print(f"Report: {os.path.relpath(out, ROOT)} · questions: {os.path.relpath(qpath, ROOT)}")


if __name__ == "__main__":
    os.umask(0o077)  # files it writes (doc index, results, questions) hold your documents: only you read them
    main()
