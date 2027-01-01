"""Shop and godowns: what lies where, and sentences that name a place. The first place (id 0) is the shop itself.
Goods that move between places never change the stock as a whole, what it is worth, or any account."""
import re

import gujarati

SAME = ({"godown", "godaun", "gudam", "godam", "warehouse", "ગોડાઉન", "ગોદામ"}, {"shop", "dukaan", "dukan", "દુકાન"})
_L = r"\w\u0a80-\u0aff"
_OUT = r"mathi|maathi|ma thi|thi|se|માંથી|માથી|થી"
_IN = r"mein|maa|me|ma|pe|par|માં|મા|પર"
_VERB = re.compile(r"\b(?:mov(?:e|ed|ing)|shift(?:ed)?|transfer(?:red)?|sen[dt]|took|brought|bhej[aei]|bhij?waya|mokl(?:ya|yu|yo|i|avya|avyu)|khased(?:ya|yu|i|vya)?|muk(?:ya|yu|yo|i)|"
                   r"lavya|laye|laya|rakh[aei])\b|મોકલ|ખસેડ|મૂક|લાવ્ય|ફેરવ", re.I)
_REST = set("please i we have maine humne hamne ame aapne aap apne of the to from into and today aaj aaje now hai hain chhe che diya diye di aapya didha didhi kar karya karyu kiya stock mal maal goods "
            "મેં અમે આપણે આજે છે દીધા દીધી આપ્યા કર્યા માલ સ્ટોક".split())
_UNIT = re.compile(r"(?i)^(?:bags?|bori|boriyan|bora|guni|theli|katta|katte|kgs?|kilos?|kilogram|gm|grams?|ltr|litres?|liters?|litar|pcs|pieces?|nang|boxe?s?|peti|carton[s]?|packets?|peket|dozen|darjan|quintal|ton|"
                   r"metres?|meters?|rolls?|bottles?|tins?|dabba|બોરી|ગુણી|થેલી|કિલો|કિગ્રા|લિટર|નંગ|પેટી|બોક્સ|પેકેટ|ડઝન|કાર્ટન|મીટર|ડબ્બા|ક્વિન્ટલ|ટન)$")


def names(con):
    """[(id, name)], the shop first."""
    r = con.execute("SELECT value FROM settings WHERE key = 'main_place'").fetchone()
    return [(0, r["value"] if r else "Shop")] + [(p["id"], p["name"]) for p in con.execute("SELECT id, name FROM places ORDER BY id")]


def find(con, name):
    """A place by name → its id, or a plain message."""
    for i, n in names(con):
        if n.lower() == str(name).strip().lower():
            return i, n
    raise ValueError(f"There is no godown called \"{name}\". Add it on the Stock page, under Godowns.")


def stock(con, item_id=None):
    """{(item id, place id): quantity}, added up from every movement there is."""
    only, args = (" WHERE item_id = ?", (item_id,)) if item_id else ("", ())
    out = {}
    for sql in ("SELECT item_id, place, SUM(qty) FROM purchases", "SELECT item_id, place, -SUM(qty) FROM sales", "SELECT item_id, place, SUM(qty) FROM adjustments",
                "SELECT item_id, src, -SUM(qty) FROM moves", "SELECT item_id, dst, SUM(qty) FROM moves"):
        for i, p, q in con.execute(sql + only + " GROUP BY 1, 2", args):
            out[i, p or 0] = round(out.get((i, p or 0), 0) + (q or 0), 6)
    return out


# ── sentences ────────────────────────────────────────────────────────────────────────────────────────────────
def _words(name):
    low = name.lower()
    return next((sorted(s | {low}, key=len, reverse=True) for s in SAME if low in s), [low])


def said_places(said, known, people=()):
    """[(name, "from" / "to" / "in" / "", start, end)] for the shop's own places in a sentence. Somebody else's godown is not one of them."""
    for p in sorted(people, key=len, reverse=True):  # "Gupta Shop" is a customer, not our shop
        if p.lower() in said.lower():
            said = re.sub(r"(?i)(?<![" + _L + r"])" + re.escape(p), lambda m: "\x01" * len(m[0]), said)
    out = []
    for name in sorted(known, key=len, reverse=True):
        rx = re.compile(r"(?i)(?<![" + _L + r"])(?:(?P<f>from|out of)\s+|(?P<t>to|into)\s+|(?P<i>in|at|inside)\s+)?(?:(?:the|my|our|apne|aapna|hamare|આપણા)\s+)?(?:" + "|".join(map(re.escape, _words(name))) +
                        r")(?:\s*(?P<o>" + _OUT + r")|\s*(?P<n>" + _IN + r"))?(?![" + _L + r"])")
        for m in rx.finditer(said):
            if re.match(r"(?i)\s*of\b", said[m.end():]) or re.search(r"(?i)(?:'s|\b(?:ke|ka|ki|na|ni|nu)|ના|ની|નું)\s*$", said[:m.start()]) or any(m.start() < e and s < m.end() for _, _, s, e in out):
                continue
            out.append((name, "from" if m["f"] or m["o"] else "to" if m["t"] else "in" if m["i"] or m["n"] else "", m.start(), m.end()))
    return sorted(out, key=lambda x: x[2])


def without(said, found):
    for _, _, s, e in sorted(found, key=lambda x: -x[2]):
        said = said[:s] + " " + said[e:]
    return re.sub(r"\s+([,.])", r"\1", re.sub(r"\s+", " ", said)).strip(" ,")


def move(said, known, items, parties):
    """"moved 10 bags rice from Shop to Godown", "10 bori chawal dukaan se godown bheja" → (action, None), (None, a question) or (None, None)."""
    found = said_places(said, known, parties)
    if not found or len(found) > 2 or not (len(found) == 2 or _VERB.search(said)):
        return None, None
    rest = without(said, found).translate(str.maketrans("૦૧૨૩૪૫૬૭૮૯", "0123456789"))
    if any(p.lower() in rest.lower() and re.search(r"(?i)(?<![" + _L + r"])" + re.escape(p), rest) for p in parties):
        return None, None
    numbers = re.findall(r"\d[\d,]*(?:\.\d+)?", rest)
    if len(numbers) != 1:
        return None, None
    rest = re.sub(r"\d[\d,]*(?:\.\d+)?", " ", rest)
    item = next((i for i in sorted(items, key=len, reverse=True) if i.lower() in rest.lower() and re.search(r"(?i)(?<![" + _L + r"])" + re.escape(i) + r"(?![" + _L + r"])", rest)), None)
    if item:
        rest = re.sub(r"(?i)" + re.escape(item), " ", rest, count=1)
    else:
        told = gujarati.goods_in(rest)
        same = [i for i in items if told and gujarati.goods_in(i) == told]
        if len(told) != 1 or len(same) != 1:
            return None, None
        item = same[0]
        rest = " ".join(w for w in rest.split() if not gujarati.goods_in(w))
    words = [w for w in re.findall(r"[" + _L + r"]+", _VERB.sub(" ", rest).lower()) if not _UNIT.match(w) and w not in _REST and not re.fullmatch(r"[\u0a80-\u0aff]{1,3}", w)]
    if words:
        return None, None
    src = next((n for n, r, _, _ in found if r == "from"), None)
    dst = next((n for n, r, _, _ in found if r in ("to", "in") and n != src), None)
    if len(found) == 2:
        both = [n for n, *_ in found]
        src = src or next((n for n in both if n != dst), None) if dst else src
        dst = dst or next((n for n in both if n != src), None) if src else dst
    elif len(known) == 2:
        other = next(n for n in known if n != found[0][0])
        if src:
            dst = other
        else:
            src, dst = other, found[0][0]
    if not src or not dst or src == dst:
        return None, "From which place to which place? Like: \"moved 10 bags rice from " + known[0] + " to " + known[1] + "\"."
    return {"action": "move_stock", "item": item, "qty": float(numbers[0].replace(",", "")), "src": src, "dst": dst}, None
