#!/usr/bin/env python3
"""Facts from official sources, checked before the web search when "internet" is ticked.

The model gets these first, marked "official", so versions and support dates come from the source of truth
rather than from old blog posts:
  endoflife.date        versions + support / security end dates: Drupal, PHP, Python, Node.js, Django, Laravel,
                        Symfony, MySQL, PostgreSQL, Ubuntu, WordPress… (it reads them from each project's releases)
  updates.drupal.org    Drupal modules: latest stable release and which Drupal core versions it supports
  PyPI / npm / Packagist  latest version of a named package
Free, no keys; only the product or package name is sent. Results cached for an hour.
  python3 official.py "drupal 11 custom module with a webform handler"
"""
import json, os, re, sys, threading, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

TIMEOUT = float(os.environ.get("OFFICIAL_TIMEOUT", "6"))
UA = os.environ.get("WEB_USER_AGENT", "AIEdgeLab/1.0 (self-hosted local assistant; python-urllib)")
_cache, _lock = {}, threading.Lock()


def _get(url, seconds=3600):
    with _lock:
        hit = _cache.get(url)
    if hit and time.time() - hit[0] < seconds:
        return hit[1]
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        data = r.read().decode("utf-8", errors="ignore")
    with _lock:
        _cache[url] = (time.time(), data)
    return data


# word in the question → endoflife.date product
PRODUCTS = {"drupal": "drupal", "php": "php", "python": "python", "node": "nodejs", "nodejs": "nodejs",
            "node.js": "nodejs", "django": "django", "laravel": "laravel", "symfony": "symfony", "mysql": "mysql",
            "mariadb": "mariadb", "postgres": "postgresql", "postgresql": "postgresql", "ubuntu": "ubuntu",
            "debian": "debian", "wordpress": "wordpress", "magento": "magento", "typo3": "typo3", "react": "react",
            "angular": "angular", "vue": "vue", "nginx": "nginx", "redis": "redis", "mongodb": "mongodb",
            "kubernetes": "kubernetes", "go": None, "golang": "go", "ruby": "ruby", "rails": "rails", "java": "oracle-jdk",
            "jquery": "jquery", "elasticsearch": "elasticsearch", "solr": "solr", "composer": None, "drush": None,
            "tailwind": "tailwind-css", "bootstrap": "bootstrap", "nextjs": "nextjs", "next.js": "nextjs"}
PACKAGES = {"pypi": ["python", "pip", "pypi", "django", "flask", "fastapi"],
            "npm": ["npm", "node", "nodejs", "javascript", "typescript", "react", "vue", "angular", "next.js", "nextjs"],
            "packagist": ["php", "composer", "packagist", "laravel", "symfony", "drupal", "drush"]}
PACKAGIST_NAMES = {"laravel": "laravel/framework", "symfony": "symfony/symfony", "drush": "drush/drush",
                   "phpunit": "phpunit/phpunit", "composer": "composer/composer", "guzzle": "guzzlehttp/guzzle"}
VERSIONISH = re.compile(r"(?i)\b(version|versions|latest|release[sd]?|upgrade|update|install|compatib\w*|support\w*|"
                        r"eol|end of life|deprecated|require[sd]?|requirements?|new|newest|current)\b")
CODEISH = re.compile(r"(?i)\b(code|module|plugin|theme|function|class|api|hook|service|controller|form|entity|"
                     r"write|create|build|make|fix|error|bug|exception|example|migrate|migration|composer|install)\b")
_STOP = set("a an the of for to in on and or with my our your this that new custom drupal core contrib module modules "
            "write create make build fix need needs want how what which is are code some any using use".split())


def _dates(r):
    """endoflife.date gives a date or a flag: support true = still supported; eol true = already ended."""
    s, e = r.get("support"), r.get("eol")
    support = s if isinstance(s, str) else ("ongoing" if s else "ended")
    eol = e if isinstance(e, str) else ("ended" if e else "ongoing")
    return support, eol


def product(slug, n=3):
    """'Drupal 11.4: latest 11.4.14 (2026-11-25); active support until …, security support until …'."""
    rows = json.loads(_get(f"https://endoflife.date/api/{slug}.json"))[:n]
    name = slug.replace("-", " ").title().replace("Php", "PHP").replace("Nodejs", "Node.js").replace("Postgresql", "PostgreSQL")
    out = []
    for r in rows:
        support, eol = _dates(r)
        sup = f"active support until {support}" if support[0].isdigit() else f"active support {support}"
        sec = f"security support until {eol}" if eol[0].isdigit() else f"security support {eol}"
        out.append(f"{name} {r['cycle']}: latest {r.get('latest', '?')} ({r.get('latestReleaseDate', '?')}); {sup}; {sec}")
    return out, f"https://endoflife.date/{slug}"


def drupal_project(name):
    """Latest stable release of a Drupal module and the core versions it supports, or None."""
    try:
        root = ET.fromstring(_get(f"https://updates.drupal.org/release-history/{name}/current"))
    except Exception:
        return None
    title = root.findtext("title")
    if not title:
        return None
    for rel in root.iter("release"):
        v = rel.findtext("version") or ""
        if rel.findtext("status") == "published" and "-" not in v:
            core = rel.findtext("core_compatibility") or "?"
            when = time.strftime("%Y-%m-%d", time.gmtime(int(rel.findtext("date") or 0)))
            return (f"Drupal module {title} ({name}): latest stable {v} ({when}), works with Drupal core {core}; "
                    f"install: composer require drupal/{name}"), f"https://www.drupal.org/project/{name}"
    return None


def _drupal_modules(q):
    names = re.findall(r"(?i)\b([a-z][a-z0-9_]{2,40})\s+module\b", q) + \
            re.findall(r"(?i)\bmodule\s+(?:called\s+|named\s+)?([a-z][a-z0-9_]{2,40})\b", q) + \
            re.findall(r"(?i)drupal\.org/project/([a-z0-9_]+)", q)
    return [n.lower() for n in dict.fromkeys(names) if n.lower() not in _STOP][:2]


def package(eco, name):
    try:
        if eco == "pypi":
            j = json.loads(_get(f"https://pypi.org/pypi/{urllib.parse.quote(name)}/json"))
            req = j["info"].get("requires_python") or "any"
            return f"PyPI package {name}: latest {j['info']['version']} (needs Python {req})", f"https://pypi.org/project/{name}/"
        if eco == "npm":
            j = json.loads(_get(f"https://registry.npmjs.org/{urllib.parse.quote(name)}/latest"))
            node = (j.get("engines") or {}).get("node")
            return (f"npm package {name}: latest {j['version']}" + (f" (needs Node {node})" if node else ""),
                    f"https://www.npmjs.com/package/{name}")
        full = PACKAGIST_NAMES.get(name, name if "/" in name else None)
        if not full:
            return None
        j = json.loads(_get(f"https://repo.packagist.org/p2/{full}.json"))
        rel = next(v for v in j["packages"][full] if not re.search(r"(?i)dev|alpha|beta|rc", v["version"]))
        php = (rel.get("require") or {}).get("php", "?")
        return f"Packagist {full}: latest {rel['version']} (needs PHP {php})", f"https://packagist.org/packages/{full}"
    except Exception:
        return None


def facts(q):
    """(lines, sources) of official facts for the question; empty when nothing official applies."""
    words = [w.lower() for w in re.findall(r"[A-Za-z][\w.\-]*", q)]
    wanted = VERSIONISH.search(q) or CODEISH.search(q)
    if not wanted:
        return [], []
    jobs = []
    for slug in dict.fromkeys(PRODUCTS[w] for w in words if PRODUCTS.get(w)):
        jobs.append(lambda s=slug: product(s))
    if "drupal" in words:
        for m in _drupal_modules(q):
            jobs.append(lambda m=m: drupal_project(m))
    if VERSIONISH.search(q):
        for eco, hints in PACKAGES.items():
            if any(h in words for h in hints):
                for w in dict.fromkeys(w for w in words if w not in _STOP and w not in hints and len(w) > 2
                                       and not PRODUCTS.get(w) and w not in VERSIONISH.pattern):
                    jobs.append(lambda e=eco, w=w: package(e, w))
                for w in (w for w in words if w in PACKAGIST_NAMES and eco == "packagist"):
                    jobs.append(lambda w=w: package("packagist", w))
    jobs = jobs[:6]
    results = [None] * len(jobs)

    def run(i, job):
        try:
            results[i] = job()
        except Exception:
            results[i] = None
    threads = [threading.Thread(target=run, args=(i, j), daemon=True) for i, j in enumerate(jobs)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(TIMEOUT + 2)
    lines, sources = [], []
    for r in results:
        if r:
            text, src = r
            lines += text if isinstance(text, list) else [text]
            if src not in sources:
                sources.append(src)
    return lines, sources


# topic → its official sites (searched first, pages read in full). Order matters: first match wins its slot.
SITES = [
    (r"drupal|drush", ["new.drupal.org", "www.drupal.org", "api.drupal.org"]),
    (r"next\.?js", ["nextjs.org"]), (r"react( native)?", ["react.dev", "reactnative.dev"]), (r"vue(\.?js)?", ["vuejs.org"]),
    (r"angular", ["angular.dev"]), (r"svelte", ["svelte.dev"]), (r"node(\.?js)?|npm", ["nodejs.org", "docs.npmjs.com"]),
    (r"typescript", ["www.typescriptlang.org"]), (r"javascript|\bjs\b|css|html|dom|web api|fetch api", ["developer.mozilla.org"]),
    (r"tailwind", ["tailwindcss.com"]), (r"bootstrap", ["getbootstrap.com"]), (r"jquery", ["api.jquery.com"]),
    (r"laravel", ["laravel.com"]), (r"symfony", ["symfony.com"]), (r"composer", ["getcomposer.org"]),
    (r"wordpress|woocommerce", ["developer.wordpress.org", "wordpress.org"]), (r"php", ["www.php.net"]),
    (r"django", ["docs.djangoproject.com"]), (r"flask", ["flask.palletsprojects.com"]), (r"fastapi", ["fastapi.tiangolo.com"]),
    (r"python|pip", ["docs.python.org"]), (r"golang|\bgo\b", ["go.dev"]), (r"rust|cargo", ["doc.rust-lang.org"]),
    (r"java\b|spring", ["docs.oracle.com", "spring.io"]), (r"c#|\.net|asp\.net|azure|powershell|windows", ["learn.microsoft.com"]),
    (r"docker", ["docs.docker.com"]), (r"kubernetes|k8s|kubectl", ["kubernetes.io"]), (r"\bgit\b", ["git-scm.com"]),
    (r"github", ["docs.github.com"]), (r"gitlab", ["docs.gitlab.com"]), (r"aws|amazon web services|s3|ec2|lambda", ["docs.aws.amazon.com"]),
    (r"google cloud|gcp", ["cloud.google.com"]), (r"mysql", ["dev.mysql.com"]), (r"mariadb", ["mariadb.com"]),
    (r"postgres(ql)?", ["www.postgresql.org"]), (r"mongodb", ["www.mongodb.com"]), (r"redis", ["redis.io"]),
    (r"elasticsearch|kibana", ["www.elastic.co"]), (r"solr", ["solr.apache.org"]), (r"nginx", ["nginx.org"]),
    (r"apache", ["httpd.apache.org"]), (r"ubuntu", ["ubuntu.com"]), (r"debian", ["www.debian.org"]),
    (r"ollama", ["ollama.com", "docs.ollama.com"]), (r"raspberry pi", ["www.raspberrypi.com"]), (r"esp32|esp-idf", ["docs.espressif.com"]),
    (r"arduino", ["docs.arduino.cc"]), (r"openai", ["platform.openai.com"]), (r"claude|anthropic", ["docs.anthropic.com"]),
    (r"sensex|bse\b", ["www.bseindia.com"]), (r"nifty|nse\b", ["www.nseindia.com"]), (r"sebi", ["www.sebi.gov.in"]),
    (r"\brbi\b|repo rate", ["www.rbi.org.in"]), (r"income tax|itr\b|tds\b", ["www.incometax.gov.in"]), (r"\bgst\b", ["www.gst.gov.in"]),
    (r"passport", ["www.passportindia.gov.in"]), (r"aadhaar", ["uidai.gov.in"]),
]


def topic_sites(q, n=3):
    """Official sites to search first for this question, e.g. 'react hooks' → ['react.dev']."""
    out = []
    for rx, sites in SITES:
        if re.search(rf"(?i)(?<![\w.]){rx}", q):
            out += [x for x in sites if x not in out]
    return out[:n]


def topic_site(q):
    sites = topic_sites(q, 1)
    return sites[0] if sites else None


# ── companies: official facts from Wikidata (which also names the company's own website) ──
COMPANY = re.compile(r"(?i)\b(company|companies|corporation|ceo|founder|founded|headquarter\w*|revenue|profit|turnover|"
                     r"results?|quarter\w*|employees|subsidiar\w*|owner|owns|acquisition|acquired|merger|ipo|stock|"
                     r"shares?|dividend|business|brand|products?)\b")
_BUSINESS = re.compile(r"(?i)compan|business|corporat|enterprise|bank|manufactur|conglomerate|firm|retailer|"
                       r"multinational|developer|provider|group|airline|automaker|insurer|brand")
_CO_STOP = re.compile(r"(?i)\b(what(?:'s| is| are| was)?|who(?:'s| is)?|when|where|how|did|does|do|is|are|was|the|of|for|in|"
                      r"on|about|tell me|please|give|me|latest|current|today|news|company|companies|corporation|ceo|"
                      r"founder|founded|headquarters?|revenue|profit|turnover|results?|quarter\w*|employees|"
                      r"subsidiar\w*|owner|owns|stock|shares?|share price|price|dividend|business|analysis|and|its|their|"
                      r"check|official|info|information|details|a|an|ltd|limited|inc|plc|q[1-4])\b")


def _wd(params):
    return json.loads(_get("https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(dict(params, format="json")), 86400))


def company(name):
    """(lines, sources, website domain) for a company name, or None when Wikidata knows no such company."""
    name = name.strip()
    if len(name) < 2:
        return None
    hits = _wd({"action": "wbsearchentities", "search": name, "language": "en", "limit": 5, "type": "item"}).get("search", [])
    hit = next((h for h in hits if _BUSINESS.search(h.get("description", ""))), None)
    if not hit:
        return None
    ent = _wd({"action": "wbgetentities", "ids": hit["id"], "props": "claims|labels|descriptions", "languages": "en"}
              )["entities"][hit["id"]]
    claims = ent.get("claims", {})

    def vals(p):
        cs = [c for c in claims.get(p, []) if c.get("rank") != "deprecated" and "P582" not in c.get("qualifiers", {})]
        if any(c.get("rank") == "preferred" for c in cs):  # Wikidata marks the current value as preferred
            cs = [c for c in cs if c.get("rank") == "preferred"]
        out = []
        for c in cs:
            v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
            if v is not None:
                out.append(v)
        return out
    ids = [v["id"] for p in ("P169", "P159", "P452", "P17", "P414") for v in vals(p) if isinstance(v, dict) and "id" in v][:12]
    labels = {}
    if ids:
        for k, e in _wd({"action": "wbgetentities", "ids": "|".join(ids), "props": "labels", "languages": "en"})["entities"].items():
            labels[k] = e.get("labels", {}).get("en", {}).get("value", k)
    lab = lambda p, n=2: ", ".join(dict.fromkeys(labels.get(v["id"], "") for v in vals(p) if isinstance(v, dict) and "id" in v)
                                   ) if vals(p) else ""
    title = ent.get("labels", {}).get("en", {}).get("value", name)
    site = next((v for v in vals("P856") if isinstance(v, str)), "")
    founded = next((v["time"][1:5] for v in vals("P571") if isinstance(v, dict) and "time" in v), "")
    emp = next((v["amount"].lstrip("+") for v in vals("P1128") if isinstance(v, dict) and "amount" in v), "")
    facts = [("what it is", ent.get("descriptions", {}).get("en", {}).get("value", "")), ("official website", site),
             ("CEO", lab("P169")), ("headquarters", lab("P159")), ("country", lab("P17")), ("industry", lab("P452")),
             ("founded", founded), ("employees", f"{int(float(emp)):,}" if emp else ""), ("listed on", lab("P414"))]
    line = f"Company {title} (Wikidata, can lag behind recent changes): " + "; ".join(f"{k}: {v}" for k, v in facts if v)
    domain = urllib.parse.urlparse(site).hostname or ""
    return [line], [f"https://www.wikidata.org/wiki/{hit['id']}"] + ([site] if site else []), domain


def company_name(q):
    """'what is TCS revenue this quarter' → 'TCS' (the words left after question / company words)."""
    if not COMPANY.search(q):
        return ""
    return re.sub(r"\s+", " ", _CO_STOP.sub(" ", re.sub(r"[^\w\s&.\-]", " ", q))).strip(" .-")


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "drupal 11 custom module with a webform module handler"
    t = time.time()
    lines, src = facts(q)
    print("\n".join(lines) or "(nothing official)", "\n", src, f"\n{time.time() - t:.1f}s")
