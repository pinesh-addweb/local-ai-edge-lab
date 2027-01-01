"""Quotations: a price given to a customer. Nothing in the accounts or the stock moves until one becomes a sale."""
import datetime
import json
import re

WORD = re.compile(r"(?i)(?<![\w\u0a80-\u0aff])(?:quotations?|quotes?|qoutation|qotation|kotes[ah]*n|kwotes[ah]*n|estimates?|proforma|bhav ?patrak|કોટેશન|ક્વોટેશન|એસ્ટિમેટ|ભાવપત્રક)(?![\w\u0a80-\u0aff])")
LIKE = "Type it like: \"quotation for Ramesh: 5 bags rice at 1200\"."
_LEAD = re.compile(r"(?i)^\W*(?:(?:please|make|give|create|write|prepare|new|send|an?|the|for|to|of)\b\W*)+")
_TAIL = re.compile(r"(?i)[\s,]+(?:(?:ka|ki|ke|nu|ni|no|નું|ની|નો|do|dedo|de do|dena|dijiye|banao|bana do|banavo|banavi do|aapo|aapjo|bhejo|moklo|apo|આપો|બનાવો|બનાવી આપો|મોકલો)[\s,.]*)+$")


def no(i):
    return f"QT/{i}"


def clean(a, action):
    """The checked fields of a quotation. Its items are checked exactly like those of a sale."""
    import books
    bill = books._clean({"action": "bill", "kind": "sale", "paid": "credit", **{f: action.get(f) for f in ("party", "date", "note", "lines")}})
    a.update({f: bill[f] for f in ("party", "date", "note", "lines")})
    first = datetime.date.fromisoformat(a["date"])
    try:
        last = datetime.date.fromisoformat(str(action["valid"])) if action.get("valid") else first + datetime.timedelta(days=15)
    except ValueError:
        raise ValueError("Valid until: please give a date.")
    if not first <= last <= first + datetime.timedelta(days=366):
        raise ValueError("Valid until: a day after the date of the quotation, at most a year later.")
    a["valid"] = last.isoformat()


def get(con, i):
    r = con.execute("SELECT * FROM quotes WHERE id = ?", (i,)).fetchone()
    if not r:
        raise ValueError(f"There is no quotation {no(i)}.")
    return r


def status(con, r):
    """open, sold or closed. A sale that was cancelled leaves its quotation open again."""
    import ledger
    if r["bill"] and con.execute(f"SELECT 1 FROM sales t WHERE bill = ? AND {ledger.LIVE} LIMIT 1", (r["bill"],)).fetchone():
        return "sold"
    return "closed" if r["closed"] else "open"


def must_be_open(con, i):
    r = get(con, i)
    now = status(con, r)
    if now != "open":
        raise ValueError(f"Quotation {no(i)} is " + ("already a sale." if now == "sold" else "closed. Open it again first."))
    return r


def numbers(con, lines):
    """[(line, item row or None, GST %, amount, GST, total)] and the three sums."""
    import books
    rows = [(x, *books._trade_numbers(con, dict(x, action="sale"))) for x in lines]
    return rows, [books.r2(sum(r[n] for r in rows)) for n in (3, 4, 5)]


def as_bill(r, a):
    """The sale a quotation becomes, at the prices that were quoted."""
    return {"action": "bill", "kind": "sale", "party": r["party"], "note": r["note"], "lines": json.loads(r["lines"]),
            **{f: a[f] for f in ("paid", "bank", "place", "date") if a.get(f)}}


def card(con, a):
    import books
    rows, (amount, gst, total) = numbers(con, a["lines"])
    out = [f"📝 Quotation for {a['party']}"] + [
        f"{x['item']}: {books.qty_s(x['qty'])} {item['unit'] if item else x.get('unit') or ''} × {books.money(x['rate'])}{books._less(x)} = {books.money(am)}".replace("  ", " ")
        + (f" + GST {books.fmt(rate)}%" if g else "") for x, item, rate, am, g, _ in rows]
    out += [f"⚠ You said {x['unit']}, but {item['name']} is counted in {item['unit']}. Check the quantity and rate."
            for x, item, *_ in rows if item and x.get("unit") and x["unit"].lower() != item["unit"].lower()]
    if gst:
        out.append(f"Items {books.money(amount)} + GST {books.money(gst)}")
    return out + [f"Total {books.money(total)}", f"Valid until {books.day_s(a['valid'])}", "Stock and accounts do not change until it becomes a sale."] + books._new_person(con, a["party"])


def save(con, a, user, now):
    """quote, edit_quote, close_quote. (quote_sale is saved as a bill in books.py.)"""
    import books
    k = a["action"]
    if k == "close_quote":
        r = get(con, a["id"])
        if status(con, r) == "sold":
            raise ValueError(f"Quotation {no(a['id'])} is already a sale.")
        con.execute("UPDATE quotes SET closed = ? WHERE id = ?", (0 if a.get("reopen") else 1, a["id"]))
        books._audit(con, user, k, a)
        return {"text": f"✅ Quotation {no(a['id'])} is {'open again' if a.get('reopen') else 'closed'}."}
    rows, (_, _, total) = numbers(con, a["lines"])
    lines = [{"item": x["item"], "qty": x["qty"], "rate": x["rate"], "gst": rate, "unit": item["unit"] if item else x.get("unit") or "pcs", **({"disc": x["disc"]} if x.get("disc") else {})}
             for x, item, rate, *_ in rows]  # the GST rate and price of today are what the customer was promised
    vals = (a["date"], a["valid"], a["party"], json.dumps(lines, ensure_ascii=False), total, a["note"])
    if k == "edit_quote":
        must_be_open(con, a["id"])
        con.execute("UPDATE quotes SET date = ?, valid = ?, party = ?, lines = ?, total = ?, note = ? WHERE id = ?", (*vals, a["id"]))
        i = a["id"]
    else:
        i = con.execute("INSERT INTO quotes (date, valid, party, lines, total, note, by_user, created) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (*vals, user["name"], now)).lastrowid
    books._audit(con, user, k, dict(a, id=i, total=total))
    return {"id": i, "text": f"✅ Saved quotation {no(i)} for {a['party']}: {books.money(total)}."}


def listed(con, find="", page=1, size=50):
    """One page of quotations, newest first."""
    rows = con.execute("SELECT * FROM quotes ORDER BY id DESC").fetchall()
    low = find.lower()
    rows = [r for r in rows if low in r["party"].lower() or low in no(r["id"]).lower() or low in r["lines"].lower()]
    return [{"id": r["id"], "no": no(r["id"]), "date": r["date"], "valid": r["valid"], "party": r["party"], "total": r["total"], "note": r["note"], "lines": json.loads(r["lines"]),
             "status": status(con, r), "bill": r["bill"], "by": r["by_user"]} for r in rows[(page - 1) * size:page * size]], len(rows)


def sheet(con, i, user):
    """Everything the printed quotation shows, in the form of books.invoice()."""
    import books
    if not books.perms_of(user) & {"sale.view", "reports.view"}:
        raise PermissionError("You don't have permission to see sales. Ask the owner.")
    r, me = get(con, i), books.shop(con)
    p = con.execute("SELECT * FROM parties WHERE name = ?", (r["party"],)).fetchone()
    party = {k: (p[k] or "") if p else "" for k in ("phone", "gstin", "address", "state")}
    party["name"] = r["party"]
    rows, (amount, gst, total) = numbers(con, json.loads(r["lines"]))
    here, there = books.state_of(me), books.state_of(party)
    gross = books.r2(sum(books.times(x["qty"], x["rate"]) for x, *_ in rows))
    return {"quote": True, "id": i, "valid": r["valid"], "shop": me, "party": party, "against": "", "state": here, "supply": there or here, "away": bool(here and there and here != there),
            "back": False, "no": no(i), "date": r["date"], "paid": "credit", "note": r["note"], "gross": gross, "off": books.r2(gross - amount), "amount": amount, "gst": gst, "total": total,
            "lines": [{"item": x["item"], "hsn": (item["hsn"] or "") if item else "", "qty": x["qty"], "unit": x["unit"], "rate": x["rate"], "disc": x.get("disc") or 0, "amount": am,
                       "gst_rate": rate, "gst": g, "total": t} for x, item, rate, am, g, t in rows]}


# ── sentences ────────────────────────────────────────────────────────────────────────────────────────────────
def said(text, read):
    """A sentence with the word quotation → (action or None, question or None), or None when it is about something else.
    read: how a sentence is read as an entry; the rest of a quotation is an ordinary sale."""
    m = WORD.search(text)
    if not m:
        return None
    number = re.search(r"(?i)(?:\bqt\s*/?\s*|[#\s])(\d{1,6})\b", text[m.end():])
    if number and re.search(r"(?i)\b(?:sale|sold|bill|invoice|accepted|final|pakk[aiu])\b|વેચાણ|બિલ|પાકું", text) and len(re.findall(r"\d+", text)) == 1:
        return {"action": "quote_sale", "id": int(number[1])}, None
    rest = re.sub(r"\s+", " ", re.sub(r"(?i)\b(?:an?|the)\s+$", "", text[:m.start()]) + " " + text[m.end():]).strip(" ,:-")
    sure = not re.match(r"(?i)quotes?$|estimates?$", m[0])  # "a quote about life", "estimate the cost": perhaps no quotation at all
    if not re.search(r"[\d\u0ae6-\u0aef]", rest):
        if not sure:
            return None
        return None, "Your quotations are on the Entries page, under Quotations. For a new one, t" + LIKE[1:]
    rest = re.sub(r"(?i)\s+ke\s+li?ye\b", " ko", re.sub(r"\s*માટે(?![\u0a80-\u0aff])", "ને", re.sub(r"(?i)\s+mate\b", " ne", rest)))
    core = _LEAD.sub("", _TAIL.sub("", re.sub(r"\s*:\s*", " ", rest)))
    core = re.sub(r"(?i)\b(?:banao|banavo|bana do|aapo|do)\b|બનાવો|આપો", " ", core).strip()
    ours = (core + " me becha",) if re.search(r"(?i)\bko\b", core) else (core + " na bhave vechya",) if re.search(r"(?i)\bne\b", core) else (core + " ના ભાવે વેચ્યા", core + " વેચ્યા") if re.search(r"[\u0a80-\u0aff]", core) else ()
    for s in (*ours, f"sold to {core}", f"sold {core}", core):
        a, _ = read(s)
        if a and a["action"] in ("sale", "bill") and a.get("kind", "sale") == "sale" and not a.get("back") and a.get("party"):
            lines = a["lines"] if a["action"] == "bill" else [{f: a[f] for f in ("item", "qty", "rate", "gst", "unit", "disc") if a.get(f) is not None}]
            return {"action": "quote", "party": a["party"], "lines": lines, **({"date": a["date"]} if a.get("date") else {})}, None
    return (None, LIKE) if sure else None
