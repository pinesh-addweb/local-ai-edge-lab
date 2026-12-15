"""Books: change / delete, roles as the only rule, the main chat, import and export. No Ollama needed."""
import datetime, io, json, os, sys, unittest, zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_books import BooksTest as _Base, accounts, books  # noqa: E402
import books_io, sheets  # noqa: E402

TODAY = datetime.date.today().isoformat()


class Base(unittest.TestCase):
    setUp, tearDown, do, staff = _Base.setUp, _Base.tearDown, _Base.do, _Base.staff

    def person(self, role, name="ravi", perms=None):
        if perms is not None:
            self.do(action="create_role", role=role, perms=perms)
        return self.staff(role, name)

    def shop(self):
        self.do(action="purchase", party="Kumar", item="Rice", qty=10, rate=1000, unit="bag")
        self.do(action="add_item", name="Sugar", sell_price=50, stock=5)
        self.do(action="sale", party="Sita", item="Rice", qty=3, rate=1200, paid="credit")


class ChangeTest(Base):
    def test_edit_is_a_reverse_entry_plus_the_corrected_one(self):
        self.shop()
        a = books.check({"action": "edit", "table": "sales", "id": "last", "qty": 2, "paid": "cash"}, self.owner)
        card = "\n".join(books.card(a))
        self.assertIn("Was: Sita, Rice 3 × ₹1,200 = ₹3,600, credit", card)
        self.assertIn("Now: Sita, Rice 2 × ₹1,200 = ₹2,400, cash", card)
        self.assertEqual(books.do(a, self.owner)["id"], 3)
        self.assertEqual(books.view("stock", self.owner)["stock"][0]["stock"], 8)
        self.assertEqual(books.view("home", self.owner)["stats"]["get"], 0)
        with self.assertRaisesRegex(ValueError, "already cancelled"):
            self.do(action="edit", table="sales", id=1, qty=5)
        with self.assertRaisesRegex(ValueError, "nothing to change"):
            self.do(action="edit", table="sales", id=3, qty=2)
        for bad in ({"qty": "abc"}, {"qty": -1}, {"paid": "gold"}, {"date": "soon"}, {}):
            with self.assertRaises(ValueError):
                self.do(action="edit", table="sales", id=3, **bad)

    def test_items_and_people_change_and_delete(self):
        self.shop()
        self.do(action="edit_item", name="rice", sell_price=1300, new_name="Basmati")
        self.assertIn("Basmati", books.stock_text())
        with self.assertRaisesRegex(ValueError, "already in your items"):
            self.do(action="edit_item", name="Basmati", new_name="sugar")
        with self.assertRaisesRegex(ValueError, "used in 2 entries"):
            self.do(action="delete", table="items", name="Basmati")
        self.do(action="delete", table="items", name="Sugar")
        self.do(action="add_party", name="Gita", phone="98765 43210")
        self.do(action="edit_party", name="gita", new_name="Geeta")
        self.do(action="delete", table="parties", name="Geeta")
        with self.assertRaisesRegex(ValueError, "no customer"):
            self.do(action="delete", table="parties", name="Geeta")
        self.assertIn("Deleted Geeta", books.view("activity", self.owner)["activity"][0]["what"])

    def test_sale_without_rate_uses_the_items_price_or_asks(self):
        self.shop()
        self.assertEqual(books.check({"action": "sale", "party": "Sita", "item": "sugar", "qty": 1}, self.owner)["rate"], 50)
        with self.assertRaisesRegex(ValueError, "At what rate"):
            self.do(action="sale", party="Sita", item="Rice", qty=1)

    def test_quick_change_sentences(self):
        q = lambda s: books.quick(s, ["Rice", "Sugar"], ["Sita", "Kumar Traders"])  # noqa: E731
        for said, want in {
            "change sale 3 qty to 6 and rate to 1,250": {"action": "edit", "table": "sales", "id": 3, "qty": 6, "rate": 1250},
            "change qty of sale #3 to 6": {"action": "edit", "table": "sales", "id": 3, "qty": 6},
            "make last sale credit": {"action": "edit", "table": "sales", "id": "last", "paid": "credit"},
            "update last payment to upi": {"action": "edit", "table": "payments", "id": "last", "mode": "bank"},
            "change customer of sale 2 to sita": {"action": "edit", "table": "sales", "id": 2, "party": "Sita"},
            "delete purchase 2": {"action": "cancel", "table": "purchases", "id": 2},
            "delete the last expense": {"action": "cancel", "table": "expenses", "id": "last"},
            "sale 4 delete karo": {"action": "cancel", "table": "sales", "id": 4},
            "change price of rice to 1300": {"action": "edit_item", "name": "Rice", "sell_price": 1300},
            "set rice buying price to 900": {"action": "edit_item", "name": "Rice", "buy_price": 900},
            "rename rice to Basmati Rice": {"action": "edit_item", "name": "Rice", "new_name": "Basmati Rice"},
            "update phone of sita to 98765 43210": {"action": "edit_party", "name": "Sita", "phone": "98765 43210"},
            "delete customer sita": {"action": "delete", "table": "parties", "name": "Sita"},
            "remove item sugar": {"action": "delete", "table": "items", "name": "Sugar"},
            "add customer Ramesh phone 98765 43210": {"action": "add_party", "name": "Ramesh", "phone": "98765 43210"},
            "open account for McDonald": {"action": "add_party", "name": "McDonald"},
            "add item basmati rice, bag, sell 1200, gst 5%": {"action": "add_item", "name": "Basmati Rice", "unit": "bag", "sell_price": 1200, "gst": 5},
            "export sales to excel": {"action": "export", "table": "sales", "format": "xlsx"},
            "download customers as csv": {"action": "export", "table": "parties", "format": "csv"},
            "remove user ravi": {"action": "set_role", "username": "ravi", "role": ""},
        }.items():
            self.assertEqual(q(said), want, said)
        for unsure in ("delete sale 3 and purchase 4", "change sale 3 to 6", "change sale 3 rate to 2 lakh", "change price of wheat to 5"):
            self.assertIsNone(q(unsure), unsure)


class RolesTest(Base):
    def test_permission_phrases_never_give_more_than_said(self):
        for said, want in {"see payments and expenses": ["expense.view", "payment.view"], "enter payments and see reports": ["payment.add", "reports.view"],
                           "enter sales, purchases": ["purchase.add", "sale.add"], "change sales": ["sale.edit"], "enter and cancel sales": ["sale.add", "sale.edit"],
                           "see stock": ["items.view"], "export": ["data.export"], "see sales and import": ["data.import", "sale.view"]}.items():
            self.assertEqual(books._perms_in(said), want, said)
        self.assertEqual(books.quick("don't let sales staff see reports"), {"action": "revoke", "role": "sales staff", "perms": ["reports.view"]})
        self.assertEqual(books.quick("remove export from accountant"), {"action": "revoke", "role": "accountant", "perms": ["data.export"]})

    def test_only_the_superadmin_has_everything(self):
        self.shop()
        clerk = self.person("clerk", perms=["sale.add"])
        tries = [dict(action="edit", table="sales", id=1, qty=1), dict(action="cancel", table="sales", id=1), dict(action="edit_item", name="Rice", sell_price=1),
                 dict(action="add_party", name="X Y"), dict(action="delete", table="items", name="Sugar"), dict(action="export", table="sales"),
                 dict(action="set_perms", role="clerk", perms=sorted(books.PERMS)), dict(action="grant", role="clerk", perms=["sale.edit"]),
                 dict(action="set_role", username="ravi", role="accountant"), dict(action="invite_user", username="friend", role="clerk"),
                 dict(action="report", kind="profit"), dict(action="stock")]
        for a in tries:
            with self.assertRaises(PermissionError, msg=a):
                books.do(a, clerk)
        self.assertEqual(books.do(dict(action="sale", party="Sita", item="Rice", qty=1, rate=5), clerk)["id"], 2)
        self.assertNotIn("activity", books.view("activity", clerk))
        # the superadmin changes the role: it counts at once, also for someone already logged in
        self.do(action="set_perms", role="clerk", perms=["sale.view", "sale.edit"])
        self.assertTrue(books.do(tries[1], clerk))
        with self.assertRaises(PermissionError):
            books.do(dict(action="sale", party="Sita", item="Rice", qty=1, rate=5), clerk)
        self.do(action="set_role", username="ravi", role="")
        self.assertEqual(books.perms_of(clerk), set())

    def test_accountant_gets_files_only_when_the_owner_says_so(self):
        acc = self.person("accountant")
        self.assertEqual((books.may_export(acc), books_io.importable(acc)), ([], []))
        self.do(**books.quick("let accountant export and import"))
        self.assertEqual(len(books.may_export(acc)), 7)


class ChatTest(Base):
    def say(self, said, earlier=(), user=None, call=None):
        return books.from_chat(said, list(earlier), user or self.owner, call, "edge-lab-1.7b")

    def test_entries_from_the_chat_come_back_as_a_card(self):
        self.shop()
        out = self.say("sold 2 bags rice to Ramesh at 1250 cash")
        self.assertEqual((out["action"]["action"], out["action"]["qty"]), ("sale", 2))
        self.assertIn("Total ₹2,500", out["text"])
        self.assertEqual(len(books.view("entries", self.owner)["entries"]), 2)      # nothing saved yet
        self.assertIn("Cancel sale #1", self.say("delete last sale")["text"])
        self.assertIn("download", self.say("export everything to excel"))
        self.assertIn("Profit", self.say("show my profit this month")["text"])

    def test_normal_questions_stay_with_the_assistant(self):
        self.shop()
        for said in ("what is gst?", "gst", "weather report", "how do I increase my sales?", "what is the capital of France", "write a sales pitch",
                     "make a role play story", "If I sold 5 pens to Ram at 10 each, how much did I get?", "what is profit", "create a user manual for my app",
                     "remove the background from a photo", "stock price of TCS", "hello", "delete a file in linux"):
            self.assertIsNone(self.say(said), said)

    def test_question_and_answer(self):
        self.shop()
        first = self.say("sold 2 rice to Ramesh")
        self.assertIn("At what rate", first["text"])
        chat = [{"role": "user", "content": "sold 2 rice to Ramesh"}, {"role": "assistant", "content": first["text"]}]
        self.assertEqual(self.say("1200", chat)["action"]["rate"], 1200)
        self.assertEqual(self.say("1200 udhaar", chat)["action"]["paid"], "credit")
        self.assertIsNone(self.say("what is the capital of France?", chat))

    def test_model_reads_the_rest_but_may_not_invent_numbers(self):
        self.shop()
        out = self.say("please record the sale of rice with ramesh, 4 bags, 1100 each, he will pay later")["action"]
        self.assertEqual((out["party"], out["item"], out["qty"], out["rate"], out["paid"]), ("Ramesh", "Rice", 4, 1100, "credit"))
        out = self.say("enter expense of 450 for shop cleaning")["action"]
        self.assertEqual((out["category"], out["amount"]), ("shop cleaning", 450))
        said = "please enter 4 bags of rice going to sita, 1100 for every bag, a sale"
        good = {"action": "sale", "party": "Sita", "item": "Rice", "qty": 4, "rate": 1100}
        self.assertEqual(self.say(said, call=lambda *a, **k: good)["action"]["rate"], 1100)
        out = self.say(said, call=lambda *a, **k: dict(good, rate=4400))
        self.assertNotIn("action", out)
        self.assertIn("Nothing was saved", out["text"])
        self.assertNotIn("action", self.say(said, call=lambda *a, **k: dict(good, party="Kumar")))      # nobody said Kumar
        self.assertIn("Nothing was saved", self.say(said, call=lambda *a, **k: None)["text"])

    def test_pasted_login_steps_make_the_user(self):
        steps = ("- Username (the ID): alpha1\n   - Password: any you choose, at least 8 characters\n   - Invite code: the one from step 2\n\n"
                 "alpha1 is then logged in as an accountant and lands on the Books page.")
        a = self.say(steps)["action"]
        self.assertEqual((a["action"], a["username"], a["role"]), ("invite_user", "alpha1", "accountant"))
        books.do(a, self.owner)
        self.assertEqual(self.say(steps)["action"]["action"], "reset_password")
        self.assertEqual(self.say("reset password of alpha1")["action"]["action"], "reset_password")
        self.assertIsNone(self.say("what is a good password policy?"))
        self.assertIsNone(self.say(steps, user={"name": "alpha1"}))

    def test_chat_follows_the_role(self):
        self.shop()
        clerk = self.person("clerk", perms=["sale.add"])
        self.assertIn("action", self.say("sold 2 rice to Ramesh at 1200", user=clerk))
        self.assertIn("don't have permission", self.say("delete last sale", user=clerk)["text"])
        self.assertIn("don't have permission", self.say("add user friend as accountant", user=clerk)["text"])
        self.assertIn("no access", self.say("sold 2 rice to Ramesh at 1200", user={"name": "stranger"})["text"])


class FilesTest(Base):
    def test_export_then_import_into_new_books(self):
        self.shop()
        self.do(action="add_column", table="sales", column="batch no")
        self.do(action="sale", party="=cmd()", item="Rice", qty=1.5, rate=99.5, gst=5, note="ünï ₹", extra={"batch_no": "B7"})
        self.do(action="cancel", table="sales", id=1)
        for fmt in ("csv", "xlsx"):
            name, _, data = books_io.dump("sales", fmt, self.owner)
            rows = sheets.read_table(name, data)
            self.assertEqual((rows[0][:4], len(rows)), (["Date", "Customer", "Item", "Quantity"], 4))
            out = books_io.load("sales", name, data, self.owner)
            self.assertEqual((out["ready"], out["skipped"], out["problems"]), (1, 2, []))    # cancelled pair left out
            self.assertIn("=cmd(), Rice 1.5 × ₹99.50 + 5% GST", out["sample"][0])
        self.assertIn(b"'=cmd()", books_io.dump("sales", "csv", self.owner)[2])           # no formula for Excel to run
        saved = books_io.load("sales", name, data, self.owner, save=True)
        self.assertEqual(saved["saved"], 1)
        last = books.view("home", self.owner)["entries"][0]
        self.assertEqual((last["who"], last["note"]), ("=cmd()", "ünï ₹ · batch no: B7"))
        self.assertTrue(books_io.load("sales", name, data, self.owner)["again"])

    def test_people_files_and_problems(self):
        csv = ("Bill Date;Customer Name;Product;Qty;Price;Payment Mode;Salesman\n15/12/2026;Ramesh;Rice;2;1,200;UPI;x\n"
               "31-02-2026;Ramesh;Rice;2;1200;cash;x\n\n1 Dec 26;Sita;Rice;two;1200;;x\n01.12.26;Sita;Rice;1;;gold;x\n").encode("cp1252")
        out = books_io.load("sales", "x.csv", csv, self.owner)
        self.assertEqual((out["ready"], out["bad"], out["ignored"]), (1, 3, ["Salesman"]))
        self.assertEqual([p["row"] for p in out["problems"]], [3, 5, 6])
        books_io.load("sales", "x.csv", csv, self.owner, save=True)
        e = books.view("home", self.owner)["entries"][0]
        self.assertEqual((e["date"], e["amount"], e["paid"]), ("2026-12-15", 2400, "bank"))
        with self.assertRaisesRegex(ValueError, "Missing: Rate"):
            books_io.load("sales", "x.csv", b"customer,item,qty\na,b,1\n", self.owner)

    def test_items_update_prices_but_not_stock(self):
        self.shop()
        out = books_io.load("items", "i.csv", b"Name,Stock,Selling price,GST %\nrice,999,1500,5\nTea,7,20,\nTea,1,25,\n", self.owner, save=True)
        self.assertEqual((out["new"], out["changed"]), (2, 1))
        stock = {i["name"]: (i["stock"], i["sell_price"]) for i in books.view("stock", self.owner)["stock"]}
        self.assertEqual((stock["Rice"], stock["Tea"]), ((7, 1500), (7, 25)))

    def test_an_import_is_all_or_nothing(self):
        real, n = books_io._put, [0]

        def breaks(*a):
            n[0] += 1
            if n[0] == 2:
                raise RuntimeError("disk full")
            real(*a)
        books_io._put = breaks
        try:
            with self.assertRaises(RuntimeError):
                books_io.load("expenses", "e.csv", b"category,amount\nTea,10\nRent,20\n", self.owner, save=True)
        finally:
            books_io._put = real
        self.assertEqual(books.view("home", self.owner)["entries"], [])

    def test_files_follow_the_role(self):
        self.shop()
        clerk = self.person("clerk", perms=["sale.add", "sale.view", "items.view", "data.export"])
        self.assertEqual(books.may_export(clerk), ["items", "sales"])
        rows = sheets.read_table("x", books_io.dump("all", "xlsx", clerk)[2], "Items (stock)")
        self.assertNotIn("Buying price", rows[0])
        for t in ("purchases", "parties", "nonsense"):
            with self.assertRaises(PermissionError):
                books_io.dump(t, "csv", clerk)
        with self.assertRaises(PermissionError):
            books_io.load("sales", "x.csv", b"a", clerk)
        with zipfile.ZipFile(io.BytesIO(books_io.dump("all", "xlsx", clerk)[2])) as z:
            self.assertEqual(sum(n.startswith("xl/worksheets/") for n in z.namelist()), 2)

    def test_bad_files_are_refused_politely(self):
        bomb = io.BytesIO()
        with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("xl/workbook.xml", b"<a>" + b" " * (sheets.MAX_XML + 10))
        entity = io.BytesIO()
        with zipfile.ZipFile(entity, "w") as z:
            z.writestr("xl/workbook.xml", '<!DOCTYPE a [<!ENTITY b "bb">]><a>&b;</a>')
        for data in (b"", b"PK\x03\x04junk", b"\xd0\xcf\x11\xe0old", b"\x89PNG\x00\x00", bomb.getvalue(), entity.getvalue(), b"x" * (sheets.MAX_FILE + 1)):
            with self.assertRaises(ValueError):
                books_io.load("items", "f", data, self.owner)


del _Base
if __name__ == "__main__":
    unittest.main()
