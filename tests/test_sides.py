"""Who gave and who got, by the grammar of the sentence. python3 -m unittest tests.test_sides"""
import os, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pi-server"))
import books  # noqa: E402
import sides  # noqa: E402

SAID = [
    ("પૂજાએ બિલ પેટે રોકડા 27,500 આપી દીધા", "Pooja", "money", "received"),
    ("નોંધ કરો ચેતને માલના પૈસા ૩૫,૫૦૦ બેંકથી મોકલી આપ્યા", "Chetan", "money", "received"),
    ("ચેતનને બિલ પેટે 500 આપ્યા", "Chetan", "money", "paid"),
    ("તુષારના જૂના 4,375 ભર્યા", "Tushar", "money", "paid"),
    ("વસૂલી: જયેશ, 5500 રોકડા", "Jayesh", "money", "received"),
    ("rameshe 850 aapya juna khata na", "Ramesh", "money", "received"),
    ("ramesh ne 850 aapya juna khata na", "Ramesh", "money", "paid"),
    ("farida ke bill ka 17048 bhar diya", "Farida", "money", "paid"),
    ("Kanti gave 26500 gpay for the old balance", "Kanti", "money", "received"),
    ("transferred 611 to mohan gpay", "Mohan", "money", "paid"),
    ("મેં સીતાને 51 કિગ્રા તુવેર દાળ @232.5 આપ્યા", "Sita", "goods", "sale"),
    ("આપણે અનિતાના દુકાનેથી ૧૪૧ લિટર સીંગતેલ ખરીદ્યા", "Anita", "goods", "purchase"),
    ("શાહ ટ્રેડર્સના દુકાને 11.5 કિલો બટાકા પહોંચાડ્યા", "Shah Traders", "goods", "sale"),
    ("suno aaj Patel Brothers ne aaj saman liya, 40 kilo mirchi powder", "Patel Brothers", "goods", "sale"),
    ("purchase sugar 50kg kumar traders 38/kg", "Kumar Traders", "goods", "purchase"),
    ("ali purchased 16 sacks cement from our shop", "Ali", "goods", "sale"),
    ("જિગ્નેશના માણસ સાબુ ૫૬ બોક્સ પાછા આપી ગયો", "Jignesh", "back", "they returned"),
    ("કિરણના ત્યાંથી ઘઉં ૧૨ ગુણી પાછા આવ્યા", "Kiran", "back", "they returned"),
    ("ઇમરાન તરફથી આવેલા 171 લિટર સીંગતેલ પાછા મોકલ્યા", "Imran", "back", "we returned"),
    ("7.5kgs toor dal was spoiled, returned to Tushar.", "Tushar", "back", "we returned"),
    # nothing settles these: no opinion
    ("મહેશે ફોન કર્યો એટલે ઘઉં 196 બોરી મોકલ્યા", "Mahesh", "goods", None),
    ("ramesh 500", "Ramesh", "money", None),
    ("sold 5 bags rice", "", "goods", "none"),
]


class SidesTest(unittest.TestCase):
    def test_the_words_settle_it(self):
        for text, who, kind, want in SAID:
            with self.subTest(text):
                self.assertEqual(sides.said(text, who, kind), None if want == "none" else want)


class AskTest(unittest.TestCase):
    """The model says the opposite of the words: the words win when they settle it, else the app asks."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        old = os.environ.get("ACCOUNTS_DIR")
        os.environ["ACCOUNTS_DIR"] = self.tmp.name
        self.addCleanup(lambda: os.environ.pop("ACCOUNTS_DIR") if old is None else os.environ.__setitem__("ACCOUNTS_DIR", old))
        self.o = {"name": "o", "admin": True}
        for i in ("Rice", "Soap"):
            books.do({"action": "add_item", "name": i, "unit": "bag", "stock": 900}, self.o)
        for p in ("Pooja", "Gupta Store"):
            books.do({"action": "add_party", "name": p, "kind": "both"}, self.o)

    def read(self, text, **answer):
        return books.understand(text, self.o, call=lambda *a, **k: dict(answer), model="edge-lab-test-lean")

    def test_payment(self):
        text = "પૂજાએ જૂના બિલ પેટે રોકડા 27,500 આપી દીધા"
        a, q = self.read(text, action="payment", party="Pooja", direction="paid", amount=27500)
        self.assertEqual(a and a["direction"], "received", q)
        a, q = self.read(text, action="payment", party="Pooja", direction="received", amount=27500)
        self.assertEqual(a and a["direction"], "received", q)

    def test_quantity_and_price_are_not_swapped(self):
        a, q = self.read("got 100 soap from gupta store yesterday, 18 rs pc", action="purchase", party="Gupta Store", item="Soap", qty=18, rate=100)
        self.assertEqual((a["qty"], a["rate"]), (100, 18), q)

    def test_paying_later_is_not_goods_coming_back(self):
        a, q = self.read("gupta store na tyanthi 20 bori chokha aavya, paisa pachhi aapishu", action="purchase", party="Gupta Store", item="Rice", qty=20, paid="credit")
        self.assertEqual(a and a["action"], "purchase", q)

    def test_two_entries_in_one_sentence_are_asked(self):
        for text in ("pooja ne 145 bori chokha aapya ane gupta store pasethi 306 malya", "પૂજાને 5 ચોખા આપ્યા અને ગુપ્તા સ્ટોર પાસેથી 300 મળ્યા"):
            a, q = self.read(text, action="sale", party="Pooja", item="Rice", qty=5)
            self.assertTrue(a is None and q in books.gujarati.TEXT["one"], (text, a, q))

    def test_names_become_the_shops_own(self):
        books.do({"action": "add_party", "name": "Kiran", "kind": "both"}, self.o)
        books.do({"action": "add_item", "name": "copy", "unit": "dozen", "stock": 90}, self.o)
        a, q = self.read("ખરીદી નોંધો: કિરણભાઈના ટ્રકમાં 4 બોરી ચોખા 2750 ના ભાવે ઉતારી ગયા", action="purchase", party="કિરણ", item="Rice", qty=4, rate=2750)
        self.assertEqual(a and a["party"], "Kiran", q)
        a, q = self.read("વેચાણ છે: પૂજા, 24 dozen નોટબુક, 376.5 રૂપિયાના ભાવે", action="sale", party="Pooja", item="નોટબુક", qty=24, rate=376.5)
        self.assertEqual(a and a["item"], "copy", q)

    def test_a_unit_is_not_an_item(self):
        a, q = self.read("સાબુનો માલ આવ્યો ગુપ્તા સ્ટોર તરફથી, 72 નંગ, પૈસા આપવાના બાકી છે", action="purchase", party="Gupta Store", item="નંગ", qty=72, paid="credit")
        self.assertEqual(a and a["item"], "Soap", q)

    def test_may_i_is_a_question(self):
        a, q = self.read("pooja se 20 kilo chawal le lu kya 50 me?", action="purchase", party="Pooja", item="Rice", qty=20, rate=50)
        self.assertIsNone(a)

    def test_into_our_account_is_received(self):
        self.assertEqual(sides.said("kumar traders e 6500 online nakhya aapna khata ma", "Kumar Traders", "money"), "received")

    def test_the_grammar_corrects_the_model(self):
        """The words settle it, so nobody is asked (the card still shows it before it is saved)."""
        for text, wrong, field, want in (
                ("poojae 500 rokda aapya juna bil na", dict(action="payment", party="Pooja", direction="paid", amount=500), "direction", "received"),
                ("gupta store daal gaye 20 bori chokha 860 ke bhav", dict(action="sale", party="Gupta Store", item="Rice", qty=20, rate=860), "action", "purchase"),
                ("pooja pasethi 16 sabu pachha aavya", dict(action="purchase", party="Pooja", item="Soap", qty=16, back=True), "action", "sale")):
            a, q = self.read(text, **wrong)
            self.assertEqual(a and a.get(field), want, (text, q))

    def test_gujarati_endings_on_a_name_of_two_words(self):
        """ગુપ્તા સ્ટોરમાંથી was taken for a name that the model made up."""
        for text, answer in (("ગુપ્તા સ્ટોરમાંથી 14 બોરી ચોખા ભરાવ્યા 1010 ના ભાવે", dict(action="purchase", qty=14, rate=1010)),
                             ("ગુપ્તા સ્ટોરવાળા 20 બોરી ચોખા નાખી ગયા 860 ના ભાવે", dict(action="purchase", qty=20, rate=860)),
                             ("ગુપ્તા સ્ટોરની ગાડી આવી, 40 બોરી ચોખા ઉતાર્યો 380 ના ભાવે", dict(action="purchase", qty=40, rate=380))):
            a, q = self.read(text, party="Gupta Store", item="Rice", **answer)
            self.assertEqual(a and a["party"], "Gupta Store", (text, q))

    def test_asked_for_is_not_given(self):
        a, q = self.read("pooja 10 bori chawal maang raha hai", action="sale", party="Pooja", item="Rice", qty=10)
        self.assertIsNone(a)

    def test_loaded_or_unloaded_is_asked(self):
        a, q = self.read("gupta store no manas 9 bori chokha bhari gayo 410 na bhave", action="purchase", party="Gupta Store", item="Rice", qty=9, rate=410)
        self.assertTrue(a is None and q, (a, q))

    def test_what_was_due_is_paid_now(self):
        a, q = self.read("pooja ne aapvana baki hata e 2200 aaje chukvi didha", action="payment", party="Pooja", direction="paid", amount=2200)
        self.assertEqual(a and (a["direction"], a["amount"]), ("paid", 2200), q)

    def test_pay_later_is_credit(self):
        a, q = self.read("pooja took 4 soap at 20, will pay later", action="sale", party="Pooja", item="Soap", qty=4, rate=20)
        self.assertEqual(a and a.get("paid"), "credit", q)

    def test_the_kind_of_expense_that_was_said(self):
        a, q = self.read("kal bike theek karwayi, 1250 lage usme", action="expense", category="packing", amount=1250)
        self.assertEqual(a and a["category"], "repairs", q)

    def test_a_verb_is_no_person(self):
        a, q = self.read("લખી લો: 3 જૂનએ આપણે પૂજાને 34500 મોકલી આપ્યા", action="payment", party="આપ્યા", direction="paid", amount=34500)
        self.assertEqual(a and a["party"], "Pooja", q)

    def test_rs_at_the_end(self):
        self.assertEqual(books.quick("sold 5 rice to Pooja at 1200 rs", ["Rice"], ["Pooja"])["rate"], 1200)


if __name__ == "__main__":
    unittest.main()
