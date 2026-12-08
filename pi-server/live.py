#!/usr/bin/env python3
"""Live data for questions a web search answers badly: weather, currency rates, crypto prices, date and time.

Free services, no API keys (stdlib only). Only what is needed goes out: a city name, currency codes, a coin name.
  weather / time in a city   Open-Meteo        https://open-meteo.com
  currency rates             Frankfurter (ECB) https://frankfurter.dev   (working days, updated ~16:00 CET)
  crypto prices              CoinGecko         https://www.coingecko.com
  date / time here           this computer's clock (nothing sent)

  LIVE_CITY=Pune          city for "weather today" when the question names none
  LIVE_CURRENCY=INR       your currency: "dollar rate" → USD to INR; crypto prices also shown in it
  LIVE=0                  turn live data off
  python3 live.py "weather in Pune tomorrow"     # test from the terminal
"""
import datetime, json, os, re, time, urllib.parse, urllib.request

TIMEOUT = float(os.environ.get("LIVE_TIMEOUT", "8"))
UA = os.environ.get("WEB_USER_AGENT", "AIEdgeLab/1.0 (self-hosted local assistant; python-urllib)")


def _json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.load(r)


_cache = {}


def _cached(url, seconds):
    hit = _cache.get(url)
    if hit and time.time() - hit[0] < seconds:
        return hit[1]
    data = _json(url)
    _cache[url] = (time.time(), data)
    return data


# ── words ───────────────────────────────────────────────────────────────────
CURRENCIES = {
    "usd": "USD", "dollar": "USD", "dollars": "USD", "us dollar": "USD", "$": "USD",
    "inr": "INR", "rupee": "INR", "rupees": "INR", "rs": "INR", "₹": "INR",
    "eur": "EUR", "euro": "EUR", "euros": "EUR", "€": "EUR",
    "gbp": "GBP", "pound": "GBP", "pounds": "GBP", "sterling": "GBP", "£": "GBP",
    "jpy": "JPY", "yen": "JPY", "aud": "AUD", "cad": "CAD", "sgd": "SGD", "chf": "CHF", "franc": "CHF",
    "cny": "CNY", "yuan": "CNY", "rmb": "CNY", "aed": "AED", "dirham": "AED", "dirhams": "AED",
    "sar": "SAR", "riyal": "SAR", "nzd": "NZD", "hkd": "HKD", "krw": "KRW", "thb": "THB", "baht": "THB",
    "myr": "MYR", "ringgit": "MYR", "idr": "IDR", "rupiah": "IDR", "zar": "ZAR",
    "sek": "SEK", "nok": "NOK", "dkk": "DKK", "pln": "PLN", "try": "TRY", "lira": "TRY", "brl": "BRL",
    "mxn": "MXN", "peso": "MXN", "php": "PHP", "npr": "NPR",
}
COINS = {"bitcoin": "bitcoin", "btc": "bitcoin", "ethereum": "ethereum", "eth": "ethereum", "ether": "ethereum",
         "solana": "solana", "sol": "solana", "dogecoin": "dogecoin", "doge": "dogecoin", "xrp": "ripple",
         "ripple": "ripple", "cardano": "cardano", "ada": "cardano", "bnb": "binancecoin", "litecoin": "litecoin",
         "ltc": "litecoin", "tether": "tether", "usdt": "tether", "tron": "tron", "trx": "tron", "polygon": "polygon-ecosystem-token",
         "shiba": "shiba-inu", "toncoin": "the-open-network", "avalanche": "avalanche-2", "chainlink": "chainlink"}
WMO = {0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "fog", 51: "light drizzle",
       53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle", 61: "light rain", 63: "rain",
       65: "heavy rain", 66: "freezing rain", 67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow",
       77: "snow grains", 80: "light showers", 81: "showers", 82: "heavy showers", 85: "snow showers",
       86: "heavy snow showers", 95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with hail"}

WEATHER = re.compile(r"(?i)\b(weather|temperature|forecast|rain(?:ing|y)?|humidity|umbrella|snow(?:ing)?|"
                     r"how (?:hot|cold|warm)|is it (?:hot|cold|warm|sunny|cloudy))\b")
PRICE = re.compile(r"(?i)\b(price|prices|rate|rates|value|worth|cost|trading|how much|convert|conversion|exchange|"
                   r"today|now|current|currently|live)\b|[=→]")
CLOCK = re.compile(r"(?i)\b(what(?:'s| is)? the (?:current |local )?time|what time is it|current time|time now|"
                   r"time right now|local time|today'?s date|todays date|date today|what day is (?:it|today)|"
                   r"which day is today)\b|^\W*what(?:'s| is) (?:the )?date(?: today)?\W*$")
TIME_IN = re.compile(r"(?i)\b(?:what(?:'s| is)? the (?:current |local )?time|what time is it|current time|local time|"
                     r"time now|time right now)\s*(?:now\s+)?(?:in|at)\s+(?P<place>[^?.!,]+)")
# a question that needs thinking about the numbers ("should I take an umbrella?") goes to the model
THINK = re.compile(r"(?i)\b(should|shall|need|good|bad|enough|better|worse|why|compare|plan|suggest|advice|"
                   r"recommend|wear|carry|safe|go out|trip|travel)\b")
_STOP = re.compile(r"(?i)\b(what(?:'s| is| will| was)?|how(?:'s| is)?|is it|will it|the|weather|temperature|forecast|"
                   r"like|today'?s?|todays|tonight|tomorrow|now|right now|currently|current|this week|this weekend|"
                   r"week|weekend|going to|rain(?:ing|y)?|humidity|umbrella|snow(?:ing)?|hot|cold|warm|sunny|cloudy|"
                   r"please|tell me|check|let me know|use internet|internet|and|be|in|at|for|of|there|outside|live|"
                   r"do i need|need|an?|carry|take|should i|i)\b")


def city_of(q):
    """'weather in New Delhi tomorrow?' → 'New Delhi'; 'Pune weather' → 'Pune'; nothing named → None."""
    m = re.search(r"(?i)\b(?:in|at|for|of)\s+([A-Za-z][A-Za-z .'\-]{1,40}?)\s*(?:\b(?:today|tomorrow|tonight|now|right now|"
                  r"this week|this weekend|currently)\b|[?.!,]|$)", q)
    if m and not _STOP.fullmatch(m[1].strip()):
        place = m[1]
    else:
        place = _STOP.sub(" ", re.sub(r"[^\w\s'\-]", " ", q))
    place = re.sub(r"\s+", " ", _STOP.sub(" ", place)).strip(" -'")
    return place or None


# ── lookups: each returns {"kind","answer","facts","source","asof"} ─────────
def _place(name):
    res = _cached("https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode(
        {"name": name, "count": 1, "language": "en", "format": "json"}), 86400).get("results") or []
    if not res:
        return None
    p = res[0]
    parts = [x for x in (p.get("name"), p.get("admin1"), p.get("country")) if x]
    p["label"] = ", ".join(x for i, x in enumerate(parts) if x not in parts[:i])
    return p


def weather(city):
    p = _place(city)
    if not p:
        return {"kind": "weather", "answer": f"I could not find a place called “{city}”. Try e.g. “weather in Pune”."}
    d = _cached("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
        "latitude": p["latitude"], "longitude": p["longitude"], "timezone": "auto", "forecast_days": 3,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m,precipitation",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code"}), 600)
    c, day = d["current"], d["daily"]
    lines = [f"**Weather in {p['label']}** (now, {c['time'][11:16]} local time)",
             f"- {c['temperature_2m']:.0f} °C, feels like {c['apparent_temperature']:.0f} °C, {WMO.get(c['weather_code'], 'unknown')}",
             f"- Humidity {c['relative_humidity_2m']}% · wind {c['wind_speed_10m']:.0f} km/h"]
    for i, name in enumerate(("Today", "Tomorrow", datetime.date.fromisoformat(day["time"][2]).strftime("%A"))):
        rain = day["precipitation_probability_max"][i]
        lines.append(f"- {name}: {day['temperature_2m_min'][i]:.0f}–{day['temperature_2m_max'][i]:.0f} °C, "
                     f"{WMO.get(day['weather_code'][i], 'unknown')}" + (f", rain chance {rain}%" if rain is not None else ""))
    return {"kind": "weather", "answer": "\n".join(lines), "facts": "\n".join(lines).replace("**", ""),
            "source": f"https://open-meteo.com/en/docs#latitude={p['latitude']}&longitude={p['longitude']}",
            "asof": c["time"].replace("T", " ") + " " + d.get("timezone_abbreviation", "")}


def time_in(city):
    p = _place(city)
    if not p:
        return {"kind": "time", "answer": f"I could not find a place called “{city}”."}
    d = _cached("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
        "latitude": p["latitude"], "longitude": p["longitude"], "timezone": "auto", "current": "temperature_2m"}), 60)
    now = datetime.datetime.utcnow() + datetime.timedelta(seconds=d["utc_offset_seconds"])
    off = d["utc_offset_seconds"] / 3600
    text = (f"**{now:%H:%M}** in {p['label']} — {now:%A, %d %B %Y} "
            f"(UTC{'+' if off >= 0 else '−'}{abs(off):g}, {p.get('timezone', '')})")
    return {"kind": "time", "answer": text, "facts": text.replace("**", ""), "source": "https://open-meteo.com/",
            "asof": time.strftime("%Y-%m-%d %H:%M")}


def clock():
    t = time.localtime()
    text = f"It is **{time.strftime('%H:%M', t)}** on **{time.strftime('%A, %d %B %Y', t)}** ({time.strftime('%Z', t)}, this computer's clock)."
    return {"kind": "time", "answer": text, "facts": text.replace("**", "")}


def _num(x):
    return f"{x:,.2f}" if x < 1000 else f"{x:,.0f}" if x >= 100000 else f"{x:,.2f}"


def currency(base, target, amount=1.0):
    d = _cached(f"https://api.frankfurter.dev/v1/latest?from={base}&to={target}", 1800)
    rate = d["rates"][target]
    text = (f"**{_num(amount)} {base} = {_num(amount * rate)} {target}**" + (f" (1 {base} = {rate:,.4g} {target})" if amount != 1 else "")
            + f"\n- European Central Bank reference rate of {d['date']}; banks and cards add their own margin.")
    return {"kind": "currency", "answer": text, "facts": text.replace("**", ""),
            "source": f"https://frankfurter.dev/", "asof": d["date"] + " (ECB, working days)"}


def crypto(coin, mine):
    vs = sorted({"usd", mine.lower()})
    d = _cached("https://api.coingecko.com/api/v3/simple/price?" + urllib.parse.urlencode(
        {"ids": coin, "vs_currencies": ",".join(vs), "include_24hr_change": "true", "include_last_updated_at": "true"}), 60)
    if coin not in d:
        return {"kind": "crypto", "answer": f"No price found for {coin}."}
    c = d[coin]
    parts = [f"{_num(c[v])} {v.upper()}" for v in vs if v in c]
    ch = c.get("usd_24h_change")
    at = time.strftime("%Y-%m-%d %H:%M", time.localtime(c.get("last_updated_at", time.time())))
    text = (f"**{coin.replace('-', ' ').title()}: {' · '.join(parts)}**"
            + (f"\n- 24 h change: {ch:+.1f}%" if ch is not None else "") + "\n- Prices move every minute; exchanges differ slightly.")
    return {"kind": "crypto", "answer": text, "facts": text.replace("**", ""),
            "source": f"https://www.coingecko.com/en/coins/{coin}", "asof": at}


# ── which one? ──────────────────────────────────────────────────────────────
def _currencies(q):
    found = []
    for m in re.finditer(r"(?i)(us dollars?|[$₹€£]|\b[a-z]{2,9}\b)", q):
        w = m[1].lower()
        code = CURRENCIES.get(w) or CURRENCIES.get(w[:-1] if w.endswith("s") else w)
        if code and (not found or found[-1] != code):
            found.append(code)
    return found


def detect(q):
    """What kind of live question this is: ('weather', city) / ('time', city|None) / ('currency', base, target, amount) /
    ('crypto', coin) / None."""
    if os.environ.get("LIVE", "1") == "0":
        return None
    q = q.strip()
    m = TIME_IN.search(q)
    if m:
        return ("time", m["place"].strip())
    if CLOCK.search(q):
        return ("time", None)
    if WEATHER.search(q):
        return ("weather", city_of(q) or os.environ.get("LIVE_CITY") or None)
    words = set(re.findall(r"[a-z]+", q.lower()))
    coin = next((COINS[w] for w in re.findall(r"[a-z]+", q.lower()) if w in COINS), None)
    if coin and (PRICE.search(q) or len(words) <= 3):
        return ("crypto", coin)
    cur = _currencies(q)
    if cur and PRICE.search(q) or len(cur) >= 2 and re.search(r"(?i)\b(to|in|into|vs)\b", q):
        mine = os.environ.get("LIVE_CURRENCY", "USD").upper()
        base = cur[0]
        target = cur[1] if len(cur) > 1 else (mine if mine != base else "USD" if base != "USD" else "EUR")
        if base == target:
            return None
        amt = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(?:k\b)?", q)
        amount = float(amt[1].replace(",", "")) * (1000 if amt and re.search(r"\d\s*k\b", q, re.I) else 1) if amt else 1.0
        return ("currency", base, target, amount if 0 < amount < 1e12 else 1.0)
    return None


def lookup(q):
    """Live answer for q, or None when it is not a live question. Raises on network errors."""
    k = detect(q)
    if not k:
        return None
    if k[0] == "time":
        r = time_in(k[1]) if k[1] else clock()
    elif k[0] == "weather":
        if not k[1]:
            return {"kind": "weather", "answer": "Which city? For example: “weather in Pune today”. "
                                                 "Or set LIVE_CITY=YourCity in .env for questions without a city."}
        r = weather(k[1])
    elif k[0] == "currency":
        r = currency(*k[1:])
    else:
        r = crypto(k[1], os.environ.get("LIVE_CURRENCY", "USD"))
    r["think"] = bool(THINK.search(q)) and "facts" in r   # the model should reason about it
    return r


if __name__ == "__main__":
    import sys
    q = " ".join(sys.argv[1:]) or "weather in Pune tomorrow"
    print(detect(q))
    print(json.dumps(lookup(q), indent=2, ensure_ascii=False))
