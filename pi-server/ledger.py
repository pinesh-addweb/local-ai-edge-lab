"""The double-entry side of the books: every saved entry becomes debits and credits that are always equal, and all reports
(profit and loss, balance sheet, trial balance, ledgers, GST, overdue) are read from them. Standard library only.

People never see or enter debits and credits: they enter sales, purchases, payments, expenses and transfers (books.py).
Nothing here is stored. The postings are worked out from the entries, so they can't drift away from them.

Stock is kept at its moving average cost: a purchase changes the average, a sale takes goods out at the average of that day.
Cancelled entries and their reverse entries are left out of both sides.
"""
import datetime, math, os, re, threading

import banks

LIVE = "COALESCE(t.cancelled, 0) = 0 AND t.cancels IS NULL"
GROUPS = {  # group of an own account → (heading in the balance sheet or profit and loss, does it grow with debits)
    "asset": ("Things you own", True), "loan": ("Loans", False), "income": ("Other income", False), "expense": ("Expenses", True)}
BUILT_IN = {"cash": "Cash", "bank": "Bank", "owner": "Owner's money"}


def r2(x, _floor=math.floor):
    """Rounded to paise the way people do it: 1.005 → 1.01 (round() gives 1.0, because 1.005 is stored as 1.00499…)."""
    x = float(x)
    if x >= 0:
        return _floor(x * 100 + 0.500001) / 100
    n = _floor(-x * 100 + 0.500001) / 100
    return -n if n else n


def times(a, b):
    return r2(float(a) * float(b))


def percent(amount, rate):
    return r2(float(amount) * float(rate) / 100)


# ── stock at moving average cost ─────────────────────────────────────────────────────────────────────────────
def stock_moves(con, to="9999", item=None):
    """Every movement of goods up to a date, oldest first → ([{date, item, table, id, qty, worth, paid, opening}], {item: [qty, worth]}).
    worth: how much the stock account changes. paid: quantity × rate, for goods that came with a price. They differ when
    goods were sold before they were bought, or go back at another price than the average: that difference is cost of goods sold."""
    ev, only, args = [], "" if item is None else " AND item_id = ?", (to,) if item is None else (to, item)
    for i, d, item, qty, rate, kind in con.execute(f"SELECT id, date, item_id, qty, rate, kind FROM adjustments WHERE date <= ?{only}", args):
        ev.append((d, 0 if kind == "opening" else 5, i, "adjustments", item, qty, rate))
    for i, d, item, qty, rate in con.execute(f"SELECT id, date, item_id, qty, rate FROM purchases t WHERE {LIVE} AND date <= ?{only}", args):
        ev.append((d, 1 if qty > 0 else 4, i, "purchases", item, qty, rate))
    for i, d, item, qty in con.execute(f"SELECT id, date, item_id, qty FROM sales t WHERE {LIVE} AND date <= ?{only}", args):
        ev.append((d, 3 if qty > 0 else 2, i, "sales", item, -qty, None))
    ev.sort(key=lambda e: e[:3])
    last = {r[0]: r[1] or 0 for r in con.execute("SELECT id, buy_price FROM items")}  # the cost to use before anything was bought
    have, out = {}, []
    for d, order, i, table, item, qty, rate in ev:
        h = have.setdefault(item, [0.0, 0.0])
        avg = h[1] / h[0] if h[0] > 1e-9 else last.get(item, 0)
        left = round(h[0] + qty, 6)
        comes_with_price = qty > 0 and rate is not None
        if abs(left) < 1e-9:
            worth = -h[1]  # nothing left: none of the worth may be left either
        elif comes_with_price and h[0] < 0:
            worth = times(left, rate) - h[1]  # sold before it was bought: now the real cost is known
        else:
            worth = times(qty, rate if comes_with_price else avg)
        worth = r2(worth)
        if comes_with_price and rate:
            last[item] = rate
        have[item] = [left, r2(h[1] + worth)]
        out.append({"date": d, "item": item, "table": table, "id": i, "qty": qty, "worth": worth, "opening": order == 0,
                    "paid": times(qty, rate) if rate is not None else worth})
    return out, have


# ── every entry as debits and credits ────────────────────────────────────────────────────────────────────────
_kept, _one = {}, threading.Lock()  # the lines of the books as they are now; one copy, replaced when anything changes


def _version(con):
    """Changes with every saved change: each one writes a line in the activity log. The file itself counts too (a restored backup)."""
    path = con.execute("PRAGMA database_list").fetchone()[2]
    return (path, os.stat(path).st_ino if path else 0) + tuple(
        con.execute(f"SELECT COALESCE(MAX(id), 0) FROM {t}").fetchone()[0]
        for t in ("audit", "sales", "purchases", "payments", "expenses", "transfers", "adjustments", "items", "parties", "own_accounts"))


_known, _known_lock = {}, threading.Lock()


def keep(con, name, work):
    """work(con), kept until the books change. For lists that several screens need. Read the result, never change it."""
    if con.in_transaction or not con.execute("PRAGMA database_list").fetchone()[2]:
        return work(con)
    with _known_lock:
        con.execute("BEGIN")
        try:
            at = _version(con)
            if _known.get(name, (None,))[0] != at:
                _known[name] = at, work(con)
            return _known[name][1]
        finally:
            con.rollback()


def _all(con):
    """(every posting, what is in stock) of the whole books. Worked out once, then kept until something changes."""
    if con.in_transaction or not con.execute("PRAGMA database_list").fetchone()[2]:
        return _work_out(con)  # in the middle of a change: nothing to keep
    with _one:  # two people opening a report together: worked out once
        con.execute("BEGIN")  # the version and the entries are read from the same moment
        try:
            at = _version(con)
            if _kept.get("at") != at:
                _kept.clear()
                _kept.update(at=at, lines=_work_out(con))
            return _kept["lines"]
        finally:
            con.rollback()


def postings(con, to="9999"):
    """Every entry up to a day as debits and credits (see _work_out). Read it, never change it."""
    lines = _all(con)[0]
    return lines if to == "9999" else [p for p in lines if p[0] <= to]


_worth = {"file": None, "at": None, "was": {}, "have": {}}  # what each item was worth, and the entries that was worked out from


def _by_item(con):
    """Item id → everything its worth depends on, as text. The same text means the same worth."""
    out = {r[0]: [repr(r[1])] for r in con.execute("SELECT id, buy_price FROM items")}
    for sql in ("SELECT item_id, GROUP_CONCAT(id || ' ' || date || ' ' || qty || ' ' || COALESCE(rate, '') || ' ' || COALESCE(kind, ''), ';') FROM adjustments GROUP BY item_id",
                f"SELECT item_id, GROUP_CONCAT(id || ' ' || date || ' ' || qty || ' ' || COALESCE(rate, ''), ';') FROM purchases t WHERE {LIVE} GROUP BY item_id",
                f"SELECT item_id, GROUP_CONCAT(id || ' ' || date || ' ' || qty, ';') FROM sales t WHERE {LIVE} GROUP BY item_id"):
        for k, text in out.items():
            text.append("")
        for item, text in con.execute(sql):
            out.setdefault(item, [""])
            out[item][-1] = text
    return {k: "|".join(v) for k, v in out.items()}


def in_stock(con):
    """Item id → [quantity, worth] now. After a sale only the items in it are worked out again, not the whole shop."""
    path = con.execute("PRAGMA database_list").fetchone()[2]
    if con.in_transaction or not path:
        return stock_moves(con)[1]
    with _one:
        con.execute("BEGIN")  # the version and the entries are read from the same moment
        try:
            at = _version(con)
            if _kept.get("at") == at:
                return _kept["lines"][1]
            if _worth["at"] == at:
                return _worth["have"]
            file, now = (path, os.stat(path).st_ino), _by_item(con)
            was, have = (_worth["was"], dict(_worth["have"])) if _worth["file"] == file else ({}, {})
            changed = [i for i in now.keys() | was.keys() if now.get(i) != was.get(i)]
            if len(changed) > 50:
                have = stock_moves(con)[1]
            else:
                for i in changed:
                    have.pop(i, None)
                    have.update(stock_moves(con, item=i)[1])
            _worth.update(file=file, at=at, was=now, have=have)
            return have
        finally:
            con.rollback()


def _work_out(con, to="9999"):
    """→ [(date, table, entry id, account key, amount)], amount + = debit, − = credit; every entry adds up to 0.
    Account keys: "cash", "bank" (the first account), ("bank", id), "owner", "stock", "sales", "cost", "stock_gap", "gst_out", "gst_in", ("party", id),
    ("expense", name), ("own", id)."""
    out = []
    add = lambda d, t, i, *lines: out.extend((d, t, i, acc, r2(x)) for acc, x in lines if abs(x) >= 0.005)  # noqa: E731
    moves, have = stock_moves(con, to)
    cost = {(m["table"], m["id"]): m for m in moves}
    for m in moves:
        if m["opening"]:
            add(m["date"], "adjustments", m["id"], ("stock", m["worth"]), ("owner", -m["paid"]), ("cost", m["paid"] - m["worth"]))
        elif m["table"] == "adjustments":
            add(m["date"], "adjustments", m["id"], ("stock", m["worth"]), ("stock_gap", -m["worth"]))
    for pid, opening in con.execute("SELECT id, opening FROM parties WHERE opening != 0"):
        add("0000-00-00", "opening", pid, (("party", pid), opening), ("owner", -opening))
    at = lambda how, bank: ("bank", bank) if how == "bank" and bank else how  # noqa: E731
    for i, d, party, amount, gst, total, paid, bank in con.execute(
            f"SELECT id, date, party_id, amount, gst, total, paid, bank FROM sales t WHERE {LIVE} AND date <= ?", (to,)):
        m = cost[("sales", i)]
        add(d, "sales", i, (("party", party) if paid == "credit" else at(paid, bank), total), ("sales", -amount), ("gst_out", -gst),
            ("cost", -m["worth"]), ("stock", m["worth"]))
    for i, d, party, amount, gst, total, paid, bank in con.execute(
            f"SELECT id, date, party_id, amount, gst, total, paid, bank FROM purchases t WHERE {LIVE} AND date <= ?", (to,)):
        m = cost[("purchases", i)]
        add(d, "purchases", i, (("party", party) if paid == "credit" else at(paid, bank), -total), ("gst_in", gst), ("stock", m["worth"]),
            ("cost", amount - m["worth"]))
    for i, d, party, direction, amount, mode, bank in con.execute(
            f"SELECT id, date, party_id, direction, amount, mode, bank FROM payments t WHERE {LIVE} AND date <= ?", (to,)):
        sign = 1 if direction == "received" else -1
        add(d, "payments", i, (at(mode, bank), sign * amount), (("party", party), -sign * amount))
    for i, d, cat, amount, mode, bank in con.execute(f"SELECT id, date, category, amount, mode, bank FROM expenses t WHERE {LIVE} AND date <= ?", (to,)):
        add(d, "expenses", i, (("expense", cat.strip().lower()), amount), (at(mode, bank), -amount))
    own = {r[1].lower(): r[0] for r in con.execute("SELECT id, name FROM own_accounts")}
    key = lambda n: n if n in BUILT_IN else ("bank", int(n[5:])) if re.fullmatch(r"bank:\d+", n) else ("own", own[n.lower()])  # noqa: E731
    for i, d, src, dst, amount in con.execute(f"SELECT id, date, src, dst, amount FROM transfers t WHERE {LIVE} AND date <= ?", (to,)):
        add(d, "transfers", i, (key(dst), amount), (key(src), -amount))
    return out, have


def totals(posted, frm="", to="9999"):
    """Account → its total (+ debit) for the entries of a period."""
    out = {}
    for d, _, _, acc, x in posted:
        if frm <= d <= to:
            out[acc] = out.get(acc, 0) + x
    return {k: r2(v) for k, v in out.items()}


def names(con):
    """Account key → the name people read."""
    out = {"cash": "Cash", "bank": "Bank", "owner": "Owner's money", "stock": "Stock", "sales": "Sales", "cost": "Cost of goods sold",
           "stock_gap": "Stock corrections", "gst_out": "GST collected", "gst_in": "GST paid"}
    out.update({("bank", i) if i else "bank": n for i, n in banks.names(con)})
    out.update({("party", r[0]): r[1] for r in con.execute("SELECT id, name FROM parties")})
    out.update({("own", r[0]): r[1] for r in con.execute("SELECT id, name FROM own_accounts")})
    return out


def label(acc, known):
    return known.get(acc) or (acc[1].capitalize() if isinstance(acc, tuple) else acc)


# ── reports: each one → {"title", "cols", "rows", "notes"}; a row is a list, the last number columns are amounts ─────
def profit(con, frm, to, posted=None):
    """Numbers of the profit and loss of a period."""
    t = totals(posted if posted is not None else postings(con, to), frm, to)
    group = dict(con.execute("SELECT id, grp FROM own_accounts").fetchall())
    own = lambda g: {k: v for k, v in t.items() if isinstance(k, tuple) and k[0] == "own" and group.get(k[1]) == g}  # noqa: E731
    exp = {k: v for k, v in t.items() if isinstance(k, tuple) and k[0] == "expense"}
    exp.update(own("expense"))
    out = {"sales": r2(-t.get("sales", 0)), "cost": t.get("cost", 0), "stock_gap": t.get("stock_gap", 0), "expenses": exp, "income": own("income")}
    out["gross"] = r2(out["sales"] - out["cost"])
    out["net"] = r2(out["gross"] - out["stock_gap"] - sum(exp.values()) - sum(out["income"].values()))
    return out


def balance_sheet(con, to):
    """What you own and what you owe on a day. Both sides are always equal; "off" says by how much if they ever are not."""
    posted, known = postings(con, to), names(con)
    t = totals(posted, "", to)
    group = dict(con.execute("SELECT id, grp FROM own_accounts").fetchall())
    people = {k: v for k, v in t.items() if isinstance(k, tuple) and k[0] == "party"}
    get, give = r2(sum(v for v in people.values() if v > 0)), r2(-sum(v for v in people.values() if v < 0))
    gst = r2(-(t.get("gst_out", 0) + t.get("gst_in", 0)))
    net = profit(con, "", to, posted)["net"]
    own = [["Cash", t.get("cash", 0)], *([n, t.get(("bank", i) if i else "bank", 0)] for i, n in banks.names(con)), ["Stock", t.get("stock", 0)], ["Customers owe you", get]]
    owe = [["You owe suppliers", give]]
    for k, v in t.items():
        if isinstance(k, tuple) and k[0] == "own" and group.get(k[1]) in ("asset", "loan") and abs(v) >= 0.005:
            (own if group[k[1]] == "asset" else owe).append([known[k], v if group[k[1]] == "asset" else -v])
    (owe if gst >= 0 else own).append(["GST to pay" if gst >= 0 else "GST credit", abs(gst)])
    owe += [["Owner's money", r2(-t.get("owner", 0))], ["Profit so far" if net >= 0 else "Loss so far", net]]
    keep = lambda rows: [r for r in rows if abs(r[1]) >= 0.005]  # noqa: E731
    own, owe = keep(own), keep(owe)
    a, b = r2(sum(r[1] for r in own)), r2(sum(r[1] for r in owe))
    return {"own": own, "owe": owe, "own_total": a, "owe_total": b, "off": r2(a - b)}


def trial_balance(con, to):
    known = names(con)
    t = totals(postings(con, to), "", to)
    order = {"cash": 0, "bank": 1, "stock": 2, "party": 3, "gst_in": 4, "own": 5, "gst_out": 6, "owner": 7, "sales": 8, "cost": 9, "stock_gap": 10, "expense": 11}
    rows = sorted(((label(k, known), v, order[k[0] if isinstance(k, tuple) else k]) for k, v in t.items() if abs(v) >= 0.005),
                  key=lambda r: (r[2], r[0].lower()))
    return [[n, v if v > 0 else None, -v if v < 0 else None] for n, v, _ in rows]


WHAT = {"sales": "Sale", "purchases": "Purchase", "payments": "Payment", "expenses": "Expense", "transfers": "Transfer",
        "adjustments": "Stock", "opening": "Opening balance"}


def ledger(con, acc, frm, to):
    """One account: (opening balance, [[date, what, the other side, in (debit), out (credit), balance]], closing balance)."""
    known, posted = names(con), postings(con, to)
    by = {(d, t, i): [] for d, t, i, k, x in posted if k == acc}
    for d, t, i, k, x in posted:
        if (d, t, i) in by:
            by[(d, t, i)].append((k, x))
    who = {(t, r[0]): known[("party", r[1])] for t in ("sales", "purchases", "payments") for r in con.execute(f"SELECT id, party_id FROM {t}")}
    start, rows = 0.0, []
    for (d, t, i), lines in sorted(by.items(), key=lambda e: (e[0][0], list(WHAT).index(e[0][1]), e[0][2])):
        x = r2(sum(v for k, v in lines if k == acc))
        if abs(x) < 0.005:
            continue
        if d < frm or t == "opening":
            start = r2(start + x)
            continue
        other = [label(k, known) for k, v in lines if k != acc and (v > 0) != (x > 0) and k not in ("stock", "cost")]
        name = who.get((t, i))
        rows.append([d, f"{WHAT[t]} #{i}", name if name and label(acc, known) != name else ", ".join(other[:1]), x if x > 0 else None, -x if x < 0 else None])
    bal = start
    for r in rows:
        bal = r2(bal + (r[3] or 0) - (r[4] or 0))
        r.append(bal)
    return start, rows, bal


def item_ledger(con, item_id, frm, to):
    """Goods in and out of one item, with what is left."""
    moves, _ = stock_moves(con, to, item_id)
    start, rows = 0.0, []
    for m in moves:
        if m["date"] < frm:
            start += m["qty"]
            continue
        what = "Opening stock / count" if m["table"] == "adjustments" else f"{WHAT[m['table']]} #{m['id']}"
        rows.append([m["date"], what, m["qty"] if m["qty"] > 0 else None, -m["qty"] if m["qty"] < 0 else None])
    left = start
    for r in rows:
        left = round(left + (r[2] or 0) - (r[3] or 0), 6)
        r.append(left)
    return round(start, 6), rows, left


def overdue(con, to):
    """Who owes you and since when: money received settles the oldest sale first. → [[name, 0-30, 31-60, 61-90, over 90, total]]"""
    day, out = datetime.date.fromisoformat(to), []
    credit, got = {}, {}
    for pid, opening in con.execute("SELECT id, opening FROM parties WHERE opening != 0"):
        if opening > 0:
            first = con.execute("SELECT date(created, 'unixepoch') FROM parties WHERE id = ?", (pid,)).fetchone()[0] or to
            credit.setdefault(pid, []).append((min(first, to), opening))
        else:
            got[pid] = got.get(pid, 0) - opening
    for pid, d, x in con.execute(f"SELECT party_id, date, total FROM sales t WHERE {LIVE} AND paid = 'credit' AND date <= ?", (to,)):
        if x >= 0:
            credit.setdefault(pid, []).append((d, x))
        else:
            got[pid] = got.get(pid, 0) - x
    for pid, x in con.execute(f"SELECT party_id, SUM(CASE direction WHEN 'received' THEN amount ELSE -amount END) FROM payments t WHERE {LIVE} "
                              "AND date <= ? GROUP BY party_id", (to,)):
        got[pid] = got.get(pid, 0) + x
    for pid, x in con.execute(f"SELECT party_id, SUM(total) FROM purchases t WHERE {LIVE} AND paid = 'credit' AND date <= ? GROUP BY party_id", (to,)):
        got[pid] = got.get(pid, 0) + x
    known = dict(con.execute("SELECT id, name FROM parties").fetchall())
    for pid, bills in credit.items():
        left, ages = got.get(pid, 0), [0.0] * 4
        if left < 0:  # you paid them more than you bought: they owe that too, as of today
            ages[0], left = -left, 0
        for d, x in sorted(bills):
            used = min(left, x)
            left -= used
            n = (day - datetime.date.fromisoformat(d)).days
            ages[0 if n <= 30 else 1 if n <= 60 else 2 if n <= 90 else 3] += x - used
        total = r2(sum(ages) - left)
        if total >= 0.005:
            out.append([known[pid]] + [r2(a) for a in ages] + [total])
    return sorted(out, key=lambda r: (-r[4], -r[3], -r[2], -r[5]))


def gst(con, frm, to, shop_state=""):
    """GST by rate: ({"sales": [[rate, taxable, cgst, sgst, igst]], "purchases": […]}, collected, paid). A customer or
    supplier of another state (by GSTIN, else by address) means IGST; otherwise the tax is half CGST, half SGST."""
    out, sums = {}, {}
    for t in ("sales", "purchases"):
        rows = {}
        for rate, amount, tax, state in con.execute(f"SELECT t.gst_rate, t.amount, t.gst, COALESCE(NULLIF(substr(p.gstin, 1, 2), ''), p.state, '') FROM {t} t JOIN parties p ON p.id = t.party_id "
                                                    f"WHERE {LIVE} AND t.date BETWEEN ? AND ?", (frm, to)):
            r = rows.setdefault(rate or 0, [0.0, 0.0, 0.0, 0.0])
            away = bool(shop_state and state and state != shop_state)
            r[0] += amount
            r[3 if away else 1] += tax
        for r in rows.values():  # halved once, on the sum: or the two halves drift apart by the rounding of every entry
            here = r2(r[1])
            r[1], r[2] = r2(here / 2), r2(here - r2(here / 2))
        out[t] = [[k] + [r2(x) for x in v] for k, v in sorted(rows.items()) if any(abs(x) >= 0.005 for x in v)]
        sums[t] = r2(sum(sum(r[2:]) for r in out[t]))
    return out, sums["sales"], sums["purchases"]


B2C_LARGE = 100000  # a bill to someone without a GSTIN in another state, above this, is listed one by one (since August 2024)


def gst_return(con, frm, to, shop_state, states, number):
    """The sales as the GSTR-1 return asks for them, for the accountant: [(sheet name, [title row, rows …])].
    states: code → name; number: the bill number of a sale row."""
    place = lambda code: f"{code}-{states[code]}" if code in states else ""  # noqa: E731
    rows = con.execute(f"SELECT t.*, p.name who, p.gstin, COALESCE(NULLIF(substr(p.gstin, 1, 2), ''), p.state, '') st, i.name item, i.hsn, i.unit "
                       f"FROM sales t JOIN parties p ON p.id = t.party_id JOIN items i ON i.id = t.item_id WHERE {LIVE} AND t.date BETWEEN ? AND ? "
                       "ORDER BY t.date, t.id", (frm, to)).fetchall()
    first = {r["id"]: r for r in con.execute("SELECT * FROM sales WHERE id IN (SELECT against FROM sales)")}
    value, split, small, free, hsn = {}, {}, {}, {}, {}
    for r in rows:
        value[r["bill"]] = r2(value.get(r["bill"], 0) + r["total"])
    for r in rows:
        there, rate = r["st"] or shop_state, r["gst_rate"] or 0
        away = bool(shop_state and there and there != shop_state)
        h = hsn.setdefault((r["hsn"] or "", r["item"], r["unit"], rate), [0, 0, 0, 0, 0, 0])
        half = r2(r["gst"] / 2)
        for n, x in enumerate((r["qty"], r["total"], r["amount"], r["gst"] if away else 0, 0 if away else half, 0 if away else r2(r["gst"] - half))):
            h[n] = round(h[n] + x, 6)
        if not r["gst"]:
            f = free.setdefault(("Other state" if away else "Same state", "with GSTIN" if r["gstin"] else "without GSTIN"), [0])
            f[0] = r2(f[0] + r["amount"])
        elif r["gstin"] or away and abs(value[r["bill"]]) > B2C_LARGE:
            split.setdefault((r["bill"], rate), [r, 0, 0])
            split[r["bill"], rate][1:] = [r2(a + b) for a, b in zip(split[r["bill"], rate][1:], (r["amount"], r["gst"]))]
        else:
            s = small.setdefault((there, rate), [0, 0])
            s[:] = [r2(s[0] + r["amount"]), r2(s[1] + r["gst"])]
    b2b, large, notes = [], [], []
    for (bill, rate), (r, amount, tax) in split.items():
        there = r["st"] or shop_state
        if r["is_return"]:
            f = first.get(r["against"])
            notes.append([r["gstin"], r["who"], number(r), r["date"], number(f) if f else "", f["date"] if f else "", place(there), abs(value[bill]), rate, abs(amount), abs(tax)])
        elif r["gstin"]:
            b2b.append([r["gstin"], r["who"], number(r), r["date"], value[bill], place(there), "N", "Regular", rate, amount, tax])
        else:
            large.append([number(r), r["date"], value[bill], place(there), rate, amount, tax])
    docs = {}
    for r in con.execute("SELECT * FROM sales t WHERE cancels IS NULL AND inv IS NOT NULL AND date BETWEEN ? AND ?", (frm, to)):
        docs[number(r)] = docs.get(number(r), False) or not r["cancelled"]
    given = sorted(docs, key=lambda n: (n.split("/")[0], int(n.split("/")[-1])))
    out = [
        ("B2B", ["GSTIN of customer", "Name", "Bill number", "Date", "Bill value", "Place of supply", "Reverse charge", "Type", "Rate", "Taxable value", "GST"], b2b),
        ("B2C large", ["Bill number", "Date", "Bill value", "Place of supply", "Rate", "Taxable value", "GST"], large),
        ("B2C others", ["Place of supply", "Rate", "Taxable value", "GST"], [[place(k), rate] + v for (k, rate), v in sorted(small.items())]),
        ("Credit notes", ["GSTIN of customer", "Name", "Note number", "Date", "Against bill", "Bill date", "Place of supply", "Note value", "Rate", "Taxable value", "GST"], notes),
        ("No GST", ["Where", "Customer", "Value"], [list(k) + v for k, v in sorted(free.items())]),
        ("HSN", ["HSN", "Item", "Unit", "Rate", "Quantity", "Total value", "Taxable value", "IGST", "CGST", "SGST"],
         [[k[0], k[1], k[2], k[3]] + [r2(x) if n else x for n, x in enumerate(v)] for k, v in sorted(hsn.items())]),
        ("Bills given", ["From number", "To number", "Total", "Cancelled"], [])]
    for y in dict.fromkeys(n.split("/")[0] for n in given):  # one line for each year's own numbers
        own = [n for n in given if n.split("/")[0] == y]
        out[-1][2].append([own[0], own[-1], len(own), sum(not docs[n] for n in own)])
    return [(t, [h] + body) for t, h, body in out]
