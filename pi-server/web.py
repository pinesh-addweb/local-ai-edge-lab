#!/usr/bin/env python3
"""Optional web search for answers that need fresh / outside facts (stdlib only).

Used only when "use internet" is ticked in the chat (or WEB=1 for the ESP32 /ask endpoint).
The question is then sent to the search provider; everything else stays local.

  WEB_SEARCH=wikipedia    default. Wikipedia API, no key: fast, reliable for general facts (not news/prices)
  WEB_SEARCH=searxng      full web search via your own SearXNG (SEARXNG_URL, see home-server/): queries
                          Google/Bing/DuckDuckGo/... for you, no API key, no tracking
(Public search pages such as DuckDuckGo block scripts, so they are not scraped directly.)
  python3 web.py "raspberry pi 5 ram sizes"     # test from the terminal
"""
import functools, json, os, re, sys, urllib.parse, urllib.request
from html import unescape

PROVIDER = os.environ.get("WEB_SEARCH", "wikipedia").lower()
SEARXNG_URL = os.environ.get("SEARXNG_URL", "http://localhost:8888").rstrip("/")
WEB_RESULTS = int(os.environ.get("WEB_RESULTS", "4"))           # results given to the model
WEB_FETCH = int(os.environ.get("WEB_FETCH", "0"))               # also read the text of the top N pages (slower)
WEB_PAGE_CHARS = int(os.environ.get("WEB_PAGE_CHARS", "1200"))  # chars kept per fetched page
WEB_LANG = os.environ.get("WEB_LANG", "en")
TIMEOUT = float(os.environ.get("WEB_TIMEOUT", "10"))
WEB_MIN_MATCH = float(os.environ.get("WEB_MIN_MATCH", "0.4"))   # min share of question key words in a result
# Honest tool identification (Wikimedia robot policy); override with WEB_USER_AGENT to add your project URL
UA = os.environ.get("WEB_USER_AGENT", "AIEdgeLab/1.0 (self-hosted local assistant; python-urllib)")


def _get(url, data=None):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Accept-Language": WEB_LANG})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read().decode(r.headers.get_content_charset() or "utf-8", errors="ignore")


def _clean(html):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", "", html))).strip()


# ── providers: each returns [{"title", "url", "snippet"}] ───────────────────
def parse_wikipedia(data, lang=WEB_LANG):
    pages = sorted(data.get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 0))
    return [{"title": p["title"], "url": f"https://{lang}.wikipedia.org/wiki/" + urllib.parse.quote(p["title"].replace(" ", "_")),
             "snippet": p.get("extract", "").strip()} for p in pages if p.get("extract")]


def wikipedia(q, n):
    params = urllib.parse.urlencode({"action": "query", "format": "json", "generator": "search", "gsrsearch": q,
                                     "gsrlimit": n, "prop": "extracts", "exintro": 1, "explaintext": 1,
                                     "exsentences": 4})
    return parse_wikipedia(json.loads(_get(f"https://{WEB_LANG}.wikipedia.org/w/api.php?{params}")))[:n]


def searxng(q, n):
    data = json.loads(_get(f"{SEARXNG_URL}/search?" + urllib.parse.urlencode({"q": q, "format": "json",
                                                                               "language": WEB_LANG})))
    return [{"title": r.get("title", ""), "url": r.get("url", ""), "snippet": r.get("content", "")}
            for r in data.get("results", [])][:n]


PROVIDERS = {"wikipedia": wikipedia, "searxng": searxng}


sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def fetch_text(url):
    """Readable text of a page (scripts/styles/menus dropped), trimmed."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from rag import _html_to_text  # same cleaner as for indexed .html files
    html = _get(url)
    html = re.sub(r"(?is)<(nav|footer|header|aside|form)\b.*?</\1>", " ", html)
    return _html_to_text(html)[:WEB_PAGE_CHARS]


@functools.lru_cache(maxsize=64)
def _search_cached(q, n, provider):
    return tuple(PROVIDERS[provider](q, n))


def search(q, n=WEB_RESULTS):
    """Search results (cached). Raises RuntimeError with a readable message on failure."""
    if PROVIDER not in PROVIDERS:
        raise RuntimeError(f"Unknown WEB_SEARCH={PROVIDER} (use: {', '.join(PROVIDERS)})")
    try:
        results = [dict(r) for r in _search_cached(q.strip(), n, PROVIDER)]
    except Exception as e:
        raise RuntimeError(f"Web search ({PROVIDER}) failed: {e}")
    for r in results[:WEB_FETCH]:
        try:
            r["snippet"] = fetch_text(r["url"]) or r["snippet"]
        except Exception:
            pass  # keep the snippet
    return results


def relevance(q, r):
    """Share of the question's key words found in a result (0..1); same word stemming as the doc search."""
    from rag import _stems
    qs = _stems(q)
    return len(qs & _stems(r["title"] + " " + r["snippet"])) / len(qs) if qs else 1.0


_FILLER = re.compile(r"(?i)\b(please|kindly|can you|could you|let me k\w*|tell me|i want to know|"
                     r"(use|using|search|check|look up|find)( (on|in|the))* (internet|web|online|google)( and| for)?|"
                     r"on the (internet|web))\b[,:]?")


def clean_query(q):
    """'use internet and let me know todays date?' → 'todays date?' (what the search engine should see)."""
    return re.sub(r"\s+", " ", _FILLER.sub(" ", q)).strip(" ,.") or q


def context(q, start=1):
    """Numbered web context block (numbering continues after doc chunks) + result list.
    Off-topic results are dropped: they only confuse a small model."""
    q = clean_query(q)
    results = [r for r in search(q) if relevance(q, r) >= WEB_MIN_MATCH]
    parts = [f"[{start + i}] (web: {r['title']} - {r['url']})\n{r['snippet']}" for i, r in enumerate(results)
             if r["snippet"]]
    return "\n\n".join(parts), results


if __name__ == "__main__":
    for r in search(" ".join(sys.argv[1:]) or "Raspberry Pi 5"):
        print(f"- {r['title']}\n  {r['url']}\n  {r['snippet'][:200]}\n")
