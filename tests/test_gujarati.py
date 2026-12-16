"""The Gujarati reader: many names x endings x word orders. Who gave and who got must be right every time. Offline."""
import itertools, os, random, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pi-server"))
import books, gujarati  # noqa: E402

NAMES = {"રમેશ": "Ramesh", "સીતા સ્ટોર્સ": "Sita Stores", "ગીતા": "Gita", "મોહન કિરાણા": "Mohan Kirana", "અનિતા": "Anita", "શર્મા હોટેલ": "Sharma Hotel", "જોસેફ": "Joseph", "ફાતિમા": "Fatima",
         "કુમાર ટ્રેડર્સ": "Kumar Traders", "લક્ષ્મી હોલસેલ": "Lakshmi Wholesale", "પટેલ બ્રધર્સ": "Patel Brothers", "નવીન": "Navin", "ચેતન": "Chetan", "મીના": "Meena", "હીના": "Hina", "જિગ્નેશ": "Jignesh",
         "ભાવેશ": "Bhavesh", "દીપક": "Deepak", "કિશોર": "Kishor", "પૂજા": "Pooja", "અશોક": "Ashok", "વિજય": "Vijay", "સંજય": "Sanjay", "ધર્મેશ": "Dharmesh", "હરિ": "Hari", "રાજુ": "Raju",
         "ક્રિષ્ના": "Krishna", "ઝવેરી": "Zaveri"}
GOODS = {"ચોખા": "Rice", "ખાંડ": "Sugar", "ચા": "Tea", "સાબુ": "Soap", "બિસ્કિટ": "Biscuits", "ઘઉંનો લોટ": "Wheat Flour", "તેલ": "Cooking Oil", "તુવેર દાળ": "Toor Dal"}


class Reader(unittest.TestCase):
    def read(self, said, **want):
        a, question = books._gujarati(said, list(GOODS.values()), list(NAMES.values()), list(books.DEFAULT_ROLES))
        self.assertIsNotNone(a, (said, question))
        self.assertEqual({k: a.get(k) for k in want}, want, said)

    def test_money(self):
        for gu, en in NAMES.items():
            by, low = gu + ("ે" if gu[-1] in gujarati._CONS else "એ"), en.lower()
            for end, verb in itertools.product(("ને", " ને"), ("આપ્યા", "ચૂકવ્યા", "મોકલ્યા")):
                self.read(f"{gu}{end} 2000 {verb}", action="payment", party=en, direction="paid", amount=2000)
            self.read(f"2000 {gu}ને આપ્યા", action="payment", party=en, direction="paid")
            self.read(f"{by} 2000 આપ્યા", action="payment", party=en, direction="received")
            for verb in ("મળ્યા", "લીધા", "આવ્યા"):
                self.read(f"{gu} પાસેથી 2000 {verb}", action="payment", party=en, direction="received")
            self.read(f"{low} ne 2000 aapya", party=en, direction="paid")
            self.read(f"{low}ne 2000 aapya", party=en, direction="paid")
            self.read(f"{low}e 2000 aapya", party=en, direction="received")
            self.read(f"{low} pase thi 2000 malya", party=en, direction="received")
            self.read(f"{gu}નો હિસાબ", kind="balances", party=en)

    def test_goods(self):
        for (gu, en), (thing, item) in itertools.product(NAMES.items(), GOODS.items()):
            by, want = gu + ("ે" if gu[-1] in gujarati._CONS else "એ"), dict(party=en, item=item, qty=3, rate=450)
            for order in itertools.permutations([f"{gu}ને", f"3 કિલો {thing}", "450 ના ભાવે"]):
                self.read(" ".join(order) + " વેચ્યા", action="sale", **want)
            self.read(f"{gu} પાસેથી 3 કિલો {thing} 450 માં ખરીદ્યા", action="purchase", **want)
            self.read(f"{by} 3 કિલો {thing} 450 માં લીધા", action="sale", **want)
            self.read(f"{by} 3 કિલો {thing} 450 માં આપ્યા", action="purchase", **want)
            self.read(f"{by} 3 કિલો {thing} પાછા આપ્યા", action="sale", back=True, party=en, item=item)
            self.read(f"{gu}ને 3 કિલો {thing} પાછા આપ્યા", action="purchase", back=True, party=en, item=item)

    def test_hindi_and_english_are_not_gujarati(self):
        for said in ("ramesh ne 2000 diye", "ramesh se 2000 aaye", "sold 2 bags khand to Ramesh at 500", "received 500 from Aavya", "2 bori chawal sita ko 1500 me becha", "what is gst"):
            self.assertFalse(gujarati.is_it(said), said)

    def test_two_possible_items_are_asked(self):
        a, question = books._gujarati("રમેશને 5 બોરી ચોખા વેચ્યા", ["Basmati Rice", "Brown Rice"], ["Ramesh"], [])
        self.assertIsNone(a)
        self.assertIn("Basmati Rice / Brown Rice", question)

    def test_never_an_error(self):
        words = "રમેશને રમેશે 5 બોરી ચોખા 1200 ના ભાવે વેચ્યા આપ્યા પાછા અને લોન ઉમેરો વસ્તુ ગ્રાહક નામ રદ છેલ્લું વેચાણ ફોન ખર્ચ % GST કરો દો જોવા યુઝર ravi એકાઉન્ટન્ટ ".split()
        rng = random.Random(5)
        for some in list(itertools.permutations(words, 2)) + [rng.sample(words, rng.randint(1, 8)) for _ in range(3000)]:
            a, question = books._gujarati(" ".join(some), ["Rice"], ["Ramesh"], ["accountant"])
            self.assertTrue(a or question, some)


if __name__ == "__main__":
    unittest.main()
