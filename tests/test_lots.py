"""Batches, expiry dates and barcodes: always in step with the stock, nothing past its date is sold."""
import datetime
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "pi-server")]
import accounts  # noqa: E402
import books  # noqa: E402
import books_io  # noqa: E402
import invoice  # noqa: E402
import ledger  # noqa: E402
import lots  # noqa: E402

OWNER = {"name": "owner", "admin": True}
DAY = lambda n: (datetime.date.today() + datetime.timedelta(days=n)).isoformat()  # noqa: E731


class Lots(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"ACCOUNTS_DIR": self.tmp.name})
        self.env.start()
        accounts.signup("owner", "owner-pass-1")
        self.do(action="add_item", name="Syrup", unit="bottle", sell_price=100, barcode="8901234567890")
        self.buy(4, "b1", DAY(20))
        self.buy(10, "B2", DAY(200))

    def tearDown(self):
        with books.db() as con:  # whatever happened: the batches are never more than the stock, and the books balance
            for i, rows in lots.left(con).items():
                self.assertLessEqual(sum(r["left"] for r in rows), con.execute("SELECT stock FROM items WHERE id = ?", (i,)).fetchone()[0] + 1e-6)
        self.env.stop()
        self.tmp.cleanup()

    def do(self, **a):
        return books.do(a, OWNER)

    def buy(self, qty, batch="", expiry="", **a):
        return self.do(action="purchase", party="Kumar", item="Syrup", qty=qty, rate=50, batch=batch, expiry=expiry, **a)

    def sell(self, qty, **a):
        return self.do(**dict({"action": "sale", "party": "Ramesh", "item": "Syrup", "qty": qty, "rate": 100}, **a))

    def left(self):
        with books.db() as con:
            return {r["batch"]: r["left"] for r in lots.listed(con)}

    def test_dates_as_printed(self):
        for said, want in {"03/2027": "2027-03-31", "02/28": "2028-02-29", "2027-03": "2027-03-31", "31/03/2027": "2027-03-31", "mar 2027": "2027-03-31", "5 Mar 27": "2027-03-05", "2027-03-05": "2027-03-05"}.items():
            self.assertEqual(lots.date(said), want, said)
        for bad in ("31/02/2027", "13/2027", "soon", "2027", "99"):
            with self.assertRaises(ValueError, msg=bad):
                lots.date(bad)

    def test_first_to_expire_is_sold_first(self):
        self.sell(3)
        self.assertEqual(self.left(), {"B1": 1, "B2": 10})
        out = self.sell(5)  # from two batches: two lines on one bill
        with books.db() as con:
            v = books.invoice(con, out["bill"], OWNER)
        self.assertEqual([(x["batch"], x["qty"]) for x in v["lines"]], [("B1", 1), ("B2", 4)])
        self.assertIn("Batch B2, expires", invoice.page(v))
        self.assertEqual(self.left(), {"B2": 6})

    def test_named_batch_change_cancel_and_goods_back(self):
        sold = self.sell(2, batch="b2")
        self.assertEqual(self.left(), {"B1": 4, "B2": 8})
        new = self.do(action="edit", table="sales", id=sold["id"], changes={"qty": 3})
        self.assertEqual(self.left(), {"B1": 4, "B2": 7})
        new = self.do(action="edit", table="sales", id=new["id"], changes={"batch": "B1"})
        self.assertEqual(self.left(), {"B1": 1, "B2": 10})
        self.sell(1, back=True)  # goes back to the batch it was sold from
        self.assertEqual(self.left(), {"B1": 2, "B2": 10})
        self.do(action="cancel", table="sales", id=new["id"])
        self.assertEqual(self.left()["B1"], 5)

    def test_nothing_past_its_date_is_sold(self):
        self.buy(5, "OLD", DAY(-1), date=DAY(-30))
        with self.assertRaisesRegex(ValueError, "can't be sold any more"):
            self.sell(1, batch="OLD")
        a = books.check({"action": "sale", "party": "Ramesh", "item": "Syrup", "qty": 2, "rate": 100}, OWNER)
        self.assertEqual(a["batch"], "B1")
        self.assertTrue(any("expired on" in x for x in books.card(a, OWNER)))
        self.assertIn("Already expired", self.do(action="report", kind="expiry")["text"])

    def test_sold_without_a_batch_and_counted(self):
        self.sell(2, batch="-")
        self.assertEqual(self.left(), {"B1": 2, "B2": 10})  # the first to expire is taken to be gone
        self.do(action="edit_item", name="Syrup", changes={"stock": 9})
        self.assertEqual(self.left(), {"B2": 9})
        self.buy(3)  # goods without a date
        self.assertEqual(self.left()["B2"], 10)

    def test_taking_out(self):
        with self.assertRaises(ValueError):
            self.do(action="throw_out", item="Syrup", batch="B1", expiry=DAY(20), qty=5)
        self.do(action="throw_out", item="Syrup", batch="B1", expiry=DAY(20), qty=4)
        self.assertEqual(self.left(), {"B2": 10})
        with books.db() as con:
            self.assertEqual(con.execute("SELECT stock FROM items").fetchone()[0], 10)
            self.assertAlmostEqual(ledger.in_stock(con)[1][1], 500, 2)
        self.assertIn("Took 4 Syrup", [r["what"] for r in books.view("activity", OWNER)["activity"]][0])

    def test_opening_stock_has_a_date_too(self):
        self.do(action="add_item", name="Milk", unit="pcs", buy_price=20, stock=6, expiry=DAY(3))
        home = books.view("home", OWNER)["expiring"]
        self.assertEqual([(r["item"], r["left"]) for r in home], [("Milk", 6), ("Syrup", 4)])

    def test_barcodes(self):
        self.do(action="sale", party="Ramesh", item="8901234567890", qty=1, rate=100)
        with books.db() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM items").fetchone()[0], 1)
        with self.assertRaisesRegex(ValueError, "belongs to Syrup"):
            self.do(action="add_item", name="Other", barcode="8901234567890")
        with self.assertRaises(ValueError):
            self.do(action="add_item", name="Other", barcode="<b>")
        self.do(action="edit_item", name="Syrup", changes={"barcode": "-"})
        self.do(action="add_item", name="Other", barcode="8901234567890")
        self.assertEqual([x["name"] for x in books.view("stock", OWNER, {"find": "8901234567890"})["stock"]], ["Other"])

    def test_who_may(self):
        with mock.patch.object(books, "perms_of", return_value={"sale.add"}):
            self.assertNotIn("lots", books.view("expiry", {"name": "asha"}))
            for a in ({"action": "throw_out", "item": "Syrup", "qty": 1, "batch": "B1"}, {"action": "report", "kind": "expiry"}):
                with self.assertRaises(PermissionError):
                    books.check(a, {"name": "asha"})
            self.assertTrue(all(len(x) == 2 for i in books.state({"name": "asha"})["items"] for x in i["lots"]))  # which batches, not how many

    def test_file_out_and_in(self):
        name, _, data = books_io.dump("purchases", "xlsx", OWNER)
        out = books_io.load("purchases", name, data, OWNER, save=True)
        self.assertEqual((out["saved"], out["bad"], out["ignored"] and [x for x in out["ignored"] if x in ("Batch", "Expiry", "Godown")]), (2, 0, []))
        self.assertEqual(self.left(), {"B1": 8, "B2": 20})
        self.do(action="add_column", table="purchases", column="batch_no", type="text")  # an own column keeps its own title
        self.assertEqual(books_io._map("purchases", ["Batch no", "Batch"])[0], {0: "x:batch_no", 1: "batch"})
        bad = books_io.load("sales", "s.csv", b"Customer,Item,Quantity,Rate,Godown\nRamesh,Syrup,1,100,Nowhere\n", OWNER)
        self.assertEqual(bad["bad"], 1)

    def test_sentences(self):
        a = books.understand("bought 10 bottles syrup from Kumar at 50 batch c7 expiry 05/2027", OWNER)[0]
        self.assertEqual((a["action"], a["item"], a["qty"], a["batch"], a["expiry"]), ("purchase", "Syrup", 10, "C7", "2027-05-31"))
        a = books.understand("sold 2 bottles syrup to Ramesh at 100 batch B2", OWNER)[0]
        self.assertEqual((a["action"], a["batch"]), ("sale", "B2"))
        for said in ("what will expire soon", "expired items", "kaunsa maal expire hone wala hai", "કયો માલ એક્સપાયર થવાનો છે"):
            self.assertEqual(books.understand(said, OWNER)[0], {"action": "report", "kind": "expiry"}, said)
        self.assertNotIn("batch", books.understand("sold 5 bottles syrup to Ramesh at 100", OWNER)[0])


if __name__ == "__main__":
    unittest.main()
