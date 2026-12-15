"""Checks after an answer: numbers/versions against the sources (instant) and the council (a second look by a model)."""
import json, os, re

import rag
from llm import ram_check, with_think_fallback

COUNCIL_MODEL = os.environ.get("COUNCIL_MODEL", "")  # empty = the answering model (fast: reuses its prompt cache)


_NUM = re.compile(r"(?<![\w.\[])(\d[\d,]*(?:\.\d+)*)(?![\w\]])")


def check_numbers(answer, ctx):
    """Every version / number / date in the answer (outside code blocks and [n] citations) must appear in the
    sources. Returns {"checked": n, "missing": [...]} — instant, no model."""
    prose = re.sub(r"(?s)```.*?```|`[^`]*`", " ", answer)
    norm = lambda x: x.replace(",", "")
    hay = norm(ctx)
    found = [m for m in _NUM.findall(prose) if len(norm(m)) >= 2 or "." in m]
    found = list(dict.fromkeys(m.rstrip(".,") for m in found))
    missing = [m for m in found if norm(m) not in hay]
    cites = {int(c) for c in re.findall(r"\[(\d{1,2})\]", answer)}
    known = {int(c) for c in re.findall(r"(?m)^\[(\d{1,2})\]", ctx)}
    return {"checked": len(found), "missing": missing[:8], "bad_cites": sorted(cites - known) if known else []}


def council_model(answer_model):
    """The reviewer: COUNCIL_MODEL if set, installed and fits in RAM, else the answering model itself."""
    for m in dict.fromkeys([x for x in (COUNCIL_MODEL, answer_model) if x]):
        try:
            if not ram_check(m):
                return m
        except Exception:
            pass
    return None


COUNCIL_ASK = ("Fact check of your answer. CLAIM: {claim}\nIs every number, version, name and fact in this CLAIM "
               "stated in the CONTEXT above (or a direct calculation from it)? Judge only from the CONTEXT. "
               "Reply only with JSON: {{\"supported\": true}} or {{\"supported\": false}}.")


COUNCIL_CLAIMS = int(os.environ.get("COUNCIL_CLAIMS", "4"))


def claims(answer, n=COUNCIL_CLAIMS):
    """The sentences of an answer worth checking: facts, not code, greetings or the disclaimer."""
    prose = re.sub(r"(?s)```.*?```", " ", answer)
    out = []
    for sent in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9*\-])|\n+", prose):
        sent = sent.strip(" -*•")
        if len(sent) >= 30 and not re.search(r"(?i)not financial advice|i couldn't find|i don't find", sent):
            out.append(sent[:400])
    return out[:n]


def council_review(answer, messages, model, options=None):
    """Second look at each claim of the answer, as a follow-up question in the same conversation: the model has
    just read the CONTEXT, so Ollama reuses it from its prompt cache and each check costs only a few seconds.
    COUNCIL_MODEL set to another model asks that one instead (it must read the context again: much slower).
    Returns {"model", "verdict", "checked", "issues"} or with "error"."""
    issues, checked = [], 0
    opts = {k: v for k, v in (options or {}).items() if k in ("num_ctx",)}
    opts.update({"temperature": 0, "num_predict": 12})
    try:
        for claim in claims(answer):
            msgs = list(messages) + [{"role": "assistant", "content": answer},
                                     {"role": "user", "content": COUNCIL_ASK.format(claim=claim)}]
            with with_think_fallback({"model": model, "stream": False, "think": False, "format": "json",
                                      "keep_alive": rag.KEEP_ALIVE, "messages": msgs, "options": opts}) as r:
                reply = json.load(r)["message"]["content"]
            checked += 1
            if re.search(r'(?i)"supported"\s*:\s*false', reply):
                issues.append(re.sub(r"\s*\[\d{1,2}\]", "", claim))
        return {"model": model, "verdict": "issues" if issues else "ok", "checked": checked, "issues": issues}
    except Exception as e:
        return {"model": model, "error": str(e)[:150], "checked": checked, "issues": issues}
