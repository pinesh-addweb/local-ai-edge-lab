#!/usr/bin/env python3
"""Live data for questions a web search answers badly: weather, currency rates, crypto prices, date and time.

Free services, no API keys (stdlib only). Only what is needed goes out: a city name, currency codes, a coin name.
  weather / time in a city   Open-Meteo        https://open-meteo.com
  currency rates             Frankfurter (ECB) https://frankfurter.dev   (working days, updated ~16:00 CET)
  crypto prices              CoinGecko         https://www.coingecko.com
  stock / index prices       Yahoo Finance     https://finance.yahoo.com (delayed up to ~15 min on some exchanges)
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
# "write a poem about rain", "why does it rain", "what is humidity": about the thing, not the weather somewhere now
NOT_LIVE = re.compile(r"(?i)\b(?:poem|story|essay|song|joke|paragraph|lyrics|write|compose|translate|meaning|definition|define|explain)\b|"
                      r"^\W*(?:why\b|how\s+(?:do|does|did)\b)(?!.*\b(?:today|now|tomorrow)\b)|"
                      r"^\W*what\s+(?:is|are|causes?)\s+(?:rain|snow|humidity)\W*$")
PRICE = re.compile(r"(?i)\b(price|prices|rate|rates|value|worth|cost|trading|how much|convert|conversion|exchange|"
                   r"today|now|current|currently|live)\b|[=→]")
CLOCK = re.compile(r"(?i)\b(what(?:'s| is)? the (?:current |local )?time|what time is it|current time|time now|"
                   r"time right now|local time|today'?s date|todays date|date today|what day is (?:it|today)|"
                   r"which day is today)\b|^\W*what(?:'s| is) (?:the )?date(?: today)?\W*$")
TIME_IN = re.compile(r"(?i)\b(?:what(?:'s| is)? the (?:current |local )?time|what time is it|current time|local time|"
                     r"time now|time right now)\s*(?:now\s+)?(?:in|at)\s+(?P<place>[^?.!,]+)")
# a question that needs thinking about the numbers ("should I take an umbrella?") goes to the model
THINK = re.compile(r"(?i)\b(should|shall|need|good|bad|enough|better|worse|why|compare|plan|suggest|advice|"
                   r"recommend|wear|carry|safe|go out|trip|travel|anal\w*|trend|outlook|buy|sell|hold|invest\w*|"
                   r"forecast|predict\w*|future|risk\w*|target\w*|levels?|support|resistance|chart\w*|chatr)\b")
STOCK = re.compile(r"(?i)\b(stocks?|shares?|share price|stock price|equity|ticker|nse|bse|nasdaq|nyse|sensex|nifty|"
                   r"dow jones|s&p ?500|market cap)\b")
INDICES = {"sensex": "^BSESN", "nifty": "^NSEI", "nifty 50": "^NSEI", "bank nifty": "^NSEBANK", "dow jones": "^DJI",
           "dow": "^DJI", "s&p 500": "^GSPC", "s&p500": "^GSPC", "nasdaq": "^IXIC"}
_STOCK_STOP = re.compile(r"(?i)\b(what(?:'s| is| are)?|how(?:'s| is)?|the|of|for|in|on|today'?s?|todays|now|current|"
                         r"currently|live|latest|price|prices|stock|stocks|share|shares|equity|ticker|nse|bse|nyse|"
                         r"quote|value|rate|analysis|analy[sz]e|trend|outlook|performance|please|tell me|check|give|me|"
                         r"and|should i|buy|sell|hold|invest(?:ing|ment)?|is it|good|a|an|market cap|doing|real ?time|"
                         r"let|know|about|tell|show|give|target(?:s| price)?|charts?|chatr|graph|data|based|technicals?|"
                         r"fundamentals?|levels?|support|resistance|forecast|prediction|predict|view|report|review|update|"
                         r"info|information|details|anal\w*|anal\w*sis|with|from|using|new|my|your|pls|kindly|"
                         r"some|any|can you|could you|would you|i want|want|need|to|do|does|will|be|go|up|down|next|"
                         r"short term|long term|week|month|year|i|you|it|this|that|its|their|please)\b")
# words that start a sentence or are market words, never a company name
_NOT_NAME = {"let", "me", "know", "tell", "give", "show", "what", "how", "is", "are", "should", "i", "please", "can", "could",
             "the", "nse", "bse", "nyse", "nasdaq", "check", "share", "shares", "stock", "stocks", "price", "target", "analysis"}


def stock_name(q):
    """'let me know about Canara Bank stocks analiysis and target price' → 'Canara Bank'."""
    runs = re.findall(r"\b[A-Z][\w&.\-]*(?:\s+(?:(?:of|and|&|de|the)\s+)?[A-Z][\w&.\-]*)*", q)
    runs = [" ".join(w for w in r.split() if w.lower() not in _NOT_NAME) for r in runs]
    runs = [r for r in runs if len(r) >= 2]
    if runs:
        return max(runs, key=len)
    return re.sub(r"\s+", " ", _STOCK_STOP.sub(" ", re.sub(r"[^\w\s&.\-]", " ", q))).strip(" .-")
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


def _symbol(name):
    """'reliance' → 'RELIANCE.NS' (Yahoo search; an exchange in your currency first)."""
    key = name.lower().strip()
    if key in INDICES:
        return INDICES[key]
    words = name.split()
    # the whole name first, then shorter word groups ("Canara Bank target" → "Canara Bank" → "Canara")
    tries = [name] + [" ".join(words[i:i + n]) for n in (2, 1) for i in range(len(words) - n + 1)
                      if n < len(words) and all(len(w) >= 3 for w in words[i:i + n])]
    quotes = []
    for t in list(dict.fromkeys(tries))[:5]:
        quotes = _cached("https://query2.finance.yahoo.com/v1/finance/search?" + urllib.parse.urlencode(
            {"q": t, "quotesCount": 6, "newsCount": 0}), 86400).get("quotes", [])
        quotes = [q for q in quotes if q.get("quoteType") in ("EQUITY", "ETF", "INDEX", "MUTUALFUND") and q.get("symbol")]
        if quotes:
            break
    if not quotes:
        return None
    home = {"INR": ("NSI", "BSE")}.get(os.environ.get("LIVE_CURRENCY", "").upper(), ())
    return next((q["symbol"] for q in quotes if q.get("exchange") in home), quotes[0]["symbol"])


def _ema(values, n):
    k, out = 2 / (n + 1), []
    for v in values:
        out.append(v if not out else v * k + out[-1] * (1 - k))
    return out


def rsi(closes, n=14):
    """Relative Strength Index (Wilder): above 70 overbought, below 30 oversold."""
    if len(closes) <= n:
        return None
    gains = [max(b - a, 0) for a, b in zip(closes, closes[1:])]
    losses = [max(a - b, 0) for a, b in zip(closes, closes[1:])]
    g, l = sum(gains[:n]) / n, sum(losses[:n]) / n
    for gi, li in zip(gains[n:], losses[n:]):
        g, l = (g * (n - 1) + gi) / n, (l * (n - 1) + li) / n
    return 100.0 if l == 0 else 100 - 100 / (1 + g / l)


def signal(price, closes, s50, s200, ret_1m, resistances, supports):
    """Rule-based technical signal: six standard checks, each +1 (bullish) or -1 (bearish), RSI 0 when neutral.
    Score >= +3 BUY, <= -3 SELL, else HOLD. Target = next resistance above the price, stop-loss = next support below."""
    if not (price and s50 and s200 and len(closes) >= 35):
        return None
    r = rsi(closes)
    macd = [a - b for a, b in zip(_ema(closes, 12), _ema(closes, 26))]
    hist = macd[-1] - _ema(macd, 9)[-1]
    checks = [(price > s50, "price above 50-day average", "price below 50-day average"),
              (price > s200, "price above 200-day average", "price below 200-day average"),
              (s50 > s200, "50-day above 200-day (uptrend)", "50-day below 200-day (downtrend)"),
              (hist > 0, "MACD momentum positive", "MACD momentum negative"),
              ((ret_1m or 0) > 0, f"1-month return {ret_1m:+.1f}%" if ret_1m is not None else "1-month return up",
               f"1-month return {ret_1m:+.1f}%" if ret_1m is not None else "1-month return down")]
    score = sum(1 if ok else -1 for ok, _, _ in checks)
    why = [yes if ok else no for ok, yes, no in checks]
    if r is not None:
        if r < 30:
            score, why = score + 1, why + [f"RSI {r:.0f} oversold (bounce likely)"]
        elif r > 70:
            score, why = score - 1, why + [f"RSI {r:.0f} overbought (pullback likely)"]
        else:
            why.append(f"RSI {r:.0f} neutral")
    verdict = "BUY" if score >= 3 else "SELL" if score <= -3 else "HOLD"
    up = min((v for v in resistances if v > price * 1.002), default=None)
    down = max((v for v in supports if v < price * 0.998), default=None)
    line = (f"- Technical signal: **{verdict}** (score {score:+d} of ±6): " + ", ".join(why)
            + (f". Upside target {_num(up)} ({_pct(up, price):+.1f}%)" if up else "")
            + (f", stop-loss {_num(down)} ({_pct(down, price):+.1f}%)" if down else "") + ".")
    return {"verdict": verdict, "score": score, "target": up, "stop": down, "rsi": r, "line": line}


def _pct(a, b):
    return (a / b - 1) * 100 if a and b else None


def stock(name):
    sym = _symbol(name)
    if not sym:
        return None  # not a stock we can find: answer normally (web search) instead of a dead end
    d = _cached(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?range=1y&interval=1d", 120)
    res = d["chart"]["result"][0]
    m = res["meta"]
    qd = res["indicators"]["quote"][0]
    bars = [(t, c) for t, c in zip(res.get("timestamp", []), qd.get("close", [])) if c]
    highs = [h for h in qd.get("high", []) if h]
    lows = [x for x in qd.get("low", []) if x]
    closes = [c for _, c in bars]
    price, prev, cur = m.get("regularMarketPrice"), m.get("chartPreviousClose"), m.get("currency", "")
    if len(bars) >= 2:  # yesterday's close: the bar before today's (today's bar moves with the price)
        off = m.get("gmtoffset", 0)
        day = lambda t: time.strftime("%Y-%m-%d", time.gmtime(t + off))
        prev = bars[-2][1] if day(bars[-1][0]) == day(m.get("regularMarketTime", 0)) else bars[-1][1]
    sma = lambda n: sum(closes[-n:]) / n if len(closes) >= n else None
    ret = lambda n: _pct(price, closes[-n - 1]) if len(closes) > n else None
    daily = [_pct(b, a) for a, b in zip(closes[-31:-1], closes[-30:])]
    vol = (sum(x * x for x in daily) / len(daily)) ** 0.5 * (252 ** 0.5) if daily else None
    hi, lo = m.get("fiftyTwoWeekHigh") or max(closes), m.get("fiftyTwoWeekLow") or min(closes)
    at = time.strftime("%Y-%m-%d %H:%M", time.localtime(m.get("regularMarketTime", time.time())))
    title = m.get("longName") or m.get("shortName") or sym
    ch = _pct(price, prev)
    lines = [f"**{title} ({sym}): {_num(price)} {cur}**" + (f" ({ch:+.2f}% today)" if ch is not None else "")]
    lines.append(f"- 52-week range: {_num(lo)} – {_num(hi)} {cur}; now {(_pct(price, hi) or 0):+.1f}% from the high")
    trend = [f"{lbl} {r:+.1f}%" for lbl, r in (("1 month", ret(21)), ("6 months", ret(126)), ("1 year", ret(len(closes) - 1)))
             if r is not None]
    if trend:
        lines.append("- Returns: " + ", ".join(trend))
    s50, s200 = sma(50), sma(200)
    if s50 and s200:
        pos = "above" if price > s50 else "below"
        cross = "50-day above 200-day (uptrend signal)" if s50 > s200 else "50-day below 200-day (downtrend signal)"
        lines.append(f"- Moving averages: 50-day {_num(s50)}, 200-day {_num(s200)}; price is {pos} the 50-day; {cross}")
    if vol:
        lines.append(f"- Volatility (last 30 days, yearly rate): {vol:.0f}%")
    if len(highs) >= 21 and len(lows) >= 21 and len(closes) >= 2:
        # classic pivot points from the last full day + recent swing highs / lows: the levels chart readers use
        h, l, c = highs[-2], lows[-2], closes[-2]
        pivot = (h + l + c) / 3
        r1, s1, r2, s2 = 2 * pivot - l, 2 * pivot - h, pivot + (h - l), pivot - (h - l)
        hi20, lo20 = max(highs[-20:]), min(lows[-20:])
        lines.append(f"- Chart levels: resistance {_num(r1)} (R1), {_num(r2)} (R2), 20-day high {_num(hi20)}, 52-week high {_num(hi)}; "
                     f"support {_num(s1)} (S1), {_num(s2)} (S2), 20-day low {_num(lo20)}, 52-week low {_num(lo)}")
        levels_extra = {"20-day high": hi20, "20-day low": lo20, "r1": r1, "r2": r2, "s1": s1, "s2": s2}
    else:
        levels_extra = {}
    sig = signal(price, closes, s50, s200, ret(21),
                 [v for v in (levels_extra.get("r1"), levels_extra.get("r2"), levels_extra.get("20-day high"), hi) if v],
                 [v for v in (levels_extra.get("s1"), levels_extra.get("s2"), levels_extra.get("20-day low"), s50, s200, lo) if v])
    if sig:
        lines.append(sig["line"])
    lines.append(f"- Market: {m.get('exchangeName', '')}, quote time {at}; prices can be delayed.")
    lines.append("- Note: rule-based technical analysis of price data only (not company fundamentals); "
                 "not financial advice, markets are risky.")
    text = "\n".join(lines)
    levels = {"price": price, "50-day": s50, "200-day": s200, "52-week high": hi, "52-week low": lo,
              **{k: v for k, v in levels_extra.items() if k.startswith("20-day")}}
    return {"kind": "stock", "levels": {k: v for k, v in levels.items() if v}, "answer": text, "facts": text.replace("**", ""), "name": re.sub(r"(?i)\s+(limited|ltd\.?|inc\.?|plc)$", "", title),
            "source": f"https://finance.yahoo.com/quote/{urllib.parse.quote(sym)}", "asof": at}


# ── market movers: "today's top gainers in India" from the official index member lists (niftyindices.com,
#    refreshed daily) and live quotes for every member: nothing hard-coded, nothing guessed ──
MOVERS = re.compile(r"(?i)\b(gain\w*|gaine|los(?:er|ers|ing)|movers?|top[- ]?perform\w*|best[- ]perform\w*|"
                    r"worst[- ]perform\w*|biggest (?:rise|rises|risers|fall|falls|fallers|jump\w*|drop\w*)|"
                    r"top (?:\d{1,2} )?(?:st\w*|shares?|scrips?)|best (?:\d{1,2} )?(?:st\w*|shares?)(?: today| of the day)?|"
                    r"(?:st\w*|shares?) (?:up|down) (?:the )?most)\b")
MARKETISH = re.compile(r"(?i)\b(st[oi]\w*|shares?|scrips?|equit\w*|markets?|nse|bse|nifty|sensex|india\w*|midcap|"
                       r"smallcap|large ?cap|bourses?|dalal)\b")
_LOSERS = re.compile(r"(?i)\b(los(?:er|ers|ing)|worst|fall\w*|fell|drop\w*|declin\w*|down|red)\b")
UNIVERSES = [  # (words, label, niftyindices list files)
    (r"small ?cap", "Nifty Smallcap 100", ["niftysmallcap100"]),
    (r"mid ?cap", "Nifty Midcap 100", ["niftymidcap100"]),
    (r"next ?50|junior", "Nifty Next 50", ["niftynext50"]),
    (r"nifty ?50\b|nifty fifty", "Nifty 50", ["nifty50"]),
    (r"", "Nifty 100 (India's 100 largest listed companies)", ["nifty50", "niftynext50"]),
]


def movers_kind(q):
    """('movers', universe label, list files, losers?, n) for "top 5 gainers in India today", else None."""
    if not (MOVERS.search(q) and MARKETISH.search(q)):
        return None
    if re.search(r"(?i)\b(us|usa|america\w*|nasdaq|nyse|dow|s&p|wall street|uk|london|japan|china|hong kong)\b", q):
        return None  # only Indian index lists here: other markets go to the web search
    label, files = next((lbl, f) for w, lbl, f in UNIVERSES if not w or re.search(rf"(?i){w}", q))
    want = re.search(r"(?i)\b(?:top|best|worst|biggest|list(?: of)?)\s+(\d{1,2})\b|\b(\d{1,2})\s+(?:st\w*|shares?|gainers?|losers?)\b", q)
    n = int(want[1] or want[2]) if want else 5
    return ("movers", label, files, bool(_LOSERS.search(q)) and not re.search(r"(?i)\bgain", q), max(1, min(n, 20)))


def _members(files):
    out = []
    for f in files:
        url = f"https://www.niftyindices.com/IndexConstituent/ind_{f}list.csv"
        hit = _cache.get(url)
        if not hit or time.time() - hit[0] > 86400:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                rows = r.read().decode("utf-8", "replace").splitlines()[1:]
            hit = (time.time(), [row.split(",")[2].strip() for row in rows if row.count(",") >= 4])
            _cache[url] = hit
        out += [m for m in hit[1] if m not in out]
    return out


def movers(label, files, losers=False, n=5):
    syms = [m + ".NS" for m in _members(files)]
    if not syms:
        return None
    from concurrent.futures import ThreadPoolExecutor
    chunks = [syms[i:i + 20] for i in range(0, len(syms), 20)]  # Yahoo: at most 20 symbols a call
    url = "https://query1.finance.yahoo.com/v7/finance/spark?range=1d&interval=1d&symbols="
    with ThreadPoolExecutor(len(chunks)) as ex:
        data = list(ex.map(lambda c: _cached(url + ",".join(urllib.parse.quote(x) for x in c), 60), chunks))
    rows = []
    for d in data:
        for r in (d.get("spark") or {}).get("result") or []:
            m = (r.get("response") or [{}])[0].get("meta", {})
            price, prev = m.get("regularMarketPrice"), m.get("chartPreviousClose")
            ch = m.get("regularMarketChangePercent")
            if ch is None and price and prev:
                ch = _pct(price, prev)
            if price and ch is not None:
                rows.append((ch, m.get("longName") or m.get("shortName") or m["symbol"], m["symbol"][:-3], price,
                             m.get("regularMarketTime", 0)))
    if len(rows) < len(syms) // 2:
        return None  # quotes mostly missing: let the web search try instead
    rows.sort(key=lambda r: r[0], reverse=not losers)
    up = sum(1 for r in rows if r[0] > 0)
    at = time.strftime("%Y-%m-%d %H:%M", time.localtime(max(r[4] for r in rows)))
    what = "losers" if losers else "gainers"
    lines = [f"**Top {n} {what} today: {label}, NSE**"]
    lines += [f"{i}. {name} ({sym}): {_num(price)} INR, **{ch:+.2f}%**" for i, (ch, name, sym, price, _) in enumerate(rows[:n], 1)]
    lines.append(f"- Breadth: {up} of {len(rows)} stocks up, {len(rows) - up} down or flat.")
    lines.append(f"- Quote time {at}; prices can be delayed. Member list: niftyindices.com (official NSE index list).")
    lines.append("- Note: one day's move only; it says nothing about whether a stock is a good buy. Not financial advice.")
    text = "\n".join(lines)
    return {"kind": "movers", "answer": text, "facts": text.replace("**", ""), "asof": at,
            "source": "https://www.niftyindices.com/indices/equity/broad-based-indices", "rows": rows[:n]}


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
    if WEATHER.search(q) and not NOT_LIVE.search(q):
        return ("weather", city_of(q) or os.environ.get("LIVE_CITY") or None)
    mv = movers_kind(q)
    if mv:
        return mv
    strong = re.search(r"(?i)\b(share price|stock price|ticker|nse|bse|nasdaq|nyse|sensex|nifty|dow jones|s&p ?500|market cap)\b", q)
    market = re.search(r"(?i)\b(price|anal\w*|trend|buy|sell|hold|invest\w*|today|now|market|trading|value|"
                       r"outlook|performance|returns?|target\w*|chart\w*|chatr|levels?|support|resistance)\b", q)
    if STOCK.search(q) and (strong or market or len(q.split()) <= 4):
        ql = q.lower()
        idx = next((k for k in sorted(INDICES, key=len, reverse=True) if re.search(rf"(?<![\w&]){re.escape(k)}(?![\w&])", ql)), None)
        name = idx or stock_name(q)
        if name and name.lower() not in ("market", "markets", "exchange"):  # "what is the stock market" names no share
            return ("stock", name)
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
    elif k[0] == "movers":
        r = movers(*k[1:])
        if not r:
            return None
        r["think"] = True  # list card first, then the model explains it with today's market news
        return r
    elif k[0] == "stock":
        r = stock(k[1])
        if not r:
            return None
    else:
        r = crypto(k[1], os.environ.get("LIVE_CURRENCY", "USD"))
    r["think"] = bool(THINK.search(q)) and "facts" in r   # the model should reason about it
    return r


if __name__ == "__main__":
    import sys
    q = " ".join(sys.argv[1:]) or "weather in Pune tomorrow"
    print(detect(q))
    print(json.dumps(lookup(q), indent=2, ensure_ascii=False))


_LVL = r"(50[- ]day|200[- ]day|52[- ]week (?:high|low)|20[- ]day (?:high|low))"


def check_levels(answer, levels):
    """Wrong 'above / below' statements in a stock answer, checked against the real numbers (no model).
    'price is below its 52-week low' when it is above → listed. Returns [message, ...]."""
    norm = lambda x: re.sub(r"[- ]", "-", x.lower())
    lv = {norm(k): v for k, v in levels.items()}
    wrong, text = [], answer
    # "50-day (moving average) above the 200-day": the two averages compared with each other
    gap = r"(?:\s+(?:moving|averages?|ma|sma|ema|line|is|was|has|have|crossed|now|currently|remains|stays|sits|moved|trading))*\s+"
    for m in list(re.finditer(rf"(?i){_LVL}{gap}(above|over|below|under)\s+(?:its\s+|the\s+|their\s+)?{_LVL}", text)):
        a, op, b = norm(m[1]), m[2].lower(), norm(m[3])
        if a in lv and b in lv and (lv[a] > lv[b]) != (op in ("above", "over")):
            wrong.append(f"says the {m[1]} average is {op} the {m[3]}, but it is {lv[a]:,.2f} vs {lv[b]:,.2f}")
        text = text.replace(m[0], " ")
    # "(the price / it / shares) … below its 52-week low": the price against a level
    for m in re.finditer(rf"(?i)\b(above|over|below|under)\b\s+(?:its\s+|the\s+|their\s+)?{_LVL}", text):
        op, b = m[1].lower(), norm(m[2])
        if b in lv and "price" in lv and (lv["price"] > lv[b]) != (op in ("above", "over")):
            wrong.append(f"says the price is {op} the {m[2]} ({lv[b]:,.2f}), but the price is {lv['price']:,.2f}")
    return wrong

