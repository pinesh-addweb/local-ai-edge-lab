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
import send, settings, today  # noqa: E402  (local file today.py: to-do list from mail/calendar/notes)

OLLAMA = os.environ.get("OLLAMA_URL", "http://localhost:11434")
MODEL = os.environ.get("MODEL", "qwen3:1.7b")
SYSTEM = os.environ.get("SYSTEM", "You are a voice assistant on a small device. Answer in 1-2 short sentences.")
PORT = int(os.environ.get("PORT", "8080"))
MIN_FREE_MB = int(os.environ.get("MIN_FREE_MB", "700"))       # keep this much RAM for the OS + apps
MAX_HISTORY = int(os.environ.get("MAX_HISTORY", "6"))         # chat messages sent per request
CHAT_MAX_TOKENS = int(os.environ.get("CHAT_MAX_TOKENS", "400"))
CHAT_SYSTEM = os.environ.get("CHAT_SYSTEM", "You are a helpful assistant. Reply in the same language as the user; "
                             "if unclear, reply in English. Be concise and accurate.")
THINK_MAX_TOKENS = int(os.environ.get("THINK_MAX_TOKENS", "1500"))
# questions about news, prices, weather, "today"/"latest" use the internet even when its chip is off (0 = only when ticked)
AUTO_WEB = os.environ.get("AUTO_WEB", "1") == "1"
TODAY_ALLOW_LAN = os.environ.get("TODAY_ALLOW_LAN") == "1"  # "Today" reads your mail: this computer only by default  # "think" mode: reasoning + answer
CHAT_HTML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chat.html")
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


def ram_need_mb(size_bytes):
    """RAM a model needs once loaded: weights + runtime/KV overhead (measured ~1.1-1.25x on CPU)."""
    return int(size_bytes / 1e6 * 1.15) + 150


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


def as_of(stamp=None):
    """'Tue 8 Dec, 19:40': when the internet data was read (or the live service's own time)."""
    return stamp or time.strftime("%a %d %b, %H:%M").replace(" 0", " ")


def build_context(question, use_docs, use_web, auto_web=False):
    """Context from your docs and/or the web. Returns (ctx or None, sources, instructions, info).
    auto_web: search the internet too when your docs found nothing (info["auto"] then says it did)."""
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
    if use_web:
        try:
            # your docs already matched: 2 web results are enough (each one costs ~3 s of reading on a CPU)
            wctx, results = web.context(question, start=len(hits) + 1, limit=2 if hits else None)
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
                msgs = rag.build_messages("ping", "(none)", (), rag.WEB_INSTRUCTIONS if web else rag.INSTRUCTIONS)
                with ollama("/api/chat", {"model": model, "stream": False, "think": False, "keep_alive": rag.KEEP_ALIVE,
                                          "messages": msgs, "options": {"num_predict": 1}}, timeout=300) as r:
                    r.read()
                rag.embed(["warm"], "search_query: ")  # embedding model too (doc search)
                _warm["model"] = want
            except Exception:
                pass
    threading.Thread(target=run, daemon=True).start()


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def _send(self, code, payload, ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _err(self, code, msg):
        return self._send(code, (json.dumps({"error": msg}) + "\n").encode())

    def do_GET(self):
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
                tags["recommended"] = MODEL  # the .env model (chosen by make fit): marked "fastest" in the page
                return self._send(200, json.dumps(tags).encode())
            except Exception as e:
                return self._err(502, str(e))
        if self.path == "/api/today/status":
            return self._send(200, json.dumps({"configured": today.configured(), "local": self.local(),
                                               "allowed": self.local() or TODAY_ALLOW_LAN}).encode())
        if self.path == "/api/settings":
            if not self.local():
                return self._err(403, "Connections can only be changed on this computer.")
            return self._send(200, json.dumps(settings.view()).encode())
        if self.path == "/health":
            return self._send(200, json.dumps({"ok": True, "model": MODEL, "free_mb": mem_available_mb()}).encode())
        self.send_error(404)

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}"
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
            b = json.loads(raw)
            warm(b.get("model") or MODEL, bool(b.get("web")))
            return self._send(200, b'{"ok": true}')
        if self.path in ("/api/send/draft", "/api/send"):
            return self.send_msg(raw, final=self.path == "/api/send")
        self.send_error(404)

    def chat(self, raw):
        sources = None
        try:
            body = json.loads(raw)
            body.setdefault("keep_alive", rag.KEEP_ALIVE)
            opts = body.setdefault("options", {})
            opts.setdefault("num_predict", THINK_MAX_TOKENS if body.get("think") else CHAT_MAX_TOKENS)
            msgs = [m for m in body.get("messages", []) if m.get("role") in ("system", "user", "assistant")]
            last = next((m["content"] for m in reversed(msgs) if m["role"] == "user"), "")
            use_docs, use_web = body.pop("rag", False), body.pop("web", False)
            no_results_note, info = "", {}
            hi = small_talk(last)
            if hi:
                return self._direct(hi, [], {"live": "greeting"})
            lv = live_answer(last, use_web)
            if lv and lv.get("source"):
                info = {"asof": as_of(lv.get("asof")), "auto": not use_web, "live": lv["kind"]}
            if lv and not lv.get("think"):  # exact numbers straight from the service: no model needed, ~1 s
                return self._direct(lv["answer"], [lv["source"]] if lv.get("source") else [], info)
            news = [] if lv or not (use_web or AUTO_WEB) else _headlines(last)
            if news:  # "top news today": the headlines themselves, exact and in ~2 s (no model)
                lines = [f"**Top headlines** ({len(news)})"] + [
                    f"{i}. {r['title']} — {urllib.parse.urlparse(r['url']).hostname.replace('www.', '')} [{i}]"
                    for i, r in enumerate(news, 1)]
                return self._direct("\n".join(lines), [r["url"] for r in news],
                                    {"asof": as_of(), "auto": not use_web, "live": "news"})
            if lv:  # "should I take an umbrella?": the model reasons over the live numbers
                sources, use_docs, use_web = [lv["source"]] if lv.get("source") else [], False, False
                ctx = now_note() + f"\n\n[1] (live {lv['kind']} data)\n" + lv["facts"]
                body["messages"] = rag.build_messages(last, ctx, [], rag.WEB_INSTRUCTIONS)
                for k, v in rag.GEN_OPTIONS.items():
                    opts.setdefault(k, v)
            elif use_docs or use_web or (AUTO_WEB and web.needs_web(last)):  # docs / internet: matching extracts as context
                ctx, sources, instructions, info = build_context(last, use_docs, use_web, auto_web=AUTO_WEB and web.needs_web(last))
                use_web = use_web or info.get("auto", False)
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
                else:  # nothing relevant found: answer from the model's own knowledge, and say so
                    sources.append("nothing relevant found: answered without documents/web")
                    no_results_note = (" A web search found nothing relevant to this question. Answer only if you are "
                                       "sure; otherwise say you could not find it. Never invent names, dates or numbers.")
                    use_docs = use_web = False
            if not (use_docs or use_web or lv):
                system = [m for m in msgs if m["role"] == "system"][:1] or [{"role": "system", "content": CHAT_SYSTEM}]
                recent = [dict(m) for m in msgs if m["role"] != "system"][-MAX_HISTORY:]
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
        with GEN_LOCK:  # one generation at a time on small hardware
            try:
                r = with_think_fallback(body)
            except Exception as e:
                self.wfile.write((json.dumps({"error": str(e), "done": True}) + "\n").encode())
                return
            _warm["model"], _warm["want"] = None, None  # this question loaded the model: no warm-up needed
            with r:
                for line in r:  # stream tokens to the browser as they arrive
                    try:
                        self.wfile.write(line)
                        self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError):
                        break  # browser closed: stop generating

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
        return self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1")

    def same_site(self):
        """Only the chat page itself may send: blocks other websites open in your browser from posting here."""
        origin = self.headers.get("Origin")
        if origin is None:
            return True  # not a browser (curl, scripts on this computer)
        host = urllib.parse.urlsplit(origin).hostname
        return host in ("localhost", "127.0.0.1", "::1") and \
            "application/json" in (self.headers.get("Content-Type") or "")

    def send_msg(self, raw, final):
        """Chat message to a person: /api/send/draft understands the request, /api/send sends after your click."""
        if not self.local() or not self.same_site():
            return self._err(403, "Sending messages only works in the chat page on this computer (http://localhost:8080).")
        try:
            body = json.loads(raw)
            out = send.send(body.get("to", ""), body.get("text", "")) if final else send.draft(body.get("text", ""), body.get("model"), GEN_LOCK)
            return self._send(200, json.dumps(out).encode())
        except Exception as e:
            return self._err(502 if final else 400, str(e))

    def save_settings(self, raw):
        """Connections window: save one section to .env (live at once), then test it read-only."""
        if not self.local() or not self.same_site():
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
    print(f"Edge Lab server on http://0.0.0.0:{PORT}  (chat page: http://localhost:{PORT}/)  ESP32 model: {MODEL}  "
          f"RAM guard: keep {MIN_FREE_MB} MB free", flush=True)
    warm(MODEL)  # load the model in the background so the first question is not slowed by it
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
