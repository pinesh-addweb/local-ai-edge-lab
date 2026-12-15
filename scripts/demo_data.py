#!/usr/bin/env python3
"""Fill the books with a month of made-up shop data, to try everything out:  make demo

Uses the accounts of ACCOUNTS_DIR (default .data). Refuses when the books already have entries: demo sales never mix
with real ones. It also makes three demo users (one per role); their temporary passwords go to .run/demo-logins.txt,
a file only you can read. All names are fictional. Same entries every time (fixed seed), dated back from today."""
import datetime, os, random, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pi-server"))
import accounts, books  # noqa: E402

ITEMS = [  # name, unit, buy, sell, gst, warn below
    ("Rice", "bag", 1000, 1200, 5, 10), ("Sugar", "bag", 1850, 2050, 5, 5), ("Wheat Flour", "bag", 900, 1050, 0, 8),
    ("Tea", "kg", 320, 400, 5, 10), ("Cooking Oil", "litre", 130, 155, 5, 40), ("Soap", "box", 420, 520, 18, 6),
    ("Toor Dal", "kg", 110, 135, 0, 25), ("Biscuits", "box", 240, 300, 18, 10)]
SUPPLIERS = ["Kumar Traders", "Lakshmi Wholesale", "Patel Brothers"]
CUSTOMERS = ["Ramesh", "Sita Stores", "Gita", "Mohan Kirana", "Anita", "Sharma Hotel", "Joseph", "Fatima"]
USERS = [("alpha1", "accountant"), ("sales1", "sales staff"), ("store1", "store keeper")]


def main():
    owner = next((dict(u, name=n) for n, u in accounts.users().items() if u.get("admin")), None)
    if not owner:
        sys.exit("No owner account yet: open the chat page, create one, then run this again.")
    if books.view("entries", owner)["entries"]:
        sys.exit("These books already have entries, so no demo data was added.")
    rng, today = random.Random(7), datetime.date.today()
    do = lambda **a: books.do(a, owner)  # noqa: E731
    for name, unit, buy, sell, gst, low in ITEMS:
        if not any(i["name"] == name for i in books.view("stock", owner)["stock"]):
            do(action="add_item", name=name, unit=unit, buy_price=buy, sell_price=sell, gst=gst, low_alert=low)
    people = {p["name"] for p in books.view("people", owner)["people"]}
    for i, name in enumerate(SUPPLIERS + CUSTOMERS):
        if name not in people:
            do(action="add_party", name=name, phone=f"90000 000{i:02d}")
    first = (today - datetime.timedelta(days=31)).isoformat()
    do(action="shop_details", name="Asha General Store", address="12 Market Road, Ahmedabad", phone="90000 11111", gstin="24ABCDE1234F1Z5")
    do(action="transfer", src="owner", dst="cash", amount=25000, date=first, note="Opening balance")
    do(action="transfer", src="owner", dst="bank", amount=400000, date=first, note="Opening balance")
    left = {i[0]: 0 for i in ITEMS}
    for back in range(30, -1, -1):
        date = (today - datetime.timedelta(days=back)).isoformat()
        for name, _, buy, sell, _, low in ITEMS:
            if left[name] <= low and back > 2:  # buy in time; the last days leave a few items low, as in a real shop
                qty = low * rng.randint(3, 5)
                do(action="purchase", party=rng.choice(SUPPLIERS), item=name, qty=qty, rate=buy, paid=rng.choice(["credit", "bank"]), date=date)
                left[name] += qty
        for _ in range(rng.randint(2, 4)):
            name, _, _, sell, _, low = rng.choice(ITEMS)
            qty = min(left[name], rng.randint(1, max(2, low // 2)))
            if qty:
                do(action="sale", party=rng.choice(CUSTOMERS), item=name, qty=qty, rate=sell, date=date,
                   paid=rng.choice(["cash", "cash", "bank", "credit"]))
                left[name] -= qty
        if back % 6 == 0:
            for p in books.view("people", owner)["people"]:
                if abs(p["balance"]) > 500 and rng.random() < 0.6:
                    do(action="payment", party=p["name"], direction="received" if p["balance"] > 0 else "paid",
                       amount=abs(p["balance"]) if rng.random() < 0.5 else round(abs(p["balance"]) / 2, -1), mode="bank", date=date)
        if back in (28, 14):
            do(action="expense", category="Transport", amount=rng.randint(6, 12) * 100, date=date)
        if back in (20, 10, 2):
            do(action="transfer", src="cash", dst="bank", amount=10000, date=date)
        if back == 18:
            do(action="transfer", src="bank", dst="Weighing machine", amount=12500, group="asset", date=date)
        if back == 12:
            do(action="transfer", src="cash", dst="owner", amount=3000, date=date, note="Home")
        if back == 25:
            do(action="expense", category="Rent", amount=8000, mode="bank", date=date)
        if back == 10:
            do(action="expense", category="Electricity", amount=2340, mode="bank", date=date)
    do(action="edit", table="sales", id=5, qty=1)        # one corrected and one cancelled entry, to see how they look
    do(action="cancel", table="sales", id=9)
    do(action="bill", kind="sale", party="Ramesh", paid="credit", lines=[{"item": "Rice", "qty": 2, "rate": 1200}, {"item": "Tea", "qty": 1, "rate": 400},
                                                                           {"item": "Soap", "qty": 1, "rate": 520}])
    do(action="sale", back=True, party="Ramesh", item="Tea", qty=1)
    lines = []
    for name, role in USERS:
        if name not in accounts.users():
            lines.append(f"{name}  ({role})  {do(action='invite_user', username=name, role=role)['login']['password']}")
    n = len(books.view("entries", owner)["entries"])
    print(f"Added {len(ITEMS)} items, {len(SUPPLIERS + CUSTOMERS)} people and a month of entries ({n}{'+' if n == 100 else ''} in the list).")
    if lines:
        path = os.path.join(ROOT, ".run", "demo-logins.txt")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            f.write("Demo users: user name (role) temporary password. Each chooses an own password at the first login.\n" + "\n".join(lines) + "\n")
        print(f"Demo users: {', '.join(u for u, _ in USERS)}. Their temporary passwords are in {path}")


if __name__ == "__main__":
    main()
