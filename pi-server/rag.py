#!/usr/bin/env python3
"""Local RAG ("chat with your docs") - stdlib only, uses Ollama for embeddings.

  python3 rag.py index            # read ~/ai-edge-lab/docs, build index (re-run after adding files)
  python3 rag.py search "query"   # show the best matching chunks
  python3 rag.py ask "question"   # answer from your docs in the terminal

Supported: .txt .md .rst .csv .json .yml .yaml .html .xml + code (.php .module .inc .theme .install
.twig .js .ts .py .css .scss .sh .java .c .h .cpp .go .ino .sql) + .pdf (pdftotext) + .docx
"""
import csv, functools, hashlib, io, json, math, operator, os, re, subprocess, sys, time, urllib.request, zipfile
from html import unescape

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.environ.get("RAG_DOCS") or os.path.join(BASE, "docs")  # folder or single file; set RAG_DOCS in .env
INDEX = os.environ.get("RAG_INDEX") or os.path.join(BASE, "rag-index.json")
OLLAMA = os.environ.get("OLLAMA_URL", "http://localhost:11434")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "nomic-embed-text")
CHAT_MODEL = os.environ.get("MODEL", "qwen3:1.7b")
# Speed knobs. On a slow CPU every token of context costs time before the first word,
# so keep chunks small and send only a few. Re-run "rag.py index" after changing RAG_CHUNK.
CHUNK = int(os.environ.get("RAG_CHUNK", "600"))         # chars per chunk
OVERLAP = int(os.environ.get("RAG_OVERLAP", "100"))
TOP_K = int(os.environ.get("RAG_K", "2"))               # chunks sent to the model
MAX_CHARS = int(os.environ.get("RAG_MAX_CHARS", "1400"))  # hard cap on context size
SCORE_GAP = float(os.environ.get("RAG_SCORE_GAP", "0.08"))
# Below this a chunk is unrelated to the question (measured with nomic-embed-text: questions about the docs
# score 0.71-0.95, unrelated ones 0.50-0.64). Unrelated chunks only make the model answer "not found".
MIN_SCORE = float(os.environ.get("RAG_MIN_SCORE", "0.65"))
KEYWORD_WEIGHT = float(os.environ.get("RAG_KEYWORD_WEIGHT", "0.15"))  # hybrid search: 0 = embeddings only  # drop chunks much worse than the best
# Low temperature = sticks to the documents; num_predict caps answer length (= time)
GEN_OPTIONS = {"temperature": float(os.environ.get("RAG_TEMPERATURE", "0.1")),
               "num_predict": int(os.environ.get("RAG_MAX_TOKENS", "200"))}
KEEP_ALIVE = os.environ.get("KEEP_ALIVE", "30m")         # unload idle models after this (reload costs 3-7 s)
INSTRUCTIONS = ("You answer questions from the user's documents. Read the CONTEXT and answer the QUESTION "
                "in 1-3 short sentences, in the language of the question (English if unclear), "
                "quoting commands, names and numbers exactly and citing sources like [1]. "
                "Only if the context has nothing related, reply: \"I don't find that in your documents.\"")
WEB_INSTRUCTIONS = ("Answer the QUESTION using the CONTEXT: numbered extracts from the user's documents and/or "
                    "web search results. Answer in 1-4 short sentences, in the language of the question (English if "
                    "unclear), quoting names and numbers exactly and citing sources like [1]. Web results can be "
                    "outdated or wrong: if sources disagree, say so and prefer the user's documents. Never add names, numbers "
                    "or facts that are not in the CONTEXT, even ones you think you know. Only if the "
                    "context has nothing related, reply: \"I couldn't find that.\"")
TEXT_EXT = {".txt", ".md", ".rst", ".csv", ".json", ".yml", ".yaml", ".html", ".htm", ".xml",
            ".php", ".module", ".inc", ".theme", ".install", ".twig", ".js", ".ts", ".py", ".css",
            ".scss", ".sh", ".java", ".c", ".h", ".cpp", ".go", ".ino", ".sql", ".ini", ".conf"}
SKIP_DIRS = {".git", "node_modules", "vendor", "__pycache__", ".idea", "dist", "build",
             # never index secrets / outdated drafts (answers are visible to anyone on the Wi-Fi)
             "credentials", "secrets", "docs-removed-from-repo"}
SKIP_DIRS |= {d.strip() for d in os.environ.get("RAG_SKIP", "").split(",") if d.strip()}
SKIP_FILE = re.compile(r"(^\.env|credential|secret|password|\.key$|\.pem$)", re.I)


def _post(path, body):
    req = urllib.request.Request(OLLAMA + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.load(r)


def embed(texts, prefix):
    # nomic-embed-text expects task prefixes
    return _post("/api/embed", {"model": EMBED_MODEL, "keep_alive": KEEP_ALIVE,
                                 "input": [prefix + t for t in texts]})["embeddings"]


def _html_to_text(html):
    """Readable text: drop scripts/styles, keep headings as markdown (so chunks get section titles)."""
    html = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", html)
    html = re.sub(r"(?is)<title>(.*?)</title>", r"\n# \1\n", html)
    html = re.sub(r"(?is)<h([1-4])[^>]*>(.*?)</h\1>", lambda m: "\n\n" + "#" * int(m.group(1)) + " " + m.group(2) + "\n\n", html)
    html = re.sub(r"(?i)<(br|/p|/li|/tr|/div)[^>]*>", "\n", html)
    text = unescape(re.sub(r"<[^>]+>", "", html))
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n\n", text)).strip()


def _csv_to_text(text, name):
    """Each row as 'column: value; ...' so a chunk without the header line still makes sense."""
    rows = list(csv.reader(io.StringIO(text)))
    if len(rows) < 2:
        return text
    head = [h.strip() for h in rows[0]]
    lines = ["; ".join(f"{h}: {v.strip()}" for h, v in zip(head, r) if v.strip()) for r in rows[1:] if any(r)]
    return f"# {name} (table)\n\n" + "\n\n".join(lines)


def read_file(path):
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".pdf":
            return subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, text=True, timeout=120).stdout
        if ext == ".docx":
            with zipfile.ZipFile(path) as z:
                xml = z.read("word/document.xml").decode("utf8", "ignore")
            return re.sub(r"<[^>]+>", "", re.sub(r"</w:p>", "\n", xml))
        if ext in TEXT_EXT:
            if os.path.getsize(path) > 2_000_000:
                return ""
            with open(path, encoding="utf8", errors="ignore") as f:
                text = f.read()
            if ext in (".html", ".htm"):
                return _html_to_text(text)
            if ext == ".csv":
                return _csv_to_text(text, os.path.basename(path))
            return text
    except Exception as e:
        print("  skip", path, e)
    return ""


def _path(heads):
    return " > ".join(heads[k] for k in sorted(heads)[-2:])  # nearest 2 levels: enough context, few tokens


def _blocks(text):
    """Paragraphs, keeping ``` code fences whole; yields (heading_path, block)."""
    heads, buf, fence = {}, [], False
    for line in text.split("\n") + [""]:
        if line.strip().startswith("```"):
            fence = not fence
        if not fence and not line.strip() and buf:
            yield _path(heads), "\n".join(buf).strip()
            buf = []
            continue
        m = None if fence else re.match(r"(#{1,4})\s+(.*)", line)
        if m:  # markdown heading: flush, then remember it as context for following blocks
            if buf:
                yield _path(heads), "\n".join(buf).strip()
                buf = []
            lvl = len(m.group(1))
            heads = {k: v for k, v in heads.items() if k < lvl}
            heads[lvl] = m.group(2).strip()
            continue
        if line.strip() or fence:
            buf.append(line)


def _split_long(block):
    """Hard-split a block longer than CHUNK at line breaks (or anywhere, as last resort)."""
    out = []
    while len(block) > CHUNK:
        cut = block.rfind("\n", CHUNK // 2, CHUNK)
        cut = cut if cut > 0 else CHUNK
        out.append(block[:cut].strip())
        block = block[max(cut - OVERLAP, 1) if cut == CHUNK else cut:].strip()
    return out + [block] if block else out


def chunks(text):
    """Pack whole paragraphs into ~CHUNK-char chunks, each prefixed with its section heading,
    so a small chunk still says what it is about (better search + better answers)."""
    text = re.sub(r"\n{3,}", "\n\n", text.replace("\r", "")).strip()
    out, cur, cur_head = [], [], None

    def flush():
        if cur:
            body = "\n\n".join(cur)
            out.append((f"## {cur_head}\n" if cur_head else "") + body)

    for head, block in _blocks(text):
        for piece in _split_long(block):
            size = sum(len(c) + 2 for c in cur)
            if cur and (head != cur_head or size + len(piece) > CHUNK):
                flush()
                # carry the last paragraph over when staying in the same section (overlap)
                cur = [cur[-1]] if head == cur_head and len(cur[-1]) <= OVERLAP else []
            cur_head = head
            cur.append(piece)
    flush()
    return [c for c in out if len(c) > 30]


def _key(src, text):
    return hashlib.sha1(f"{src}\n{text}".encode()).hexdigest()[:16]


def _save(path, items):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"model": EMBED_MODEL, "items": items}, f)
    os.replace(tmp, path)  # atomic: a running server never reads a half-written index


def _old_vectors(*paths):
    """Vectors from the previous index / an interrupted run, reused for unchanged chunks."""
    known = {}
    for path in paths:
        try:
            with open(path) as f:
                data = json.load(f)
            if data.get("model") == EMBED_MODEL:
                known.update({_key(i["src"], i["text"]): i["vec"] for i in data["items"] if "vec" in i})
        except (OSError, ValueError, KeyError):
            pass
    return known


def build_index():
    items = []
    if os.path.isfile(DOCS):  # RAG_DOCS may point at a single file
        walk = [(os.path.dirname(DOCS), [], [os.path.basename(DOCS)])]
        base = os.path.dirname(DOCS)
    else:
        os.makedirs(DOCS, exist_ok=True)
        walk, base = os.walk(DOCS), DOCS
    for root, dirs, files in walk:
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in sorted(files):
            if SKIP_FILE.search(name):
                continue
            path = os.path.join(root, name)
            parts = chunks(read_file(path))
            if parts:
                rel = os.path.relpath(path, base)
                print(f"  {rel}: {len(parts)} chunks")
                items += [{"src": rel, "text": c} for c in parts]
    if not items:
        print(f"No documents found. Put files in {DOCS} and run again.")
        return
    partial = INDEX + ".partial"
    known = _old_vectors(INDEX, partial, *REUSE_FROM)
    todo = []
    for it in items:
        vec = known.get(_key(it["src"], it["text"]))
        if vec:
            it["vec"] = vec
        else:
            todo.append(it)
    print(f"{len(items)} chunks: {len(items) - len(todo)} unchanged (reused), {len(todo)} to embed with {EMBED_MODEL}")
    t0, batch_n = time.time(), int(os.environ.get("RAG_BATCH", "8"))
    for b in range(0, len(todo), batch_n):
        batch = todo[b:b + batch_n]
        for it, vec in zip(batch, embed([f"{it['src']}\n{it['text']}" for it in batch], "search_document: ")):
            it["vec"] = [round(x, 5) for x in vec]
        done = min(b + batch_n, len(todo))
        eta = (time.time() - t0) / done * (len(todo) - done)
        print(f"  {done}/{len(todo)}  ~{eta / 60:.0f} min left   ", end="\r", flush=True)
        if (b // batch_n) % 10 == 9:  # checkpoint: Ctrl+C / crash keeps finished work
            _save(partial, [i for i in items if "vec" in i])
    _save(INDEX, items)
    if os.path.exists(partial):
        os.remove(partial)
    print(f"\nSaved index: {INDEX} ({len(items)} chunks)")


REUSE_FROM = []  # other index files whose vectors may be reused (same text = same vector)

_cache = {"mtime": None, "items": [], "idf": {}}


def _unit(v):
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


_STOP = set("""a an and are as at be by can do does for from has have how i in is it its many much of on or
should the their there this to was we what when where which who why will with you your about into than then them
they our us not no yes any all must me my let know tell please could would kindly give show find check
search use using internet web online google""".split())


def _stems(text):
    """Crude stemming: first 5 letters of each word (invoices≈invoice, comply≈compliant). Language-agnostic."""
    text = text.lower()
    words = re.findall(r"[a-z0-9]+", text)                       # parts: core_enrol_get → core, enrol, get
    words += re.findall(r"[a-z0-9]+(?:[_.:-][a-z0-9]+)+", text)  # whole identifiers too: core_enrol_get…
    return {w[:5] if w.isalpha() else w for w in words if w not in _STOP and len(w) > 1}


def _keyword_score(qs, it, idf):
    """Share of the question's (rare-word weighted) keywords found in the chunk: 0..1."""
    total = sum(idf.get(t, 0) for t in qs)
    return sum(idf[t] for t in qs if t in it["stems"]) / total if total else 0.0


def _load():
    if not os.path.exists(INDEX):
        return []
    m = os.path.getmtime(INDEX)
    if _cache["mtime"] != m:  # reload automatically after re-indexing
        with open(INDEX) as f:
            items = json.load(f)["items"]
        df = {}
        for it in items:
            it["unit"] = _unit(it.pop("vec"))  # pre-normalised: search is one dot product per chunk
            it["stems"] = _stems(it["text"])
            for t in it["stems"]:
                df[t] = df.get(t, 0) + 1
        n = len(items)
        _cache.update(mtime=m, items=items, idf={t: math.log(1 + n / c) for t, c in df.items()})
        _query_vec.cache_clear()
    return _cache["items"]


@functools.lru_cache(maxsize=256)
def _query_vec(query):
    return tuple(_unit(embed([query], "search_query: ")[0]))  # repeated questions skip the embed call


def search(query, k=TOP_K):
    items = _load()
    if not items:
        return []
    q = _query_vec(query.strip())
    qs, idf = _stems(query), _cache["idf"]
    # hybrid: meaning (embedding cosine) + exact keywords (catches names, codes, numbers)
    scored = sorted(((sum(map(operator.mul, q, it["unit"])) + KEYWORD_WEIGHT * _keyword_score(qs, it, idf), it)
                     for it in items), key=lambda s: -s[0])
    return [dict(score=round(s, 3), src=it["src"], text=it["text"]) for s, it in scored[:k]]


def context(query, k=TOP_K):
    """Best-matching chunks as one compact context string (small = fast first word)."""
    hits = [h for h in search(query, k) if h["score"] >= MIN_SCORE]
    if not hits:
        return None, []
    best = hits[0]["score"]
    hits = [h for h in hits if h["score"] >= best - SCORE_GAP]
    parts, used = [], 0
    for i, h in enumerate(hits):
        block = f"[{i + 1}] ({h['src']})\n{h['text']}"
        if parts and used + len(block) > MAX_CHARS:
            hits = hits[:i]
            break
        parts.append(block[:MAX_CHARS])
        used += len(block)
    return "\n\n".join(parts), hits


def build_messages(query, ctx, history=(), instructions=None):
    """Fixed instructions first (Ollama reuses them from its prompt cache), docs + question last."""
    return ([{"role": "system", "content": instructions or INSTRUCTIONS}] + list(history)
            + [{"role": "user", "content": f"CONTEXT:\n{ctx}\n\nQUESTION: {query}"}])


def context_prompt(query, k=TOP_K):
    """Backward-compatible: one system message with instructions + context."""
    ctx, hits = context(query, k)
    return (INSTRUCTIONS + "\n\nCONTEXT:\n" + ctx if ctx else None), hits


if __name__ == "__main__":
    os.umask(0o077)  # files it writes (doc index, results, questions) hold your documents: only you read them
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "index":
        build_index()
    elif cmd == "search" and len(sys.argv) > 2:
        for h in search(" ".join(sys.argv[2:])):
            print(f"--- {h['score']}  {h['src']}\n{h['text'][:300]}\n")
    elif cmd == "ask" and len(sys.argv) > 2:
        q = " ".join(sys.argv[2:])
        ctx, hits = context(q)
        if not ctx:
            sys.exit("Index is empty: run  python3 rag.py index")
        r = _post("/api/chat", {"model": CHAT_MODEL, "stream": False, "think": False, "keep_alive": KEEP_ALIVE,
                                "messages": build_messages(q, ctx), "options": GEN_OPTIONS})
        print(r["message"]["content"].strip())
        print("\nSources:", ", ".join(sorted({h["src"] for h in hits})))
    else:
        print(__doc__)
