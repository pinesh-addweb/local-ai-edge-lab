"""Books: simple shop accounts (Tally-style, plain words), roles and permissions. Standard library only (SQLite).

Who can do what:
- superadmin = the owner account (the first one created): everything, including roles, users and new columns
- other accounts get a role ("accountant", "sales staff", "store keeper" or one the superadmin makes);
  a role is a list of permissions (PERMS). No role = no access to the books.
- the superadmin creates users: a username and a temporary password, replaced by their own at the first login

How an entry happens: a sentence ("sold 5 bags rice to Ramesh at 1200 cash") → an action (quick rules, else
the model with PARSE_PROMPT) → check() → a plain-words card → the person presses "Do it" → do().
The model never writes SQL and never computes money: totals, GST, stock and balances are computed here.
Mistakes are corrected by cancelling (a reverse entry) or changing (a reverse entry + the corrected one): entries are
never erased. Items and people can be deleted only while no entry uses them. Every change goes in the audit log.
The same check() guards every way in: forms, sentences, the main chat and file import (books_io.py).
"""
import datetime, difflib, functools, json, math, os, re, sqlite3, threading, time, urllib.parse

import accounts, asks, banks, dialects, gujarati, sides, ledger, lots, places, quotes, whatsapp
from calc import fmt
from ledger import percent, r2, times

PERMS = {  # permission → plain words (shown when the superadmin makes or reads a role)
    "items.view": "see items and stock", "items.edit": "add, change and delete items",
    "purchase.add": "enter purchases", "purchase.view": "see purchases", "purchase.edit": "change and cancel purchases",
    "sale.add": "enter sales", "sale.view": "see sales", "sale.edit": "change and cancel sales",
    "payment.add": "enter money received or paid", "payment.view": "see payments",
    "payment.edit": "change and cancel payments",
    "expense.add": "enter expenses", "expense.view": "see expenses",
    "expense.edit": "change and cancel expenses",
    "transfer.add": "enter transfers (cash and bank, owner's money, loans, things you own)", "transfer.view": "see transfers",
    "transfer.edit": "change and cancel transfers",
    "reports.view": "see reports (profit, balance sheet, GST, day book, balances)",
    "parties.view": "see customers and suppliers", "parties.edit": "add, change and delete customers and suppliers",
    "data.export": "export to Excel or CSV (only what they may see)",
    "data.import": "import from Excel or CSV (only what they may enter)",
}
DEFAULT_ROLES = {
    "accountant": sorted(p for p in PERMS if not p.startswith("data.")),  # files in and out: only if the owner says so
    "sales staff": ["sale.add", "sale.view", "items.view", "parties.view", "payment.add"],
    "store keeper": ["purchase.add", "purchase.view", "items.view", "items.edit", "parties.view"],
}
ACTIONS = ["purchase", "sale", "add_item", "payment", "expense", "stock", "report", "create_role", "grant", "revoke",
           "invite_user", "set_role", "add_column", "cancel", "set_field", "edit", "edit_item", "add_party", "edit_party",
           "delete", "export", "set_perms", "reset_password", "bill", "transfer", "lock_books", "shop_details", "export_report",
           "add_place", "edit_place", "delete_place", "move_stock", "count_stock",
           "add_bank", "edit_bank", "delete_bank", "quote", "edit_quote", "close_quote", "quote_sale", "throw_out"]
ADMIN_ACTIONS = {"create_role", "grant", "revoke", "invite_user", "set_role", "add_column", "set_perms", "reset_password",
                 "lock_books", "shop_details"}
NEEDS = {"purchase": "purchase.add", "sale": "sale.add", "add_item": "items.edit", "payment": "payment.add",
         "expense": "expense.add", "stock": "items.view", "report": "reports.view",
         "edit_item": "items.edit", "add_party": "parties.edit", "edit_party": "parties.edit", "export": "data.export",
         "transfer": "transfer.add", "bill": "sale.add", "export_report": "data.export",
         "add_place": "items.edit", "edit_place": "items.edit", "delete_place": "items.edit", "move_stock": "items.edit", "count_stock": "items.edit", "throw_out": "items.edit",
         "add_bank": "transfer.edit", "edit_bank": "transfer.edit", "delete_bank": "transfer.edit",
         "quote": "sale.add", "edit_quote": "sale.add", "close_quote": "sale.add", "quote_sale": "sale.add"}
BY_TABLE = ("cancel", "set_field", "edit", "delete")  # these need the .edit permission of their list
READ_ONLY = {"stock", "report", "export", "export_report"}
ENTRY_TABLES = ("sales", "purchases", "payments", "expenses", "transfers")
ENTRY_FIELDS = {"sales": ("party", "item", "qty", "rate", "gst", "paid", "date", "note"),
                "payments": ("party", "amount", "direction", "mode", "date", "note"),
                "expenses": ("category", "amount", "mode", "date", "note"),
                "transfers": ("src", "dst", "amount", "date", "note")}
ENTRY_FIELDS["purchases"] = ENTRY_FIELDS["sales"] = ENTRY_FIELDS["sales"] + ("place", "batch", "expiry")
for _t in ("sales", "purchases", "payments", "expenses"):
    ENTRY_FIELDS[_t] += ("bank",)  # which bank account, when there are several
ENTRY_FIELDS["sales"] += ("disc",)  # a discount in %, on sales only: for a purchase the lower rate is entered
ITEM_FIELDS = {"new_name": "Name", "unit": "Unit", "buy_price": "Buying price", "sell_price": "Selling price", "gst": "GST %",
               "stock": "Stock", "low_alert": "Warn at", "hsn": "HSN code", "barcode": "Barcode"}
TABLES = {"items": "Items (stock)", "purchases": "Purchases", "sales": "Sales", "parties": "Customers and suppliers",
          "payments": "Payments", "expenses": "Expenses", "transfers": "Transfers"}
EDIT_PERM = {"items": "items.edit", "purchases": "purchase.edit", "sales": "sale.edit", "parties": "parties.edit",
             "payments": "payment.edit", "expenses": "expense.edit", "transfers": "transfer.edit"}
REPORTS = ["today", "daybook", "sales", "purchases", "profit", "gst", "balances", "low_stock", "expenses",
           "balance_sheet", "trial_balance", "ledger", "overdue", "money"]
ACCOUNT_REPORTS = ("profit", "balance_sheet", "trial_balance", "ledger", "overdue", "gst")  # these come as tables
STATES = {"01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand", "06": "Haryana", "07": "Delhi",
          "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim", "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur",
          "15": "Mizoram", "16": "Tripura", "17": "Meghalaya", "18": "Assam", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh",
          "23": "Madhya Pradesh", "24": "Gujarat", "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra", "29": "Karnataka", "30": "Goa",
          "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry", "35": "Andaman and Nicobar Islands", "36": "Telangana",
          "37": "Andhra Pradesh", "38": "Ladakh", "97": "Other Territory"}  # GST state codes: the first two digits of a GSTIN
UPI = re.compile(r"^[A-Za-z0-9._-]{2,100}@[A-Za-z][A-Za-z0-9]{1,63}$")
GSTIN = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
COLUMN = re.compile(r"^[a-z][a-z0-9_]{0,30}$")
_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, unit TEXT DEFAULT 'pcs',
  buy_price REAL DEFAULT 0, sell_price REAL DEFAULT 0, gst REAL DEFAULT 0, stock REAL DEFAULT 0, low_alert REAL DEFAULT 0,
  created INTEGER);
CREATE TABLE IF NOT EXISTS parties (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, phone TEXT DEFAULT '',
  created INTEGER);
CREATE TABLE IF NOT EXISTS purchases (id INTEGER PRIMARY KEY, date TEXT, party_id INTEGER, item_id INTEGER, qty REAL,
  rate REAL, amount REAL, gst_rate REAL, gst REAL, total REAL, paid TEXT, note TEXT DEFAULT '', by_user TEXT,
  created INTEGER, cancels INTEGER, cancelled INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS sales (id INTEGER PRIMARY KEY, date TEXT, party_id INTEGER, item_id INTEGER, qty REAL,
  rate REAL, amount REAL, gst_rate REAL, gst REAL, total REAL, paid TEXT, note TEXT DEFAULT '', by_user TEXT,
  created INTEGER, cancels INTEGER, cancelled INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS payments (id INTEGER PRIMARY KEY, date TEXT, party_id INTEGER, direction TEXT, amount REAL,
  mode TEXT, note TEXT DEFAULT '', by_user TEXT, created INTEGER, cancels INTEGER, cancelled INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS expenses (id INTEGER PRIMARY KEY, date TEXT, category TEXT, amount REAL, mode TEXT,
  note TEXT DEFAULT '', by_user TEXT, created INTEGER, cancels INTEGER, cancelled INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS roles (name TEXT PRIMARY KEY COLLATE NOCASE, perms TEXT, created_by TEXT, created INTEGER);
CREATE TABLE IF NOT EXISTS user_roles (username TEXT PRIMARY KEY, role TEXT);
CREATE TABLE IF NOT EXISTS custom_columns (tbl TEXT, col TEXT, type TEXT, created_by TEXT, created INTEGER,
  PRIMARY KEY (tbl, col));
CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, t INTEGER, user TEXT, action TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS transfers (id INTEGER PRIMARY KEY, date TEXT, src TEXT, dst TEXT, amount REAL,
  note TEXT DEFAULT '', by_user TEXT, created INTEGER, cancels INTEGER, cancelled INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS own_accounts (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, grp TEXT, created INTEGER);
CREATE TABLE IF NOT EXISTS adjustments (id INTEGER PRIMARY KEY, date TEXT, item_id INTEGER, qty REAL, rate REAL, kind TEXT,
  by_user TEXT, created INTEGER);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE INDEX IF NOT EXISTS transfers_date ON transfers(date);
CREATE INDEX IF NOT EXISTS sales_date ON sales(date);
CREATE INDEX IF NOT EXISTS purchases_date ON purchases(date);
CREATE INDEX IF NOT EXISTS payments_date ON payments(date);
CREATE INDEX IF NOT EXISTS expenses_date ON expenses(date);
"""


def db_path():
    return os.path.join(accounts.data_dir(), "books.db")


_ready, _making = set(), threading.Lock()


def db():
    """A connection (one per call: SQLite is fast to open). Tables and default roles are made on first use."""
    path = db_path()
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    if path not in _ready:
        with _making:
            if path not in _ready:
                _make(path)
                _ready.add(path)
    con = sqlite3.connect(path, timeout=10)
    con.row_factory = sqlite3.Row
    return con


def _make(path):
    con = sqlite3.connect(path, timeout=10)
    con.row_factory = sqlite3.Row
    os.chmod(path, 0o600)
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    for name, perms in DEFAULT_ROLES.items():
        con.execute("INSERT OR IGNORE INTO roles VALUES (?, ?, 'system', ?)", (name, json.dumps(perms), int(time.time())))
    con.commit()
    version = con.execute("PRAGMA user_version").fetchone()[0]
    if version < 2:  # payments and expenses got their own "change" permission
        _more_for_accountant(con, lambda have: {p[:-4] + ".edit" for p in have if p in ("payment.add", "expense.add")})
        con.execute("PRAGMA user_version = 2")
        con.commit()
    if version < 3:
        if con.execute("SELECT 1 FROM audit LIMIT 1").fetchone():  # books in use: keep a copy of how they were
            copy = path + ".before-v3"
            if not os.path.exists(copy):
                with open(os.open(copy, os.O_WRONLY | os.O_CREAT, 0o600), "w"):
                    pass
                with sqlite3.connect(copy) as to:
                    con.backup(to)
                to.close()
        _to_v3(con)
    if version < 4:
        _to_v4(con)
    if version < 5:
        _to_v5(con)
    if version < 6:
        _to_v6(con)
    if version < 7:
        _to_v7(con)
    if version < 8:
        _to_v8(con)
    con.close()


def _more_for_accountant(con, more):
    """New permissions for the built-in accountant role, as long as the owner left it as it was."""
    r = con.execute("SELECT perms FROM roles WHERE name = 'accountant' AND created_by = 'system'").fetchone()
    have = set(json.loads(r["perms"])) if r else set()
    if r:
        con.execute("UPDATE roles SET perms = ? WHERE name = 'accountant'", (json.dumps(sorted(have | set(more(have)))),))


def _to_v3(con):
    """Version 3: the double-entry ledger. Returns, bills with several items, invoice numbers, opening balances, and every
    change of a stock count as an entry of its own, so that stock = all movements added up."""
    con.execute("BEGIN IMMEDIATE")
    if con.execute("PRAGMA user_version").fetchone()[0] >= 3:
        con.rollback()
        return
    for table, col in (("sales", "is_return INTEGER DEFAULT 0"), ("sales", "bill INTEGER"), ("sales", "inv INTEGER"),
                       ("purchases", "is_return INTEGER DEFAULT 0"), ("purchases", "bill INTEGER"),
                       ("parties", "opening REAL DEFAULT 0"), ("parties", "gstin TEXT DEFAULT ''"), ("items", "hsn TEXT DEFAULT ''")):
        con.execute(f"ALTER TABLE {table} ADD COLUMN {col}")
    for t in ("sales", "purchases"):
        con.execute(f"UPDATE {t} SET bill = id")
    last = {}
    for r in con.execute("SELECT id, date FROM sales WHERE cancels IS NULL ORDER BY id").fetchall():
        fy = fin_year(r["date"])
        last[fy] = last.get(fy, 0) + 1
        con.execute("UPDATE sales SET inv = ? WHERE id = ?", (last[fy], r["id"]))
    first = con.execute("SELECT MIN(d) FROM (SELECT MIN(date) d FROM sales UNION ALL SELECT MIN(date) FROM purchases)").fetchone()[0]
    cost = {}  # the buying price an item was made with (its price now may come from a later purchase)
    for r in con.execute("SELECT detail FROM audit WHERE action = 'add_item'"):
        d = json.loads(r["detail"])
        cost[d.get("id")] = d.get("buy_price")
    for i in con.execute("SELECT * FROM items").fetchall():
        moved = con.execute("SELECT COALESCE((SELECT SUM(qty) FROM purchases WHERE item_id = :i), 0) - "
                            "COALESCE((SELECT SUM(qty) FROM sales WHERE item_id = :i), 0)", {"i": i["id"]}).fetchone()[0]
        if abs((i["stock"] or 0) - moved) > 1e-6:
            made = datetime.date.fromtimestamp(i["created"] or time.time()).isoformat()
            con.execute("INSERT INTO adjustments (date, item_id, qty, rate, kind, by_user, created) VALUES (?, ?, ?, ?, 'opening', 'system', ?)",
                        (min(first or made, made), i["id"], round(i["stock"] - moved, 6), cost.get(i["id"]) or i["buy_price"] or 0, int(time.time())))
    _more_for_accountant(con, lambda have: {"transfer.add", "transfer.view", "transfer.edit"} if "payment.edit" in have and "reports.view" in have else set())
    con.execute("PRAGMA user_version = 3")
    con.commit()


def _to_v4(con):
    """Version 4: what a full GST bill needs. Only new, empty columns."""
    con.execute("BEGIN IMMEDIATE")
    if con.execute("PRAGMA user_version").fetchone()[0] < 4:
        for table, col in (("parties", "address TEXT DEFAULT ''"), ("parties", "state TEXT DEFAULT ''"), ("sales", "disc REAL DEFAULT 0"), ("sales", "against INTEGER")):
            con.execute(f"ALTER TABLE {table} ADD COLUMN {col}")
        con.execute("PRAGMA user_version = 4")
    con.commit()


def _to_v5(con):
    """Version 5: godowns. Everything there is lies in the first place, the shop."""
    con.execute("BEGIN IMMEDIATE")
    if con.execute("PRAGMA user_version").fetchone()[0] < 5:
        con.execute("CREATE TABLE places (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE COLLATE NOCASE, created INTEGER)")
        con.execute("CREATE TABLE moves (id INTEGER PRIMARY KEY, date TEXT, item_id INTEGER, qty REAL, src INTEGER, dst INTEGER, note TEXT DEFAULT '', "
                    "by_user TEXT, created INTEGER)")
        for table in ("sales", "purchases", "adjustments"):
            con.execute(f"ALTER TABLE {table} ADD COLUMN place INTEGER DEFAULT 0")
        con.execute("PRAGMA user_version = 5")
    con.commit()


def _to_v6(con):
    """Version 6: several bank accounts. All bank money so far is in the first one."""
    con.execute("BEGIN IMMEDIATE")
    if con.execute("PRAGMA user_version").fetchone()[0] < 6:
        con.execute("CREATE TABLE banks (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE COLLATE NOCASE, created INTEGER)")
        for table in ("sales", "purchases", "payments", "expenses"):
            con.execute(f"ALTER TABLE {table} ADD COLUMN bank INTEGER DEFAULT 0")
        con.execute("PRAGMA user_version = 6")
    con.commit()


def _to_v7(con):
    """Version 7: quotations, beside the books."""
    con.execute("BEGIN IMMEDIATE")
    if con.execute("PRAGMA user_version").fetchone()[0] < 7:
        con.execute("CREATE TABLE quotes (id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT, valid TEXT, party TEXT, lines TEXT, total REAL, note TEXT DEFAULT '', "
                    "closed INTEGER DEFAULT 0, bill INTEGER, by_user TEXT, created INTEGER)")
        con.execute("PRAGMA user_version = 7")
    con.commit()


def _to_v8(con):
    """Version 8: barcodes, batch numbers and expiry dates."""
    con.execute("BEGIN IMMEDIATE")
    if con.execute("PRAGMA user_version").fetchone()[0] < 8:
        con.execute("ALTER TABLE items ADD COLUMN barcode TEXT DEFAULT ''")
        for t in ("purchases", "sales", "adjustments"):
            con.execute(f"ALTER TABLE {t} ADD COLUMN batch TEXT DEFAULT ''")
            con.execute(f"ALTER TABLE {t} ADD COLUMN expiry TEXT DEFAULT ''")
        con.execute("CREATE INDEX items_barcode ON items(barcode)")
        con.execute("PRAGMA user_version = 8")
    con.commit()


def setting(con, key, default=""):
    r = con.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return r["value"] if r else default


SHOP_FIELDS = ("name", "address", "phone", "gstin", "state", "upi", "terms")


def state_of(who):
    """The GST state code of the shop, a customer or a supplier: from the GSTIN, else from the address."""
    return (who["gstin"] or "")[:2] or who["state"] or ""


def shop(con):
    """The shop's own details, for invoices."""
    return dict({f: "" for f in SHOP_FIELDS}, **json.loads(setting(con, "shop", "{}")))


def fin_year(d):
    """The Indian financial year of a date: 2026-12-15 → 2026-27."""
    y = int(d[:4]) - (d[5:7] < "04")
    return f"{y}-{(y + 1) % 100:02d}"


def invoice_no(r):
    """The invoice number of a sale: 2026-27/0012. Goods back get a credit note number from their entry."""
    return f"CN/{r['id']}" if r["is_return"] else f"{fin_year(r['date'])}/{r['inv']:04d}" if r["inv"] else ""


def invoice(con, bill, user):
    """Everything an invoice shows, for one bill of sales (any entry number of it)."""
    if not perms_of(user) & {"sale.view", "reports.view"}:
        raise PermissionError("You don't have permission to see sales. Ask the owner.")
    r = con.execute("SELECT * FROM sales WHERE id = ?", (bill,)).fetchone()
    if not r:
        raise ValueError(f"There is no sale #{bill}.")
    rows = con.execute(f"SELECT t.*, i.name item, i.unit, i.hsn FROM sales t JOIN items i ON i.id = t.item_id WHERE t.bill = ? AND {ledger.LIVE} "
                       "ORDER BY t.id", (r["bill"],)).fetchall()
    if not rows:
        raise ValueError("This bill was cancelled.")
    r, me = rows[0], shop(con)
    party = con.execute("SELECT * FROM parties WHERE id = ?", (r["party_id"],)).fetchone()
    here, there = state_of(me), state_of(party)
    away = bool(here and there and here != there)
    s = lambda k: r2(sum(abs(x[k]) for x in rows))  # noqa: E731
    gross = r2(sum(times(abs(x["qty"]), x["rate"]) for x in rows))
    first = con.execute("SELECT * FROM sales WHERE id = ?", (r["against"],)).fetchone() if r["against"] else None
    return {"id": r["bill"], "shop": me, "against": f"{invoice_no(first)} of {day_s(first['date'])}" if first else "", "state": here, "supply": there or here, "gross": gross, "off": r2(gross - s("amount")), "back": bool(r["is_return"]), "no": invoice_no(r), "date": r["date"], "paid": r["paid"], "note": r["note"],
            "party": {k: party[k] or "" for k in ("name", "phone", "gstin", "address", "state")}, "away": away, "amount": s("amount"), "gst": s("gst"), "total": s("total"),
            "lines": [{"item": x["item"], "hsn": x["hsn"] or "", "batch": x["batch"] or "", "expiry": x["expiry"] or "", "qty": abs(x["qty"]), "unit": x["unit"], "rate": x["rate"], "disc": x["disc"] or 0, "amount": abs(x["amount"]),
                       "gst_rate": x["gst_rate"], "gst": abs(x["gst"]), "total": abs(x["total"])} for x in rows]}


def _open(con, *dates):
    """Stops an entry in a period the owner has closed."""
    closed = setting(con, "closed_to")
    if closed and any(d <= closed for d in dates):
        raise ValueError(f"The books are closed up to {day_s(closed)}. Use a later date, or ask the owner to open them.")


def money(x):
    return ("-" if (x or 0) < 0 else "") + "₹" + fmt(abs(x or 0), indian=True)


def qty_s(x):
    s = fmt(round(x or 0, 3), indian=True)
    return s.rstrip("0").rstrip(".") if "." in s else s  # 1.5 kg, not 1.50 kg


def today():
    return datetime.date.today().isoformat()


def day_s(d):
    """2026-12-15 → 15 Dec 2026, for people."""
    try:
        x = datetime.date.fromisoformat(d)
    except (TypeError, ValueError):
        return str(d)
    return f"{x.day} {x:%b %Y}"


# ── who may do what ──────────────────────────────────────────────────────────────────────────────────────────
def is_super(user):
    return bool(user and user.get("admin"))


def role_of(username):
    with db() as con:
        r = con.execute("SELECT role FROM user_roles WHERE username = ?", (username,)).fetchone()
    return r["role"] if r else None


def perms_of(user):
    """The permissions of an account: everything for the superadmin, its role's list otherwise, else nothing."""
    if not user:
        return set()
    if is_super(user):
        return set(PERMS) | {"admin"}
    role = role_of(user["name"])
    if not role:
        return set()
    with db() as con:
        r = con.execute("SELECT perms FROM roles WHERE name = ?", (role,)).fetchone()
    return set(json.loads(r["perms"])) if r else set()


def needed(action):
    """The permission an action needs."""
    a = action["action"]
    if a in ADMIN_ACTIONS:
        return "admin"
    if a == "report" and action.get("kind") in ("low_stock", "expiry"):
        return "items.view"  # whoever sees the stock sees this on Home too
    if a in ("sale", "purchase") and action.get("back"):
        return a + ".edit"  # goods back: money or a balance goes the other way, like a cancelled entry
    if a in BY_TABLE:
        return EDIT_PERM.get(action.get("table"), "admin")
    return NEEDS[a]


def allowed_actions(perms):
    """Actions a person may ask for (told to the model so it never offers others)."""
    out = [a for a in ACTIONS if a not in ADMIN_ACTIONS and a not in BY_TABLE and NEEDS[a] in perms]
    if any(p.endswith(".edit") for p in perms) or "admin" in perms:
        out += list(BY_TABLE)
    return out + (sorted(ADMIN_ACTIONS) if "admin" in perms else [])


# ── checking an action (from the quick rules, the model or a form) ────────────────────────────────────────────
def _num(v, what, positive=True):
    try:
        x = float(str(v).replace(",", "").replace("₹", "").strip())
    except (TypeError, ValueError):
        raise ValueError(f"{what}: please give a number.")
    if not math.isfinite(x):  # "nan" would pass every comparison below and spoil the stock
        raise ValueError(f"{what}: please give a number.")
    if positive and x <= 0:
        raise ValueError(f"{what} must be more than 0.")
    if abs(x) > 1e12:
        raise ValueError(f"{what} is too big.")
    return x


def _name(v, what, n=60):
    s = re.sub(r"\s+", " ", str(v or "")).strip()
    if not s:
        raise ValueError(f"Who or what is the {what}?")
    return s[:n]


def _date(v):
    if not v:
        return today()
    try:
        return datetime.date.fromisoformat(str(v)[:10]).isoformat()
    except ValueError:
        raise ValueError("Date: please write it like 2026-12-14.")


def _when_entered(v):
    """The date of an entry: not after today."""
    d = _date(v)
    if d > today():
        raise ValueError(f"{day_s(d)} is in the future. Please check the date.")
    if d < "2000-01-01":
        raise ValueError(f"{day_s(d)} is too long ago. Please check the date.")
    return d


def _gstin(v):
    g = re.sub(r"\s", "", str(v or "")).upper()
    if g and not GSTIN.match(g):
        raise ValueError("GSTIN: 15 letters and numbers, like 24ABCDE1234F1Z5.")
    return g


def _state(v):
    """A state by code or name → its code."""
    s = re.sub(r"\s+", " ", str(v or "").replace("&", "and")).strip().lower()
    code = s.zfill(2) if s.isdigit() else next((k for k, n in STATES.items() if n.lower() == s), s)
    if s and code not in STATES:
        raise ValueError(f"I don't know the state \"{str(v)[:40]}\". Write it like Gujarat, or its GST code, like 24.")
    return code if s else ""


def _address(v):
    return "\n".join(x for x in (re.sub(r"\s+", " ", y).strip() for y in str(v or "").splitlines()) if x)[:200]


def _custom(con, table):
    return {r["col"]: r["type"] for r in con.execute("SELECT col, type FROM custom_columns WHERE tbl = ?", (table,))}


def check(action, user):
    """A clean, complete action, or ValueError with a plain message. The permission comes before any lookup."""
    a = _clean(action)
    if a["action"] == "bill" and a["kind"] == "purchase":
        need = "purchase.add"
    else:
        need = needed(a)
    if need not in perms_of(user):
        raise PermissionError("You don't have permission to " + (PERMS.get(need, "manage roles, users and columns")) + ". "
                              "Ask the owner.")
    if a["action"] in ("invite_user", "set_role", "create_role", "grant", "revoke", "set_perms", "reset_password"):
        _check_roles(a)
    _resolve(a, user)
    return a


def _clean(action):
    """Known fields only, each one checked on its own (no permission, no lookups)."""
    if not isinstance(action, dict) or action.get("action") not in ACTIONS:
        raise ValueError("I did not understand. Try: \"sold 5 bags rice to Ramesh at 1200 cash\".")
    a = {"action": action["action"]}
    kind = a["action"]
    if kind in ("purchase", "sale"):
        item = _name(action.get("item"), "item")
        if not str(action.get("party") or "").strip():
            raise ValueError("Type a name, or \"cash\" if you don't keep one. " +
                             (f"Who did you sell {item} to?" if kind == "sale" else f"Who did you buy {item} from?"))
        a.update(party=_name(action.get("party"), "customer"), item=item, qty=_num(action.get("qty"), "Quantity"),
                 rate=None if action.get("rate") in (None, "") else _num(action.get("rate"), "Rate"), date=_when_entered(action.get("date")),
                 paid=action.get("paid") if action.get("paid") in ("cash", "bank", "credit") else None if action.get("back") else "cash",
                 note=str(action.get("note") or "")[:200])
        if action.get("back"):
            a["back"] = True
        if action.get("unit"):
            a["unit"] = re.sub(r"[^\w ]", "", str(action["unit"]))[:15]
        if action.get("gst") not in (None, ""):
            a["gst"] = _num(action.get("gst"), "GST", positive=False)
            if not 0 <= a["gst"] <= 100:
                raise ValueError("GST must be between 0 and 100 %.")
        if action.get("place"):
            a["place"] = _name(action["place"], "godown", 40)
        if action.get("bank") and a["paid"] == "bank":
            a["bank"] = _name(action["bank"], "bank account", 40)
        lots.clean(a, action)
        if action.get("disc") not in (None, "", 0) and kind == "sale" and not a.get("back"):
            a["disc"] = _num(action.get("disc"), "Discount", positive=False)
            if not 0 <= a["disc"] < 100:
                raise ValueError("Discount: a number in %, from 0 to less than 100.")
    elif kind == "add_item":
        a["name"] = _name(action.get("name") or action.get("item"), "item")
        for k in ("buy_price", "sell_price", "gst", "stock", "low_alert"):
            if action.get(k) not in (None, ""):
                a[k] = _num(action.get(k), k.replace("_", " ").capitalize(), positive=False)
                if a[k] < 0 or k == "gst" and a[k] > 100:
                    raise ValueError(f"{ITEM_FIELDS[k]}: please check the number.")
        if action.get("hsn"):
            a["hsn"] = re.sub(r"\D", "", str(action["hsn"]))[:8]
        if action.get("barcode"):
            a["barcode"] = lots.barcode(action["barcode"])
        if a.get("stock"):
            lots.clean(a, action)  # what is on the shelf already has a date too
        a["unit"] = re.sub(r"[^\w ]", "", str(action.get("unit") or "pcs"))[:15] or "pcs"
    elif kind == "payment":
        a.update(party=_name(action.get("party"), "person"), amount=_num(action.get("amount"), "Amount"),
                 direction=action.get("direction") if action.get("direction") in ("received", "paid") else None,
                 mode=action.get("mode") if action.get("mode") in ("cash", "bank") else "cash",
                 date=_when_entered(action.get("date")), note=str(action.get("note") or "")[:200])
        if not a["direction"]:
            raise ValueError(f"Did you receive money from {a['party']}, or pay money to them?")
        if action.get("bank") and a["mode"] == "bank":
            a["bank"] = _name(action["bank"], "bank account", 40)
    elif kind == "expense":
        a.update(category=_name(action.get("category"), "expense", 40), amount=_num(action.get("amount"), "Amount"),
                 mode=action.get("mode") if action.get("mode") in ("cash", "bank") else "cash",
                 date=_when_entered(action.get("date")), note=str(action.get("note") or "")[:200])
        if action.get("bank") and a["mode"] == "bank":
            a["bank"] = _name(action["bank"], "bank account", 40)
    elif kind == "bill":
        a["kind"] = action.get("kind") if action.get("kind") in ("sale", "purchase") else "sale"
        lines = [x for x in action.get("lines") if isinstance(x, dict)] if isinstance(action.get("lines"), list) else []
        if not 1 <= len(lines) <= 50:
            raise ValueError("Please enter between 1 and 50 items.")
        shared = {f: action.get(f) for f in ("party", "date", "paid", "note", "place", "bank")}
        a["lines"] = []
        for n, x in enumerate(lines, 1):
            try:
                a["lines"].append(_clean(dict({f: x.get(f) for f in ("item", "qty", "rate", "gst", "unit", "disc", "batch", "expiry")}, action=a["kind"], **shared)))
            except ValueError as e:
                raise ValueError(str(e) if "Who did you" in str(e) or len(lines) == 1 else f"Item {n}: {e}")
        a.update({f: a["lines"][0][f] for f in shared if f in a["lines"][0]})
    elif kind == "transfer":
        for f in ("src", "dst"):
            v = _name(action.get(f), "account money comes from" if f == "src" else "account money goes to", 40)
            a[f] = v.lower() if v.lower() in ledger.BUILT_IN else v
        if a["src"].lower() == a["dst"].lower():
            raise ValueError("The money must go from one place to another one.")
        a.update(amount=_num(action.get("amount"), "Amount"), date=_when_entered(action.get("date")), note=str(action.get("note") or "")[:200])
        if action.get("group") in ledger.GROUPS:
            a["group"] = action["group"]  # what a new account is
    elif kind in ("quote", "edit_quote", "close_quote", "quote_sale"):
        if kind != "quote":
            a["id"] = int(_num(action.get("id"), "Quotation number"))
        if kind in ("quote", "edit_quote"):
            quotes.clean(a, action)
        elif kind == "close_quote":
            a["reopen"] = bool(action.get("reopen"))
        else:
            a.update(paid=action.get("paid") if action.get("paid") in ("cash", "bank", "credit") else "credit", date=_when_entered(action.get("date")),
                     **{f: _name(action[f], f, 40) for f in ("bank", "place") if action.get(f)})
    elif kind in ("add_bank", "edit_bank", "delete_bank"):
        a["name"] = _name(action.get("name"), "bank account", 40)
        if kind == "edit_bank":
            a["new_name"] = _name(action.get("new_name"), "new name", 40)
        if kind == "add_bank" and action.get("opening") not in (None, "", 0):
            a["opening"] = _num(action.get("opening"), "Money in it now", positive=False)
            if a["opening"] < 0:
                raise ValueError("Money in it now: a number from 0.")
    elif kind in ("add_place", "edit_place", "delete_place"):
        a["name"] = _name(action.get("name"), "godown", 40)
        if kind == "edit_place":
            a["new_name"] = _name(action.get("new_name"), "new name", 40)
    elif kind == "throw_out":
        a.update(item=_name(action.get("item"), "item"), qty=_num(action.get("qty"), "Quantity"))
        lots.clean(a, action)
        if action.get("place"):
            a["place"] = _name(action["place"], "godown", 40)
    elif kind == "move_stock":
        a.update(item=_name(action.get("item"), "item"), qty=_num(action.get("qty"), "Quantity"), src=_name(action.get("src"), "place the goods leave", 40),
                 dst=_name(action.get("dst"), "place the goods go to", 40), date=_when_entered(action.get("date")), note=str(action.get("note") or "")[:200])
    elif kind == "count_stock":
        lines = [x for x in action.get("lines") if isinstance(x, dict)] if isinstance(action.get("lines"), list) else []
        if not 1 <= len(lines) <= 500:
            raise ValueError("Write what you counted for at least one item.")
        a.update(place=_name(action.get("place"), "godown", 40), lines=[{"item": _name(x.get("item"), "item"), "qty": _num(x.get("qty"), "Quantity", positive=False)} for x in lines])
        if any(x["qty"] < 0 for x in a["lines"]) or len({x["item"].lower() for x in a["lines"]}) < len(lines):
            raise ValueError("A count can't be below 0, and each item is counted once.")
    elif kind == "lock_books":
        a["date"] = _when_entered(action.get("date")) if action.get("date") else ""
    elif kind == "shop_details":
        a.update({f: re.sub(r"[ \t]+", " ", str(action.get(f) or "")).strip()[:n] for f, n in (("name", 80), ("address", 200), ("phone", 40))},
                 gstin=_gstin(action.get("gstin")), state=_state(action.get("state")), upi=re.sub(r"\s", "", str(action.get("upi") or "")),
                 terms=_address(action.get("terms")))
        if a["upi"] and not UPI.match(a["upi"]):
            raise ValueError("UPI ID: like myshop@okaxis. It is in your UPI app, under your profile.")
        if a["gstin"]:
            a["state"] = a["gstin"][:2]
        if not a["name"]:
            raise ValueError("What is the name of the shop?")
    elif kind == "stock":
        if action.get("item"):
            a["item"] = _name(action["item"], "item")
    elif kind in ("report", "export_report"):
        a["kind"] = action.get("kind") if action.get("kind") in REPORTS + ["expiry", "payments"] else "today"
        everything = a["kind"] in ("balance_sheet", "trial_balance", "overdue", "money", "ledger")  # all there is, up to the day
        a["from"], a["to"] = _date(action.get("from") or ("0001-01-01" if everything else today() if a["kind"] in ("today", "daybook") else None)), \
            _date(action.get("to"))
        if a["kind"] == "today":
            a["from"] = a["to"] = today()
        if a["from"] > a["to"]:
            a["from"], a["to"] = a["to"], a["from"]
        if action.get("party"):
            a["party"] = _name(action["party"], "person")
        if a["kind"] in ("sales", "purchases", "expenses", "payments"):  # a question about one item, one kind of expense, the best customers, two periods
            a.update({k: _name(action[k], k) for k in ("item", "category") if action.get(k)}, **({"by": "party"} if action.get("by") == "party" else {}))
            if action.get("vs_from"):
                a["vs_from"], a["vs_to"] = sorted((_date(action["vs_from"]), _date(action.get("vs_to"))))
            if str(action.get("top") or "").isdigit() and int(action["top"]):
                a["top"] = int(action["top"])
        if a["kind"] == "ledger":
            a["account"] = _name(action.get("account") or action.get("party") or "cash", "account")
    elif kind in ("create_role", "grant", "revoke", "set_perms"):
        a["role"] = _name(action.get("role"), "role", 30).lower()
        perms = action.get("perms") if isinstance(action.get("perms"), list) else []
        bad = [p for p in perms if not isinstance(p, str) or p not in PERMS]
        if bad:
            raise ValueError("Unknown permission: " + ", ".join(map(str, bad)))
        a["perms"] = sorted(set(perms))
        if not a["perms"] and kind != "set_perms":
            raise ValueError("Which permissions? For example: enter sales, see reports.")
    elif kind in ("invite_user", "set_role", "reset_password"):
        a["username"] = str(action.get("username") or "").strip().lower()
        if not accounts.USERNAME.match(a["username"]):
            raise ValueError("Username: 3-32 letters or numbers (dot, dash, underscore allowed), like ravi or ravi.k")
        a["role"] = str(action.get("role") or "").strip().lower()[:30]
    elif kind == "add_column":
        a["table"] = action.get("table") if action.get("table") in TABLES else None
        if not a["table"]:
            raise ValueError("Which list? " + ", ".join(TABLES))
        a["column"] = re.sub(r"\s+", "_", str(action.get("column") or "").strip().lower())
        if not COLUMN.match(a["column"]):
            raise ValueError("Column name: up to 31 letters, numbers or _, starting with a letter (like notes or "
                             "batch_no).")
        a["type"] = action.get("type") if action.get("type") in ("text", "number", "date") else "text"
    elif kind in ("cancel", "edit"):
        a["table"] = action.get("table") if action.get("table") in ENTRY_TABLES else None
        if not a["table"]:
            raise ValueError(("Cancel" if kind == "cancel" else "Change") + " what: a purchase, sale, payment, expense or transfer?")
        a["id"] = "last" if action.get("id") == "last" else int(_num(action.get("id"), "Entry number"))
        if kind == "cancel" and action.get("whole") and a["table"] in ("sales", "purchases"):
            a["whole"] = True  # every item of the bill, not only this one
        if kind == "edit":
            src = action["changes"] if isinstance(action.get("changes"), dict) else action
            a["changes"] = {f: src[f] for f in ENTRY_FIELDS[a["table"]] if src.get(f) not in (None, "")}
            if isinstance(src.get("extra"), dict) and src["extra"]:
                a["changes"]["extra"] = src["extra"]
            if not a["changes"]:
                raise ValueError("What should change? Like: \"change sale 3 qty to 6\".")
            for f, ok in (("paid", ("cash", "bank", "credit")), ("mode", ("cash", "bank")), ("direction", ("received", "paid"))):
                if f in a["changes"] and a["changes"][f] not in ok:
                    raise ValueError(f"Payment: please say {', '.join(ok[:-1])} or {ok[-1]}.")
    elif kind == "edit_item":
        a["name"] = _name(action.get("name") or action.get("item"), "item")
        src = action["changes"] if isinstance(action.get("changes"), dict) else action
        ch = {f: src[f] for f in ITEM_FIELDS if src.get(f) not in (None, "")}
        for f in ch:
            if f == "new_name":
                ch[f] = _name(ch[f], "item")
            elif f == "hsn":
                ch[f] = re.sub(r"\D", "", str(ch[f]))[:8]
            elif f == "barcode":
                ch[f] = lots.barcode(ch[f])
            elif f == "unit":
                ch[f] = re.sub(r"[^\w ]", "", str(ch[f]))[:15] or "pcs"
            else:
                ch[f] = _num(ch[f], ITEM_FIELDS[f], positive=False)
                if f != "stock" and ch[f] < 0 or f == "gst" and ch[f] > 100:
                    raise ValueError(f"{ITEM_FIELDS[f]}: please check the number.")
        if not ch:
            raise ValueError("What should change? Like: \"change price of rice to 1300\".")
        a["changes"] = ch
    elif kind in ("add_party", "edit_party"):
        a["name"] = _name(action.get("name") or action.get("party"), "customer or supplier")
        src = action["changes"] if isinstance(action.get("changes"), dict) else action
        phone = re.sub(r"[^\d+ -]", "", str(src.get("phone") or "")).strip()[:20]
        more = {"gstin": _gstin(src["gstin"])} if src.get("gstin") else {}
        for f, clean in (("address", _address), ("state", _state)):
            if src.get(f):
                more[f] = clean(src[f])
        if more.get("gstin") and more.get("state", more["gstin"][:2]) != more["gstin"][:2]:
            raise ValueError(f"This GSTIN belongs to {STATES.get(more['gstin'][:2], 'another state')}, not to {STATES[more['state']]}. Please check both.")
        if src.get("opening") not in (None, ""):  # + they owe you, − you owe them
            more["opening"] = _num(src["opening"], "Opening balance", positive=False)
        if kind == "add_party":
            a.update(more, phone=phone)
        else:
            a["changes"] = dict({"new_name": _name(src["new_name"], "new name")} if src.get("new_name") else {},
                                **({"phone": phone} if phone else {}), **more)
            if not a["changes"]:
                raise ValueError("What should change: the name, the phone number, the address, the GSTIN or the opening balance?")
    elif kind == "delete":
        a["table"] = action.get("table") if action.get("table") in ("items", "parties") else None
        if not a["table"]:
            raise ValueError("Delete what: an item, a customer or a supplier? (A sale, purchase, payment or expense is cancelled.)")
        a["name"] = _name(action.get("name") or action.get("item") or action.get("party"), "name")
    elif kind == "export":
        a["table"] = action.get("table") if action.get("table") in TABLES else "all"
        a["format"] = "csv" if action.get("format") == "csv" and a["table"] != "all" else "xlsx"
    elif kind == "set_field":
        a["table"] = action.get("table") if action.get("table") in TABLES else None
        if not a["table"]:
            raise ValueError("Which list? " + ", ".join(TABLES))
        a["id"] = int(_num(action.get("id"), "Entry number"))
        a["column"] = str(action.get("column") or "").strip().lower()
        a["value"] = str(action.get("value") if action.get("value") is not None else "")[:500]
        if a["table"] == "items" and a["column"] in ("buy_price", "sell_price", "gst", "low_alert"):
            what = "GST" if a["column"] == "gst" else a["column"].replace("_", " ").capitalize()
            a["value"] = _num(a["value"], what, positive=False)  # text here would break every later sale
            if a["value"] < 0 or a["column"] == "gst" and a["value"] > 100:
                raise ValueError(f"{what} must be " + ("between 0 and 100 %." if a["column"] == "gst" else "0 or more."))
    extra = action.get("extra") if isinstance(action.get("extra"), dict) else {}
    if extra and kind in ("purchase", "sale", "add_item", "payment", "expense"):
        table = {"purchase": "purchases", "sale": "sales", "add_item": "items", "payment": "payments",
                 "expense": "expenses"}[kind]
        with db() as con:
            cols = _custom(con, table)
        a["extra"] = {k: str(v)[:500] for k, v in extra.items() if k in cols}
    return a


def _live_row(con, table, rid):
    """An entry that can still be changed or cancelled (rid "last" = the newest one)."""
    word = table[:-1]
    if rid == "last":
        r = con.execute(f"SELECT * FROM {table} WHERE cancelled = 0 AND cancels IS NULL ORDER BY id DESC LIMIT 1").fetchone()
        if not r:
            raise ValueError(f"There is no {word} yet.")
        return r
    r = con.execute(f"SELECT * FROM {table} WHERE id = ?", (rid,)).fetchone()
    if not r:
        raise ValueError(f"No {word} #{rid}.")
    if r["cancelled"] or r["cancels"]:
        raise ValueError(f"{word.capitalize()} #{rid} is already cancelled (or is itself a cancellation).")
    return r


def _as_action(con, table, r):
    """A saved entry as the action that would enter it again."""
    a = {f: r[{"gst": "gst_rate"}.get(f, f)] for f in ENTRY_FIELDS[table] if f not in ("party", "item")}
    a["action"] = table[:-1]
    if table in ("sales", "purchases"):
        a["place"] = dict(places.names(con)).get(a["place"]) if a["place"] else None
    if table == "transfers":
        a.update({f: banks.shown(con, a[f]) or a[f] for f in ("src", "dst")})
    else:
        a["bank"] = dict(banks.names(con)).get(a["bank"]) if a["bank"] else None
    if table == "sales" and not (r["batch"] or r["expiry"]):
        a["batch"] = lots.NONE  # it was sold without one: a change keeps it so
    for f in ("disc", "place", "bank", "batch", "expiry"):
        if not a.get(f):
            a.pop(f, None)
    if table in ("sales", "purchases") and r["is_return"]:
        a.update(back=True, qty=-r["qty"])
    if table not in ("expenses", "transfers"):
        a["party"] = con.execute("SELECT name FROM parties WHERE id = ?", (r["party_id"],)).fetchone()["name"]
    if table in ("sales", "purchases"):
        a["item"] = con.execute("SELECT name FROM items WHERE id = ?", (r["item_id"],)).fetchone()["name"]
    extra = {c: r["c_" + c] for c in _custom(con, table) if r["c_" + c] not in (None, "")}
    return dict(a, extra=extra) if extra else a


def _same(con, table, name, what):
    """The row of an item or a person by name, or a plain message."""
    r = con.execute(f"SELECT * FROM {table} WHERE name = ?", (name,)).fetchone()
    if not r:
        raise ValueError(f"There is no {what} called \"{name}\".")
    return r


def _rate(con, a):
    """The rate nobody said: for goods back the one they were traded at, else the item's usual price."""
    sell, item = a["action"] == "sale", _item_row(con, a["item"])
    if a.get("back"):
        table = a["action"] + "s"
        r = item and con.execute(f"SELECT t.rate, t.amount, t.qty, t.paid, t.bank, t.gst_rate, t.date FROM {table} t JOIN parties p ON p.id = t.party_id WHERE p.name = ? AND "
                                 f"t.item_id = ? AND t.qty > 0 AND {ledger.LIVE} AND t.date <= ? ORDER BY t.date DESC, t.id DESC LIMIT 1",
                                 (a["party"], item["id"], a["date"])).fetchone()
        if not r:
            raise ValueError(f"{a['party']} never {'bought' if sell else 'sold you'} {a['item']}, so it can't come back." if sell else
                             f"You never bought {a['item']} from {a['party']}, so it can't go back.")
        if not a["paid"]:  # the money goes back the way it came
            a["paid"] = r["paid"]
            if r["paid"] == "bank" and r["bank"]:
                a["bank"] = dict(banks.names(con))[r["bank"]]
        a.setdefault("gst", r["gst_rate"])
        a["rate"] = a["rate"] or (r["rate"] if times(r["qty"], r["rate"]) == r["amount"] else round(r["amount"] / r["qty"], 6))  # after its discount
        return
    if a["rate"] is None:
        price = "sell_price" if sell else "buy_price"
        if not item or not item[price]:
            raise ValueError(f"At what rate did you {'sell' if sell else 'buy'} {a['item']}?")
        a["rate"] = item[price]


def _against(con, a):
    """The sale that goods coming back belong to: the last one of this person with this item. A credit note names its bill."""
    return con.execute("SELECT t.* FROM sales t JOIN parties p ON p.id = t.party_id JOIN items i ON i.id = t.item_id WHERE p.name = ? AND i.name = ? "
                       f"AND t.qty > 0 AND {ledger.LIVE} AND t.date <= ? ORDER BY t.date DESC, t.id DESC LIMIT 1", (a["party"], a["item"], a["date"])).fetchone()


def _own_account(con, name):
    return con.execute("SELECT * FROM own_accounts WHERE name = ?", (name,)).fetchone()


def _siblings(con, table, row):
    """The other entries of the same bill that still count."""
    return con.execute(f"SELECT * FROM {table} t WHERE bill = ? AND id != ? AND {ledger.LIVE} ORDER BY id", (row["bill"], row["id"])).fetchall() \
        if table in ("sales", "purchases") and row["bill"] else []


def _resolve(a, user):
    """What needs a look in the books: which entry, what it becomes, whether a name exists or is still used."""
    k = a["action"]
    if k not in ("sale", "cancel", "edit", "edit_item", "add_party", "edit_party", "delete", "export", "purchase", "add_item", "bill",
                 "payment", "expense", "transfer", "report", "export_report", "lock_books",
                 "add_place", "edit_place", "delete_place", "move_stock", "count_stock", "add_bank", "edit_bank", "delete_bank",
                 "quote", "edit_quote", "quote_sale", "close_quote", "throw_out"):
        return
    with db() as con:
        if a.get("date") and k != "lock_books":
            _open(con, a["date"])
        for x in [a] + (a["lines"] if k == "bill" else []):
            if k in ("sale", "purchase", "bill", "count_stock") and x.get("place"):
                i, x["place"] = places.find(con, x["place"])
                if not i and k != "count_stock":
                    del x["place"]  # the shop itself is where goods are when nothing is said
            banks.tidy(con, x)
        for x in [a] + (a["lines"] if k in ("bill", "quote", "edit_quote") else []):
            if x.get("item") and not _item_row(con, x["item"]):
                x["item"] = (lots.by_barcode(con, x["item"]) or {"name": x["item"]})["name"]  # a barcode instead of a name
        if k in ("edit_quote", "quote_sale"):
            quotes.must_be_open(con, a["id"])
        elif k == "close_quote":
            quotes.get(con, a["id"])
        if k == "quote_sale":  # from here on it is an ordinary bill, checked like one
            a["sale"] = _clean(quotes.as_bill(quotes.get(con, a["id"]), a))
            for x in [a["sale"]] + a["sale"]["lines"]:
                if x.get("place"):
                    i, x["place"] = places.find(con, x["place"])
                    if not i:
                        del x["place"]
                banks.tidy(con, x)
            a["sale"]["lines"] = lots.choose(con, a["sale"]["lines"], a["sale"]["date"])
        if k in ("sale", "purchase"):
            _rate(con, a)
            if k == "sale" and a.get("back") and not (a.get("batch") or a.get("expiry")):  # it comes back to the batch it was sold from
                first = _against(con, a)
                a.update({f: first[f] for f in ("batch", "expiry") if first and first[f]})
            if k == "sale":
                lines = lots.choose(con, [a], a["date"])
                if len(lines) > 1:  # from two batches: a bill with two lines
                    bill = {"action": "bill", "kind": "sale", "lines": lines, **{f: a[f] for f in ("party", "date", "paid", "note", "place", "bank") if f in a}}
                    a.clear()
                    a.update(bill)
                else:
                    a.update(lines[0])
        elif k in ("bill", "quote", "edit_quote"):
            for x in a["lines"]:
                _rate(con, x)
            if k == "bill" and a["kind"] == "sale":
                a["lines"] = lots.choose(con, a["lines"], a["date"])
        elif k == "throw_out":
            item = _same(con, "items", a["item"], "item")
            a["item"] = item["name"]
            there = next((r["left"] for r in lots.left(con, item["id"]).get(item["id"], []) if (r["batch"], r["expiry"]) == (a.get("batch", ""), a.get("expiry", ""))), 0)
            if a["qty"] > there + 1e-9:
                raise ValueError(f"There is only {qty_s(there)} {item['unit']} {item['name']} left of it.")
            if a.get("place"):
                places.find(con, a["place"])
            elif len(places.names(con)) > 1:
                a["place"] = places.names(con)[0][1]
        elif k in ("add_place", "edit_place", "delete_place"):
            _check_place(con, a)
        elif k in ("add_bank", "edit_bank", "delete_bank"):
            _check_bank(con, a)
        elif k == "move_stock":
            a["src"], a["dst"] = places.find(con, a["src"])[1], places.find(con, a["dst"])[1]
            if a["src"] == a["dst"]:
                raise ValueError("The goods must go from one place to another one.")
            a["item"] = _same(con, "items", a["item"], "item")["name"]
        elif k == "count_stock":
            for x in a["lines"]:
                x["item"] = _same(con, "items", x["item"], "item")["name"]
        elif k == "transfer":
            for f in ("src", "dst"):
                b = a[f] != "bank" and banks.get(con, a[f])
                if b and a.get("group") and a["dst" if f == "src" else "src"] in ledger.BUILT_IN:
                    a[f] = f"{b[1]} {a['group']}"  # "took a loan from HDFC": not the account at the same bank
                elif b:
                    a[f] = b[1] if b[0] else "bank"
            if a["src"].lower() == a["dst"].lower():
                raise ValueError("The money must go from one place to another one.")
            _wrong_kind(con, a)
            for f in ("src", "dst"):
                if banks.get(con, a[f]):
                    continue
                if a[f] not in ledger.BUILT_IN:
                    r = _own_account(con, a[f])
                    if not r and not a.get("group"):
                        raise ValueError(f"There is no account called \"{a[f]}\" yet. In Books, press Transfer and say what it is: something you "
                                         "own, a loan, other income or an expense.")
                    a[f] = r["name"] if r else a[f]
        elif k in ("report", "export_report") and a["kind"] == "ledger":
            a["account"] = _account(con, a["account"])[1]
        elif k == "add_item":
            item = _item_row(con, a["name"])
            if item:  # said before the card, not after Save
                raise ValueError(f"\"{item['name']}\" is already in your items. For new stock, type what you bought: \"bought 10 "
                                 f"{item['unit']} {item['name']} from Kumar at {fmt(item['buy_price'] or 100)}\". To correct the count: "
                                 f"\"change {item['name']} stock to 25\".")
            lots.free(con, a.get("barcode"))
        elif k in ("cancel", "edit"):
            row = _live_row(con, a["table"], a["id"])
            a["id"] = row["id"]
            _open(con, row["date"])
            if k == "edit":
                old, changes = _as_action(con, a["table"], row), a["changes"]
                new = dict(old, **changes)
                if "extra" in changes:
                    new["extra"] = dict(old.get("extra") or {}, **changes["extra"])
                if changes.get("item", old.get("item")) != old.get("item") and "gst" not in changes:
                    new.pop("gst")  # another item: its own GST
                if changes.get("item", old.get("item")) != old.get("item"):  # and not the batch of the old one
                    new = {f: v for f, v in new.items() if f not in ("batch", "expiry") or f in changes}
                elif "batch" in changes and "expiry" not in changes and a["table"] == "sales":
                    new.pop("expiry", None)  # the date comes with the batch
                if "bank" in changes and "paid" not in changes and "mode" not in changes:
                    new["paid" if a["table"] in ("sales", "purchases") else "mode"] = "bank"
                a["new"] = _clean(new)
                if a["table"] == "sales" and a["new"].get("batch") and not a["new"].get("back"):
                    lots.choose(con, [a["new"]], a["new"]["date"])
                banks.tidy(con, a["new"])
                if a["new"] == _clean(old):
                    raise ValueError("That is already so: nothing to change.")
                _open(con, a["new"].get("date", row["date"]))
                if a["new"].get("place"):
                    i, a["new"]["place"] = places.find(con, a["new"]["place"])
                    if not i:
                        del a["new"]["place"]
                    if a["new"] == _clean(old):
                        raise ValueError("That is already so: nothing to change.")
                if a["table"] == "transfers":
                    for f in ("src", "dst"):
                        if a["new"][f] not in ledger.BUILT_IN and not banks.get(con, a["new"][f]) and not _own_account(con, a["new"][f]):
                            raise ValueError(f"There is no account called \"{a['new'][f]}\" yet.")
        elif k == "edit_item":
            a["name"] = _same(con, "items", a["name"], "item")["name"]
            new = a["changes"].get("new_name")
            lots.free(con, a["changes"].get("barcode"), _item_row(con, a["name"])["id"])
            if new and new.lower() != a["name"].lower() and _item_row(con, new):
                raise ValueError(f"\"{new}\" is already in your items.")
        elif k == "add_party" and con.execute("SELECT 1 FROM parties WHERE name = ?", (a["name"],)).fetchone():
            raise ValueError(f"\"{a['name']}\" is already in your people.")
        elif k == "edit_party":
            a["name"] = _same(con, "parties", a["name"], "customer or supplier")["name"]
            new = a["changes"].get("new_name")
            if new and new.lower() != a["name"].lower() and con.execute("SELECT 1 FROM parties WHERE name = ?", (new,)).fetchone():
                raise ValueError(f"\"{new}\" is already in your people.")
            if "opening" in a["changes"]:
                _open(con, "2000-01-01")  # it changes every balance sheet there is
        elif k == "delete":
            row = _same(con, a["table"], a["name"], "item" if a["table"] == "items" else "customer or supplier")
            a["name"] = row["name"]
            col, used_in = ("item_id", ("sales", "purchases")) if a["table"] == "items" else \
                ("party_id", ("sales", "purchases", "payments"))
            n = sum(con.execute(f"SELECT COUNT(*) FROM {t} WHERE {col} = ?", (row["id"],)).fetchone()[0] for t in used_in)
            if a["table"] == "parties" and row["opening"]:
                raise ValueError(f"{row['name']} has an opening balance, so they can't be deleted. Set it to 0 first.")
            if n:
                raise ValueError(f"{row['name']} is used in {n} entr{'y' if n == 1 else 'ies'}, so it can't be deleted: the "
                                 "books would no longer add up. You can rename it.")
    if k == "export" and a["table"] != "all" and a["table"] not in may_export(user):
        raise PermissionError(f"You may not see {TABLES[a['table']].lower()}, so you can't export them.")


def _check_place(con, a):
    known = places.names(con)
    new = a["name"] if a["action"] == "add_place" else a.get("new_name")
    if a["action"] != "add_place":
        i, a["name"] = places.find(con, a["name"])
    if new:
        if any(n.lower() == new.lower() for _, n in known) and new.lower() != (a["name"].lower() if a["action"] == "edit_place" else ""):
            raise ValueError(f"There is already a place called \"{new}\".")
        if con.execute("SELECT 1 FROM parties WHERE name = :n UNION ALL SELECT 1 FROM items WHERE name = :n", {"n": new}).fetchone():
            raise ValueError(f"\"{new}\" is already the name of a person or an item. Choose another one.")
        if len(known) >= 50 and a["action"] == "add_place":
            raise ValueError("50 places is the most there can be.")
    if a["action"] == "delete_place":
        if not i:
            raise ValueError("The first place can't be deleted. You can rename it.")
        if any(con.execute(f"SELECT 1 FROM {t} WHERE {c} = ? LIMIT 1", (i,)).fetchone() for t, c in
               (("sales", "place"), ("purchases", "place"), ("adjustments", "place"), ("moves", "src"), ("moves", "dst"))):
            raise ValueError(f"{a['name']} has a history of goods, so it can't be deleted. You can rename it.")


def _check_bank(con, a):
    known, k = banks.names(con), a["action"]
    new = a["name"] if k == "add_bank" else a.get("new_name")
    i = None
    if k != "add_bank":
        i, a["name"] = banks.find(con, a["name"])
    if new:
        if any(n.lower() == new.lower() and n != a["name"] or k == "add_bank" and n.lower() == new.lower() for _, n in known):
            raise ValueError(f"There is already a bank account called \"{new}\".")
        if new.lower() in ("cash", "credit", "owner", "bank") and not (new.lower() == "bank" and i == 0) or re.match(r"(?i)bank:", new):
            raise ValueError(f"\"{new}\" can't be the name. Use the name of the bank, like SBI or HDFC.")
        if con.execute("SELECT 1 FROM parties WHERE name = :n UNION ALL SELECT 1 FROM items WHERE name = :n UNION ALL SELECT 1 FROM own_accounts WHERE name = :n", {"n": new}).fetchone():
            raise ValueError(f"\"{new}\" is already a person, an item or another account. Choose another name, like \"{new} Current\".")
        if len(known) >= 20 and k == "add_bank":
            raise ValueError("20 bank accounts is the most there can be.")
    if k == "delete_bank":
        if not i:
            raise ValueError("The first bank account can't be deleted. You can rename it.")
        if any(con.execute(f"SELECT 1 FROM {t} WHERE bank = ? LIMIT 1", (i,)).fetchone() for t in ("sales", "purchases", "payments", "expenses")) or \
                con.execute("SELECT 1 FROM transfers WHERE ? IN (src, dst) LIMIT 1", (f"bank:{i}",)).fetchone():
            raise ValueError(f"{a['name']} has entries, so it can't be deleted. You can rename it.")


def may_export(user):
    """The lists a person may take out: the export permission, and only what they can see anyway."""
    perms = perms_of(user)
    see = dict(VIEW_PERM, items="items.view", parties="parties.view")
    return [t for t in TABLES if "data.export" in perms and (see[t] in perms or t in ENTRY_TABLES and "reports.view" in perms)]


def _check_roles(a):
    if a["action"] == "reset_password":
        rec = accounts.users().get(a["username"])
        if not rec or rec.get("admin"):
            raise ValueError("The owner changes their own password on the chat page." if rec else f"There is no user \"{a['username']}\".")
        return
    with db() as con:
        exists = con.execute("SELECT 1 FROM roles WHERE name = ?", (a["role"],)).fetchone()
    if a["action"] == "create_role" and exists:
        raise ValueError(f"The role \"{a['role']}\" already exists: you can add permissions to it.")
    if a["action"] in ("grant", "revoke", "invite_user", "set_perms") and not exists:
        raise ValueError(f"There is no role \"{a['role']}\". Make it first, e.g. \"make a role {a['role']} that can "
                         "enter sales\".")
    if a["action"] == "set_role" and a["role"] and not exists:
        raise ValueError(f"There is no role \"{a['role']}\".")
    if a["action"] in ("invite_user", "set_role"):
        users = accounts.users()
        if a["action"] == "set_role" and a["username"] not in users:
            raise ValueError(f"There is no user \"{a['username']}\". Create them first.")
        if a["action"] == "invite_user" and a["username"] in users:
            raise ValueError(f"\"{a['username']}\" already has an account: change their role instead.")
        if users.get(a["username"], {}).get("admin"):
            raise ValueError("The owner always has full access.")


# ── the card: what will happen, in plain words, with every number computed here ──────────────────────────────
def _item_row(con, name):
    return con.execute("SELECT * FROM items WHERE name = ?", (name,)).fetchone()


def _trade_numbers(con, a):
    item = _item_row(con, a["item"])
    gst_rate = a.get("gst", item["gst"] if item else 0) or 0
    amount = times(a["qty"], a["rate"])
    amount = r2(amount - percent(amount, a.get("disc") or 0))
    gst = percent(amount, gst_rate)
    return item, gst_rate, amount, gst, r2(amount + gst)


def transfer_words(con, src, dst, group=None):
    """A transfer in plain words: what happened, seen from the shop."""
    one, two = banks.shown(con, src), banks.shown(con, dst)
    if one and two:
        return f"{one} → {two}"
    bank = (one or two) if one or two and len(banks.names(con)) > 1 else None
    bank = None if str(bank or "Bank").lower() == "bank" else bank
    src, dst = "bank" if one else src, "bank" if two else dst
    words = _transfer_words(con, src, dst, group)
    return words if not bank else re.sub(r"\b(?:the bank|bank)\b", lambda m: bank, words, count=1) if re.search(r"\bbank\b", words) else f"{words} ({bank})"


def _transfer_words(con, src, dst, group=None):
    known = {("cash", "bank"): "Cash put in the bank", ("bank", "cash"): "Cash taken from the bank", ("owner", "cash"): "Owner put in cash",
             ("owner", "bank"): "Owner put money in the bank", ("cash", "owner"): "Owner took cash", ("bank", "owner"): "Owner took money from the bank"}
    if (src, dst) in known:
        return known[(src, dst)]
    grp = lambda n: None if n in ledger.BUILT_IN else (lambda r: r["grp"] if r else group)(_own_account(con, n))  # noqa: E731
    name = lambda n: ledger.BUILT_IN.get(n, n)  # noqa: E731
    if grp(dst) in ("asset", "expense"):
        return f"{name(dst)}, from {name(src).lower() if src in ledger.BUILT_IN else src}"
    if grp(src) in ("loan", "income"):
        return f"{'Loan from' if grp(src) == 'loan' and 'loan' not in src.lower() else ''} {name(src)}, into {'the bank' if dst == 'bank' else dst}".strip()
    if grp(dst) == "loan":
        return f"Paid back {name(dst)}, from {name(src).lower() if src in ledger.BUILT_IN else src}"
    return f"{name(src)} → {name(dst)}"


def _wrong_kind(con, a):
    """Goods and people are not accounts money is moved to."""
    for f in ("src", "dst"):
        if a[f] not in ledger.BUILT_IN and not banks.get(con, a[f]) and (_item_row(con, a[f]) or con.execute("SELECT 1 FROM parties WHERE name = ?", (a[f],)).fetchone()):
            raise ValueError(f"{a[f]} is in your items or people. Use a sale, purchase or payment for that.")


def cap(s):
    return s[:1].upper() + s[1:]


def _less(a):
    return f" less {fmt(a['disc'])}%" if a.get("disc") else ""


def _at(a):
    return f", {a['place']}" if a.get("place") else ""


def _lot(a):
    return f" ({lots.name(a)})" if lots.name(a) else ""


def _line(con, a):
    """One entry in one line, for the change and cancel cards."""
    how = {"cash": "cash", "bank": banks.which(con, a) or "bank / UPI", "credit": "credit"}
    if a["action"] in ("sale", "purchase"):
        item, gst_rate, amount, gst, total = _trade_numbers(con, a)
        bits = [a["party"] + (" (goods back)" if a.get("back") else ""), f"{a['item']}{_lot(a)} {qty_s(a['qty'])} × {money(a['rate'])}{_less(a)}" + (f" + {fmt(gst_rate)}% GST" if gst else "")
                + f" = {money(total)}" + _at(a), how[a["paid"]]]
    elif a["action"] == "payment":
        bits = [a["party"], f"{a['direction']} {money(a['amount'])}", how[a["mode"]]]
    elif a["action"] == "transfer":
        bits = [transfer_words(con, a["src"], a["dst"]), money(a["amount"])]
    else:
        bits = [a["category"], money(a["amount"]), how[a["mode"]]]
    return ", ".join(bits + [day_s(a["date"])] + ([a["note"]] if a.get("note") else []))


def card(a, user=None):
    """Plain-words lines for the confirm card (before it is saved), the owner's own columns last."""
    more = ["Date: " + day_s(a["date"])] if a["action"] in ("payment", "expense", "transfer", "bill") and a["date"] != today() else []
    if a.get("note") and a["action"] in ("sale", "purchase", "payment", "expense", "transfer", "bill", "quote", "edit_quote"):
        more.append("Note: " + a["note"])
    if a["action"] in ("sale", "purchase", "payment", "expense", "bill"):
        with db() as con:
            bank = banks.which(con, a["lines"][0] if a["action"] == "bill" else a)
        more = ([f"Bank account: {bank}"] if bank else []) + more
    return _card(a, bool(user) and "reports.view" in perms_of(user)) + more + [f"{k.replace('_', ' ').capitalize()}: {v}" for k, v in (a.get("extra") or {}).items()]


PAID_HOW = {"cash": "paid in cash", "bank": "paid by bank / UPI", "credit": "on credit (udhaar)"}


def _new_person(con, name):
    """A hint when a name is new: perhaps it is a spelling mistake of someone who is there already."""
    known = [r["name"] for r in con.execute("SELECT name FROM parties")]
    if name.lower() in [n.lower() for n in known] or re.match(r"(?i)cash\b", name):
        return []
    near = difflib.get_close_matches(name.lower(), [n.lower() for n in known], 1, 0.8)
    like = next((n for n in known if near and n.lower() == near[0]), None)
    return [f"⚠ \"{name}\" is new. Did you mean {like}?"] if like else []


def _odd_price(sale, item, rate):
    """A warning for 12 where it is always 1200: a zero was forgotten, or the quantity and the rate changed places."""
    usual = item and item["sell_price" if sale else "buy_price"]
    return [f"⚠ {item['name']} is usually {money(usual)}. Check the rate."] if usual and rate and not usual / 3 <= rate <= usual * 3 else []


def _short(con, a, need=None):
    """A warning when the place the goods leave does not hold that much."""
    known = places.names(con)
    item = _item_row(con, a["item"])
    if len(known) < 2 or not item:
        return []
    i, name = places.find(con, a.get("src") or a.get("place") or known[0][1])
    left = places.stock(con, item["id"]).get((item["id"], i), 0)
    return [f"⚠ Only {qty_s(left)} {item['unit']} {item['name']} in {name}."] if left < (need or a["qty"]) - 1e-9 else []


def _card(a, see=False):
    k = a["action"]
    if k == "quote_sale":
        return [f"📝 Quotation {quotes.no(a['id'])} becomes a sale"] + card(a["sale"])
    if k == "close_quote":
        return [f"📝 {'Open' if a['reopen'] else 'Close'} quotation {quotes.no(a['id'])}"] + ([] if a["reopen"] else ["It stays in the list, marked as closed."])
    if k in ("quote", "edit_quote"):
        with db() as con:
            return quotes.card(con, a)
    with db() as con:
        if k in ("add_bank", "edit_bank", "delete_bank"):
            return [{"add_bank": f"🏦 New bank account: {a['name']}", "edit_bank": f"✏ {a['name']} is now called {a.get('new_name')}", "delete_bank": f"🗑 Delete {a['name']}"}[k]] + \
                ([f"Money in it now: {money(a['opening'])}"] if a.get("opening") else [])
        if k in ("add_place", "edit_place", "delete_place"):
            return [{"add_place": f"🏬 New godown: {a['name']}", "edit_place": f"✏ {a['name']} is now called {a.get('new_name')}", "delete_place": f"🗑 Delete {a['name']}"}[k]]
        if k == "throw_out":
            return [f"🗑 Take out of the stock: {a['item']}, {qty_s(a['qty'])} {_item_row(con, a['item'])['unit']}"] + ([cap(lots.name(a))] if lots.name(a) else []) + \
                   ([f"Goods from {a['place']}"] if a.get("place") else []) + ["What it cost counts as a loss in the profit."]
        if k == "move_stock":
            return [f"🚚 {a['item']}: {qty_s(a['qty'])} {_item_row(con, a['item'])['unit']}", f"From {a['src']} to {a['dst']}"] + \
                   ([f"Date: {day_s(a['date'])}"] if a["date"] != today() else []) + ([f"Note: {a['note']}"] if a["note"] else []) + _short(con, a)
        if k == "count_stock":
            i, name = places.find(con, a["place"])
            out, have = [], places.stock(con)
            for x in a["lines"]:
                item = _item_row(con, x["item"])
                was = have.get((item["id"], i), 0)
                if abs(was - x["qty"]) > 1e-9:
                    out.append(f"{x['item']}: {qty_s(was)} → {qty_s(x['qty'])} {item['unit']} ({'+' if x['qty'] > was else '−'}{qty_s(abs(x['qty'] - was))})")
            return [f"📋 Stock count in {name}"] + (out + ["What is missing counts as a cost in the profit, what is found makes it smaller."] if out else ["Everything is as in the books: nothing changes."])
        if k in ("purchase", "sale"):
            item, gst_rate, amount, gst, total = _trade_numbers(con, a)
            unit, back = item["unit"] if item else a.get("unit") or "", a.get("back")
            head = {("purchase", False): "🛒 Bought from ", ("sale", False): "💰 Sold to ", ("purchase", True): "↩ Sent back to ",
                    ("sale", True): "↩ Came back from "}[k, bool(back)]
            lines = [head + a["party"], f"{a['item']}: {qty_s(a['qty'])} {unit} × {money(a['rate'])}{_less(a)} = {money(amount)}".replace("  ", " ")]
            if gst:
                lines.append(f"GST {fmt(gst_rate)}% = {money(gst)}")
            if lots.name(a):
                lines.append(cap(lots.name(a)))
            if back:
                give = k == "sale"
                lines.append(f"Total {money(total)} · " + (f"{'taken off what they owe you' if give else 'taken off what you owe them'}" if a["paid"] == "credit"
                                                            else f"{'you give back' if give else 'you get back'} {'cash' if a['paid'] == 'cash' else 'by bank / UPI'}"))
                net = con.execute(f"SELECT SUM(qty) FROM {k}s WHERE party_id = (SELECT id FROM parties WHERE name = ?) AND item_id = ?",
                                  (a["party"], item["id"])).fetchone()[0] or 0
                if net < a["qty"] - 1e-9:
                    lines.append(f"⚠ Only {qty_s(net)} {unit} {'went to' if give else 'came from'} {a['party']}. Check the quantity.")
                first = _against(con, a) if give else None
                if first:
                    lines.append(f"Against bill {invoice_no(first)} of {day_s(first['date'])}")
                if a["date"] != today():
                    lines.append("Date: " + day_s(a["date"]))
                return lines
            lines.append(f"Total {money(total)} · " + PAID_HOW[a["paid"]])
            if item and a.get("unit") and a["unit"].lower() != item["unit"].lower():
                lines.append(f"⚠ You said {a['unit']}, but {item['name']} is counted in {item['unit']}. Check the quantity and rate.")
            lines += _odd_price(k == "sale", item, a["rate"])
            if a.get("place"):
                lines.append(f"{'Goods from' if k == 'sale' else 'Goods into'} {a['place']}")
            if k == "sale" and item and item["stock"] < a["qty"]:
                lines.append(f"⚠ Only {qty_s(item['stock'])} in stock: stock will go below zero.")
            elif k == "sale":
                lines += _short(con, a)
            if k == "sale" and not item:
                lines.append(f"⚠ \"{a['item']}\" is a new item: it will be added.")
            lines += lots.warnings(con, [a], a["date"]) if k == "sale" else [f"⚠ The expiry date {day_s(a['expiry'])} has passed already."] if a.get("expiry", "9") < a["date"] else []
            lines += _new_person(con, a["party"])
            if a["date"] != today():
                lines.append("Date: " + day_s(a["date"]))
            return lines
        if k == "bill":
            sale, sums, warn, need = a["kind"] == "sale", [0, 0], [], {}
            lines = [("💰 Sold to " if sale else "🛒 Bought from ") + a["party"]]
            for x in a["lines"]:
                item, gst_rate, amount, gst, total = _trade_numbers(con, x)
                lines.append(f"{x['item']}{_lot(x)}: {qty_s(x['qty'])} {item['unit'] if item else x.get('unit') or ''} × {money(x['rate'])}{_less(x)} = {money(amount)}".replace("  ", " ")
                             + (f" + GST {fmt(gst_rate)}%" if gst else ""))
                sums = [r2(sums[0] + amount), r2(sums[1] + gst)]
                need[x["item"].lower()] = need.get(x["item"].lower(), 0) + x["qty"]
                if item and x.get("unit") and x["unit"].lower() != item["unit"].lower():
                    warn.append(f"⚠ You said {x['unit']}, but {item['name']} is counted in {item['unit']}. Check the quantity and rate.")
                if not item:
                    warn.append(f"⚠ \"{x['item']}\" is a new item: it will be added.")
                warn += _odd_price(sale, item, x["rate"])
            for n, q in need.items():
                item = _item_row(con, n)
                if sale and item and item["stock"] < q:
                    warn.append(f"⚠ Only {qty_s(item['stock'])} {item['unit']} {item['name']} in stock: it will go below zero.")
                elif sale and item:
                    warn += _short(con, dict(a, item=item["name"]), q)
            warn += lots.warnings(con, a["lines"], a["date"]) if sale else [f"⚠ {x['item']}: the expiry date {day_s(x['expiry'])} has passed already." for x in a["lines"] if x.get("expiry", "9") < a["date"]]
            if a.get("place"):
                warn.insert(0, f"{'Goods from' if sale else 'Goods into'} {a['place']}")
            if sums[1]:
                lines.append(f"Items {money(sums[0])} + GST {money(sums[1])}")
            return lines + [f"Total {money(sums[0] + sums[1])} · " + PAID_HOW[a["paid"]]] + warn + _new_person(con, a["party"])
        if k == "transfer":
            new = [x for x in (a["src"], a["dst"]) if x not in ledger.BUILT_IN and not banks.get(con, x) and not _own_account(con, x)]
            return [f"🔁 {transfer_words(con, a['src'], a['dst'], a.get('group'))}", f"Amount: {money(a['amount'])}"] + \
                   [f"⚠ \"{x}\" is a new account ({ledger.GROUPS[a['group']][0].lower()}): it will be added." for x in new]
        if k == "payment":
            b, sign = _balance_named(con, a["party"]), 1 if a["direction"] == "received" else -1
            warn = _new_person(con, a["party"])
            if not warn and b * sign > 0.005 and a["amount"] > b * sign + 0.005 and see:  # only for those who may see balances
                warn = [f"⚠ That is more than the {money(abs(b))} {'they owe you' if sign > 0 else 'you owe them'}. The rest counts as an advance."]
            return [f"💵 {'Received from' if a['direction'] == 'received' else 'Paid to'} {a['party']}: {money(a['amount'])}"
                    f" ({'cash' if a['mode'] == 'cash' else 'bank / UPI'})"] + warn
    if k == "lock_books":
        return [f"🔒 Close the books up to {day_s(a['date'])}", "Nothing dated up to that day can be entered, changed or cancelled, until you open them again."] \
            if a["date"] else ["🔓 Open the books again", "Entries of every date can be changed."]
    if k == "shop_details":
        return [f"🏪 {a['name']}"] + [f"{t}: {a[f]}" for f, t in (("address", "Address"), ("phone", "Phone"), ("gstin", "GSTIN"), ("upi", "UPI ID"), ("terms", "Printed under the bill")) if a[f]] + \
            ([f"State: {STATES[a['state']]}"] if a["state"] in STATES else [])
    if k == "add_item":
        bits = [f"{lbl} {money(a[f])}" for f, lbl in (("buy_price", "buy"), ("sell_price", "sell")) if a.get(f)]
        bits += [f"GST {fmt(a['gst'])}%" if a.get("gst") else "", f"stock {qty_s(a['stock'])}" if a.get("stock") else "",
                 f"alert below {qty_s(a['low_alert'])}" if a.get("low_alert") else "", f"barcode {a['barcode']}" if a.get("barcode") else "", lots.name(a)]
        return [f"📦 New item: {a['name']} ({a['unit']})", " · ".join(b for b in bits if b)]
    if k == "expense":
        return [f"🧾 Expense: {a['category']} {money(a['amount'])} ({'cash' if a['mode'] == 'cash' else 'bank / UPI'})"]
    if k == "create_role":
        return [f"👥 New role \"{a['role']}\" that can:"] + ["• " + PERMS[p] for p in a["perms"]]
    if k in ("grant", "revoke"):
        return [f"👥 Role \"{a['role']}\" {'can now' if k == 'grant' else 'can no longer'}:"] + ["• " + PERMS[p] for p in a["perms"]]
    if k == "invite_user":
        return [f"👤 New user {a['username']}, role {a['role']}", "You get a temporary password to give them."]
    if k == "reset_password":
        return [f"👤 New temporary password for {a['username']}", "Their old password stops working."]
    if k == "set_role":
        return [f"👤 {a['username']}: " + (f"role {a['role']}" if a["role"] else "no access to the books")]
    if k == "add_column":
        return [f"➕ New column \"{a['column']}\" ({a['type']}) in {TABLES[a['table']]}"]
    if k == "set_perms":
        return [f"👥 Role \"{a['role']}\" can{':' if a['perms'] else ' do nothing'}"] + ["• " + PERMS[p] for p in a["perms"]]
    if k in ("cancel", "edit"):
        with db() as con:
            old = _as_action(con, a["table"], _live_row(con, a["table"], a["id"]))
            word = f"{a['table'][:-1]} #{a['id']}"
            rest = _siblings(con, a["table"], con.execute(f"SELECT * FROM {a['table']} WHERE id = ?", (a["id"],)).fetchone())
            if k == "cancel" and a.get("whole") and rest:
                return [f"↩ Cancel the whole bill of {old['party']}", _line(con, old)] + [_line(con, _as_action(con, a["table"], r)) for r in rest] + \
                       ["It stays visible in the history, marked as cancelled."]
            if k == "cancel":
                return [f"↩ Cancel {word}", _line(con, old), "It stays visible in the history, marked as cancelled."]
            return [f"✏ Change {word}", "Was: " + _line(con, old), "Now: " + _line(con, a["new"])] + \
                ([f"⚠ The {len(rest)} other item{'s' if len(rest) > 1 else ''} of this bill change too (same person, date and payment)."]
                 if rest and set(a["changes"]) & {"party", "date", "paid", "bank"} else [])
    if k in ("edit_item", "edit_party"):
        with db() as con:
            row = con.execute(f"SELECT * FROM {'items' if k == 'edit_item' else 'parties'} WHERE name = ?", (a["name"],)).fetchone()
            known = places.names(con)
        show = lambda f, v: money(v) if f in ("buy_price", "sell_price") else fmt(v) if isinstance(v, float) else (v or "none")  # noqa: E731
        return [f"✏ Change {a['name']}"] + [f"{ITEM_FIELDS.get(f, 'Phone')}: {show(f, row[{'new_name': 'name'}.get(f, f)])} → {show(f, v)}".replace("Phone: ", {"gstin": "GSTIN: ", "address": "Address: ", "state": "State code: ", "opening": "Opening balance: ", "new_name": "Name: "}.get(f, "Phone: "), 1)
                                             for f, v in a["changes"].items()] + \
            ([f"This is the stock of all places together. The difference goes to {known[0][1]}. To correct one place, count it under Godowns."] if "stock" in a["changes"] and len(known) > 1 else [])
    if k == "add_party":
        return [f"👤 New customer or supplier: {a['name']}"] + ([f"Phone: {a['phone']}"] if a["phone"] else []) + \
            ([f"GSTIN: {a['gstin']}"] if a.get("gstin") else []) + ([f"Address: {a['address']}"] if a.get("address") else []) + \
            ([f"State: {STATES[a['state']]}"] if a.get("state") else []) + \
            ([f"Opening balance: {money(abs(a['opening']))} {'they owe you' if a['opening'] > 0 else 'you owe them'}"] if a.get("opening") else [])
    if k == "delete":
        return [f"🗑 Delete {a['name']} from your {'items' if a['table'] == 'items' else 'people'}", "This can't be undone."]
    if k == "set_field":
        return [f"✏ {TABLES[a['table']]} #{a['id']}: {a['column']} = {a['value']}"]
    return [k]


# ── doing it ─────────────────────────────────────────────────────────────────────────────────────────────────
def _party_id(con, name):
    r = con.execute("SELECT id FROM parties WHERE name = ?", (name,)).fetchone()
    if r:
        return r["id"]
    return con.execute("INSERT INTO parties (name, created) VALUES (?, ?)", (name, int(time.time()))).lastrowid


def _audit(con, user, action, detail):
    con.execute("INSERT INTO audit (t, user, action, detail) VALUES (?, ?, ?, ?)",
                (int(time.time()), user["name"], action, json.dumps(detail, ensure_ascii=False)))


def _set_extra(con, table, row_id, extra):
    cols = _custom(con, table)
    for k, v in (extra or {}).items():
        if k in cols:  # only columns that exist (names checked when they were made)
            con.execute(f'UPDATE {table} SET "c_{k}" = ? WHERE id = ?', (v, row_id))


def _stock_moved(con, item_id, qty, rate, kind, user, now, place=0, lot=None):
    """A stock count that changed without a sale or purchase. rate None: at what the goods cost on average."""
    rid = con.execute("INSERT INTO adjustments (date, item_id, qty, rate, kind, by_user, created, place) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                      (today(), item_id, qty, rate, kind, user["name"], now, place)).lastrowid
    lots.put(con, "adjustments", rid, lot or {})


ENTERS = {"purchase", "sale", "add_item", "payment", "expense", "edit", "edit_item", "add_party", "edit_party", "delete", "bill", "transfer",
          "add_place", "edit_place", "delete_place", "move_stock", "count_stock", "add_bank", "edit_bank", "delete_bank",
          "quote", "edit_quote", "close_quote", "quote_sale", "throw_out"}


def _set_bank(con, table, rid, a):
    if a.get("bank") and (a.get("paid") or a.get("mode")) == "bank":
        con.execute(f"UPDATE {table} SET bank = ? WHERE id = ?", (banks.find(con, a["bank"])[0], rid))


def _save(con, a, user, now, bill=None):
    """Write one checked action, inside the caller's transaction (an import saves all its rows or none).
    bill: (bill number, invoice number) for one more item of a bill that is there already."""
    k = a["action"]
    if a.get("date"):
        _open(con, a["date"])
    if k in ("quote", "edit_quote", "close_quote"):
        return quotes.save(con, a, user, now)
    if k == "quote_sale":
        quotes.must_be_open(con, a["id"])  # again, inside the lock: two people may press it together
        out = _save(con, a["sale"], user, now)
        con.execute("UPDATE quotes SET bill = ? WHERE id = ?", (out["bill"], a["id"]))
        _audit(con, user, k, {"id": a["id"], "bill": out["bill"]})
        return out
    if k == "bill":
        outs, at = [], None
        for x in a["lines"]:
            outs.append(_save(con, x, user, now, at))
            if at is None:
                r = con.execute(f"SELECT * FROM {a['kind']}s WHERE id = ?", (outs[0]["id"],)).fetchone()
                at = (r["bill"], r["inv"] if a["kind"] == "sale" else None)
        total = r2(sum(x["total"] for x in outs))
        n = len(outs)
        return {"id": outs[0]["id"], "bill": outs[0]["bill"], "text": f"✅ Saved {a['kind']} #{outs[0]['id']}" + (f" to #{outs[-1]['id']}" if n > 1 else "")
                + f": {n} item{'s' if n > 1 else ''}, total {money(total)}."}
    if k in ("purchase", "sale"):
        table, back = k + "s", -1 if a.get("back") else 1
        item, gst_rate, amount, gst, total = _trade_numbers(con, a)
        if not item:
            con.execute("INSERT INTO items (name, unit, buy_price, sell_price, gst, created) VALUES (?, ?, ?, ?, ?, ?)",
                        (a["item"], a.get("unit") or "pcs", a["rate"] if k == "purchase" else 0,
                         a["rate"] if k == "sale" else 0, gst_rate, now))
            item = _item_row(con, a["item"])
        rid = con.execute(f"INSERT INTO {table} (date, party_id, item_id, qty, rate, amount, gst_rate, gst, total, paid, "
                          "note, by_user, created, is_return) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                          (a["date"], _party_id(con, a["party"]), item["id"], back * a["qty"], a["rate"], back * amount, gst_rate,
                           back * gst, back * total, a["paid"], a["note"], user["name"], now, int(back < 0))).lastrowid
        con.execute(f"UPDATE {table} SET bill = ? WHERE id = ?", (bill[0] if bill else rid, rid))
        if a.get("place"):
            con.execute(f"UPDATE {table} SET place = ? WHERE id = ?", (places.find(con, a["place"])[0], rid))
        _set_bank(con, table, rid, a)
        if a.get("batch", lots.NONE) != lots.NONE and not a.get("expiry"):  # a file that gives the batch only
            a["expiry"] = (lots.find(con, item["id"], a["batch"]) or {"expiry": ""})["expiry"] if k == "sale" or back < 0 else ""
        lots.put(con, table, rid, a)
        first = _against(con, a) if k == "sale" and back < 0 else None
        if first:
            con.execute("UPDATE sales SET against = ? WHERE id = ?", (first["id"], rid))
        if a.get("disc"):
            con.execute("UPDATE sales SET disc = ? WHERE id = ?", (a["disc"], rid))
        if k == "sale" and back > 0:  # invoice numbers run 1, 2, 3 … in each financial year; a number is never used twice
            y = int(fin_year(a["date"])[:4])
            inv = bill[1] if bill and bill[1] else (con.execute("SELECT MAX(inv) FROM sales WHERE date BETWEEN ? AND ?",
                                                                (f"{y}-04-01", f"{y + 1}-03-31")).fetchone()[0] or 0) + 1
            con.execute("UPDATE sales SET inv = ? WHERE id = ?", (inv, rid))
        con.execute("UPDATE items SET stock = ROUND(stock + ?, 6) WHERE id = ?", (back * (a["qty"] if k == "purchase" else -a["qty"]), item["id"]))
        if k == "purchase" and back > 0:
            con.execute("UPDATE items SET buy_price = ? WHERE id = ?", (a["rate"], item["id"]))
        _set_extra(con, table, rid, a.get("extra"))
        _audit(con, user, k, dict(a, id=rid, total=total))
        item = _item_row(con, a["item"])
        return {"id": rid, "bill": bill[0] if bill else rid, "total": total,
                "text": f"✅ Saved {k}{' return' if back < 0 else ''} #{rid}: total {money(total)}. {item['name']} stock now "
                        f"{qty_s(item['stock'])} {item['unit']}."}
    if k in ("add_bank", "edit_bank", "delete_bank"):
        _check_bank(con, a)  # again, inside the lock
        if k == "add_bank":
            i = con.execute("INSERT INTO banks (name, created) VALUES (?, ?)", (a["name"], now)).lastrowid
            if a.get("opening"):
                _open(con, today())
                con.execute("INSERT INTO transfers (date, src, dst, amount, note, by_user, created) VALUES (?, 'owner', ?, ?, 'Opening balance', ?, ?)",
                            (today(), f"bank:{i}", a["opening"], user["name"], now))
        else:
            i = banks.find(con, a["name"])[0]
            if k == "delete_bank":
                con.execute("DELETE FROM banks WHERE id = ?", (i,))
            elif i:
                con.execute("UPDATE banks SET name = ? WHERE id = ?", (a["new_name"], i))
            else:
                con.execute("INSERT OR REPLACE INTO settings VALUES ('main_bank', ?)", (a["new_name"],))
        _audit(con, user, k, a)
        return {"text": {"add_bank": f"✅ Added {a['name']}.", "edit_bank": f"✅ {a['name']} is now called {a.get('new_name')}.", "delete_bank": f"✅ Deleted {a['name']}."}[k]}
    if k in ("add_place", "edit_place", "delete_place"):
        _check_place(con, a)  # again, inside the lock
        if k == "add_place":
            con.execute("INSERT INTO places (name, created) VALUES (?, ?)", (a["name"], now))
        else:
            i = places.find(con, a["name"])[0]
            if k == "delete_place":
                con.execute("DELETE FROM places WHERE id = ?", (i,))
            elif i:
                con.execute("UPDATE places SET name = ? WHERE id = ?", (a["new_name"], i))
            else:
                con.execute("INSERT OR REPLACE INTO settings VALUES ('main_place', ?)", (a["new_name"],))
        _audit(con, user, k, a)
        return {"text": {"add_place": f"✅ Added {a['name']}.", "edit_place": f"✅ {a['name']} is now called {a.get('new_name')}.", "delete_place": f"✅ Deleted {a['name']}."}[k]}
    if k == "move_stock":
        item = _same(con, "items", a["item"], "item")
        src, dst = places.find(con, a["src"])[0], places.find(con, a["dst"])[0]
        rid = con.execute("INSERT INTO moves (date, item_id, qty, src, dst, note, by_user, created) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                          (a["date"], item["id"], a["qty"], src, dst, a["note"], user["name"], now)).lastrowid
        _audit(con, user, k, dict(a, id=rid))
        have = places.stock(con, item["id"])
        return {"id": rid, "text": f"✅ Moved {qty_s(a['qty'])} {item['unit']} {item['name']}. Now {a['src']} has {qty_s(have.get((item['id'], src), 0))}, {a['dst']} has {qty_s(have.get((item['id'], dst), 0))}."}
    if k == "throw_out":
        _open(con, today())
        item = _same(con, "items", a["item"], "item")
        _stock_moved(con, item["id"], -a["qty"], None, "count", user, now, places.find(con, a["place"])[0] if a.get("place") else 0, a)
        con.execute("UPDATE items SET stock = ROUND(stock - ?, 6) WHERE id = ?", (a["qty"], item["id"]))
        _audit(con, user, k, a)
        return {"text": f"✅ Took {qty_s(a['qty'])} {item['unit']} {item['name']} out of the stock."}
    if k == "count_stock":
        _open(con, today())
        i, name = places.find(con, a["place"])
        have, n = places.stock(con), 0
        for x in a["lines"]:
            item = _same(con, "items", x["item"], "item")
            diff = round(x["qty"] - have.get((item["id"], i), 0), 6)
            if abs(diff) > 1e-9:
                n += 1
                _stock_moved(con, item["id"], diff, None, "count", user, now, i)
                con.execute("UPDATE items SET stock = ROUND(stock + ?, 6) WHERE id = ?", (diff, item["id"]))
        _audit(con, user, k, dict(a, changed=n))
        return {"text": f"✅ Counted {len(a['lines'])} item{'s' if len(a['lines']) > 1 else ''} in {name}: {n} corrected."}
    if k == "transfer":
        for f in ("src", "dst"):
            if a[f] not in ledger.BUILT_IN and not banks.get(con, a[f]) and not _own_account(con, a[f]):
                if not a.get("group"):
                    raise ValueError(f"There is no account called \"{a[f]}\" yet.")
                con.execute("INSERT INTO own_accounts (name, grp, created) VALUES (?, ?, ?)", (a[f], a["group"], now))
        rid = con.execute("INSERT INTO transfers (date, src, dst, amount, note, by_user, created) VALUES (?, ?, ?, ?, ?, ?, ?)",
                          (a["date"], banks.code(con, a["src"]), banks.code(con, a["dst"]), a["amount"], a["note"], user["name"], now)).lastrowid
        _set_extra(con, "transfers", rid, a.get("extra"))
        _audit(con, user, k, dict(a, id=rid))
        return {"id": rid, "text": f"✅ Saved transfer #{rid}: {transfer_words(con, a['src'], a['dst'])}, {money(a['amount'])}."}
    if k == "add_item":
        if _item_row(con, a["name"]):
            raise ValueError(f"\"{a['name']}\" is already in your items.")
        lots.free(con, a.get("barcode"))
        rid = con.execute("INSERT INTO items (name, unit, buy_price, sell_price, gst, stock, low_alert, created, hsn, barcode) "
                          "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                          (a["name"], a["unit"], a.get("buy_price", 0), a.get("sell_price", 0), a.get("gst", 0),
                           a.get("stock", 0), a.get("low_alert", 0), now, a.get("hsn", ""), a.get("barcode", ""))).lastrowid
        if a.get("stock"):
            _open(con, today())
            _stock_moved(con, rid, a["stock"], a.get("buy_price", 0), "opening", user, now, 0, a)
        _set_extra(con, "items", rid, a.get("extra"))
        _audit(con, user, k, dict(a, id=rid))
        return {"id": rid, "text": f"✅ Added item {a['name']}."}
    if k == "payment":
        rid = con.execute("INSERT INTO payments (date, party_id, direction, amount, mode, note, by_user, created) "
                          "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (a["date"], _party_id(con, a["party"]), a["direction"],
                                                              a["amount"], a["mode"], a["note"], user["name"], now)).lastrowid
        _set_bank(con, "payments", rid, a)
        _set_extra(con, "payments", rid, a.get("extra"))
        _audit(con, user, k, dict(a, id=rid))
        return {"id": rid, "text": f"✅ Saved payment #{rid}." + (" " + balance_line(con, a["party"]) if "reports.view" in perms_of(user) else "")}
    if k == "expense":
        rid = con.execute("INSERT INTO expenses (date, category, amount, mode, note, by_user, created) "
                          "VALUES (?, ?, ?, ?, ?, ?, ?)", (a["date"], a["category"], a["amount"], a["mode"], a["note"],
                                                           user["name"], now)).lastrowid
        _set_bank(con, "expenses", rid, a)
        _set_extra(con, "expenses", rid, a.get("extra"))
        _audit(con, user, k, dict(a, id=rid))
        return {"id": rid, "text": f"✅ Saved expense #{rid}: {a['category']} {money(a['amount'])}."}
    if k == "edit":
        row = _live_row(con, a["table"], a["id"])
        rest, shared = _siblings(con, a["table"], row), {f: v for f, v in a["changes"].items() if f in ("party", "date", "paid", "bank")}
        at = None
        if a["table"] in ("sales", "purchases"):
            moved = a["table"] == "sales" and fin_year(a["new"]["date"]) != fin_year(row["date"])  # another year has its own numbers
            at = (row["bill"], None if moved else row["inv"] if a["table"] == "sales" else None)
        _cancel(con, a, user, now)
        out = _save(con, a["new"], user, now, at)
        for r in rest if shared else []:
            new = _clean(dict(_as_action(con, a["table"], r), **shared))
            _cancel(con, {"table": a["table"], "id": r["id"]}, user, now)
            inv = con.execute("SELECT inv FROM sales WHERE id = ?", (out["id"],)).fetchone()["inv"] if a["table"] == "sales" else None
            _save(con, new, user, now, (row["bill"], inv))
        _audit(con, user, k, {"table": a["table"], "id": a["id"], "new_id": out["id"], "changes": a["changes"]})
        return {"id": out["id"], "text": f"✅ Changed {a['table'][:-1]} #{a['id']}: the corrected one is #{out['id']}."}
    if k == "add_party":
        rid = _party_id(con, a["name"])
        if a.get("opening"):
            _open(con, "2000-01-01")
        con.execute("UPDATE parties SET phone = ?, gstin = ?, opening = ?, address = ?, state = ? WHERE id = ?",
                    (a["phone"], a.get("gstin", ""), a.get("opening", 0), a.get("address", ""), a.get("state", ""), rid))
        _audit(con, user, k, dict(a, id=rid))
        return {"id": rid, "text": f"✅ Added {a['name']}."}
    if k in ("edit_item", "edit_party"):
        table = "items" if k == "edit_item" else "parties"
        row = _same(con, table, a["name"], "item" if k == "edit_item" else "customer or supplier")
        lots.free(con, a["changes"].get("barcode"), row["id"])
        cols = {{"new_name": "name"}.get(f, f): v for f, v in a["changes"].items()}  # names come from ITEM_FIELDS / phone
        con.execute(f"UPDATE {table} SET {', '.join(c + ' = ?' for c in cols)} WHERE id = ?", (*cols.values(), row["id"]))
        if k == "edit_item" and "stock" in cols and abs(cols["stock"] - row["stock"]) > 1e-9:
            _open(con, today())
            _stock_moved(con, row["id"], round(cols["stock"] - row["stock"], 6), None, "count", user, now)
        _audit(con, user, k, {"name": a["name"], "before": {c: row[c] for c in cols}, "after": cols})
        return {"id": row["id"], "text": f"✅ Changed {a['name']}."}
    if k == "delete":
        row = _same(con, a["table"], a["name"], "entry")
        con.execute(f"DELETE FROM {a['table']} WHERE id = ?", (row["id"],))
        if a["table"] == "items":
            con.execute("DELETE FROM adjustments WHERE item_id = ?", (row["id"],))
            con.execute("DELETE FROM moves WHERE item_id = ?", (row["id"],))
        _audit(con, user, k, {"table": a["table"], "row": dict(row)})
        return {"text": f"✅ Deleted {a['name']}."}
    raise ValueError("Nothing to do.")


def do(a, user, limit=200):
    """Carry out a checked action → {"text": plain answer, "id"?: new entry}. Read-only actions just answer."""
    a = check(a, user)
    k = a["action"]
    if k in READ_ONLY:
        if k == "export_report":
            if a["kind"] not in ACCOUNT_REPORTS or "reports.view" not in perms_of(user):
                raise PermissionError("You may not export this report.")
            return {"text": "Your report is ready as an Excel file.", "download": "/api/books/export?" + urllib.parse.urlencode(
                {"report": a["kind"], "from": a["from"], "to": a["to"], **({"account": a["account"]} if "account" in a else {})})}
        if k == "export":
            lists = may_export(user)
            if not lists:
                raise PermissionError("There is nothing you may export.")
            name = "everything you may see" if a["table"] == "all" else TABLES[a["table"]].lower()
            return {"text": f"Your file is ready: {name}, {'Excel' if a['format'] == 'xlsx' else 'CSV'}.",
                    "download": f"/api/books/export?table={a['table']}&format={a['format']}"}
        return {"text": stock_text(a.get("item"), bool(perms_of(user) & {"items.edit", "reports.view"})) if k == "stock" else report(a, limit)}
    now = int(time.time())
    with _lock, db() as con:
        if k in ENTERS:
            return _save(con, a, user, now)
        if k == "create_role":
            con.execute("INSERT INTO roles VALUES (?, ?, ?, ?)", (a["role"], json.dumps(a["perms"]), user["name"], now))
            _audit(con, user, k, a)
            return {"text": f"✅ Role \"{a['role']}\" made. Create a user with: \"add user ravi as {a['role']}\"."}
        if k == "set_perms":
            con.execute("UPDATE roles SET perms = ? WHERE name = ?", (json.dumps(a["perms"]), a["role"]))
            _audit(con, user, k, a)
            return {"text": f"✅ Role \"{a['role']}\" saved."}
        if k in ("grant", "revoke"):
            have = set(json.loads(con.execute("SELECT perms FROM roles WHERE name = ?", (a["role"],)).fetchone()["perms"]))
            have = have | set(a["perms"]) if k == "grant" else have - set(a["perms"])
            con.execute("UPDATE roles SET perms = ? WHERE name = ?", (json.dumps(sorted(have)), a["role"]))
            _audit(con, user, k, a)
            return {"text": f"✅ Role \"{a['role']}\" can now: " + (", ".join(PERMS[p] for p in sorted(have)) or "nothing")}
    if k in ("invite_user", "reset_password"):  # the password is in this answer only: not in the log, not in the books
        password = accounts.give_password(a["username"], new=k == "invite_user")
        with _lock, db() as con:
            if k == "invite_user":
                con.execute("INSERT OR REPLACE INTO user_roles VALUES (?, ?)", (a["username"], a["role"]))
            _audit(con, user, k, a)
        return {"login": {"username": a["username"], "password": password},
                "text": f"✅ {a['username']} can log in now.\n\nUsername: **{a['username']}**\nTemporary password: **{password}**\n\n"
                        f"Give both to them. At the first login they choose their own password. It works for {accounts.TEMP_DAYS} "
                        "days and is shown only now."}
    with _lock, db() as con:
        if k == "set_role":
            if a["role"]:
                con.execute("INSERT OR REPLACE INTO user_roles VALUES (?, ?)", (a["username"], a["role"]))
            else:
                con.execute("DELETE FROM user_roles WHERE username = ?", (a["username"],))
            _audit(con, user, k, a)
            return {"text": f"✅ {a['username']}: " + (f"role {a['role']}." if a["role"] else "no access to the books.")}
        if k in ("lock_books", "shop_details"):
            key, value = ("closed_to", a["date"]) if k == "lock_books" else ("shop", json.dumps({f: a[f] for f in SHOP_FIELDS}))
            con.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, value))
            _audit(con, user, k, a)
            return {"text": "✅ Saved. Your invoices carry these details." if k == "shop_details" else
                    f"✅ The books are closed up to {day_s(a['date'])}." if a["date"] else "✅ The books are open again."}
        if k == "add_column":
            if a["column"] in _custom(con, a["table"]):
                raise ValueError(f"{TABLES[a['table']]} already has a \"{a['column']}\" column.")
            sql_type = {"text": "TEXT", "number": "REAL", "date": "TEXT"}[a["type"]]
            # names are checked by COLUMN (letters, digits, _) and the table by TABLES: safe to put in SQL
            con.execute(f'ALTER TABLE {a["table"]} ADD COLUMN "c_{a["column"]}" {sql_type}')
            con.execute("INSERT INTO custom_columns VALUES (?, ?, ?, ?, ?)", (a["table"], a["column"], a["type"],
                                                                             user["name"], now))
            _audit(con, user, k, a)
            return {"text": f"✅ {TABLES[a['table']]} now has a \"{a['column']}\" column."}
        if k == "cancel":
            rest = _siblings(con, a["table"], _live_row(con, a["table"], a["id"])) if a.get("whole") else []
            out = _cancel(con, a, user, now)
            for r in rest:
                _cancel(con, {"table": a["table"], "id": r["id"]}, user, now)
            return dict(out, text=f"✅ Cancelled the whole bill, {len(rest) + 1} items.") if rest else out
        if k == "set_field":
            cols = _custom(con, a["table"])
            base = {"items": ("unit", "buy_price", "sell_price", "gst", "low_alert"), "parties": ("phone",)}.get(a["table"], ("note",))
            if a["column"] in cols:
                col = f'"c_{a["column"]}"'
            elif a["column"] in base:
                col = a["column"]
            else:
                raise ValueError(f"{TABLES[a['table']]} has no \"{a['column']}\" column you can change.")
            if not con.execute(f"SELECT 1 FROM {a['table']} WHERE id = ?", (a["id"],)).fetchone():
                raise ValueError(f"No entry #{a['id']} in {TABLES[a['table']]}.")
            con.execute(f"UPDATE {a['table']} SET {col} = ? WHERE id = ?", (a["value"], a["id"]))
            _audit(con, user, k, a)
            return {"text": f"✅ {TABLES[a['table']]} #{a['id']}: {a['column']} saved."}
    raise ValueError("Nothing to do.")


def _cancel(con, a, user, now):
    t, rid = a["table"], a["id"]
    r = _live_row(con, t, rid)
    _open(con, r["date"])
    cols = [c for c in r.keys() if c not in ("id", "cancels", "cancelled", "created", "by_user")]
    vals = [(-r[c] if c in ("qty", "amount", "gst", "total") and r[c] is not None else r[c]) for c in cols]
    new = con.execute(f"INSERT INTO {t} ({', '.join(cols)}, cancels, by_user, created) VALUES "
                      f"({', '.join('?' * len(cols))}, ?, ?, ?)", vals + [rid, user["name"], now]).lastrowid
    con.execute(f"UPDATE {t} SET cancelled = 1 WHERE id = ?", (rid,))
    if t in ("purchases", "sales"):
        con.execute("UPDATE items SET stock = ROUND(stock - ?, 6) WHERE id = ?", (r["qty"] if t == "purchases" else -r["qty"], r["item_id"]))
    _audit(con, user, "cancel", {"table": t, "id": rid, "reverse_id": new})
    return {"id": new, "text": f"✅ Cancelled {t[:-1]} #{rid} (reverse entry #{new})."}


# ── answers: stock and reports ───────────────────────────────────────────────────────────────────────────────
def stock_worth(con):
    """Item id → what its stock is worth at average cost."""
    return {k: v[1] for k, v in ledger.in_stock(con).items()}


_soon = []


def get_ready(wait=3.0):
    """Works out the reports in the background, so the next one opens at once (server.py calls it after each change)."""
    def work():
        try:
            with db() as con:
                ledger.in_stock(con)
        except Exception:
            pass  # the report itself will say what is wrong
    while _soon:
        _soon.pop().cancel()  # many entries in a row: once, after the last one
    t = threading.Timer(wait, work)
    t.daemon = True
    _soon.append(t)
    t.start()


def stock_text(item=None, costs=True):
    with db() as con:
        rows = con.execute("SELECT * FROM items" + (" WHERE name = ?" if item else "") + " ORDER BY name",
                           (item,) if item else ()).fetchall()
        if not rows:
            return f"\"{item}\" is not in your items yet." if item else "No items yet. Add one: \"add item rice, bag\"."
        lines, worth = ["📦 **Stock**"], stock_worth(con) if costs else {}
        known, have = places.names(con), places.stock(con)
        for r in rows:
            where = " · ".join(f"{n} {qty_s(have.get((r['id'], i), 0))}" for i, n in known if have.get((r["id"], i))) if len(known) > 1 else ""
            warn = " ⚠ low" if r["low_alert"] and r["stock"] <= r["low_alert"] else ""
            lines.append(f"- {r['name']}: **{qty_s(r['stock'])} {r['unit']}**{f' (worth {money(worth.get(r[0], 0))})' if costs else ''}{f' ({where})' if where else ''}{warn}")
        if len(rows) > 1 and costs:
            lines.append(f"\nTotal stock value: **{money(r2(sum(worth.get(r[0], 0) for r in rows)))}** (at average buying price)")
    return "\n".join(lines)


def balances(con, party_id=None):
    """Person id → balance. Positive: they owe you. Negative: you owe them."""
    one = " AND party_id = :p" if party_id else ""
    out = {r[0]: r[1] or 0 for r in con.execute("SELECT id, opening FROM parties" + (" WHERE id = :p" if party_id else ""), {"p": party_id})}
    for sql in (f"SELECT party_id, SUM(total) FROM sales WHERE paid = 'credit'{one} GROUP BY party_id",
                f"SELECT party_id, -SUM(total) FROM purchases WHERE paid = 'credit'{one} GROUP BY party_id",
                f"SELECT party_id, SUM(CASE direction WHEN 'received' THEN -amount ELSE amount END) FROM payments WHERE 1{one} GROUP BY party_id"):
        for pid, x in con.execute(sql, {"p": party_id}):
            out[pid] = out.get(pid, 0) + (x or 0)
    return {k: r2(v) for k, v in out.items()}


def balance_of(con, party_id):
    return balances(con, party_id).get(party_id, 0)


def _balance_named(con, name):
    r = con.execute("SELECT id FROM parties WHERE name = ?", (name,)).fetchone()
    return balance_of(con, r["id"]) if r else 0


def money_now(con, to=None):
    """(cash in hand, money in the bank) at the end of a day."""
    out = {}
    for sql in ("SELECT paid, SUM(total) FROM sales WHERE date <= ? GROUP BY paid", "SELECT paid, -SUM(total) FROM purchases WHERE date <= ? GROUP BY paid",
                "SELECT mode, SUM(CASE direction WHEN 'received' THEN amount ELSE -amount END) FROM payments WHERE date <= ? GROUP BY mode",
                "SELECT mode, -SUM(amount) FROM expenses WHERE date <= ? GROUP BY mode", "SELECT dst, SUM(amount) FROM transfers WHERE date <= ? GROUP BY dst",
                "SELECT src, -SUM(amount) FROM transfers WHERE date <= ? GROUP BY src"):
        for k, x in con.execute(sql, (to,)) if to else con.execute(sql.replace("WHERE date <= ? ", "")):  # all of it: no looking up day by day
            k = "bank" if str(k).startswith("bank:") else k
            out[k] = out.get(k, 0) + (x or 0)
    return r2(out.get("cash", 0)), r2(out.get("bank", 0))


def balance_line(con, name):
    return balance_words(name, _balance_named(con, name))


def _cash(con, frm, to):
    """Money that really came in and went out (credit sales and purchases are not money yet)."""
    s = lambda sql: con.execute(sql + " AND date BETWEEN ? AND ?", (frm, to)).fetchone()[0] or 0  # noqa: E731
    return (s("SELECT SUM(total) FROM sales WHERE paid != 'credit'")
            + s("SELECT SUM(amount) FROM payments WHERE direction = 'received'")
            + s("SELECT SUM(amount) FROM transfers WHERE (dst IN ('cash', 'bank') OR dst " + banks.LIKE + ") AND NOT (src IN ('cash', 'bank') OR src " + banks.LIKE + ")"),
            s("SELECT SUM(total) FROM purchases WHERE paid != 'credit'")
            + s("SELECT SUM(amount) FROM payments WHERE direction = 'paid'") + s("SELECT SUM(amount) FROM expenses WHERE 1")
            + s("SELECT SUM(amount) FROM transfers WHERE (src IN ('cash', 'bank') OR src " + banks.LIKE + ") AND NOT (dst IN ('cash', 'bank') OR dst " + banks.LIKE + ")"))


def _statement(con, name):
    """One person: the balance, then their latest entries."""
    p = con.execute("SELECT id, name FROM parties WHERE name = ?", (name,)).fetchone()
    if not p:
        return f"\"{name}\" is not in your people yet."
    rows = []
    for t in ("sales", "purchases", "payments"):
        for r in con.execute(f"SELECT * FROM {t} WHERE party_id = ? AND COALESCE(cancelled, 0) = 0 AND cancels IS NULL ORDER BY date DESC, id DESC LIMIT 10", (p["id"],)):
            if t == "payments":
                text = ("Paid you " if r["direction"] == "received" else "You paid ") + money(r["amount"])
            else:
                i = con.execute("SELECT name, unit FROM items WHERE id = ?", (r["item_id"],)).fetchone()
                verb = ("Gave back" if t == "sales" else "Took back") if r["is_return"] else "Bought" if t == "sales" else "Sold you"
                text = (f"{verb} {qty_s(abs(r['qty']))} {i['unit']} {i['name']}, {money(abs(r['total']))}"
                        f" ({'on credit' if r['paid'] == 'credit' else 'paid'})")
            rows.append((r["date"], r["created"], f"- {day_s(r['date'])}: {text}"))
    rows.sort(reverse=True)
    return "\n".join([f"🤝 **{p['name']}**", balance_line(con, p["name"]), ""] + ([x[2] for x in rows[:10]] or ["No entries yet."]))


def _account(con, name):
    """What a ledger is asked for → (account key, its name). An item gives ("item", id)."""
    low = name.strip().lower()
    b = banks.get(con, low)
    if b:
        return ("bank", b[0]) if b[0] else "bank", b[1]
    for k, n in ledger.names(con).items():
        if not isinstance(k, tuple) and low in (k, n.lower()):
            return k, n
    for key, table in (("party", "parties"), ("own", "own_accounts"), ("item", "items")):
        r = con.execute(f"SELECT id, name FROM {table} WHERE name = ?", (name.strip(),)).fetchone()
        if r:
            return (key, r["id"]), r["name"]
    if con.execute("SELECT 1 FROM expenses WHERE category = ? COLLATE NOCASE", (low,)).fetchone():
        return ("expense", low), name.strip().capitalize()
    raise ValueError(f"There is no account called \"{name}\". Try cash, bank, a person, an item or an expense.")


def table_report(con, a):
    """The reports that are tables → {"title", "period", "cols": [(title, type)], "rows", "notes"}. A row that starts with
    "=" is a total, with "#" a heading."""
    kind, frm, to = a["kind"], a["from"], a["to"]
    out = {"period": f"as on {day_s(to)}" if kind in ("balance_sheet", "trial_balance", "overdue") else
           f"up to {day_s(to)}" if frm < "2000" else day_s(frm) if frm == to else f"{day_s(frm)} to {day_s(to)}", "notes": []}
    if kind == "profit":
        known, p = ledger.names(con), ledger.profit(con, frm, to)
        name = lambda k: ledger.label(k, known)  # noqa: E731
        rows = [["Sales (without GST)", p["sales"]], ["Cost of goods sold", p["cost"]], ["=Gross profit", p["gross"]]]
        rows += [[name(k), -v] for k, v in p["income"].items()]
        if abs(p["stock_gap"]) >= 0.005:
            rows.append(["Stock lost (count corrected)" if p["stock_gap"] > 0 else "Stock found (count corrected)", abs(p["stock_gap"])])
        rows += [["#Expenses"]] * bool(p["expenses"]) + sorted(([name(k), v] for k, v in p["expenses"].items()), key=lambda r: -r[1])
        rows += [["=Expenses in all", r2(sum(p["expenses"].values()))], ["=Net profit" if p["net"] >= 0 else "=Net loss", abs(p["net"])]]
        return dict(out, title="Profit and loss", cols=[("", "text"), ("Amount", "money")], rows=rows, notes=["Cost = moving average buying price of each item."])
    if kind == "balance_sheet":
        b = ledger.balance_sheet(con, to)
        rows = [["#What you own"]] + b["own"] + [["=Total", b["own_total"]], ["#Where it came from"]] + b["owe"] + [["=Total", b["owe_total"]]]
        if b["own"] and b["own"][0][0] == "Cash" and b["own"][0][1] < 0:
            out["notes"].append("Cash is below zero: the cash you started with is missing. Type: opening cash 20000")
        return dict(out, title="Balance sheet", cols=[("", "text"), ("Amount", "money")], rows=rows)
    if kind == "trial_balance":
        rows = ledger.trial_balance(con, to)
        return dict(out, title="Trial balance", cols=[("Account", "text"), ("Debit", "money"), ("Credit", "money")],
                    rows=rows + [["=Total", r2(sum(r[1] or 0 for r in rows)), r2(sum(r[2] or 0 for r in rows))]])
    if kind == "overdue":
        rows = [[x or None for x in r] for r in ledger.overdue(con, to)]
        sums = [r2(sum(r[n] or 0 for r in rows)) or None for n in range(1, 6)]
        return dict(out, title="Money to collect, by age", cols=[("Customer", "text"), ("0-30 days", "money"), ("31-60", "money"), ("61-90", "money"),
                                                                 ("Over 90", "money"), ("Total", "money")],
                    rows=rows + [["=Total"] + sums] if rows else [], notes=["Money received settles the oldest sale first."] if rows else [])
    if kind == "gst":
        both, got, paid = ledger.gst(con, frm, to, state_of(shop(con)))
        rows = []
        for t, head in (("sales", "#On sales"), ("purchases", "#On purchases")):
            rows += [[head]] + [[f"{fmt(r[0])}%"] + [x or None for x in r[1:]] for r in both[t]] + [["=Total"] + [r2(sum(r[n] for r in both[t])) for n in range(1, 5)]]
        rows += [["#Result"], ["Collected on sales", None, None, None, got], ["Paid on purchases", None, None, None, paid],
                 ["=To pay" if got >= paid else "=Credit carried forward", None, None, None, r2(abs(got - paid))]]
        return dict(out, title="GST", cols=[("Rate", "text"), ("Taxable", "money"), ("CGST", "money"), ("SGST", "money"), ("IGST / total", "money")], rows=rows,
                    notes=["IGST is used when the customer or supplier is in another state (by GSTIN or address). Check with your accountant before filing."])
    acc, name = _account(con, a["account"])
    goods = isinstance(acc, tuple) and acc[0] == "item"
    start, rows, end = (ledger.item_ledger(con, acc[1], frm, to) if goods else ledger.ledger(con, acc, frm, to))
    money_book = acc in ("cash", "bank") or acc[0] == "bank"
    title = "Cash book" if acc == "cash" else "Bank book" + ("" if name == "Bank" else f", {name}") if money_book else f"Ledger of {name}"
    kinds, t = (("qty",) * 3, ("In", "Out", "Left")) if goods else (("money",) * 3, ("In", "Out", "Balance") if money_book else ("Debit", "Credit", "Balance"))
    rows = [[r[0], r[1] + (f", {r[2]}" if not goods and r[2] else "")] + r[(2 if goods else 3):] for r in rows]
    if isinstance(acc, tuple) and acc[0] == "party":
        out["notes"].append("Balance: " + (balance_words(name, end)))
    return dict(out, title=title, cols=[("Date", "date"), ("Entry", "text")] + list(zip(t, kinds)),
                rows=[["", "#Balance before" if start else "#Start", None, None, start]] + rows + [["", "=Balance now" if to >= today() else "=Balance", None, None, end]])


def balance_words(name, b):
    if abs(b) < 0.005:
        return f"{name}: nothing pending."
    return f"{name} owes you {money(b)}." if b > 0 else f"You owe {name} {money(-b)}."


def table_text(r, limit=200):
    """A table report as text for the chat and the page: a Markdown table."""
    cell = lambda v, t: "" if v is None else day_s(v) if t == "date" and v else money(v) if t == "money" else qty_s(v) if t == "qty" else str(v)  # noqa: E731
    esc = lambda x: x.replace("|", "/").replace("\n", " ")  # noqa: E731
    if not r["rows"]:
        return f"**{r['title']}** ({r['period']})\nNothing to show."
    rows, cut = r["rows"], 0
    if len(rows) > limit + 2:  # a long ledger: its last part, the balances before it stay in the running balance
        cut = len(rows) - limit - 1
        rows = rows[:1] + rows[-limit:]
    lines = [f"**{r['title']}** ({r['period']})", "| " + " | ".join(t for t, _ in r["cols"]) + " |", "|" + "---|" * len(r["cols"])]
    for row in rows:
        mark = next((str(x)[0] for x in row[:2] if isinstance(x, str) and x[:1] in "#=" and x), "")
        out = [esc(cell(v.lstrip("#=") if isinstance(v, str) else v, t)) for v, (_, t) in zip(row + [None] * (len(r["cols"]) - len(row)), r["cols"])]
        lines.append("| " + " | ".join(f"**{x}**" if mark and x else x for x in out) + " |")
    notes = ([f"The first {cut} entries are not shown here. Export the report to get them all."] if cut else []) + r["notes"]
    return "\n".join(lines + [f"_{n}_" for n in notes])


def report(a, limit=200):
    kind, frm, to = a["kind"], a["from"], a["to"]
    period = day_s(frm) if frm == to else "all so far" if frm == "0001-01-01" else f"{day_s(frm)} to {day_s(to)}"
    with db() as con:
        if kind in ACCOUNT_REPORTS:
            return table_text(table_report(con, a), limit)
        if kind == "money":
            cash, bank = money_now(con)
            return "\n".join(["💵 **Your money now**", f"- Cash in hand: {money(cash)}", f"- In the bank: {money(bank)}"] + ([f"- {n}: {money(x)}" for n, x in banks.balances(con)] if len(banks.names(con)) > 1 else []) + [f"- **Together: {money(cash + bank)}**"]
                             + (["", "_Below zero means the money you started with is missing. Type: opening cash 20000_"] if min(cash, bank) < 0 else []))
        if kind == "balances":
            if a.get("party"):
                return _statement(con, a["party"])
            bal, lines = balances(con), ["🤝 **Who owes whom**"]
            for r in con.execute("SELECT id, name FROM parties ORDER BY name").fetchall():
                if abs(bal[r["id"]]) >= 0.005:
                    lines.append("- " + balance_words(r["name"], bal[r["id"]]))
            if len(lines) == 1:
                lines.append("Nothing pending: all paid.")
            else:
                lines.append(f"\nPeople owe you **{money(r2(sum(b for b in bal.values() if b > 0)))}** · you owe **{money(r2(-sum(b for b in bal.values() if b < 0)))}**")
            return "\n".join(lines)
        if kind == "payments" or kind in ("sales", "purchases", "expenses") and any(a.get(k) for k in ("party", "item", "category", "by", "vs_from", "top")):
            return asks.answer(con, a, money, qty_s, day_s, _same_cost) + ("\n\n" + balance_line(con, a["party"]) if a.get("party") else "")
        if kind == "expiry":
            return lots.report(con)
        if kind == "low_stock":
            rows = con.execute("SELECT * FROM items WHERE low_alert > 0 AND stock <= low_alert ORDER BY name").fetchall()
            return "\n".join(["⚠ **Running low**"] + [f"- {r['name']}: {qty_s(r['stock'])} {r['unit']} left "
                                                      f"(alert at {qty_s(r['low_alert'])})" for r in rows]) \
                if rows else "✅ Nothing is running low."
        if kind == "expenses":
            rows = con.execute("SELECT category, SUM(amount) tot FROM expenses WHERE date BETWEEN ? AND ? GROUP BY category COLLATE NOCASE "
                               "HAVING tot > 0 ORDER BY tot DESC", (frm, to)).fetchall()
            return "\n".join([f"🧾 **Expenses** ({period}): **{money(sum(r['tot'] for r in rows))}**"] +
                             ([f"- {r['category'].capitalize()}: {money(r['tot'])}" for r in rows] or ["Nothing in this period."]))
        if kind in ("sales", "purchases"):
            t = kind
            rows = con.execute(f"SELECT i.name, i.unit, SUM(t.qty) q, SUM(t.total) tot FROM {t} t JOIN items i ON i.id = t.item_id "
                               "WHERE t.date BETWEEN ? AND ? GROUP BY i.name ORDER BY tot DESC", (frm, to)).fetchall()
            total = sum(r["tot"] for r in rows)
            head = "💰 **Sales**" if t == "sales" else "🛒 **Purchases**"
            lines = [f"- {r['name']}: {qty_s(r['q'])} {r['unit']} = {money(r['tot'])}" for r in rows if r["q"]]
            return "\n".join([f"{head} ({period}): **{money(total)}**"] + (lines or ["Nothing in this period."]))
        # today / daybook: every entry, then money in and out
        lines = [f"📒 **Day book** ({period})"]
        q = lambda sql: con.execute(sql, (frm, to)).fetchall()  # noqa: E731
        for r in q("SELECT s.id, s.date, p.name party, i.name item, s.qty, s.rate, s.total, s.paid, s.cancels, s.is_return ret FROM sales s "
                   "JOIN parties p ON p.id = s.party_id JOIN items i ON i.id = s.item_id WHERE s.date BETWEEN ? AND ? ORDER BY s.id"):
            lines.append(f"- 💰 {'Goods back, sale' if r['ret'] else 'Sale'} #{r['id']} {'from' if r['ret'] else 'to'} {r['party']}: {r['item']} {qty_s(r['qty'])} × {money(r['rate'])} = "
                         f"{money(r['total'])} ({r['paid']}){' ↩ cancels #' + str(r['cancels']) if r['cancels'] else ''}")
        for r in q("SELECT s.id, p.name party, i.name item, s.qty, s.rate, s.total, s.paid, s.cancels, s.is_return ret FROM purchases s "
                   "JOIN parties p ON p.id = s.party_id JOIN items i ON i.id = s.item_id WHERE s.date BETWEEN ? AND ? ORDER BY s.id"):
            lines.append(f"- 🛒 {'Sent back, purchase' if r['ret'] else 'Purchase'} #{r['id']} {'to' if r['ret'] else 'from'} {r['party']}: {r['item']} {qty_s(r['qty'])} × {money(r['rate'])} = "
                         f"{money(r['total'])} ({r['paid']}){' ↩ cancels #' + str(r['cancels']) if r['cancels'] else ''}")
        for r in q("SELECT y.id, p.name party, y.direction, y.amount, y.mode FROM payments y JOIN parties p ON p.id = y.party_id "
                   "WHERE y.date BETWEEN ? AND ? ORDER BY y.id"):
            lines.append(f"- 💵 Payment #{r['id']} {'from' if r['direction'] == 'received' else 'to'} {r['party']}: "
                         f"{money(r['amount'])} ({r['mode']})")
        for r in q("SELECT id, category, amount, mode FROM expenses WHERE date BETWEEN ? AND ? ORDER BY id"):
            lines.append(f"- 🧾 Expense #{r['id']}: {r['category']} {money(r['amount'])} ({r['mode']})")
        for r in q("SELECT id, src, dst, amount FROM transfers WHERE date BETWEEN ? AND ? ORDER BY id"):
            lines.append(f"- 🔁 Transfer #{r['id']}: {transfer_words(con, r['src'], r['dst'])} {money(r['amount'])}")
        if len(lines) == 1:
            return lines[0] + "\nNo entries."
        cash_in, cash_out = _cash(con, frm, to)
        lines += ["", f"Money in: **{money(cash_in)}** · money out: **{money(cash_out)}** · "
                      f"difference: **{money(cash_in - cash_out)}**"]
        return "\n".join(lines)


IMPORT_PERM = {"items": "items.edit", "parties": "parties.edit", "sales": "sale.add", "purchases": "purchase.add",
               "payments": "payment.add", "expenses": "expense.add", "transfers": "transfer.add"}
VIEW_PERM = {"sales": "sale.view", "purchases": "purchase.view", "payments": "payment.view", "expenses": "expense.view", "transfers": "transfer.view"}


def _own(con, table, r):
    """The filled-in values of the owner's own columns of a row: "batch no: 12"."""
    return " · ".join(f"{c.replace('_', ' ')}: {fmt(r['c_' + c]) if isinstance(r['c_' + c], float) else r['c_' + c]}"
                      for c in _custom(con, table) if r["c_" + c] not in (None, ""))


PAGE = 20  # rows on one page of a list


def _slice(rows, page, size=PAGE):
    """One page of a list that is already in memory → (rows, where we are)."""
    info = _pages(len(rows), page, size)
    at = (info["page"] - 1) * size
    return rows[at:at + size], info


def _pages(total, page, size=PAGE):
    """Where we are in a list. A page that does not exist (any more) becomes the nearest one that does."""
    pages = max(1, -(-total // size))
    return {"total": total, "page": min(max(1, page), pages), "pages": pages, "size": size}


def _entries(con, perms, page=1, size=PAGE, kind="", find="", frm=None, to=None, cancelled=True, count=True):
    """One page of the entries this person may see, newest date first → (rows, where we are, kinds they may see).
    find: a name, item, expense or note, or an entry number (12, #12)."""
    parts, args = [], []
    kinds = [t for t, need in VIEW_PERM.items() if perms & {need, "reports.view"}]
    for t in kinds:
        if kind and t != kind:
            continue
        sql, cols = f"SELECT '{t}' tbl, t.id, t.date, t.created FROM {t} t", ["t.note"]
        if t == "transfers":
            cols += ["t.src", "t.dst", "(SELECT GROUP_CONCAT(b.name) FROM banks b WHERE 'bank:' || b.id IN (t.src, t.dst))"]
        elif t != "expenses":
            sql, cols = sql + " JOIN parties p ON p.id = t.party_id", cols + ["p.name"]
        else:
            cols.append("t.category")
        if t != "transfers":
            cols.append("(SELECT b.name FROM banks b WHERE b.id = t.bank)")
        if t in ("sales", "purchases"):
            sql, cols = sql + " JOIN items i ON i.id = t.item_id", cols + ["i.name", "t.batch"]
        where = [] if cancelled else ["COALESCE(t.cancelled, 0) = 0 AND t.cancels IS NULL"]
        if frm and to:
            where.append("t.date BETWEEN ? AND ?")
            args += [frm, to]
        if find:
            number = re.fullmatch(r"#?(\d{1,9})", find)
            where.append("(" + " OR ".join([f"{c} LIKE ? ESCAPE '!'" for c in cols] + (["t.id = ?"] if number else [])) + ")")
            args += ["%" + re.sub(r"([!%_])", r"!\1", find) + "%"] * len(cols) + ([int(number[1])] if number else [])
        parts.append(sql + (" WHERE " + " AND ".join(where) if where else ""))
    if not parts:
        return [], _pages(0, 1, size), kinds
    union = " UNION ALL ".join(parts)
    info = _pages(con.execute(f"SELECT COUNT(*) FROM ({union})", args).fetchone()[0], page, size) if count else {"page": 1}
    if not find:  # the newest of each list are enough to find the newest of all
        last = info["page"] * size
        union = " UNION ALL ".join(f"SELECT * FROM ({p} ORDER BY t.date DESC, t.created DESC, t.id DESC LIMIT {last})" for p in parts)
    found = con.execute(f"SELECT * FROM ({union}) ORDER BY date DESC, created DESC, id DESC LIMIT ? OFFSET ?",
                        args + [size, (info["page"] - 1) * size]).fetchall()
    return [_entry_row(con, perms, r["tbl"], r["id"]) for r in found], info, kinds


def _entry_row(con, perms, t, row_id):
    trade, edit = t in ("sales", "purchases"), EDIT_PERM[t] in perms
    if trade:
        sql = (f"SELECT t.*, p.name who, i.name item, i.unit FROM {t} t JOIN parties p ON p.id = t.party_id "
               "JOIN items i ON i.id = t.item_id")
    elif t == "payments":
        sql = "SELECT t.*, p.name who FROM payments t JOIN parties p ON p.id = t.party_id"
    elif t == "transfers":
        sql = "SELECT t.*, '' who FROM transfers t"
    else:
        sql = "SELECT t.*, t.category who FROM expenses t"
    r = con.execute(sql + " WHERE t.id = ?", (row_id,)).fetchone()
    return {"table": t, "id": r["id"], "date": r["date"], "created": r["created"], "who": transfer_words(con, r["src"], r["dst"]) if t == "transfers" else r["who"],
            "what": f"{r['item']}, {qty_s(abs(r['qty']))} {r['unit']} × {money(r['rate'])}" + (_less(dict(r)) if t == "sales" else "") + (", " + lots.name(r) if lots.name(r) else "") if trade else "",
            "amount": r["total"] if trade else r["amount"], "paid": r["paid"] if trade else "" if t == "transfers" else r["mode"],
            **({"bank": banks.which(con, {"mode": r["paid"] if trade else r["mode"], "bank": dict(banks.names(con)).get(r["bank"]) if r["bank"] else None})} if t != "transfers" else {}),
            **({"back": bool(r["is_return"]), "bill": r["bill"], "inv": r["inv"] if t == "sales" else None} if trade else {}),
            "direction": r["direction"] if t == "payments" else None,
            "note": " · ".join(x for x in (r["note"], _own(con, t, r)) if x), "by": r["by_user"],
            "status": "cancelled" if r["cancelled"] else "reverse" if r["cancels"] else "", "cancels": r["cancels"],
            "raw": _as_action(con, t, r) if edit else None, "can_cancel": edit and not (r["cancelled"] or r["cancels"])}


def _audit_words(action, d):
    """One line of the activity list, in plain words."""
    g = lambda k: d.get(k) if d.get(k) is not None else ""  # noqa: E731
    word = str(g("table"))[:-1]
    return {"sale": lambda: f"Sale #{g('id')} to {g('party')}, {money(g('total') or 0)}",
            "purchase": lambda: f"Purchase #{g('id')} from {g('party')}, {money(g('total') or 0)}",
            "payment": lambda: f"Payment #{g('id')}, {g('party')}, {money(g('amount') or 0)}",
            "expense": lambda: f"Expense #{g('id')}, {g('category')}, {money(g('amount') or 0)}",
            "transfer": lambda: f"Transfer #{g('id')}, {money(g('amount') or 0)}",
            "lock_books": lambda: f"Closed the books up to {day_s(g('date'))}" if g("date") else "Opened the books",
            "shop_details": lambda: "Changed the shop details",
            "cancel": lambda: f"Cancelled {word} #{g('id')}",
            "edit": lambda: f"Changed {word} #{g('id')}, now #{g('new_id')}",
            "add_item": lambda: f"Added item {g('name')}", "add_party": lambda: f"Added {g('name')} to people",
            "edit_item": lambda: f"Changed item {g('name')}: " + ", ".join(f"{ITEM_FIELDS.get(k, 'Name')} {fmt(b) if isinstance(b, float) else b} → {fmt(v) if isinstance(v, float) else v}"
                                                                                for k, v in d["after"].items() for b in [d["before"].get(k)] if b != v),
            "edit_party": lambda: f"Changed {g('name')}: " + ", ".join(f"{k} → {v}" for k, v in d["after"].items()),
            "delete": lambda: f"Deleted {(d.get('row') or {}).get('name')}",
            "set_field": lambda: f"Set {g('column')} of {g('table')} #{g('id')} to {g('value')}",
            "create_role": lambda: f"Made the role {g('role')}", "set_perms": lambda: f"Changed what {g('role')} can do",
            "grant": lambda: f"Gave {g('role')}: " + ", ".join(PERMS.get(p, p) for p in d["perms"]),
            "revoke": lambda: f"Took from {g('role')}: " + ", ".join(PERMS.get(p, p) for p in d["perms"]),
            "invite_user": lambda: f"Created user {g('username')}, role {g('role')}",
            "reset_password": lambda: f"New temporary password for {g('username')}",
            "set_role": lambda: f"Set {g('username')} to {g('role') or 'no access'}",
            "add_column": lambda: f"Added the column {g('column')} to {g('table')}",
            "import": lambda: f"Imported {g('rows')} rows into {g('table')} from {g('file')}",
            "quote": lambda: f"Quotation {quotes.no(g('id'))} for {g('party')}, {money(g('total') or 0)}", "edit_quote": lambda: f"Changed quotation {quotes.no(g('id'))}",
            "close_quote": lambda: f"{'Opened' if g('reopen') else 'Closed'} quotation {quotes.no(g('id'))}", "quote_sale": lambda: f"Quotation {quotes.no(g('id'))} became sale #{g('bill')}",
            "add_bank": lambda: f"Added the bank account {g('name')}", "edit_bank": lambda: f"Renamed {g('name')} to {g('new_name')}", "delete_bank": lambda: f"Deleted the bank account {g('name')}",
            "add_place": lambda: f"Added the godown {g('name')}", "edit_place": lambda: f"Renamed {g('name')} to {g('new_name')}", "delete_place": lambda: f"Deleted the godown {g('name')}",
            "move_stock": lambda: f"Moved {qty_s(g('qty') or 0)} {g('item')} from {g('src')} to {g('dst')}",
            "throw_out": lambda: f"Took {qty_s(g('qty') or 0)} {g('item')} out of the stock" + (f", {lots.name(d)}" if lots.name(d) else ""),
            "count_stock": lambda: f"Counted the stock in {g('place')}, {g('changed') or 0} corrected",
            "export": lambda: f"Exported {g('table')} ({g('format')})"}.get(action, lambda: action)()


def view(name, user, ask=None):
    """Rows for one screen of the books page (home, entries, stock, people). Each part needs its own permission;
    what a person may not see is left out, not hidden in the page. Long lists come one page at a time.
    ask: {page, find, kind, from, to, cancelled} from the page."""
    perms, ask = perms_of(user), ask or {}
    page = ask.get("page") if isinstance(ask.get("page"), int) and not isinstance(ask.get("page"), bool) else 1
    page = min(max(page, 1), 10 ** 6)
    find, kind = str(ask.get("find") or "").strip()[:60], str(ask.get("kind") or "")
    low = find.lower()
    out = {"view": name}
    with db() as con:
        if perms:  # goes up with every change: the page asks for it now and then, and refreshes when it moved
            out["version"] = con.execute("SELECT MAX(id) FROM audit").fetchone()[0] or 0
        if name == "home":
            out["entries"] = _entries(con, perms, size=8, cancelled=False, count=False)[0]
        if name == "entries":
            frm, to = (_date(ask["from"]), _date(ask["to"])) if ask.get("from") and ask.get("to") else (None, None)
            out["entries"], out["pager"], out["kinds"] = _entries(con, perms, page, PAGE, kind if kind in VIEW_PERM else "", find, frm, to,
                                                                  ask.get("cancelled", True) is not False)
        if name == "home" and "reports.view" in perms:
            t = today()
            cash_in, cash_out = _cash(con, t, t)
            bal, (cash, bank) = list(balances(con).values()), money_now(con)
            sold = con.execute("SELECT SUM(total) FROM sales WHERE date = ?", (t,)).fetchone()[0] or 0
            out["stats"] = {"get": sum(b for b in bal if b > 0), "give": -sum(b for b in bal if b < 0), "sales": sold,
                            "cash_in": cash_in, "cash_out": cash_out, "cash": cash, "bank": bank,
                            **({"banks": banks.balances(con)} if len(banks.names(con)) > 1 else {})}
        if name == "home" and "items.view" in perms:
            out["low"] = [dict(r) for r in con.execute("SELECT name, stock, unit FROM items WHERE low_alert > 0 AND "
                                                       "stock <= low_alert ORDER BY name")]
            out["expiring"] = lots.listed(con, lots.SOON)[:4]  # the home page shows four; the rest is on the expiry screen
        if name == "expiry" and "items.view" in perms:
            rows = lots.listed(con)
            out["lots"], out["pager"] = _slice([r for r in rows if low in r["item"].lower() or low in r["batch"].lower()], page, 50)
        if name == "activity" and "admin" in perms:  # who did what: the superadmin only
            out["pager"] = _pages(con.execute("SELECT COUNT(*) FROM audit").fetchone()[0], page)
            out["activity"] = [{"t": r["t"], "user": r["user"], "what": _audit_words(r["action"], json.loads(r["detail"]))}
                               for r in con.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ? OFFSET ?",
                                                    (PAGE, (out["pager"]["page"] - 1) * PAGE)).fetchall()]
        if name == "stock" and "items.view" in perms:
            costs = bool(perms & {"items.edit", "reports.view"})
            worth = stock_worth(con) if costs else {}
            out["stock"] = [dict({k: r[k] for k in ("id", "name", "unit", "stock", "sell_price", "gst", "low_alert", "hsn", "barcode")
                                  + (("buy_price",) if costs else ())},
                                 extra=_own(con, "items", r), low=bool(r["low_alert"] and r["stock"] <= r["low_alert"]),
                                 **({"value": worth.get(r["id"], 0)} if costs else {}))
                            for r in con.execute("SELECT * FROM items ORDER BY name").fetchall()]
            known = places.names(con)
            if len(known) > 1:
                have, one = places.stock(con), next((p for p in known if p[1] == str(ask.get("place") or "")), None)
                for x in out["stock"]:
                    x["places"] = [[n, have[x["id"], i]] for i, n in known if have.get((x["id"], i))]
                    if one:
                        x["stock"] = have.get((x["id"], one[0]), 0)
                        x.pop("value", None)
                if one:
                    costs = False  # one place: quantities only
            out["any"], out["low"] = bool(out["stock"]), sum(i["low"] for i in out["stock"])
            if costs:
                out["worth"] = round(sum(i["value"] for i in out["stock"]), 2)
            out["stock"], out["pager"] = _slice([i for i in out["stock"] if (low in i["name"].lower() or low and low == (i["barcode"] or "").lower()) and (kind != "low" or i["low"])], page)
        if name == "whatsapp":
            try:
                out["message"] = whatsapp.ready(con, ask, user)
            except (ValueError, PermissionError) as e:
                out["question"] = str(e)
        if name == "quotes" and perms & {"sale.view", "reports.view"}:
            out["quotes"], n = quotes.listed(con, find, page, PAGE)
            out["pager"] = _pages(n, page)
        if name == "places" and "items.view" in perms:
            known, have = places.names(con), places.stock(con)
            rows = con.execute("SELECT id, name, unit FROM items ORDER BY name").fetchall()
            out["places"] = [{"name": n, "main": not i, "items": [[r["name"], r["unit"], have.get((r["id"], i), 0)] for r in rows]} for i, n in known]
            label = dict(known)
            out["moves"] = [{"date": r["date"], "what": f"{r['item']}, {qty_s(r['qty'])} {r['unit']}", "src": label.get(r["src"], ""), "dst": label.get(r["dst"], ""), "note": r["note"], "by": r["by_user"]}
                            for r in con.execute("SELECT m.*, i.name item, i.unit FROM moves m JOIN items i ON i.id = m.item_id ORDER BY m.id DESC LIMIT 20")]
        if name == "people" and perms & {"parties.view", "reports.view"}:
            bal = balances(con) if "reports.view" in perms else {}
            out["people"] = [dict({"id": r["id"], "name": r["name"], "phone": r["phone"] or "", "gstin": r["gstin"] or "", "address": r["address"] or "", "state": r["state"] or ""},
                                  **({"balance": bal.get(r["id"], 0), "opening": r["opening"] or 0} if "reports.view" in perms else {}))
                             for r in con.execute("SELECT * FROM parties ORDER BY name").fetchall()]
            people, out["any"] = out["people"], bool(out["people"])
            people.sort(key=lambda p: -abs(p.get("balance", 0)))  # who matters most first; by name when they are level
            if kind in ("get", "give") and "reports.view" in perms:
                people = [p for p in people if (p["balance"] > 0 if kind == "get" else p["balance"] < 0)]
            out["people"], out["pager"] = _slice([p for p in people if low in p["name"].lower() or low in p["phone"]], page)
    return out


def state(user):
    """What the books page needs for this person: permissions, items, parties, roles (superadmin)."""
    perms = perms_of(user)
    out = {"perms": sorted(perms), "super": is_super(user), "role": None if is_super(user) else role_of(user["name"]),
           "actions": allowed_actions(perms), "perm_names": PERMS, "reports": REPORTS, "examples": examples(perms), "export": may_export(user),
           "import": [t for t, p in IMPORT_PERM.items() if "data.import" in perms and p in perms]}
    if not perms:
        return out
    with db() as con:
        out["version"] = con.execute("SELECT MAX(id) FROM audit").fetchone()[0] or 0  # read first: nothing saved after it is missed
        # what the forms need, and only for those who enter or see it: no stock or buying prices here
        if perms & {"items.view", "items.edit", "sale.add", "purchase.add"}:
            out["items"] = [dict(r) for r in con.execute("SELECT id, name, unit, gst, sell_price, barcode FROM items ORDER BY name")]
            have, now = lots.left(con), today()
            for x in out["items"]:  # which batches there are, not how much of each
                x["lots"] = [[r["batch"], r["expiry"]] for r in have.get(x.pop("id"), []) if not r["expiry"] or r["expiry"] >= now]
            out["batches"] = bool(have or con.execute("SELECT 1 FROM purchases WHERE batch != '' OR expiry != '' LIMIT 1").fetchone())
        if perms & {"parties.view", "parties.edit", "sale.add", "purchase.add", "payment.add"}:
            out["parties"] = [r["name"] for r in con.execute("SELECT name FROM parties ORDER BY name")]
        if perms & {"transfer.add", "reports.view"}:
            out["accounts"] = [dict(r) for r in con.execute("SELECT name, grp FROM own_accounts ORDER BY name")]
        known = [n for _, n in places.names(con)]
        out["states"], out["places"] = STATES, known if len(known) > 1 and perms & {"items.view", "sale.add", "purchase.add"} else []
        known = [n for _, n in banks.names(con)]
        out["banks"] = known if perms & {"sale.add", "purchase.add", "payment.add", "expense.add", "transfer.add", "transfer.view", "reports.view"} else []
        out["closed"], out["shop"] = setting(con, "closed_to"), shop(con) if "admin" in perms else {}
        out["columns"] = [dict(r) for r in con.execute("SELECT tbl, col, type FROM custom_columns")]
        if "admin" in perms:
            import backup
            out["backup"] = (backup.all_backups() or [""])[0][6:16]  # the day of the newest one
            out["roles"] = {r["name"]: json.loads(r["perms"]) for r in con.execute("SELECT * FROM roles ORDER BY name")}
            roles = {r["username"]: r["role"] for r in con.execute("SELECT * FROM user_roles")}
            out["users"] = [{"name": n, "owner": bool(u.get("admin")), "role": roles.get(n)}
                            for n, u in sorted(accounts.users().items())]
    return out


# ── understanding a sentence: quick rules first (0 s), the model only for the rest ────────────────────────────
_SELL_W = "sold|sell|sale|becha|bechi|beche|bikri"
_BUY_W = "bought|buy|purchased?|kharida|kharidi|kharide|liya|li|liye"
_SELL, _BUY = r"\b(?:" + _SELL_W + r")\b", r"\b(?:" + _BUY_W + r")\b"  # whole words: "li" is not in "bill"
_PAID = {"cash": "cash", "nakad": "cash", "bank": "bank", "upi": "bank", "online": "bank", "gpay": "bank",
         "phonepe": "bank", "credit": "credit", "udhar": "credit", "udhaar": "credit", "baaki": "credit", "later": "credit"}
_N = r"(\d[\d,]*(?:\.\d+)?)"
_GST = re.compile(_N + r"\s*%\s*gst|gst\s*(?:@\s*)?" + _N + r"\s*%?")
_OTHER_TIME = re.compile(r"\b(last|past|since|before|between|until|week|month|year|quarter|pichh?l[ei]|mahin[ea]|saal|hafte|"
                         r"jan(uary)?|feb(ruary)?|march|april|may|june?|july?|aug(ust)?|sept?(ember)?|oct(ober)?|"
                         r"nov(ember)?|dec(ember)?)\b")


def _period(s):
    """(from, to) of the period a sentence names, None when it names none, False when the rules don't know it
    (then the model reads it: never answer for today when another period was asked)."""
    d, day = datetime.date.today(), datetime.timedelta(days=1)
    first = d.replace(day=1)
    year = d.replace(month=4, day=1, year=d.year if d.month >= 4 else d.year - 1)  # the Indian financial year
    last_month = (first - day).replace(day=1), first - day
    monday = d - d.weekday() * day
    for rx, span in ((r"yesterday|kal", (d - day, d - day)), (r"this week|is hafte", (monday, d)),
                     (r"last week|pichh?le hafte", (monday - 7 * day, monday - day)),
                     (r"this month|is mahine", (first, d)), (r"last month|pichh?le mahine", last_month),
                     (r"this year|is saal", (year, d)), (r"last year|pichh?le saal", (year.replace(year=year.year - 1), year - day))):
        if re.search(r"\b(?:" + rx + r")\b", s):
            return span[0].isoformat(), span[1].isoformat()
    return False if _OTHER_TIME.search(s) else None


_SCALED = re.compile(r"(?i)(?<![\d.,])(\d[\d,]*(?:\.\d+)?)\s*(thousand|hazaa?r|hajaa?r|lakhs?|lacs?|crores?|karod|k)\b")
_SCALE = {"t": 1000, "h": 1000, "l": 100000, "c": 10000000, "ka": 10000000, "k": 1000}  # "5k" is 5000


def fmt_plain(x):
    return str(int(x)) if x == int(x) else repr(round(x, 2))


_NOT_YET = re.compile(r"(?i)^(?!.*\b(?:pay|paid|payment|denge|dega|degi|baad|udhaa?r|credit|due)\b).*\b(?:tomorrow|next (?:week|month|monday|tuesday|wednesday|thursday|friday|saturday|sunday))\b")


def quick(text, known_items=(), known_parties=(), roles=DEFAULT_ROLES):
    """Common sentences without the model: "sold 5 rice to ramesh at 1200 cash", "bought 10 bags sugar from
    kumar traders @1850 credit", "stock", "stock of rice", "today's report", "profit this month", "who owes me".
    Returns an action dict or None (then the model reads it). Gujarati has its own reader (gujarati.py)."""
    if _NOT_YET.search(text):
        return None  # books hold what happened: "… to ramesh tomorrow" is asked, and "Tomorrow" is no part of a name
    if gujarati.is_it(text):
        return _gujarati(text, known_items, known_parties, roles)[0]
    if len(re.findall(_N, text)) > 1:  # "100 soap …, 18 rs pc": with "rs" gone it would look like 18 pcs
        text = _PRICE_EACH.sub(lambda m: m[1] if re.search(r"(?i)(?:\bat|@|\brate|\bprice|\bbhav)\s*$", text[:m.start()]) else " at " + m[1], text)
    raw = " " + re.sub(r"\s+", " ", re.sub(r"(?i)₹|\brs\.?(?=\s|\d|$)|\binr\b", " ", text)) + " "
    raw = _SCALED.sub(lambda m: fmt_plain(float(m[1].replace(",", "")) * _SCALE.get(m[2][:2].lower(), _SCALE[m[2][0].lower()])), raw)  # "4 thousand" is 4000, not 4
    raw = re.sub(r"(?i)(\d)(" + "|".join(sorted(_UNITS, key=len, reverse=True)) + r")\b", r"\1 \2", raw)  # "10box" → "10 box"
    s = raw.lower()
    change = _quick_change(s, raw, known_items, known_parties)  # "change last sale to credit" before "make ravi a …"
    if change:
        return change
    item, rest = _find_name(s, known_items)
    m = item and re.fullmatch(r"\s*(?:new\s+)?\x00\s*(?:ka\s+|ki\s+)?(?:selling\s+)?(?:price|rate|bhav|daam)\s*(?:is\s+|now\s+|=\s*|:\s*|to\s+)*" + _N + r"\s*\W*", rest)
    if m:
        return {"action": "edit_item", "name": item, "sell_price": float(m[1].replace(",", ""))}
    admin = _quick_admin(s, roles)  # first: "let sales staff see reports" is not a sales report
    if admin:
        return admin
    party = _quick_party(s, raw)
    if party:
        return party
    a = _quick_accounts(s, raw, known_items, known_parties)
    if a:
        return a
    if re.fullmatch(r"\s*(show\s+)?(my\s+)?(stock|inventory|maal|saman)\s*\??\s*", s):
        return {"action": "stock"}
    m = re.match(r"\s*(?:stock|kitna)\s+(?:of\s+|for\s+)?(.+?)\s*\??\s*$", s)
    if m and m[1].strip() in [i.lower() for i in known_items]:
        return {"action": "stock", "item": next(i for i in known_items if i.lower() == m[1].strip())}
    a = _quick_ask(s, known_items, known_parties)  # "sales of ramesh" is about Ramesh, not everybody's sales
    if a:
        return a
    for kind, words in (("balances", r"who owes|owes me|balances?|udhaar list|baaki list|kiska kitna"),
                        ("low_stock", r"low stock|running low|khatam"), ("profit", r"\bprofit\b|munafa|fayda"),
                        ("gst", r"\bgst\b"), ("expenses", r"\bexpenses\b|\bkharch[ae]\b"), ("sales", r"\bsales\b|bikri"), ("purchases", r"\bpurchases\b|khareed"),
                        ("daybook", r"day ?book|today'?s? report|aaj ka hisaab|report|^\W*(?:show\s+|my\s+)*cash(?:\s+(?:report|flow|in hand))?\s+(?:today|yesterday|this|last)\b")):
        if re.search(words, s) and not re.search(r"\d|\b(?:excel|csv|file|column|field|role|user|staff|permission|allow|bill|invoice)\b", s) and len(s.split()) <= 6:
            a = {"action": "report", "kind": "today" if kind == "daybook" and "today" in s else kind}
            period = _period(s) if kind not in ("balances", "low_stock") else None  # those two are always "now"
            if period is False:
                return None
            if period:
                a["from"], a["to"] = period
                a["kind"] = kind  # "report yesterday" is a day book, not today's
            elif kind in ("sales", "purchases", "profit", "gst", "expenses"):
                a["from"] = a["to"] = today()
            return a
    day, said = _said_date(s)
    if day is False:
        return None
    a = _quick_return(said, known_items, known_parties)
    if a:
        return dict(a, date=day) if day else a
    if _NOT_AN_ENTRY.search(s):
        return None
    s = said
    a = _quick_transfer(s, raw) or _quick_bill(s, known_items, known_parties)
    if not a and len(_all_names(s, known_items)) > 1:
        return None  # two items, but not one clear bill ("rice to Ramesh and tea to Kumar"): never a card with half of it
    a = a or _quick_entry(s, known_items, known_parties)
    return dict(a, date=day) if a and day else a


def _gujarati(text, items, parties, roles):
    """→ (action, None) or (None, a question; None = they asked for help)."""
    return gujarati.read(text, items, parties, roles, _said_date, lambda said: quick(said, items, parties, roles))


# "did not sell", "returned 2 bags", "10% discount": not an ordinary entry, so the rules keep their hands off
_TO_PAY = re.compile(r"(?i)\b(?:payment|paisa|paise|paisay)\s+(?:dena|dene)\s+(?:hai\s+)?ba+ki\b")  # credit, not "do not"
_RETURNS = re.compile(r"(?i)\b(?:return(?:ed|s)?|wapas|lauta\w*)\b")
_NOT_AN_ENTRY = re.compile(r"\b(?:not|don'?t|didn'?t|never|nahi|nahin|mat|return(?:ed|s)?|wapas|lauta\w*|discount|advance|free|lena|dena)\b|%\s*off")
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()


def _said_date(s, now=None):
    """The day an entry sentence names → (date or None, the sentence without it), (False, s) for one that does not exist.
    "on 12 dec", "dec 12 2026", "12/12/2026" (day first), "yesterday", "last monday". Never in the future."""
    now = now or datetime.date.today()
    m = re.search(r"\b(?:on\s+)?(?:last\s+)?(" + "|".join(_DAYS) + r")\b", s)
    if m:
        back = (now.weekday() - _DAYS.index(m[1])) % 7 or 7
        return (now - datetime.timedelta(days=back)).isoformat(), s[:m.start()] + " " + s[m.end():]
    month = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
    d = mth = y = None
    m = re.search(r"(?<![\d.,])(?:on\s+)?(\d{1,2})(?:st|nd|rd|th)?\s+" + month + r"\b(?:\s+(20\d\d)\b)?", s)
    if m:
        d, mth, y = int(m[1]), _MONTHS.index(m[2][:3]) + 1, m[3]
    else:
        m = re.search(r"\b(?:on\s+)" + month + r"\s+(\d{1,2})(?:st|nd|rd|th)?\b(?:\s+(20\d\d)\b)?", s)
        if m:
            d, mth, y = int(m[2]), _MONTHS.index(m[1][:3]) + 1, m[3]
        else:
            m = re.search(r"\b(?:on\s+)?(\d{1,2})[/.-](\d{1,2})[/.-](20\d\d|\d\d)\b", s)
            if m:
                d, mth, y = int(m[1]), int(m[2]), m[3] if len(m[3]) == 4 else "20" + m[3]
    if not m:
        return None, s
    try:
        day = datetime.date(int(y) if y else now.year, mth, d)
        if day > now and not y:  # "28 dec" said in January is last year's
            day = datetime.date(now.year - 1, mth, d)
    except ValueError:
        return False, s
    return (False, s) if day > now else (day.isoformat(), s[:m.start()] + " " + s[m.end():])


_W = r"[a-z\u0a80-\u0aff]"  # a letter, in both scripts
_BEFORE = rf"(?<!{_W})(?:on\s+)?(?<![\d.,:/@₹-])(\d{{1,2}})\s*(?:st|nd|rd|th|mi)?\s*"
_MONTH_WORDS = [x.split() for x in (  # every way to write a month; long ones may also have a slip in them
    "jan january janyuari જાન્યુઆરી", "feb february februari phebruari ફેબ્રુઆરી", "mar march maarch marc mach માર્ચ", "apr april epril aipril એપ્રિલ", "may mai mee મે",
    "jun june joon jue જૂન જુન", "jul july juli julai julay jully juuly juy જુલાઈ જુલાઇ", "aug august agast ogast ogust ઓગસ્ટ ઑગસ્ટ", "sep sept september saptembar sitambar સપ્ટેમ્બર",
    "oct october oktobar aktubar ઓક્ટોબર ઑક્ટોબર", "nov november navembar નવેમ્બર", "dec december disembar dicembar ડિસેમ્બર")]
_DATE_SAID = re.compile(_BEFORE + rf"({_W}{{2,}})(?:\s+(20\d\d)\b)?")
_ON_SAID = re.compile(rf"(?<!{_W})on\s+({_W}{{3,}})\s+(\d{{1,2}})(?:st|nd|rd|th)?(?![\d.,]*\d)(?:\s+(20\d\d)\b)?")


@functools.lru_cache(5000)
def _month(word):
    """navembarae, disembre, Februay, જુલાઈએ → the number of the month, or None. "marchu" (chilli), "decorative" and "sepoy" are none."""
    forms = [word] + [word[:-len(e)] for e in ("ae", "e", "na", "ni", "no", "ma", "એ", "ે", "ના", "ની", "નો", "માં") if word.endswith(e) and len(word) - len(e) > (3 if word.isascii() else 1)]  # "meena" is not "mee" + na
    for n, names in enumerate(_MONTH_WORDS, 1):
        if any(f in names for f in forms):
            return n
    for n, names in enumerate(_MONTH_WORDS, 1):
        if any(len(f) > 6 and len(x) > 6 and f[0] == x[0] and difflib.SequenceMatcher(None, f, x).ratio() >= .8 for f in forms for x in names):
            return n
    return None


_DAY_OF_MONTH = re.compile(_BEFORE + rf"(?:ta+r+i+k|ta+rik|tairk|tare+k|tra?i+kh?|tarkh|તારીખ|તારિખ){_W}*")
_DAY_AGO = re.compile(rf"(?<!{_W})(?:(?:gai|gayi|gaye|gaya|gay|gi|ga|gia)\s*ka+l*e?|giakale|gaika+e?le?|gaikla?e|gai kalle|gai kae|y[a-z]{{3,6}}day|yest[a-z]{{3,6}}|kal|ગઈ\s*કાલ(?:ે|ની|નો|નું|ના)?|ગઇ\s*કાલ(?:ે|ની|નો|નું|ના)?|ગયા\s*કાલે)(?!{_W})(?:\s+(?:sha+m|subah|raat|dopahar|evening|morning|night|sanje|savare|રાત્રે|સાંજે|સવારે)(?!{_W}))?(?:\s+ko(?![a-z]))?")
_TWO_AGO = re.compile(rf"(?<!{_W})(?:parso+n?|par(?:am)?\s*di(?:vas|wa[sh]?)e?|day before yesterday|પરમ\s*દિવસે|પરમદિવસે)(?!{_W})")


def _day_meant(said, now=None):
    """The day a sentence names, in any of the languages → like _said_date. Worked out here, never by the model: "4 tarikhe" is the last 4th there was."""
    s, now = said.translate(gujarati._DIGITS).lower(), now or datetime.date.today()
    cut = lambda m: s[:m.start()] + " " + s[m.end():]  # noqa: E731
    for rx, n in ((_TWO_AGO, 2), (_DAY_AGO, 1)):
        m = rx.search(s)
        if m:
            return (now - datetime.timedelta(days=n)).isoformat(), cut(m)
    for m, d, word in [(m, m[2], m[1]) for m in _ON_SAID.finditer(s)] + [(m, m[1], m[2]) for m in _DATE_SAID.finditer(s)]:
        mth = _month(word) if 0 < int(d) < 32 else None
        if mth:
            try:
                day = datetime.date(int(m[3] or now.year), mth, int(d))
                if day > now and not m[3]:
                    day = datetime.date(now.year - 1, mth, int(d))
            except ValueError:
                return False, s
            return (False, s) if day > now else (day.isoformat(), cut(m))
    m = _DAY_OF_MONTH.search(s)
    if m:
        first = now.replace(day=1)
        for _ in range(3):  # this month, else the last one that had such a day
            try:
                day = first.replace(day=int(m[1]))
            except ValueError:
                day = None
            if day and day <= now:
                return day.isoformat(), cut(m)
            first = (first - datetime.timedelta(days=1)).replace(day=1)
        return False, s
    return _said_date(s, now)


def _quick_entry(s, known_items, known_parties):
    told = re.search(r"\((sold|bought)\)\s*$", s)  # the answer to "Did you buy or sell …?" (joined below): it settles the direction
    if told:
        for _, rx in _H_VERBS:
            s = rx.sub(" ", s)
        s = re.sub(_SELL + "|" + _BUY + r"|\b(?:took|takes|taken|ne|ko|se|to|from|by)\b|[()]|" + _H_FROM_US + "|" + _H_TO_US + "|" + _H_WE, " ", s)
        a = _quick_slots(f" {told[1]} {s} ", known_items, known_parties)
        return _when(a, s) if a else None
    a = _hinglish(s, known_items, known_parties)
    if a is False:
        return None
    a = a or _quick_money(s, known_parties) or _quick_slots(s, known_items, known_parties)
    return _when(a, s) if a else None


def _add_gst(a, s):
    g = _GST.search(s)
    if g:
        a["gst"] = float((g[1] or g[2]).replace(",", ""))


_ENT = r"(sale|purchase|payment|expense|transfer)"
_REF = re.compile(r"\b(?:the\s+)?(?:(?P<last>last|latest|aakhri|pichh?la)\s+" + _ENT + r"|" + _ENT + r"\s*(?:entry\s*)?(?:no\.?\s*|number\s*)?#?\s*(?P<id>\d+))\b")
_DEL = r"(?:delete|remove|cancel|undo|hata\s?do|hatao)"
_CHG = r"(?:change|update|edit|correct|set|make|fix|modify)"
_FIELD = {"qty": "qty", "quantity": "qty", "rate": "rate", "price": "rate", "amount": "amount", "gst": "gst", "party": "party",
          "customer": "party", "supplier": "party", "item": "item", "date": "date", "note": "note", "payment": "paid",
          "paid": "paid", "mode": "paid", "category": "category"}


def _orig(raw, value):
    """The value as it was typed (the rules read lower case)."""
    m = re.search(re.escape(value), raw, re.I)
    return m[0].strip() if m else value


def _cased(raw, value):
    v = _orig(raw, value.strip())
    return v.title() if v == v.lower() else v


def _quick_change(s, raw, items, parties):
    """Change or delete: "change sale 3 qty to 6 and rate to 1250", "make last sale credit", "delete purchase 2",
    "change price of rice to 1300", "rename rice to basmati rice", "delete customer ramesh", "export sales to excel"."""
    t = re.sub(r"^\s*(?:please|can you|i want to)\s+", " ", s).strip(" .!")
    find = lambda name, pool: next((x for x in pool if x.lower() == name.strip()), None)  # noqa: E731
    m = re.fullmatch(r"(?:export|download)\s*(?:my\s+|all\s+|the\s+)*(sales?|purchases?|payments?|expenses?|items?|stock|customers?|suppliers?|"
                     r"people|parties|everything|data|books)?(?:\s+(?:data|list|entries))?(?:\s*(?:to|as|in)?\s*(?:an?\s+)?(csv|excel|xlsx)(?:\s+file)?)?", t)
    if m:
        w = (m[1] or "").rstrip("s")
        table = {"item": "items", "stock": "items", "customer": "parties", "supplier": "parties", "people": "parties",
                 "partie": "parties", "sale": "sales", "purchase": "purchases", "payment": "payments", "expense": "expenses"}.get(w, "all")
        return {"action": "export", "table": table, "format": "csv" if m[2] == "csv" else "xlsx"}
    ref = _REF.search(t)
    if ref:
        table, rid = (ref[2] or ref[3]) + "s", "last" if ref["last"] else int(ref["id"])
        rest = (t[:ref.start()] + " " + t[ref.end():]).strip()
        if re.fullmatch(_DEL + r"(?:\s+(?:karo|kar do|it))?", rest):
            return {"action": "cancel", "table": table, "id": rid}
        m = re.fullmatch(_CHG + r"\s+(.+)", rest)
        if not m:
            return None
        out = {"action": "edit", "table": table, "id": rid}
        for part in re.split(r"\s+and\s+|\s*,\s+", re.sub(r"\b(?:of|in|for|ka|ki)\s+(?=to\b|$)", "", m[1])):
            alone = table in ("payments", "expenses") and re.fullmatch(r"to\s+" + _N, part.strip())  # "change last payment to 4000"
            if alone:
                out["amount"] = float(alone[1].replace(",", ""))
                continue
            paid = re.fullmatch(r"(?:(?:payment|paid|mode)\s+)?(?:to\s+|as\s+|by\s+)?(" + "|".join(_PAID) + ")", part.strip())
            fv = re.fullmatch(r"(?:the\s+)?(" + "|".join(_FIELD) + r")\s*%?\s*(?:of\s+|in\s+)?(?:to|as|=|is|:)?\s*(.+)", part.strip())
            if paid:
                out["paid" if table in ("sales", "purchases") else "mode"] = _PAID[paid[1]]
            elif fv:
                f, v = _FIELD[fv[1]], fv[2].strip()
                if f == "paid":
                    return None
                if f in ("qty", "rate", "amount", "gst"):
                    n = re.fullmatch(_N + r"\s*(?:%|[a-z]+)?", v)
                    if not n or re.search(r"lakh|hazaa?r|thousand|crore|\bk\b", v):
                        return None
                    v = float(n[1].replace(",", ""))
                elif f == "date":
                    v = {"today": today(), "yesterday": (datetime.date.today() - datetime.timedelta(days=1)).isoformat()}.get(v, v)
                else:
                    v = find(v, parties if f == "party" else items) or (_cased(raw, v) if f in ("party", "item") else _orig(raw, v))
                if f not in ENTRY_FIELDS[table]:
                    return None
                out[f] = v
            else:
                return None
        return out
    m = re.fullmatch(r"rename\s+(?:the\s+)?(?:(item|customer|supplier|party)\s+)?(.+?)\s+(?:to|as)\s+(.+)", t)
    if m:
        item, party = find(m[2], items), find(m[2], parties)
        if item and m[1] in (None, "item"):
            return {"action": "edit_item", "name": item, "new_name": _cased(raw, m[3])}
        return {"action": "edit_party", "name": party, "new_name": _cased(raw, m[3])} if party else None
    kinds = r"(?P<f>(?:sell(?:ing)?|buy(?:ing)?|cost)\s+(?:price|rate)|price|rate|gst|stock|unit|phone(?:\s+number)?|mobile(?:\s+number)?)"
    m = re.fullmatch(_CHG + r"\s+(?:the\s+)?" + kinds + r"\s+(?:of|for)\s+(?P<n>.+?)\s+(?:to|as|=)\s*(?P<v>.+)", t) or \
        re.fullmatch(_CHG + r"\s+(?P<n>.+?)(?:'s)?\s+" + kinds + r"\s+(?:to|as|=)\s*(?P<v>.+)", t)
    if m:
        f, v = m["f"], m["v"].strip()
        if f[:5] in ("phone", "mobil"):
            name = find(m["n"], parties)
            return {"action": "edit_party", "name": name, "phone": v} if name and re.fullmatch(r"[\d+ -]{6,20}", v) else None
        name = find(m["n"], items)
        f = "unit" if f == "unit" else "gst" if f == "gst" else "stock" if f == "stock" else \
            "buy_price" if f.startswith(("buy", "cost")) else "sell_price"
        n = re.fullmatch(_N + r"\s*(?:%|(?!lakh|thousand|haza)[a-z]+)?", v)
        if not name or f != "unit" and not n:
            return None
        return {"action": "edit_item", "name": name, f: v if f == "unit" else float(n[1].replace(",", ""))}
    m = re.fullmatch(r"(?:delete|remove)\s+(?:the\s+)?(?:(item|product|customer|supplier|party)\s+)?(.+)", t)
    if m:
        item, party = find(m[2], items), find(m[2], parties)
        if m[1] in ("item", "product") or not m[1] and item and not party:
            return {"action": "delete", "table": "items", "name": item or _cased(raw, m[2])}
        if m[1] or party and not item:
            return {"action": "delete", "table": "parties", "name": party or _cased(raw, m[2])}
    return None


def _quick_party(s, raw):
    """New people and items: "add customer Ramesh phone 98765 43210", "open khata for Sita", "add item rice, bag, sell 1200"."""
    t = s.strip(" .!")
    m = re.fullmatch(r"(?:add|create|new|open)\s+(?:a\s+|an\s+|new\s+)*(?:(?:customer|supplier|party|khata|ledger)(?:\s+account)?(?:\s+(?:for|named|called|name))?|"
                     r"account\s+for)\s+([^\W\d][^\d,]{1,50}?)(?:\s*,?\s*(?:with\s+)?(?:phone|mobile|number|ph)?(?:\s+(?:no\.?|number))?\s*(\+?\d[\d -]{5,18}))?", t)
    if m and not re.search(r"\b(?:as|column|user|role)\b", m[1]):
        return dict({"action": "add_party", "name": _cased(raw, m[1])}, **({"phone": m[2]} if m[2] else {}))
    m = re.fullmatch(r"(?:add|create|new)\s+(?:a\s+|an\s+|new\s+)*(?:item|product)\s*:?\s+(.+)", t)
    if not m:
        return None
    cut = re.search(r"\s*,|\s+(?:at|unit|sell\w*|buy\w*|cost|gst|stock|opening|alert|warn)\b", m[1])
    name, tail = (m[1][:cut.start()], m[1][cut.start():]) if cut else (m[1], "")
    n = re.fullmatch(r"(.*[^\W\d]\S*)\s+" + _N, name)
    if n and not re.search(r"\b(?:sell|at)\b", tail):  # "add item Soap 520", "add item Soap 520 stock 10"
        name, tail = n[1], " sell " + n[2] + tail
    out = {"action": "add_item", "name": _cased(raw, name)}
    for f, rx in (("sell_price", r"(?:\bsell\w*(?:\s+price)?|\bat)\s+(?:at\s+)?"), ("buy_price", r"\b(?:buy\w*|cost)(?:\s+price)?\s+(?:at\s+)?"),
                  ("stock", r"\bstock\s+"), ("low_alert", r"\b(?:alert|warn)(?:\s+(?:me\s+)?(?:at|below))?\s+"), ("gst", r"\bgst\s+")):
        n = re.search(rx + _N, tail)
        if n:
            out[f] = float(n[1].replace(",", ""))
    g, u = _GST.search(tail), re.search(r"\bunit\s+([a-z]+)", tail) or re.search(r",\s*(bags?|kg|pcs|box|packets?|litres?|dozen|bori)\b", tail)
    if g:
        out["gst"] = float(g[1] or g[2])
    if u:
        out["unit"] = {"bags": "bag", "bori": "bag", "packets": "packet", "litres": "litre"}.get(u[1], u[1])
    return out


def _when(a, s):
    """"kal" / "yesterday" → yesterday's date."""
    if re.search(r"\b(kal|yesterday)\b", s):
        a["date"] = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    return a


def _who(name, known):
    name = name.strip()
    return next((p for p in known if p.lower() == name), name.title())


_EXPENSE_WORDS = {"rent": "rent", "kiraya": "rent", "bijli": "electricity", "electricity": "electricity", "light": "electricity",
                  "salary": "salary", "pagar": "salary", "pagaar": "salary", "tankhwah": "salary", "transport": "transport", "bhada": "transport", "petrol": "fuel",
                  "diesel": "fuel", "tea": "tea", "chai": "tea", "repair": "repairs", "internet": "internet", "phone": "phone",
                  "mobile": "phone", "water": "water", "paani": "water", "driver": "transport", "truck": "transport", "tempo": "transport", "electrician": "repairs", "plumber": "repairs",
                  "fix": "repairs", "fixing": "repairs", "mechanic": "repairs", "mistri": "repairs", "mistry": "repairs", "carpenter": "repairs", "servicing": "repairs", "ac service": "repairs", "cleaning": "cleaning", "safai": "cleaning", "sweeper": "cleaning", "packing": "packing"}


def _quick_money(s, parties):
    """Money in / out and expenses: "ramesh se 2000 aaye", "ramesh paid 2000", "paid 5000 to kumar traders",
    "kumar traders ko 5000 diye online", "bijli ka bill 1340 bhara online", "rent 8000 paid"."""
    mode = "bank" if re.search(r"\b(online|upi|bank|gpay|phonepe|paytm|neft|cheque)\b", s) else "cash"
    num = lambda x: float(x.replace(",", ""))  # noqa: E731
    # "yesterday gave 768 to Peter": the day is no name (the date is read from the whole sentence)
    s = re.sub(r"^\W*(?:(?:yesterday|today|now|just now|this (?:morning|evening)|kal|aaj|abhi)\b\W*(?:(?:shaam|subah)\s+(?:ko\s+)?)?)+", " ", s)
    m = re.fullmatch(r"\s*(?:(?:add|enter|record|new)\s+)?(?:an?\s+)?(?:expense|spent|kharcha)\s+(?:of\s+)?" + _N + r"\s+(?:rupees\s+)?(?:(?:for|on|in)\s+)?"
                     r"([a-z][a-z ]{1,38}?)(?:\s+(?:by\s+|in\s+)?(?:cash|online|upi|bank|gpay|phonepe|paytm|yesterday|today|kal))*\s*", s)
    if m and not re.search(r"\b(?:cancel|delete|remove|galat|wrong|mistake|hata\w*|mita\w*)\b", m[2]):
        return {"action": "expense", "category": m[2].strip(), "amount": num(m[1]), "mode": mode}
    cat = next((v for k, v in _EXPENSE_WORDS.items() if re.search(r"\b" + k + r"\b", s)), None)
    m = re.search(r"\b" + _N + r"\b", s)
    if cat and (len(re.findall(r"\d[\d,.]*", s)) > 1 or re.search(_N + r"\s*(?:" + "|".join(_UNITS) + r")\b", s)):
        return None  # "rent for 2 months 16000": which number is the money? Let the model read it
    if cat and cat != "salary" and _find_name(s, parties)[0]:
        return None  # "180 tea arrived from Kavita": goods, not a cup of tea
    if cat and m and re.search(r"\b(bhara|bhari|diya|diye|paid|pay|spent|kharcha|kharch|bill|lage)\b", s) and not re.search(_SELL + "|" + _BUY, s):
        return {"action": "expense", "category": cat, "amount": num(m[1]), "mode": mode}
    if cat and m and re.fullmatch(r"\s*(?:[a-z]+\s+){1,2}" + _N + r"\s*(?:rupees\s*|cash\s*|upi\s*|online\s*)?", s) or \
            cat == "salary" and m and re.fullmatch(r"\s*salary\s+" + _N + r"\s+(?:to|for)\s+[a-z ]+", s):
        return dict({"action": "expense", "category": cat, "amount": num(m[1]), "mode": mode},
                    **({"note": s.split(" to ")[-1].split(" for ")[-1].strip().title()} if cat == "salary" and re.search(r" (?:to|for) ", s) else {}))
    known, rest = _find_name(s, parties)
    k = known and re.fullmatch(r"\s*(?:i\s+|we\s+)?(?:paid|gave|sent)\s+(?:to\s+)?\x00\s+" + _N + r"\s*(?:rupees\s*)?(?:(?:in|by|via)\s+)?(?:cash|online|upi|bank)?\s*", rest)
    if k:
        return {"action": "payment", "party": known, "direction": "paid", "amount": num(k[1]), "mode": mode}
    pats = [(r"^\s*([a-z][a-z .]{1,40}?)\s+ne\s+" + _N + r"\s+(?:rupees?\s+)?(?:diye|diya|de diye|bheje|bheja|pay kiye)\b", "received"),
            (r"^\s*([a-z][a-z .]{1,40}?)\s+(?:se|from)\s+" + _N + r"\s+(?:rupees?\s+)?(?:aaye|aaya|aya|aye|mile|mila|received|got|aa gaye)\b", "received"),
            (r"^\s*(?:received|got)\s+" + _N + r"\s+from\s+([a-z][a-z .]{1,40}?)\s*(?:\b(?:in|by|via|cash|online|upi)\b.*)?$", "received*"),
            (r"^\s*([a-z][a-z .]{1,40}?)\s+(?:paid|gave|ne diye|ne diya|ne bheje)\s+(?:me\s+|us\s+)?" + _N + r"(?![\d,.]*\d|\s+to\b)", "received"),
            (r"^\s*([a-z][a-z .]{1,40}?)\s+(?:ko|to)\s+" + _N + r"\s+(?:rupees?\s+)?(?:diye|diya|de diye|paid|bheje|bheja)\b", "paid"),
            (r"^\s*(?:paid|gave|sent)\s+" + _N + r"\s+to\s+([a-z][a-z .]{1,40}?)\s*(?:\b(?:in|by|via|cash|online|upi)\b.*)?$", "paid*")]
    for rx, direction in pats:
        m = re.search(rx, s)
        if m:
            name, amount = (m[2], m[1]) if direction.endswith("*") else (m[1], m[2])
            name = name.strip(" .")
            name = re.sub(r"\s+(in|by|via)$", "", re.sub(r"\s+(?:against|for|towards|of|last|old|his|her|their|today|yesterday)\b.*$", "", name.strip()))
            name = re.sub(r"^ko\s+|\s+(?:paid|came(?:\s+and)?)$", "", name)  # "9 january ko bhavesh", "suresh came and paid"
            inside = _find_name(name, parties)[0]
            if inside and inside.lower() != name and name.endswith(inside.lower()):
                return None  # "note Ramesh": something stands before a name we know
            if name in ("i", "we", "maine", "humne") or cat or re.search(r"\b(?:supplier|customer|note|please|write|so|ok|hi|boss|yesterday|today|morning|now|ki|ka|ke|me|mein|pe|par|se|gpay|phonepe|paytm|on|udhaa?r|baaki)\b", name) \
                    or re.search(_N + r"\s*(?:" + "|".join(_UNITS) + r")\b", s) or gujarati.goods_in(s) \
                    or re.search(r"(?:\b(?:at|rate|price|bhav)\b|@)\s*(?:of\s+)?" + _N + r"|" + _N + r"\s*(?:each|apiece|per)\b", s):
                return None  # no name, or goods and not money
            return {"action": "payment", "party": _who(name, parties), "direction": direction.rstrip("*"),
                    "amount": num(amount), "mode": mode}
    return None


_SHOW = r"(?:please\s+)?(?:(?:show|give|open|see|print|download|export)\s+)?(?:me\s+)?(?:my\s+|our\s+|the\s+)?"


def _quick_accounts(s, raw, items, parties):
    """The accountant's words: "balance sheet", "trial balance", "cash book", "ledger of Ramesh", "overdue", "cash in hand",
    "close books up to 30 nov 2026", "opening cash 20000", "opening balance of Ramesh 5000 to get"."""
    t = re.sub(r"\s+", " ", s).strip(" ?.!")
    money = lambda x: float(x.replace(",", ""))  # noqa: E731
    m = re.fullmatch(r"(?:close|lock)\s+(?:the\s+|my\s+)?(?:books?|accounts?|period|entries)\s+(?:up\s*to|upto|till|until|to|before)\s+(.+)", t)
    if m:
        day, rest = _said_date(" " + m[1] + " ")
        p = _period(m[1])
        day, rest = (p[1], "") if p and not day else (day, rest)  # "yesterday", "last month"
        return {"action": "lock_books", "date": day} if day and not rest.strip() else None
    if re.fullmatch(r"(?:open|unlock|reopen)\s+(?:the\s+|my\s+)?(?:books|accounts|period)(?:\s+again)?", t):
        return {"action": "lock_books", "date": ""}
    m = re.fullmatch(r"(?:add\s+|set\s+)?(?:(?:opening\s+(?:balance\s+)?(?:of\s+|in\s+)?(?P<a>cash|bank))|(?P<b>cash|bank)\s+opening(?:\s+balance)?)\s*(?:is|of|=|:|balance)?\s*" + _N, t)
    if m:
        return {"action": "transfer", "src": "owner", "dst": m["a"] or m["b"], "amount": money(m[3]), "note": "Opening balance"}
    if re.search(r"\bopening\b", t):
        who, rest = _find_name(t, parties)
        n = re.findall(_N, rest)
        left = re.sub(_N + r"|\x00|\b(?:opening|balance|of|for|is|to|set|add|rupees|the)\b|[=:,]", " ", rest)
        way = re.fullmatch(r"\s*(?:(get|receive|owes? me|udhaa?r|debit|dr)|(pay|give|i owe|we owe|credit|cr))?\s*", left)
        if who and len(n) == 1 and way and (way[1] or way[2]):
            return {"action": "edit_party", "name": who, "opening": money(n[0]) * (-1 if way[2] else 1)}
        return None
    kinds = r"balance\s*sheet|trial\s*balance|profit\s*(?:and|&|n)\s*loss(?:\s+(?:account|statement))?|p\s*&\s*l|p and l|cash\s*book|bank\s*book|" \
            r"gst\s+(?:report|summary|return)|overdue|aging|ageing|outstanding|late\s+payments?|who\s+is\s+late"
    m = re.fullmatch(_SHOW + r"(" + kinds + r")(?:\s+(?:report|list))?(?:\s+(?:of|for|as on|as of|on|in))?(\s+.+)?", t)
    if m:
        w = re.sub(r"\s+", "", m[1])
        kind = "balance_sheet" if w == "balancesheet" else "trial_balance" if w == "trialbalance" else "ledger" if w in ("cashbook", "bankbook") else \
            "gst" if w.startswith("gst") else "profit" if w.startswith("p") else "overdue"
        a = {"action": "report", "kind": kind}
        if kind == "ledger":
            a["account"] = w[:4]
        period = _period(m[2] or "")
        if m[2] and not period:
            day, rest = _said_date(m[2] + " ")
            if not day or rest.strip():
                return None
            period = ("0001-01-01" if kind in ("balance_sheet", "trial_balance") else day, day)
        if not period:
            period = (fin_year(today())[:4] + "-04-01", today()) if kind in ("ledger", "profit") else (today()[:8] + "01", today()) if kind == "gst" else None
        if period:
            a["to"] = period[1]
            if kind not in ("balance_sheet", "trial_balance", "overdue"):
                a["from"] = period[0]
        if re.match(r"(?:please\s+)?(?:download|export)\b", t):
            a["action"] = "export_report"
        return a
    m = re.fullmatch(_SHOW + r"(?:ledger|account|khata)\s+(?:of|for)\s+(.+)", t) or re.fullmatch(_SHOW + r"(.+?)(?:'s|\s+ka|\s+ki)?\s+(?:ledger|khata)", t)
    if m:
        name = m[1].strip()
        known = next((n for n in list(parties) + list(items) + ["cash", "bank"] if n.lower() == name), None)
        return {"action": "export_report" if re.match(r"(?:please\s+)?(?:download|export)\b", t) else "report", "kind": "ledger", "account": known} if known else None
    if re.fullmatch(_SHOW + r"(?:how much\s+)?(?:(?:cash|money)\s+(?:in\s+hand|do i have|balance|now|kitna hai)|bank\s+balance|cash\s+(?:and|&)\s+bank(?:\s+balance)?|"
                    r"(?:kitna\s+)?(?:cash|paisa)\s+(?:kitna\s+)?hai)", t):
        return {"action": "report", "kind": "money"}
    return None


def _quick_transfer(s, raw):
    """Money that is no sale, purchase, payment or expense: "deposited 5000 in bank", "withdrew 2000 from bank", "owner put 50000",
    "took 3000 for home", "took loan 100000 from HDFC in bank", "repaid loan 5000 to HDFC", "received commission 500"."""
    t = re.sub(r"\s+", " ", s).strip(" .!")
    place = "bank" if re.search(r"\b(?:bank|upi|online|neft|cheque)\b", t) else "cash"
    end = r"(?:\s+(?:cash|rupees|(?:in|into|to|from|by|via)\s+(?:the\s+|my\s+)?(?:cash|bank|upi|online|cheque)))*"
    move = lambda src, dst, n, **more: dict({"action": "transfer", "src": src, "dst": dst, "amount": float(n.replace(",", ""))}, **more)  # noqa: E731
    for rx, src, dst in (
            (r"(?:i |we )?(?:deposited|deposit|put)\s+(?:cash\s+)?" + _N + r"(?:\s+(?:cash|rupees))?\s+(?:in|into|to)\s+(?:the\s+|my\s+)?bank", "cash", "bank"),
            (r"(?:cash|bank)\s+deposit(?:ed)?(?:\s+of)?\s+" + _N, "cash", "bank"), (r"(?:bank\s+(?:me|mein)\s+)" + _N + r"\s+(?:jama|dala|daale|dale)(?:\s+(?:kiya|kiye|kare))?", "cash", "bank"),
            (r"(?:i |we )?(?:withdrew|withdraw|took|taken)\s+(?:cash\s+)?" + _N + r"(?:\s+(?:cash|rupees))?\s+(?:from|out of)\s+(?:the\s+|my\s+)?(?:bank|atm)", "bank", "cash"),
            (r"(?:cash|bank|atm)\s+withdraw(?:al|n)?(?:\s+of)?\s+" + _N, "bank", "cash"), (r"bank\s+se\s+" + _N + r"\s+(?:nikala|nikale|nikaale)", "bank", "cash"),
            (r"(?:i|we|owner)\s+(?:put|invested|added|brought)(?:\s+in)?\s+" + _N + r"(?:\s+(?:in|into)\s+(?:the\s+)?(?:shop|business))?" + end, "owner", place),
            (r"(?:add(?:ed)?\s+|new\s+)?capital(?:\s+of)?\s+" + _N + end, "owner", place),
            (r"(?:i|we|owner)?\s*(?:took|withdrew|used)\s+" + _N + r"\s+(?:for\s+)?(?:home|house|personal(?:\s+use)?|myself|ghar|family)" + end, place, "owner"),
            (r"(?:owner\s+(?:took|withdrew)|drawings?(?:\s+of)?|ghar\s+(?:ke\s+liye|kharch))\s+" + _N + end, place, "owner")):
        m = re.fullmatch(r"\s*" + rx, t)
        if m:
            return move(src, dst, m[1])
    who = r"([a-z][a-z .&]{1,30}?)"
    m = re.fullmatch(r"(?:i |we )?(?:took|got|received|take)\s+(?:a\s+)?loan\s+(?:of\s+)?" + _N + r"\s+from\s+" + who + end, t) or \
        re.fullmatch(r"loan\s+(?:of\s+)?" + _N + r"\s+from\s+" + who + end, t)
    if m:
        return move(_loan(raw, m[2]), place, m[1], group="loan")
    m = re.fullmatch(r"(?:i |we )?(?:repaid|paid\s+back|returned|paid)\s+(?:the\s+)?loan\s+(?:of\s+)?" + _N + r"\s+(?:to|of)\s+" + who + end, t) or \
        re.fullmatch(r"(?:i |we )?(?:repaid|paid\s+back)\s+" + _N + r"\s+(?:of\s+)?loan\s+(?:to|of)\s+" + who + end, t)
    if m:
        return move(place, _loan(raw, m[2]), m[1], group="loan")
    m = re.fullmatch(r"(?:received|got|earned)\s+(?:" + _N + r"\s+(?:as\s+|from\s+)?(commission|interest|rent|scrap sale|subsidy)|(commission|interest|rent)\s+(?:of\s+)?" + _N + r")" + end, t)
    if m:
        return move(f"{(m[2] or m[3]).capitalize()} received", place, m[1] or m[4], group="income")
    return None


def _loan(raw, name):
    name = _orig(raw, name.strip())
    name = name.upper() if name == name.lower() and len(name) <= 4 else name.title() if name == name.lower() else name
    return name if "loan" in name.lower() else name + " loan"


def _quick_bill(s, items, parties):
    """Several items in one sentence: "sold 5 bags rice at 1200 and 2 kg tea at 400 to Ramesh credit". Every part must be
    understood on its own, or none is taken."""
    parts = [x for x in re.split(r"\s+(?:and|aur|also|plus)\s+|\s*[;&+]\s*|\s*,\s+(?:and\s+)?", s.strip(" .!")) if x.strip()]
    if len(parts) < 2 or sum(bool(re.search(r"\d", x)) for x in parts) < 2:
        return None
    sale, bought = bool(re.search(_SELL, s)), bool(re.search(_BUY, s))
    who = next((p for p in sorted(parties, key=len, reverse=True) if p.lower() in s and re.search(r"(?<!\w)" + re.escape(p.lower()) + r"\s+(?:ne|ko|se)\b", s)), None)
    if who:  # Hindi: "ramesh ne … aur … liya" is a sale to him. One plain line tells the direction, then the lines are read in English
        mark = re.compile(r"(?<!\w)" + re.escape(who.lower()) + r"\s+(ne|ko|se)\b")
        bare = mark.sub(" ", s)
        verb = next((m[0] for _, rx in _H_VERBS for m in [rx.search(bare)] if m), "")
        one = _hinglish(f" {who.lower()} {mark.search(s)[1]} 1 bag x {verb} ", ["x"], [who])
        if not one:
            return None
        sale, bought = one["action"] == "sale", one["action"] == "purchase"
        for rx in [rx for _, rx in _H_VERBS] + [re.compile(_H_WE + "|" + _H_FROM_US + "|" + _H_TO_US)]:
            parts = [rx.sub(" ", mark.sub(" \x01 ", x)) for x in parts]
        parts = [x.replace("\x01", f" {'to' if sale else 'from'} {who.lower()} , ") for x in parts]
    elif re.search(r"\b(?!(?:hum|main)\s)[a-z]+\s+ne\b", s):
        return None  # somebody the books do not know did it: ask
    if sale == bought:
        return None
    tail = [x for x in parts if not re.search(r"\d", x)]  # "…, to Ramesh, credit": belongs to the whole bill
    parts = [x for x in parts if re.search(r"\d", x)]
    parts[-1] = " ".join([parts[-1]] + tail)
    verb, strip = ("sold" if sale else "bought"), _SELL if sale else _BUY
    lines = []
    for x in parts:
        a = _quick_slots(f" {verb} " + re.sub(r"\s+", " ", re.sub(strip, " ", x)).strip() + " ", items, parties)
        if not a or a["action"] != ("sale" if sale else "purchase"):
            return None
        lines.append(a)
    who = {a["party"] for a in lines if a["party"]}
    if len(who) > 1 or len({a["item"].lower() for a in lines}) < len(lines):
        return None
    paid = next((v for k, v in _PAID.items() if re.search(r"\b" + k + r"\b", s)), None)
    return dict({"action": "bill", "kind": "sale" if sale else "purchase", "party": who.pop() if who else "",
                 "lines": [{f: a[f] for f in ("item", "qty", "rate", "gst", "unit") if f in a} for a in lines]}, **({"paid": paid} if paid else {}))


def _quick_return(s, items, parties):
    """Goods back: "Ramesh returned 1 bag rice", "return 2 bags rice to Kumar Traders", "ramesh ne 1 bag rice wapas kiya"."""
    if not re.search(r"\b(?:return(?:ed|s)?|wapas|lauta\w*|gave back|sent back)\b", s) or re.search(r"\b(?:not|never|nahi|don'?t)\b", s):
        return None
    t = re.sub(r"\b(?:sales?|purchase)\s+returns?\b", lambda m: " purchaseback " if m[0].startswith("p") else " saleback ", s)
    party, t = _find_name(t, parties)
    if party:
        t = t.replace("\x00", "\x01")
    item, t = _find_name(t, items)
    if not party or not item:
        return None
    back_to_them = bool(re.search(r"\bpurchaseback\b|\bto\s+\x01|\x01\s+ko\b", t))
    from_them = bool(re.search(r"\bsaleback\b|\bfrom\s+\x01|\x01\s+(?:se|ne)\b|^\W*\x01\s+(?:has\s+)?(?:returned|returns|gave back|sent back)\b", t))
    nums = re.findall(_N, _GST.sub(" ", t))
    left = [w for w in re.findall(r"[^\s\d,.\x00\x01]+", t) if w not in _FILL and w not in
            {"return", "returned", "returns", "wapas", "lauta", "lautaya", "lautaye", "gaya", "gave", "sent", "back", "goods", "saleback", "purchaseback", "kiya", "kiye", "kar", "diya", "diye", "has", "have"}]
    if back_to_them == from_them or not 1 <= len(nums) <= 2 or left:
        return None
    a = {"action": "sale" if from_them else "purchase", "back": True, "party": party, "item": item, "qty": float(nums[0].replace(",", ""))}
    if len(nums) == 2:
        a["rate"] = float(nums[1].replace(",", ""))
    unit = re.search(_N + r"\s*(" + "|".join(sorted(_UNITS, key=len, reverse=True)) + r")\b", t)
    if unit:
        a["unit"] = _UNITS[unit[2]]
    paid = next((v for k, v in _PAID.items() if re.search(r"\b" + k + r"\b", s)), None)
    return dict(a, paid=paid) if paid else a


_UNITS = {"bag": "bag", "bags": "bag", "bori": "bag", "kg": "kg", "kgs": "kg", "kilo": "kg", "pcs": "pcs", "pc": "pcs", "piece": "pcs",
          "pieces": "pcs", "nos": "pcs", "box": "box", "boxes": "box", "packet": "packet", "packets": "packet", "litre": "litre",
          "litres": "litre", "l": "litre", "dozen": "dozen", "carton": "carton", "cartons": "carton",
          "pkt": "packet", "sack": "bag", "sacks": "bag", "katta": "bag", "ltr": "litre", "peti": "box", "tin": "tin", "tins": "tin", "dabba": "tin", "roll": "roll", "rolls": "roll",
          "metre": "metre", "metres": "metre", "meter": "metre", "meters": "metre", "nag": "pcs", "darjan": "dozen",
          "strip": "strip", "strips": "strip", "patta": "strip", "patti": "strip", "bottle": "bottle", "bottles": "bottle"}
_FILL = set("""a an the of at for rate rates each per ka ke ki me mein main se ko ne hai he i we maine humne on by in and rupees rupee rupaye
price please add enter record new entry paid pay payment will he she they yesterday today kal aaj customer supplier to from with @ , . - =""".split()) | set(_UNITS) | set(_PAID)


def _find_name(s, known):
    """The longest known name in the sentence → (name, the sentence without it) or (None, s)."""
    for n in sorted(known, key=len, reverse=True):
        m = n.lower() in s and re.search(r"(?<!\w)" + re.escape(n.lower()) + r"(?!\w)", s)  # a pattern only for names that can match: shops have thousands
        if m:
            return n, s[:m.start()] + " \x00 " + s[m.end():]
    return None, s


def _all_names(s, known):
    """Every known name in the sentence ("Rice" inside "Basmati Rice" does not count twice)."""
    out = []
    while True:
        n, s = _find_name(s, known)
        if not n:
            return out
        out.append(n)


# Hindi in English letters. The small word after the name says who did it, the verb alone does not: "ramesh ne ... liya" = he took
# it (a sale), "ramesh se ... liya" = we took it from him (a purchase), "ramesh ko ... diya" = we gave it to him.
_H_TAKE = r"(?:le\s+)?(?:liya|liye|li)|kharid\s+(?:liya|liye|li)|kharida|kharidi|kharide|le\s+(?:gaya|gaye|gayi)|uthaya|uthaye|uthayi"
_H_GIVE = r"(?:de\s+)?(?:diya|diye|di)|bheja|bheje|bheji|(?:pay|jama)\s+(?:kiya|kiye|ki)"
_H_SELL = r"(?:becha|beche|bechi)(?:\s+(?:diya|diye|di))?|bech\s+(?:diya|diye|di)"
_H_GOT = r"aa\s+(?:gaya|gaye|gayi)|aaya|aaye|aayi|aya|aye|mila|mile|mili"
_H_VERBS = [(k, re.compile(r"\b(?:" + v + r")\b")) for k, v in (("sell", _H_SELL), ("take", _H_TAKE), ("give", _H_GIVE), ("got", _H_GOT))]
_H_FROM_US = r"\b(?:humse|hamse|mujhse|(?:hum|ham|mujh|hamare|humare|apne)\s+se)\b"
_H_TO_US = r"\b(?:hume|hamen?|humko|hamko|mujhe|mujhko)\b"
_H_WE = r"\b(?:maine|humne|hamne|hum\s+ne|main\s+ne)\b"
_H_NUMBERS = dict(zip("ek do teen char chaar paanch panch chhe che saat sat aath nau das gyarah barah pandrah bees pachees pachis tees pachas sau".split(),
                      (1, 2, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 9, 10, 11, 12, 15, 20, 25, 25, 30, 50, 100)))
_H_REST = set("hai hain tha the thi abhi aaj kal bhav daam hisab rupay rupaye rupya rupees total nakad".split()) - {"total"}
_H_NO_NAME = set("""maine humne hamne hum ham main mujh mujhe hume hamare humare apne us usne unhone un is isne in kis kisne sab total bill maal paisa paise rate bhav daam hisab
customer grahak dukan dukaan shop bank cash upi online wale wala wali driver aadmi ladke staff""".split())


def _hinglish(s, items, parties):
    """"ramesh ne 5 bag rice liya 1200 me", "kumar traders se 10 bori cheeni li", "sita ko 2000 online diye" → the action;
    None = not such a sentence; False = it is one, but not a clear one: nothing may guess its direction."""
    t = re.sub(r"\b(" + "|".join(_H_NUMBERS) + r")(?=\s+(?:" + "|".join(_UNITS) + r")\b)", lambda m: str(_H_NUMBERS[m[1]]), " " + _GST.sub(" ", s) + " ")
    bhai = r"(?:\s*(?:bhai|ben|behen|ji|bhaiya|sahab))?"
    by_length = sorted(parties, key=len, reverse=True)
    verb_names = [p for p in parties if any(rx.fullmatch(p.lower()) for _, rx in _H_VERBS)]  # Diya is a name, and "gave"
    party, end = next(((p, end) for end in (r"(?=\s+(?:ne|ko|se|ke)\b)", r"(?!\w)") for p in by_length
                       if (end[2] == "=" or p not in verb_names) and p.lower() in t and re.search(r"(?<!\w)" + re.escape(p.lower()) + bhai + end, t)), (None, ""))
    if party:
        t = re.sub(r"(?<!\w)" + re.escape(party.lower()) + bhai + end, " \x01 ", t, count=1)
    many = bool(_all_names(t, [p for p in parties if p not in verb_names]))
    known_rest = t
    t = re.sub(r"\s+", " ", re.sub(_H_WE, " ", t))
    if not party:  # a name the books do not know yet, in front: "suresh ne 5 bag rice liya"
        m = re.match(r"\W*(?:(?:kal|aaj)\s+)?([a-z]{3,}(?:\s+[a-z]{2,})?)\s+(?:ne|ko|se)\b", t)
        words = {w for i in items for w in i.lower().split()} | set(_UNITS) | _H_NO_NAME | set(_EXPENSE_WORDS) | (_FILL - {"entry"})
        if not m or words & set(m[1].split()):
            return None
        party, t = m[1].title(), t[:m.start(1)] + " \x01 " + t[m.end(1):]
    case = re.search(r"\x01\s+(ne|ko|se|ke)\b", t)
    case = case and case[1]
    verbs, left = [], t
    for k, rx in _H_VERBS:
        if rx.search(left):
            verbs.append(k)
            left = rx.sub(" \x02 ", left, count=1)
    if not verbs:
        return False if case == "ne" and re.search(r"\d", t) and not re.search(r"\b(?:wapas|return\w*)\b", t) else None
    if not case and verbs != ["take"]:
        return None
    if many or len(verbs) > 1 or _OTHER_TIME.search(s) or _TALK.search(s) or _NOT_AN_ENTRY.search(s):
        return False
    verb, we = verbs[0], bool(re.search(_H_WE, known_rest))
    from_us, to_us = bool(re.search(_H_FROM_US, left)), bool(re.search(_H_TO_US, left))
    left = re.sub(_H_FROM_US + "|" + _H_TO_US, " ", left)
    out = {("ne", "take"): "out", ("ne", "give"): "in", ("ko", "give"): "out", ("ko", "sell"): "out", ("se", "take"): "in", ("se", "got"): "in",
           ("ke", "got"): "in", (None, "take"): "out" if re.search(r"\ble\s+ga", t) else None}.get((case, verb))  # which way it went
    if case == "ne" and verb == "sell" and to_us:
        out = "in"
    if not out or from_us and out == "in" or to_us and out == "out" or we and case == "ne":
        return False
    item, left = _find_name(left, items)
    if not item:  # "chawal" is the shop's Rice
        for names, said in gujarati._GOODS.items():
            known = next((i for i in items if i.lower() in names.split("|")), None)
            said = [w.replace("_", " ") for w in said.split("|")[-1].split()] + names.split("|")
            m = known and re.search(r"\b(?:" + "|".join(sorted(map(re.escape, said), key=len, reverse=True)) + r")\b(?:\s+patti\b)?", left)
            if m:
                item, left = known, left[:m.start()] + " \x00 " + left[m.end():]
                break
    unit = re.search(_N + r"\s*(" + "|".join(sorted(_UNITS, key=len, reverse=True)) + r")\b", left)
    numbers = [(m.start(), float(m[1].replace(",", ""))) for m in re.finditer(_N, left)]
    words = [w for w in re.findall(r"[^\s\d,.!\x00\x01\x02]+", re.sub(_N, " ", left)) if w not in _FILL and w not in _H_REST]
    paid = next((v for k, v in _PAID.items() if re.search(r"\b" + k + r"\b", s)), None)
    if not item and not unit:  # money
        if len(numbers) != 1 or words and words != ["paytm"] or paid == "credit" or case == "ke" and verb != "got":
            return False if case == "ne" or not words or len(numbers) == 2 else None  # "driver ko ... diye": the expense rules may know it
        return {"action": "payment", "party": party, "direction": "paid" if out == "out" else "received", "amount": numbers[0][1],
                "mode": "bank" if paid == "bank" or re.search(r"\b(?:paytm|neft|cheque)\b", s) else "cash"}
    if not item and 1 <= len(words) <= 3 and " ".join(words) in re.sub(r"\s+", " ", left) and all(re.fullmatch(r"[^\W\d_]+", w) for w in words):
        item, words = " ".join(words).title(), []  # a new item: the card says so
    elif item and words and len(words) < 3 and " ".join(words) + " \x00" in re.sub(r"\s+", " ", left) and all(re.fullmatch(r"[^\W\d_]+", w) for w in words):
        item, words = " ".join(words).title() + " " + item, []  # "basmati rice" is not the shop's Rice
    if not item or words or not 1 <= len(numbers) <= 2 or len(numbers) == 2 and not unit:
        return False
    if unit:
        qty = next(n for at, n in numbers if at == unit.start())
        rate = next((n for at, n in numbers if at != unit.start()), None)
    else:
        qty, rate = numbers[0][1], None
        if not re.search(_N + r"\s+\x00", left):
            return False  # "ramesh ne rice 1200 me liya": how many?
    a = {"action": "sale" if out == "out" else "purchase", "party": party, "item": item, "qty": qty}
    if rate is not None:
        a["rate"] = rate
    if unit:
        a["unit"] = _UNITS[unit[2]]
    _add_gst(a, s)
    return dict(a, paid=paid) if paid else a


def _quick_slots(s, items, parties):
    """A sale or purchase in any word order: find the two names, the two numbers and the verb, then make sure nothing is
    left over. A word it can't place means it does not understand: then it says nothing (the model or the person decides).
    "sold rice 5 bags to ramesh at 1200", "ramesh bought 5 bags rice at 1200", "2 bori chawal sita ko 1500 me becha"."""
    if _OTHER_TIME.search(s) or _TALK.search(s):
        return None
    if len(_all_names(s, [p for p in parties if not any(rx.fullmatch(p.lower()) for _, rx in _H_VERBS)])) > 1:
        return None  # "sold rice to Sita and got 500 from Ramesh": two entries
    t = " " + re.sub(r"\bpay(?:s|ing)?\s+later\b", "later", _GST.sub(" ", s)) + " "
    party, t = _find_name(t, parties)
    if party:
        t = t.replace("\x00", "\x01")
        m = re.search(r"\b(?:to|from)\s+\x01\s+([a-z]+)(?=\s+(?:at|@|for|on|cash|credit|upi|bank|udhaa?r)\b|\s*$)", t)
        if m and m[1] not in _FILL and m[1] not in {i.split()[0].lower() for i in items if i.split()} and not re.fullmatch(_SELL_W + "|" + _BUY_W, m[1]):
            party, t = f"{party} {m[1].title()}", t[:m.start(1)] + t[m.end(1):]  # "Ramesh Kumar" is not Ramesh
    t = re.sub(r"\x01\s+sold\s+(?:to\s+)?(?:us|me)\b", " from \x01 bought ", t)  # he sold, so we bought
    from_us = party and re.search(r"\bfrom\s+(?:us|me|our\s+(?:shop|store))\b", t)  # "Ali got 18 kg from our shop": we sold it
    if from_us:
        t = t[:from_us.start()] + " " + t[from_us.end():]
        t = re.sub(r"\b(?:got|collected)\b", " ", t)
    item, t = _find_name(t, items)
    # goods coming in, without a word for buying: "add new stock for biscuits 10 box at 250", "10 box biscuits aaya"
    if item and not re.search(_SELL, t) and (re.search(r"\bstock\b", t) and re.search(r"\b(?:add|put|new|more|increase|restock|purchase|received|got|came|in)\b", t)
                                             or re.search(r"\b(?:restock(?:ed)?|aaya|aaye|aayi|came|arrived)\b", t)
                                             or re.search(r"\b(?:add|put|received|got)\b", t) and re.search(_N + r"\s*(?:" + "|".join(_UNITS) + r")\b", t)):
        t = re.sub(r"\b(?:(?:to|in|into|for|of)\s+)?(?:the\s+|my\s+)?(?:new\s+|more\s+)?stock\b", " ", t)
        t = re.sub(r"\b(?:update|put|increase|restock(?:ed)?|received|got|came|arrived|aaya|aaye|aayi|more|also|in|purchase|" + _BUY_W + r")\b", " ", t) + " purchase "
    by_them = bool(party and re.search(r"^\W*(?:(?:kal|aaj|yesterday|today)\s+)?\x01\s+(?:ne\s+)?(?:" + _BUY_W + r"|took|takes|taken|le gaya|le gayi)\b", t)
                          or re.search(r"\b(?:" + _BUY_W + r"|taken)\s+by\s+\x01", t))
    by_them = by_them or bool(from_us and not re.search(_SELL, t))
    if re.search(_SELL_W.join((r"\b(?:", r")\s+by\s+\x01")), t) or not by_them and re.search(r"\x01\s+(?:(?!to\b|from\b|at\b)\S+\s+)*(?:liya|liye|li)\b", t) and not re.search(r"\x01\s+se\b", t):
        return None  # "sold by Ramesh", "ramesh 5 bag rice liya": who sold to whom?
    sale = by_them or bool(re.search(_SELL, t) or re.search(r"\bsale\b", t))
    bought = not by_them and bool(re.search(_BUY, t) or re.search(r"\bpurchase\b", t))
    if sale == bought:
        return None
    t = re.sub(r"\b(?:" + _SELL_W + "|" + _BUY_W + r"|purchase|took|takes|taken|le gaya|le gayi)\b", " ", t)
    # who: after to / from, or before ko / se; "sold from" and "bought to" make no sense
    m = re.search(r"\b(to|from)\s+(?:\x01|([a-z][a-z.']*(?:\s+[a-z][a-z.']*){0,3}?)(?=\s*(?:,|\d|@|\b(?:at|for|on|by|in|rate|cash|credit|upi|udhaa?r|later|yesterday|today)\b|$)))", t)
    h = re.search(r"\x01\s+(ko|se)\b", t) or re.search(r"(?:^|[\s\x00])([a-z]+)\s+(ko|se)\b(?!\s*$)", t)
    if m:
        if m[1] == ("from" if sale else "to"):
            return None
        party = party or m[2].title()
        t = t[:m.start()] + " " + t[m.end():]
    elif h and not by_them:
        if h[h.re.groups] == ("se" if sale else "ko"):
            return None
        if not party:
            if h[1] in _FILL:
                return None
            party = h[1].title()
        t = t[:h.start()] + " " + t[h.end():]
    elif not party and not item and not re.match(r"\s*(?:i |we )?(?:sold|bought|purchased)\s+" + _N + r"\s*(?:" + "|".join(_UNITS) + r")\b", s):
        return None  # "sold 3 litres oil" or a known item: the app asks who it was
    t = t.replace("\x01", " ")
    numbers = list(re.finditer(_N, t))
    if len(numbers) not in (1, 2):
        return None
    unit = re.search(_N + r"\s*(" + "|".join(sorted(_UNITS, key=len, reverse=True)) + r")\b", t)
    value = lambda x: float(x[1].replace(",", ""))  # noqa: E731
    if len(numbers) == 2:
        first, second = numbers
        if unit and unit.start() == second.start() or not unit and re.search(r"(?:\bat|@|\brate)\s*$", t[:first.start()]):
            first, second = second, first  # "at 1200, 5 bags"
        qty, rate = value(first), value(second)
    elif unit and (sale or item):
        qty, rate = value(unit), None  # the usual price is used, or asked for
    elif item and re.search(_N + r"\s+(?:of\s+)?\x00", t):
        qty, rate = value(numbers[0]), None  # "sold 2 rice to Ramesh"
    else:
        return None
    left = [w for w in re.findall(r"[^\s\d,.]+", re.sub(_N, " ", t)) if w not in _FILL and w != "\x00"]
    if item and left and not bought and re.search(r"(?<!\w)" + re.escape(" ".join(left + [item.lower()])) + r"(?!\w)", s) and len(left) < 3:
        item, left = " ".join(left).title() + " " + item, []  # "basmati rice" is another item than rice: the card says it is new
    if item and left or not item and not 1 <= len(left) <= 3:
        return None
    if not item:
        if " ".join(left) not in re.sub(r"\s+", " ", t) or not all(re.fullmatch(r"[^\W\d_]+", w) for w in left):
            return None
        item = " ".join(left).title()
    a = {"action": "sale" if sale else "purchase", "party": party or "", "item": item, "qty": qty}
    if rate is not None:
        a["rate"] = rate
    if unit:
        a["unit"] = _UNITS[unit[2]]
    _add_gst(a, s)
    paid = next((v for k, v in _PAID.items() if re.search(r"\b" + k + r"\b", s)), None)
    return dict(a, paid=paid) if paid else a


def _quick_ask(s, items, parties):
    """Questions about one person or one item: "how much does ramesh owe me", "ramesh ka hisaab", "what did ramesh buy",
    "how much rice is left", "rice stock", "kitna rice hai"."""
    t = s.strip(" ?.!")
    if re.search(r"\d", t):
        return None
    ask = r"(?:show|give|tell|me|my|the|please|all|of|for|with|from|to|what|is|did|does|do|how|much|many|when|last|ka|ki|ke|no|nu|ni|na|batavo|batao|kitna|kitne|kitni|hai|he|in|left|we|i|have|and|us|s|'s)"
    about = r"(?:balance|account|statement|khata|ledger|hisaab|hisab|baaki|udhaa?r|owes?|entries|sales?|purchases?|buy|bought|sell|sold|pay|paid|payments?|history|details)"
    who, rest = _find_name(t, parties)
    if who and re.search(r"\b" + about + r"\b", rest) and re.fullmatch(r"(?:\s*(?:" + ask + "|" + about + r"|\x00)(?=\s|$))+\s*", rest):
        return {"action": "report", "kind": "balances", "party": who}
    what, rest = _find_name(t, items)
    if what and re.search(r"\b(?:stock|left|kitna|kitne|kitni|how much|how many|bacha|inventory)\b", rest) and \
            re.fullmatch(r"(?:\s*(?:" + ask + r"|stock|bacha|inventory|are|there|\x00|" + "|".join(_UNITS) + r")(?=\s|$))+\s*", rest):
        return {"action": "stock", "item": what}
    return None


_TABLE_WORDS = {"items": r"items?|stock|inventory|products?", "purchases": r"purchases?|bought", "sales": r"sales?|sold",
                "parties": r"parties|party|customers?|suppliers?", "payments": r"payments?", "expenses": r"expenses?"}
_PERM_THINGS = [("sale", r"sales?|sell\w*"), ("purchase", r"purchases?|buy\w*"), ("payment", r"payments?|money"), ("expense", r"expenses?"),
                ("reports", r"reports?|profit|gst|day ?book|balances?"), ("items", r"stock|items?|products?"),
                ("parties", r"customers?|suppliers?|parties|people")]
_PERM_VERBS = [("view", r"see|view|check|look"), ("edit", r"change|edit|update|cancel|delete|correct|modify"),
               ("add", r"enter|add|create|record|collect|make|take|sell|buy")]


def _perms_in(text):
    """The permissions a phrase names: "enter payments and see reports", "see sales, stock", "export". A verb counts
    for the things after it, until the next verb; seeing never gives entering."""
    out, verbs, waiting = set(), [], []  # waiting: "enter" in "enter and cancel sales"
    for part in re.split(r"\band\b|,|\baur\b|&|\bor\b", text):
        for w in ("export", "import"):
            if re.search(r"\b" + w, part):
                out.add("data." + w)
        if re.search(r"\b(?:export|import)", part):
            continue
        now = [v for v, rx in _PERM_VERBS if re.search(r"\b(?:" + rx + r")\b", part)]
        things = [t for t, rx in _PERM_THINGS if re.search(r"\b(?:" + rx + r")\b", part)]
        if not things:
            waiting += now
            continue
        verbs, waiting = waiting + now or verbs, []
        for t in things:
            for v in verbs or ["view"]:
                out.add(t + "." + ("view" if t == "reports" else "edit" if v == "add" and t in ("items", "parties") else v))
    return sorted(out & set(PERMS))


_GIVE_ME = r"(?:[\s,]+(?:and\s+)?(?:give|tell|send|show)\s+me\b.*)?\W*$"  # "… and give me id and password"


def _quick_admin(s, roles=()):
    """Superadmin sentences: "add a notes column to items", "add user ravi as accountant", "make ravi a store keeper",
    "make a role cashier that can enter payments and see reports", "let sales staff see reports"."""
    m = re.search(r"\b(?:add|create|make)\s+(?:a\s+|an\s+|new\s+)*([a-z][a-z0-9_ ]{0,30}?)\s+(?:column|field)s?\s+"
                  r"(?:to|in|on|for)\s+(?:the\s+)?([a-z]+)(?:\s+table|\s+list)?\s*(?:as\s+(text|number|date))?\W*$", s)
    if not m:  # the other order: "add column vehicle number to sales", "new column weight for items"
        m = re.search(r"\b(?:add|create|make|new)\s+(?:a\s+|an\s+|new\s+)*(?:column|field)\s+(?:called\s+|named\s+)?([a-z][a-z0-9_ ]{0,30}?)\s+"
                      r"(?:to|in|on|for)\s+(?:the\s+)?([a-z]+)(?:\s+table|\s+list)?\s*(?:as\s+(text|number|date))?\W*$", s)
    if m:
        table = next((t for t, rx in _TABLE_WORDS.items() if re.fullmatch(rx, m[2])), None)
        if table:
            return {"action": "add_column", "table": table, "column": m[1].strip().replace(" ", "_"), "type": m[3] or "text"}
    m = re.search(r"\b(?:add|invite|create)\s+(?:a\s+)?(?:new\s+)?(?:user|person|staff)\s+([a-z0-9][a-z0-9_.-]{2,31})\s+as\s+(?:an?\s+)?"
                  r"([a-z][a-z ]{1,29}?)" + _GIVE_ME, s)
    if m:
        return {"action": "invite_user", "username": m[1], "role": m[2].strip()}
    # the role first: "create new accountant user name it "alpha1" and give me id and password"
    known = "|".join(re.escape(r.lower()) for r in sorted(roles, key=len, reverse=True))
    m = known and re.search(r"\b(?:add|invite|create|make)\s+(?:a\s+|an\s+|new\s+)*(" + known + r")\s+(?:user|person|account|login)\s+"
                            r"(?:(?:and\s+)?(?:with\s+)?(?:the\s+)?(?:user)?(?:named?|called)\s+(?:it\s+|is\s+|as\s+)?)?"
                            r"[\"'“‘]?([a-z0-9][a-z0-9_.-]{2,31})[\"'”’]?" + _GIVE_ME, s)
    if m:
        return {"action": "invite_user", "username": m[2], "role": m[1]}
    m = re.search(r"\b(?:reset|change|new|give)\s+(?:the\s+|a\s+|new\s+)*password\s+(?:of|for|to)\s+(?:user\s+)?([a-z0-9][a-z0-9_.-]{2,31})\W*$", s) or \
        re.search(r"^\s*([a-z0-9][a-z0-9_.-]{2,31})\s+forgot\s+(?:his|her|their|the)?\s*password\W*$", s)
    if m:
        return {"action": "reset_password", "username": m[1]}
    m = re.search(r"\b(?:make|create|add)\s+(?:a\s+|new\s+)*role\s+(?:called\s+|named\s+)?([a-z][a-z ]{1,29}?)\s+"
                  r"(?:that|who|which)\s+can\s+(.+)$", s)
    if m and _perms_in(m[2]):
        return {"action": "create_role", "role": m[1].strip(), "perms": _perms_in(m[2])}
    m = re.search(r"\b(?:don'?t\s+(?:let|allow)|do\s+not\s+(?:let|allow)|never\s+let|stop|disallow|block)\s+(?:the\s+)?(.+)$", s)
    m = m or re.search(r"\b(?:remove|take)\s+(?P<what>.+?)\s+(?:permission\s+)?from\s+(?:the\s+)?(?P<role>.+?)\W*$", s)
    if not m:  # "sales staff should not see reports", "store keeper can't enter purchases"
        no = re.search(r"^\s*(?:the\s+)?(?P<role>.+?)\s+(?:should\s*n[o']t|must\s*n[o']t|may\s+not|can\s*not|can'?t|is\s+not\s+allowed\s+to)\s+(?P<what>.+?)\W*$", s)
        m = no if no and any(no["role"] == r.lower() for r in roles) else None
    if m:  # before "let": "don't let sales staff see reports" must never give them reports
        said = m["role"] + " " + m["what"] + " " if "role" in m.re.groupindex else m[1]
        role = next((r for r in sorted(roles, key=len, reverse=True) if said.startswith(r.lower() + " ")), None)
        perms = _perms_in(said[len(role):]) if role else []
        return {"action": "revoke", "role": role.lower(), "perms": perms} if perms else None
    m = re.search(r"\b(?:remove|delete|block)\s+(?:the\s+)?(?:user|staff|access\s+(?:of|for))\s+([a-z0-9][a-z0-9_.-]{2,31})\W*$", s)
    if m:
        return {"action": "set_role", "username": m[1], "role": ""}
    m = re.search(r"\b(?:let|allow)\s+(?:the\s+)?(.+)$", s)
    if m:  # "let sales staff see reports": the role is one that exists, the rest says what it may do
        role = next((r for r in sorted(roles, key=len, reverse=True) if m[1].startswith(r.lower() + " ")), None)
        rest = m[1][len(role):] if role else ""
        if role and _perms_in(rest):
            return {"action": "grant", "role": role.lower(), "perms": _perms_in(rest)}
    m = re.search(r"\b(?:make|set)\s+([a-z0-9][a-z0-9_.-]{2,31})\s+(?:an?\s+|as\s+(?:an?\s+)?)([a-z][a-z ]{1,29}?)\W*$", s)
    if m and m[1] not in ("role", "new", "the"):
        return {"action": "set_role", "username": m[1], "role": m[2].strip()}
    return None


# what a model may answer; the rest (bills, shop details, closing a period) is only done by rules and forms.
# model/data/build_dataset.py trains on exactly this list
MODEL_ACTIONS = ["purchase", "sale", "payment", "expense", "transfer", "add_item", "stock", "report", "cancel", "edit", "edit_item",
                 "add_party", "edit_party", "delete", "export", "create_role", "grant", "revoke", "invite_user", "set_role", "add_column", "unclear"]
PARSE_PROMPT = (
    "You turn what a shop owner or their staff said into ONE action for their account book. Reply ONLY with JSON. "
    "Copy numbers exactly as said; never calculate totals. Use the spelling of Known items and Known parties when one "
    "matches. Leave out fields that were not said. Use only Allowed actions; if the sentence is not clear or needs "
    "an action that is not allowed, reply {\"action\": \"unclear\", \"question\": \"<one short question back>\"}. "
    "Actions: purchase / sale {party, item, qty, rate, gst, paid: cash|bank|credit, date, note, back: true when goods are returned}; "
    "add_item {name, unit, buy_price, sell_price, gst, stock, low_alert}; "
    "payment {party, direction: received|paid, amount, mode: cash|bank}; expense {category, amount, mode, note}; "
    "transfer {src, dst, amount}: money moved between cash, bank and owner (the owner's own money); "
    "stock {item}; report {kind: " + "|".join(REPORTS) + ", from, to, party}; "
    "create_role {role, perms}; grant / revoke {role, perms}; invite_user {username, role} (a new login); set_role {username, role}; "
    "add_column {table: items|purchases|sales|parties|payments|expenses, column, type: text|number|date}; "
    "cancel {table, id} (delete a sale, purchase, payment or expense); "
    "edit {table, id, and only the fields that change: party, item, qty, rate, gst, paid, amount, direction, mode, category, date, note}; "
    "edit_item {name, new_name, unit, buy_price, sell_price, gst, stock, low_alert}; add_party {name, phone}; "
    "edit_party {name, new_name, phone}; delete {table: items|parties, name}; export {table, format: xlsx|csv}. "
    "Permissions: " + " ".join(PERMS) + ". "
    "udhaar/udhar/baaki = credit; nakad = cash; UPI/online/GPay = bank; aaye/mile = received; diye = paid; "
    "kal = yesterday. Dates as YYYY-MM-DD.")
# The lean model ("edge-lab-…-lean") is trained for the books only, so it needs no explanation: its training is the explanation.
# About 500 tokens less to read for each sentence, which is most of the waiting on a small computer.
PARSE_PROMPT_LEAN = "Shop account book. Reply with ONE JSON action for what was said."
_STR, _NUMV = {"type": "string"}, {"type": "number"}
PARSE_SCHEMA = {"type": "object", "required": ["action"], "properties": {  # every field, so the model writes them all
    "action": {"enum": MODEL_ACTIONS}, "party": _STR, "item": _STR, "qty": _NUMV, "rate": _NUMV, "gst": _NUMV,
    "paid": {"enum": ["cash", "bank", "credit"]}, "back": {"type": "boolean"}, "src": _STR, "dst": _STR, "date": _STR, "note": _STR, "name": _STR, "unit": _STR,
    "buy_price": _NUMV, "sell_price": _NUMV, "stock": _NUMV, "low_alert": _NUMV,
    "direction": {"enum": ["received", "paid"]}, "amount": _NUMV, "mode": {"enum": ["cash", "bank"]}, "category": _STR,
    "kind": {"enum": REPORTS}, "from": _STR, "to": _STR, "role": _STR, "perms": {"type": "array", "items": _STR},
    "username": _STR, "table": {"enum": list(TABLES)}, "column": _STR, "type": {"enum": ["text", "number", "date"]},
    "id": _NUMV, "new_name": _STR, "phone": _STR, "format": {"enum": ["xlsx", "csv"]}, "question": _STR}}
# An unusual sentence, no rule fits: the names and numbers are still certain, and who it is tells the direction (a customer
# never delivers to us). Measured on 24 such sentences: general models of 1-2 GB guess the direction wrong too often, so what
# is not certain is asked. Only our own trained model (model/, "edge-lab-…") reads the whole sentence itself.
_CAME = r"\b(?:bought|came|comes|arrived|arrival|reached|unloaded|received|put|restock\w*|taken delivery|new (?:lot|stock|goods)|utaara|utara|utari|aaya|aayi|aaye|mangwaya|purchase)\b"
_WENT = r"\b(?:sold|needs?|wants?|wanted|took|takes|lifted|picked|ordered|collected|bheja|bheji|bhej|delivered to|le gaya|le gayi|le gaye|chahiye|sale)\b"
_PLAN = re.compile(r"\b(?:plan\w*|think\w*|maybe|perhaps|want to (?:buy|sell|order)|will (?:buy|sell|order|purchase)|going to|should|could|would|quotation|quote|estimate|cancel\w*|still|pending|has to|have to|had to|supposed|remind\w*|"
                   r"promised?|refus\w*|increased?|decreased?|order of|did not|didn'?t|no longer|instead)\b|\?"
                   r"|^\s*(?:how|what|why|when|which|who|is|are|do|does|did|can)\b")
_LATER = re.compile(r"\b(?:later|next (?:week|month)|baad (?:me|mein)|will pay|pay (?:on|by|after|tomorrow)|not paid|owes?|due|khate me)\b")
_GAVE = r"\b(?:gave|given|give|charged|spent|paid|pay|diye|diya|de diye|cost|fees?|took|liye|bill)\b"


def _facts(said, items, parties):
    """The names and numbers of a sentence → {party, item, qty, price, unit, day} or a question when they are not clear."""
    day, s = _said_date(" " + said.lower() + " ")
    who, what = _all_names(s, parties), _all_names(s, items)
    if day is False or len(who) > 1 or len(what) > 1:
        return None
    s = _GST.sub(" ", s)
    unit = re.search(_N + r"\s*(?:more\s+|new\s+)?(" + "|".join(sorted(_UNITS, key=len, reverse=True)) + r")\b", s)
    nums = [(m.start(), float(m[1].replace(",", ""))) for m in re.finditer(_N, s)]
    if len(nums) > 2 or not nums or _BIG.search(said) or _OTHER_TIME.search(re.sub(r"\bnext\s+(?:week|month)\b", "", s)):
        return None
    qty = next((n for at, n in nums if unit and at == unit.start()), None)
    rest = [n for at, n in nums if not (unit and at == unit.start())]
    if len(rest) > 1:
        return None
    return {"party": who[0] if who else "", "item": what[0] if what else "", "qty": qty, "price": rest[0] if rest else None,
            "unit": _UNITS[unit[2]] if unit else None, "date": day}


def _side(name):
    """What a person has been so far: "sale" (a customer), "purchase" (a supplier) or None (both, or new)."""
    with db() as con:
        n = [con.execute(f"SELECT COUNT(*) FROM {t} t JOIN parties p ON p.id = t.party_id WHERE p.name = ? AND {ledger.LIVE}", (name,)).fetchone()[0]
             for t in ("sales", "purchases")]
    return "sale" if n[0] and not n[1] else "purchase" if n[1] and not n[0] else None


def _by_facts(said, items, parties):
    """An unusual sentence → (action, None) when it can only mean one thing, else (None, a question)."""
    low = said.lower()
    gone = re.search(r"\b(?:broke|broken|damaged?|expired?|spoil\w*|rotten|lost|stolen|missing|toot\w*|kharab)\b", low)
    if gone and _all_names(low, items):
        what = _all_names(low, items)[0]
        return None, f"For goods that are broken, lost or expired, correct the count: \"change {what} stock to 25\". The loss is shown in the profit report."
    if _PLAN.search(low):
        return None, "Is that something that happened? Type it like: \"sold 5 bags rice to Ramesh at 1200 cash\"."
    unread = "I could not read that. Please say it like: \"sold 5 bags rice to Ramesh at 1200 cash\"."
    if not re.search(r"\d", low):
        return None, unread
    f = _facts(said, items, parties)
    if not f:
        return None, "That is more than one thing, or a number I can't place. Please enter one thing at a time, like: " \
                     "\"sold 5 bags rice to Ramesh at 1200 cash\"."
    if not f["party"]:  # "a sale with Meena": a name the books do not know yet (the card says so)
        new = re.search(r"\b(?:with|to|from)\s+([a-z]{3,})\b", low)
        known = {w for i in items for w in i.lower().split()} | set(_UNITS) | set(_FILL) | {"shop", "store", "godown", "stock", "shelf", "him", "her", "them", "last", "old", "bank"}
        if new and f["item"] and new[1] not in known:
            f["party"] = new[1].title()
    paid = next((v for k, v in _PAID.items() if re.search(r"\b" + k + r"\b", low)), None) or ("credit" if _LATER.search(low) else None)
    mode, date = "bank" if paid == "bank" else "cash", {"date": f["date"]} if f["date"] else {}
    side, came, went = _side(f["party"]) if f["party"] else None, bool(re.search(_CAME, low)), bool(re.search(_WENT, low))
    if went and re.search(r"^\W*(?:we|i)\s+(?:have\s+)?(?:picked|took|lifted|collected|ordered)\b.*\bfrom\b", low):
        came, went = True, False  # we fetched it from them
    if went and not f["party"] and not re.search(_SELL, low):
        went = False  # "took 5 bags rice": who took them?
    amount = f["price"] or f["qty"]
    if f["item"] and f["qty"]:
        if f["price"] and re.search(r"\b(?:total|altogether|in all|worth|sum|kul|full)\b", low):
            return None, "Please type the rate for one, not the total, like: \"sold 5 bags rice to Ramesh at 1200\"."
        words = "purchase" if came and not went else "sale" if went and not came else None
        if re.search(_SELL_W.join((r"\b(?:", r")\s+by\b")), low) or _hinglish(f" {low} ", items, parties) is False:
            side = words = None  # "sold by Ramesh", "ramesh ne … becha": the words contradict each other, so ask
        side = side or words
        if not side or words and words != side:  # nothing tells, or the words say the opposite of what this person always does
            return None, f"Did you buy or sell {qty_s(f['qty'])} {f['unit'] or ''} {f['item']}?".replace("  ", " ")
        a = {"action": side, "party": f["party"], "item": f["item"], "qty": f["qty"], **date}
        return dict(a, **{k: v for k, v in (("rate", f["price"]), ("unit", f["unit"]), ("paid", paid)) if v}), None
    if f["item"]:
        return None, f"How many {f['item']}? Please say it like: \"sold 5 bags rice to Ramesh at 1200 cash\"."
    if re.search(_SELL + "|" + _BUY, low):
        return None, "Which item, and how many? Please say it like: \"sold 5 bags rice to Ramesh at 1200 cash\"."
    if f["party"] and amount and not f["unit"]:
        if not side:
            return None, f"Did {f['party']} pay you {money(amount)}, or did you pay them? Type: \"received {fmt(amount)} from {f['party']}\" or \"paid {fmt(amount)} to {f['party']}\"."
        return {"action": "payment", "party": f["party"], "direction": "received" if side == "sale" else "paid", "amount": amount, "mode": mode, **date}, None
    if f["unit"]:
        return None, "Which item is it? Use its name from Stock, or add it: \"add item Soap 520\"."
    if amount and re.search(_GAVE, low) and re.search(r"[^\W\d]{3,}", re.sub(_GAVE + r"|\b(?:cash|upi|bank|online|today|rupees|the|for|and)\b", " ", low)):
        what = next((v for k, v in _EXPENSE_WORDS.items() if re.search(r"\b" + k + r"\b", low)), "Other")
        return {"action": "expense", "category": what, "amount": amount, "mode": mode, "note": said[:120], **date}, None
    return None, unread


_BIG = re.compile(r"(?i)hajar|lakh|lac\b|crore|\bcr\b|hazaa?r|thousand|\d\s*k\b|\d\s*l\b|dozen|half|aadha|sau\b")


def _invented(d, said):
    """A number or a person the model wrote that nobody said (it must copy): then the reading can't be trusted."""
    low = said.lower()
    for k in ("party", "username") + (("name",) if d.get("action") in ("add_party", "edit_party", "delete") else ()):
        if d.get(k) and not any(w in low for w in re.findall(r"[\w\u0a80-\u0aff]{2,}", str(d[k]).lower())):
            return True
    if _BIG.search(said):
        return False  # "2 lakh" → 200000 is right
    have = {float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", said) if n.strip(",")}
    return any(isinstance(d.get(k), (int, float)) and float(d[k]) not in have
               for k in ("qty", "rate", "gst", "amount", "id", "buy_price", "sell_price", "stock", "low_alert") if d.get(k))


def _for_model(names, said, most=10):
    """The names the model gets to see: at most as many as in its training (never more than 11). With 60 it was 3 times slower, and read worse."""
    return names if len(names) <= most else sorted(gujarati.nearest(names, said, most), key=str.lower)


# The mini model ("edge-lab-…-mini") gets a third of the text: what code does better is not in it. The day is worked out by _day_meant, what a
# person may do is checked when the entry is, only names that fit the sentence are shown, and Gujarati is written in English letters, which
# takes 3 times fewer tokens. The training data is made with these same functions (model/data/build_dataset.py --mini).
PARSE_PROMPT_MINI = "Shop entry as JSON."
_PERIOD = re.compile(r"(?i)\b(?:aaj\w*|today|kal|gai ?kal\w*|yesterday|week\w*|hafte|hafta|athvadiy\w*|months?|mahin\w*|years?|sal|saal|varsh\w*|varas\w*|days?|din|divas\w*|since|until|till|from .+ to)\b|"
                     + "|".join(_DAYS))


def mini_user(said, items, parties, now=None):
    """The user message for PARSE_PROMPT_MINI → (text, {what the model sees: the name in the books})."""
    day, rest = _day_meant(said, now)
    day = day if re.search(r"\d", rest.translate(gujarati._DIGITS)) else None  # "today's sales" has no number: a question, and the day is the answer
    text = re.sub(r"\s+", " ", gujarati.latin_text((rest if day else said).translate(gujarati._DIGITS))).strip()[:400]
    shown, lines = {}, []
    for title, names in (("Items", items), ("People", parties)):
        own = {gujarati.latin_text(n): n for n in gujarati.nearest(names, said, 6, only=True)}
        shown.update(own)
        lines += [title + ": " + ", ".join(own)] if own else []
    if not day and _PERIOD.search(text):
        lines.insert(0, "Today: " + (now.isoformat() if now else today()))
    return "\n".join(lines + [text]), shown


def mini_reply(d, said, shown):
    """What the mini model answered, with the names as the shop writes them."""
    same = {k.lower(): v for k, v in shown.items()}
    for k in ("item", "party", "name"):
        if isinstance(d.get(k), str) and d[k]:
            d[k] = same.get(d[k].lower()) or gujarati.own_script(d[k], said)
    if d.get("action") == "unclear" and gujarati.SCRIPT.search(said):
        d["question"] = gujarati.say("unread", said)
    return d


def is_mini(model):
    return str(model).split(":")[0].startswith("edge-lab") and "-mini" in str(model)


_warmed = {}


def warm_up(user, call, model):
    """Somebody is about to type: our own model is loaded and reads the names of the shop now, so the first sentence does not wait for it.
    In the background, and not again within 20 minutes. Without enough free memory `call` does nothing."""
    perms = perms_of(user)
    if not str(model or "").startswith("edge-lab") or not perms or time.time() - _warmed.get(model, 0) < 1200:
        return False
    _warmed[model] = time.time()
    lean = "lean" in str(model)

    def work():  # the answer is not used: only the loading and reading count
        if is_mini(model):
            return call(model, PARSE_PROMPT_MINI, "ok", num_predict=1, num_ctx=1024)
        call(model, PARSE_PROMPT_LEAN if lean else PARSE_PROMPT, parse_user("", perms), num_predict=1, num_ctx=1024 if lean else 3072)
    threading.Thread(target=work, daemon=True).start()
    return True


def parse_user(said, perms):
    """The user message for PARSE_PROMPT (same format as the training data in model/)."""
    may = set(allowed_actions(perms)) | {"unclear"}
    with db() as con:
        items, parties = (_for_model([r["name"] for r in con.execute(f"SELECT name FROM {t} ORDER BY name")], said) for t in ("items", "parties"))
    return "Today: {}\nKnown items: {}\nKnown parties: {}\nAllowed actions: {}\n\nSaid: {}".format(
        today(), ", ".join(items), ", ".join(parties), ", ".join(a for a in MODEL_ACTIONS if a in may), re.sub(r"\s+", " ", said)[:400])


EXAMPLES = [  # (heading, permission, sentences that work as they are)
    ("Sell and buy", "sale.add", ["sold 5 bags rice to Ramesh at 1200 cash", "Ramesh took 2 bags rice 1200 credit"]),
    ("Sell and buy", "purchase.add", ["bought 10 bags rice from Kumar at 1000 credit"]),
    ("Money", "payment.add", ["received 2000 from Ramesh upi", "paid 5000 to Kumar by bank"]),
    ("Money", "expense.add", ["paid rent 8000", "spent 200 on tea"]),
    ("Ask", "reports.view", ["profit this month", "who owes me money", "cash in hand", "expenses this month", "sales yesterday"]),
    ("Ask", "items.view", ["stock", "stock of rice"]),
    ("Reports", "reports.view", ["balance sheet", "profit and loss last month", "trial balance", "cash book", "ledger of Ramesh", "overdue", "gst report last month"]),
    ("Cash and bank", "transfer.add", ["deposited 5000 in bank", "withdrew 2000 from bank", "opening cash 20000", "took 3000 for home", "took loan 100000 from HDFC in bank"]),
    ("Correct a mistake", "sale.edit", ["Ramesh returned 1 bags rice", "change last sale qty to 3", "cancel last sale"]),
    ("Items and people", "items.edit", ["add item Soap 520", "change price of rice to 1300"]),
    ("Items and people", "parties.edit", ["add customer Gita 9876543210"]),
    ("Files", "data.export", ["export sales to excel"]),
    ("Team", "admin", ["add user anita as accountant", "let sales staff see reports", "reset password of ravi"]),
    ("Owner", "admin", ["close books up to yesterday", "open the books"])]


def examples(perms):
    """What this person can type → {heading: [sentences]}: only things their role allows, with the shop's own names."""
    with db() as con:
        name = lambda sql: (con.execute(sql + " LIMIT 1").fetchone() or [None])[0]  # noqa: E731
        most = lambda table, key: f"(SELECT {key} k, COUNT(*) n FROM {table} GROUP BY {key})"  # counted first, named after: 5 times faster  # noqa: E731
        item = con.execute(f"SELECT i.name, i.unit, i.sell_price, i.buy_price FROM items i LEFT JOIN {most('sales', 'item_id')} s ON s.k = i.id "
                           "ORDER BY COALESCE(s.n, 0) DESC, i.id LIMIT 1").fetchone()
        own = {"Ramesh": name(f"SELECT p.name FROM parties p JOIN {most('sales', 'party_id')} s ON s.k = p.id ORDER BY s.n DESC, p.id"),
               "Kumar": name(f"SELECT p.name FROM parties p JOIN {most('purchases', 'party_id')} s ON s.k = p.id ORDER BY s.n DESC, p.id")}
        if item and item["unit"].lower() in _UNITS.values():
            own.update({"rice": item["name"], "bags": item["unit"]})
            for usual, f in (("1200", "sell_price"), ("1000", "buy_price"), ("1300", "sell_price")):  # and its real prices
                if item[f]:
                    own[usual] = f"{item[f]:g}"
    swap = lambda x: re.sub(r"\b(Ramesh|Kumar|rice|bags|1[023]00)\b", lambda m: own.get(m[1]) or m[1], x)  # noqa: E731
    out = {}
    for title, need, said in EXAMPLES:
        if need in perms:
            out.setdefault(title, []).extend(swap(x) for x in said)
    own = {"રમેશ": own["Ramesh"], "ramesh": own["Ramesh"], "કુમાર": own["Kumar"], "ચોખા": own.get("rice"), "chokha": own.get("rice"),
           "બોરી": own.get("bags"), "bori": own.get("bags"), "1200": own.get("1200"), "1000": own.get("1000")}
    for need, said in gujarati.EXAMPLES:
        if need in perms:
            out.setdefault("ગુજરાતી", []).extend(re.sub("|".join(own), lambda m: own[m[0]] or m[0], x) for x in said)
    return out


def _slip(a, said, items, parties):
    """A question when a new name in a sale or purchase is a known one with a typing slip ("rcie" for Rice, "ramehs" for
    Ramesh), or a number is negative. People's names are often alike (Ramesh, Rakesh), so for them only swapped letters count."""
    import difflib
    if a and a.get("action") in ("sale", "purchase", "payment", "expense") and re.search(r"(?:^|\s)-\s?\d", said) and not re.search(r"\d\s*-\s?\d", said):
        return "A quantity or an amount can't be less than 0. For goods that came back, type: \"Ramesh returned 1 bag rice\"."
    if not a or a.get("action") not in ("sale", "purchase"):
        return None
    for key, known, what in (("item", items, "item"), ("party", parties, "person")):
        new = str(a.get(key) or "").strip()
        if not new or new.lower() in {k.lower() for k in known}:
            continue
        same = [k for k in known if sorted(k.lower()) == sorted(new.lower())]
        if not same and key == "item" and len(new) >= 4:
            same = [k for k in difflib.get_close_matches(new.lower(), [k.lower() for k in known], 1, 0.8) if k[0] == new[0].lower()]
            same = [k for k in known if k.lower() in same]
        if same:
            return f"Did you mean {same[0]}? \"{new}\" is not in your {'items' if key == 'item' else 'people'}. Type it again with the right name, " \
                   f"or first add the new {what}: \"add {'item' if key == 'item' else 'customer'} {new}\"."
    return None


_OFF = r"(?:discount|off|chh?oo?t|chh?ut|vatav|ડિસ્કાઉન્ટ|છૂટ|વટાવ)"
_PERCENT = r"(?P<{}>[\d\u0ae6-\u0aef]+(?:\.[\d\u0ae6-\u0aef]+)?)\s*(?:%|percent\b|per cent\b|taka\b|ટકા)"
_DISCOUNT = re.compile(r"(?i)(?:\b(?:with|at|after|less|minus|and|aur|ane)\s+)?(?:\ba\s+)?(?:" + _PERCENT.format("n1") + r"\s*(?:(?:ka|ke|ki|nu|ni|no|નું|ની|નો)\s+)?" + _OFF +
                       r"|\b" + _OFF + r"\s*(?:of\s+|:\s*)?" + _PERCENT.format("n2") + r")(?![\w\u0a80-\u0aff])(?:\s+(?:sathe|સાથે|ke saath|ke sath))?")
_DISC_VERB = re.compile(r"(?i)[\s,]+(?:(?:kar(?:ke)?|diya|di|dekar|de ke|aapi(?:ne)?|aapyu|kapi|given|given to them|આપી(?:ને)?|આપ્યું|કાપી(?:ને)?)[\s,.]*)$")


def understand(said, user, call=None, model=None):
    """A sentence → (action or None, question or None). Words of a Gujarati dialect are put into standard Gujarati first (dialects.py)."""
    plain = _standard(said) if perms_of(user) else said
    if re.search("[\u0900-\u0963]", plain) and perms_of(user):
        return None, "Please type Hindi in English letters, like: \"ramesh ko 5 bori chawal 1200 me becha\"."
    if perms_of(user) and _A_FILE.search(plain) and gujarati.is_it(plain) and not re.search(r"\d", plain):
        table = next((t for t, rx in _LISTS if re.search(rx, plain, re.I)), None)
        if table:
            return {"action": "export", "table": table, "format": "csv" if re.search("(?i)csv|સીએસવી", plain) else "xlsx"}, None
    a, question = (_spoiled(plain), None) if perms_of(user) else (None, None)
    a, question = (a, None) if a or not perms_of(user) else _asked(plain)
    if a or question:
        return a, question
    a, question = _with_lot(plain, user, call, model)
    if a and a["action"] == "report" and not a.get("party") and a.get("kind") in ("today", "daybook", "sales", "purchases", "expenses", "profit", "gst"):
        with db() as con:
            names = [r[0] for r in con.execute("SELECT name FROM parties UNION SELECT name FROM items")]
        who = next(iter(_all_names(plain.lower(), names)), None) or next(iter(asks.unknown(asks.EARNED.sub(" ", asks.spans(plain, _day_meant, _month)[1]))), None)
        if who:  # an answer about everything, when one thing was asked for, would be wrong
            return None, f"I can't answer that about \"{who}\" yet. Ask like: \"sales to Ramesh this month\", \"purchases of rice last month\" or \"rent this month\"."
    if a and plain != said and str(a.get("note") or "").strip().lower() == plain.strip().lower()[:200]:
        a = dict(a, note=said[:200])  # the note keeps what was typed
    return a, question


_SPOILED = re.compile(r"(?i)\b(?:kharab|khrab|damaged?|spoil(?:ed|t)|rotten|expired|sad gay[aie]|toot gay[aie]|bagdi|bagad\w*|tuti gay\w*)\b|ખરાબ|બગડ|સડી|તૂટી")


def _spoiled(said):
    """"2 bag rice kharab ho gaya": out of the stock, nobody bought it → the action, or None."""
    low = re.sub(r"(\d)([a-z\u0a80-\u0aff])", r"\1 \2", said.translate(gujarati._DIGITS).lower())
    numbers = re.findall(_N, low)
    if not _SPOILED.search(low) or len(numbers) != 1 or _CAME_BACK.search(low) or re.search(r"\b(?:repair|theek|sold|becha|vech\w*|return\w*|wapas|rs|rupees)\b|વેચ|પાછ|₹", low):
        return None
    with db() as con:
        items, parties = ([r[0] for r in con.execute(f"SELECT name FROM {x}")] for x in ("items", "parties"))
    what = asks._items(low, low, items, _all_names)
    if len(what) != 1 or _all_names(gujarati.names_in(low, parties).lower(), parties):
        return None
    with db() as con:
        left = _item_row(con, what[0])["stock"]
    qty = float(numbers[0].replace(",", ""))
    return {"action": "edit_item", "name": what[0], "stock": r2(left - qty)} if qty <= left else None  # the card shows "Stock: 25 → 23"


_A_FILE = re.compile(r"(?i)\b(?:excel|csv|file|fail)\b|ફાઇલ|ફાઈલ|એક્સેલ|સીએસવી")
_LISTS = (("payments", "ચૂકવણી|ચુકવણી|પેમેન્ટ|chuk[au]vni|payment"), ("sales", "વેચાણ|vechan|sale"), ("purchases", "ખરીદી|kharidi|purchase"), ("expenses", "ખર્ચ|ખરચ|kharch|expense"),
          ("items", "સ્ટોક|માલ|આઇટમ|stock|items?"), ("parties", "ગ્રાહક|વેપારી|grahak|vepari|customer|supplier"))


def _asked(said):
    """Questions about one person, one item, one kind of expense, the best customers (asks.py) → (action, question) or (None, None)."""
    with db() as con:
        items, parties, costs = ([r[0] for r in con.execute(q)] for q in ("SELECT name FROM items", "SELECT name FROM parties", "SELECT DISTINCT category FROM expenses"))
    return asks.read(said, items, parties, costs, {"all_names": _all_names, "day_meant": _day_meant, "month": _month, "period": _period, "side": _side, "spent_on": _spent_on})


def _same_cost(a, b):
    """"Repair" and "repairs", "Light bill" and "electricity" are one kind of expense."""
    one = lambda x: _spent_on(x) or x.strip().lower().rstrip("s")  # noqa: E731
    return one(a) == one(b)


# "… aapvana baki hata e 2200 chukvi didha": what was due is paid now, an ordinary payment
_WAS_DUE = re.compile(r"(?i)\s(?:aa?pvana|chuka?vvana|devana)(?: ba+ki)? hata (?:e|te)\b|\s(?:આપવાના|ચૂકવવાના|દેવાના)(?: બાકી)? હતા (?:એ|તે)(?=\s)")
_LATER = re.compile(r"(?i)[,;]?\s+(?:and |but )?(?:(?:he|she|they|we|i)(?:'ll)? )?(?:(?:will|has to|have to|to) )?pay (?:me |us |you |it |them )?later\b|[,;]?\s+(?:but )?not (?:yet )?paid(?: yet)?\b")
_GOODS_MOVED = re.compile(r"(?i)\b(?:took|sold|bought|delivered|gave|sent|got|purchased|charged|received|supplied)\b")


_HALVES = {"dedh": 1.5, "derh": 1.5, "dhai": 2.5, "dhaai": 2.5, "adhai": 2.5, "adhaai": 2.5, "aadha": .5, "aadhi": .5, "adha": .5, "half": .5}
_PART_OF = re.compile(r"(?i)(?<![\w.])(?:(" + "|".join(_HALVES) + r")|(sava|sawa|sadhe|saadhe|saade|sade|paune|pone)\s+(" + "|".join(_H_NUMBERS) + r"|\d+))(?=\s+(?:an?\s+)?(?:"
                      + "|".join(sorted(_UNITS, key=len, reverse=True)) + r"|sau|hazaa?r|hajaa?r|lakhs?|lacs?|crores?|karod)\b)")


def _part_number(m):
    """"dedh kilo" → 1.5, "saadhe teen kilo" → 3.5, "paune do" → 1.75."""
    if m[1]:
        return fmt_plain(_HALVES[m[1].lower()])
    n = int(m[3]) if m[3].isdigit() else _H_NUMBERS[m[3].lower()]
    return fmt_plain(n + (.25 if m[2].lower()[:3] in ("sav", "saw") else -.25 if m[2][0] in "pP" else .5))


def _standard(said):
    with db() as con:
        names = [r[0] for r in con.execute("SELECT name FROM parties UNION SELECT name FROM items")]
    said = re.sub(r"(?i)(?<![\w.])(\d+(?:\.\d+)?)\s+sau\b", lambda m: fmt_plain(float(m[1]) * 100), _PART_OF.sub(_part_number, said))  # "dedh sau" is 150
    said = re.sub(r"(?i)\bh[ua]m+s+e+\b", "humse", re.sub(r"(?i)\baa?(?:ypa|pay|ypya)\b", "aapya", re.sub(r"(?i)\bba+c+k+\b", "back", said))) if not re.search(r"(?i)\b(?:aapay|apay)\b", " ".join(names)) else said  # slips of the finger
    said = _WAS_DUE.sub(" ", dialects.standard(said, names))
    return _LATER.sub(" on credit", said) if _GOODS_MOVED.search(said) else said


def _with_lot(said, user, call=None, model=None):
    """A sentence → (action or None, question or None). A batch or expiry date is taken out first, the rest is an ordinary entry."""
    if perms_of(user):
        if lots.asked(said):
            return {"action": "report", "kind": "expiry"}, None
        try:
            rest, lot = lots.said_lot(said)
        except ValueError as e:
            return None, str(e)
        if lot:
            a, question = _with_bank(rest, user, call, model)
            if a and a["action"] in ("sale", "purchase") or a and a["action"] == "add_item" and a.get("stock"):
                return dict(a, **lot), None
            if a and a["action"] == "bill":
                return None, "A batch belongs to one item. With several items, use the " + a["kind"].capitalize() + " button and give each one its batch."
            if question:
                return None, question
    return _with_bank(said, user, call, model)


def _with_bank(said, user, call=None, model=None):
    """A sentence → (action or None, question or None). A bank account it names is read as plain "bank" first, then put back."""
    quote = quotes.said(said, lambda s: _with_place(s, user)) if perms_of(user) else None
    if quote:
        return quote
    if perms_of(user):
        with db() as con:
            known = [n for _, n in banks.names(con)]
            others = [r[0] for r in con.execute("SELECT name FROM parties UNION SELECT name FROM items UNION SELECT name FROM own_accounts")] if known != ["Bank"] else []
        found = banks.said_banks(said, known, others) if known != ["Bank"] else []
        found = banks.not_lender(said, found)
        if banks.asked(said, found):
            a, question = _with_place("bank book", user)
            return (dict(a, account=found[0][0]) if a else None), question
        day, rest = _day_apart(said) if found else (None, said)
        if len(found) == 2 and found[0][0] != found[1][0]:
            if day:
                found = banks.said_banks(rest, known, others)
            a, question = banks.between(rest if day else said, found) if day is not False and len(found) == 2 else (None, None)
            if a or question:
                return (dict(a, **({"date": day} if day else {})) if a else None), question
        if len(found) == 1:
            name, role = found[0][:2]
            for text in banks.ways(said, found[0], gujarati.is_it(said)) if role != "whom" else ():
                a, _ = _with_place(text, user)
                if a and a.get("note") == text[:120]:
                    a["note"] = said[:120]  # the note keeps what was typed
                if banks.attach(a, name, role):
                    return a, None
            less = banks.not_lender(rest, banks.said_banks(rest, known, others)) if day else []
            for text in banks.ways(rest, less[0], gujarati.is_it(said)) if len(less) == 1 and role != "whom" else ():
                a, _ = _with_place(text, user)
                if a and a.get("note") == text[:120]:
                    a["note"] = said[:120]  # the note keeps what was typed
                if banks.attach(a, name, role):
                    return dict(a, date=day), None
            a, question = _with_place(said, user, call, model)
            if a and re.search(r"(?i)(?<!\w)(?:" + "|".join(map(re.escape, banks._words(name))) + r")(?!\w)", " ".join(str(a.get(f) or "") for f in ("party", "category", "item"))):
                return None, f"{name} is your own bank account. Type it like: \"received 5000 from Ramesh in {name}\", \"paid rent 8000 from {name}\" or \"deposited 5000 in {name}\"."
            return a, question
    return _with_place(said, user, call, model)


def _day_apart(said):
    """(the day a sentence names or None, the sentence without it), False for a day that does not exist."""
    day, rest = (None, said) if gujarati.is_it(said) else _said_date(said.lower())
    if not day and day is not False:
        day = _when({}, said.lower()).get("date")
        rest = re.sub(r"(?i)\b(?:kal|yesterday)\b", " ", said) if day else said
    return day, rest


def _with_place(said, user, call=None, model=None):
    """A sentence → (action or None, question or None). A godown it names is taken out first: the rest is an ordinary entry."""
    perms = perms_of(user)
    if perms:
        with db() as con:
            known = [n for _, n in places.names(con)]
            alone = len(known) == 1 and not any(w in known[0].lower() for w in places.SAME[0])
            if alone:
                known = known + ["Godown"]  # is it about a godown nobody added yet?
            items, parties = ([r["name"] for r in con.execute(f"SELECT name FROM {t}")] for t in ("items", "parties"))
            found = places.said_places(said, known, parties)
            if found:
                day, rest = _day_apart(said)
        if found:
            a, question = places.move(rest, known, items, parties) if day is not False else (None, None)
            if alone:
                return (None, "You have no godown yet. Add it on the Stock page, under Godowns.") if a or question else _discounted(said, user, call, model)
            if a or question:
                return (dict(a, **({"date": day.isoformat() if hasattr(day, "isoformat") else day} if day else {})), None) if a else (None, question)
            if len(found) == 1:
                name, way, _, _ = found[0]
                a, question = _discounted(places.without(said, found), user, call, model)
                kind = a and (a["kind"] if a["action"] == "bill" else a["action"])
                if kind == "payment" and way:
                    return a, None  # money has no place: it is in cash or in the bank
                if kind == "purchase" and way == "from" and not a.get("back"):
                    return None, f"{name} is your own place. Did you move goods from there, or from whom did you buy them?"
                if kind in ("sale", "purchase") and way in (("from", "in") if (kind == "sale") != bool(a.get("back")) else ("to", "in")):
                    for x in [a] + a.get("lines", []):
                        x["place"] = name
                    return a, None
    return _discounted(said, user, call, model)


def _discounted(said, user, call=None, model=None):
    """A sentence → (action or None, question or None). A discount in % is taken out first: the rest is an ordinary sale."""
    found = list(_DISCOUNT.finditer(said))
    if len(found) == 1:
        m = found[0]
        n = float((m["n1"] or m["n2"]).translate(str.maketrans("૦૧૨૩૪૫૬૭૮૯", "0123456789")))
        rest = re.sub(r"\s+([,.])", r"\1", re.sub(r"\s+", " ", said[:m.start()] + " " + said[m.end():])).strip(" ,")
        for text in dict.fromkeys((rest, _DISC_VERB.sub("", rest))):
            a, question = _with_day(text, user, call, model)
            sale = a and not a.get("back") and (a["action"] == "sale" or a["action"] == "bill" and a.get("kind") == "sale")
            if sale:
                for x in a["lines"] if a["action"] == "bill" else [a]:
                    x["disc"] = n
                return a, None
            if a and a["action"] in ("purchase", "bill"):
                return None, "For a purchase with a discount, type the rate you really paid, after the discount."
    return _with_day(said, user, call, model)


def _with_day(said, user, call, model):
    """An entry that came without a day, although the sentence names one in a way the rules don't know ("yeserday"), gets it here."""
    a, question = _understand(said, user, call, model)
    if a and a["action"] in ("sale", "purchase", "payment", "expense") and not a.get("date"):
        day = _day_meant(said)[0]
        a = dict(a, date=day) if day else a
    return a, question


def _understand(said, user, call=None, model=None):
    """Quick rules first, then the model (call = llm.json_call)."""
    perms = perms_of(user)
    if not perms:
        return None, "You have no access to the books yet. Ask the owner."
    with db() as con:
        items = [r["name"] for r in con.execute("SELECT name FROM items")]
        parties = [r["name"] for r in con.execute("SELECT name FROM parties")]
        roles = [r["name"] for r in con.execute("SELECT name FROM roles")]
    if gujarati.is_it(said):  # never on to the guesses below: they do not know who gave and who got in Gujarati
        a, question = _gujarati(_SETTLED.sub("", said), items, parties, roles)
        if not a and question in gujarati.TEXT["unread"] + gujarati.TEXT["way"] and call and str(model or "").startswith("edge-lab"):
            a, asked = _by_model(said, perms, items, parties, call, model)  # our own model was trained on Gujarati; a card still comes first
            if not a and re.match(r"Did you buy or sell ", asked or ""):  # a real question helps more than "not understood"
                question = gujarati.say("side", said, asked[len("Did you buy or sell "):].split("?")[0])
            elif not a and " or did you pay " in (asked or ""):
                question = gujarati.say("paid", said)
            elif not a and (asked or "").startswith("That is more than one thing."):
                question = gujarati.say("one", said)
        if a:
            return a, None
        if not question:
            question = "આમ લખી શકો: " + "; ".join(f"\"{x}\"" for x in examples(perms).get("ગુજરાતી", [])) + "."
        return a, question
    if _NOT_YET.search(said) and re.search(r"\d", said):
        return None, "The books hold what has already happened. Enter it on the day it happens."
    a = quick(said, items, parties, roles)
    slip = _slip(a, said, items, parties)
    if slip:
        return None, slip
    if a and a["action"] == "purchase" and not a.get("back") and re.search(r"(?i)\bne\b", said) and _side(a["party"]) == "sale":
        # Hindi: Ramesh gave us rice. But he only ever buys here, and in Gujarati the same words are "gave it to Ramesh"
        return None, f"Did you buy or sell {qty_s(a['qty'])} {a.get('unit') or ''} {a['item']}?".replace("  ", " ")
    if a:
        return a, None
    if re.match(r"(?i)\s*import\b", said):
        return None, "To import a file, open Books, then Entries, Stock or People, and press Import."
    if re.fullmatch(r"(?i)\W*(?:help|\?+|what can i (?:type|say|do|ask)(?: here)?|how does this work|madad)\W*", said):
        return None, "You can type, for example: " + "; ".join(f"\"{x[0]}\"" for x in examples(perms).values()) + "."
    if re.fullmatch(r"(?i)\W*(?:undo|undo (?:that|it|last))\W*", said):
        return None, "To take back an entry, type \"cancel last sale\" (or purchase, payment, expense)."
    if re.match(r"(?i)\s*add\s+[\d,.]+\s.*\bto\s+(?:my\s+|the\s+)?stock\b", said):
        return None, "New goods come in with a purchase: \"bought 5 bags rice from Kumar at 1000\". To correct a count: \"change rice stock to 25\"."
    if re.search(r"(?i)\bopening\b.*\d", said) and any(p.lower() in said.lower() and re.search(r"(?i)\b" + re.escape(p) + r"\b", said) for p in parties):
        return None, "Is that money to get or to pay? Type it like: \"opening balance of Ramesh 5000 to get\" (or \"to pay\")."
    ours = call is not None and str(model or "").startswith("edge-lab")  # our own model was trained on goods that come back
    if not ours and re.search(r"(?i)\b(?:returned|return|wapas)\b", said) and re.search(r"\d", said):
        return None, "For goods that come back, name the person, the item and the quantity: \"Ramesh returned 1 bag rice\", or " \
                     "\"return 2 bags rice to Kumar\"."
    plain = _TO_PAY.sub(" ", _RETURNS.sub(" ", said) if ours else said).lower()
    if _NOT_AN_ENTRY.search(plain) and re.search(r"\d", said):
        return None, "I can't enter advances or things that did not happen from a sentence. Type a discount in %, like \"sold 5 bags rice to Ramesh at 1200, 10% discount\". " \
                     "For an advance, type \"received 2000 from Ramesh\"."
    if call is None or not str(model or "").startswith("edge-lab"):  # not our own trained model (model/)
        return _by_facts(said, items, parties)
    return _by_model(said, perms, items, parties, call, model)


# words that settle who sold to whom; the first trained model read the goods right and this wrong
_SIDE_WORDS = {
    "sale": re.compile(r"\b(?:(?:hamari|humari|apni) du[ck]+a+n se|humse|hamse|mujhse|from us|fr?o?m our shop|vechan ?:|hamari dukaan se|aapni pasethi|aapni pase thi|le gay[aie]|utha le gay[aie]|"
                       r"lai gay[ao]|upadi gay[ao])\b|આપણી પાસેથી|ઉપાડી ગયા|લઈ ગયા|વેચાણ ?:|^(?!.*\bfrom (?!us\b|our\b)).*\bpicked\b|^(?!.*\b(?:aa?pa?ne|aa?pe?n|ame|me) fon).*\bfon karyo etle|^(?!.*(?:આપણે|અમે|મેં) ફોન).*ફોન કર્યો એટલે"),
    "purchase": re.compile(r"\b(?:humko|hame|hamein|to us|sent us|sold us|charged us|mangavel[aiou]|(?:aa?pa?ne|ame|me) fon karyo|nakhi gay[ao]|daal gay[ae]|supplied us|bill aaya|bil aavyu|bill received|(?<!cash )(?<!paise )(?<!paisa )(?<!nakad )(?<!nagad )(?<!rokda )(?:de gay[aie]|aapi gay[ao])|"
                           r"lavya|le aaye|laye)\b|આપણને|(?:આપણે|અમે|મેં) ફોન કર્યો|મંગાવેલ|નાખી ગ|બિલ આવ્યું|બિલ મળ્યું|(?<![\u0a80-\u0aff])લાવ્યા|(?<!રોકડા )(?<!પૈસા )આપી ગયા")}


_CAME_BACK = re.compile(r"(?i)\b(?:returned|(?:gave|brought|sent|took|came) back|wapas|wapis|vapas|lauta[a-z]*|pacc?h?h?[au]|(?<!paisa )(?<!paise )pac?h?hi (?!aa?pi?sh|aa?pe?sh)(?:aapi?|apy|muk|mokl|kar)[a-z]*|parat)\b|પાછ[ાીુો]|પરત")
_UNLOADED = re.compile(r"\b(?:unloaded|unloading|utaara|utaar gay[aie]|utra|utaryo|utarya|utari gai)\b|ઉતાર્|ઉતારી ગ")  # goods come off a truck here: bought


_SENT_THERE = re.compile(r"(?i)(?<!hamare )(?<!apne )(?<!aapna )(?<!aapne )\bghare?\b.*\b(?:mokal|mokl|bhej|bhij)[a-z]*|(?<!આપણા )(?<!આપણે )(?<!અમારા )ઘરે.*મોકલ")  # to their house: sold


_CAME_HERE = re.compile(  # to our shop, or out of theirs: bought
    r"(?i)\bg[ai]*ve us\b(?! back)|\bleft\b.*\bwith us\b|\bh[au]mar[ei] (?:yahan|yaha|godown|dukaan|dukan|shop)\b(?! se\b)|"
    r"^(?!.*\b(?:aa?pa?n[aeiou]+|amar[aeiou])\b).*\b(?:tyath?i|tyanthi|ke yaha[n]? se)\b|^(?!.*(?:આપણ|અમાર)).*ત્યાંથી|"
    r"\bne\b(?!.*\bko\b).*\bbhej[aie]\b|^(?!.*\baa?pa?n[aeiou]).*\bmathi\b.*\b(?:bharavy[aou]|lavy[aou]|lidh[aeiou])\b")
_BACK_FROM = re.compile(r"(?i)^(?!.*(?:\b(?:aavel|lidhel)|આવેલ|લીધેલ)).*?(?:\b(?:tarafa?th?i|pase ?thi|ki taraf se|aavine)\b.*\b(?:pacc?h?ha|wapas)\b|(?:તરફથી|પાસેથી|આવીને).*પાછ|\bcame back from\b)")  # they sent it back to us: a sale that came back


_BACK_TO = re.compile(r"(?i)\b(?:aapne|aapane|humne)\b.*\b(?:pacc?h?ha|wapas)\b.*\b(?:aap|di[dy]|kar|kiy|mokl|mokal|bhej)|આપણે(?! ત્યાં).*ને.*પાછ|"
                      r"^(?!.*\bh[ua]m ?ko\b).*(?<!shaam )(?<!tarikh )\bko\b.*\b(?:lauta|wapas)")  # we sent it back
_PRICE = re.compile(r"(?:\b(?:price|rate|(?<!\d ke )bhav|at)|@|ભાવ)\s*(?:rs\.?\s*|₹\s*)?(\d[\d,]*(?:\.\d+)?)")

_PRICE_EACH = re.compile(r"(?i)(?<![\d.,])(\d[\d,]*(?:\.\d+)?)\s*(?:rs\.?|rupees?|rupaye|rupiya|₹)\s*(?:per\s+|an?\s+|/\s*)?(?:pcs?|pieces?|kgs?|kilo|bags?|bori|box|each|unit|nang|litre|dozen)\b")


def _paid_way(said):
    """Who paid, by the small words of the sentence: "received", "paid", or None when they do not settle it."""
    low = said.lower()
    if re.search(r"\bpaisa le[vw]a aavy|\baapni pase ?thi\b.*\b(?:lai gay|lidh)|પૈસા લેવા આવ|ઉઘરાણીએ આવ|આપણી પાસેથી.*(?:લઈ ગ|લીધ)|"
                 r"\bfrom our side\b.*\b(?:gave|paid|sent|cleared)\b|\bwe owed\b|\b(?:baaki|baki|udhaar|udhar) (?:tha|the|hai) hum ?(?:pe|par)\b|\bhum ?(?:pe|par) (?:baaki|baki|udhaar|udhar)\b|\budhaar tha humpe\b", low):
        return "paid"  # they came for their money, or we owed it
    if re.search(r"\b(?:aapi|bhari|chukavi) gay[aou]\b|(?:આપી|ભરી|ચૂકવી) ગય", low):
        return "received"  # gave it and left: only they can leave our shop
    if gujarati.SCRIPT.search(said):
        if gujarati._TO_US.search(said):
            return "received"  # મીનાબેને આપણને: "ને" is no "to" there
        us = re.search(r"મને(?=[\s,.]|$)", said) or re.search(r"પાસેથી", said)
        them = [w for w in re.findall(r"[^\s,.:!?]+ને(?=[\s,.]|$)", said) if w not in ("આપણને", "અમને", "મને", "અને", "દુકાને") and not re.search(r"(?:ઈ|ી|વી)ને$|બેને$|^(?:મોહ|ચેત|ઇમરા|ઈમરા|પવ|સુમ|રોશ|અર્જુ|જીવ|કિશ|મદ|રંજ|સજ્જ|નૂત|કિર)ને$", w)]  # મોહને: by Mohan, not "to Moh"
    elif gujarati.is_it(said):
        us, them = re.search(r"\b(?:aapa?n(?:an|n)e|amne|mane|pase ?thi)\b", low), None  # "ne" is "to" here and "by" in Hindi: not used
    else:
        low = re.sub(r"\d+\s*(?:st|nd|rd|th)?\s*[a-z]+ ko\b|\b(?:shaam|sham|subah|raat|dopahar) ko\b", " ", low)  # "4 tarikh ko" is a day, not a person
        low = low if re.search(r"\b(?:diy[ae]|di|bhej[ae]|bhijwaye|chuk[a-z]*|bhar[ae]?|daale|jama|lauta[a-z]*|mile?|mil gay[ae]|aaye|gay[aei]|saaf|pahunch[a-z]*)\b", low) else re.sub(r"\bne\b", " ", low)
        us = re.search(r"\bne\b|\b(?:humko|hame|hamein|mujhe|received|collected)\b|\bfrom\b(?! (?:us|me|the bank|bank|cash)\b)", low)
        them = re.search(r"\bko\b|\bhumne\b|\b(?:came|asking) for (?:the |his |her |their )?(?:payment|money)\b|\bmaal ke\b.*\ble gay|\bpaid to\b", low)
        if them and re.search(r"\bhum ?ko\b", low):
            us, them = True, None
    return "received" if us and not them else "paid" if them and not us else None


_ONLY_UNIT = re.compile(r"(?i)nang|nag|pcs?|pieces?|kilo|kgs?|bori|guni|bags?|box|peti|dozen|darjan|litre|m[ae]|n[aeiou]|e|thi|ko|ke|ka|ki|se|નંગ|પીસ|કિલો|કિગ્રા|બોરી|ગુણી|પેટી|બોક્સ|ડઝન|લિટર|લીટર")
_WANTS = re.compile(r"(?i)\bmaa?ng (?:raha|rahe|rahi)(?: (?:hai|hain|tha|the))?\s*[.!]*$|\bmaa?nge (?:chhe|che)\s*[.!]*$|માંગે છે\s*[.!]*$|\b(?:is asking for|wants) \d")
_LOADED = re.compile(r"(?i)\bbhari ga(?:y[aoie]|i)\b|ભરી ગ(?:યા|યો|ઈ)")
_MAY_I = re.compile(r"(?i)\b(?:lu|loo|lun|du|dun|doon|karu|karun|kharid[uo]n?|bech(?:u|un|oon)) kya\b|^\s*(?:should|shall|can|may) (?:i|we)\b|\bkya (?:main|mai|hum)\b.*\b(?:lu|du|le|de)\b|(?:લઉં|લઉ|આપું|વેચું|ખરીદું)(?: કે| ને)?\s*\?|\b(?:lau|aapu|vechu|kharidu)(?: ke| ne)?\s*\?")


def _other_item(item, said, items):
    """The shop's item that the sentence names, when the model wrote another one ("khand" → Soap); None when there is no doubt."""
    mine, told = gujarati.goods_in(str(item or "")), gujarati.goods_in(said)
    if _ONLY_UNIT.fullmatch(str(item or "").strip()):  # "72 નંગ", "ma": how many or where, not what
        named = [i for i in items if gujarati.goods_in(i) == told] if told else []
        return named[0] if len(named) == 1 else ""
    if len(told) == 1 and not any(i.lower() == str(item or "").strip().lower() for i in items):  # not one of the shop's names
        if mine == told and gujarati.goods_in(str(item), whole=True):  # "Wheat Flour" is the shop's "atta"; "chana dal" stays itself
            same = [i for i in items if gujarati.goods_in(i, whole=True) == told]
            return same[0] if len(same) == 1 else None
        if not mine and str(item or "").strip().lower() not in said.lower():
            return ""  # "chokha" → "chocolate": nobody said that
    if len(mine) != 1 or len(told) != 1 or mine == told:
        return None
    named = [i for i in items if gujarati.goods_in(i) == told]
    return named[0] if len(named) == 1 else ""


_ABOUT_STAFF = re.compile(r"(?i)\binvite\b|\b(?:role|permissions?)\b|\b(?:staff|accountant|keeper|cashier|manager)s?\b.*\b(?:can|can'?t|cannot|may|should|allow\w*)\b|"
                          r"\b(?:allow|let)\b.*\b(?:staff|accountant|keeper|cashier|manager)s?\b")


_ONLY_MONEY = re.compile(r"(?i)[\d.,:/=\-+₹\s]+|\b(?:rs|inr|rupees?|rupaye|rupiya|cash|rokda|rokad[aoi]?|nakad|online|upi|gpay|google pay|phonepe|paytm|neft|bank|cheque|chek|payment|paisa|paise|amount|"
                         r"done|complete|ok|okay|today|aaj|aaje|yesterday|kal|gaikale|entry|please|note|write|likho|lakho|and|by|in|the)\b|રૂપિયા|રોકડા?|ઓનલાઇન|ઓનલાઈન|પેમેન્ટ|ચેક|આજે|ગઈકાલે|રૂ")


def _no_side(said, names):
    """"sita 400 rokda": a name and money, and not a word about who paid whom."""
    for n in sorted(names, key=len, reverse=True):
        said = re.sub(r"(?i)(?<!\w)" + re.escape(n) + r"(?!\w)", " ", said) if n.lower() in said.lower() else said
    return not _ONLY_MONEY.sub("", said).strip()


_JOINED = re.compile(r"(?i)\s(?:and|aur|ane|tatha|અને|તથા|તેમજ)\s|[,;]\s")


def _two_people(said, parties):
    """"dinesh ne 145 roll aapya ane suresh pasethi 306 malya": two entries in one sentence, each with its person and its number."""
    at = [m for m in _JOINED.finditer(said)]
    for m in at:
        a, b = said[:m.start()], said[m.end():]
        if re.search(r"\d", a) and re.search(r"\d", b):
            one, two = ({p for p in parties if p.lower() in gujarati.names_in(x, [p]).lower()} for x in (a, b))
            if one and two and not one & two:
                return True
    return False


def _spent_on(said):
    """The kind of expense when the sentence names exactly one in plain words, as the model was taught to write it; else None."""
    low = said.lower()
    kinds = {v for k, v in _EXPENSE_WORDS.items() if re.search(r"\b" + k + r"\b", low)} | gujarati.spent_on(said)
    if re.search(r"\btheek kar|\bmarammat\b|\brepair", low):
        kinds = {"repairs"}  # "mobile repair" is a repair
    if len(kinds) != 1 or kinds == {"rent"}:  # "bhadu" alone may be for the tempo
        return None
    return kinds.pop()


def _by_grammar(d, said):
    """The side the words themselves say beats the side the model wrote: રમેશે … આપ્યા is from Ramesh. Measured on 1,800 payments, the grammar
    was wrong once. Where two of our own readings differ, nothing is changed and the checks that follow ask."""
    if d["action"] == "payment":
        ways = {sides.said(said, d.get("party"), "money"), _paid_way(said)} - {None}
        if len(ways) == 1:
            d["direction"] = ways.pop()
    elif d["action"] in ("sale", "purchase") and _CAME_BACK.search(said):
        way = sides.said(said, d.get("party"), "back")
        if way:
            d.update(action="sale" if way == "they returned" else "purchase", back=True)
    elif d["action"] in ("sale", "purchase") and not d.get("back"):
        ways = {sides.said(said, d.get("party"), "goods")} - {None} | _side_cue(said)
        if len(ways) == 1:
            d["action"] = ways.pop()


def _side_cue(said):
    """{"sale"}, {"purchase"}, both or none: what the words say that do not need the name ("… unloaded here", "humse liya")."""
    low = said.lower()
    return {k for k, rx in _SIDE_WORDS.items() if rx.search(low)} | ({"purchase"} if _UNLOADED.search(low) or _CAME_HERE.search(said) else set())


_FOR_HOME = re.compile(r"(?i)\b(?:ghar (?:ke liye|kharch\w*|mate)|for (?:home|the house|my house|myself)|personal|khud ke liye|apne liye)\b|ઘર (?:માટે|ખર્ચ)")
_MOVED = re.compile(r"(?i)\b(?:bank\w*|atm|cash|gal+[aeo]\w*|transfer\w*|deposit\w*|withdr\w*|jama|upad\w*|nikal\w*|owner|malik|sheth|capital|moved?|personal|loan|rokda?|account|khata)\b|"
                    r"બેંક|બેન્ક|ગલ્લ|ગલ્લા|રોકડ|ઉપાડ|જમા|માલિક|શેઠ|ઘર|લોન|ખાતા|કેશ")
_NOBODY = set("me us we i you he she they them mai main hum mein humne hamne maine ame apne aapne apde mane tamne koi someone somebody".split())


def _by_model(said, perms, items, parties, call, model):
    """A sentence no rule can read → (action, None) or (None, a question), by our own trained model. Nothing it invents gets through."""
    if _ABOUT_STAFF.search(said) and not re.search(r"\d", said) and not set(allowed_actions(perms)) & ADMIN_ACTIONS:
        return None, "Only the owner can add people and change what they may do."  # else the model makes a customer of them
    if _WANTS.search(said):  # asked for it, and nothing more: nothing was given yet
        return None, "Was it given already? Only what has happened is written in the books."
    if _MAY_I.search(said):  # "… le lu kya 50 me?"
        return None, "Is that a question, or has it happened? Only what has happened is written in the books."
    if _two_people(said, parties):
        return None, "That is more than one thing. Please enter one thing at a time, like: \"sold 5 bags rice to Ramesh at 1200\"."
    # plain JSON, as it was trained: a forced schema makes it write its keys in another order, and then it writes nonsense
    lean = "lean" in str(model)
    told = _SETTLED.search(said)
    told, said = told and told[1], _SETTLED.sub("", said)
    if is_mini(model):
        text, shown = mini_user(said, items, parties)
        d = call(model, PARSE_PROMPT_MINI, text, num_predict=160, num_ctx=1024)
        d = mini_reply(dict(d), said, shown) if isinstance(d, dict) else d
    else:
        d = call(model, PARSE_PROMPT_LEAN if lean else PARSE_PROMPT, parse_user(said, perms), num_predict=200, num_ctx=1024 if lean else 3072)
    if isinstance(d, dict):
        d = {k: v for k, v in d.items() if k in PARSE_SCHEMA["properties"]}
    if not isinstance(d, dict) or not d.get("action"):
        return None, "I could not read that. Please say it like: \"sold 5 bags rice to Ramesh at 1200 cash\"."
    d["action"] = "invite_user" if d["action"] == "create_user" else d["action"]
    if d["action"] != "unclear" and d["action"] not in ACTIONS:
        return None, "I could not read that. Please say it like: \"sold 5 bags rice to Ramesh at 1200 cash\"."
    if d.get("action") == "unclear":
        return None, str(d.get("question") or "Could you say that again with the item, quantity and rate?")[:300]
    if str(d.get("party") or "").lower() in _NOBODY and str(d["party"]).lower() not in {p.lower() for p in parties}:  # "meenane 434 …": that is Meena, not "me"
        new = re.match(r"(?i)\s*([a-z]{4,}?)(?:bhai|ben)?ne\b", said) if gujarati.is_it(said) else None
        if not new or new[1].lower() in _NOBODY:
            return None, "Who was it? Please write the name too."
        d["party"] = gujarati.known_party(new[1], parties) or new[1].title()
    if d.get("party") and d.get("item") and gujarati.same_goods(str(d["party"]), str(d["item"])) and not any(p.lower() == str(d["party"]).lower() for p in parties):
        hit = _all_names(gujarati.names_in(said, parties).lower(), parties)  # "… માલ આવ્યો: વાયર 25": the goods are not the person
        if len(set(hit)) != 1:
            return None, "Who was it? Please write the name too."
        d["party"] = hit[0]
    if d["action"] == "payment" and _UNLOADED.search(said.lower()) and gujarati.goods_in(said):
        return None, "Is that goods or money? Say it like: \"bought 5 bags rice from Kumar at 1000\" or \"paid 500 to Kumar\"."
    if _invented(d, gujarati.names_in(said, items + parties) if gujarati.is_it(said) or gujarati.SCRIPT.search(str(d.get("party") or "")) else said):
        return None, "I'm not sure I read that right. Please say it like: \"sold 5 bags rice to Ramesh at 1200 cash\"."
    if told in ("bought", "sold", "they returned", "we returned") and d["action"] in ("sale", "purchase"):
        d["action"] = "sale" if told in ("sold", "they returned") else "purchase"
        d.pop("back", None)
        d.update({"back": True} if "returned" in told else {})
    elif told in ("received", "paid") and d["action"] == "payment":
        d["direction"] = told
    elif not told:
        _by_grammar(d, said)
    if d.get("party") and gujarati.is_a_word(str(d["party"])) and not any(p.lower() == str(d["party"]).lower() for p in parties):
        hit = [p for p in parties if _invented({"party": p}, said) is False or p in gujarati.names_in(said, [p])]  # "આપ્યા" is no person
        if len(hit) != 1:
            return None, "Who was it? Please write the name too."
        d["party"] = hit[0]
    if d.get("party") and re.search(re.escape(str(d["party"])) + r"\s+(?:ટ્રક|ટેમ્પો|માણસ|છોકર|ડ્રાઇવર|દુકાન|ગોડાઉન|ઘર|ત્યાં)", said):
        d["party"] = re.sub("(?<=[^ ]{2})(?:ના|ની|નો|નું)$", "", str(d["party"]))  # "ગીતાના ટ્રક આવી": that is ગીતા
    if d.get("party") and gujarati.SCRIPT.search(str(d["party"])):  # કિરણ or કિરણભાઈ, and the shop has a Kiran
        hit = gujarati.known_party(str(d["party"]), parties)
        d["party"] = hit or d["party"]
    if d["action"] == "payment" and not told and d.get("party") and _no_side(said, parties + [str(d["party"])]):
        return None, f"Did you receive money from {d['party']}, or pay money to them?"  # nobody said it: the model would only guess
    known = next((i for i in items if i.lower() == str(d.get("name") or d.get("item") or "").strip().lower()), None)
    if d.get("action") == "add_item" and known and d.get("stock"):  # more of a known item is a purchase
        d = {"action": "purchase", "item": known, "qty": d["stock"], "rate": d.get("buy_price") or None, "party": d.get("party") or ""}
    if d.get("action") in ("sale", "purchase"):  # the shop's own names beat what the model made of them
        d = dict(d)
        who, left = _find_name(said.lower(), parties)
        what = _find_name(left, items)[0]
        d["item"] = what or d.get("item")
        if str(d.get("party") or "").lower() in {str(d["item"]).lower()} | {i.lower() for i in items} - {p.lower() for p in parties}:
            d["party"] = ""  # "from Biscuits": that is the item, so ask who it was
        d["party"] = d.get("party") or who or ""
        whole = None if what or not d["item"] else gujarati.goods_phrase(str(d["item"]), said)  # "પાવડર" of "મરચું પાવડર"
        d["item"] = whole or d["item"]
        other = _other_item(d["item"], said, items)
        if other:
            d["item"] = other
        elif other == "":
            return None, f"Which item is it? Please type its name as it is in your items."
        low = said.lower()
        cue = _side_cue(said)
        if d["party"] and not d.get("back") and not re.search(r"(?i)\baa?pa?n[aeiou]", said):  # "kumar traders pasethi 200 kg … lidha": out of their shop
            words = "|".join(re.escape(x) for x in {str(d["party"]).lower(), low.split(" ")[0]} if len(x) > 2)
            if re.search(r"(?:" + words + r")\s*(?:se|thi|mathi|pase ?thi|tarafa?thi|પાસેથી|તરફથી|માંથી|થી)(?=[\s,.]|$)", low) and \
                    not re.search(r"\bhumse\b|\bhamse\b", low):
                cue |= {"purchase"}
        cue = set() if told else cue
        if len(cue) == 1 and d["action"] not in cue and not d.get("back"):  # "humse kharida" is a sale whatever the model made of it
            return None, f"Did you buy or sell {d.get('qty') or ''} {d['item'] or ''}?".replace("  ", " ")
        if not told and _SENT_THERE.search(said) and d["action"] == "purchase" and not d.get("back"):
            return None, f"Did you buy or sell {d.get('qty') or ''} {d['item'] or ''}?".replace("  ", " ")
        if not told and d.get("back") and d["action"] == "purchase" and _BACK_FROM.search(said):
            return None, f"Did {d['party'] or 'they'} send {d['item'] or 'the goods'} back to you, or did you send it back?"
        if not told and d.get("back") and d["action"] == "sale" and _BACK_TO.search(said):
            return None, f"Did you send {d['item'] or 'the goods'} back to {d['party'] or 'them'}, or did they send it back?"
        way = None if told else sides.said(said, d["party"], "back" if d.get("back") else "goods")
        if way in sides.GOODS and way != d["action"]:
            return None, f"Did you buy or sell {d.get('qty') or ''} {d['item'] or ''}?".replace("  ", " ")
        if way in sides.BACK and (way == "they returned") != (d["action"] == "sale"):
            return None, f"Did {d['party']} send {d['item'] or 'the goods'} back to you, or did you send it back?"
        m = _PRICE_EACH.search(low)  # "18 rs pc": said to be the price, whatever the model made of it
        if m and d.get("rate") and float(m[1].replace(",", "")) == d.get("qty") != d["rate"]:
            d["qty"], d["rate"] = d["rate"], d["qty"]
        m = _PRICE.search(low)
        if m and d.get("rate") and float(m[1].replace(",", "")) == d.get("qty") != d["rate"]:
            return None, f"Is {fmt_plain(d['qty'])} the price? Please say it like: \"sold 5 bags rice to Ramesh at 1200 cash\"."
        if not told and d.get("back") and not _CAME_BACK.search(said):
            return None, f"Did goods come back, or did you buy or sell {d.get('qty') or ''} {d['item'] or ''}?".replace("  ", " ")
        if not told and not d.get("back") and _CAME_BACK.search(said):
            return None, f"Did goods come back? Then type: \"{d['party'] or 'Ramesh'} returned {fmt_plain(d.get('qty') or 1)} {d['item'] or 'rice'}\"."
        if not told and not d.get("back") and _LOADED.search(said) and not cue:  # his man filled it and left: loaded ours, or brought his?
            return None, f"Did you buy or sell {d.get('qty') or ''} {d['item'] or ''}?".replace("  ", " ")
        side = _side(d["party"]) if d["party"] else None
        if not told and side and side != d["action"] and not d.get("back"):  # this person only ever bought here, and now sells to us? The model mixes these up
            return None, f"Did you buy or sell {d.get('qty') or ''} {d['item'] or ''}? {d['party']} was always a {'customer' if side == 'sale' else 'supplier'} so far.".replace("  ", " ")
        if not what and re.search(r"\d", str(d["item"])):
            return None, "Which item is it? Please say it like: \"bought 10 box biscuits from Kumar at 250\"."
    if d.get("action") == "report" and re.search(r"(?i)\bexcel\b|\bcsv\b|\bfile\b|ફાઇલ|ફાઈલ|એક્સેલ", said):
        return None, "For a file, type it like: \"export payments to excel\"."
    if d.get("action") == "report":  # the days are worked out here: the model once made up "September 2025"
        when, _ = asks.spans(said, _day_meant, _month)
        if when is None or len(when) > 1:
            return None, "Which days? Ask like: \"this month\", \"last week\", \"in december\" or \"on 12 dec\"."
        d.pop("from", None), d.pop("to", None)
        d.update({"from": when[0][0], "to": when[0][1]} if when else {})
    if d.get("action") == "delete" and d.get("table") in VIEW_PERM and d.get("id"):  # an entry is cancelled, never deleted
        d["action"] = "cancel"
    if d.get("action") == "transfer" and not _MOVED.search(said):
        kind = _spent_on(said)  # "mistri ka 93706 bhara" moved nothing between cash and bank
        if not kind or not d.get("amount"):
            return None, "Is that a payment, an expense, or money moved between cash and bank? Say it like: \"paid 500 to Ramesh\", \"rent 8000 paid\" or \"transfer 2000 from cash to bank\"."
        d = {"action": "expense", "category": kind, "amount": d["amount"], "mode": d.get("mode") or "cash"}
    if d.get("action") == "transfer" and _FOR_HOME.search(said) and d.get("src") in ("cash", "bank", None):
        d["dst"] = "owner"
    if d.get("action") == "expense":
        d["category"] = _spent_on(said) or d.get("category")
    if d.get("action") == "payment":
        way = None if told else _paid_way(said) or sides.said(said, d.get("party"), "money")
        if d.get("direction") not in ("received", "paid"):  # "we owed Hetal, cleared 500": the model wrote "owed"
            d["direction"] = way
        if way and way != d["direction"]:
            who = d.get("party") or "they"
            return None, f"Did {who} pay you {fmt_plain(d.get('amount') or 0)}, or did you pay {who if d.get('party') else 'them'}?"
    if d.get("action") in ("sale", "purchase", "payment", "expense"):
        day, rest = _day_meant(said)
        used = {float(d[k]) for k in ("qty", "rate", "amount", "gst") if isinstance(d.get(k), (int, float))}
        if day is None and d.pop("date", None) not in (None, "", today()):  # the model read a day that we can't find: it is often wrong there
            return None, "Which day was that? Please add it like: \"... on 12 dec\"."
        if day is False or not _BIG.search(said) and not re.search("હજાર|લાખ|કરોડ", said) and any(float(n.replace(",", "")) not in used for n in re.findall(_N, rest)):
            return None, "That is more than one thing, or a date I can't read. Please enter one thing at a time, like: " \
                         "\"sold 5 bags rice to Ramesh at 1200 on 12 dec\"."
        if day:
            d["date"] = day
    paid = next((v for k, v in _PAID.items() if re.search(r"\b" + k + r"\b", said.lower())), None)
    if d.get("action") in ("sale", "purchase") and not told and d.get("qty") and d.get("qty") == d.get("rate") and len(re.findall(_N, said.translate(gujarati._DIGITS))) == 1:
        return None, "I read only one number. Please write the quantity and the rate, like: \"sold 5 bags rice to Ramesh at 1200\"."
    if not paid and re.search(r"(?i)\bbaa?ki\b|બાકી", said):
        paid = "credit"
    if paid and d.get("action") in ("sale", "purchase"):
        d["paid"] = paid  # said in plain words: the rules know these better than a small model
    return d, None


# ── the main chat: the same actions, for people who would rather talk than fill in forms ─────────────────────
ASK = "📒 "  # a question from the books starts with this, so that the next message is read as its answer
_REPORT_WORDS = set("""show give tell me my our the please what is was how much report reports for of in today todays yesterday this last
month week year kal aaj ka ki profit sales purchases gst day book daybook balance balances who owes low stock running cash flow hand and loss summary""".split())
_TALK = re.compile(r"(?i)\?|^\s*(?:what|why|how|when|which|who|explain|write|draft|tell me about|suppose|if)\b|\bhow (?:much|many)\b|\bpercent")
_JOB = re.compile(r"(?i)^\s*(?:please\s+|can you\s+|i want to\s+)?(?:add|enter|record|change|update|edit|correct|delete|remove|cancel|"
                  r"rename|invite|create|make|export|import)\b.*\b(?:sales?|purchases?|payments?|expenses?|items?|stock|customers?|suppliers?|"
                  r"entry|entries|khata|udhaa?r|books?|role\b.*\bcan|permission|accountant)\b")


def from_chat(said, earlier, user, call=None, model=None):
    """A message in the main chat → what the books answer ({"text", "card"?, "action"?, "download"?}), or None when it is
    not about the books. earlier: the chat's messages before this one. Nothing is saved here: a change comes back as a card."""
    said = said.strip()
    if not said or len(said) > 400:
        return None
    perms = perms_of(user)
    said = _standard(said) if perms else said
    with db() as con:
        items, parties, roles = ([r["name"] for r in con.execute(f"SELECT name FROM {t}")] for t in ("items", "parties", "roles"))
    a = _asked(said)[0] if perms else None
    if a and not (a.get("party") or (a.get("item") or a.get("category")) and asks.OURS.search(said.lower())):
        a = None  # "who sells the best rice" in the main chat is no question about these books
    about_us = bool(a)
    a = a or quick(said, items, parties, roles) or (_pasted_login(said, roles) if is_super(user) else None)
    slip = _slip(a, said, items, parties) if perms and not gujarati.is_it(said) else None
    if slip:
        return {"text": ASK + "Nothing was saved yet. " + slip}
    if a and not about_us and not _meant_for_books(a, said):
        a = None
    prev = [m for m in earlier if m.get("role") in ("user", "assistant")]
    asked = []  # our open questions, newest last: who? at what rate?
    while len(prev) >= 2 and prev[-1]["role"] == "assistant" and prev[-2]["role"] == "user" and len(asked) < 4 \
            and str(prev[-1]["content"]).startswith(ASK) and str(prev[-1]["content"]).rstrip().endswith("?"):
        asked.insert(0, (str(prev[-2]["content"]), str(prev[-1]["content"])))
        prev = prev[:-2]
    if not a and asked and len(said.split()) <= 6 and not _TALK.search(said):
        before = asked[0][0]
        for (_, question), answer in zip(asked, [x[0] for x in asked[1:]] + [said]):
            before = joined(before, question, answer)
        said = before
        a = quick(said, items, parties, roles)
        job = True
    else:
        job = bool(_JOB.match(said)) and not _TALK.search(said) and bool(
            re.search(r"\d|\b(?:entry|entries|khata|udhaa?r|customer|supplier|role\b.*\bcan|permission|accountant)\b", said, re.I)
            or any(x.lower() in said.lower() and re.search(r"\b" + re.escape(x.lower()) + r"\b", said.lower()) for x in items + parties))
    if gujarati.is_it(said):
        job = job or not a and gujarati.about_books(said, items, parties)
    elif not a and not job and perms and re.search(r"\d", said):  # "gita wants 3 kg tea, give it to her at 400"
        a = _by_facts(said, items, parties)[0]
        a = a if a and a.get("item") and a.get("unit") else None
    if not a and not job:
        return None
    if not perms:
        return {"text": ASK + "You have no access to the books yet. Ask the owner to give you a role."}
    try:
        if not a:
            a, question = understand(said, user, call, model)
            if not a:
                return {"text": ASK + "Nothing was saved yet. " + question}
        a = check(a, user)
        if a["action"] in READ_ONLY:
            out = do(a, user, limit=30)
            return dict({"text": out["text"]}, **({"download": out["download"]} if "download" in out else {}))
        return {"text": "Check this before it is saved:\n" + "\n".join("- " + re.sub(r"^\W+(?=\w)", "", x) if not x.startswith("⚠") else "- " + x
                                                                        for x in card(a, user) if x), "card": True, "action": a}
    except (ValueError, PermissionError) as e:
        return {"text": ASK + str(e)}


_SETTLED = re.compile(r"\s*\((bought|sold|received|paid|they returned|we returned)\)\s*$")  # what the person answered: the model has no say in it


def _answered(question, answer):
    """The answer to "bought or sold?", "who paid?" or "who sent it back?" as one of the words of _SETTLED, or None."""
    low = " " + answer.lower().strip(" .!") + " "
    we = re.search(r"\b(?:i|we|maine|humne|me|ame|aapne)\b(?=.*\b(?:paid|gave|sent|pay|diy[ae]|aapy[ao]|chukavy[ao]|mokaly[ao]|return\w*|moklavy[ao])\b)|મેં|અમે|આપણે", low)
    if re.search(r"buy or sell|ખરીદ્યું કે વેચ્યું|Kharidyu ke vechyu", question):
        if re.search(r"\b(?:sold|sell|sale|out|gave|becha|bech\w*|vech\w*)\b|વેચ", low):
            return "sold"
        return "bought" if re.search(r"\b(?:bought|buy|purchased?|in|liya|kharid\w*|lidh\w*)\b|ખરીદ|લીધ", low) else None
    if re.search(r"back to you, or did|or did they send it back", question):
        them = re.search(r"\b(?:they|he|she|to me|to us|unhone|usne|temne|yes)\b|તેમણે|એમણે", low)
        return "we returned" if we else "they returned" if them else None
    if re.search(r"or did you pay |or pay money to them|તમને આપ્યા કે તમે|tamne aapya ke tame", question):
        if we:
            return "paid"
        who = re.search(r"receive money from (.+?), or pay|Did (.+?) pay you", question)
        who = who and re.escape((who[1] or who[2]).lower())
        if who and re.search(r"(?<!\w)" + who + r" (?:(?:has |have )?(?:paid|gave|pays)\b|ne diy[ae]\b)", low):
            return "received"  # "Sita paid": Sita did, not we
        if re.search(r"\b(?:received|got|mil[aei]|mal[ye]\w*|aav\w*|aay[ae]|me|us|they|he|she|mane|mujhe|humko)\b|મળ|આવ્યા|મને|અમને", low):
            return "received"
        return "paid" if re.search(r"\b(?:paid|gave|diy[ae]|aapya|chukavya)\b|આપ્યા|ચૂકવ", low) else None
    return None


def joined(before, question, answer):
    """The first sentence and the answer to our question, as one sentence: "sold 2 litres oil to Ramesh" + "140"."""
    if re.search(r'like: "|આ રીતે લખો|Aa rite lakho', question) and len(answer.split()) >= 4:
        return answer.strip()  # we asked for the whole sentence again, and got it
    side = _answered(question, answer)
    if side:
        return f"{_SETTLED.sub('', before.strip(' .'))} ({side})"
    before, answer = before.strip(" ."), answer.strip(" .")
    if gujarati.is_it(before):
        return gujarati.joined(before, question, answer)
    n = re.fullmatch(r"(?:at\s+|@\s*)?(?:rs\.?\s*|₹\s*)?" + _N + r"(?:\s+(" + "|".join(_PAID) + "))?", answer.lower())
    if n:
        return f"{before} at {n[1]}{' ' + n[2] if n[2] else ''}"
    if re.search(r"Did you buy or sell ", question):
        went = re.search(r"(?i)\b(?:sold|sell|sale|out|gave|becha)\b", answer)
        return f"{before} ({'sold' if went else 'bought'})" if went or re.search(r"(?i)\b(?:bought|buy|purchase|in|liya|kharida)\b", answer) else f"{before} {answer}"
    who = re.search(r"Who did you (sell|buy) ", question)
    if who:
        answer = re.sub(r"(?i)^(?:from|to|it was|with)\s+|\s+(?:se|ko)$", "", answer)
        if re.fullmatch(r"(?i)cash|nobody|no ?one|none|skip|no|don'?t know|walk[ -]?in|unknown", answer):
            answer = "Cash Customer" if who[1] == "sell" else "Cash Supplier"
        return f"{before} {'to' if who[1] == 'sell' else 'from'} {answer}"
    return f"{before} {answer}"


def _pasted_login(said, roles):
    """Login steps or details pasted into the chat ("Username: alpha1 … Password: … accountant"): make that user. A
    password in the text is not used: the new one is made here."""
    m = re.search(r"(?i)\b(?:user\s*name|user\s*id|login)\b[^:\n]{0,30}:[\s*`\"']*([a-z0-9][a-z0-9_.-]{2,31})", said)
    if not m or not re.search(r"(?i)\bpassword\b", said):
        return None
    name = m[1].lower().rstrip(".-")
    if name in accounts.users():
        return {"action": "reset_password", "username": name}
    role = next((r for r in sorted(roles, key=len, reverse=True) if r.lower() in said.lower()), None)
    return {"action": "invite_user", "username": name, "role": role.lower()} if role else None


def _meant_for_books(a, said):
    """In the main chat "what is gst" or "weather report" is a normal question: only clear book questions are taken."""
    if gujarati.is_it(said):
        return True  # read word by word: nothing in it was left over
    if a["action"] == "report" and a.get("party"):
        return True
    if a["action"] in ("export_report", "report") and a["kind"] in ("balance_sheet", "trial_balance", "ledger", "overdue", "money", "profit") and \
            not re.match(r"(?i)\s*(?:what|how|why|explain|define|meaning)\b(?!.*\b(?:my|have|hand)\b)", said) and a.get("kind") != "profit":
        return True
    if a["action"] == "report":
        words = set(re.findall(r"[a-z]+", said.lower().replace("'", "")))
        own = words & {"my", "our", "show", "report", "today", "todays", "yesterday", "month", "week", "year", "aaj", "kal", "owes", "running", "low"}
        return bool(own) and (words <= _REPORT_WORDS or a["kind"] == "balances" and "owes" in words)
    return a["action"] in READ_ONLY | {"set_role", "invite_user", "reset_password"} or not _TALK.search(said)
