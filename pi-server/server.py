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
import json, os, sys, threading, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rag  # noqa: E402  (local file rag.py)
import web  # noqa: E402  (local file web.py: optional internet search)

OLLAMA = os.environ.get("OLLAMA_URL", "http://localhost:11434")
MODEL = os.environ.get("MODEL", "qwen3:1.7b")
SYSTEM = os.environ.get("SYSTEM", "You are a voice assistant on a small device. Answer in 1-2 short sentences.")
PORT = int(os.environ.get("PORT", "8080"))
MIN_FREE_MB = int(os.environ.get("MIN_FREE_MB", "700"))       # keep this much RAM for the OS + apps
MAX_HISTORY = int(os.environ.get("MAX_HISTORY", "6"))         # chat messages sent per request
CHAT_MAX_TOKENS = int(os.environ.get("CHAT_MAX_TOKENS", "400"))
CHAT_SYSTEM = os.environ.get("CHAT_SYSTEM", "You are a helpful assistant. Reply in the same language as the user; "
                             "if unclear, reply in English. Be concise and accurate.")
THINK_MAX_TOKENS = int(os.environ.get("THINK_MAX_TOKENS", "1500"))  # "think" mode: reasoning + answer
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


def ram_check(model):
    """None if OK, else a human-readable reason. Already-loaded models are always OK."""
    free = mem_available_mb()
    if free is None:
        return None
    loaded = {m["name"]: m for m in ollama_json("/api/ps").get("models", [])}
    if model in loaded or model + ":latest" in loaded:
        return None
    sizes = {m["name"]: m["size"] for m in ollama_json("/api/tags").get("models", [])}
    size = sizes.get(model) or sizes.get(model + ":latest")
    if size is None:
        return f"Model '{model}' is not downloaded. Run: ollama pull {model}"
    need = ram_need_mb(size)
    # models Ollama will unload to make room (it keeps at most OLLAMA_MAX_LOADED_MODELS)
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


def build_context(question, use_docs, use_web):
    """Context from your docs and/or the web. Returns (ctx or None, sources, instructions)."""
    parts, sources, hits = [], [], []
    if use_docs:
        ctx, hits = rag.context(question)
        if ctx:
            parts.append(ctx)
            sources += sorted({h["src"] for h in hits})
        else:
            sources.append("(no doc index: run make index)")
    if use_web:
        try:
            wctx, results = web.context(question, start=len(hits) + 1)
            if wctx:
                parts.append(wctx)
                sources += [r["url"] for r in results if r["snippet"]]
            else:
                sources.append("(web: no results)")
        except RuntimeError as e:
            sources.append(f"(web search failed: {e})")
    instructions = rag.WEB_INSTRUCTIONS if use_web else rag.INSTRUCTIONS
    if not parts:
        return None, sources, instructions
    return now_note() + "\n\n" + "\n\n".join(parts), sources, instructions


def ask(q):
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": q + "\n\n(" + now_note() + ")"}]
    options = {"num_predict": 120}
    use_docs, use_web = os.environ.get("RAG") == "1", os.environ.get("WEB") == "1"
    if use_docs or use_web:  # ESP32 answers from your docs and/or the web
        ctx, _, instructions = build_context(q, use_docs, use_web)
        if ctx:
            messages = rag.build_messages(q, ctx, instructions=instructions)
            options = dict(rag.GEN_OPTIONS, num_predict=120)
    problem = ram_check(MODEL)
    if problem:
        raise RuntimeError(problem)
    with GEN_LOCK, with_think_fallback({"model": MODEL, "stream": False, "think": False, "keep_alive": rag.KEEP_ALIVE,
                                        "messages": messages, "options": options}) as r:
        return json.load(r)["message"]["content"].strip()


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
        if self.path == "/api/tags":
            try:
                with ollama("/api/tags", timeout=15) as r:
                    return self._send(200, r.read())
            except Exception as e:
                return self._err(502, str(e))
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
            no_results_note = ""
            if use_docs or use_web:  # "use my docs" / "use internet": add matching extracts as context
                ctx, sources, instructions = build_context(last, use_docs, use_web)
                if ctx:
                    # keep only the previous Q+A pair: old turns cost prompt time on every question
                    history = [m for m in msgs[:-1] if m["role"] in ("user", "assistant")][-2:]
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
            if not (use_docs or use_web):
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

        with GEN_LOCK:  # one generation at a time on small hardware
            try:
                r = with_think_fallback(body)
            except Exception as e:
                return self._err(502, str(e))
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            if sources is not None:
                self.wfile.write((json.dumps({"sources": sources}) + "\n").encode())
            with r:
                for line in r:  # stream tokens to the browser as they arrive
                    try:
                        self.wfile.write(line)
                        self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError):
                        break  # browser closed: stop generating

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    print(f"Edge Lab server on http://0.0.0.0:{PORT}  (chat page: http://localhost:{PORT}/)  ESP32 model: {MODEL}  "
          f"RAM guard: keep {MIN_FREE_MB} MB free", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
