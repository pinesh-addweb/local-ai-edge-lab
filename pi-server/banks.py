"""Several bank accounts. An entry still says only "bank"; beside it stands which one (0 = the first account, where everything
was before there were more). In transfers the account is written as "bank" or "bank:3"."""
import re

_L = r"\w\u0a80-\u0aff"
_TAIL = r"(?:\s*(?:bank|account|acct|a/c|khat[au]|બેંક|બેન્ક|ખાત[ાુું]+|એકાઉન્ટ)(?![" + _L + r"]))*"
_SCRIPT = {"sbi": "એસબીઆઈ એસબીઆઇ", "hdfc": "એચડીએફસી", "icici": "આઈસીઆઈસીઆઈ આઇસીઆઇસીઆઇ", "axis": "એક્સિસ", "kotak": "કોટક", "pnb": "પીએનબી", "bob": "બીઓબી", "baroda": "બરોડા", "idbi": "આઈડીબીઆઈ"}
_FROM, _TO = r"mathi|maathi|thi|se|માંથી|માથી|થી", r"mein|me|maa|ma|par|pe|માં|મા|પર"
_LENT = re.compile(r"(?i)\b(?:loan|lon|interest|commission|vyaj|byaj)\b|લોન|વ્યાજ|કમિશન")
LIKE = "GLOB 'bank:[0-9]*'"  # the other accounts, as they stand in transfers


def names(con):
    """[(id, name)], the first account first."""
    r = con.execute("SELECT value FROM settings WHERE key = 'main_bank'").fetchone()
    return [(0, r["value"] if r else "Bank")] + [(b["id"], b["name"]) for b in con.execute("SELECT id, name FROM banks ORDER BY id")]


def get(con, name):
    """(id, name) of an account by its name, or None. "bank" is the first one."""
    low = str(name or "").strip().lower()
    known = names(con)
    return known[0] if low == "bank" else next((b for b in known if b[1].lower() == low), None)


def find(con, name):
    b = get(con, name)
    if not b:
        raise ValueError(f"There is no bank account called \"{name}\". The owner can add it on the Team page, under Bank accounts.")
    return b


def code(con, x):
    """A side of a transfer as it is stored."""
    b = get(con, x)
    return x if not b else f"bank:{b[0]}" if b[0] else "bank"


def shown(con, x):
    """A side of a transfer as people read it, or None when it is no bank."""
    x = str(x)
    if x == "bank" or re.fullmatch(r"bank:\d+", x):
        i = int(x[5:] or 0)
        return next((n for k, n in names(con) if k == i), "Bank")
    b = get(con, x)
    return b and b[1]


def tidy(con, a):
    """The account of an entry, as it is called in the books. The first one needs no name: entries were made before there were others."""
    if a.get("bank"):
        i, a["bank"] = find(con, a["bank"])
        if not i:
            del a["bank"]


def which(con, a):
    """The name to show on a card, "" while there is only one account."""
    known = names(con)
    if (a.get("paid") or a.get("mode")) != "bank" or len(known) < 2:
        return ""
    return a.get("bank") or known[0][1]


def balances(con):
    """[(name, money in it)] of every account."""
    out = {}
    for sql in ("SELECT bank, SUM(total) FROM sales WHERE paid = 'bank'", "SELECT bank, -SUM(total) FROM purchases WHERE paid = 'bank'",
                "SELECT bank, SUM(CASE direction WHEN 'received' THEN amount ELSE -amount END) FROM payments WHERE mode = 'bank'", "SELECT bank, -SUM(amount) FROM expenses WHERE mode = 'bank'"):
        for i, x in con.execute(sql + " GROUP BY bank"):
            out[i or 0] = out.get(i or 0, 0) + (x or 0)
    for f, sign in (("dst", 1), ("src", -1)):
        for k, x in con.execute(f"SELECT {f}, SUM(amount) FROM transfers WHERE {f} = 'bank' OR {f} {LIKE} GROUP BY {f}"):
            i = int(k[5:] or 0)
            out[i] = out.get(i, 0) + sign * (x or 0)
    return [(n, round(out.get(i, 0) + 0.0, 2)) for i, n in names(con)]


_ASKED = set("show give tell me my the of in book passbook pass ledger statement balance khata khatu hisab how much is there money kitna kitne hai he ketla ketlu che chhe paisa rupees "
             "please now aaj aaje બેલેન્સ ખાતું બુક પાસબુક બતાવો કેટલા કેટલું છે પૈસા રૂપિયા હિસાબ માં bank account".split())


def asked(said, found):
    """"SBI balance", "bank book SBI": a question about one account, with nothing else in it."""
    rest = said
    for _, _, s, e, _ in reversed(found):
        rest = rest[:s] + " " + rest[e:]
    words = set(re.findall(r"[" + _L + r"]+", rest.lower()))
    return len(found) == 1 and words <= _ASKED and bool(words or found[0][1] == "to")


# ── sentences ────────────────────────────────────────────────────────────────────────────────────────────────
def _words(name):
    low = name.lower()
    short = re.sub(r"(?i)\s+(?:bank|account|a/c)$", "", low).strip()
    out = {low} | ({short} if len(short) > 2 else set())
    for k, v in _SCRIPT.items():
        if k in short.split():
            out |= {re.sub(r"\b" + k + r"\b", w, short) for w in v.split()}
    return sorted(out, key=len, reverse=True)


def said_banks(said, known, others=()):
    """[(name, "from" / "to" / "whom" / "", start, end, start of the name)] of the shop's accounts in a sentence; people and goods with such a name are not meant."""
    for p in sorted(others, key=len, reverse=True):
        if p.lower() in said.lower():
            said = re.sub(r"(?i)(?<![" + _L + r"])" + re.escape(p) + r"(?![" + _L + r"])", lambda m: "\x01" * len(m[0]), said)
    out = []
    for name in sorted((n for n in known if n.lower() != "bank"), key=len, reverse=True):
        rx = re.compile(r"(?i)(?<![" + _L + r"])(?:(?P<f>from|out of)\s+|(?P<t>into|in)\s+|(?P<w>to)\s+|(?P<b>by|via|through|with|using)\s+)?(?:(?:the|my|our)\s+)?(?P<n>" + "|".join(map(re.escape, _words(name))) +
                        r")" + _TAIL + r"(?:\s*(?P<o>" + _FROM + r")|\s*(?P<i>" + _TO + r")|\s*(?P<k>ne|ko|ને|e))?(?![" + _L + r"])")
        for m in rx.finditer(said):
            if not any(m.start() < e and s < m.end() for _, _, s, e, _ in out):
                out.append((name, "from" if m["f"] or m["o"] else "to" if m["t"] or m["i"] else "whom" if m["w"] or m["k"] else "", m.start(), m.end(), m.start("n")))
    return sorted(out, key=lambda x: x[2])


def not_lender(said, found):
    """"a loan from HDFC in SBI", "paid back the loan to HDFC from SBI": only SBI is the account."""
    if not _LENT.search(said):
        return found
    back = re.search(r"(?i)\b(?:re)?pa(?:id|y)\b|\b(?:chuka[a-z]*|bhary[aou]|bhara|chukv[a-z]*|chukav[a-z]*)\b|ચૂકવ|ભર્ય", said)
    return [f for f in found if f[1] == ("from" if back else "to")]


def between(said, found):
    """"moved 5000 from HDFC to SBI" → (action, None), (None, question) or (None, None)."""
    rest = said
    for _, _, s, e, _ in reversed(found):
        rest = rest[:s] + " " + rest[e:]
    rest = rest.translate(str.maketrans("૦૧૨૩૪૫૬૭૮૯", "0123456789"))
    numbers = re.findall(r"\d[\d,]*(?:\.\d+)?", rest)
    words = set(re.findall(r"[" + _L + r"]{2,}", re.sub(r"\d[\d,.]*", " ", rest.lower())))
    if len(numbers) != 1 or words - set("moved move transferred transfer sent send shifted put we rs rupees rupay rupaye rupiya rupya ru paisa paise money online neft imps rtgs upi by via and today aaj aaje kiya kiye kare karya karyu kar bheja bheje bheji dale dala "
                                        "mokalya moklya nakhya jama diya diye didha aapya from to in રૂપિયા પૈસા ટ્રાન્સફર કર્યા મોકલ્યા નાખ્યા જમા આજે".split()):
        return None, None
    src = next((f[0] for f in found if f[1] == "from"), None)
    dst = next((f[0] for f in found if f[1] in ("to", "whom") and f[0] != src), None)
    both = [f[0] for f in found]
    src, dst = src or next((n for n in both if dst and n != dst), None), dst or next((n for n in both if src and n != src), None)
    if not src or not dst:
        return None, f"From which account to which one? Like: \"moved 5000 from {both[0]} to {both[1]}\"."
    return {"action": "transfer", "src": src, "dst": dst, "amount": float(numbers[0].replace(",", ""))}, None


def ways(said, one, gujarati):
    """The sentence with the account's name as plain "bank", in the ways the rules know it."""
    name, role, s, e, at = one
    word = "બેંક" if gujarati else "bank"
    tail = said[at:e]
    last = re.search(r"(?i)\s*(" + _FROM + "|" + _TO + r")$", tail) if role in ("from", "to") and said[s:at].strip() == "" else None
    yield said[:at] + word + (" " if last and not gujarati else "") + (last[1] if last else "") + said[e:]
    cut = (said[:s] + " " + said[e:]).strip(" ,")
    yield cut + (" by bank" if not gujarati else "")
    if gujarati:
        yield word + "થી " + cut
        yield cut + " બેંકમાં"


def attach(a, name, role):
    """Give the account to an action that was read with plain "bank" → did it fit?"""
    if not a:
        return False
    k = a["action"]
    kind = a.get("kind") if k == "bill" else k
    if k == "transfer":
        sides = [f for f in ("src", "dst") if str(a.get(f)).lower() == "bank"]
        if len(sides) != 1 or role == "from" and sides[0] == "dst" or role == "to" and sides[0] == "src":
            return False
        a[sides[0]] = name
        return True
    f = "paid" if kind in ("sale", "purchase") else "mode"
    if kind not in ("sale", "purchase", "payment", "expense") or a.get(f) != "bank" or re.search(r"(?i)\bbank\b|બેંક", str(a.get("party") or a.get("category"))):
        return False
    comes = (kind == "sale") != bool(a.get("back")) if f == "paid" else a.get("direction") == "received"
    if role == ("from" if comes else "to"):
        return False
    for x in [a] + a.get("lines", []):
        x.update({f: "bank", "bank": name})
    return True
