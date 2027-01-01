"""Quotations: a price for a customer that moves nothing, until it becomes a sale."""
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "pi-server")]
import accounts  # noqa: E402
import books  # noqa: E402
import invoice  # noqa: E402
import ledger  # noqa: E402
import quotes  # noqa: E402

OWNER = {"name": "owner", "admin": True}
LINES = [{"item": "Rice", "qty": 5, "rate": 1100, "disc": 10}, {"item": "Saffron", "qty": 1, "rate": 250, "unit": "gm"}]


class Quotes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"ACCOUNTS_DIR": self.tmp.name})
        self.env.start()
        accounts.signup("owner", "owner-pass-1")
        self.do(action="add_item", name="Rice", unit="bag", buy_price=1000, sell_price=1200, stock=50, gst=5)
        self.do(action="add_bank", name="SBI")

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def do(self, **a):
        return books.do(a, OWNER)

    def count(self):
        with books.db() as con:
            return [con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("sales", "items", "parties")] + [len(ledger.postings(con)), con.execute("SELECT stock FROM items WHERE name = 'Rice'").fetchone()[0]]

    def status(self, i=1):
        return next(q for q in books.view("quotes", OWNER)["quotes"] if q["id"] == i)["status"]

    def page(self, i=1):
        with books.db() as con:
            return invoice.page(quotes.sheet(con, i, OWNER))

    def test_it_moves_nothing_until_it_is_a_sale(self):
        before = self.count()
        out = self.do(action="quote", party="Suresh", lines=LINES, note="Free delivery")
        self.assertIn("₹5,447.50", out["text"])  # 5500 - 10 % + 5 % GST, and 250
        self.assertEqual(self.count(), before)
        self.do(action="edit_item", name="Rice", changes={"gst": 12, "sell_price": 2000})  # the promise stays as it was
        sold = self.do(action="quote_sale", id=1, paid="bank", bank="SBI")
        with books.db() as con:
            v = books.invoice(con, sold["bill"], OWNER)
            self.assertEqual(dict(books.banks.balances(con))["SBI"], 5447.5)
        self.assertEqual((v["total"], v["party"]["name"], len(v["lines"]), v["note"]), (5447.5, "Suresh", 2, "Free delivery"))
        self.assertEqual(self.count()[4], 45)
        self.assertEqual(self.status(), "sold")
        for a in ({"action": "quote_sale", "id": 1}, {"action": "edit_quote", "id": 1, "party": "X1", "lines": LINES}, {"action": "close_quote", "id": 1}, {"action": "quote_sale", "id": 9}):
            with self.assertRaises(ValueError, msg=a):
                self.do(**a)

    def test_a_cancelled_sale_gives_the_quotation_back(self):
        self.do(action="quote", party="Suresh", lines=LINES[:1])
        sold = self.do(action="quote_sale", id=1)
        self.do(action="cancel", table="sales", id=sold["id"])
        self.assertEqual(self.status(), "open")
        self.do(action="quote_sale", id=1)
        self.assertEqual(self.status(), "sold")

    def test_change_close_and_open_again(self):
        self.do(action="quote", party="Suresh", lines=LINES)
        self.do(action="edit_quote", id=1, party="Suresh Patel", lines=LINES[:1], valid=books.today())
        q = books.view("quotes", OWNER)["quotes"][0]
        self.assertEqual((q["party"], len(q["lines"]), q["valid"], q["no"]), ("Suresh Patel", 1, books.today(), "QT/1"))
        self.do(action="close_quote", id=1)
        self.assertEqual(self.status(), "closed")
        with self.assertRaises(ValueError):
            self.do(action="quote_sale", id=1)
        self.do(action="close_quote", id=1, reopen=True)
        self.assertEqual(self.status(), "open")

    def test_what_is_refused(self):
        for a in ({"party": "", "lines": LINES}, {"party": "Suresh", "lines": []}, {"party": "Suresh", "lines": [{"item": "Rice", "qty": -1, "rate": 5}]}, {"party": "Suresh", "lines": [{"item": "New thing", "qty": 1}]},
                  {"party": "Suresh", "lines": LINES, "valid": "2001-01-01"}, {"party": "Suresh", "lines": LINES, "valid": "soon"}):
            with self.assertRaises(ValueError, msg=a):
                self.do(action="quote", **a)
        with mock.patch.object(books, "perms_of", return_value={"payment.add"}):
            for a in ({"action": "quote", "party": "S1", "lines": LINES}, {"action": "quote_sale", "id": 1}, {"action": "close_quote", "id": 1}):
                with self.assertRaises(PermissionError):
                    books.check(a, {"name": "asha"})
            self.assertNotIn("quotes", books.view("quotes", {"name": "asha"}))
            with self.assertRaises(PermissionError), books.db() as con:
                quotes.sheet(con, 1, {"name": "asha"})

    def test_the_printed_page(self):
        self.do(action="shop_details", name="Asha Stores", address="Anand", gstin="24ABCDE1234F1Z5", upi="asha@okaxis")
        self.do(action="quote", party="<b>Suresh</b>", lines=LINES)
        html = self.page()
        for x in ("Quotation", "QT/1", "Valid until", "not a bill", "₹5,447.50", "&lt;b&gt;Suresh"):
            self.assertIn(x, html)
        for x in ("Tax invoice", "Original for recipient", "Pay by UPI", "<b>Suresh</b>"):
            self.assertNotIn(x, html)
        self.assertEqual(self.count()[2], 0)

    def test_sentences(self):
        for said in ("quotation for Ramesh: 5 bags rice at 1100", "give Ramesh a quote for 5 bags rice at 1100", "ramesh ko 5 bori chawal 1100 ka quotation do", "ramesh ke liye quotation banao 5 bori chawal 1100",
                     "ramesh ne 5 bori chokha 1100 nu quotation aapo", "રમેશ માટે કોટેશન: 5 બોરી ચોખા 1100"):
            a, _ = books.understand(said, OWNER)
            a = books.check(a, OWNER)
            x = a["lines"][0]
            self.assertEqual((a["action"], x["item"], x["qty"], x["rate"]), ("quote", "Rice", 5, 1100), said)
            self.assertIn(a["party"], ("Ramesh", "રમેશ"), said)
        self.assertEqual(books.understand("make quotation 3 a sale", OWNER)[0], {"action": "quote_sale", "id": 3})
        self.assertIsNone(books.understand("show quotations", OWNER)[0])
        self.assertEqual(books.understand("sold 5 bags rice to Ramesh at 1100", OWNER)[0]["action"], "sale")


if __name__ == "__main__":
    unittest.main()
