"""Messages for WhatsApp: right numbers, three languages, nothing shown to those who may not see it."""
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
import whatsapp  # noqa: E402

OWNER = {"name": "owner", "admin": True}


class WhatsApp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"ACCOUNTS_DIR": self.tmp.name})
        self.env.start()
        accounts.signup("owner", "owner-pass-1")
        self.do(action="add_item", name="Rice", unit="bag", sell_price=1200, stock=50, gst=5)
        self.do(action="add_party", name="Ramesh", phone="00000 00000")
        self.do(action="shop_details", name="Asha *Stores*", upi="asha@okaxis")

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def do(self, **a):
        return books.do(a, OWNER)

    def ask(self, **a):
        return books.view("whatsapp", OWNER, a)

    def test_phone_numbers(self):
        for said, want in {"98765 43210": "919876543210", "09876543210": "919876543210", "+91 98765-43210": "919876543210", "919876543210": "919876543210", "+44 7700 900123": "447700900123",
                           "0044 7700 900123": "447700900123", "12345": "", "": "", None: "", "0265 2345678": "", "+91 12345 67890": "", "call me": ""}.items():
            self.assertEqual(whatsapp.number(said), want, said)

    def test_a_bill_in_three_languages(self):
        sold = self.do(action="bill", kind="sale", party="Ramesh", paid="credit", lines=[{"item": "Rice", "qty": 5, "rate": 1200, "disc": 10}, {"item": "Rice", "qty": 1, "rate": 100}])
        m = self.ask(kind="bill", id=sold["bill"])["message"]
        self.assertEqual(set(m["text"]), {"en", "gu", "hi"})
        for lang, text in m["text"].items():
            for x in ("Ramesh", "₹5,775", "Rice", "asha@okaxis", "Asha Stores", "10%", "₹275"):
                self.assertIn(x, text, lang)
        self.assertIn("To be paid: ₹5,775", m["text"]["en"])
        self.assertEqual(m["phone"], "")
        with books.db() as con:
            self.assertIn(f"#whatsapp=bill:{sold['bill']}", invoice.page(books.invoice(con, sold["bill"], OWNER)))
        self.do(action="sale", party="Ramesh", item="Rice", qty=1, rate=100, paid="cash")
        paid = self.ask(kind="bill", id=3)["message"]["text"]["en"]
        self.assertIn("Paid in cash.", paid)
        self.assertNotIn("UPI", paid)

    def test_goods_back_a_quotation_and_a_long_bill(self):
        self.do(action="sale", party="Ramesh", item="Rice", qty=5, rate=100, paid="cash")
        back = self.do(action="sale", party="Ramesh", item="Rice", qty=1, back=True)
        self.assertIn("Given back: ₹105", self.ask(kind="bill", id=back["id"])["message"]["text"]["en"])
        self.do(action="quote", party="Suresh", lines=[{"item": "Rice", "qty": 1, "rate": 100 + n} for n in range(40)])
        text = self.ask(kind="quote", id=1)["message"]["text"]["en"]
        for x in ("Quotation QT/1", "Valid until", "and 15 more"):
            self.assertIn(x, text)
        self.assertNotIn("To be paid", text)

    def test_reminders(self):
        self.assertIn("owes you nothing", self.ask(kind="due", party="Ramesh")["question"])
        self.do(action="sale", party="Ramesh", item="Rice", qty=5, rate=100, paid="credit")
        self.assertIn("₹525 is still to be paid", self.ask(kind="due", party="Ramesh")["message"]["text"]["en"])
        for bad in ({}, {"kind": "bill"}, {"kind": "bill", "id": 99}, {"kind": "bill", "id": True}, {"kind": "due", "party": "Nobody"}):
            self.assertIn("question", self.ask(**bad), bad)

    def test_who_may(self):
        self.do(action="sale", party="Ramesh", item="Rice", qty=5, rate=100, paid="credit")
        with mock.patch.object(books, "perms_of", return_value={"parties.view", "sale.add"}):
            for ask in ({"kind": "bill", "id": 1}, {"kind": "due", "party": "Ramesh"}):
                out = books.view("whatsapp", {"name": "asha"}, ask)
                self.assertNotIn("message", out)
                self.assertIn("permission", out["question"])


if __name__ == "__main__":
    unittest.main()
