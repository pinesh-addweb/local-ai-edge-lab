"""Import and export of the books (CSV and Excel). Permissions come from books.py, the same as everywhere else:
export = "data.export" + what the person may see; import = "data.import" + what the person may enter.

An import is first only checked (nothing saved): how many rows are ready, what is wrong with the others. Saving writes
the good rows in one go, all or none. A row goes through the same checks as a form.
"""
import datetime, hashlib, json, re, time

import books, sheets

# column title → field, per list. Exports have the same titles, so an exported file can be filled in and imported.
_TRADE = [("Date", "date"), ("{}", "party"), ("Item", "item"), ("Quantity", "qty"), ("Unit", "unit"), ("Rate", "rate"), ("GST %", "gst"),
          ("Payment", "paid"), ("Note", "note"), ("Batch", "batch"), ("Expiry", "expiry"), ("Godown", "place")]
COLUMNS = {
    "items": [("Name", "name"), ("Unit", "unit"), ("Stock", "stock"), ("Buying price", "buy_price"), ("Selling price", "sell_price"),
              ("GST %", "gst"), ("Warn at", "low_alert"), ("HSN code", "hsn"), ("Barcode", "barcode")],
    "parties": [("Name", "name"), ("Phone", "phone"), ("GSTIN", "gstin"), ("Address", "address"), ("State", "state"), ("Opening balance", "opening")],
    "sales": [(t.format("Customer"), f) for t, f in _TRADE] + [("Discount %", "disc")],
    "purchases": [(t.format("Supplier"), f) for t, f in _TRADE],
    "payments": [("Date", "date"), ("Person", "party"), ("Direction", "direction"), ("Amount", "amount"), ("Payment by", "mode"), ("Note", "note")],
    "expenses": [("Date", "date"), ("Category", "category"), ("Amount", "amount"), ("Payment by", "mode"), ("Note", "note")],
    "transfers": [("Date", "date"), ("From", "src"), ("To", "dst"), ("Amount", "amount"), ("Note", "note")],
}
ALIASES = {  # other titles people use, lower case, letters and digits only
    "name": "itemname product productname customername suppliername party particulars item customer supplier person",
    "party": "customer supplier party person name customername suppliername partyname buyer vendor shop",
    "item": "item itemname product productname goods description", "qty": "qty quantity nos units", "unit": "unit uom",
    "rate": "rate price unitprice rateeach", "gst": "gst gstrate gstpercent tax taxrate", "paid": "payment paid paymentmode mode paidby paymentby",
    "mode": "paymentby payment mode paymentmode paid paidby", "date": "date day billdate invoicedate entrydate",
    "note": "note notes remark remarks comment billno invoiceno", "amount": "amount total value rs rupees", "direction": "direction type inout",
    "category": "category expense expensetype head for", "phone": "phone mobile phoneno phonenumber mobileno mobilenumber contact",
    "stock": "stock openingstock instock qty quantity closingstock", "buy_price": "buyingprice buyprice purchaseprice cost costprice purchaserate",
    "sell_price": "sellingprice sellprice saleprice mrp price rate salerate", "low_alert": "warnat lowalert minstock reorderlevel minimum",
    "barcode": "barcode ean upc gtin barcodeno barcodenumber", "batch": "batch batchno batchnumber lot lotno", "expiry": "expiry exp expdate expirydate bestbefore", "place": "godown place warehouse location"}
PAID = dict(books._PAID, **{"bank / upi": "bank", "bank/upi": "bank", "card": "bank", "cheque": "bank", "neft": "bank", "paytm": "bank",
                            "due": "credit", "unpaid": "credit", "udhar": "credit"})
DIRECTION = {"received": "received", "in": "received", "receipt": "received", "credit": "received", "paid": "paid", "out": "paid",
             "payment": "paid", "debit": "paid", "made": "paid"}
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def _key(title):
    return re.sub(r"[^a-z0-9]", "", str(title).lower())


def _date(v):
    """2026-12-15, 15/12/2026, 15-12-26, 15 Dec 2026, or Excel's own date. Day first, as written in India."""
    if isinstance(v, float):
        if 20000 <= v <= 80000:
            return sheets.excel_date(v).isoformat()
        raise ValueError("Date: please write it like 15/12/2026.")
    s = str(v).strip().split("T")[0]
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?: .*)?", s)
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = re.fullmatch(r"(\d{1,2})[-/. ](\d{1,2}|[A-Za-z]{3,9})[-/., ]+(\d{4}|\d{2})(?: .*)?", s)
        if not m or m[2].isalpha() and m[2][:3].lower() not in MONTHS:
            raise ValueError("Date: please write it like 15/12/2026.")
        d, y = int(m[1]), int(m[3]) + (2000 if len(m[3]) == 2 else 0)
        mo = MONTHS.index(m[2][:3].lower()) + 1 if m[2].isalpha() else int(m[2])
    try:
        return datetime.date(y, mo, d).isoformat()
    except ValueError:
        raise ValueError("Date: there is no such day (write day/month/year).")


def _map(table, titles):
    """Column number → field, custom columns included; and the titles that were not understood."""
    with books.db() as con:
        own = {_key(c): c for c in books._custom(con, table)}
    exact = {_key(t): f for t, f in COLUMNS[table]}
    out, ignored = {}, []
    for i, t in enumerate(titles):
        k = _key(t)
        f = exact.get(k) or None if k in exact or k in own else next((f for _, f in COLUMNS[table] if k and k in ALIASES.get(f, "").split() and k not in exact), None)
        if f and f not in out.values():
            out[i] = f
        elif k in own:
            out[i] = "x:" + own[k]
        elif k == "status":
            out[i] = "status"
        elif k:
            ignored.append(str(t))
    return out, ignored


def _action(table, row, fields):
    """One file row → an action (books._clean checks it), or None for a row that must be skipped."""
    v = {f: row[i] for i, f in fields.items() if i < len(row) and row[i] not in ("", None)}
    status = str(v.pop("status", "")).lower()
    if status.startswith("cancel"):
        return None  # our own export: a cancelled entry and its reverse entry
    if status == "goods back" and isinstance(v.get("qty"), float):
        v["qty"] = abs(v["qty"])
    a = {"action": {"items": "add_item", "parties": "add_party"}.get(table, table[:-1])}
    for f, x in v.items():
        if f.startswith("x:"):
            a.setdefault("extra", {})[f[2:]] = _words(x)
        elif f == "date":
            a[f] = _date(x)
        elif f == "expiry":
            a[f] = _date(x) if isinstance(x, float) else books.lots.date(x)
        elif f in ("paid", "mode", "direction"):
            known = DIRECTION if f == "direction" else PAID
            a[f] = known.get(str(x).strip().lower())
            if a[f] is None and f != "direction":  # the name of one of the bank accounts
                a[f], a["bank"] = "bank", _words(x)
                with books.db() as con:
                    if not books.banks.get(con, x):
                        a[f] = None
            if a[f] is None or f == "mode" and a[f] == "credit":
                raise ValueError(f"\"{x}\": please write " + {"direction": "received or paid", "paid": "cash, bank or credit"}.get(f, "cash or bank") + ".")
        elif f in ("gst", "qty", "rate", "amount", "stock", "buy_price", "sell_price", "low_alert", "opening"):
            a[f] = str(x).replace("%", "") if isinstance(x, str) else round(x, 6)
        else:
            a[f] = _words(x)
    if status == "goods back":
        a["back"] = True
    if table == "payments" and not a.get("direction"):
        raise ValueError("Direction: please write received or paid.")
    if table in ("sales", "purchases") and a.get("rate") is None:
        raise ValueError("Rate: please give a number.")
    return books._clean(a)


def _words(x):
    return str(int(x)) if isinstance(x, float) and x.is_integer() else str(x)


def importable(user):
    perms = books.perms_of(user)
    return [t for t, p in books.IMPORT_PERM.items() if "data.import" in perms and p in perms]


def load(table, filename, data, user, save=False):
    """Check a file, or save its good rows. → {"ready", "new", "changed", "problems", "ignored", "sample", "again"?, "saved"?}"""
    if table not in importable(user):
        raise PermissionError("You don't have permission to import " + books.TABLES.get(table, "this").lower() + ". Ask the owner.")
    rows = sheets.read_table(filename, data, books.TABLES[table])
    start = next((i for i, r in enumerate(rows) if r), None)
    if start is None:
        raise ValueError("The file is empty.")
    fields, ignored = _map(table, rows[start])
    need = {"items": ["name"], "parties": ["name"], "expenses": ["category", "amount"], "transfers": ["src", "dst", "amount"], "payments": ["party", "amount", "direction"]}.get(
        table, ["party", "item", "qty", "rate"])
    names = {f: t for t, f in COLUMNS[table]}
    missing = [names[f] for f in need if f not in fields.values()]
    if missing:
        raise ValueError("The first row must have the column titles. Missing: " + ", ".join(missing) + ". The template shows how it should look.")
    good, problems, skipped = [], [], 0
    with books.db() as con:
        closed = books.setting(con, "closed_to")
        known_places = {n.lower() for _, n in books.places.names(con)}
        accounts = {r["name"].lower() for r in con.execute("SELECT name FROM own_accounts")} | set(books.ledger.BUILT_IN)
    for n, row in enumerate(rows[start + 1:], start + 2):
        if not row:
            continue
        try:
            a = _action(table, row, fields)
            if a is None:
                skipped += 1
                continue
            if a.get("date") and a["date"] <= closed:
                raise ValueError(f"The books are closed up to {books.day_s(closed)}.")
            if closed and a.get("opening"):
                raise ValueError("Opening balances can't change while a period is closed.")
            if a.get("place") and a["place"].lower() not in known_places:
                raise ValueError(f"There is no godown called \"{a['place']}\". Add it on the Stock page first.")
            for f in ("src", "dst"):
                if f in a and a[f].lower() not in accounts:
                    raise ValueError(f"There is no account called \"{a[f]}\" yet. Enter its first transfer by hand.")
            if a.get("back") and a.get("rate") is not None and not a.get("paid"):
                a["paid"] = "credit"
            good.append(a)
        except ValueError as e:
            problems.append({"row": n, "why": str(e)})
    digest = hashlib.sha256(data).hexdigest()
    with books.db() as con:
        known = {r["name"].lower() for r in con.execute(f"SELECT name FROM {table}")} if table in ("items", "parties") else set()
        before = [json.loads(r["detail"]) for r in con.execute("SELECT detail FROM audit WHERE action = 'import'")]
        sample = [_show(con, a) for a in good[:5]]
    changed = sum(a["name"].lower() in known for a in good) if known else 0
    out = {"ready": len(good), "new": len(good) - changed, "changed": changed, "problems": problems[:50], "bad": len(problems),
           "skipped": skipped, "ignored": ignored, "sample": sample,
           "again": any(d.get("hash") == digest and d.get("table") == table for d in before)}
    if not save:
        return out
    if not good:
        raise ValueError("There is nothing to import in this file.")
    now = int(time.time())
    with books._lock, books.db() as con:  # one transaction: an error leaves the books as they were
        for a in good:
            _put(con, table, a, user, now)
        books._audit(con, user, "import", {"table": table, "rows": len(good), "file": str(filename)[:100], "hash": digest})
    return dict(out, saved=len(good))


def _show(con, a):
    if a["action"] == "add_item":
        return ", ".join([a["name"]] + [f"{t.lower()} {books.fmt(a[f])}" for t, f in COLUMNS["items"] if f in a and f not in ("name", "unit")])
    return ", ".join(x for x in (a["name"], a["phone"]) if x) if a["action"] == "add_party" else books._line(con, a)


def _put(con, table, a, user, now):
    """Save one row. A name that exists already is updated with what the file says, except its stock: that may have
    moved since the file was made."""
    if table in ("items", "parties") and con.execute(f"SELECT 1 FROM {table} WHERE name = ?", (a["name"],)).fetchone():
        keep = [f for f in ("buy_price", "sell_price", "gst", "low_alert", "hsn", "barcode") if f in a] if table == "items" else \
            [f for f in ("phone", "gstin", "address", "state", "opening") if a.get(f)]
        if table == "items" and a["unit"] != "pcs":
            keep.append("unit")
        if keep:
            books._save(con, {"action": "edit_item" if table == "items" else "edit_party", "name": a["name"],
                              "changes": {f: a[f] for f in keep}}, user, now)
        return
    books._save(con, a, user, now)


# ── export ───────────────────────────────────────────────────────────────────────────────────────────────────
def _rows(con, table, user, frm, to):
    perms = books.perms_of(user)
    own = books._custom(con, table)
    titles = [t for t, _ in COLUMNS[table]]
    own_titles = [c.replace("_", " ").capitalize() for c in own]
    extra = lambda r: [r["c_" + c] for c in own]  # noqa: E731
    if table == "items":
        costs = bool(perms & {"items.edit", "reports.view"})  # what it cost: the same rule as on the stock page
        cols = [(t, f) for t, f in COLUMNS[table] if costs or f != "buy_price"]
        return [[t for t, _ in cols] + own_titles] + [[r[f] for _, f in cols] + extra(r) for r in con.execute("SELECT * FROM items ORDER BY name")]
    if table == "parties":
        bal = "reports.view" in perms
        owed = books.balances(con) if bal else {}
        return [[t for t in titles if bal or t != "Opening balance"] + (["Balance (+ they owe you)"] if bal else []) + own_titles] + [
            [r["name"], r["phone"], r["gstin"], r["address"], books.STATES.get(r["state"], ""), r["opening"] or None][:6 if bal else 5] + ([owed.get(r["id"], 0)] if bal else []) + extra(r)
            for r in con.execute("SELECT * FROM parties ORDER BY name").fetchall()]
    day = lambda s: datetime.date.fromisoformat(s)  # noqa: E731
    known = dict(books.banks.names(con))
    how = lambda r: {"cash": "Cash", "credit": "Credit"}.get(r["mode" if "mode" in r.keys() else "paid"]) or known.get(r["bank"] or 0, "Bank")  # noqa: E731
    status = lambda r: "cancelled" if r["cancelled"] else f"cancels #{r['cancels']}" if r["cancels"] else "goods back" if "is_return" in r.keys() and r["is_return"] else ""  # noqa: E731
    end = lambda r: [f"#{r['id']}", status(r), r["by_user"]]  # noqa: E731
    tail = ["No.", "Status", "Entered by"]
    span = (frm or "0000", to or "9999")
    if table in ("sales", "purchases"):
        inv = ["Invoice"] if table == "sales" else []
        spots = dict(books.places.names(con))
        return [titles + ["Amount", "GST amount", "Total"] + inv + own_titles + tail] + [
            [day(r["date"]), r["party"], r["item"], r["qty"], r["unit"], r["rate"], r["gst_rate"], how(r), r["note"], r["batch"] or None, day(r["expiry"]) if r["expiry"] else None, spots.get(r["place"] or 0) if len(spots) > 1 else None] + ([r["disc"] or None] if inv else []) + [
             r["amount"], r["gst"], r["total"]] + ([books.invoice_no(r)] if inv else []) + extra(r) + end(r)
            for r in con.execute(f"SELECT t.*, p.name party, i.name item, i.unit FROM {table} t JOIN parties p ON p.id = t.party_id "
                                 "JOIN items i ON i.id = t.item_id WHERE t.date BETWEEN ? AND ? ORDER BY t.date, t.id", span)]
    if table == "transfers":
        place = lambda n: books.banks.shown(con, n) or books.ledger.BUILT_IN.get(n, n) if n != "owner" else "Owner"  # noqa: E731
        return [titles + own_titles + tail] + [[day(r["date"]), place(r["src"]), place(r["dst"]), r["amount"], r["note"]] + extra(r) + end(r)
                                               for r in con.execute("SELECT * FROM transfers WHERE date BETWEEN ? AND ? ORDER BY date, id", span)]
    who = "p.name party FROM payments t JOIN parties p ON p.id = t.party_id" if table == "payments" else "t.category party FROM expenses t"
    return [titles + own_titles + tail] + [
        [day(r["date"]), r["party"]] + ([r["direction"].capitalize()] if table == "payments" else [])
        + [r["amount"], how(r), r["note"]] + extra(r) + end(r)
        for r in con.execute(f"SELECT t.*, {who} WHERE t.date BETWEEN ? AND ? ORDER BY t.date, t.id", span)]


def dump(table, fmt, user, frm=None, to=None, template=False):
    """→ (file name, content type, bytes). table "all": every list the person may see, one sheet each (Excel only)."""
    fmt = "csv" if fmt == "csv" else "xlsx"
    if template:
        if table not in importable(user):
            raise PermissionError("You don't have permission to import this. Ask the owner.")
        with books.db() as con:
            tables = [(books.TABLES[table], [[t for t, _ in COLUMNS[table]] + [c.replace("_", " ").capitalize() for c in books._custom(con, table)]])]
    else:
        lists = books.may_export(user)
        if table != "all" and table not in lists or not lists:
            raise PermissionError("You don't have permission to export this. Ask the owner.")
        fmt = "xlsx" if table == "all" else fmt
        frm, to = (books._date(x) if x else None for x in (frm, to))
        with books._lock, books.db() as con:
            tables = [(books.TABLES[t], _rows(con, t, user, frm, to)) for t in (lists if table == "all" else [table])]
            books._audit(con, user, "export", {"table": table, "format": fmt, "from": frm, "to": to})
    name = f"books-{'template-' if template else ''}{ {'parties': 'people'}.get(table, table)}" + ("" if template else "-" + books.today())
    if fmt == "csv":
        return name + ".csv", "text/csv; charset=utf-8", sheets.write_csv(tables[0][1])
    return name + ".xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", sheets.write_xlsx(tables)


def dump_report(action, user):
    """One report as an Excel file → (file name, content type, bytes). Needs both permissions: export and reports."""
    a = books.check(dict(action, action="export_report"), user)
    if "reports.view" not in books.perms_of(user) or a["kind"] not in books.ACCOUNT_REPORTS:
        raise PermissionError("You don't have permission to export this report. Ask the owner.")
    with books._lock, books.db() as con:
        r = books.table_report(con, a)
        more = books.ledger.gst_return(con, a["from"], a["to"], books.state_of(books.shop(con)), books.STATES, books.invoice_no) if a["kind"] == "gst" else []
        books._audit(con, user, "export", {"table": r["title"], "format": "xlsx", "from": a["from"], "to": a["to"]})
    clean = lambda v, t: None if v is None or v == "" else datetime.date.fromisoformat(v) if t == "date" else v.lstrip("#=") if isinstance(v, str) else v  # noqa: E731
    rows = [[clean(v, t) for v, (_, t) in zip(row, r["cols"])] for row in r["rows"]]
    head = [[f"{r['title']}, {r['period']}"], [t or "Account" for t, _ in r["cols"]]]
    name = re.sub(r"[^a-z0-9]+", "-", r["title"].lower()).strip("-")
    return f"{name}-{a['to']}.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", sheets.write_xlsx([(r["title"][:31], head + rows)] + [
        (t, [body[0]] + [[clean(v, "date" if "ate" == h[-3:] and h != "Rate" else "") for v, h in zip(row, body[0])] for row in body[1:]]) for t, body in more])
