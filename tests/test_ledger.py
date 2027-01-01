"""The books must balance, whatever people do. Random entries of every kind, then every total is checked two ways."""
import datetime, json, os, random, sqlite3, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pi-server"))
import accounts, books, ledger  # noqa: E402

TODAY = datetime.date.today()
OWNER = {"name": "owner", "admin": True}


def ago(n):
    return (TODAY - datetime.timedelta(days=n)).isoformat()


class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"ACCOUNTS_DIR": self.tmp.name})
        self.env.start()
        books._ready.clear()
        accounts.signup("owner", "owner-pass-1")

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def do(self, **a):
        return books.do(a, OWNER)

    def balanced(self):
        """Every total of the books, worked out in two independent ways."""
        with books.db() as con:
            posted = ledger.postings(con)
            by = {}
            for _, t, i, _, x in posted:
                by[(t, i)] = by.get((t, i), 0) + x
            self.assertEqual([k for k, v in by.items() if abs(v) > 0.004], [], "an entry whose two sides differ")
            t = ledger.totals(posted)
            for day in ("9999", ago(0), ago(20), ago(45)):
                self.assertAlmostEqual(ledger.balance_sheet(con, day)["off"], 0, 2, day)
                rows = ledger.trial_balance(con, day)
                self.assertAlmostEqual(sum(r[1] or 0 for r in rows), sum(r[2] or 0 for r in rows), 2)
            for pid, b in books.balances(con).items():
                self.assertAlmostEqual(b, t.get(("party", pid), 0), 2)
                self.assertAlmostEqual(b, ledger.ledger(con, ("party", pid), "0001-01-01", "9999")[2], 2)
            cash, bank = books.money_now(con)
            self.assertAlmostEqual(cash, t.get("cash", 0), 2)
            self.assertAlmostEqual(bank, t.get("bank", 0), 2)
            moves, have = ledger.stock_moves(con)
            for r in con.execute("SELECT id, name, stock FROM items"):
                self.assertAlmostEqual(r["stock"], have.get(r["id"], [0])[0], 5, r["name"])
                if abs(r["stock"]) < 1e-9:
                    self.assertAlmostEqual(have.get(r["id"], [0, 0])[1], 0, 2)  # no goods, no worth
            self.assertAlmostEqual(sum(h[1] for h in have.values()), t.get("stock", 0), 2)
            # money people owe, by age, is the same money as in the balances
            late = {r[0]: r[-1] for r in ledger.overdue(con, TODAY.isoformat())}
            ids = {r["id"]: r["name"] for r in con.execute("SELECT id, name FROM parties")}
            self.assertEqual({k: round(v, 2) for k, v in late.items()}, {ids[p]: b for p, b in books.balances(con).items() if b > 0.004})

    def test_random_books_always_balance(self):
        for seed in range(3):
            rng = random.Random(seed)
            with self.subTest(seed=seed):
                self.tearDown()
                self.setUp()
                for n in range(6):
                    self.do(action="add_item", name=f"Item{n}", unit="pcs", buy_price=rng.choice([10, 33.33, 99.99]), sell_price=150,
                            gst=rng.choice([0, 5, 12, 18]), stock=rng.choice([0, 5, 12.5]))
                for n in range(5):
                    self.do(action="add_party", name=f"Person{n}", opening=rng.choice([0, 0, 500, -750.5]))
                self.do(action="transfer", src="owner", dst="cash", amount=20000, date=ago(60))
                done = refused = 0
                for _ in range(250):
                    party, item, date = f"Person{rng.randrange(5)}", f"Item{rng.randrange(6)}", ago(rng.randrange(60))
                    qty, rate = rng.choice([1, 2, 3, 0.5, 7.25]), rng.choice([10, 12.35, 99.99, 150])
                    paid, t = rng.choice(["cash", "bank", "credit"]), rng.choice(["sales", "purchases", "payments", "expenses", "transfers"])
                    a = rng.choice([
                        dict(action="sale", party=party, item=item, qty=qty, rate=rate, paid=paid, date=date),
                        dict(action="purchase", party=party, item=item, qty=qty * 2, rate=rate, paid=paid, date=date),
                        dict(action="sale", party=party, item=item, qty=1, back=True, date=date),
                        dict(action="purchase", party=party, item=item, qty=1, rate=rng.choice([None, 11]), back=True, date=date),
                        dict(action="bill", kind=rng.choice(["sale", "purchase"]), party=party, paid=paid, date=date,
                             lines=[dict(item=f"Item{n}", qty=qty, rate=rate + n) for n in range(3)]),
                        dict(action="payment", party=party, amount=rng.choice([100, 333.33]), direction=rng.choice(["received", "paid"]), mode="bank", date=date),
                        dict(action="expense", category=rng.choice(["Rent", "Tea"]), amount=50.55, date=date),
                        dict(action="transfer", src=rng.choice(["cash", "owner"]), dst="bank", amount=250, date=date),
                        dict(action="transfer", src="HDFC loan", dst="bank", amount=1000, group="loan", date=date),
                        dict(action="transfer", src="cash", dst="Computer", amount=400, group="asset", date=date),
                        dict(action="transfer", src="Commission", dst="cash", amount=75, group="income", date=date),
                        dict(action="cancel", table=t, id=rng.randint(1, 80), whole=rng.random() < .3),
                        dict(action="edit", table="sales", id=rng.randint(1, 120), qty=rng.choice([1, 4]), **({"party": party, "paid": paid} if rng.random() < .5 else {})),
                        dict(action="edit", table="purchases", id=rng.randint(1, 120), rate=rate, date=date),
                        dict(action="edit_item", name=item, stock=rng.choice([0, 3, 20]))])
                    try:
                        self.do(**a)
                        done += 1
                    except ValueError:
                        refused += 1
                self.assertGreater(done, 150)
                self.balanced()

    def test_cost_is_the_moving_average_opening_stock_included(self):
        self.do(action="add_item", name="Rice", unit="bag", buy_price=100, sell_price=300, stock=10)
        self.do(action="purchase", party="Kumar", item="Rice", qty=10, rate=200)
        self.do(action="sale", party="Ramesh", item="Rice", qty=10, rate=300)
        with books.db() as con:
            p = ledger.profit(con, ago(0), ago(0))
        self.assertEqual((p["sales"], p["cost"], p["net"]), (3000, 1500, 1500))

    def test_the_quick_stock_worth_is_the_full_one(self):
        """After every kind of change: the worth from the changed items only, and the same worked out from nothing."""
        rnd, n = random.Random(5), 0
        for item in "ABCDEF":
            self.do(action="add_item", name=item, unit="bag", buy_price=rnd.randint(5, 50), sell_price=90, stock=rnd.randint(0, 9))
        for i in range(160):
            item, kind = rnd.choice("ABCDEF"), rnd.choice(["sale", "sale", "purchase", "purchase", "cancel", "edit", "edit_item"])
            try:
                if kind in ("sale", "purchase"):
                    self.do(action=kind, party="Asha", item=item, qty=rnd.randint(1, 9), rate=rnd.randint(5, 99), date=ago(rnd.randint(0, 9)), back=rnd.random() < .15)
                elif kind == "edit_item":
                    self.do(action="edit_item", name=item, buy_price=rnd.randint(5, 50))
                else:
                    self.do(action=kind, kind=rnd.choice(["sale", "purchase"]), id=rnd.randint(1, 30), **({"qty": rnd.randint(1, 9)} if kind == "edit" else {}))
                n += 1
            except ValueError:
                continue
            with books.db() as con:
                quick, full = ledger.in_stock(con), ledger.stock_moves(con)[1]
                self.assertEqual({k: v for k, v in quick.items() if v != [0, 0]}, {k: v for k, v in full.items() if v != [0, 0]}, (i, kind))
        self.assertGreater(n, 80)

    def test_sold_before_it_was_bought(self):
        self.do(action="sale", party="Ramesh", item="Oil", qty=5, rate=150, date=ago(3))
        self.do(action="purchase", party="Kumar", item="Oil", qty=10, rate=100, date=ago(1))
        with books.db() as con:
            self.assertEqual(ledger.stock_moves(con)[1], {1: [5, 500.0]})  # what is left is worth what it cost
            self.assertEqual(ledger.profit(con, ago(9), ago(0))["cost"], 500)
        self.balanced()

    def test_paise_are_rounded_like_people_do(self):
        self.assertEqual([ledger.times(1, 1.005), ledger.times(3, .335), ledger.percent(2.5, 5), ledger.r2(-1.005)], [1.01, 1.01, .13, -1.01])

    def test_gst_by_rate_and_state(self):
        self.do(action="shop_details", name="Asha Stores", gstin="24ABCDE1234F1Z5")
        self.do(action="add_party", name="Here", gstin="24ABCDE1234F1Z5")
        self.do(action="add_party", name="Far", gstin="27ABCDE1234F1Z5")
        for who in ("Here", "Far", "Walk in"):
            self.do(action="sale", party=who, item="Soap", qty=1, rate=100, gst=18)
        with books.db() as con:
            rows, got, paid = ledger.gst(con, ago(0), ago(0), "24")
        self.assertEqual(rows["sales"], [[18, 300, 18, 18, 18]])
        self.assertEqual((got, paid), (54, 0))

    def test_old_books_are_upgraded_and_balance(self):
        """Books from before the ledger: a copy is kept, stock that came from nowhere becomes opening stock."""
        path = books.db_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        con = sqlite3.connect(path)
        con.executescript(books.SCHEMA)
        con.execute("INSERT INTO roles VALUES ('accountant', ?, 'system', 1)", (json.dumps(["payment.edit", "reports.view", "expense.add"]),))
        con.execute("INSERT INTO roles VALUES ('cashier', ?, 'owner', 1)", (json.dumps(["payment.add"]),))
        con.execute("INSERT INTO items (id, name, unit, buy_price, stock, created) VALUES (1, 'Rice', 'bag', 200, 22, 1)")
        con.execute("INSERT INTO parties (id, name, created) VALUES (1, 'Ramesh', 1)")
        for t, q in (("purchases", 20), ("sales", 8)):
            con.execute(f"INSERT INTO {t} (date, party_id, item_id, qty, rate, amount, gst_rate, gst, total, paid, created) VALUES (?, 1, 1, ?, 200, ?, 0, 0, ?, 'credit', 1)",
                        (ago(5), q, q * 200, q * 200))
        con.execute("INSERT INTO audit (t, user, action, detail) VALUES (1, 'owner', 'add_item', ?)", (json.dumps({"id": 1, "buy_price": 150}),))
        con.execute("PRAGMA user_version = 2")
        con.commit()
        con.close()
        books._ready.clear()
        with books.db() as con:
            a = dict(con.execute("SELECT * FROM adjustments").fetchone())
            roles = {r["name"]: json.loads(r["perms"]) for r in con.execute("SELECT * FROM roles")}
        self.assertEqual((a["qty"], a["rate"], a["kind"]), (10, 150, "opening"))
        self.assertIn("transfer.add", roles["accountant"])
        self.assertEqual(roles["cashier"], ["payment.add"])  # the owner's own roles are never changed
        self.assertTrue(os.path.exists(path + ".before-v3"))
        self.balanced()


class GstBill(unittest.TestCase):
    """The full GST bill: discount, states, address, UPI, and what is still missing."""
    setUp, tearDown, do, balanced = LedgerTest.setUp, LedgerTest.tearDown, LedgerTest.do, LedgerTest.balanced

    def bill(self, rid):
        import invoice
        with books.db() as con:
            v = books.invoice(con, rid, OWNER)
        return v, invoice.page(v), invoice.missing(v)

    def test_discount_is_taken_off_before_gst(self):
        self.do(action="add_item", name="Rice", unit="bag", buy_price=50, sell_price=100, gst=18, stock=100)
        r = self.do(action="sale", party="Ramesh", item="Rice", qty=10, rate=100, disc=10, paid="credit")
        v, page, _ = self.bill(r["id"])
        self.assertEqual((v["gross"], v["off"], v["amount"], v["gst"], v["total"]), (1000, 100, 900, 162, 1062))
        self.assertIn("Before discount", page)
        self.balanced()
        new = self.do(action="edit", table="sales", id=r["id"], qty=5)  # a change keeps the discount
        self.assertEqual(self.bill(new["id"])[0]["amount"], 450)
        back = self.do(action="sale", party="Ramesh", item="Rice", qty=5, back=True)  # goods come back at what was really paid
        self.assertEqual(self.bill(back["id"])[0]["amount"], 450)
        self.assertIn("Against bill " + self.bill(new["id"])[0]["no"], self.bill(back["id"])[1])  # a credit note names the first bill
        with books.db() as con:
            self.assertEqual([x for x in books.balances(con).values() if abs(x) > .005], [])
        self.balanced()
        last = self.do(action="sale", party="Ramesh", item="Rice", qty=1, rate=100, disc=10)
        last = self.do(action="edit", table="sales", id=last["id"], disc=0)
        self.assertEqual(self.bill(last["id"])[0]["amount"], 100)
        self.do(action="cancel", table="sales", id=last["id"])
        self.balanced()
        for bad in (100, -5, "x"):
            self.assertRaises(ValueError, self.do, action="sale", party="Ramesh", item="Rice", qty=1, rate=100, disc=bad)

    def test_state_decides_igst_even_without_a_gstin(self):
        self.do(action="shop_details", name="Asha Stores", gstin="24ABCDE1234F1Z5", address="Ahmedabad", state="Goa")
        self.do(action="add_party", name="Near", state="gujarat")
        self.do(action="add_party", name="Far", state="27", address="12 Main Road, Pune")
        ids = {p: self.do(action="sale", party=p, item="Soap", qty=1, rate=100, gst=18)["id"] for p in ("Near", "Far", "Walk in")}
        for p, away, supply in (("Near", False, "24"), ("Far", True, "27"), ("Walk in", False, "24")):
            v, page, _ = self.bill(ids[p])
            self.assertEqual((v["away"], v["supply"], v["state"]), (away, supply, "24"), p)
            self.assertIn("IGST" if away else "CGST", page)
        self.assertIn("Maharashtra (27)", self.bill(ids["Far"])[1])
        with books.db() as con:
            rows = ledger.gst(con, "2000-01-01", "2999-01-01", "24")[0]["sales"]
        self.assertEqual(rows, [[18, 300, 18, 18, 18]])
        self.assertRaises(ValueError, self.do, action="add_party", name="X", state="Atlantis")
        self.assertRaises(ValueError, self.do, action="add_party", name="X", state="Goa", gstin="24ABCDE1234F1Z5")

    def test_bill_says_what_is_missing(self):
        r = self.do(action="sale", party="Big <b>Buyer", item="Machine", qty=1, rate=60000, gst=18, paid="credit")
        self.assertIn("no GSTIN yet", " ".join(self.bill(r["id"])[2]))
        self.do(action="shop_details", name="Asha Stores", gstin="24ABCDE1234F1Z5", address="Ahmedabad", upi="asha@okaxis", terms="No <returns>")
        v, page, todo = self.bill(r["id"])
        self.assertEqual(["HSN" in " ".join(todo), "50,000" in " ".join(todo)], [True, True])
        self.do(action="edit_item", name="Machine", hsn="8479")
        self.do(action="edit_party", name="Big <b>Buyer", address="5 <i>Hill Road\nSurat", state="Gujarat")
        v, page, todo = self.bill(r["id"])
        self.assertEqual(todo, [])
        for x in ("Tax invoice", "Place of supply", "Gujarat (24)", "Reverse charge: No", "Authorised signatory", "HSN 8479", "asha@okaxis", "<svg", "No &lt;returns&gt;", "5 &lt;i&gt;Hill Road"):
            self.assertIn(x, page)
        self.assertNotIn("<b>Buyer", page)
        self.assertNotIn("<i>Hill", page)
        paid = self.do(action="sale", party="Ramesh", item="Books", qty=1, rate=100)
        page = self.bill(paid["id"])[1]
        self.assertIn("Bill of supply", page)  # a shop with a GSTIN, no GST on the bill
        self.assertNotIn("<svg", page)  # paid already: nobody should pay twice
        self.assertRaises(ValueError, self.do, action="shop_details", name="A", upi="not an id")

    def test_gst_file_for_the_accountant_adds_up(self):
        import io, zipfile
        import books_io, sheets
        self.do(action="shop_details", name="Asha Stores", gstin="24ABCDE1234F1Z5")
        self.do(action="add_party", name="Reg", gstin="24ABCDE1234F1Z5")
        self.do(action="add_party", name="Far", state="Maharashtra")
        for name, gst, hsn in (("Rice", 5, "1006"), ("Soap", 18, "3401"), ("Milk", 0, "")):
            self.do(action="add_item", name=name, gst=gst, hsn=hsn, sell_price=100, stock=9999)
        self.do(action="bill", kind="sale", party="Reg", paid="credit", lines=[{"item": "Rice", "qty": 10, "rate": 100}, {"item": "Soap", "qty": 5, "rate": 100}])
        self.do(action="sale", party="Reg", item="Rice", qty=2, back=True)
        self.do(action="sale", party="Far", item="Soap", qty=2000, rate=100)
        self.do(action="sale", party="Far", item="Soap", qty=1, rate=100)
        self.do(action="sale", party="Walk in", item="Milk", qty=3, rate=50)
        gone = self.do(action="sale", party="Walk in", item="Soap", qty=1, rate=100)
        self.do(action="cancel", table="sales", id=gone["id"])
        with books.db() as con:
            s = dict(ledger.gst_return(con, "2000-01-01", "2999-01-01", "24", books.STATES, books.invoice_no))
            both = ledger.gst(con, "2000-01-01", "2999-01-01", "24")[0]["sales"]
        self.assertEqual([r[8:] for r in s["B2B"][1:]], [[5, 1000, 50], [18, 500, 90]])
        self.assertEqual({r[4] for r in s["B2B"][1:]}, {1640})
        self.assertEqual(s["Credit notes"][1][4:], [s["B2B"][1][2], books.today(), "24-Gujarat", 210, 5, 200, 10])
        self.assertEqual([r[2:] for r in s["B2C large"][1:]], [[236000, "27-Maharashtra", 18, 200000, 36000]])
        self.assertEqual(s["B2C others"][1:], [["27-Maharashtra", 18, 100, 18]])
        self.assertEqual(s["No GST"][1:], [["Same state", "without GSTIN", 150]])
        self.assertEqual(s["Bills given"][1][2:], [5, 1])
        tax = sum(sum(r[2:]) for r in both)  # every sheet together is the GST report
        self.assertAlmostEqual(sum(sum(r[7:]) for r in s["HSN"][1:]), tax)
        self.assertAlmostEqual(sum(r[-1] for t in ("B2B", "B2C large", "B2C others") for r in s[t][1:]) - s["Credit notes"][1][-1], tax)
        name, _, data = books_io.dump_report({"kind": "gst", "from": "2026-01-01", "to": books.today()}, OWNER)
        self.assertEqual(len([n for n in zipfile.ZipFile(io.BytesIO(data)).namelist() if "sheets/sheet" in n]), 8)
        self.assertTrue(sheets.read_table(name, data, "B2B"))

    def test_upi_link_fits_any_name(self):
        import invoice
        import qr
        for name in ("Asha Stores & Sons", "શ્રી ગણેશ કિરાણા સ્ટોર અને ટ્રેડિંગ કંપની" * 2):
            link = invoice.upi_link({"shop": {"upi": "a" * 90 + "@okaxis", "name": name}, "total": 1062.5, "no": "2026-27/0012"})
            self.assertIn("am=1062.50&cu=INR", link)
            qr.matrix(link)

    def test_books_of_version_3_open(self):
        with mock.patch.object(books, "_to_v4"), mock.patch.object(books, "_to_v5"), mock.patch.object(books, "_to_v6"), mock.patch.object(books, "_to_v7"), mock.patch.object(books, "_to_v8"):  # books made before this version
            with books.db() as con:
                books._save(con, books._clean({"action": "sale", "party": "Ramesh", "item": "Soap", "qty": 2, "rate": 50}), OWNER, 1)
            with books.db() as con:
                self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], 3)
        books._ready.clear()
        self.assertEqual(self.bill(1)[0]["total"], 100)
        self.do(action="sale", party="Ramesh", item="Soap", qty=2, rate=50, disc=10)
        self.assertEqual(self.bill(2)[0]["total"], 90)
        self.balanced()


if __name__ == "__main__":
    unittest.main()
