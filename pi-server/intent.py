"""Understanding the question, by rules (instant, no model): small talk, follow-ups ("and TCS?", "per month?"),
what to search for, questions about the future, and whether sources are about the question at all."""
import re, time

import live, notes, official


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


# ── the understand step: one short JSON call to the model before a web search (only when the rules above
#    could not answer). Its note picks the tool (calc / web / docs / chat), the search queries with the
#    conversation's subject filled in, and the shape of the answer. Every note is logged privately on this
#    computer (.data/understand.jsonl) to train our own model (model/), unless UNDERSTAND_LOG=0. ──
import json, os, threading  # noqa: E402

UNDERSTAND = os.environ.get("UNDERSTAND", "auto").lower()  # auto = follow-ups and short questions; always; 0 = off
UNDERSTAND_LOG = os.environ.get("UNDERSTAND_LOG", "1") == "1"
UNDERSTAND_PROMPT = (
    "You read a user's question and the recent chat, and say what they want. Reply ONLY with JSON: "
    '{"task": "<what they want, one line in English, with the chat\'s subject filled in>", '
    '"queries": ["<1-2 short web search queries: keywords in English, no please/tell me>"], '
    '"use": "web|docs|calc|chat", "answer": "number|list|explanation|yes_no", "fresh": true|false}. '
    "use: calc = a calculation from numbers the user gave (interest, EMI, percent, sums); web = facts, prices, "
    "rates, news or anything that may have changed; docs = about the user's own files; chat = conversation or "
    "general knowledge. queries: empty for calc and chat. fresh: true when it needs recent information (today, "
    "latest, current prices or rates, news). A calculation that needs a rate nobody gave is web, not calc. A follow-up such as \"per month?\" or \"and for 3 years?\" keeps the "
    "earlier subject. Put a year in queries only if the user names one or it is today's year. Never invent numbers: "
    "use only numbers the user or the chat gave. Fix spelling (lakha = lakh, litir = litre). After a money amount, L means lakh and Cr crore.")
_USES = ("web", "docs", "calc", "chat")
_ANSWERS = ("number", "list", "explanation", "yes_no")
UNDERSTAND_SCHEMA = {"type": "object", "required": ["task", "queries", "use", "answer", "fresh"], "properties": {
    "task": {"type": "string", "maxLength": 200}, "queries": {"type": "array", "maxItems": 2, "items": {"type": "string"}},
    "use": {"enum": list(_USES)}, "answer": {"enum": list(_ANSWERS)}, "fresh": {"type": "boolean"}}}


def worth_understanding(question, earlier):
    """auto: only where the rules are weak (a follow-up, or a question too short to search well); a clear
    standalone question goes straight to search, saving the model call (3-30 s on a small CPU)."""
    if UNDERSTAND in ("0", "off", "no"):
        return False
    if UNDERSTAND == "always":
        return True
    words = re.sub(r"\b[A-Z]{2,}\b", "", question)
    return len(question.split()) <= 3 or bool(earlier) and (
        len(question.split()) <= 8 or bool(_FOLLOW_UP.search(words)) or bool(_SEARCH_FOLLOW.search(question)))
_cache, _cache_lock = {}, threading.Lock()


def understand_user(question, earlier=(), today=None):
    """The user message for UNDERSTAND_PROMPT: today's date (models have no clock: searches got old years),
    the last 3 questions of the chat, then this one. The date goes first only by day, so the cache still works."""
    recent = [re.sub(r"\s+", " ", q).strip()[:200] for q in list(earlier)[-3:]]
    return "Today: {}\nRecent chat:\n{}\n\nQuestion: {}".format(
        today or time.strftime("%Y-%m-%d"), "\n".join(recent), re.sub(r"\s+", " ", question).strip()[:500])


def clean_note(d):
    """The model's JSON → a safe note with known values only, or None if it is not usable."""
    if not isinstance(d, dict):
        return None
    use = str(d.get("use", "")).strip().lower()
    if use not in _USES:
        return None
    qs = d.get("queries") if isinstance(d.get("queries"), list) else []
    qs = [re.sub(r"\s+", " ", str(x)).strip()[:120] for x in qs if str(x).strip()][:2]
    if use in ("web", "docs") and not qs:
        return None
    answer = str(d.get("answer", "")).strip().lower()
    fresh = d.get("fresh")
    return {"task": re.sub(r"\s+", " ", str(d.get("task", ""))).strip()[:200], "queries": qs, "use": use,
            "answer": answer if answer in _ANSWERS else "explanation",
            "fresh": fresh is True or str(fresh).lower() == "true"}


def _log(user, note):
    import accounts  # where private data lives (.data/, mode 600)
    path = os.path.join(accounts.data_dir(), "understand.jsonl")
    try:
        if os.path.exists(path) and os.path.getsize(path) > 5_000_000:
            return  # enough examples: never fill the disk
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        line = json.dumps({"messages": [{"role": "system", "content": UNDERSTAND_PROMPT},
                                        {"role": "user", "content": user}],
                           "reply": json.dumps(note, ensure_ascii=False), "t": int(time.time())}, ensure_ascii=False)
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "a") as f:
            f.write(line + "\n")
    except OSError:
        pass


def understand(question, earlier, model, call=None):
    """The model's note about the question, or None (then the rules decide, as before). Cached per question and
    previous question, so asking again costs nothing. call: llm.json_call (a parameter so tests need no model)."""
    if not worth_understanding(question, earlier):
        return None
    user = understand_user(question, earlier)
    key = (model, user)
    with _cache_lock:
        if key in _cache:
            return _cache[key]
    if call is None:
        import llm
        call = llm.json_call
    note = clean_note(call(model, UNDERSTAND_PROMPT, user, num_predict=120, num_ctx=2048, schema=UNDERSTAND_SCHEMA))
    if note:
        with _cache_lock:
            if len(_cache) > 300:
                _cache.clear()
            _cache[key] = note
        if UNDERSTAND_LOG:
            _log(user, note)
    return note


ANSWER_SHAPE = {"number": " Start with the number itself, then one line on where it comes from.",
                "list": " Answer as a short list.",
                "yes_no": " Start with Yes or No, then the reason in one sentence.",
                "explanation": ""}


def numbers_from(task, said):
    """Every number in the model's task must come from the chat: small models invent rates and years."""
    norm = lambda x: x.replace(",", "").rstrip(".")
    have = {norm(n) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", said)}
    return all(norm(n) in have for n in re.findall(r"\d[\d,]*(?:\.\d+)?", task))
