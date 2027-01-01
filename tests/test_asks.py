"""Questions that cross two things (asks.py), and what the browser test of 1 Jan 2027 found. python3 -m unittest tests.test_asks"""
import datetime, os, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pi-server"))
import books  # noqa: E402

OWNER = {"name": "owner", "admin": True}


class Shop(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        old = os.environ.get("ACCOUNTS_DIR")
        os.environ["ACCOUNTS_DIR"] = self.tmp.name
        self.addCleanup(lambda: os.environ.update(ACCOUNTS_DIR=old) if old else os.environ.pop("ACCOUNTS_DIR", None))
        do = lambda **a: books.do(a, OWNER)  # noqa: E731
        for name, unit, buy, sell in (("Rice", "bag", 1000, 1200), ("Tea", "kg", 320, 400), ("Soap", "box", 420, 520)):
            do(action="add_item", name=name, unit=unit, buy_price=buy, sell_price=sell)
        for p in ("Ramesh", "Gita", "Kumar Traders"):
            do(action="add_party", name=p)
        now = datetime.date.today()
        self.old = (now.replace(day=1) - datetime.timedelta(days=1)).isoformat()  # a day of last month
        do(action="purchase", party="Kumar Traders", item="Rice", qty=40, rate=1000, paid="credit", date=self.old)
        do(action="purchase", party="Kumar Traders", item="Tea", qty=10, rate=320, paid="cash")
        do(action="sale", party="Ramesh", item="Rice", qty=7, rate=1200, paid="credit", date=self.old)
        do(action="sale", party="Gita", item="Rice", qty=2, rate=1200, paid="cash", date=self.old)
        do(action="sale", party="Gita", item="Tea", qty=3, rate=400, paid="credit")
        do(action="payment", party="Ramesh", direction="received", amount=900, mode="cash", date=self.old)
        do(action="expense", category="Rent", amount=8000, mode="bank", date=self.old)
        do(action="expense", category="Electricity", amount=1340, mode="cash")

    def say(self, text, reply=None):
        """(action, question), the model answering `reply` when it is asked."""
        return books.understand(text, OWNER, call=(lambda *a, **k: dict(reply)) if reply else None, model="edge-lab-x-mini" if reply else None)

    def answer(self, text):
        a, question = self.say(text)
        self.assertIsNotNone(a, (text, question))
        return books.do(a, OWNER)["text"].replace("**", "")


class CrossQuestionTest(Shop):
    def test_the_answer_is_about_what_was_asked(self):
        for text, want, never in (
                ("how much did I sell to Gita last month", "₹2,400", "9,600"), ("gita ne kitna kharida pichle mahine", "₹2,400", "9,600"),
                ("ગીતાએ ગયા મહિને કેટલું લીધું", "₹2,400", "9,600"), ("gita ne ketlo maal vechyo", "₹3,600", "8,400"),
                ("sales of Tea this month", "₹1,200, 3 kg", "Rice"), ("how much rice did I buy from Kumar Traders last month", "₹40,000, 40 bag", "Tea"),
                ("kumar traders se kitna chawal kharida", "₹40,000, 40 bag", "Tea"), ("કુમાર ટ્રેડર્સ પાસેથી કેટલા ચોખા લીધા", "₹40,000, 40 bag", "Tea"),
                ("rent last month", "₹8,000", "1,340"), ("rent kitna diya pichle mahine", "₹8,000", "1,340"), ("light bill ketlu bharyu", "₹1,340", "8,000"),
                ("how much did Ramesh pay last month", "Received: ₹900", "8,000"), ("who bought the most rice", "Ramesh: 7 bag", "Kumar"),
                ("top 1 customers", "Ramesh: ₹8,400", "Gita"), ("top suppliers", "Kumar Traders: ₹43,200", "Gita"), ("which item sells most", "Rice: 9 bag", "Gita"),
                ("sabse zyada kya bika", "Rice: 9 bag", "Gita"), ("compare sales of this month and last month", "The first is ₹9,600 less", "Kumar"),
                ("what did ramesh buy", "Ramesh owes you ₹7,500", "Gita")):
            with self.subTest(text):
                got = self.answer(text)
                self.assertIn(want, got)
                self.assertNotIn(never, got)

    def test_what_it_cannot_answer_it_says(self):
        for text in ("how much did I sell to Suresh", "sales to Suresh this month", "sales since diwali", "sales to Ramesh and Gita", "profit on rice"):
            with self.subTest(text):
                a, question = self.say(text)
                self.assertIsNone(a, a)
                self.assertTrue(question)

    def test_the_model_never_picks_the_days_or_forgets_the_person(self):
        made_up = {"action": "report", "kind": "sales", "from": "2025-09-01", "to": "2025-09-30"}
        a, _ = self.say("dhandho kevo chale chhe", made_up)
        self.assertNotIn("2025", str(a))
        a, question = self.say("tell me something nice on Gita and her shopping", made_up)
        self.assertIsNone(a, a)
        self.assertIn("Gita", question)

    def test_an_entry_is_no_question(self):
        for text, kind in (("sold 2 bags rice to Gita at 1200", "sale"), ("Ramesh paid 500", "payment"), ("rent paid 8000", "expense")):
            self.assertEqual((self.say(text)[0] or {}).get("action"), kind, text)

    def test_main_chat_leaves_other_talk_alone(self):
        for text in ("who sells the best laptops", "what is the top selling phone", "who sells the best rice"):
            self.assertIsNone(books.from_chat(text, [], OWNER), text)
        self.assertIn("₹3,600", books.from_chat("how much did I sell to Gita", [], OWNER)["text"])

    def test_every_answer_adds_up(self):
        """Sales per person and per item come to the same total as the plain report."""
        a = {"action": "report", "kind": "sales", "from": self.old, "to": books.today()}
        for extra in ({}, {"by": "party"}, {"top": 1}):
            self.assertIn("₹12,000", books.do(dict(a, **extra), OWNER)["text"])


class FoundInTheBrowserTest(Shop):
    def test_half_numbers(self):
        for text, qty in (("ramesh ne dedh kilo chai 400 me li", 1.5), ("gita ko saadhe teen kilo chai 400 me becha", 3.5), ("gita ko aadha kilo chai 400 me becha", .5),
                          ("ramesh ne paune do kilo chai 400 me li", 1.75)):
            a, question = self.say(text)
            self.assertEqual((a or {}).get("qty"), qty, (text, question))
        for text, amount in (("ramesh ko dedh hazaar diye", 1500), ("ramesh ko dedh sau diye", 150)):
            self.assertEqual((self.say(text)[0] or {}).get("amount"), amount, text)

    def test_one_number_is_not_both_quantity_and_rate(self):
        a, question = self.say("ramesh ne thodi si chai 400 me li", {"action": "sale", "party": "Ramesh", "item": "Tea", "qty": 400, "rate": 400, "paid": "cash"})
        self.assertIsNone(a, a)
        self.assertIn("one number", question)

    def test_baki_is_credit(self):
        a, _ = self.say("Gita ne 3 dabba sabu aapya 520 ma baki", {"action": "sale", "party": "Gita", "item": "Soap", "qty": 3, "rate": 520, "paid": "cash"})
        self.assertEqual(a["paid"], "credit")

    def test_change_the_last_payment_to_an_amount(self):
        a, _ = self.say("change last payment to 4000")
        self.assertEqual((a["table"], a["id"], a["amount"]), ("payments", "last", 4000))

    def test_an_odd_price_is_pointed_out(self):
        for rate, warned in ((12, True), (12000, True), (1150, False), (700, False)):
            a, _ = self.say(f"sold 2 bags rice to Gita at {rate} cash")
            self.assertEqual("usually ₹1,200" in " ".join(books.card(books.check(a, OWNER), OWNER)), warned, rate)

    def test_spoiled_goods_leave_the_stock(self):
        for text in ("2 bag rice kharab ho gaya", "Rice 2 bag damaged", "2 બોરી ચોખા બગડી ગયા"):
            a, question = self.say(text)
            self.assertEqual(a, {"action": "edit_item", "name": "Rice", "stock": 29}, question)
        self.assertNotEqual((self.say("Gita returned 2 bag rice, damaged")[0] or {}).get("action"), "edit_item")

    def test_what_the_model_got_wrong_on_new_sentences(self):
        """A first look at 180 unseen sentences on 1 Jan 2027: these readings of the model were wrong, the words settle them."""
        for text, reply, want in (
                ("vijay ne hamari dukaaan se 158 kilo moong 34 ke bhav uthaya", {"action": "purchase", "party": "Vijay", "item": "Moong", "qty": 158, "rate": 34}, {"action": "sale", "party": "Vijay"}),
                ("gaikale me rekha ne 3010 na bhave 27 nang led bulb aaypa", {"action": "purchase", "party": "Rekha", "item": "LED Bulb", "qty": 27, "rate": 3010}, {"action": "sale", "party": "Rekha"}),
                ("mistri ka 93706 bhara", {"action": "transfer", "src": "cash", "dst": "bank", "amount": 93706}, {"action": "expense", "category": "repairs", "amount": 93706}),
                ("ghar ke liye 553 galle se liye", {"action": "transfer", "src": "cash", "dst": "bank", "amount": 553}, {"action": "transfer", "src": "cash", "dst": "owner"}),
                ("meenane 434 no chek lakhi aapyo", {"action": "payment", "party": "me", "direction": "paid", "amount": 434}, {"action": "payment", "party": "Meena", "direction": "paid"}),
                ("pement nambar 176 kadhi nakho", {"action": "delete", "table": "payments", "id": 176}, {"action": "cancel", "table": "payments", "id": 176}),
                ("તુષારના માણસ 354 મરચું પાવડર પાછા આપી ગયો", {"action": "purchase", "party": "Tushar", "item": "પાવડર", "qty": 354, "back": True}, {"action": "sale", "item": "મરચું પાવડર"}),
                ("મીનાના ટ્રક આવી, 58 ના ભાવે 54 કિલો રાઈ ઉતારી ગઈ", {"action": "purchase", "party": "મીનાના", "item": "રાઈ", "qty": 54, "rate": 58}, {"action": "purchase", "party": "મીના"})):
            with self.subTest(text):
                a, question = self.say(text, reply)
                self.assertEqual({k: (a or {}).get(k) for k in want}, want, question)

    def test_goods_are_no_person_and_no_money(self):
        a, question = self.say("Kumar Traders પાસેથી મંગાવેલો માલ આવ્યો: વાયર 25 rolls", {"action": "purchase", "party": "વાયર", "item": "wire", "qty": 25})
        self.assertNotEqual((a or {}).get("party"), "વાયર", question)
        a, question = self.say("aaje royal hotele aapne tya mag 150 chekthi utarya", {"action": "payment", "party": "Royal Hotel", "direction": "paid", "amount": 150, "mode": "bank"})
        self.assertIsNone(a, a)
        a, question = self.say("47 kilo tea came baack from Gita", {"action": "purchase", "party": "Gita", "item": "Tea", "qty": 47})
        self.assertTrue(a is None or a["action"] == "sale" and a["back"], (a, question))

    def test_nothing_moved_between_cash_and_bank(self):
        a, question = self.say("somnath wala 900 thayu", {"action": "transfer", "src": "cash", "dst": "bank", "amount": 900})
        self.assertIsNone(a, a)

    def test_profit_and_files_in_other_words(self):
        for text in ("is mahine kitna kamaya kitna hai?", "kal kitna kamaya", "આ મહિને કેટલી કમાણી થઈ"):
            self.assertEqual((self.say(text)[0] or {}).get("kind"), "profit", text)
        self.assertEqual(self.say("ચૂકવણી ની CSV ફાઇલ આપો!")[0], {"action": "export", "table": "payments", "format": "csv"})

    def test_small_words(self):
        self.assertEqual(self.say("ચાનો ખરચો 150 થ્યો")[0]["category"], "Tea")
        self.assertEqual(self.say("Gita no hisab")[0]["party"], "Gita")
        self.assertIn("English letters", self.say("रमेश को 5 बोरी चावल दिए")[1])


if __name__ == "__main__":
    unittest.main()
