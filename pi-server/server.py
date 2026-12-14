#!/usr/bin/env python3
"""Edge Lab server (stdlib only, Python 3.8+). Run on laptop or Pi: python3 server.py

  GET  /            browser chat page (chat.html)
  GET  /api/tags    list models (proxied to Ollama)
  POST /api/chat    streaming chat (proxied to Ollama) - used by the browser page
  POST /ask         simple ESP32 endpoint: {"q": "..."} -> {"a": "..."}

Limited-hardware protections:
  - RAM guard: refuses to load a model that would leave less than MIN_FREE_MB free (no freezing/swap storms)
  - chat history trimmed to the last MAX_HISTORY messages (prompt time stays flat in long chats)
  - one generation at a time (a second request waits instead of doubling RAM/CPU)
"""
import json, urllib.parse, os, re, sys, threading, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rag  # noqa: E402  (local file rag.py)
import web  # noqa: E402  (local file web.py: optional internet search)
import live  # noqa: E402  (weather, currency, crypto, time: free live data)
import notes, official  # noqa: E402  (notes to yourself; official version/support facts)
import send, settings, today  # noqa: E402  (local file today.py: to-do list from mail/calendar/notes)

OLLAMA = os.environ.get("OLLAMA_URL", "http://localhost:11434")
MODEL = os.environ.get("MODEL", "qwen3:1.7b")
SYSTEM = os.environ.get("SYSTEM", "You are a voice assistant on a small device. Answer in 1-2 short sentences.")
PORT = int(os.environ.get("PORT", "8080"))
from ram import MIN_FREE_MB, ram_need_mb  # noqa: E402  (shared with make fit)
import access, accounts  # noqa: E402
import calc  # noqa: E402  (exact maths: interest, EMI, percent, arithmetic, equations; never the model's arithmetic)
MAX_HISTORY = int(os.environ.get("MAX_HISTORY", "6"))         # chat messages sent per request
CHAT_MAX_TOKENS = int(os.environ.get("CHAT_MAX_TOKENS", "400"))
CHAT_SYSTEM = os.environ.get("CHAT_SYSTEM", "You are a careful, honest assistant. Reply in the same language as the user; "
                             "if unclear, reply in English. Give the direct, correct answer first, then a few useful details "
                             "only if they help. State only facts you are sure of: never invent names, dates, numbers, quotes "
                             "or sources. If you do not know, or the answer may have changed after your training, say so "
                             "plainly instead of guessing. For health, legal or money questions give the safe general answer "
                             "and the main caution. For maths, write the formula first, then each step with its "
                             "numbers. Be concise.")
CHAT_TEMPERATURE = float(os.environ.get("CHAT_TEMPERATURE", "0"))  # plain chat (no docs/web): 0 = its surest answer every time
THINK_MAX_TOKENS = int(os.environ.get("THINK_MAX_TOKENS", "1500"))
# questions about news, prices, weather, "today"/"latest" use the internet even when its chip is off (0 = only when ticked)
AUTO_WEB = os.environ.get("AUTO_WEB", "1") == "1"
# "internet" ticked: after the answer, numbers/versions are checked against the sources and a second model
# (the council) reviews the answer. COUNCIL=0 turns the model review off (the number check always runs).
COUNCIL = os.environ.get("COUNCIL", "1") == "1"
MARKET_SITES = ["www.moneycontrol.com", "economictimes.indiatimes.com", "www.livemint.com", "www.business-standard.com",
                "www.sebi.gov.in", "www.nseindia.com"]  # market news: these first, then the open web
COUNCIL_MODEL = os.environ.get("COUNCIL_MODEL", "")  # empty = the answering model (fast: reuses its prompt cache)
KEEPALIVE_S = float(os.environ.get("KEEPALIVE_S", "10"))  # proxies (Codespaces, nginx) drop quiet connections
TODAY_ALLOW_LAN = os.environ.get("TODAY_ALLOW_LAN") == "1"  # "Today" reads your mail: this computer only by default  # "think" mode: reasoning + answer
CHAT_HTML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chat.html")
LOGIN_HTML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "login.html")
OPEN_PATHS = {"/login", "/api/me", "/api/login", "/api/signup", "/api/logout"}  # usable before signing in
GEN_LOCK = threading.Lock()


def ollama(path, body=None, timeout=600):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(OLLAMA + path, data, {"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=timeout)


def ollama_json(path, body=None):
    with ollama(path, body, timeout=15) as r:
        return json.load(r)


def mem_available_mb():
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except OSError:
        pass
    return None  # not Linux: guard disabled


_SIZES_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".run", "model_ram.json")


def _seen_sizes(loaded=()):
    """RAM each model really used when Ollama last had it loaded (disk size can be far off: qwen3.5 ships
    image weights it never loads for text). Remembered in .run/ so a restart keeps it."""
    try:
        seen = json.load(open(_SIZES_FILE))
    except (OSError, ValueError):
        seen = {}
    new = {m["name"]: m["size"] for m in loaded if m.get("size")}
    if new and any(seen.get(k) != v for k, v in new.items()):
        seen.update(new)
        try:
            os.makedirs(os.path.dirname(_SIZES_FILE), exist_ok=True)
            with open(_SIZES_FILE, "w") as f:
                json.dump(seen, f)
        except OSError:
            pass
    return seen


def ram_check(model):
    """None if OK, else a human-readable reason. Already-loaded models are always OK."""
    free = mem_available_mb()
    if free is None:
        return None
    loaded = ollama_json("/api/ps").get("models", [])
    seen = _seen_sizes(loaded)
    names = {m["name"] for m in loaded}
    if model in names or model + ":latest" in names:
        return None
    sizes = {m["name"]: m["size"] for m in ollama_json("/api/tags").get("models", [])}
    size = sizes.get(model) or sizes.get(model + ":latest")
    if size is None:
        return f"Model '{model}' is not downloaded. Run: ollama pull {model}"
    need = ram_need_mb(seen.get(model) or seen.get(model + ":latest") or size)
    # Ollama keeps at most OLLAMA_MAX_LOADED_MODELS: when full it unloads one, and that RAM comes back
    if loaded and len(loaded) >= int(os.environ.get("OLLAMA_MAX_LOADED_MODELS") or 2):
        free += int(min(m.get("size", 0) for m in loaded) / 1e6)
    if free - need < MIN_FREE_MB:
        return (f"Not enough free RAM for {model}: needs ~{need} MB, {free} MB available "
                f"(keeping {MIN_FREE_MB} MB for the system). Close some apps or pick a smaller model.")
    return None


def with_think_fallback(body):
    """Some models reject the 'think' flag: retry without it."""
    try:
        return ollama("/api/chat", body)
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="ignore")
        if "think" in msg.lower() and "think" in body:
            body = dict(body)
            body.pop("think")
            return ollama("/api/chat", body)
        raise RuntimeError(msg or str(e))


def now_note():
    """Models have no clock: give them the local date and time."""
    return time.strftime("Current local date and time: %A, %d %B %Y, %H:%M (%Z).")


_FOLLOW_UP = re.compile(r"(?i)\b(it|its|it's|that|this|those|these|they|them|their|he|she|him|her|there|"
                        r"same|above|previous|more|else|also|what about|how about|and why|why not)\b")


def is_follow_up(question):
    """Does the question refer back to the conversation? Short or pronoun-led questions usually do."""
    words = re.sub(r"\b[A-Z]{2,}\b", "", question)  # "IT security", "US office" are not pronouns
    return len(question.split()) <= 4 or bool(_FOLLOW_UP.search(words))


# ── follow-ups: "and TCS?", "what about its target price?", "and tomorrow?" get the subject of the previous
#    question filled in (no model, ~0 s), so live data, news and searches know what "it" is ──
_NEW_SUBJECT = re.compile(r"(?i)^\W*(?:and|what about|how about|same for|also|now|then|ok(?:ay)?,? (?:and|now)|"
                          r"compare (?:it |this )?(?:with|to)|vs\.?|versus)\s+(?:for\s+)?(?P<name>[^?]{2,40}?)\W*$")
_PRONOUN = re.compile(r"(?i)\b(it|its|it's|this|that|them|their|same|this stock|this company|the stock|the company|"
                      r"there|here)\b")
_TIME_ONLY = re.compile(r"(?i)^\W*(?:and|what about|how about)?\s*(today|tomorrow|tonight|this week(?:end)?|now)\W*$")


LIVE_CARD = re.compile(r"52-week range|\(now, \d\d:\d\d local time\)|European Central Bank reference rate|"
                       r"\*\*Top headlines\*\*|24 h change|this computer's clock")


def _prev_question(msgs, depth=0):
    """The user's previous real question (not a greeting or a note) in this chat, itself resolved when it was a
    follow-up too ("Canara Bank price" → "its target?" → "and TCS?" still knows it is about stocks)."""
    users = [i for i, m in enumerate(msgs) if m.get("role") == "user"][:-1]
    for i in reversed(users[-4:]):
        q = msgs[i]["content"]
        if not small_talk(q) and not notes.parse(q):
            return resolve_follow_up(q, msgs[:i + 1], depth + 1) if depth < 3 else q
    return ""


def resolve_follow_up(q, msgs, depth=0):
    """Rewrite a follow-up into a full question using the previous one; returns q unchanged otherwise."""
    prev = _prev_question(msgs, depth)
    if not prev or len(q) > 120:
        return q
    if live.detect(q) and not _PRONOUN.search(q):
        return q  # already names its own subject ("TCS share price")
    try:
        k = live.detect(prev)
    except Exception:
        k = None
    new = _NEW_SUBJECT.match(q)
    if new and (_PRONOUN.search(new["name"]) or _TIME_ONLY.match(q)):
        new = None  # "what about its target price?", "and tomorrow?": same subject, not a new one
    if k and k[0] == "movers":  # "deep check and give me the top 5": the same market list, with its wording
        return q if live.detect(q) else f"{prev} ({q.strip()})"
    if k and k[0] in ("stock", "weather", "time", "crypto") and k[1]:
        subject = k[1]
        if new:  # "and TCS?" → the previous question about TCS
            name = new["name"].strip()
            out = re.sub(re.escape(subject), name, prev, count=1, flags=re.I)
            if out == prev:  # subject came from a shortcut (index alias): ask the same kind of thing
                out = {"stock": f"{name} stock analysis", "weather": f"weather in {name}", "time": f"time in {name}",
                       "crypto": f"{name} price"}[k[0]]
            return out
        if _TIME_ONLY.match(q) and k[0] == "weather":  # "and tomorrow?"
            return f"weather in {subject} {_TIME_ONLY.match(q)[1]}"
        if _PRONOUN.search(q) or len(q.split()) <= 5:  # "what about its target price?"
            prefix = {"stock": f"{subject} stock", "weather": f"weather in {subject}", "time": f"time in {subject}",
                      "crypto": subject}[k[0]]
            return f"{prefix}: {q}"
        return q
    if new and len(new["name"].split()) <= 4:  # docs / web: "and React?" after "latest Drupal version?"
        topic = official.topic_sites(prev) and next((w for w in re.findall(r"[A-Za-z][\w.]+", prev)
                                                    if official.topic_sites(w)), None)
        if topic:
            # "Drupal 11" → "React": the old topic's version number goes too
            return re.sub(re.escape(topic) + r"(?:\s+\d+(?:\.\d+)*)?", new["name"].strip(), prev, count=1, flags=re.I)
    return q


_FUTURE_RESULT = re.compile(r"(?i)\b(won|wins|win|winner|winners|champions?|results?|outcome|happened|scored?|"
                            r"final score|who (?:was|became|got)|elected)\b")


_SEARCH_FOLLOW = re.compile(r"(?i)^\W*(?:and|or|but|per|in|for|with|what\s+about|how\s+about|then|so|also|"
                            r"monthly|yearly|daily)\b")


def search_topic(q, msgs):
    """What to search for: a follow-up ("per month?", "and its price?") gets the previous question in front, so the
    web search is about the conversation, not about the bare words."""
    words = re.sub(r"\b[A-Z]{2,}\b", "", q)
    if len(q.split()) > 8 or not (_SEARCH_FOLLOW.search(q) or _FOLLOW_UP.search(words)):
        return q
    prev = _prev_question(msgs)
    return f"{prev} {q.strip()}" if prev and prev.strip() != q.strip() else q


_STOP = set("""the a an and or but of to in on for with at by from as is are was were be been it its this that these those
what which who whom whose when where why how do does did can could should would will shall may might must i you he she we
they me my your our their please tell let know about any some more most also just than then there here not no yes
give show find get make want need much many per""".split())
_GENERIC = set("""day days daily week weeks weekly month months monthly year years yearly annual time today now number
amount total price cost value""".split())  # in almost every page: say nothing about the topic


def on_topic(question, ctx):
    """Do the sources talk about the question at all? At least half of its content words must appear in them."""
    words = {w for w in re.findall(r"[a-z]{3,}", question.lower()) if w not in _STOP and w not in _GENERIC}
    words |= {w.lower() for w in re.findall(r"\b[A-Z]{2,}\b", question)}  # FD, EMI, GST, SBI
    if not words or not ctx:
        return True
    hay = ctx.lower()
    return sum(bool(re.search(r"\b" + re.escape(w), hay)) for w in words) * 2 >= len(words)


def future_result(q):
    """"Who won the World Cup 2030?" asked in 2026: an honest instant answer instead of an invented result."""
    years = [int(y) for y in re.findall(r"\b(20\d\d|21\d\d)\b", q)]
    year, now = (max(years) if years else 0), time.localtime().tm_year
    if year <= now or not _FUTURE_RESULT.search(q):
        return None
    return (f"That hasn't happened yet: today is {time.strftime('%d %B %Y')}, and {year} is still in the future, "
            f"so nobody knows the result. I can tell you what is planned for it (dates, hosts, schedule) if you like.")


def as_of(stamp=None):
    """'Tue 8 Dec, 19:40': when the internet data was read (or the live service's own time)."""
    return stamp or time.strftime("%a %d %b, %H:%M").replace(" 0", " ")


def build_context(question, use_docs, use_web, auto_web=False, deep=False):
    """Context from your docs and/or the web. Returns (ctx or None, sources, instructions, info).
    auto_web: search the internet too when your docs found nothing (info["auto"] then says it did).
    deep ("internet" ticked): official sources first (versions, support dates, the project's own docs site),
    and the top pages read in full."""
    parts, sources, hits, info = [], [], [], {}
    if use_docs:
        ctx, hits = rag.context(question)
        if ctx:
            parts.append(ctx)
            sources += sorted({h["src"] for h in hits})
        else:
            sources.append("(your docs: nothing related)" if rag._load() else "(no doc index: run make index)")
    if auto_web and not use_web and not hits:
        use_web = info["auto"] = True
    n, sites, early, th = len(hits), [], {}, None
    if use_web and deep and not official.company_name(question):
        # no company to look up first: search the topic's official sites while the official facts load
        def search_early():
            try:
                early["web"] = web.context(question, start=n + 2, limit=2 if hits else 3, deep=True,
                                           sites=official.topic_sites(question))
            except RuntimeError as e:
                early["error"] = e
        th = threading.Thread(target=search_early, daemon=True)
        th.start()
    if use_web and deep:
        lines, srcs, sites = official_facts(question)
        if lines:
            n += 1
            hosts = ", ".join(dict.fromkeys(urllib.parse.urlparse(u).hostname.replace("www.", "") for u in srcs))
            parts.append(f"[{n}] (official: {hosts})\n" + "\n".join(lines))
            sources += srcs[:1]  # one number for the whole official block
            info["official"] = srcs
    if use_web:
        try:
            # your docs already matched: 2 web results are enough (each one costs ~3 s of reading on a CPU)
            if th:
                th.join(30)
                if "error" in early:
                    raise early["error"]
                wctx, results = early.get("web") or ("", [])
                if wctx and n == len(hits):  # no official block after all: number the web results from n + 1
                    wctx = re.sub(r"(?m)^\[(\d{1,2})\]", lambda m: f"[{int(m[1]) - 1}]", wctx)
            else:
                wctx, results = web.context(question, start=n + 1, limit=2 if hits else (3 if deep else None), deep=deep,
                                            sites=sites)
            info["asof"] = as_of()
            if wctx:
                parts.append(wctx)
                sources += [r["url"] for r in results if r["snippet"]]
                if any(r.get("older") for r in results):
                    sources.append("(nothing that recent online: older pages used)")
            else:
                sources.append("(web: no results)")
        except RuntimeError as e:
            sources.append(f"(web search failed: {e})")
    instructions = rag.WEB_INSTRUCTIONS if use_web else rag.INSTRUCTIONS
    if not parts:
        return None, sources, instructions, info
    return now_note() + "\n\n" + "\n\n".join(parts), sources, instructions, info


def official_facts(q, company_name=None):
    """Research mode: (fact lines, sources, official sites to search first) from versions/support data,
    the topic's official docs sites and, for a company, Wikidata plus the company's own website."""
    out = {"facts": ([], []), "co": None}

    def facts():
        try:
            out["facts"] = official.facts(q)
        except Exception:
            pass

    def co():
        try:
            name = company_name or official.company_name(q)
            out["co"] = official.company(name) if name else None
        except Exception:
            pass
    threads = [threading.Thread(target=f, daemon=True) for f in (facts, co)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(15)
    lines, srcs = list(out["facts"][0]), list(out["facts"][1])
    sites = official.topic_sites(q)
    if out["co"]:
        lines, srcs = out["co"][0] + lines, out["co"][1] + srcs
        if out["co"][2]:
            sites = [out["co"][2]] + sites
    return lines, srcs, sites[:3]


def _headlines(q):
    try:
        return web.headlines(q)
    except RuntimeError:
        return []  # search failed: the normal path reports it


# small talk gets a friendly instant reply: no model, no document or web search
_HELLO = r"(?:hi+|hello+|hey+|hiya|helo|hlo|howdy|namaste|namaskar|yo|greetings|good (?:morning|afternoon|evening|day))"
_NAME = r"(?:\s+(?:there|all|everyone|buddy|bot|assistant|ai))?"
SMALL_TALK = [
    (re.compile(rf"(?i)^\W*{_HELLO}{_NAME}\W*(?:how are (?:you|u)|how r u|how's it going)\W*$"),
     "{hello}! I'm doing great, thank you for asking. 😊 I hope you're doing well too. How may I help you today?"),
    (re.compile(rf"(?i)^\W*{_HELLO}{_NAME}\W*$"),
     "{hello}! 👋 Welcome, it's nice to hear from you. I hope you're doing well. How may I help you today?"),
    (re.compile(r"(?i)^\W*(?:how are (?:you|u)|how r u|how's it going|how do you do|what'?s up|wassup|sup)\W*$"),
     "I'm doing great, thank you for asking! 😊 I hope you're doing well too. How may I help you today?"),
    (re.compile(r"(?i)^\W*(?:thanks?(?: you)?(?: so much| a lot| very much)?|thx|ty|thank u|great,? thanks?)\W*$"),
     "You're most welcome! 😊 I'm glad I could help. Is there anything else I can do for you?"),
    (re.compile(r"(?i)^\W*(?:ok(?:ay)?|cool|nice|great|good|fine|i'?m (?:fine|good|ok|well)|all good)\W*$"),
     "Wonderful! 😊 Please let me know whenever you need anything. I'm happy to help."),
    (re.compile(r"(?i)^\W*(?:good ?night|gn)\W*$"), "Good night! 🌙 Rest well, and I'll be here whenever you need me."),
    (re.compile(r"(?i)^\W*(?:bye+|goodbye|see (?:you|ya)|cya|tata)\W*$"),
     "Goodbye, and thank you for stopping by! 👋 Have a wonderful day."),
]


def small_talk(q):
    """Friendly reply to 'Hi', 'hello how are you', 'thanks', 'bye'… or None for a real question."""
    if len(q) > 60:
        return None
    for rx, reply in SMALL_TALK:
        if rx.match(q.strip()):
            h = time.localtime().tm_hour
            m = re.search(r"(?i)good (morning|afternoon|evening|day)", q)
            part = m[1].lower() if m else "morning" if 4 <= h < 12 else "afternoon" if h < 17 else "evening"
            return reply.format(hello=f"Good {part}" if m or 4 <= h else "Hello")
    return None


RESEARCH_INSTRUCTIONS = (" The [official] extract is the source of truth for versions, release and support dates: "
                         "use it over web pages. For code, follow the official documentation in the CONTEXT and the "
                         "project's coding standards, name the version it is for, and do not use APIs the CONTEXT marks "
                         "as deprecated or removed.")
CODE_MAX_TOKENS = int(os.environ.get("CODE_MAX_TOKENS", "700"))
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


def live_answer(q, use_web):
    """Weather / currency / crypto / time from a live service, or None. Network trouble → None (web search instead)."""
    if not (use_web or AUTO_WEB) and not live.CLOCK.search(q):
        return None
    try:
        return live.lookup(q)
    except Exception:
        return None


def ask(q):
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": q + "\n\n(" + now_note() + ")"}]
    options = {"num_predict": 120}
    use_docs, use_web = os.environ.get("RAG") == "1", os.environ.get("WEB") == "1"
    hi = small_talk(q)
    if hi:
        return re.sub(r"[^\x00-\x7f]", "", hi).replace("  ", " ").strip()  # ESP32 screen: no emoji
    lv = live_answer(q, use_web)
    if lv and not lv.get("think"):
        return lv["answer"].replace("**", "")
    if use_docs or use_web:  # ESP32 answers from your docs and/or the web
        ctx, _, instructions, _ = build_context(q, use_docs, use_web)
        if ctx:
            messages = rag.build_messages(q, ctx, instructions=instructions)
            options = dict(rag.GEN_OPTIONS, num_predict=120)
    problem = ram_check(MODEL)
    if problem:
        raise RuntimeError(problem)
    with GEN_LOCK, with_think_fallback({"model": MODEL, "stream": False, "think": False, "keep_alive": rag.KEEP_ALIVE,
                                        "messages": messages, "options": options}) as r:
        return json.load(r)["message"]["content"].strip()


_warm = {"model": None, "want": None}


def warm(model=None, web=False):
    """Load the model and let it read the fixed instructions now, so the first real question skips both
    (Ollama reuses an identical prompt start from its cache). Runs in the background; the latest request wins."""
    _warm["want"] = (model or MODEL, web)

    def run():
        with GEN_LOCK:  # waits while an answer is being written, never interrupts it
            want = _warm["want"]
            if not want or _warm["model"] == want:
                return
            model, web = want
            try:
                if ram_check(model):
                    return
                msgs = rag.build_messages("ping", "(none)", (), rag.WEB_INSTRUCTIONS + RESEARCH_INSTRUCTIONS if web else rag.INSTRUCTIONS)
                with ollama("/api/chat", {"model": model, "stream": False, "think": False, "keep_alive": rag.KEEP_ALIVE,
                                          "messages": msgs, "options": {"num_predict": 1}}, timeout=300) as r:
                    r.read()
                rag.embed(["warm"], "search_query: ")  # embedding model too (doc search)
                _warm["model"] = want
            except Exception:
                pass
    threading.Thread(target=run, daemon=True).start()


# what a client may pass on to Ollama: no keep_alive / format / raw prompts, and a context the RAM guard allows
ALLOWED_OPTIONS = {"temperature", "top_p", "top_k", "min_p", "num_predict", "num_ctx", "seed", "repeat_penalty",
                   "repeat_last_n", "presence_penalty", "frequency_penalty", "stop"}
MAX_NUM_CTX = int(os.environ.get("MAX_NUM_CTX", "8192"))
MAX_NUM_PREDICT = int(os.environ.get("MAX_NUM_PREDICT", "4096"))


def clean_options(options):
    """Client options → only the known ones, numbers capped (a huge num_ctx would get past the RAM guard)."""
    out = {k: v for k, v in (options if isinstance(options, dict) else {}).items() if k in ALLOWED_OPTIONS}
    for k, cap in (("num_ctx", MAX_NUM_CTX), ("num_predict", MAX_NUM_PREDICT)):
        if k in out:
            try:
                out[k] = max(1, min(int(out[k]), cap))
            except (TypeError, ValueError):
                out.pop(k)
    return out


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    timeout = 120  # a client that stops sending its request is dropped (socket timeout)

    def _send(self, code, payload, ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _err(self, code, msg):
        return self._send(code, (json.dumps({"error": msg}) + "\n").encode())

    def _gate(self):
        """Host check (DNS rebinding), then who is asking: a signed-in account, an API client with the
        ACCESS_TOKEN header, or a script on this computer. False = already answered."""
        self.user = None
        if not access.host_ok(access.request_host(self.headers)):
            self._err(403, "Unknown host name. Open the chat at http://localhost:%d or this computer's address, "
                           "or add the name to ALLOWED_HOSTS in .env." % PORT)
            return False
        path = self.path.split("?")[0]
        if path in OPEN_PATHS or path.startswith("/fonts/"):
            self.user = accounts.session_user(accounts.cookie(self.headers))
            return True
        if accounts.ACCOUNTS:
            self.user = accounts.session_user(accounts.cookie(self.headers))
            hdr = self.headers.get("X-Token") or (self.headers.get("Authorization") or "")[7:]
            script = self.local() and not self.headers.get("Origin") and not self.headers.get("Cookie") \
                and path not in ("/", "/index.html")  # curl, make ask, tests on this computer: no browser
            if self.user or access.token_ok(hdr) or script:
                return True
        elif access.authorized(self.client_address[0], self.headers):
            return True
        if self.command == "GET" and path in ("/", "/index.html"):
            self.send_response(303)
            self.send_header("Location", "/login")
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self._err(401, "Please log in first (open the chat page), or send the X-Token header.")
        return False

    def owner(self):
        """Plan my day, notes, sending and Connections use this computer's mail and chat accounts: with
        accounts on, only the owner (the first account) may use them."""
        return not accounts.ACCOUNTS or bool(self.user and self.user.get("admin"))

    def _json_body(self, raw):
        try:
            b = json.loads(raw)
            return b if isinstance(b, dict) else {}
        except ValueError:
            return {}

    def _send_cookie(self, code, obj, cookie):
        payload = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Set-Cookie", cookie)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def me(self):
        u = self.user
        return {"accounts": accounts.ACCOUNTS, "user": u["name"] if u else None, "admin": bool(u and u.get("admin")),
                "signup": accounts.signup_open(), "first": accounts.ACCOUNTS and not accounts.has_users()}

    def account_api(self, raw):
        """Sign up, log in, log out, password, and the signed-in account's chats."""
        path = self.path.split("?")[0]
        if not self.same_site():
            return self._err(403, "Only the chat page itself may do this. (" + access.seen(self.headers) + ")")
        b = self._json_body(raw)
        try:
            if path in ("/api/signup", "/api/login"):
                if not accounts.ACCOUNTS:
                    return self._err(404, "Accounts are off (ACCOUNTS=0 in .env).")
                if path == "/api/signup":
                    rec = accounts.signup(b.get("username"), b.get("password"))
                else:
                    rec = accounts.login(b.get("username"), b.get("password"), self.client_address[0])
                    if not rec:
                        return self._err(401, "Wrong username or password.")
                self.user = rec
                return self._send_cookie(200, self.me(), accounts.set_cookie(accounts.new_session(rec["name"]),
                                                                            secure=access.https(self.headers)))
            if path == "/api/logout":
                accounts.end_session(accounts.cookie(self.headers))
                self.user = None
                return self._send_cookie(200, self.me(), accounts.set_cookie("", 0))
            if not self.user:
                return self._err(401, "Please log in first.")
            if path == "/api/password":
                accounts.change_password(self.user["name"], b.get("old", ""), b.get("new", ""))
                return self._send_cookie(200, {"ok": True}, accounts.set_cookie(accounts.new_session(self.user["name"]),
                                                                               secure=access.https(self.headers)))
            if path == "/api/chats/save":
                accounts.save_chat(self.user, b.get("chat"))
            elif path == "/api/chats/delete":
                if b.get("all"):
                    accounts.delete_all_chats(self.user)
                else:
                    accounts.delete_chat(self.user, str(b.get("id", "")))
            elif path == "/api/chats/import":
                return self._send(200, json.dumps({"ok": True, "added": accounts.import_chats(self.user, b.get("chats"))}).encode())
            else:
                return self._err(404, "unknown")
            return self._send(200, b'{"ok": true}')
        except PermissionError as e:
            return self._err(429, str(e))
        except ValueError as e:
            return self._err(400, str(e))

    def login(self, raw=None):
        msg = ""
        if raw is not None:
            token = urllib.parse.parse_qs(raw.decode("utf-8", "replace")).get("token", [""])[0]
            if access.token_ok(token):
                self.send_response(303)
                self.send_header("Location", "/")
                self.send_header("Set-Cookie", f"{access.COOKIE}={urllib.parse.quote(token)}; Path=/; HttpOnly; "
                                               "SameSite=Strict; Max-Age=2592000")
                self.send_header("Content-Length", "0")
                return self.end_headers()
            msg = '<p style="color:#b00">Wrong token.</p>'
        return self._send(200 if raw is None else 401, access.LOGIN_PAGE.replace("{msg}", msg).encode(),
                          "text/html; charset=utf-8")

    def do_GET(self):
        if not self._gate():
            return
        if self.path.split("?")[0] == "/login":
            if accounts.ACCOUNTS:
                with open(LOGIN_HTML, "rb") as f:
                    return self._send(200, f.read(), "text/html; charset=utf-8")
            return self.login()
        if self.path == "/api/me":
            return self._send(200, json.dumps(self.me()).encode())
        if self.path == "/api/chats":
            if not self.user:
                return self._err(401, "Please log in first.")
            return self._send(200, json.dumps(accounts.chats(self.user)).encode())
        if self.path in ("/", "/index.html"):
            with open(CHAT_HTML, "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        m = re.fullmatch(r"/fonts/([\w.-]+\.woff2)", self.path)
        if m:  # optional local font (e.g. Inter): the page stays offline-capable
            f = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts", m[1])
            if os.path.isfile(f):
                with open(f, "rb") as fh:
                    return self._send(200, fh.read(), "font/woff2")
            return self.send_error(404)
        if self.path == "/api/tags":
            try:
                with ollama("/api/tags", timeout=15) as r:
                    tags = json.load(r)
                tags["recommended"] = MODEL  # the .env model (chosen by make fit): marked "recommended" in the page
                return self._send(200, json.dumps(tags).encode())
            except Exception as e:
                return self._err(502, str(e))
        if self.path == "/api/today/status":
            own = self.owner()
            return self._send(200, json.dumps({"configured": today.configured(), "local": self.local() and own,
                                               "allowed": own and (self.local() or TODAY_ALLOW_LAN) and self.same_site()}).encode())
        if self.path == "/api/settings":
            if not self.local() or not self.owner():
                return self._err(403, "Connections can only be changed on this computer.")
            return self._send(200, json.dumps(settings.view()).encode())
        if self.path == "/health":
            return self._send(200, json.dumps({"ok": True, "model": MODEL, "free_mb": mem_available_mb()}).encode())
        self.send_error(404)

    def do_POST(self):
        if not self._gate():
            return
        n = access.body_length(self.headers)
        if n is None:
            return self._err(413, f"Request too big (limit {access.MAX_BODY // 1000} KB) or bad Content-Length.")
        raw = self.rfile.read(n) or b"{}"
        if self.path == "/login" and not accounts.ACCOUNTS:
            return self.login(raw)
        if self.path in ("/api/signup", "/api/login", "/api/logout", "/api/password") or self.path.startswith("/api/chats/"):
            return self.account_api(raw)
        if self.path == "/ask":
            try:
                out, code = {"a": ask(json.loads(raw).get("q", ""))}, 200
            except Exception as e:
                out, code = {"error": str(e)}, 503
            return self._send(code, json.dumps(out).encode())
        if self.path == "/api/chat":
            return self.chat(raw)
        if self.path == "/api/today":
            return self.today(raw)
        if self.path == "/api/settings":
            return self.save_settings(raw)
        if self.path == "/api/warm":  # the chat page calls this when you pick a model
            try:
                b = json.loads(raw)
                warm(str(b.get("model") or MODEL), bool(b.get("web")))
            except (ValueError, AttributeError):
                return self._err(400, "bad JSON")
            return self._send(200, b'{"ok": true}')
        if self.path in ("/api/send/draft", "/api/send"):
            return self.send_msg(raw, final=self.path == "/api/send")
        self.send_error(404)

    def chat(self, raw):
        sources, check_ctx, card, council, check_q = None, None, "", False, ""
        try:
            got = json.loads(raw)
            # only what the chat needs goes on to Ollama (no keep_alive forever, no other endpoints' fields)
            body = {"model": str(got.get("model") or MODEL),  # no model named (API clients): the .env default
                    "messages": got.get("messages") if isinstance(got.get("messages"), list) else [],
                    "stream": got.get("stream", True) is not False, "keep_alive": rag.KEEP_ALIVE,
                    "think": bool(got.get("think")),  # qwen3 reasons silently unless told not to: slow, empty answers
                    "rag": bool(got.get("rag")), "web": bool(got.get("web")), "options": clean_options(got.get("options"))}
            opts = body["options"]
            opts.setdefault("num_predict", THINK_MAX_TOKENS if body.get("think") else CHAT_MAX_TOKENS)
            msgs = [m for m in body.get("messages", []) if m.get("role") in ("system", "user", "assistant")]
            last = next((m["content"] for m in reversed(msgs) if m["role"] == "user"), "")
            use_docs, use_web = body.pop("rag", False), body.pop("web", False)
            no_results_note, info = "", {}
            nt = notes.parse(last)
            if nt:  # "note: …" / "show my notes": private, this computer only (like Plan my day)
                if not ((self.local() or TODAY_ALLOW_LAN) and self.same_site() and self.owner()):
                    return self._direct("Notes are private: only the owner's account, on the computer running AI Edge Lab "
                                        "(TODAY_ALLOW_LAN=1 in .env allows your network).", [], {"live": "notes"})
                return self._direct(notes.reply(*nt), [], {"live": "notes"})
            hi = small_talk(last)
            if hi:
                return self._direct(hi, [], {"live": "greeting"})
            earlier = [m["content"] for m in msgs if m["role"] == "user"][:-1]
            exact = calc.answer(last, earlier)  # maths and money: computed by code, exact, ~0 s
            if exact:
                return self._direct(exact["answer"], [], {"live": "calc"})
            if calc.is_word_problem(last) and not use_docs and not live.detect(last) and not web.needs_web(last):
                worked = self.word_problem(last, body.get("model", MODEL))
                if worked:
                    return self._direct(worked, [], {"live": "calc"})
            asked, last = last, resolve_follow_up(last, msgs)
            understood = {"understood": last} if last != asked else {}
            fut = future_result(last)
            if fut:  # small models invent results of future events: never let them guess
                return self._direct(fut, [], {"live": "honest", **understood})
            lv = live_answer(last, use_web)
            if lv and lv.get("source"):
                info = {"asof": as_of(lv.get("asof")), "auto": not use_web, "live": lv["kind"]}
            info.update(understood)
            if lv and not lv.get("think"):  # exact numbers straight from the service: no model needed, ~1 s
                return self._direct(lv["answer"], [lv["source"]] if lv.get("source") else [], info)
            news = [] if lv or not (use_web or AUTO_WEB) else _headlines(last)
            if news:  # "top news today": the headlines themselves, exact and in ~2 s (no model)
                lines = [f"**Top headlines** ({len(news)})"] + [
                    f"{i}. {r['title']} — {urllib.parse.urlparse(r['url']).hostname.replace('www.', '')} [{i}]"
                    for i, r in enumerate(news, 1)]
                return self._direct("\n".join(lines), [r["url"] for r in news],
                                    {"asof": as_of(), "auto": not use_web, "live": "news", **understood})
            if lv:  # "should I take an umbrella?": the model reasons over the live numbers
                check_ctx = use_web  # "internet" ticked: fact check + council as for web answers (set below)
                sources, use_docs, use_web = [lv["source"]] if lv.get("source") else [], False, False
                ctx = now_note() + f"\n\n[1] (live {lv['kind']} data)\n" + lv["facts"]
                if lv["kind"] == "movers":  # why they moved: today's market news, financial news sites first
                    try:
                        wctx, results = web.context("stock market news today India Sensex Nifty top gainers", start=2, limit=4,
                                                    deep=bool(check_ctx), sites=MARKET_SITES)
                        if wctx:
                            ctx += "\n\n" + wctx
                            sources += [r["url"] for r in results if r["snippet"]]
                    except RuntimeError:
                        pass
                if check_ctx and lv["kind"] == "stock":  # research: the company's own facts and this week's news too
                    lines, srcs, sites = official_facts(last, company_name=lv.get("name"))
                    if lines:
                        ctx += "\n\n[2] (official: company facts)\n" + "\n".join(lines)
                        sources += srcs[:1]
                    try:
                        wctx, results = web.context(f"{lv.get('name') or last} news this week", start=2 + bool(lines),
                                                    limit=3, deep=True, sites=sites[:1])
                        if wctx:
                            ctx += "\n\n" + wctx
                            sources += [r["url"] for r in results if r["snippet"]]
                    except RuntimeError:
                        pass
                extra = (" The user already sees all numbers of [1] in a card above your answer, including the "
                         "technical signal. In 3-5 short sentences: state the technical signal (BUY / HOLD / SELL) and its "
                         "main reasons, the upside target and stop-loss levels, and what the news in the CONTEXT adds. "
                         "Quote numbers exactly as written. Name an analyst target only if the CONTEXT names one, with its "
                         "source. End with one line: Note: technical analysis of price data, not financial advice.") if lv["kind"] == "stock" else (
                    " The user already sees the ranked list of [1] in a card above your answer. In 3-5 short sentences: "
                    "what moved the market today and why the top stocks moved, using only the news in the CONTEXT with "
                    "its [n]. If the CONTEXT does not explain a stock's move, say so; do not guess a reason. Do not "
                    "repeat the list. End with one line: Note: one day's move, not financial advice."
                ) if lv["kind"] == "movers" else ""
                body["messages"] = rag.build_messages(last, ctx, [], rag.WEB_INSTRUCTIONS + extra)
                council = bool(check_ctx)  # the council only in research mode ("internet" ticked)
                if lv["kind"] in ("stock", "movers"):  # exact data card first; the instant number / level checks always run
                    card, check_ctx = lv["answer"] + "\n\n", ctx
                    opts["num_predict"] = min(opts.get("num_predict", 200), 220)
                else:
                    check_ctx = ctx if check_ctx else None
                for k, v in rag.GEN_OPTIONS.items():
                    opts.setdefault(k, v)
            elif use_docs or use_web or (AUTO_WEB and web.needs_web(last)):  # docs / internet: matching extracts as context
                deep = bool(use_web)  # ticked by you: research mode (an automatic search stays quick)
                topic = search_topic(last, msgs) if last == asked else last
                if topic != last:
                    understood = {"understood": topic}
                ctx, sources, instructions, info = build_context(topic, use_docs, use_web, deep=deep,
                                                                 auto_web=AUTO_WEB and web.needs_web(topic))
                use_web = use_web or info.get("auto", False)
                info.update(understood)
                if deep and ctx:
                    check_ctx, check_q = ctx, topic
                    instructions += RESEARCH_INSTRUCTIONS
                    if official.CODEISH.search(last):
                        opts["num_predict"] = max(opts.get("num_predict", 0), CODE_MAX_TOKENS)
                if ctx:
                    # previous Q+A pair only for follow-ups ("and what about it?"): unrelated old turns
                    # confuse small models and cost prompt time on every question
                    history = ([m for m in msgs[:-1] if m["role"] in ("user", "assistant")][-2:]
                               if is_follow_up(last) else [])
                    body["messages"] = rag.build_messages(last, ctx, history, instructions)
                    for k, v in rag.GEN_OPTIONS.items():
                        if not (k == "num_predict" and body.get("think")):  # thinking needs the bigger budget
                            opts.setdefault(k, v)
                    if use_web:
                        opts["num_predict"] = max(opts.get("num_predict", 0), 250)
                        if check_ctx and official.CODEISH.search(last):
                            opts["num_predict"] = max(opts["num_predict"], CODE_MAX_TOKENS)
                else:  # nothing relevant found: answer from the model's own knowledge, and say so
                    sources.append("nothing relevant found: answered without documents/web")
                    no_results_note = (" A web search found nothing relevant to this question. Answer only if you are "
                                       "sure; otherwise say you could not find it. Never invent names, dates or numbers.")
                    use_docs = use_web = False
            if not (use_docs or use_web or lv):
                opts.setdefault("temperature", CHAT_TEMPERATURE)  # low: the same question gets the same facts
                system = [m for m in msgs if m["role"] == "system"][:1] or [{"role": "system", "content": CHAT_SYSTEM}]
                recent = [dict(m) for m in msgs if m["role"] != "system"][-MAX_HISTORY:]
                for m in recent:  # live data cards: the model must not copy their format with invented numbers
                    if m["role"] == "assistant" and LIVE_CARD.search(m["content"]):
                        m["content"] = ("(A live data card from a live service was shown here. Its numbers are not "
                                        "repeated; never invent live prices, rates or weather.)")
                if recent and recent[-1]["role"] == "user":  # date/time at the end keeps the prompt cache valid
                    recent[-1]["content"] += "\n\n(" + now_note() + no_results_note + ")"
                body["messages"] = system + recent
            problem = ram_check(body.get("model", MODEL))
            if problem:
                return self._err(503, problem)
        except Exception as e:
            return self._err(502, str(e))

        # headers and sources go out at once: the page shows "Reading N sources…" while the model reads
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        if sources is not None:
            self.wfile.write((json.dumps({"sources": sources, **info}) + "\n").encode())
            self.wfile.flush()
        if card:  # exact numbers from code, shown before the model's explanation
            self._line({"message": {"role": "assistant", "content": card}, "done": False})
        answer = []
        try:
            for line in self._generate(body):  # tokens to the browser as they arrive (keep-alive lines between)
                if check_ctx:
                    try:
                        answer.append(json.loads(line).get("message", {}).get("content", ""))
                    except ValueError:
                        pass
                self.wfile.write(line)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            return  # browser closed: _generate stops the model
        if check_ctx and "".join(answer).strip():
            self._fact_check("".join(answer), check_ctx, body.get("model", MODEL),
                             lv.get("levels") if lv and lv.get("kind") == "stock" else None, body,
                             council=council or not lv, question=check_q)

    def _generate(self, body):
        """Ollama's stream, line by line, from a worker thread. While the model is quiet (waiting for its turn,
        loading, reading a long prompt: a minute or more on a small CPU) a status line goes out every KEEPALIVE_S
        seconds, so proxies such as GitHub Codespaces do not cut the connection and the page shows progress."""
        import queue
        q, stop, t0 = queue.Queue(), threading.Event(), time.time()

        def work():
            try:
                with GEN_LOCK:  # one generation at a time on small hardware
                    if stop.is_set():
                        return
                    with with_think_fallback(body) as r:
                        _warm["model"], _warm["want"] = None, None  # this question loaded the model
                        for line in r:
                            if stop.is_set():
                                return
                            q.put(line)
            except Exception as e:
                q.put((json.dumps({"error": str(e), "done": True}) + "\n").encode())
            finally:
                q.put(None)

        threading.Thread(target=work, daemon=True).start()
        started = False
        try:
            while True:
                try:
                    line = q.get(timeout=KEEPALIVE_S)
                except queue.Empty:
                    waited = int(time.time() - t0)
                    yield (json.dumps({"status": f"Still working… {waited} s"} if not started else {"ping": waited})
                           + "\n").encode()
                    continue
                if line is None:
                    return
                started = True
                yield line
        finally:
            stop.set()

    def _with_keepalive(self, fn, status):
        """Run fn() in a thread; status lines every KEEPALIVE_S seconds while it works. Returns its result."""
        out, t0 = {}, time.time()

        def work():
            try:
                out["v"] = fn()
            except Exception as e:
                out["e"] = e
        th = threading.Thread(target=work, daemon=True)
        th.start()
        while th.is_alive():
            th.join(KEEPALIVE_S)
            if th.is_alive():
                self._line({"status": f"{status} {int(time.time() - t0)} s"})
        if "e" in out:
            raise out["e"]
        return out.get("v")

    def word_problem(self, q, model):
        """A word problem: the model only writes the formula (short JSON, no thinking), code computes the number."""
        try:
            if ram_check(model):
                return None
            req = {"model": model, "stream": False, "think": False, "keep_alive": rag.KEEP_ALIVE, "format": "json",
                   "messages": [{"role": "system", "content": calc.WORD_PROBLEM_PROMPT}, {"role": "user", "content": q}],
                   "options": {"temperature": 0, "num_predict": 160}}
            with GEN_LOCK:
                with ollama("/api/chat", req, timeout=120) as r:
                    reply = json.loads(r.read()).get("message", {}).get("content", "")
            return calc.word_problem_answer(reply)
        except Exception:
            return None

    def _line(self, obj):
        self.wfile.write((json.dumps(obj) + "\n").encode())
        self.wfile.flush()

    def _fact_check(self, answer, ctx, model, levels=None, body=None, council=True, question=""):
        """After a research answer: numbers/versions vs the sources and stock logic (instant), then the council.
        Sources that are not about the question get a warning instead of a green tick: numbers can match a page
        that answers something else."""
        try:
            result = check_numbers(answer, ctx)
            if question and not on_topic(question, ctx):
                result["offtopic"] = True
            if levels:
                result["wrong"] = live.check_levels(answer, levels)
            self._line({"factcheck": result})
            if COUNCIL and council:
                reviewer = council_model(model)
                if reviewer:
                    self._line({"status": f"Fact-checking each claim ({reviewer})…"})
                    result["council"] = self._with_keepalive(
                        lambda: council_review(answer, (body or {}).get("messages", []), reviewer,
                                               (body or {}).get("options")), "Fact-checking…")
                    self._line({"factcheck": result})
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _direct(self, text, sources, info):
        """An answer that needs no model (live data): same stream format the page reads."""
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        for obj in ({"sources": sources, **info}, {"message": {"role": "assistant", "content": text}, "done": False},
                    {"message": {"role": "assistant", "content": ""}, "done": True, "live": info.get("live") or "clock"}):
            self.wfile.write((json.dumps(obj) + "\n").encode())
        self.wfile.flush()

    def local(self):
        return access.is_local(self.client_address[0], self.headers)

    def same_site(self):
        """Only the chat page itself may send: blocks other websites open in your browser from posting here."""
        return access.same_site(self.headers)

    def send_msg(self, raw, final):
        """Chat message to a person: /api/send/draft understands the request, /api/send sends after your click."""
        if not self.local() or not self.same_site() or not self.owner():
            return self._err(403, "Sending messages only works in the chat page on this computer (http://localhost:8080).")
        try:
            body = json.loads(raw)
            out = send.send(body.get("to", ""), body.get("text", "")) if final else send.draft(body.get("text", ""), body.get("model"), GEN_LOCK)
            return self._send(200, json.dumps(out).encode())
        except Exception as e:
            return self._err(502 if final else 400, str(e))

    def save_settings(self, raw):
        """Connections window: save one section to .env (live at once), then test it read-only."""
        if not self.local() or not self.same_site() or not self.owner():
            return self._err(403, "Connections can only be changed in the chat page on this computer.")
        try:
            body = json.loads(raw)
            if body.get("save", True):
                settings.save(body.get("section", ""), body.get("values") or {}, clear=bool(body.get("clear")))
            ok, msg = (True, "Removed.") if body.get("clear") else settings.test(body.get("section", ""))
            return self._send(200, json.dumps({"ok": ok, "message": msg, "fields": settings.view()}).encode())
        except Exception as e:
            return self._err(400, str(e))

    def today(self, raw):
        """To-do list for today from mail / calendar / notes (read-only sources, text-only answer)."""
        if not self.same_site():
            return self._err(403, "Plan my day only answers the chat page itself.")
        if not self.owner():
            return self._err(403, "Plan my day reads the owner's mail and chat: only the owner's account can use it.")
        if not (self.local() or TODAY_ALLOW_LAN):
            return self._err(403, "Today reads your mail, so it only works on this computer itself "
                                  "(http://localhost). Set TODAY_ALLOW_LAN=1 in .env to allow other devices.")
        if not today.configured():
            half = "; ".join(f"{name} still needs {', '.join(keys)}" for name, keys in today.missing().items())
            return self._err(400, "Plan my day has nothing to read yet. " + (half + ". " if half else "") +
                                  "Fill these in .env, then run make restart (guide: section 7b Plan my day).")
        try:
            model = (json.loads(raw).get("model") or MODEL)
            mails, convs, events, note_text, problems = today.gather()
            problem = ram_check(model)
            if problem:
                return self._err(503, problem)
        except Exception as e:
            return self._err(502, str(e))
        body = {"model": model, "stream": True, "think": False, "keep_alive": rag.KEEP_ALIVE,
                "messages": today.build_messages(mails, events, note_text, convs=convs),
                "options": {"temperature": 0.2, "num_predict": 450}}
        with GEN_LOCK:
            try:
                r = with_think_fallback(body)
            except Exception as e:
                return self._err(502, str(e))
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            self.wfile.write((json.dumps({"sources": today.sources(mails, events, note_text, problems, convs)}) + "\n").encode())
            check = today.PlanFilter(mails, events, note_text, convs)  # removes made-up lines before you see them
            with r:
                for line in r:
                    try:
                        j = json.loads(line)
                        msg = j.get("message") or {}
                        text = check.feed(msg.get("content", "")) + (check.end() if j.get("done") else "")
                        j["message"] = dict(msg, content=text)
                        if text or j.get("done"):
                            self.wfile.write((json.dumps(j) + "\n").encode())
                            self.wfile.flush()
                    except ValueError:
                        continue
                    except (BrokenPipeError, ConnectionResetError):
                        break

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    os.umask(0o077)  # files it writes (doc index, results, questions) hold your documents: only you read them
    lan = access.public_bind()
    print(f"Edge Lab server on http://{access.BIND}:{PORT}  (chat page: http://localhost:{PORT}/)  ESP32 model: {MODEL}  "
          f"RAM guard: keep {MIN_FREE_MB} MB free", flush=True)
    if not lan:
        print("  This computer only. BIND=0.0.0.0 in .env lets phones / other PCs / the ESP32 in.", flush=True)
    elif not access.ACCESS_TOKEN:
        print("  ! Open to your whole network without a login: set ACCESS_TOKEN in .env to require one.", flush=True)
    warm(MODEL)  # load the model in the background so the first question is not slowed by it
    ThreadingHTTPServer((access.BIND, PORT), H).serve_forever()
