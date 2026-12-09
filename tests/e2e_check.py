"""End-to-end check of the running chat server with many kinds of questions (needs `make start`).

    python3 tests/e2e_check.py            # all cases
    python3 tests/e2e_check.py stock      # only cases whose name contains "stock"

Not part of the unit tests: it uses the real model, live data and the internet, so it takes a few minutes.
"""
import json, os, re, sys, time, urllib.request

URL = os.environ.get("CHAT_URL", "http://localhost:8080/api/chat")
MODEL = os.environ.get("E2E_MODEL", "")  # empty = the server's default model


def ask(messages, web=False):
    body = {"messages": messages, "stream": True, "think": False, "rag": False, "web": web}
    if MODEL:
        body["model"] = MODEL
    t, first, text, info, sources, checks, err = time.time(), None, "", {}, [], [], None
    req = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        for line in r:
            j = json.loads(line)
            c = (j.get("message") or {}).get("content", "")
            if c and first is None:
                first = time.time() - t
            text += c
            info.update({k: v for k, v in j.items() if k in ("live", "asof", "auto", "understood", "status")})
            sources += j.get("sources") or []
            if j.get("factcheck"):
                checks.append(j["factcheck"])
            err = err or j.get("error")
    return {"text": text, "info": info, "sources": sources, "checks": checks, "error": err,
            "first": first, "total": time.time() - t}


def has(*words):
    return lambda r: all(re.search(w, r["text"], re.I) for w in words)


def lacks(*words):
    return lambda r: not any(re.search(w, r["text"], re.I) for w in words)


def live(kind):
    return lambda r: r["info"].get("live") == kind


# (name, [earlier user questions in the same chat], question, internet ticked, checks)
CASES = [
    ("greeting", [], "hi", False, [has("help")]),
    ("small talk", [], "how are you", False, [has("help|doing")]),
    ("time", [], "what time is it now", False, [has(r"\d{1,2}:\d\d")]),
    ("weather", [], "weather in Pune today", False, [has("°C|degrees"), has("Pune")]),
    ("currency", [], "100 USD to INR", False, [has("INR|₹"), has(r"\d")]),
    ("crypto", [], "bitcoin price", False, [has(r"\d"), has("bitcoin|BTC")]),
    ("stock price", [], "TCS share price", False, [has("TCS"), has("52-week")]),
    ("stock analysis", [], "Infosys stock analysis and target price", False,
     [has("BUY|HOLD|SELL"), has("stop-loss"), has("not financial advice")]),
    ("stock follow-up", ["TCS share price"], "and Infosys?", False, [has("Infosys|INFY")]),
    ("stock typo", [], "let me know about Canara Bank stocks analiysis", False, [has("Canara"), has("BUY|HOLD|SELL")]),
    ("top gainers", [], "in india sticks todays best gaine stocsk?", False, [has("Top 5 gainers"), has(r"\+\d")]),
    ("top losers", [], "top 3 losers nifty today", False, [has("Top 3 losers")]),
    ("movers follow-up", ["todays top gainers stocks in india"], "deep check and give me the list top 10", False,
     [has("Top 10 gainers")]),
    ("news", [], "top news today", False, [has("headlines")]),
    ("future event", [], "Who won the FIFA World Cup 2030?", False, [has("hasn't happened|not happened|future")]),
    ("fact: capital", [], "What is the capital of Australia?", False, [has("Canberra"), lacks("capital is Sydney")]),
    ("fact: author", [], "Who wrote Pride and Prejudice?", False, [has("Austen")]),
    ("fact: CEO", [], "Who is the current CEO of Microsoft?", False, [has("Nadella")]),
    ("math", [], "What is 15% of 2400?", False, [has(r"\b360\b")]),
    ("hindi", [], "भारत की राजधानी क्या है?", False, [has("दिल्ली|Delhi")]),
    ("code", [], "Write a python function to reverse a string", False, [has(r"def \w+\("), has(r"\[::-1\]|reversed")]),
    ("not a stock", [], "how do I share a file in google drive", False, [lacks("52-week", "Technical signal")]),
    ("research: drupal", [], "what is the latest Drupal version?", True, [has(r"\b11(\.\d+)*\b")]),
    ("research: react", [], "latest React version", True, [has(r"\b19(\.\d+)*\b")]),
]


def main():
    only = " ".join(sys.argv[1:]).lower()
    cases = [c for c in CASES if only in c[0].lower()]
    passed, rows = 0, []
    for name, before, q, web, checks in cases:
        msgs = []
        try:
            for b in before:  # earlier turns of the same chat
                msgs.append({"role": "user", "content": b})
                msgs.append({"role": "assistant", "content": ask(msgs, web)["text"]})
            msgs.append({"role": "user", "content": q})
            r = ask(msgs, web)
            ok = not r["error"] and bool(r["text"].strip()) and all(c(r) for c in checks)
        except Exception as e:  # server down, timeout
            r, ok = {"text": f"ERROR {e}", "first": None, "total": 0, "checks": [], "info": {}}, False
        passed += ok
        wrong = [w for fc in r["checks"] for w in (fc.get("wrong") or [])] if r["checks"] else []
        first = f"{r['first']:.1f}s" if r["first"] is not None else "-"
        rows.append((ok, name, first, r["total"]))
        print(f"{'PASS' if ok else 'FAIL'}  {name:<18} first {first:>6}  total {r['total']:6.1f}s  "
              f"{'⚠ fact check: ' + str(len(wrong)) + ' wrong' if wrong else ''}")
        print("      Q: " + q)
        print("      A: " + re.sub(r"\s+", " ", r["text"]).strip()[:220])
        if r.get("error"):
            print("      error: " + str(r["error"]))
        sys.stdout.flush()
    print(f"\n{passed}/{len(cases)} passed")
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    sys.exit(main())
