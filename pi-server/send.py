#!/usr/bin/env python3
"""Send a Rocket.Chat direct message from the chat page: "send sam: build is ready".

The AI never sends on its own. Two steps:
  1. draft(text)  understands the request without a model (who + what) and finds the person in Rocket.Chat.
  2. send(username, text)  runs only when you click "Send" on the draft card in the chat page.
Works only from this computer (like Plan my day). Uses ROCKETCHAT_URL / _USER_ID / _TOKEN from .env.
"""
import contextlib, json, os, re, sys, time, urllib.parse, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rag, today  # noqa: E402  (Ollama access; Rocket.Chat settings and reader)

_ASK = r"^\s*(?:please\s+|pls\s+|can you\s+|could you\s+)?"
_VERB = r"(?P<verb>send|sent|message|msg|dm|tell|ping|write)\s+"
_MSG = r"(?:a\s+)?(?:(?:chat\s+|direct\s+)?(?:message|msg|dm)\s+)?"
_TAIL = r"[\s:,\-]*(?:on\s+(?:the\s+)?chat\b)?[\s:,\-]*(?:that\s+|saying\s+)?(?P<text>.*)$"
PATTERNS = [
    re.compile(_ASK + _VERB + _MSG + r"(?:to\s+)?@?(?P<to>[^:\n]{3,40}?)\s*(?:on\s+(?:the\s+)?chat)?\s*:\s*(?P<text>.+)$",
               re.I | re.S),                                                                         # sent to Priya Mehta: hi
    re.compile(_ASK + _VERB + _MSG + r"to\s+@?(?P<to>[\w.\-]+)" + _TAIL, re.I | re.S),                 # send (a message) to sam: hi
    re.compile(_ASK + _VERB + r"(?P<text>.+?)\s+to\s+@?(?P<to>[\w.\-]+)(?:\s+on\s+(?:the\s+)?chat)?\s*[.!]?\s*$", re.I | re.S),  # send hi to sam
    re.compile(_ASK + _VERB + _MSG + r"@?(?P<to>[\w.\-]+)\b" + _TAIL, re.I | re.S),                     # tell sam that ...
]
NOT_A_NAME = {"a", "an", "the", "me", "my", "mail", "email", "message", "msg", "it", "this", "that", "him", "her",
              "them", "us", "poem", "story", "code", "summary", "letter", "list", "about", "what", "how", "why"}
EMPTY = {"", "message", "msg", "a message", "dm", "hi?"}
SURE = {"send", "sent", "message", "msg", "dm", "ping"}  # verbs that always mean chat; "tell"/"write" may be ordinary questions


def parse(text):
    """'send sam: hello' → ('send', 'sam', 'hello'); not a send request → None."""
    for p in PATTERNS:
        m = p.match(text.strip())
        if m and m["to"].lower() not in NOT_A_NAME and len(m["to"]) >= 3 and not set(m["to"].lower().split()) & {"what", "how", "why", "about"}:
            body = m["text"].strip().strip('"\'“”').strip()
            if body.split(" ", 1)[0].lower() in _SEPARATOR_WORDS:
                return None  # "ping dev and ask whether …": needs the AI to write the actual message
            return m["verb"].lower(), m["to"], "" if body.lower() in EMPTY else body
    return None


# ── any other wording: the local model reads the request (only when it names one of your chat contacts) ──
HINT = re.compile(r"(?i)\b(send|sent|message|msg|dm|tell|ping|write|ask|inform|remind|reply|notify|text|let\s+\S+\s+know|"
                  r"say|forward|update|check with|confirm with|request)\b")
AI_PROMPT = (
    "You read one request the user typed into their own chat app. Decide if the user wants a chat message sent "
    "to a person. Reply only with JSON: {\"send\": true or false, \"to\": \"the person's name as the user wrote it\", "
    "\"text\": \"the message to send, written from the user to that person, short, same language as the user\"}. "
    "Questions asking YOU for information are send:false.\n"
    "Examples:\n"
    "ask priya if the PR is merged → {\"send\": true, \"to\": \"priya\", \"text\": \"Is the PR merged?\"}\n"
    "let sam know I'll be 10 minutes late → {\"send\": true, \"to\": \"sam\", \"text\": \"I'll be 10 minutes late.\"}\n"
    "remind Maya to share the sales report → {\"send\": true, \"to\": \"Maya\", \"text\": \"Reminder: please share the sales report.\"}\n"
    "check with Ana when she can join the call → {\"send\": true, \"to\": \"Ana\", \"text\": \"When can you join the call?\"}\n"
    "what did priya say yesterday? → {\"send\": false, \"to\": \"\", \"text\": \"\"}\n"
    "did ana reply about the invoice? → {\"send\": false, \"to\": \"\", \"text\": \"\"}")
# Questions to YOU about people ("did vishal reply?", "summarize what dev asked") are never messages to send
QUESTION = re.compile(r"(?i)^\s*(did|does|do|what|who|whom|whose|when|where|why|how|is|are|was|were|has|have|had|"
                      r"which|summari[sz]e|show|list|find|search|explain|read)\b")
_SEPARATOR_WORDS = {"and", "to", "about", "whether", "if", "when", "why", "what", "how"}
_subs_cache = [0.0, []]


def _subs():
    """Your rooms (cached 5 minutes so normal questions stay fast)."""
    if time.time() - _subs_cache[0] > 300:
        _subs_cache[:] = [time.time(), today._rc_get("subscriptions.get").get("update", [])]
    return _subs_cache[1]


def _contact_words():
    out = set()
    for sub in _subs():
        if sub.get("t") == "d" and "," not in (sub.get("fname") or "") + sub.get("name", ""):
            out.update(w for w in re.split(r"[\s._\-]+", (sub.get("fname") or "").lower() + " " + sub.get("name", "").lower())
                       if len(w) >= 3)
    return out


def names_a_contact(text):
    words = {re.sub(r"'s$", "", w) for w in re.findall(r"[\w']+", text.lower())}
    return bool(words & _contact_words())


def _ai(messages, model=None):
    r = rag._post("/api/chat", {"model": model or rag.CHAT_MODEL, "stream": False, "think": False, "format": "json",
                                "keep_alive": rag.KEEP_ALIVE, "messages": messages,
                                "options": {"temperature": 0, "num_predict": 150}})
    return r["message"]["content"]


def ai_parse(text, model=None, ai=_ai):
    """(name, message) understood by the local model, or None. The name must really be in what you typed."""
    try:
        j = json.loads(ai([{"role": "system", "content": AI_PROMPT}, {"role": "user", "content": text}], model))
    except (ValueError, KeyError, TypeError):
        return None
    if not isinstance(j, dict) or j.get("send") is not True:
        return None
    to, body = str(j.get("to") or "").strip().lstrip("@"), str(j.get("text") or "").strip()
    if not to or not any(w in text.lower() for w in to.lower().split() if len(w) >= 3):
        return None  # the model invented a name
    return to, body


def _rc_post(path, payload):
    base = today.secure_url(os.environ["ROCKETCHAT_URL"], "ROCKETCHAT_URL").rstrip("/")
    req = urllib.request.Request(f"{base}/api/v1/{path}", data=json.dumps(payload).encode(), method="POST",
                                 headers={"X-Auth-Token": os.environ["ROCKETCHAT_TOKEN"],
                                          "X-User-Id": os.environ["ROCKETCHAT_USER_ID"],
                                          "Content-Type": "application/json", "User-Agent": "AIEdgeLab/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def people(term, limit=5):
    """People matching `term`: first those you already chat with, then the whole workspace."""
    me, t, found = os.environ.get("ROCKETCHAT_USER_ID"), " ".join(term.lower().lstrip("@").split()), {}
    words = t.split()
    for sub in _subs():
        name, full = sub.get("name", ""), sub.get("fname", "") or ""
        fw = full.lower().split()
        # "sam" → first or last name; "Priya Mehta" / "priya m" → every word starts a word of the full name
        if sub.get("t") == "d" and "," not in full and "," not in name and \
                (name.lower().startswith(t) or all(any(f.startswith(w) for f in fw) for w in words)):
            found.setdefault(name, full or name)
    if len(found) < limit:
        try:
            for u in today._rc_get("users.autocomplete", {"selector": json.dumps({"term": t})}).get("items", []):
                if u.get("_id") != me and u.get("username"):
                    found.setdefault(u["username"], u.get("name") or u["username"])
        except Exception:
            pass  # workspace search not allowed: your DM contacts are enough
    def rank(item):  # exact username / first or last name before "starts with" matches; bots last
        u, n = item[0].lower(), n_words(item[1])
        return (u.endswith("bot") or "bot" in n, not (u == t or t in n or " ".join(n) == t), u)
    n_words = lambda full: full.lower().split()
    return [{"username": u, "name": n} for u, n in sorted(found.items(), key=rank)[:limit]]


def ready():
    return all(os.environ.get(k) for k in ("ROCKETCHAT_URL", "ROCKETCHAT_USER_ID", "ROCKETCHAT_TOKEN"))


def draft(text, model=None, lock=None, ai=_ai):
    """{'match': False} → not a send request (answer it normally); else a draft or an 'error' to show."""
    p, by_ai = parse(text), False
    if not p:
        if QUESTION.match(text) or not (ready() and HINT.search(text) and names_a_contact(text)):
            return {"match": False}
        with lock or contextlib.nullcontext():
            g = ai_parse(text, model, ai)
        if not g:
            return {"match": False}
        p, by_ai = ("ai",) + g, True
    verb, to, body = p
    if not ready():
        return {"match": True, "error": "To send chat messages, set ROCKETCHAT_URL, ROCKETCHAT_USER_ID and "
                                        "ROCKETCHAT_TOKEN in .env, then make restart."}
    found = people(to)
    if not found:
        return {"match": False} if verb not in SURE else {"match": True, "error": f"No one called “{to}” found in chat."}
    if not body:
        return {"match": True, "error": f"What should I send to {found[0]['name']}? For example: send {to}: hello"}
    return {"match": True, "to": found, "text": body, "by_ai": by_ai}


def send(username, text):
    if not ready():
        raise RuntimeError("Rocket.Chat is not set in .env")
    if not re.fullmatch(r"[\w.\-]+", username or "") or not text.strip():
        raise ValueError("need a username and a message")
    r = _rc_post("chat.postMessage", {"channel": "@" + username, "text": text.strip()[:4000]})
    if not r.get("success"):
        raise RuntimeError(r.get("error") or "Rocket.Chat refused the message")
    return {"ok": True, "to": username, "url": f"{os.environ['ROCKETCHAT_URL'].rstrip('/')}/direct/{r['message']['rid']}"}
