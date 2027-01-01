"""Several bank accounts: every entry in the right one, and all the totals as before."""
import os
import random
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "pi-server")]
import accounts  # noqa: E402
import banks  # noqa: E402
import books  # noqa: E402
import books_io  # noqa: E402
import ledger  # noqa: E402

OWNER = {"name": "owner", "admin": True}


class Banks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"ACCOUNTS_DIR": self.tmp.name})
        self.env.start()
        accounts.signup("owner", "owner-pass-1")
        self.do(action="add_item", name="Rice", unit="bag", buy_price=1000, sell_price=1200, stock=50)
        for p in ("Ramesh", "Kumar Traders"):
            self.do(action="add_party", name=p)
        self.do(action="payment", party="Ramesh", direction="received", amount=700, mode="bank")  # from before there were more
        self.do(action="edit_bank", name="Bank", new_name="HDFC")
        self.do(action="add_bank", name="SBI", opening=10000)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def do(self, **a):
        return books.do(a, OWNER)

    def have(self):
        """What is in each account, counted twice: from the lists and from the double entries."""
        with books.db() as con:
            out, t = dict(banks.balances(con)), ledger.totals(ledger.postings(con))
            for i, n in banks.names(con):
                self.assertAlmostEqual(out[n], t.get(("bank", i) if i else "bank", 0), 2, n)
            self.assertAlmostEqual(sum(out.values()), books.money_now(con)[1], 2)
            self.assertAlmostEqual(ledger.balance_sheet(con, "9999")["off"], 0, 2)
        return out

    def read(self, said):
        a, question = books.understand(said, OWNER)
        return books.check(a, OWNER) if a else question

    def last(self, table):
        with books.db() as con:
            return con.execute(f"SELECT * FROM {table} t WHERE {ledger.LIVE} ORDER BY id DESC LIMIT 1").fetchone()

    def test_each_kind_of_entry(self):
        self.assertEqual(self.have(), {"HDFC": 700, "SBI": 10000})
        self.do(action="payment", party="Ramesh", direction="received", amount=500, mode="bank", bank="SBI")
        self.do(action="expense", category="Rent", amount=300, mode="bank", bank="sbi")
        self.do(action="sale", party="Ramesh", item="Rice", qty=2, rate=1200, paid="bank", bank="SBI")
        self.do(action="purchase", party="Kumar Traders", item="Rice", qty=1, rate=100, paid="bank", bank="HDFC")
        self.do(action="bill", kind="sale", party="Ramesh", paid="bank", bank="SBI", lines=[{"item": "Rice", "qty": 1, "rate": 50}, {"item": "Rice", "qty": 1, "rate": 30}])
        self.do(action="transfer", src="cash", dst="SBI", amount=40)
        self.do(action="transfer", src="SBI", dst="HDFC", amount=1000)
        self.assertEqual(self.have(), {"HDFC": 1600, "SBI": 10000 + 500 - 300 + 2400 + 80 + 40 - 1000})
        self.do(action="sale", party="Ramesh", item="Rice", qty=1, rate=10, paid="cash", bank="SBI")  # cash has no bank
        self.assertEqual(self.have()["SBI"], 11720)

    def test_money_moved_between_banks_is_no_income(self):
        with books.db() as con:
            before = books._cash(con, books.today(), books.today())
        self.do(action="transfer", src="SBI", dst="HDFC", amount=1000)
        self.do(action="transfer", src="cash", dst="SBI", amount=10)
        with books.db() as con:
            self.assertEqual(books._cash(con, books.today(), books.today()), before)
        for bad in ({"src": "SBI", "dst": "sbi"}, {"src": "HDFC", "dst": "bank"}, {"src": "Axis", "dst": "SBI"}):
            with self.assertRaises(ValueError, msg=bad):
                self.do(action="transfer", amount=5, **bad)

    def test_change_and_cancel(self):
        self.do(action="payment", party="Ramesh", direction="received", amount=500, mode="bank", bank="SBI")
        self.do(action="edit", table="payments", id=self.last("payments")["id"], changes={"amount": 600})
        self.assertEqual(self.have(), {"HDFC": 700, "SBI": 10600})
        self.do(action="edit", table="payments", id=self.last("payments")["id"], changes={"mode": "bank", "bank": "HDFC"})
        self.assertEqual(self.have(), {"HDFC": 1300, "SBI": 10000})
        self.do(action="edit", table="payments", id=self.last("payments")["id"], changes={"bank": "SBI"})
        self.do(action="edit", table="payments", id=self.last("payments")["id"], changes={"mode": "cash"})
        self.assertEqual(self.have(), {"HDFC": 700, "SBI": 10000})
        self.do(action="transfer", src="SBI", dst="HDFC", amount=100)
        self.do(action="edit", table="transfers", id=self.last("transfers")["id"], changes={"amount": 150})
        self.assertEqual(self.have(), {"HDFC": 850, "SBI": 9850})
        self.do(action="cancel", table="transfers", id=self.last("transfers")["id"])
        self.assertEqual(self.have(), {"HDFC": 700, "SBI": 10000})

    def test_a_whole_bill_moves_together_and_goods_back_go_the_same_way(self):
        self.do(action="bill", kind="sale", party="Ramesh", paid="bank", bank="SBI", lines=[{"item": "Rice", "qty": 1, "rate": 50}, {"item": "Rice", "qty": 1, "rate": 30}])
        self.do(action="edit", table="sales", id=self.last("sales")["id"], changes={"paid": "bank", "bank": "HDFC"})
        self.assertEqual(self.have(), {"HDFC": 780, "SBI": 10000})
        self.do(action="sale", party="Ramesh", item="Rice", qty=2, rate=100, paid="bank", bank="SBI")
        self.do(action="sale", party="Ramesh", item="Rice", qty=1, back=True)
        self.assertEqual(self.have(), {"HDFC": 780, "SBI": 10100})

    def test_names(self):
        for bad in ({"action": "add_bank", "name": "sbi"}, {"action": "add_bank", "name": "HDFC"}, {"action": "add_bank", "name": "Cash"}, {"action": "add_bank", "name": "Ramesh"},
                    {"action": "add_bank", "name": "bank:7"}, {"action": "delete_bank", "name": "HDFC"}, {"action": "delete_bank", "name": "SBI"}, {"action": "edit_bank", "name": "SBI", "new_name": "HDFC"},
                    {"action": "add_bank", "name": "Axis", "opening": -5}, {"action": "payment", "party": "Ramesh", "direction": "paid", "amount": 5, "mode": "bank", "bank": "Axis"}):
            with self.assertRaises(ValueError, msg=bad):
                self.do(**bad)
        self.do(action="edit_bank", name="SBI", new_name="State Bank")
        self.assertEqual(self.have(), {"HDFC": 700, "State Bank": 10000})
        self.do(action="add_bank", name="Axis")
        self.do(action="delete_bank", name="Axis")

    def test_who_may(self):
        with mock.patch.object(books, "perms_of", return_value={"payment.add"}):
            for a in ({"action": "add_bank", "name": "Axis"}, {"action": "edit_bank", "name": "SBI", "new_name": "X1"}, {"action": "delete_bank", "name": "SBI"}):
                with self.assertRaises(PermissionError):
                    books.check(a, {"name": "asha"})

    def test_reports_and_files(self):
        self.do(action="expense", category="Rent", amount=300, mode="bank", bank="SBI")
        self.assertIn("- SBI: ₹9,700", self.do(action="report", kind="money")["text"])
        self.assertIn("Bank book, SBI", self.do(action="report", kind="ledger", account="SBI")["text"])
        with books.db() as con:
            own = dict(ledger.balance_sheet(con, "9999")["own"])
        self.assertEqual((own["HDFC"], own["SBI"]), (700, 9700))
        text = books_io.dump("expenses", "csv", OWNER)[2].decode("utf-8-sig")
        self.assertIn("SBI", text)
        self.assertIn("SBI", books_io.dump("transfers", "csv", OWNER)[2].decode("utf-8-sig"))

    def test_sentences(self):
        want = {"received 5000 from Ramesh in SBI": ("payment", "SBI"), "ramesh ne 5000 SBI me diye": ("payment", "SBI"), "રમેશ પાસેથી 5000 એસબીઆઈમાં મળ્યા": ("payment", "SBI"),
                "paid 3000 to Kumar Traders by SBI bank": ("payment", "SBI"), "paid rent 8000 from SBI": ("expense", "SBI"), "ભાડું 8000 SBI માંથી ભર્યું": ("expense", "SBI"),
                "sold 2 bags rice to Ramesh at 1200 SBI": ("sale", "SBI"), "bought 2 bags rice from Kumar Traders at 1000 from SBI": ("purchase", "SBI"),
                "paid 3000 to Kumar Traders from HDFC": ("payment", None), "received 5000 from Ramesh upi": ("payment", None), "received 5000 from Ramesh": ("payment", None)}
        for said, (kind, bank) in want.items():
            a = self.read(said)
            self.assertEqual((a["action"], a.get("bank")), (kind, bank), said)
        self.assertEqual(self.read("paid 3000 to Kumar Traders from HDFC")["mode"], "bank")
        moves = {"deposited 5000 in SBI": ("cash", "SBI"), "yesterday withdrew 2000 from SBI": ("SBI", "cash"), "SBI se 2000 nikale": ("SBI", "cash"), "SBI માં 5000 જમા કર્યા": ("cash", "SBI"),
                 "moved 5000 from HDFC to SBI": ("bank", "SBI"), "SBI માંથી HDFC માં 5000 મોકલ્યા": ("SBI", "bank"), "took loan 100000 from HDFC in SBI": ("HDFC loan", "SBI"),
                 "repaid loan 5000 to HDFC from SBI": ("SBI", "HDFC loan")}
        for said, want in moves.items():
            a = self.read(said)
            self.assertEqual((a["action"], a["src"], a["dst"]), ("transfer", *want), said)
        self.assertEqual(self.read("SBI balance")["account"], "SBI")
        for said in ("paid 5000 to SBI", "HDFC SBI 5000"):
            self.assertIsInstance(self.read(said), str, said)

    def test_random_entries_always_add_up(self):
        rnd = random.Random(5)
        for _ in range(120):
            bank, kind = rnd.choice(["HDFC", "SBI"]), rnd.choice(["sale", "purchase", "payment", "expense", "transfer", "cancel"])
            if kind in ("sale", "purchase"):
                self.do(action=kind, party="Ramesh", item="Rice", qty=rnd.randint(1, 5), rate=rnd.choice([10, 99.5, 33.33]), paid=rnd.choice(["bank", "cash", "credit"]), bank=bank)
            elif kind == "payment":
                self.do(action=kind, party="Ramesh", direction=rnd.choice(["paid", "received"]), amount=rnd.randint(1, 900), mode="bank", bank=bank)
            elif kind == "expense":
                self.do(action=kind, category="Tea", amount=rnd.randint(1, 90), mode="bank", bank=bank)
            elif kind == "transfer":
                self.do(action=kind, src=bank, dst=rnd.choice(["cash", "owner", "SBI" if bank == "HDFC" else "HDFC"]), amount=rnd.randint(1, 90))
            else:
                row = self.last(rnd.choice(["sales", "payments", "transfers"]))
                if row:
                    self.do(action="cancel", table="sales" if "qty" in row.keys() else "payments" if "mode" in row.keys() else "transfers", id=row["id"])
        self.have()


if __name__ == "__main__":
    unittest.main()
