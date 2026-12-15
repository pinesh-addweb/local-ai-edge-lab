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
import functools, json, os, re, sys, urllib.error, urllib.parse, urllib.request
from html import unescape

PROVIDER = os.environ.get("WEB_SEARCH", "wikipedia").lower()
SEARXNG_URL = os.environ.get("SEARXNG_URL", "http://localhost:8888").rstrip("/")
WEB_RESULTS = int(os.environ.get("WEB_RESULTS", "3"))           # results given to the model
SNIPPET_CHARS = int(os.environ.get("WEB_SNIPPET_CHARS", "300"))  # per result: every token costs reading time on a CPU
WEB_FETCH = int(os.environ.get("WEB_FETCH", "0"))               # also read the text of the top N pages (slower)
WEB_PAGE_CHARS = int(os.environ.get("WEB_PAGE_CHARS", "1200"))  # chars kept per fetched page
WEB_LANG = os.environ.get("WEB_LANG", "en")
TIMEOUT = float(os.environ.get("WEB_TIMEOUT", "10"))
WEB_MIN_MATCH = float(os.environ.get("WEB_MIN_MATCH", "0.4"))   # min share of question key words in a result
# Honest tool identification (Wikimedia robot policy); override with WEB_USER_AGENT to add your project URL
UA = os.environ.get("WEB_USER_AGENT", "AIEdgeLab/1.0 (self-hosted local assistant; python-urllib)")


MAX_BYTES = int(os.environ.get("WEB_MAX_BYTES", str(2_000_000)))  # read at most this much of any page


def public_url(url):
    """Only ordinary web pages: http(s), and a host that resolves to public internet addresses only (a search
    result or redirect must never make this computer read its own services, the router or the home network)."""
    import ipaddress, socket
    p = urllib.parse.urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return False
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80))
    except (OSError, ValueError):
        return False
    return bool(infos) and all(ipaddress.ip_address(i[4][0].split("%")[0]).is_global for i in infos)


class _PublicRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not public_url(newurl):
            raise urllib.error.URLError("redirect to a private or non-web address blocked")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_public_opener = urllib.request.build_opener(_PublicRedirects)


def _get(url, data=None, public_only=False):
    """public_only: a page found on the web (not our own search service): public addresses only."""
    if public_only and not public_url(url):
        raise urllib.error.URLError("only public http(s) pages are read")
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Accept-Language": WEB_LANG})
    with (_public_opener.open if public_only else urllib.request.urlopen)(req, timeout=TIMEOUT) as r:
        return r.read(MAX_BYTES).decode(r.headers.get_content_charset() or "utf-8", errors="ignore")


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


# engines for normal web search. Google / DuckDuckGo often block a home server with CAPTCHAs or "too many requests";
# Brave, Bing and Yahoo answer reliably. When a search comes back empty, the backup set is tried.
WEB_ENGINES = os.environ.get("WEB_ENGINES", "brave,bing,yahoo,google,duckduckgo")
WEB_ENGINES_BACKUP = os.environ.get("WEB_ENGINES_BACKUP", "brave,bing,yahoo,mojeek,startpage,qwant")


def searxng(q, n, news=False, time_range=None):
    params = {"q": q, "format": "json", "language": WEB_LANG}
    if news:
        params["categories"] = "news"   # news engines: current headlines with dates
    elif WEB_ENGINES:
        params["engines"] = WEB_ENGINES
    if time_range:
        params["time_range"] = time_range  # day / week / month / year: only pages from that period
    data = json.loads(_get(f"{SEARXNG_URL}/search?" + urllib.parse.urlencode(params)))
    if not data.get("results") and not news and WEB_ENGINES_BACKUP and params.get("engines") != WEB_ENGINES_BACKUP:
        params["engines"] = WEB_ENGINES_BACKUP  # the usual engines are blocking us right now
        data = json.loads(_get(f"{SEARXNG_URL}/search?" + urllib.parse.urlencode(params)))
    return [{"title": r.get("title", ""), "url": r.get("url", ""),
             "snippet": ((r.get("publishedDate") or "")[:10] + " " if news and r.get("publishedDate") else "")
             + r.get("content", "")} for r in data.get("results", [])
            if urllib.parse.urlparse(r.get("url", "")).hostname][:n]  # "http:///go/…" ad links have no site


PROVIDERS = {"wikipedia": wikipedia, "searxng": searxng}


sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def fetch_page(url, chars=20000):
    """Readable text of a whole page (scripts/styles/menus dropped)."""
    from rag import _html_to_text
    html = re.sub(r"(?is)<(nav|footer|header|aside|form|script|style)\b.*?</\1>", " ", _get(url, public_only=True))
    return _html_to_text(html)[:chars]


def fetch_text(url):
    """Readable text of a page (scripts/styles/menus dropped), trimmed."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from rag import _html_to_text  # same cleaner as for indexed .html files
    html = _get(url, public_only=True)
    html = re.sub(r"(?is)<(nav|footer|header|aside|form)\b.*?</\1>", " ", html)
    return _html_to_text(html)[:WEB_PAGE_CHARS]


# "today", "latest", "this week"… → search only recent pages (SearXNG time_range)
_RECENT = [("day", re.compile(r"(?i)\b(today'?s?|todays|tonight|right now|now|currently|live|this morning|"
                              r"this evening|breaking|yesterday)\b")),
           ("week", re.compile(r"(?i)\b(latest|recent(ly)?|current|this week|newest|upcoming|trending)\b")),
           ("month", re.compile(r"(?i)\b(this month|last month)\b")),
           ("year", re.compile(r"(?i)\b(this year)\b"))]


def recency(q):
    """'gold price today' → 'day'; 'latest iPhone' → 'week'; no time words → None."""
    return next((tr for tr, rx in _RECENT if rx.search(q)), None)


NEWS = re.compile(r"(?i)\b(news|headlines?|breaking|trending|happening|current events)\b")


def is_news(q):
    return bool(NEWS.search(q))


REALTIME = re.compile(r"(?i)\b(price|prices|stock|stocks|share price|sensex|nifty|score|scores|match|who won|winner|"
                      r"results?|election|poll|release date|released|launch(ed)?|weather|exchange rate|gold rate|"
                      r"petrol|diesel|traffic|flight status|ipl|world cup)\b")


def needs_web(q):
    """Questions only the internet can answer well: news, prices, scores, anything 'today' / 'latest'."""
    return is_news(q) or recency(q) in ("day", "week") or bool(REALTIME.search(q))


_NEWS_WORDS = re.compile(r"(?i)\b(toda?y'?s?|tonight|latest|hot|top|best|biggest|main|breaking|trending|"
                         r"news|headlines?|stories|happening|current events|now|right|what|whats|what's|are|is|the|"
                         r"of|in|on|for|\d+)\b")


def news_query(q):
    """'todays hot news top 5' → 'news'; 'latest cricket news' → 'cricket news' (the topic, if any)."""
    topic = re.sub(r"[^\w\s-]", " ", _NEWS_WORDS.sub(" ", clean_query(q)))
    topic = re.sub(r"\s+", " ", topic).strip()
    return f"{topic} news" if topic else "news"


def fresh(results, days=7):
    """Newest first; drop dated results older than `days` (undated ones go last)."""
    import datetime
    cutoff = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    dated = [r for r in results if re.match(r"\d{4}-\d\d-\d\d", r["snippet"])]
    undated = [r for r in results if r not in dated]
    return sorted((r for r in dated if r["snippet"][:10] >= cutoff), key=lambda r: r["snippet"][:10], reverse=True) + undated


@functools.lru_cache(maxsize=64)
def _search_cached(q, n, provider, news, hour, time_range=None):  # hour: fresh results are cached for at most an hour
    if provider == "searxng":
        return tuple(searxng(q, n, news, time_range))
    return tuple(PROVIDERS[provider](q, n))


def search(q, n=WEB_RESULTS, news=False, time_range=None):
    """Search results (cached). Raises RuntimeError with a readable message on failure."""
    if PROVIDER not in PROVIDERS:
        raise RuntimeError(f"Unknown WEB_SEARCH={PROVIDER} (use: {', '.join(PROVIDERS)})")
    if news and PROVIDER != "searxng":
        raise RuntimeError("news needs WEB_SEARCH=searxng (Wikipedia has no current news)")
    try:
        import time
        tr = time_range if PROVIDER == "searxng" else None  # Wikipedia has no date filter
        results = [dict(r) for r in _search_cached(q.strip(), n, PROVIDER, news, int(time.time() // 3600) if news or tr else 0,
                                                   tr)]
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
                     r"on (the )?(internet|web))\b[,:?]?")


def clean_query(q):
    """'use internet and let me know todays date?' → 'todays date?' (what the search engine should see)."""
    return re.sub(r"\s+", " ", _FILLER.sub(" ", q)).strip(" ,.") or q


def _cut(text, n=SNIPPET_CHARS):
    """Shorten at a sentence or word end."""
    text = " ".join(text.split())
    if len(text) <= n:
        return text
    cut = text[:n]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    return cut[:end + 1] if end > n * 0.6 else cut.rsplit(" ", 1)[0] + "…"


# news questions that want the headlines themselves ("top news today") get them listed exactly, without the model
_NEWS_THINK = re.compile(r"(?i)\b(why|explain|summari[sz]e|analy[sz]e|impact|opinion|mean|means|affect|cause)\b")


def headlines(q, n=5):
    """Current headlines for a news question, newest first ([] when it is not a plain headlines question)."""
    if not is_news(q) or _NEWS_THINK.search(q):
        return []
    want = re.search(r"(?i)\btop\s+(\d{1,2})\b", q)
    n = min(int(want[1]), 10) if want else n
    tr = recency(q)
    seen, out = set(), []
    for r in fresh(search(news_query(clean_query(q)), 20, news=True), days=2 if tr == "day" else 7):
        key = re.sub(r"\W+", " ", r["title"].lower()).strip()[:50]
        if r["title"] and key not in seen:
            seen.add(key)
            out.append(r)
    return out[:n]


DEEP_PAGES = int(os.environ.get("WEB_DEEP_PAGES", "2"))       # "internet" ticked: pages read in full
DEEP_CHARS = int(os.environ.get("WEB_DEEP_CHARS", "600"))     # chars kept per page read in full


_JUNK = re.compile(r"(?i)cookie|web beacons|skip to (main )?content|breadcrumb|sign in|log in|subscribe|newsletter|"
                   r"privacy policy|all rights reserved|accept|do not track")


def best_passages(q, text, n=DEEP_CHARS if "DEEP_CHARS" in globals() else 900):
    """The sentences of a page that best match the question (in page order), up to n chars: no menus or banners."""
    from rag import _stems
    qs = _stems(q)
    sents = [x.strip() for x in re.split(r"(?<=[.!?])\s+|\s+#+\s+", text) if 25 <= len(x.strip()) <= 600]
    scored = sorted(((len(qs & _stems(x)) - (2 if _JUNK.search(x) else 0), i) for i, x in enumerate(sents)), reverse=True)
    keep, size = [], 0
    for score, i in scored:
        if score <= 0 or size > n:
            break
        keep.append(i); size += len(sents[i]) + 1
    return " ".join(sents[i] for i in sorted(keep))[:n + 200]


def _read_pages(results, n, q=""):
    """Replace the snippets of the top n results with the best-matching text of the pages (in parallel)."""
    import threading
    def run(r):
        try:
            text = best_passages(q, fetch_page(r["url"])) if q else fetch_text(r["url"])
            if len(text) > len(r["snippet"]):
                r["snippet"], r["read"] = text, True
        except Exception:
            pass
    threads = [threading.Thread(target=run, args=(r,), daemon=True) for r in results[:n]]
    for t in threads:
        t.start()
    for t in threads:
        t.join(TIMEOUT + 2)


def context(q, start=1, limit=None, deep=False, site=None, sites=()):
    """Numbered web context block (numbering continues after doc chunks) + result list.
    Off-topic results are dropped: they only confuse a small model.
    deep: also read the top pages in full; site: search that official site first (e.g. drupal.org)."""
    news, tr = is_news(q), recency(q)
    q = clean_query(q)
    if news:  # headlines rarely repeat the question's words ("hot", "top 5"): search the topic, keep recent ones
        results = fresh(search(news_query(q), 20, news=True), days=2 if tr == "day" else 7)[:max(WEB_RESULTS, 5)]
    else:
        results = [r for r in search(q, time_range=tr) if relevance(q, r) >= WEB_MIN_MATCH]
        if not results and tr:  # nothing that recent: older pages, marked so the answer can say so
            results = [dict(r, older=True) for r in search(q) if relevance(q, r) >= WEB_MIN_MATCH]
        sites = [x for x in ([site] if site else []) + list(sites) if x]
        if sites:  # official sites first (one search for all of them), then the rest of the web
            try:
                own = [dict(r, official=True) for r in search(q + " (" + " OR ".join(f"site:{x}" for x in sites[:3]) + ")",
                                                              time_range=tr if tr in ("day", "week") and not deep else None)
                       if relevance(q, r) >= WEB_MIN_MATCH * 0.75 and any(x in r["url"] for x in sites)]
            except RuntimeError:
                own = []
            urls = {r["url"] for r in own}
            results = own[:3] + [r for r in results if r["url"] not in urls]
    # no URLs in the prompt (shown to you as sources instead): they cost many tokens and help a small model nothing
    results = [r for r in results if r["snippet"]][:limit or None]
    if deep:
        results = [dict(r) for r in results]
        _read_pages(results, DEEP_PAGES, q)
    parts = [f"[{start + i}] ({'official docs' if r.get('official') else 'web'}: {r['title'][:80]})\n"
             f"{_cut(r['snippet'], DEEP_CHARS if r.get('read') else SNIPPET_CHARS)}" for i, r in enumerate(results)]
    return "\n\n".join(parts), results


if __name__ == "__main__":
    for r in search(" ".join(sys.argv[1:]) or "Raspberry Pi 5"):
        print(f"- {r['title']}\n  {r['url']}\n  {r['snippet'][:200]}\n")
