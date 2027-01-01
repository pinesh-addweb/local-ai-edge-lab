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
import traceback
import base64, binascii, gzip, json, urllib.parse, os, re, sys, threading, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rag  # noqa: E402  (local file rag.py)
import web  # noqa: E402  (local file web.py: optional internet search)
import live  # noqa: E402  (weather, currency, crypto, time: free live data)
import notes, official  # noqa: E402  (notes to yourself; official version/support facts)
import send, settings, today  # noqa: E402  (local file today.py: to-do list from mail/calendar/notes)

MODEL = os.environ.get("MODEL", "qwen3:1.7b")
SYSTEM = os.environ.get("SYSTEM", "You are a voice assistant on a small device. Answer in 1-2 short sentences.")
PORT = int(os.environ.get("PORT", "8080"))
from ram import MIN_FREE_MB, ram_need_mb  # noqa: E402  (shared with make fit)
import access, accounts  # noqa: E402
import calc  # noqa: E402  (exact maths: interest, EMI, percent, arithmetic, equations; never the model's arithmetic)
import backup, books, books_io, invoice  # noqa: E402  (shop accounts, roles and permissions; import / export)
import llm, intent, checks  # noqa: E402  (the one Ollama client; rules for understanding; answer checks)
from llm import GEN_LOCK, MAX_NUM_CTX, clean_options, mem_available_mb, ollama, ram_check, with_think_fallback  # noqa: E402,F401
from intent import future_result, is_follow_up, now_note, on_topic, resolve_follow_up, search_topic, small_talk  # noqa: E402,F401
from checks import check_numbers, claims, council_model, council_review  # noqa: E402,F401
AI = os.environ.get("AI", "1") == "1"  # 0 = only the books (a small server): no chat page, no model, nothing goes to the internet
AI_PATHS = ("/ask", "/api/chat", "/api/tags", "/api/warm", "/api/settings")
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
BOOKS_MODEL = os.environ.get("BOOKS_MODEL", "")  # empty = MODEL; reads sentences for the books page
UNDERSTAND_MODEL = os.environ.get("UNDERSTAND_MODEL", "")  # empty = the answering model (already loaded: no extra RAM)
KEEPALIVE_S = float(os.environ.get("KEEPALIVE_S", "10"))  # proxies (Codespaces, nginx) drop quiet connections
TODAY_ALLOW_LAN = os.environ.get("TODAY_ALLOW_LAN") == "1"  # "Today" reads your mail: this computer only by default  # "think" mode: reasoning + answer
BOOKS_HTML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "books.html")
CHAT_HTML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chat.html")
LOGIN_HTML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "login.html")
OPEN_PATHS = {"/login", "/ui.css", "/health", "/favicon.ico", "/api/me", "/api/login", "/api/signup", "/api/logout"}  # usable before signing in


LIVE_CARD = re.compile(r"52-week range|\(now, \d\d:\d\d local time\)|European Central Bank reference rate|"
                       r"\*\*Top headlines\*\*|24 h change|this computer's clock")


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


RESEARCH_INSTRUCTIONS = (" The [official] extract is the source of truth for versions, release and support dates: "
                         "use it over web pages. For code, follow the official documentation in the CONTEXT and the "
                         "project's coding standards, name the version it is for, and do not use APIs the CONTEXT marks "
                         "as deprecated or removed.")
CODE_MAX_TOKENS = int(os.environ.get("CODE_MAX_TOKENS", "700"))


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


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    timeout = 120  # a client that stops sending its request is dropped (socket timeout)

    def _send(self, code, payload, ctype="application/json", cache=None, tag=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        if cache:
            self.send_header("Cache-Control", cache)
        if tag:
            self.send_header("ETag", tag)
        if len(payload) > 1400 and not ctype.startswith("font/"):  # text gets 4 to 10 times smaller: it counts on a phone
            self.send_header("Vary", "Accept-Encoding")
            if re.search(r"\bgzip\b(?!\s*;\s*q=0(?:\.0*)?\s*(?:,|$))", self.headers.get("Accept-Encoding") or ""):
                payload = gzip.compress(payload, 4)
                self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _file(self, path, ctype, cache="no-cache"):
        """A file of the page itself. The browser keeps it, asks each time whether it changed, and mostly gets a short "no"."""
        s = os.stat(path)
        tag = f'W/"{s.st_mtime_ns:x}-{s.st_size:x}"'
        if tag in (self.headers.get("If-None-Match") or ""):
            self.send_response(304)
            self.send_header("ETag", tag)
            self.send_header("Cache-Control", cache)
            self.end_headers()
            return
        with open(path, "rb") as f:
            data = f.read()
        self._send(200, data, ctype, cache, tag)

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
                and path not in ("/", "/index.html", "/books")  # curl, make ask, tests on this computer: no browser
            if self.user and self.user.get("temp") and path != "/api/password":  # a temporary password opens nothing else
                if self.command == "GET" and path in ("/", "/index.html", "/books"):
                    return self._to_login()
                self._err(403, "Please choose your own password first (open the login page).")
                return False
            if not self.user and self.command == "GET" and path.startswith("/books/"):
                return self._to_login()
            if self.user or access.token_ok(hdr) or script:
                return True
        elif access.authorized(self.client_address[0], self.headers):
            return True
        if self.command == "GET" and path in ("/", "/index.html", "/books"):
            return self._to_login()
        else:
            self._err(401, "Please log in first (open the chat page), or send the X-Token header.")
        return False

    def _to_login(self):
        self.send_response(303)
        self.send_header("Location", "/login")
        self.send_header("Content-Length", "0")
        self.end_headers()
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
                "temp": bool(u and u.get("temp")), "signup": accounts.signup_open(), "first": accounts.ACCOUNTS and not accounts.has_users(), "ai": AI}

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
                    rec = accounts.login(b.get("username"), b.get("password"), access.client_ip(self.client_address[0], self.headers))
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
        if self.path.split("?")[0] == "/api/books/export":
            return self.books_export()
        if self.path == "/api/books/backup":
            return self.books_backup()
        m = re.fullmatch(r"/books/(invoice|quote)/(\d{1,9})", self.path)
        if m:
            return self.books_invoice(int(m[2]), m[1])
        if self.path.split("?")[0] == "/books":
            return self._file(BOOKS_HTML, "text/html; charset=utf-8")
        if not AI and self._no_ai():
            return
        if self.path in ("/", "/index.html"):
            return self._file(CHAT_HTML, "text/html; charset=utf-8")
        if self.path == "/favicon.ico":
            return self._send(204, b"")
        if self.path == "/words.js":  # the Books page in Gujarati and Hindi
            return self._file(os.path.join(os.path.dirname(BOOKS_HTML), "words.js"), "text/javascript; charset=utf-8")
        if self.path == "/ui.css":  # the look shared by all pages
            return self._file(os.path.join(os.path.dirname(CHAT_HTML), "ui.css"), "text/css; charset=utf-8")
        m = re.fullmatch(r"/fonts/([\w.-]+\.woff2)", self.path)
        if m:  # optional local font (e.g. Inter): the page stays offline-capable
            f = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts", m[1])
            if os.path.isfile(f):
                return self._file(f, "font/woff2", "public, max-age=2592000")  # a month: fonts do not change
            return self.send_error(404)
        if self.path == "/api/tags":
            try:
                with ollama("/api/tags", timeout=15) as r:
                    tags = json.load(r)
                tags["recommended"] = MODEL  # the .env model (chosen by make fit): marked "recommended" in the page
                for m in tags.get("models", []):  # the page does not preselect a model the RAM guard would refuse
                    m["fits"] = ram_check(m["name"]) is None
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
            if not self.user and not self.local():  # open, so that Docker can look: it tells nothing else
                return self._send(200, b'{"ok": true}')
            return self._send(200, json.dumps({"ok": True, "model": MODEL, "free_mb": mem_available_mb()}).encode())
        self.send_error(404)

    def do_POST(self):
        if not self._gate():
            return
        n = access.body_length(self.headers, books_io.sheets.MAX_FILE * 4 // 3 + 10_000  # a file, as base64
                               if self.user and self.path == "/api/books/import" else None)
        if n is None:
            return self._err(413, f"Request too big (limit {access.MAX_BODY // 1000} KB) or bad Content-Length.")
        raw = self.rfile.read(n) or b"{}"
        if self.path == "/login" and not accounts.ACCOUNTS:
            return self.login(raw)
        if self.path in ("/api/signup", "/api/login", "/api/logout", "/api/password") or self.path.startswith("/api/chats/"):
            return self.account_api(raw)
        if not AI and self._no_ai():
            return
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
        if self.path in ("/api/books/state", "/api/books/view", "/api/books/say", "/api/books/do", "/api/books/import"):
            return self.books_api(raw)
        self.send_error(404)

    def _no_ai(self):
        """Books only (AI=0): the chat page leads to the books, its addresses do not exist. True = answered."""
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            self.send_response(303)
            self.send_header("Location", "/books")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return True
        if path in AI_PATHS or path.startswith(("/api/today", "/api/send")):
            self._err(404, "The AI chat is switched off on this server.")
            return True
        return False

    def books_export(self):
        """GET /api/books/export?table=sales&format=xlsx[&from=…&to=…][&template=1] → the file, if this person may have it."""
        if not self.user:
            return self._err(401, "Please log in first.")
        q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).items()}
        try:
            name, ctype, data = books_io.dump_report(dict({k: q.get(k) for k in ("from", "to", "account")}, kind=q["report"]), self.user) if q.get("report") else \
                books_io.dump(q.get("table", "all"), q.get("format"), self.user, q.get("from"), q.get("to"),
                                              template=q.get("template") == "1")
        except PermissionError as e:
            return self._err(403, str(e))
        except (ValueError, KeyError) as e:
            return self._err(400, str(e) if isinstance(e, ValueError) else "Unknown list.")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Disposition", f'attachment; filename="{name}"')
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def books_backup(self):
        """GET /api/books/backup → a fresh backup as a file, for the owner only: it holds the whole shop."""
        if not self.user:
            return self._err(401, "Please log in first.")
        if "admin" not in books.perms_of(self.user):
            return self._err(403, "Only the owner can download a backup.")
        try:
            path = backup.make("download")
        except (ValueError, OSError) as e:
            return self._err(500, f"The backup could not be made: {e}")
        with open(path, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", "application/gzip")
        self.send_header("Content-Disposition", f'attachment; filename="{os.path.basename(path)}"')
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def books_invoice(self, bill, kind="invoice"):
        """GET /books/invoice/12 → the bill as a page to print. /books/quote/3 → a quotation."""
        if not self.user:
            return self._err(401, "Please log in first.")
        try:
            with books.db() as con:
                html = invoice.page(books.invoice(con, bill, self.user) if kind == "invoice" else books.quotes.sheet(con, bill, self.user))
        except PermissionError as e:
            return self._err(403, str(e))
        except ValueError as e:
            return self._err(404, str(e))
        return self._send(200, html.encode(), "text/html; charset=utf-8")

    def books_api(self, raw):
        """The books page: state (what this person may see and do), say (a sentence → a confirm card, or the
        answer for stock / reports), do (carry out a confirmed action). Permissions are checked in books.py."""
        if not self.same_site():
            return self._err(403, "Only the books page itself may do this.")
        if not self.user:
            return self._err(401, "Please log in first.")
        b, said = self._json_body(raw), None
        try:
            if self.path == "/api/books/state":
                return self._send(200, json.dumps(dict(books.state(self.user), ai=AI), ensure_ascii=False).encode())
            if self.path == "/api/books/import":
                try:
                    data = base64.b64decode(str(b.get("data") or ""), validate=True)
                except (binascii.Error, ValueError):
                    raise ValueError("The file did not arrive in one piece. Try again.")
                out = books_io.load(str(b.get("table")), str(b.get("name") or "file"), data, self.user, save=b.get("save") is True)
                books.get_ready()
                return self._send(200, json.dumps(out, ensure_ascii=False).encode())
            if self.path == "/api/books/view" and b.get("view") == "typing":  # the cursor is in the sentence box
                return self._send(200, json.dumps({"warming": books.warm_up(self.user, llm.json_call, BOOKS_MODEL or MODEL) if AI else False}).encode())
            if self.path == "/api/books/view":
                return self._send(200, json.dumps(books.view(str(b.get("view")), self.user, b), ensure_ascii=False).encode())
            if self.path == "/api/books/say":
                if isinstance(b.get("action"), dict):  # a form on the page: already an action, no reading needed
                    action, question = b["action"], None
                else:
                    said = str(b.get("text") or "").strip()[:500]
                    if b.get("before"):  # the answer to a question from the books ("At what rate …?")
                        said = books.joined(str(b["before"])[:500], str(b.get("question") or "")[:300], said)
                    action, question = books.understand(said, self.user, call=llm.json_call, model=BOOKS_MODEL or MODEL)
                if not action:
                    return self._send(200, json.dumps({"question": question, "said": said}, ensure_ascii=False).encode())
                a = books.check(action, self.user)
                if a["action"] in books.READ_ONLY:
                    out = books.do(a, self.user)
                    return self._send(200, json.dumps({"answer": out["text"], "download": out.get("download")}, ensure_ascii=False).encode())
                return self._send(200, json.dumps({"card": books.card(a, self.user), "action": a, "said": said if b.get("text") else None}, ensure_ascii=False).encode())
            out = books.do(b.get("action"), self.user)
            books.get_ready()
            return self._send(200, json.dumps({"answer": out["text"], "id": out.get("id"), "bill": out.get("bill"), "download": out.get("download"), "login": out.get("login")}, ensure_ascii=False).encode())
        except PermissionError as e:
            return self._send(200, json.dumps({"question": str(e), "said": said}, ensure_ascii=False).encode())
        except ValueError as e:
            return self._send(200, json.dumps({"question": str(e), "said": said}, ensure_ascii=False).encode())
        except Exception:  # never a dropped connection: the page says what happened, the log says why
            traceback.print_exc()
            return self._err(500, "Something went wrong on the server. Look in the list before trying again.")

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
            if self.user and self.same_site():  # "sold 5 bags rice to Ramesh at 1200", "delete sale 3": the shop's books
                at = max(i for i, m in enumerate(msgs) if m["role"] == "user") if last else 0
                bk = books.from_chat(str(last), msgs[:at], self.user, llm.json_call, BOOKS_MODEL or body["model"])
                if bk:
                    return self._direct(bk["text"], [], {"live": "books", "books": {k: bk[k] for k in ("card", "action", "download") if k in bk}})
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
                note = intent.understand(asked, earlier, UNDERSTAND_MODEL or body.get("model", MODEL)) if use_web else None
                said = " ".join(m["content"] for m in msgs if m["role"] in ("user", "assistant"))
                if note and note["use"] == "calc" and intent.numbers_from(note["task"], said):
                    worked = calc.answer(note["task"], earlier + [asked])
                    worked = worked["answer"] if worked else self.word_problem(note["task"], body.get("model", MODEL))
                    if worked:
                        return self._direct(worked, [], {"live": "calc", "understood": note["task"]})
                if note and note["queries"]:  # search what the question means, with the chat's subject filled in
                    topic = note["queries"][0]
                    if note["fresh"] and not web.recency(topic):
                        topic += " latest"
                    understood = {"understood": f"{note['task']} · searched: {topic}" if note["task"] else topic}
                ctx, sources, instructions, info = build_context(topic, use_docs, use_web, deep=deep,
                                                                 auto_web=AUTO_WEB and web.needs_web(topic))
                if note:
                    instructions += intent.ANSWER_SHAPE.get(note["answer"], "")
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
                elif use_web and (note and note["fresh"] or web.recency(topic)):  # rates, prices, news: never guessed
                    return self._direct(
                        "I couldn't find this online right now, and it changes often, so I won't guess. "
                        "Try again in a minute, or check the official website." + (f"\n\n(Searched: {topic})" if topic else ""),
                        sources, {**info, "live": "honest"})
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
        answer, gen = [], llm.generate(body, KEEPALIVE_S)
        try:
            for line in gen:  # tokens to the browser as they arrive (keep-alive lines between)
                if check_ctx:
                    try:
                        answer.append(json.loads(line).get("message", {}).get("content", ""))
                    except ValueError:
                        pass
                self.wfile.write(line)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            return  # browser closed
        finally:
            gen.close()  # stops the model if the browser left
            _warm["model"], _warm["want"] = None, None  # this question loaded the model: no warm-up needed
        if check_ctx and "".join(answer).strip():
            self._fact_check("".join(answer), check_ctx, body.get("model", MODEL),
                             lv.get("levels") if lv and lv.get("kind") == "stock" else None, body,
                             council=council or not lv, question=check_q)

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
        d = llm.json_call(model, calc.WORD_PROBLEM_PROMPT, q, num_predict=160, schema=calc.WORD_PROBLEM_SCHEMA)
        return calc.word_problem_answer(json.dumps(d)) if d else None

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


class Server(ThreadingHTTPServer):
    request_queue_size = 128  # Python's own 5 refuses people when many ask at the same moment


if __name__ == "__main__":
    import offline
    if offline.ON:
        offline.lock()
        print("  OFFLINE=1: nothing in this program can connect to the internet.", flush=True)
    os.umask(0o077)  # files it writes (doc index, results, questions) hold your documents: only you read them
    lan = access.public_bind()
    print(f"Edge Lab server on http://{access.BIND}:{PORT}  (chat page: http://localhost:{PORT}/)  ESP32 model: {MODEL}  "
          f"RAM guard: keep {MIN_FREE_MB} MB free", flush=True)
    if not lan:
        print("  This computer only. BIND=0.0.0.0 in .env lets phones / other PCs / the ESP32 in.", flush=True)
    elif not access.ACCESS_TOKEN and not accounts.ACCOUNTS:
        print("  ! Open to your whole network without a login: set ACCESS_TOKEN in .env to require one.", flush=True)
    if accounts.ACCOUNTS:
        backup.every_day()  # in BACKUP_DIR, or in .data/backups
    if accounts.has_users():
        books.get_ready()
    if AI:
        warm(MODEL)  # load the model in the background so the first question is not slowed by it
    Server((access.BIND, PORT), H).serve_forever()
