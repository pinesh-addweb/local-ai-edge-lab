"""Batch numbers, expiry dates and barcodes. A batch is not a stock of its own: it says which part of the stock came in together.
What is left of each is added up from the entries, so it can never disagree with the stock. Goods sold without naming a batch are
taken to be the ones that expire first."""
import calendar
import datetime
import re

import ledger

NONE = "-"  # "from no batch in particular", said on purpose
SOON = 30  # days before the expiry date when it shows on the home page
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def date(v):
    """A date as it is printed on a packet → 2027-03-31. Month and year only: the last day of that month."""
    s = str(v or "").strip().lower()
    d = None
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})(?:[-/.](\d{1,2}))?", s)
    if m:
        y, mo, d = int(m[1]), int(m[2]), m[3]
    else:
        m = re.fullmatch(r"(?:(\d{1,2})[-/. ]+)?(\d{1,2}|[a-z]{3,9})[-/., ]+(\d{4}|\d{2})", s)
        if not m or m[2].isalpha() and m[2][:3] not in _MONTHS:
            raise ValueError("Expiry date: please write it like 31/03/2027 or 03/2027.")
        y, d = int(m[3]) + (2000 if len(m[3]) == 2 else 0), m[1]
        mo = _MONTHS.index(m[2][:3]) + 1 if m[2].isalpha() else int(m[2])
    try:
        out = datetime.date(y, mo, int(d) if d else calendar.monthrange(y, mo)[1])
    except (ValueError, calendar.IllegalMonthError):
        raise ValueError("Expiry date: there is no such day (write day/month/year).")
    if not 2000 <= y <= 2099:
        raise ValueError("Expiry date: please check the year.")
    return out.isoformat()


def clean(a, src):
    """Takes over batch and expiry from what came in."""
    if str(src.get("batch") or "").strip() == NONE:
        if a["action"] != "purchase":  # goods that come in simply have none
            a["batch"] = NONE
        src = dict(src, batch="")
    batch = re.sub(r"[^\w\u0a80-\u0aff/. -]", "", str(src.get("batch") or "")).strip().upper()[:30]
    if batch:
        a["batch"] = batch
    if src.get("expiry") not in (None, "", NONE):
        a["expiry"] = date(src["expiry"])


def barcode(v):
    code = re.sub(r"\s", "", str(v or ""))
    if code == NONE:
        return ""
    if code and not re.fullmatch(r"[A-Za-z0-9._/-]{3,48}", code):
        raise ValueError("Barcode: 3 to 48 letters and numbers.")
    return code


def by_barcode(con, code):
    code = str(code or "").strip()
    return con.execute("SELECT * FROM items WHERE barcode = ? AND barcode != ''", (code,)).fetchone() if code else None


def free(con, code, item_id=None):
    r = by_barcode(con, code)
    if r and r["id"] != item_id:
        raise ValueError(f"This barcode belongs to {r['name']} already.")


# ── what is left of each batch ───────────────────────────────────────────────────────────────────────────────
def left(con, item_id=None):
    """{item id: [{"batch", "expiry", "left"}, …]}, first to expire first, only what is still there. Read it, never change it."""
    return _left(con, item_id) if item_id else ledger.keep(con, "lots", _left)


def _left(con, item_id=None):
    only, args = (" AND item_id = ?", (item_id,)) if item_id else ("", ())
    every = " UNION ALL ".join(f"SELECT item_id, batch, expiry, {sign}qty q FROM {table} WHERE (batch != '' OR expiry != ''){only}"
                               for sign, table in (("", "purchases"), ("-", "sales"), ("", "adjustments")))
    out = {}
    stock = {r["id"]: r["stock"] for r in con.execute("SELECT id, stock FROM items" + (" WHERE id = ?" if item_id else ""), args)}
    for i, b, x, q in con.execute(f"SELECT item_id, batch, expiry, SUM(q) s FROM ({every}) GROUP BY 1, 2, 3 HAVING s > 1e-9 "
                                  "ORDER BY 1, CASE expiry WHEN '' THEN '9999' ELSE expiry END, batch", args * 3):
        out.setdefault(i, []).append({"batch": b, "expiry": x, "left": round(q, 6)})
    for i, rows in out.items():
        over = sum(r["left"] for r in rows) - max(0, stock.get(i, 0))
        for r in rows if over > 1e-9 else ():  # sold or counted without a batch: the first to expire went first
            cut = min(max(over, 0), r["left"])
            r["left"], over = round(r["left"] - cut, 6), over - cut
    return {i: rows for i, rows in ((i, [r for r in rows if r["left"] > 1e-9]) for i, rows in out.items()) if rows}


def find(con, item_id, batch):
    """The batch with this number, the first to expire when there are two. Also one that is sold out."""
    here = next((r for r in left(con, item_id).get(item_id, []) if r["batch"] == batch), None)
    return here or con.execute("SELECT batch, expiry FROM (SELECT batch, expiry, item_id, id FROM purchases UNION ALL SELECT batch, expiry, item_id, id FROM adjustments) "
                               "WHERE item_id = ? AND batch = ? ORDER BY expiry DESC LIMIT 1", (item_id, batch)).fetchone()


def name(r):
    import books
    batch = r.get("batch") if isinstance(r, dict) else r["batch"]
    expiry = r.get("expiry") if isinstance(r, dict) else r["expiry"]
    return ", ".join(([f"batch {batch}"] if batch and batch != NONE else []) + ([f"expires {books.day_s(expiry)}"] if expiry else []))


def choose(con, lines, day):
    """Gives every line of a sale its batch: the one somebody named, else the first to expire. A line that needs two batches becomes
    two lines, so that the bill says the truth. → the new lines. The lines are sales that were checked already."""
    import books
    out, have = [], {}
    for x in lines:
        item = books._item_row(con, x["item"])
        if not item or x.get("back") or x.get("batch") == NONE:
            out.append(x)
            continue
        rows = have.setdefault(item["id"], left(con, item["id"]).get(item["id"], []))
        if x.get("batch") or x.get("expiry"):
            if x.get("batch") and not x.get("expiry"):
                known = find(con, item["id"], x["batch"])
                if known and known["expiry"]:
                    x["expiry"] = known["expiry"]
            if x.get("expiry") and x["expiry"] < day:
                raise ValueError(f"{item['name']}, {name(x)}: this can't be sold any more. Choose another batch.")
            for r in rows:
                if (r["batch"], r["expiry"]) == (x.get("batch", ""), x.get("expiry", "")):
                    r["left"] -= x["qty"]
            out.append(x)
            continue
        good = [r for r in rows if r["left"] > 1e-9 and not (r["expiry"] and r["expiry"] < day)]
        if not good:
            out.append(dict(x, batch=NONE) if rows else x)
            continue
        if x.get("extra"):  # the owner's own columns belong to one entry: that line is not cut in two
            good = good[:1] if good[0]["left"] >= x["qty"] - 1e-9 else []
        need = x["qty"]
        for r in good:
            take = round(min(need, r["left"]), 6)
            if take > 1e-9:
                r["left"] -= take
                need = round(need - take, 6)
                out.append(dict(x, qty=take, **{f: r[f] for f in ("batch", "expiry") if r[f]}))
        if need > 1e-9:
            out.append(dict(x, qty=need, batch=NONE))
    return out


def warnings(con, lines, day):
    """For the card of a sale: a batch that does not hold that much, or goods that are past their date."""
    import books
    out, need = [], {}
    for x in lines:
        item = books._item_row(con, x["item"])
        if item:
            k = (item["id"], x.get("batch") or "", x.get("expiry") or "")
            need[k] = need.get(k, 0) + x["qty"]
    for i in dict.fromkeys(k[0] for k in need):
        item, rows = con.execute("SELECT * FROM items WHERE id = ?", (i,)).fetchone(), left(con, i).get(i, [])
        for (j, b, x), q in need.items():
            if j == i and (b or x) and b != NONE:
                there = sum(r["left"] for r in rows if (r["batch"], r["expiry"]) == (b, x))
                if there < q - 1e-9:
                    out.append(f"⚠ Only {books.qty_s(there)} {item['unit']} {item['name']} left of {name({'batch': b, 'expiry': x})}.")
        old = [r for r in rows if r["expiry"] and r["expiry"] < day]
        if old:
            out.append(f"⚠ {books.qty_s(sum(r['left'] for r in old))} {item['unit']} {item['name']} expired on {books.day_s(old[0]['expiry'])}. Don't sell it.")
    return out


def put(con, table, rid, a):
    if a.get("batch", NONE) != NONE or a.get("expiry"):
        con.execute(f"UPDATE {table} SET batch = ?, expiry = ? WHERE id = ?", ("" if a.get("batch") == NONE else a.get("batch", ""), a.get("expiry", ""), rid))


def listed(con, days=None):
    """Everything with a batch or a date that is still there, first to expire first. days: only what expires within so many days."""
    import books
    now = books.today()
    end = (datetime.date.fromisoformat(now) + datetime.timedelta(days=days)).isoformat() if days is not None else None
    items = {r["id"]: r for r in con.execute("SELECT id, name, unit FROM items")}
    rows = [dict(r, item=items[i]["name"], unit=items[i]["unit"], old=bool(r["expiry"] and r["expiry"] < now)) for i, all_ in left(con).items() for r in all_
            if end is None or r["expiry"] and r["expiry"] <= end]
    return sorted(rows, key=lambda r: (r["expiry"] or "9999", r["item"].lower(), r["batch"]))


def report(con):
    import books
    rows = listed(con, 90)
    if not rows:
        return "✅ Nothing expires in the next 90 days."
    show = lambda r: f"- {r['item']}{' (batch ' + r['batch'] + ')' if r['batch'] else ''}, {books.qty_s(r['left'])} {r['unit']}: {books.day_s(r['expiry'])}"  # noqa: E731
    old, soon = [r for r in rows if r["old"]], [r for r in rows if not r["old"]]
    return "\n".join(["⏳ **Expiry dates, next 90 days**"] + (["**Already expired**"] + [show(r) for r in old] if old else []) + (["**Expires soon**"] + [show(r) for r in soon] if soon else []))


# ── sentences ────────────────────────────────────────────────────────────────────────────────────────────────
_DAY = r"(?:\d{4}-\d{1,2}(?:-\d{1,2})?|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|\d{1,2}[-/.]\d{2,4}|(?:\d{1,2}\s+)?(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[ ,-]+\d{2,4})"
_EXPIRY = re.compile(r"(?i)[\s,(]*(?:\b(?:with|and|aur|ane)\s+)?(?:(?<![\w])(?:exp(?:iry|ires|iring|iration)?\.?(?:\s*date)?|best before|use by)|એક્સપાયરી(?:\s*(?:ડેટ|તારીખ))?)\s*(?:(?:is|on|:|-)\s*)?(" + _DAY + r")\b\)?")
_BATCH = re.compile(r"(?i)[\s,(]*(?:\b(?:with|and|from|aur|ane)\s+)?(?:(?<![\w])(?:batch|(?<!\ba )lot)|બેચ)\s*(?:(?:no\.?|number|num|નંબર|:|#)\s*)*([a-z0-9][a-z0-9/-]*\d[a-z0-9/-]*|\d+|(?-i:[A-Z]{1,4})(?![a-zA-Z]))(?:\s*(?:mathi|se|માંથી))?\)?(?=[\s,.)]|$)")
_ASK = re.compile(r"(?i)\b(?:expir(?:y|ed|es|ing|e)|expiry dates?)\b|એક્સપાય")
_ASK_REST = re.compile(r"(?i)^(?:\W|\b(?:show|me|what|which|items?|goods|stock|products?|medicines?|is|are|the|my|our|list|of|report|dates?|soon|will|going|to|this|next|month|week|all|near|about|has|have|already|"
                       r"kya|kaun|kaunsa|kaunse|kaunsi|maal|mal|hone|wala|wale|wali|hai|hain|ho|raha|rahe|gaya|gaye|dikhao|batao|batavo|kayo|kayi|shu|thay|thase|thavano|thai|chhe|che|gayo|gayu|"
                       r"jaldi|in|days?|\d+)\b|કયો|કઈ|શું|માલ|વસ્તુ|થાય|થશે|થવાનો|થવાની|છે|બતાવો|થઈ|ગયો|ગયું|ગઈ|લિસ્ટ|તારીખ|ડેટ|[ીરિડટ])+$")


def asked(said):
    """"what will expire soon?" → True"""
    return bool(_ASK.search(said)) and bool(_ASK_REST.match(_ASK.sub(" ", said).strip() or " "))


def said_lot(said):
    """A sentence → (the sentence without batch and expiry, {"batch", "expiry"}) or (said, {})."""
    out, rest = {}, said.translate(str.maketrans("૦૧૨૩૪૫૬૭૮૯", "0123456789"))
    m = _EXPIRY.search(rest)
    if m:
        out["expiry"], rest = date(m[1]), rest[:m.start()] + " " + rest[m.end():]
    m = _BATCH.search(rest)
    if m:
        out["batch"], rest = m[1].upper(), rest[:m.start()] + " " + rest[m.end():]
    return (re.sub(r"\s+([,.])", r"\1", re.sub(r"\s+", " ", rest)).strip(" ,"), out) if out else (said, {})
