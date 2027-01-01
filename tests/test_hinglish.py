"""Hindi and Gujarati in English letters: who took and who gave. "ramesh ne 5 bag rice liya" was once entered as a purchase.
Run:  python3 -m unittest tests.test_hinglish -v"""
import os, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pi-server"))
import books

ITEMS, PEOPLE = ["Rice", "Sugar", "Tea", "Oil"], ["Ramesh", "Kumar Traders", "Sita", "Mohan Kirana"]
# S sale, P purchase: person item qty rate (0 = not said). IN / OUT money: person amount mode. E expense. ask = no card, a question
SAID = """ramesh ne 5 bag rice liya|S Ramesh Rice 5 0
ramesh ne 5 bag rice liya 1200 me|S Ramesh Rice 5 1200
ramesh ne 1200 ke bhav se 5 bag rice liya|S Ramesh Rice 5 1200
ramesh ne rice 5 bag liye udhar|S Ramesh Rice 5 0
kal ramesh ne 5 bag rice liya|S Ramesh Rice 5 0
aaj ramesh ne 5 bag rice kharida|S Ramesh Rice 5 0
ramesh ne humse 5 bag rice liya|S Ramesh Rice 5 0
ramesh ne mujhse 5 bag rice kharide 1200 me|S Ramesh Rice 5 1200
ramesh ne hamse 5 bag rice kharida|S Ramesh Rice 5 0
5 bag rice ramesh ne liya|S Ramesh Rice 5 0
5 bag rice ramesh ne liya 1200 rate|S Ramesh Rice 5 1200
rice 5 bag ramesh ne kharida cash|S Ramesh Rice 5 0
sita ne 2 kg tea li|S Sita Tea 2 0
sita ne 2 kg tea li upi|S Sita Tea 2 0
sita ne 2 kg sugar kharidi 45 me cash|S Sita Sugar 2 45
mohan kirana ne 10 bag sugar liya 1850 udhaar|S Mohan Sugar 10 1850
mohan kirana ne 10 bag sugar le liya|S Mohan Sugar 10 0
ramesh ne 5 bag rice le gaya|S Ramesh Rice 5 0
ramesh 5 bag rice le gaya|S Ramesh Rice 5 0
ramesh 5 bag rice le gaya 1200 udhar|S Ramesh Rice 5 1200
sita 2 kg tea le gayi|S Sita Tea 2 0
ramesh bought 5 bag rice|S Ramesh Rice 5 0
ramesh took 5 bags rice at 1200|S Ramesh Rice 5 1200
5 bags rice bought by ramesh|S Ramesh Rice 5 0
5 bags rice taken by ramesh at 1200|S Ramesh Rice 5 1200
5 bags rice sold by ramesh|ask
yesterday ramesh bought 5 bag rice|S Ramesh Rice 5 0
ramesh ne 5 bag rice becha|ask
ramesh ne 5 bag rice bechi 1200|ask
kumar traders ne 5 bag rice diya|P Kumar Rice 5 0
kumar traders ne 5 bag rice diye 1000|P Kumar Rice 5 1000
kumar traders ne 5 bag rice bheja|P Kumar Rice 5 0
kumar traders ne hume 5 bag rice diya|P Kumar Rice 5 0
ramesh ko 5 bag rice diya|S Ramesh Rice 5 0
ramesh ko 5 bag rice diye 1200 me|S Ramesh Rice 5 1200
ramesh ko 5 bag rice becha 1200|S Ramesh Rice 5 1200
maine ramesh ko 5 bag rice becha|S Ramesh Rice 5 0
humne ramesh ko 5 bag rice diya udhar|S Ramesh Rice 5 0
maine ramesh se 5 bag rice liya|P Ramesh Rice 5 0
kumar traders se 5 bag rice liya|P Kumar Rice 5 0
kumar traders se 5 bag rice kharida 1000|P Kumar Rice 5 1000
5 bag rice kumar traders se liya 1000 cash|P Kumar Rice 5 1000
humne kumar traders se 10 bag sugar liya|P Kumar Sugar 10 0
kumar traders pase thi 5 bag rice lidha|P Kumar Rice 5 0
kumar traders pasethi 5 bag rice lidhi 1000|P Kumar Rice 5 1000
kumar traders pase 5 bag rice kharidya|ask
ramesh ne 5 bag rice aapya|S Ramesh Rice 5 0
ramesh ne 5 bag rice vechya 1200|S Ramesh Rice 5 1200
ramesh ne 5 bag rice vechi|S Ramesh Rice 5 0
ramesh ne 5 bori chokha vechya 1200|S Ramesh Rice 5 1200
rameshe 5 bag rice lidha|S Ramesh Rice 5 0
rameshe 5 bag rice kharidya 1200|S Ramesh Rice 5 1200
ramesh 5 bag rice lai gayo|S Ramesh Rice 5 0
ramesh 5 bag rice lai gaya 1200|S Ramesh Rice 5 1200
kumar traders e 5 bag rice aapya|P Kumar Rice 5 0
sita e 2 kg tea lidhi|S Sita Tea 2 0
sita ne 2 kg tea aapi|S Sita Tea 2 0
ramesh ne 5 bag rice udhar aapya|S Ramesh Rice 5 0
ramesh ne 2000 diye|IN Ramesh 2000 cash
ramesh paid 5k|IN Ramesh 5000 cash
ramesh ne 2.5k diye|IN Ramesh 2500 cash
sold 5 bag rice to ramesh tomorrow|ask
sold 5 bag rcie to ramesh at 1200|ask
sold 5 bag rice to ramehs at 1200|ask
sold -5 bag rice to ramesh at 1200|ask
sold 5 bag rice to rakesh at 1200|S Rakesh Rice 5 1200
ramesh ne 2000 online diye|IN Ramesh 2000 bank
ramesh ne cash 2000 diye|IN Ramesh 2000 cash
ramesh ne mujhe 2000 diye|IN Ramesh 2000 cash
ramesh ne humko 2000 diya upi|IN Ramesh 2000 bank
kal ramesh ne 2000 diye|IN Ramesh 2000 cash
ramesh ko 2000 diye|OUT Ramesh 2000 cash
maine ramesh ko 2000 diye|OUT Ramesh 2000 cash
kumar traders ko 5000 online diye|OUT Kumar 5000 bank
ramesh se 2000 liye|IN Ramesh 2000 cash
ramesh se 2000 mile|IN Ramesh 2000 cash
ramesh se 2000 upi aaye|IN Ramesh 2000 bank
ramesh ne 2000 liye|OUT Ramesh 2000 cash
ramesh ne 2000 aapya|OUT Ramesh 2000 cash
ramesh ne 2000 chukvya|OUT Ramesh 2000 cash
rameshe 2000 aapya|IN Ramesh 2000 cash
rameshe 2000 aapya online|IN Ramesh 2000 bank
ramesh pasethi 2000 malya|IN Ramesh 2000 cash
ramesh pase thi 2000 lidha|IN Ramesh 2000 cash
ramesh na 2000 aavya|IN Ramesh 2000 cash
ramesh ke 2000 aaye|IN Ramesh 2000 cash
2000 ramesh ne diye|IN Ramesh 2000 cash
2000 ramesh ko diye|OUT Ramesh 2000 cash
ramesh no 5 bag rice nu order|ask
ramesh 5 bag rice liya|ask
ramesh 5 bag rice|ask
ramesh 2000|ask
ramesh ne kumar traders se 5 bag rice liya|ask
ramesh ne 5 bag rice nahi liya|ask
ramesh ne 5 bag rice wapas liya|ask
bijli ka bill 1340 bhara|E 1340 cash
light bill 1340 bharyu|E 1340 cash
dukan nu bhadu 8000 aapyu|E 8000 cash
chai nasta 120 kharch|E 120 cash
dukan ka kiraya 8000 diya online|E 8000 bank
petrol 500 bharavyu|E 500 cash
petrol ka 500 diya|E 500 cash
ramesh ne 5 bag rice ane 2 kg tea lidhi|ask
suresh ne 5 bag rice liya|S Suresh Rice 5 0
suresh ne 5 bag rice liya 1200|S Suresh Rice 5 1200
suresh ne 5 bag rice diya|P Suresh Rice 5 0
suresh ko 5 bag rice diya|S Suresh Rice 5 0
suresh se 5 bag rice liya|P Suresh Rice 5 0
ramesh ne oil 3 litre liya 150|S Ramesh Oil 3 150
ramesh ne 3 litre oil 150 ke hisab se liya|S Ramesh Oil 3 150
ramesh bhai ne 5 bag rice liya|S Ramesh Rice 5 0
rameshbhai ne 5 bag rice liya|S Ramesh Rice 5 0
ramesh bhai ne 5 bag rice aapya|S Ramesh Rice 5 0
ramesh bhai ko 5 bag rice diya|S Ramesh Rice 5 0
ramesh bhai ne 2000 diye|IN Ramesh 2000 cash
ramesh bhai se 2000 aaye|IN Ramesh 2000 cash
ramesh ne paanch bag rice liya|S Ramesh Rice 5 0
ramesh ne 5 bag chawal liya|S Ramesh Rice 5 0
ramesh ne 5 bori chawal liya 1200|S Ramesh Rice 5 1200
kumar traders se 10 bori cheeni li 1850|P Kumar Sugar 10 1850
sita ne 2 kilo chai patti li|S Sita Tea 2 0
Ramesh ne 5 bag Rice liya hai|S Ramesh Rice 5 0
ramesh ne 5 bag rice liya tha kal|S Ramesh Rice 5 0
ramesh ne 5 bag rice kharid liya|S Ramesh Rice 5 0
ramesh ne 1200 liya rice|ask
light bill 4 thousand|E 4000 cash
Sita paid us 7 thousand|IN Sita 7000 cash
ramesh ne 2 lakh diye|IN Ramesh 200000 cash
yesterday gave 768 to Ramesh cash|OUT Ramesh 768 cash
this morning gave 14000 to Sita online|OUT Sita 14000 bank
supplier ramesh gave 52 Sugar rate 2739|ask
sita got 18.5 kgs sugar rate 24 from our shop|S Sita Sugar 18.5 24
ramesh ko 28 kg sugar lauta diya|P Ramesh Sugar 28 0
ramesh ne 5 bag besan liya|S Ramesh Besan 5 0
ramesh ne 5 bag basmati rice liya|S Ramesh Basmati Rice 5 0
kya ramesh ne 5 bag rice liya|ask
suresh ne 5 bag rice aur 2 kg tea liya|ask
ramesh ne 5 bag rice aur 2 kg tea becha|ask"""


def short(a):
    if not a:
        return "ask"
    who = (a.get("party") or "?").split()[0]
    if a["action"] in ("sale", "purchase"):
        return f"{a['action'][0].upper()} {who} {a['item']} {a['qty']:g} {a.get('rate', 0):g}"
    if a["action"] == "payment":
        return f"{'IN' if a['direction'] == 'received' else 'OUT'} {who} {a['amount']:g} {a['mode']}"
    return f"E {a['amount']:g} {a['mode']}" if a["action"] == "expense" else a["action"]


class Hinglish(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        old = os.environ.get("ACCOUNTS_DIR")
        os.environ["ACCOUNTS_DIR"] = self.tmp.name
        self.addCleanup(lambda: os.environ.pop("ACCOUNTS_DIR") if old is None else os.environ.update(ACCOUNTS_DIR=old))
        for n in ITEMS:
            books.do({"action": "add_item", "name": n, "unit": "bag", "stock": 100, "sell_price": 10, "buy_price": 5}, OWNER)
        for n in PEOPLE:
            books.do({"action": "add_party", "name": n, "kind": "both"}, OWNER)

    def test_every_sentence(self):
        for line in SAID.split("\n"):
            said, want = line.split("|")
            with self.subTest(said):
                a, question = books.understand(said, OWNER)
                self.assertEqual(short(a), want, question)
                self.assertTrue(a or question)

    def test_every_order_and_ending(self):
        """The little word decides, wherever it stands, for any name (also names that are Hindi verbs)."""
        people = PEOPLE + ["Diya", "Neha", "Vijay"]
        for name in people + ["Suresh", "Alok"]:
            for case, verb, want in (("ne", "liya", "sale"), ("ne", "kharida", "sale"), ("ne", "le liya", "sale"), ("ne", "diya", "purchase"), ("ko", "diya", "sale"),
                                     ("ko", "becha", "sale"), ("se", "liya", "purchase"), ("se", "kharida", "purchase"), ("ne", "becha", None), ("ko", "liya", None)):
                who = f"{name.lower()} {case}"
                for said in (f"{who} 5 bag rice {verb}", f"{who} 5 bag rice {verb} 1200", f"{who} rice 5 bag 1200 me {verb}", f"kal {who} 5 bag rice {verb} udhar"):
                    with self.subTest(said):
                        a = books.quick(said, ITEMS, people)
                        self.assertEqual((a or {}).get("action"), want)
                        if a:
                            self.assertEqual((a["party"], a["item"], a["qty"]), (name, "Rice", 5))

    def test_our_own_model_reads_what_the_rules_cannot(self):
        """Gujarati goes to our trained model ("edge-lab-…") only when no rule can read it, and nothing it invents gets through."""
        said, right = "દુકાનમાંથી ૭ બોરી ચોખા વેચાયા, ઘરાક રમેશભાઈ, ૧૭૧૨ રૂપિયાના ભાવે", {"action": "sale", "party": "Ramesh", "item": "Rice", "qty": 7, "rate": 1712}
        asked = []

        def model(reply):
            return lambda *a, **k: asked.append(a) or dict(reply)
        self.assertEqual(books.understand(said, OWNER, model(right), "edge-lab-1.7b")[0], right)
        self.assertIsNone(books.understand(said, OWNER, model(right), "qwen3:1.7b")[0])  # a general model is not asked
        self.assertEqual(len(asked), 1)
        for wrong in ({"qty": 8}, {"rate": 1700}, {"party": "Sita"}, {"date": "2026-01-01"}):
            a, question = books.understand(said, OWNER, model(dict(right, **wrong)), "edge-lab-1.7b")
            self.assertIsNone(a, wrong)
            self.assertTrue(question)
        # the words that say who sold to whom win over the model: "the bill of Ramesh came" is never saved as a sale
        bill = "રમેશ નું બિલ આવ્યું: ૭ બોરી ચોખા, @૧૭૧૨"
        a, question = books.understand(bill, OWNER, model(right), "edge-lab-1.7b")
        self.assertEqual(a["action"], "purchase")
        self.assertEqual(books.understand(bill, OWNER, model(dict(right, action="purchase")), "edge-lab-1.7b")[0]["action"], "purchase")
        del asked[:]
        self.assertEqual(books.understand("રમેશને 5 બોરી ચોખા 1200 ના ભાવે વેચ્યા", OWNER, model(right), "edge-lab-1.7b")[0]["rate"], 1200)
        self.assertFalse(asked)  # a rule could read it: no model

    def test_team_sentences_are_not_a_sales_report(self):
        """Found in the browser: "sales staff should not see reports" and "add column … to sales" were answered with today's sales."""
        roles = books.DEFAULT_ROLES
        for said, want in (("sales staff should not see reports", {"action": "revoke", "role": "sales staff", "perms": ["reports.view"]}),
                           ("store keeper can't enter purchases", {"action": "revoke", "role": "store keeper", "perms": ["purchase.add"]}),
                           ("add column vehicle number to sales", {"action": "add_column", "table": "sales", "column": "vehicle_number", "type": "text"}),
                           ("new column weight for items", {"action": "add_column", "table": "items", "column": "weight", "type": "text"})):
            self.assertEqual(books.quick(said, ["Rice"], ["Ramesh"], roles), want, said)
        for said in ("bill of last sale", "sales staff", "ramesh cannot pay"):
            self.assertIsNone(books.quick(said, ["Rice"], ["Ramesh"], roles), said)
        self.assertEqual(books.quick("sales this month", ["Rice"], ["Ramesh"], roles)["kind"], "sales")

    def test_the_sentence_wins_over_our_model(self):
        """Found by model/eval/app_exam.py: the small model copies the numbers right and mixes up who paid, which goods, and returns."""
        def ask(said, **reply):
            return books._by_model(said, books.perms_of(OWNER), ["Rice", "Sugar", "Soap"], ["Ramesh", "Sita"], lambda *a, **k: dict(reply), "edge-lab-0.6b-lean")
        pay = dict(action="payment", party="Ramesh", amount=2000)
        for said, way in (("રમેશે આપણને 2000 મોકલ્યા", "received"), ("ramesh ne baaki ke 2000 bhar diye", "received"), ("ramesh came for the payment, gave 2000", "paid")):
            self.assertEqual(ask(said, direction=way, **pay)[0]["direction"], way, said)
            self.assertEqual(ask(said, direction="paid" if way == "received" else "received", **pay)[0]["direction"], way, said)
        sale = dict(action="sale", party="Sita", qty=6)
        self.assertEqual(ask("sita 6 khand lai gai", item="Soap", **sale)[0]["item"], "Sugar")
        self.assertEqual(ask("sita 6 soap", item="Soap", **sale)[0]["item"], "Soap")
        self.assertTrue(ask("sita 6 sabu pacha aapi gai", item="Soap", **sale)[0]["back"])
        self.assertTrue(ask("sita 6 sabu pacha aapi gai", item="Soap", back=True, **sale)[0]["back"])

    def test_goods_that_came_to_us_are_no_sale(self):
        def ask(said, action, **more):
            d = dict(action=action, party="Ramesh", item="Rice", qty=15, **more)
            return books._by_model(said, books.perms_of(OWNER), ["Rice"], ["Ramesh"], lambda *a, **k: dict(d), "edge-lab-0.6b-lean")
        for said in ("ramesh gave us 15 bags of rice", "ramesh ne hamare godown me 15 rice bhara", "ramesh ne tyathi 15 bori rice upadya",
                     "ramesh pase thi mangavela 15 rice aavi gaya", "ramesh wale 15 bori rice daal gaye"):
            got = ask(said, "sale")[0]  # corrected, or asked when the words do not settle it: never a sale
            self.assertEqual((got or {"action": "purchase"})["action"], "purchase", said)
            self.assertEqual(ask(said, "purchase")[0]["action"], "purchase", said)
        self.assertEqual(ask("hamare yahan se ramesh 15 rice le gaya", "sale")[0]["action"], "sale")
        self.assertIsNone(ask("ramesh tarafathi 15 rice pachha aavya", "purchase", back=True)[0])
        self.assertTrue(ask("ramesh tarafathi 15 rice pachha aavya", "sale", back=True)[0]["back"])

    def test_money_sent_to_us_in_gujarati(self):
        for said, way in (("ramesh e aapanane rs 36096 mokalya", "received"), ("sitae aapnne 500 aapya", "received"), ("સીતાબેને આપણને 500 મોકલ્યા", "received"),
                          ("sita ne malana paisa 9000 aapya", "paid"), ("ramesh ne malana paisa 203 chekthi pahonchadya", "paid"), ("aapne ramesh ne 500 aapya", "paid")):
            a, q = books._gujarati(said, ["Rice"], ["Ramesh", "Sita"], [])
            self.assertEqual((a or {}).get("direction"), way, (said, q))
        self.assertIsNone(books._gujarati("ramesh ne aapanane 500 aapya", ["Rice"], ["Ramesh"], [])[0])  # to him or to us?

    def test_gujarati_names_are_not_invented(self):
        """\\w stops at Gujarati vowel signs, so ગીતા was no word and every entry for her was refused."""
        for name in ("દિનેશ", "ગીતા", "સીતા", "રાજુ"):
            self.assertFalse(books._invented({"action": "sale", "party": name, "qty": 5}, name + "ને 5 ચોખા"), name)
        self.assertTrue(books._invented({"action": "sale", "party": "મોહન"}, "ગીતાને 5 ચોખા"))

    def test_only_the_owner_manages_staff(self):
        """The model made "New customer: New Guy" of an accountant's "invite newguy as sales staff"."""
        def ask(said, perms):
            return books._by_model(said, perms, ["Rice"], [], lambda *a, **k: {"action": "add_party", "name": "newguy"}, "edge-lab-0.6b-lean")
        for said in ("invite newguy as sales staff", "sales staff can add expenses", "let the store keeper see sales"):
            a, question = ask(said, set(books.DEFAULT_ROLES["accountant"]))
            self.assertIsNone(a, said)
            self.assertIn("Only the owner", question)
        self.assertTrue(ask("add newguy to the customers", set(books.DEFAULT_ROLES["accountant"]))[0])

    def test_an_answer_settles_the_question(self):
        """"bought" as the answer to "Did you buy or sell?" was followed by the same question, for ever."""
        books.do({"action": "add_party", "name": "Zubin"}, OWNER)
        goods, money = dict(party="Zubin", item="Rice", qty=20, rate=860), dict(action="payment", party="Zubin", amount=500)
        for said, wrong, answer, want in (
                ("zubin wale 20 bori rice daal gaye 860 ke bhav", dict(goods, action="sale"), "bought", {"action": "purchase"}),
                ("zubin wale 20 bori rice daal gaye 860 ke bhav", dict(goods, action="sale"), "becha", {"action": "sale"}),
                ("zubin vala 20 rice nakhi gaya 860 na bhave", dict(goods, action="sale"), "kharidyu", {"action": "purchase"}),
                ("zubin came for the payment, gave 500", dict(money, direction="received"), "i paid them", {"direction": "paid"}),
                ("zubin came for the payment, gave 500", dict(money, direction="received"), "he paid me", {"direction": "received"})):
            call = lambda *a, **k: dict(wrong)  # noqa: E731
            a, question = books.understand(said, OWNER, call=call, model="edge-lab-0.6b-lean")
            self.assertNotEqual((a or {}).get("action"), "sale", said)  # the words win over the model …
            self.assertNotEqual((a or {}).get("direction"), "received", said)
            question = question or ("Did you buy or sell 20 Rice?" if "rice" in said else "Did Zubin pay you 500, or did you pay Zubin?")
            a, again = books.understand(books.joined(said, question, answer), OWNER, call=call, model="edge-lab-0.6b-lean")
            self.assertTrue(a, (said, question, answer, again))
            for k, v in want.items():
                self.assertEqual(a[k], v, (said, answer))

    def test_who_paid_when_they_came_and_left(self):
        for said, way in (("કુમાર ટ્રેડર્સ માલના પૈસા 916 આપી ગયા", "received"), ("ramesh malana paisa 916 aapi gaya", "received"),
                          ("maheshna manas paisa leva aavyo, 27500 aapya", "paid"), ("મહેશ પૈસા લેવા આવ્યા, 500 આપ્યા", "paid"),
                          ("sharma kirana bill was pending from our side, gave them 8433", "paid"), ("mohan ka udhaar tha humpe, 900 chuka diya", "paid"),
                          ("got 500 from mohan", "received"), ("mohan ne udhaar chukaya 900", "received")):
            self.assertEqual(books._paid_way(said), way, said)
        side = lambda said: [k for k, rx in books._SIDE_WORDS.items() if rx.search(said)]  # noqa: E731
        self.assertEqual(side("દિનેશે ફોન કર્યો એટલે 49 પેટી સાબુ મોકલ્યો"), ["sale"])  # they phoned, we sent
        self.assertEqual(side("આપણે ફોન કર્યો એટલે દિનેશે 49 પેટી સાબુ મોકલ્યો"), ["purchase"])  # we phoned, they sent
        self.assertEqual(side("aapne fon karyo etle dineshe 49 sabu mokalyo"), ["purchase"])

    def test_cash_he_gave_is_not_goods_he_gave(self):
        for said in ("pooja ne 20 kilo haldi uthayi, cash de gayi", "રમેશ 5 કિલો ચોખા લઈ ગયા, રોકડા આપી ગયા"):
            self.assertFalse(books._SIDE_WORDS["purchase"].search(said), said)

    def test_quantity_and_price_the_wrong_way_round(self):
        d = dict(action="purchase", party="Ramesh", item="Rice", qty=52, rate=398)
        for (q, r), ok in (((52, 398), False), ((398, 52), True)):
            a, _ = books._by_model("ramesh charged us for 398 rice price 52", books.perms_of(OWNER), ["Rice"], ["Ramesh"],
                                   lambda *x, **k: dict(d, qty=q, rate=r), "edge-lab-0.6b-lean")
            self.assertEqual(bool(a), ok)

    def test_other_names_of_the_same_goods(self):
        items = ["atta", "Toor Dal", "Rice"]
        for item, said, want in (("Wheat Flour", "mahesh took 10 kg wheat flour", "atta"), ("chana dal", "mahesh took 10 kg chana dal", None),
                                 ("basmati rice", "mahesh took 10 kg basmati rice", None), ("chocolate", "ramesh 4 bori chokha lai gayo", ""),
                                 ("Rice", "ramesh 4 bori chokha lai gayo", None), ("chairs", "mahesh took 10 chairs", None)):
            self.assertEqual(books._other_item(item, said, items), want, said)

    def test_goods_are_not_money(self):
        """"Sita gave us 13 onion at 1300" was read as: received 13 rupees."""
        for said in ("sita gave us 13 onion at 1300", "sita gave us 13 chairs at 1300", "sita gave 13 chairs 40 each"):
            self.assertNotEqual((books.quick(said, ["Rice"], ["Sita"]) or {}).get("action"), "payment", said)
        self.assertEqual(books.quick("sita came and paid 2000", ["Rice"], ["Sita"])["party"], "Sita")
        self.assertEqual(books.quick("sita gave us 2000 by upi", ["Rice"], ["Sita"])["amount"], 2000)

    def test_gujarati_in_english_letters_is_noticed(self):
        a = books.quick("sita ne 3 bori rice moklavi 900 lekhe paisa pachi aapshe", ["Rice"], ["Sita"])
        self.assertEqual((a["action"], a["party"], a["qty"], a["rate"], a["paid"]), ("sale", "Sita", 3, 900, "credit"))
        self.assertIsNone(books.quick("sita ne 3 bori rice aapshe", ["Rice"], ["Sita"]))  # not yet

    def test_bill(self):
        for said, kind in (("ramesh ne 5 bag rice aur 2 kg tea liya", "sale"), ("ramesh ko 5 bag rice aur 2 kg tea diya", "sale"),
                           ("kumar traders se 5 bag rice 1000 aur 2 kg tea 300 liya udhar", "purchase")):
            with self.subTest(said):
                a = books.quick(said, ITEMS, PEOPLE)
                self.assertEqual((a["action"], a["kind"], len(a["lines"])), ("bill", kind, 2))

    def test_the_answer_settles_it(self):
        ask = "Did you buy or sell 5 bag Rice?"
        for said in ("ramesh ne 5 bag rice becha", "ramesh 5 bag rice liya 1200 udhar", "5 bags rice sold by ramesh"):
            self.assertIn("Did you buy or sell", books.understand(said, OWNER)[1])
            for word, want in (("sold", "sale"), ("bought", "purchase")):
                self.assertEqual(books.understand(books.joined(said, ask, word), OWNER)[0]["action"], want, said)

    def test_a_customer_who_gave_goods_is_asked(self):
        """Hindi "ramesh ne … diya" = he gave; a Gujarati speaker may mean "gave to Ramesh". He only ever bought here: ask."""
        self.assertEqual(books.understand("ramesh ne 5 bag rice diya", OWNER)[0]["action"], "purchase")
        books.do({"action": "sale", "party": "Ramesh", "item": "Rice", "qty": 1, "rate": 10, "paid": "cash"}, OWNER)
        a, question = books.understand("ramesh ne 5 bag rice diya", OWNER)
        self.assertIsNone(a)
        self.assertIn("Did you buy or sell", question)


OWNER = {"name": "owner", "admin": True}

if __name__ == "__main__":
    unittest.main()
