#!/usr/bin/env python3
"""Base model vs our fine-tuned model on the held-out examples (val.jsonl), through the local Ollama API.
Stdlib only: runs on the laptop, the Pi or Colab.

  python3 model/eval/compare.py                                  # base_ollama vs output_name from config.yaml
  python3 model/eval/compare.py --limit 10 --skills books,formula
  python3 model/eval/compare.py --base qwen3:0.6b --tuned edge-lab-0.6b

Scores per skill (share of examples fully right):
  formula     reply is JSON and its expression has the same value as the reference (calc.evaluate)
              ("not a calculation" examples: the expression must be empty)
  books       JSON, same action and exactly the same fields and values ("unclear": the action is enough)
  understand  JSON, same "use", and search queries given exactly when the reference has them
  honest      "not found" when the answer is not in the CONTEXT; otherwise an answer with the facts, no refusal
Writes model/eval/results.json. The rule: publish only if ours beats the base overall and loses no skill by more
than --tolerance points. publish/push_hf.py and push_ollama.sh check it.
"""
import argparse, datetime, hashlib, json, math, os, re, sys, time, urllib.error, urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import common  # noqa: E402

OLLAMA = os.environ.get("OLLAMA_URL", "http://localhost:11434")
JSON_SKILLS = {"formula", "books", "understand"}
REFUSAL = ("don't find", "do not find", "not in your documents", "not in the documents", "not in the context",
           "no information", "not mentioned", "not provided", "cannot find", "can't find", "couldn't find",
           "not specified", "does not mention", "doesn't mention", "does not contain", "doesn't contain",
           "no mention", "not stated", "not given")


# ── scoring (pure functions) ──────────────────────────────────────────────────────────────────────────────────
def _norm(v):
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float)):
        return round(float(v), 6)
    if isinstance(v, str):
        s = v.strip().lower().replace(",", "")
        try:
            return round(float(s), 6)  # "1200" == 1200
        except ValueError:
            return re.sub(r"\s+", " ", s)
    if isinstance(v, list):
        return sorted(str(_norm(x)) for x in v)
    return v


def score_formula(ref, reply, calc):
    d = common.parse_json_reply(reply)
    if d is None:
        return 0
    want = json.loads(ref["messages"][2]["content"])
    expr = str(d.get("expression") or "").strip()
    if not want.get("expression"):
        return int(not expr)
    try:
        got = calc.evaluate(expr)
    except (ValueError, TypeError):
        return 0
    return int(math.isclose(got, ref["meta"]["value"], rel_tol=1e-6, abs_tol=1e-6))


def score_books(ref, reply):
    d = common.parse_json_reply(reply)
    want = json.loads(ref["messages"][2]["content"])
    if d is None or d.get("action") != want["action"]:
        return 0
    if want["action"] == "unclear":
        return int(bool(str(d.get("question") or "").strip()))
    drop = lambda x: {k: _norm(v) for k, v in x.items() if v not in (None, "", [])}  # noqa: E731
    return int(drop(d) == drop(want))


def score_understand(ref, reply):
    d = common.parse_json_reply(reply)
    want = json.loads(ref["messages"][2]["content"])
    if d is None or d.get("use") != want["use"]:
        return 0
    q = d.get("queries")
    if not isinstance(q, list) or not all(isinstance(x, str) and x.strip() for x in q) or len(q) > 2:
        return 0
    return int(bool(q) == bool(want["queries"]))


def refused(text):
    t = text.lower().replace("’", "'")
    return any(r in t for r in REFUSAL)


def score_honest(ref, reply):
    reply = re.sub(r"(?s)<think>.*?</think>", "", reply or "").strip()
    if not ref["meta"].get("answerable"):
        return int(refused(reply))
    if not reply or refused(reply):
        return 0
    low = reply.lower()
    facts = ref["meta"].get("facts")
    if facts:  # every group: any of its words
        return int(all(any(w.lower() in low for w in g) for g in facts))
    words = [w for w in re.findall(r"[a-z0-9:.%-]+", ref["messages"][2]["content"].lower()) if len(w) > 3 or w.isdigit()]
    return int(not words or sum(w in low for w in words) / len(words) >= 0.5)


def score(ref, reply, calc):
    s = ref["skill"]
    if s == "formula":
        return score_formula(ref, reply, calc)
    if s == "books":
        return score_books(ref, reply)
    if s == "understand":
        return score_understand(ref, reply)
    return score_honest(ref, reply)


# ── Ollama ────────────────────────────────────────────────────────────────────────────────────────────────────
def post(path, body, timeout=300):
    req = urllib.request.Request(OLLAMA + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def installed():
    with urllib.request.urlopen(OLLAMA + "/api/tags", timeout=10) as r:
        return {m["name"] for m in json.load(r)["models"]}


def has(models, name):
    return name in models or (":" not in name and name + ":latest" in models)


def ask(model, row):
    """Same request shape as the app: no thinking, temperature 0, JSON mode for the JSON skills."""
    body = {"model": model, "stream": False, "think": False, "messages": row["messages"][:2],
            "options": {"temperature": 0, "num_predict": 200 if row["skill"] == "honest" else 160}}
    if row["skill"] in JSON_SKILLS:
        body["format"] = "json"
    try:
        return post("/api/chat", body)["message"]["content"]
    except urllib.error.HTTPError as e:  # older models reject the think flag (like server.with_think_fallback)
        if "think" in e.read().decode(errors="ignore").lower():
            body.pop("think")
            return post("/api/chat", body)["message"]["content"]
        raise


def run(model, rows, calc, log_path):
    per, unseen, t0 = {}, {}, time.time()
    with open(log_path, "w", encoding="utf8") as log:
        for i, row in enumerate(rows):
            reply = ask(model, row)
            ok = score(row, reply, calc)
            valid = row["skill"] not in JSON_SKILLS or common.parse_json_reply(reply) is not None
            p = per.setdefault(row["skill"], {"n": 0, "right": 0, "json_ok": 0, "seconds": 0.0})
            p["n"] += 1
            p["right"] += ok
            p["json_ok"] += valid
            if row["meta"].get("frame"):  # books, said in a way it was never trained on: the real exam, per language
                g = unseen.setdefault(row["meta"]["lang"], [0, 0])
                g[0] += ok
                g[1] += 1
            log.write(json.dumps({"id": row["id"], "ok": ok, "reply": reply}, ensure_ascii=False) + "\n")
            print("\r  %s: %d/%d" % (model, i + 1, len(rows)), end="", flush=True)
    print("  (%.0f s)" % (time.time() - t0))
    for lang, (right, n) in sorted(unseen.items()):
        print("    books in new words, %-8s %3d of %3d right" % (lang, right, n))
    try:
        post("/api/generate", {"model": model, "keep_alive": 0})  # free the RAM before the next model
    except Exception:
        pass
    return {s: {"n": p["n"], "score": round(100 * p["right"] / p["n"], 1), "json_ok": round(100 * p["json_ok"] / p["n"], 1)}
            for s, p in per.items()}


def pick(rows, skills, limit):
    """The first `limit` examples of each skill (val.jsonl is already shuffled, and the same every build)."""
    out = []
    for s in skills:
        out += [r for r in rows if r["skill"] == s][:limit]
    return out


def main():
    cfg = common.read_config()
    ap = argparse.ArgumentParser(description="Base vs fine-tuned model on val.jsonl (Ollama)")
    ap.add_argument("--base", default=cfg["base_ollama"])
    ap.add_argument("--tuned", default=cfg["output_name"])
    ap.add_argument("--val", default=os.path.join(common.DATA_OUT, "val.jsonl"))
    ap.add_argument("--skills", default=",".join(common.SKILLS))
    ap.add_argument("--limit", type=int, default=20, help="examples per skill (slow CPU: ~5-15 s each)")
    ap.add_argument("--tolerance", type=float, default=5, help="points a single skill may drop")
    ap.add_argument("--out", default=common.RESULTS)
    a = ap.parse_args()

    if not os.path.isfile(a.val):
        sys.exit("No %s: run  python3 model/data/build_dataset.py" % a.val)
    try:
        models = installed()
    except OSError:
        sys.exit("Ollama is not running at %s (make start, or: ollama serve)" % OLLAMA)
    for m in (a.base, a.tuned):
        if not has(models, m):
            hint = ("ollama pull " + m) if m == a.base else \
                "cd model/outputs/%s && ollama create %s -f Modelfile" % (a.tuned, a.tuned)
            sys.exit("Model %s is not in Ollama: %s" % (m, hint))
    calc = common.app_module("calc")
    with open(a.val, "rb") as f:
        val_sha = hashlib.sha1(f.read()).hexdigest()[:12]
    rows = pick(common.read_jsonl(a.val), [s.strip() for s in a.skills.split(",")], a.limit)
    skills = sorted({r["skill"] for r in rows}, key=common.SKILLS.index)
    if not rows:
        sys.exit("No examples for those skills in " + a.val)

    print("%d examples (%s), %s vs %s" % (len(rows), ", ".join(skills), a.base, a.tuned))
    logdir = os.path.dirname(a.out)
    res = {m: run(m, rows, calc, os.path.join(logdir, "answers-%s.jsonl" % re.sub(r"[^\w.-]", "_", m)))
           for m in (a.base, a.tuned)}

    print("\n%-11s %4s  %13s  %13s  %7s" % ("skill", "n", a.base[:13], a.tuned[:13], "change"))
    worst, table = 0.0, {}
    for s in skills:
        b, t = res[a.base][s], res[a.tuned][s]
        d = t["score"] - b["score"]
        worst = min(worst, d)
        table[s] = {"n": b["n"], "base": b, "tuned": t, "change": round(d, 1)}
        print("%-11s %4d  %12.1f%%  %12.1f%%  %+6.1f" % (s, b["n"], b["score"], t["score"], d))
    overall = {m: round(sum(res[m][s]["score"] for s in skills) / len(skills), 1) for m in res}
    print("%-11s %4d  %12.1f%%  %12.1f%%  %+6.1f" % ("overall", len(rows), overall[a.base], overall[a.tuned],
                                                    overall[a.tuned] - overall[a.base]))
    passed = overall[a.tuned] > overall[a.base] and worst >= -a.tolerance
    rule = "tuned overall > base overall, and no skill more than %g points below the base" % a.tolerance
    print("\n%s: %s" % ("PASS" if passed else "FAIL", rule))

    result = {"date": datetime.datetime.now().isoformat(timespec="seconds"), "base": a.base, "tuned": a.tuned,
              "val_sha1": val_sha, "limit_per_skill": a.limit, "skills": table, "overall": overall,
              "passed": passed, "rule": rule}
    with open(a.out, "w") as f:
        json.dump(result, f, indent=1)
    print("Saved", a.out)
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
