"""The one Ollama client: every model call in the app goes through here.

- ollama() / ollama_json(): raw HTTP to Ollama
- ram_check(): refuses a model that would leave less than MIN_FREE_MB free (no freezing / swap storms)
- with_think_fallback(): retries without the "think" flag for models that reject it
- generate(): a streamed answer with keep-alive lines while the model is quiet (proxies drop silent connections)
- json_call(): one short JSON reply (understand step, word problems, books): no thinking, temperature 0
- GEN_LOCK: one generation at a time on small hardware
"""
import json, math, os, queue, threading, time, urllib.error, urllib.request

from ram import MIN_FREE_MB, ram_need_mb

KEEP_ALIVE = os.environ.get("KEEP_ALIVE", "30m")  # same default as rag.KEEP_ALIVE


OLLAMA = os.environ.get("OLLAMA_URL", "http://localhost:11434")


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


def generate(body, keepalive_s=10.0):
    """Ollama's stream as raw NDJSON lines, from a worker thread. While nothing comes (waiting for its turn,
    loading, reading a long prompt: a minute or more on a small CPU) a status line every keepalive_s seconds:
    {"status": "Still working… N s"} before the first token, {"ping": N} after. Closing the generator stops the model."""
    q, stop, t0 = queue.Queue(), threading.Event(), time.time()

    def work():
        try:
            with GEN_LOCK:
                if stop.is_set():
                    return
                with with_think_fallback(body) as r:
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
                line = q.get(timeout=keepalive_s)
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


class Reply(dict):
    """A JSON answer that knows how sure the model was: the probability of its least certain word, 0 to 1 (None: Ollama did not say)."""
    sure = None


def _sure(tokens):
    """The least certain step of an answer. One doubtful word (sold or bought, 15 or 50) is enough to make an entry wrong."""
    found = [t["logprob"] for t in tokens or [] if isinstance(t, dict) and isinstance(t.get("logprob"), (int, float))]
    return math.exp(min(found)) if found else None


def json_call(model, system, user, num_predict=160, timeout=120, num_ctx=None, schema=None):
    """One short JSON answer (no thinking, temperature 0) → dict, or None on any failure (callers fall back to rules).
    schema: a JSON schema Ollama enforces while generating: always valid JSON, only allowed values (small models
    otherwise write prose into a field and run out of tokens)."""
    try:
        if ram_check(model):
            return None
    except Exception:  # Ollama is not running: the same as "no model"
        return None
    opts = {"temperature": 0, "num_predict": num_predict}
    if num_ctx:
        opts["num_ctx"] = num_ctx
    req = {"model": model, "stream": False, "think": False, "keep_alive": KEEP_ALIVE, "format": schema or "json", "logprobs": True,
           "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}], "options": opts}
    try:
        with GEN_LOCK:
            with with_think_fallback(req) as r:
                got = json.loads(r.read())
        d = json.loads(got.get("message", {}).get("content", ""))
        if not isinstance(d, dict):
            return None
        d = Reply(d)
        d.sure = _sure(got.get("logprobs"))
        return d
    except Exception:
        return None
