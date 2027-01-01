"""Books (pi-server/books.py): roles, entries, stock, balances, reports, columns, users. No Ollama needed."""
import datetime, os, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pi-server"))
import accounts  # noqa: E402
import books  # noqa: E402

TODAY = datetime.date.today().isoformat()


class BooksTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"ACCOUNTS_DIR": self.tmp.name})
        self.env.start()
        self.signup = mock.patch.object(accounts, "SIGNUP", False)
        self.signup.start()
        books._ready.clear()
        self.owner = accounts.signup("owner", "owner-pass-123")      # first account: superadmin
        self.assertTrue(self.owner["admin"])

    def tearDown(self):
        self.signup.stop()
        self.env.stop()
        self.tmp.cleanup()

    def do(self, user=None, **a):
        return books.do(a, user or self.owner)

    def staff(self, role, name="ravi"):
        login = books.do({"action": "invite_user", "username": name, "role": role}, self.owner)["login"]
        accounts.change_password(name, login["password"], "good-pass-123")
        return {"name": name}

    # ── entries, stock, money ──
    def test_purchase_sale_stock_and_balance(self):
        self.do(action="purchase", party="Kumar Traders", item="Rice", qty=10, rate=1000, gst=5, paid="credit")
        out = self.do(action="sale", party="Ramesh", item="rice", qty=4, rate=1200, paid="credit")
        self.assertIn("₹5,040", out["text"])                               # 4 × 1200 + the item's 5% GST
        self.assertIn("Rice stock now 6", out["text"])
        self.do(action="payment", party="Ramesh", direction="received", amount=3000)
        bal = books.report({"kind": "balances", "from": TODAY, "to": TODAY})
        self.assertIn("Ramesh owes you ₹2,040", bal)
        self.assertIn("You owe Kumar Traders ₹10,500", bal)            # 10 × 1000 + 5% GST

    def test_card_computes_numbers_and_warns(self):
        a = books.check({"action": "sale", "party": "Sita", "item": "Atta", "qty": "2", "rate": "1,250", "gst": 5}, self.owner)
        card = "\n".join(books.card(a))
        self.assertIn("₹2,500", card)
        self.assertIn("GST 5% = ₹125", card)
        self.assertIn("Total ₹2,625", card)
        self.assertIn("new item", card)

    def test_cancel_is_a_reverse_entry(self):
        self.do(action="purchase", party="K", item="Sugar", qty=10, rate=50)
        sale = self.do(action="sale", party="R", item="Sugar", qty=3, rate=60)
        out = books.do({"action": "cancel", "table": "sales", "id": sale["id"]}, self.owner)
        self.assertIn("Cancelled", out["text"])
        self.assertIn("10 pcs", books.stock_text("Sugar"))                 # stock back to 10
        with self.assertRaises(ValueError):
            books.do({"action": "cancel", "table": "sales", "id": sale["id"]}, self.owner)
        self.assertIn("cancels #", books.report({"kind": "daybook", "from": TODAY, "to": TODAY}))

    def test_profit_and_gst(self):
        self.do(action="purchase", party="K", item="Oil", qty=10, rate=100, gst=18)
        self.do(action="sale", party="R", item="Oil", qty=5, rate=150, gst=18)
        self.do(action="expense", category="rent", amount=100)
        p = books.report({"kind": "profit", "from": TODAY, "to": TODAY})
        self.assertIn("Sales (without GST) | ₹750", p)
        self.assertIn("Cost of goods sold | ₹500", p)
        self.assertIn("**Net profit** | **₹150**", p)
        g = books.report({"kind": "gst", "from": TODAY, "to": TODAY})
        self.assertIn("Collected on sales |  |  |  | ₹135", g)
        self.assertIn("Paid on purchases |  |  |  | ₹180", g)
        self.assertIn("**Credit carried forward** |  |  |  | **₹45**", g)

    def test_bad_input_is_a_plain_message(self):
        for a in [{"action": "sale", "party": "R", "item": "x", "qty": "abc", "rate": 1},
                  {"action": "sale", "party": "", "item": "x", "qty": 1, "rate": 1},
                  {"action": "payment", "party": "R", "amount": 5},              # received or paid?
                  {"action": "drop_table"}]:
            with self.assertRaises(ValueError):
                books.check(a, self.owner)

    # ── roles, permissions, users ──
    def test_roles_and_permissions(self):
        ravi = self.staff("sales staff")                               # sign-up is closed: the owner makes the account
        self.assertEqual(books.role_of("ravi"), "sales staff")
        self.do(action="sale", user=ravi, party="R", item="Tea", qty=1, rate=10)
        with self.assertRaises(PermissionError):
            books.check({"action": "report", "kind": "profit"}, ravi)
        with self.assertRaises(PermissionError):
            books.check({"action": "add_column", "table": "items", "column": "notes"}, ravi)
        books.do({"action": "grant", "role": "sales staff", "perms": ["reports.view"]}, self.owner)
        books.check({"action": "report", "kind": "profit"}, ravi)          # now allowed
        books.do({"action": "set_role", "username": "ravi", "role": ""}, self.owner)
        self.assertEqual(books.perms_of(ravi), set())

    def test_temporary_password_rules(self):
        pw = self.do(action="invite_user", username="sita", role="accountant")["login"]["password"]
        with self.assertRaises(ValueError):
            accounts.signup("mohan", "mohan-pass-123")                      # sign-up closed: only the owner makes accounts
        self.assertTrue(accounts.login("sita", pw)["temp"])
        for bad in (pw, "short"):
            with self.assertRaises(ValueError):
                accounts.change_password("sita", pw, bad)
        accounts.change_password("sita", pw, "sita-pass-123")
        self.assertIsNone(accounts.login("sita", pw))
        self.assertNotIn("temp", accounts.login("sita", "sita-pass-123"))
        for a in ({"action": "invite_user", "username": "sita", "role": "accountant"}, {"action": "reset_password", "username": "owner"},
                  {"action": "reset_password", "username": "nobody"}):
            with self.assertRaises(ValueError):
                books.do(a, self.owner)
        new = self.do(action="reset_password", username="sita")["login"]["password"]
        self.assertIsNone(accounts.login("sita", "sita-pass-123"))
        self.assertEqual(books.role_of("sita"), "accountant")
        with mock.patch.object(accounts.time, "time", lambda t=accounts.time.time: t() + 8 * 86400), self.assertRaises(PermissionError):
            accounts.login("sita", new)                                     # a week later it is dead
        with books.db() as con:
            self.assertNotIn(new, str([tuple(r) for r in con.execute("SELECT * FROM audit")]))
        with self.assertRaises(PermissionError):
            books.do({"action": "reset_password", "username": "sita"}, {"name": "sita"})

    def test_create_role(self):
        books.do({"action": "create_role", "role": "Cashier", "perms": ["payment.add", "payment.view"]}, self.owner)
        self.assertIn("cashier", books.state(self.owner)["roles"])
        with self.assertRaises(ValueError):
            books.check({"action": "create_role", "role": "cashier", "perms": ["payment.add"]}, self.owner)
        with self.assertRaises(ValueError):
            books.check({"action": "create_role", "role": "x", "perms": ["admin"]}, self.owner)

    # ── columns made by chat ──
    def test_custom_column_and_field(self):
        books.do({"action": "add_column", "table": "items", "column": "notes", "type": "text"}, self.owner)
        item = self.do(action="add_item", name="Dal", unit="kg", extra={"notes": "from Indore", "evil": "x"})
        books.do({"action": "set_field", "table": "items", "id": item["id"], "column": "notes", "value": "fresh"}, self.owner)
        with books.db() as con:
            self.assertEqual(con.execute("SELECT c_notes FROM items WHERE id = ?", (item["id"],)).fetchone()[0], "fresh")
        for col in ['x"; DROP TABLE items; --', "1abc", "", "a" * 40]:
            with self.assertRaises(ValueError):
                books.check({"action": "add_column", "table": "items", "column": col}, self.owner)
        with self.assertRaises(ValueError):
            books.check({"action": "add_column", "table": "users", "column": "x"}, self.owner)
        with self.assertRaises(ValueError):
            books.do({"action": "set_field", "table": "items", "id": item["id"], "column": "stock", "value": "999"}, self.owner)

    # ── understanding sentences ──
    def test_quick_rules(self):
        q = lambda s: books.quick(s, ["Rice"], ["Ramesh"])  # noqa: E731
        self.assertEqual(q("sold 5 bags rice to ramesh at 1200 cash"),
                         {"action": "sale", "party": "Ramesh", "item": "Rice", "qty": 5.0, "rate": 1200.0, "paid": "cash",
                          "unit": "bag"})
        a = q("bought 10 bags sugar from kumar traders @ 1,850 5% gst udhaar")
        self.assertEqual((a["action"], a["party"], a["qty"], a["rate"], a["gst"], a["paid"]),
                         ("purchase", "Kumar Traders", 10.0, 1850.0, 5.0, "credit"))
        self.assertEqual(q("stock"), {"action": "stock"})
        self.assertEqual(q("stock of rice"), {"action": "stock", "item": "Rice"})
        self.assertEqual(q("who owes me")["kind"], "balances")
        self.assertEqual(q("profit this month")["kind"], "profit")
        self.assertIsNone(q("ramesh 500"))                                   # the model asks back

    def test_quick_cash_report(self):
        self.assertEqual(books.quick("cash today", [], [], [])["kind"], "today")
        self.assertIsNone(books.quick("sold rice to sita, cash", [], [], []))

    def test_quick_periods(self):
        class Day(datetime.date):
            @classmethod
            def today(cls):
                return cls(2027, 2, 10)                                  # a Wednesday, before April
        with mock.patch.object(books.datetime, "date", Day):
            for said, span in (("profit last month", ("2027-01-01", "2027-01-31")), ("sales yesterday", ("2027-02-09",) * 2),
                               ("profit this week", ("2027-02-08", "2027-02-10")), ("sales this year", ("2026-04-01", "2027-02-10")),
                               ("gst last year", ("2025-04-01", "2026-03-31")), ("profit", ("2027-02-10",) * 2)):
                a = books.quick(said)
                self.assertEqual((a["from"], a["to"]), span, said)
            self.assertIsNone(books.quick("profit in november"))         # unknown period: never today's numbers
            self.assertEqual(books.quick("report yesterday")["kind"], "daybook")

    def test_quick_cancel_gst_and_two_numbers(self):
        self.assertEqual(books.quick("cancel sale #3"), {"action": "cancel", "table": "sales", "id": 3})
        a = books.quick("sita ko 2 bori rice becha 1300 ke rate se 5% gst udhaar")
        self.assertEqual((a["gst"], a["rate"], a["paid"]), (5, 1300, "credit"))
        self.assertIsNone(books.quick("paid rent for 2 months 16000"))   # not an expense of 2 rupees

    def test_bad_numbers_never_reach_the_books(self):
        self.do(action="add_item", name="Rice")
        with self.assertRaises(ValueError):
            self.do(action="sale", party="Sita", item="Rice", qty="nan", rate=10)
        for value in ("abc", "-5", "101", "nan"):
            with self.assertRaises(ValueError):
                self.do(action="set_field", table="items", id=1, column="gst", value=value)
        self.do(action="set_field", table="items", id=1, column="gst", value="5")
        self.assertIn("₹10.5", self.do(action="sale", party="Sita", item="Rice", qty=1, rate=10)["text"])

    def test_state_shows_only_what_the_role_needs(self):
        self.do(action="purchase", party="Kumar", item="Rice", qty=1, rate=900)
        self.do(action="create_role", role="clerk", perms=["expense.add"])
        self.staff("clerk")
        st = books.state({"name": "ravi"})
        self.assertNotIn("items", st)
        self.assertNotIn("parties", st)
        self.assertNotIn("buy_price", books.state(self.owner)["items"][0])

    def test_views_follow_permissions(self):
        self.do(action="purchase", party="Kumar", item="Rice", qty=10, rate=900, paid="credit")
        self.do(action="sale", party="Sita", item="Rice", qty=2, rate=1000, paid="credit")
        self.do(action="sale", party="Sita", item="Rice", qty=1, rate=1000)
        self.do(action="payment", party="Sita", direction="received", amount=500)
        home = books.view("home", self.owner)
        self.assertEqual(home["stats"], {"get": 1500, "give": 9000, "sales": 3000, "cash_in": 1500, "cash_out": 0, "cash": 1500, "bank": 0})
        self.assertEqual(len(home["entries"]), 4)
        self.do(action="cancel", table="sales", id=2)
        marks = {(e["table"], e["id"]): (e["status"], e["can_cancel"]) for e in books.view("entries", self.owner)["entries"]}
        self.assertEqual((marks["sales", 2], marks["sales", 3]), (("cancelled", False), ("reverse", False)))
        self.staff("sales staff")
        ravi = {"name": "ravi"}
        self.assertNotIn("stats", books.view("home", ravi))
        self.assertEqual({e["table"] for e in books.view("entries", ravi)["entries"]}, {"sales"})
        self.assertFalse(any(e["can_cancel"] for e in books.view("entries", ravi)["entries"]))
        self.assertNotIn("value", books.view("stock", ravi)["stock"][0])         # stock yes, what it cost no
        self.assertNotIn("worth", books.do({"action": "stock"}, ravi)["text"])
        self.assertNotIn("balance", books.view("people", ravi)["people"][0])
        self.do(action="add_column", table="sales", column="batch no")
        a = books.check({"action": "sale", "party": "Sita", "item": "Rice", "qty": 1, "rate": 1, "extra": {"batch_no": "B7"}}, self.owner)
        self.assertEqual(books.card(a)[-1], "Batch no: B7")
        books.do(a, self.owner)
        self.assertEqual(books.view("home", self.owner)["entries"][0]["note"], "batch no: B7")
        self.assertEqual(books.money(-5250), "-₹5,250")
        self.assertEqual(books.view("home", {"name": "nobody"}), {"view": "home", "entries": []})
        self.assertGreater(books.view("version", self.owner)["version"], 5)

    def test_quick_money_and_hinglish(self):
        q = lambda s: books.quick(s, ["Chawal"], ["Ramesh", "Sita", "Kumar Traders"])  # noqa: E731
        self.assertEqual(q("ramesh se 2000 aaye"), {"action": "payment", "party": "Ramesh", "direction": "received",
                                                    "amount": 2000.0, "mode": "cash"})
        self.assertEqual(q("Ramesh paid 2,000 upi")["direction"], "received")
        self.assertEqual(q("Ramesh paid 2,000 upi")["mode"], "bank")
        self.assertEqual(q("paid 5000 to kumar traders")["party"], "Kumar Traders")
        self.assertEqual(q("kumar traders ko 5000 diye online")["direction"], "paid")
        e = q("bijli ka bill 1340 bhara online")
        self.assertEqual((e["action"], e["category"], e["amount"], e["mode"]), ("expense", "electricity", 1340.0, "bank"))
        a = q("kal sita ko 3 bori chawal becha 1100 ke rate se udhaar")
        self.assertEqual((a["action"], a["party"], a["item"], a["qty"], a["rate"], a["paid"], a["unit"]),
                         ("sale", "Sita", "Chawal", 3.0, 1100.0, "credit", "bag"))
        self.assertEqual(a["date"], (datetime.date.today() - datetime.timedelta(days=1)).isoformat())
        self.assertEqual(q("kumar traders se 10 bag cheeni li 1850 rate")["action"], "purchase")

    def test_quick_admin_rules(self):
        q = lambda s: books.quick(s)  # noqa: E731
        self.assertEqual(q("add a notes column to items"), {"action": "add_column", "table": "items", "column": "notes", "type": "text"})
        self.assertEqual(q("add batch no field to stock as number")["column"], "batch_no")
        self.assertEqual(q("add user ravi as accountant"), {"action": "invite_user", "username": "ravi", "role": "accountant"})
        for said in ('create new accountant user name it "alpha1" and give me id and password', "create new accountant user alpha1",
                     "add an accountant account called alpha1", "add user alpha1 as accountant and give me the password"):
            self.assertEqual(q(said), {"action": "invite_user", "username": "alpha1", "role": "accountant"}, said)
        for said in ("sold 5 bags rice to Ramesh at 1200 cash", "what does an accountant do?", "create a user manual for my app"):
            self.assertNotIn((q(said) or {}).get("action"), ("invite_user", "set_role"), said)
        self.assertEqual(q("make a role cashier that can enter payments and see reports"),
                         {"action": "create_role", "role": "cashier", "perms": ["payment.add", "reports.view"]})
        self.assertEqual(q("let sales staff see reports"), {"action": "grant", "role": "sales staff", "perms": ["reports.view"]})
        self.assertEqual(q("make ravi a store keeper"), {"action": "set_role", "username": "ravi", "role": "store keeper"})

    def test_understand_uses_model_only_when_needed(self):
        calls = []

        def fake(model, system, user, **kw):
            calls.append(user)
            return {"action": "unclear", "question": "Received 500 from Ramesh, or paid?"}
        a, q = books.understand("sold 2 tea to ramesh at 10", self.owner, call=fake)
        self.assertEqual(a["action"], "sale")
        self.assertEqual(calls, [])
        a, q = books.understand("ramesh 500", self.owner, call=fake, model="edge-lab-1.7b")
        self.assertIsNone(a)
        self.assertIn("Ramesh", q)
        self.assertIn("Allowed actions: purchase, sale", calls[0])
        self.assertTrue(calls[0].startswith("Today: "))
        books.understand("ramesh 500", self.owner, call=fake, model="qwen3.5:0.8b")  # not trained for the books: never asked
        self.assertEqual(len(calls), 1)

    def test_no_role_no_access(self):
        guest = self.staff("accountant", "guest")
        books.do({"action": "set_role", "username": "guest", "role": ""}, self.owner)
        a, q = books.understand("stock", guest)
        self.assertIsNone(a)
        self.assertIn("no access", q)



class BigShopTest(unittest.TestCase):
    def test_the_model_sees_the_names_that_were_meant(self):
        items = ["Sugar", "Tea", "Wheat Flour", "Rice", "મીઠું"] + ["Article %d" % i for i in range(300)]
        people = ["Ramesh", "Gupta Store", "Ali", "દિનેશ"] + ["Buyer %d" % i for i in range(300)]
        for said, item, who in (("રમેશે 5 કિલો ખાંડ લીધી", "Sugar", "Ramesh"), ("rameshbhai ne 5 kilo khand aapi", "Sugar", "Ramesh"), ("ગુપ્તા સ્ટોરને 3 બોરી ચોખા આપ્યા", "Rice", "Gupta Store"),
                                ("dinesh ko 2 kilo namak diya", "મીઠું", "દિનેશ"), ("sold 2 tea to Ali", "Tea", "Ali"), ("અલીને 4 ઘઉંનો લોટ આપ્યો", "Wheat Flour", "Ali")):
            i, p = books._for_model(items, said), books._for_model(people, said)
            self.assertIn(item, i, said)
            self.assertIn(who, p, said)
            self.assertLessEqual(max(len(i), len(p)), 10)  # as many as in the training, not more
        self.assertEqual(books._for_model(["B", "A"], "anything"), ["B", "A"])  # a small shop: all of them


class DayTest(unittest.TestCase):
    """The day of an entry is worked out by code, in every language. The model wrote 15 January for 15 March."""
    def setUp(self):
        real = self.real = datetime.date

        class Day(datetime.date):
            now = real(2027, 1, 1)

            @classmethod
            def today(cls):
                return cls.now
        self.day = Day
        p = mock.patch.object(books, "datetime", mock.Mock(wraps=datetime, date=Day))
        p.start()
        self.addCleanup(p.stop)

    def test_days(self):
        for said, day in (("15 માર્ચએ નિલેશભાઈને 23,000 પહોંચાડ્યા", "2026-03-15"), ("ગઈ કાલે અલ્પેશે 36512 આપી દીધા", "2026-12-31"), ("૧૧ જુલાઈએ 320 કાર્ટન", "2026-07-11"),
                          ("5 ogastae anitane 7000 pahonchadya", "2026-08-05"), ("gaikale sureshe 4500 aapya", "2026-12-31"), ("3 tarikhe jay agency ne 58 kigra dungli", "2026-12-03"),
                          ("31 tarikh ko 500 diye", "2026-12-31"), ("1 tarikhe 500 aapya", "2027-01-01"), ("ramesh ko 500 diye kal shaam ko", "2026-12-31"), ("6 mee 297 boks sabu", "2026-05-06"),
                          ("પરમ દિવસે 500 આપ્યા", "2026-12-30"), ("parso 500 diye", "2026-12-30"), ("sold 5 bags on 12 dec", "2026-12-12"), ("2 sep 2025 ko 500 diye", "2025-09-02")):
            self.assertEqual(books._day_meant(said)[0], day, said)
        for said in ("sold 5 marble tiles to Ramesh at 120", "5 sepoy caps", "5 marchu pavdar 40", "5 kilo marchi", "10 aprons", "5 desi ghee", "6 dish", "4 jav", "10 junior pen", "me 5 mangoes kharidya", "ramesh ne 10 no cheque aapyo", "10 decorative lamps at 50", "2 augers", "8 mari biscuit 40", "kalpesh ne 500 aapya", "12 novels at 30"):
            self.assertIsNone(books._day_meant(said)[0], said)
        self.assertIs(books._day_meant("30 feb ko 500 diye")[0], False)

    def test_many_sentences(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "model", "data"))
        import random, talk
        right = missed = 0
        for said, want, _, _, now, _ in talk.generate(random.Random(61), 1500, True):
            if want.get("action") in ("sale", "purchase", "payment", "expense"):
                self.day.now = self.real.fromisoformat(now)
                day = books._day_meant(said)[0] or now
                if day != (want.get("date") or now):
                    self.assertEqual(day, now, said)  # not found is allowed (the app asks), another day is not
                    missed += 1
                else:
                    right += 1
        self.assertGreater(right, 50 * missed)


class WarmUpTest(unittest.TestCase):
    def test_the_model_gets_ready_once(self):
        calls, done = [], books.threading.Event()
        def call(*a, **k):
            calls.append(a)
            done.set()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, ACCOUNTS_DIR=tmp), mock.patch.dict(books._warmed, clear=True):
            who = {"name": "o", "admin": True}
            self.assertFalse(books.warm_up(who, call, "qwen3:1.7b"))  # only our own model reads sentences
            self.assertFalse(books.warm_up({"name": "nobody"}, call, "edge-lab-0.6b-lean"))
            self.assertTrue(books.warm_up(who, call, "edge-lab-0.6b-lean"))
            self.assertTrue(done.wait(5))
            self.assertFalse(books.warm_up(who, call, "edge-lab-0.6b-lean"))  # the cursor comes and goes: once is enough
            real = books.parse_user("sold 1 rice", {"admin"})
            self.assertEqual(len(calls), 1)
            self.assertTrue(books.parse_user("sold 1 rice", books.perms_of(who)).startswith(calls[0][2].rstrip()), real)  # the same beginning: already read


class MiniModelTest(unittest.TestCase):
    ITEMS, PEOPLE = ["Rice", "Sugar", "ખાંડ ઝીણી"], ["Ramesh", "Sita", "કિરણ"]

    def read(self, said, reply):
        seen = []

        def call(model, system, user, **k):
            seen.append((system, user))
            return dict(reply)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, ACCOUNTS_DIR=tmp):
            perms = books.perms_of({"name": "o", "admin": True})
            return books._by_model(said, perms, self.ITEMS, self.PEOPLE, call, "edge-lab-0.6b-mini"), seen

    def test_short_text_and_the_names_of_the_shop(self):
        (a, q), seen = self.read("ગઈકાલે રમેશને 5 બોરી ચોખા 1200 ના ભાવે આપ્યા", {"action": "sale", "party": "ramesh", "item": "Rice", "qty": 5, "rate": 1200})
        system, user = seen[0]
        self.assertEqual(system, books.PARSE_PROMPT_MINI)
        self.assertNotRegex(user, "[\u0a80-\u0aff]")
        self.assertLess(len(user), 120)
        self.assertNotIn("Sita", user)
        self.assertEqual((a["party"], a["item"], a["qty"]), ("Ramesh", "Rice", 5), q)
        self.assertEqual(str(a["date"]), (datetime.date.today() - datetime.timedelta(1)).isoformat())

    def test_a_name_in_gujarati_comes_back_as_written(self):
        said = "કિરણને 400 રોકડા આપ્યા"
        text, shown = books.mini_user(said, self.ITEMS, self.PEOPLE)
        self.assertIn("kiran", text)
        self.assertEqual(books.mini_reply({"action": "payment", "party": "kiran"}, said, shown)["party"], "કિરણ")
        self.assertEqual(books.mini_reply({"action": "payment", "party": "suresh"}, "સુરેશને 400 રોકડા આપ્યા", {})["party"], "સુરેશ")

    def test_a_question_about_today_keeps_the_day(self):
        self.assertIn("Today: ", books.mini_user("aaj ni kharidi janavo", self.ITEMS, self.PEOPLE)[0])

    def test_a_day_nobody_can_read_is_asked(self):
        (a, q), _ = self.read("gai klae ramesh ne 400 rokda aapya", {"action": "payment", "party": "Ramesh", "direction": "paid", "amount": 400, "date": "?"})
        self.assertIsNone(a)
        self.assertIn("day", q)


class WhoPaidTest(unittest.TestCase):
    def test_a_name_and_money_alone_say_nothing(self):
        for said in ("sita 400 rokda", "Ramesh 500 payment done", "sita: Rs 1,200/- gpay", "sita 400 રોકડા"):
            self.assertTrue(books._no_side(said, ["Sita", "Ramesh"]), said)
        for said in ("sita gave 400 cash", "sita ne 400 aapya", "sita ko 400 diye", "paid sita 400", "received 400 sita", "સીતાએ 400 આપ્યા", "sita se 400 aaye"):
            self.assertFalse(books._no_side(said, ["Sita", "Ramesh"]), said)

    def test_the_answer_beats_the_model(self):
        ask = "Did you receive money from Sita, or pay money to them?"
        for answer, side in (("paid", "paid"), ("we paid", "paid"), ("I paid Sita", "paid"), ("paid sita", "paid"), ("received", "received"),
                             ("Sita paid", "received"), ("sita ne diye", "received"), ("they paid me", "received"), ("sita ko diye", "paid")):
            self.assertEqual(books.joined("sita 400 rokda", ask, answer), "sita 400 rokda (%s)" % side, answer)
        self.assertEqual(books.joined("sita 400 rokda", "Did Sita pay you 400, or did you pay Sita?", "Sita paid"), "sita 400 rokda (received)")
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, ACCOUNTS_DIR=tmp):
            wrong = lambda *a, **k: {"action": "payment", "party": "Sita", "direction": "received", "amount": 400, "mode": "cash"}
            got, _ = books.understand("sita 400 rokda (paid)", {"name": "o", "admin": True}, call=wrong, model="edge-lab-0.6b-lean-r3")
            self.assertEqual((got or {}).get("direction"), "paid")
            owed = lambda *a, **k: {"action": "payment", "party": "Hetal", "direction": "owed", "amount": 500, "mode": "bank"}
            got, _ = books.understand("we owed Hetal, cleared 500 gpay", {"name": "o", "admin": True}, call=owed, model="edge-lab-0.6b-lean-r3")
            self.assertEqual((got or {}).get("direction"), "paid")

if __name__ == "__main__":
    unittest.main()
