#!/usr/bin/env python3
"""The exam that counts: sentences go through the app itself (rules + model + safety checks), in an empty test shop.

    python3 model/eval/app_exam.py --model edge-lab-0.6b-lean                  # held-out wordings the rules cannot read
    python3 model/eval/app_exam.py --model edge-lab-0.6b-lean --set hand       # app_exam.jsonl: written by hand
    python3 model/eval/app_exam.py --model edge-lab-0.6b-lean --seed 7         # other sentences: use a new seed after each fix

right = every field said is the same (item and rate too); asked = nothing would be saved; WRONG = a wrong entry on the card.
Look at the mistakes of one seed, fix, then score on ANOTHER seed: the same sentences again only show that they were fixed.
Never touches the real books: every sentence gets its own temporary folder, and "today" is the day its author had in mind.
"""
import argparse, collections, datetime, json, os, random, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(ROOT, "pi-server"), os.path.join(ROOT, "model", "data"), os.path.join(ROOT, "model")]
OWNER = {"name": "owner", "admin": True}
FIELDS = ("action", "party", "item", "name", "qty", "rate", "amount", "direction", "back", "category", "src", "dst", "kind", "stock", "id", "table")


def same(want, got):
    """The fields that differ, of those the right answer has (and "back", which may not appear by itself)."""
    def norm(v):
        if isinstance(v, bool) or v is None:
            return bool(v)
        if isinstance(v, (int, float)):
            return round(float(v), 2)
        return str(v).strip().lower()
    wrong = [k for k in FIELDS if (k in want or k == "back") and norm(want.get(k)) != norm(got.get(k))]
    entry = want.get("action") in ("sale", "purchase", "payment", "expense")
    now = datetime.date.today().isoformat()  # an entry without a day is one of today
    return wrong + (["date"] if entry and str(want.get("date") or now) != str(got.get("date") or now) else [])


class _Kind(type):
    def __instancecheck__(cls, x):
        return isinstance(x, _REAL)


_REAL = datetime.date


def set_today(day):
    """The whole app believes it is that day (None: the real one)."""
    if day is None:
        datetime.date = _REAL
        return
    datetime.date = _Kind("date", (_REAL,), {"today": classmethod(lambda cls: _REAL.fromisoformat(day))})


def held_out(seed, per_lang):
    import books, talk
    by, seen = collections.defaultdict(list), set()
    rows = talk.generate(random.Random(seed), 1200, True)
    random.Random(seed).shuffle(rows)
    for said, want, items, parties, day, meta in rows:
        if said not in seen and len(by[meta["lang"]]) < per_lang and not books.quick(said, items, parties):
            seen.add(said)
            by[meta["lang"]].append((meta["lang"], said, want, items, parties, day))
    return [x for lang in sorted(by) for x in by[lang]]


def by_hand(name):
    with open(os.path.join(HERE, name), encoding="utf8") as f:
        rows = [json.loads(line) for line in f if line.strip()]
    shop = (["Rice", "Sugar", "Cement", "Soap"], ["Ramesh", "Sita", "Kumar Traders", "Gupta Store"])
    yesterday = (datetime.date.today() - datetime.timedelta(1)).isoformat()
    for r in rows:
        if r["want"].get("date") == "yesterday":
            r["want"]["date"] = yesterday
    return [(r["lang"], r["said"], r["want"]) + shop + (None,) for r in rows]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--model", default="", help="leave out: only the rules, no model")
    ap.add_argument("--set", choices=("held", "hand", "hand2", "hand3", "dialect"), default="held")
    ap.add_argument("--seed", type=int, default=2)
    ap.add_argument("--n", type=int, default=20, help="held-out sentences per language")
    ap.add_argument("--out", default="", help="write every answer here (jsonl), one by one")
    ap.add_argument("--resume", action="store_true", help="go on with an --out file that was cut off (only if the code did not change since)")
    a = ap.parse_args()
    os.environ["ACCOUNTS_DIR"] = tempfile.mkdtemp()
    import books, llm
    rows = by_hand({"hand": "app_exam.jsonl", "hand2": "app_exam2.jsonl", "hand3": "app_exam3.jsonl", "dialect": "app_exam_dialect.jsonl"}[a.set]) if a.set != "held" else held_out(a.seed, a.n)
    count, secs, log = collections.Counter(), [], []
    if a.resume and a.out and os.path.exists(a.out):
        with open(a.out, encoding="utf8") as f:
            log = [json.loads(x) for x in f if x.endswith("\n")]
        done = {(r["lang"], r["said"]) for r in log}
        rows, total = [r for r in rows if (r[0], r[1]) not in done], len(rows)
        for r in log:
            count[r["lang"], r["how"]] += 1
            count["all", r["how"]] += 1
            secs += [r["seconds"]] if r["model"] else []
    else:
        total = len(rows)
    out = open(a.out, "w", encoding="utf8") if a.out else None
    if out:
        out.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in log)
    for lang, said, want, items, parties, day in rows:
        set_today(day)
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["ACCOUNTS_DIR"] = tmp
            for n in items:
                books.do({"action": "add_item", "name": n, "unit": "bag", "stock": 100, "sell_price": 10, "buy_price": 5}, OWNER)
            for n in parties:
                books.do({"action": "add_party", "name": n, "kind": "both"}, OWNER)
            used, answers = [], []

            def call(*x, **k):
                used.append(1)
                answers.append(llm.json_call(*x, **k))
                return answers[-1]
            t0 = time.time()
            got, question = books.understand(said, OWNER, call=call if a.model else None, model=a.model or None)
            took = time.time() - t0
        if used and question and answers[-1] is None:
            sys.exit("\nThe model gave no answer: is Ollama running, with %s in it?" % a.model)
        if used:
            secs.append(took)
        ask, diff = want.get("action") == "unclear", []
        if not got:
            how = "asked, right to ask" if ask else "asked"
        else:
            diff = same(want, got)
            how = "WRONG" if diff else "right"
        count[lang, how] += 1
        count["all", how] += 1
        log.append({"lang": lang, "said": said, "how": how, "differs": diff, "want": want, "got": got, "question": question,
                    "model": bool(used), "seconds": round(took, 1)})
        if out:
            out.write(json.dumps(log[-1], ensure_ascii=False) + "\n")
            out.flush()
        print("\r  %d/%d" % (len(log), total), end="", file=sys.stderr, flush=True)
    print("\n%s, %s: %d sentences, %d read by the model" % (a.model, a.set if a.set != "held" else "held seed %d" % a.seed, len(log), len(secs)))
    hows = ("right", "asked", "asked, right to ask", "WRONG")
    print("%-10s" % "" + "".join("%21s" % h for h in hows))
    for lang in ["all"] + sorted({r["lang"] for r in log}):
        print("%-10s" % lang + "".join("%21d" % count[lang, h] for h in hows))
    if secs:
        secs.sort()
        print("model seconds: median %.1f, slowest %.1f" % (secs[len(secs) // 2], secs[-1]))
    for r in log:
        if r["how"] == "WRONG":
            print("  WRONG %s | %s | %s" % (r["lang"], r["said"], ", ".join("%s: %r, not %r" % (k, r["got"].get(k), r["want"].get(k)) for k in r["differs"])))
    if out:
        out.close()


if __name__ == "__main__":
    main()
