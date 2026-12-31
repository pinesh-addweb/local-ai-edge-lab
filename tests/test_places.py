"""Godowns: goods in several places, moving and counting them, and what must never change."""
import os
import random
import sys
import tempfile
import unittest
from unittest import mock

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pi-server")]
import accounts  # noqa: E402
import books  # noqa: E402
import places  # noqa: E402
import test_ledger  # noqa: E402

OWNER = {"name": "owner", "admin": True}


class Places(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"ACCOUNTS_DIR": self.tmp.name})
        self.env.start()
        accounts.signup("owner", "owner-pass-1")
        self.do(action="add_item", name="Rice", unit="bag", buy_price=1000, sell_price=1200, stock=50)
        self.do(action="add_item", name="Tea", unit="kg", buy_price=300, sell_price=400, stock=20)
        self.do(action="add_party", name="Ramesh")
        self.do(action="add_party", name="Kumar Traders")
        self.do(action="add_place", name="Godown")

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def do(self, **a):
        return books.do(a, OWNER)

    def at(self, item="Rice"):
        with books.db() as con:
            i = con.execute("SELECT id, stock FROM items WHERE name = ?", (item,)).fetchone()
            out = {n: places.stock(con, i["id"]).get((i["id"], p), 0) for p, n in places.names(con)}
            self.assertAlmostEqual(sum(out.values()), i["stock"], 6)  # the places together are the stock
        return out

    def read(self, said):
        a, question = books.understand(said, OWNER)
        return books.check(a, OWNER) if a else question

    def money(self):
        with books.db() as con:
            return books.balances(con), books.money_now(con), round(sum(books.stock_worth(con).values()), 2)

    def test_moving_goods_changes_no_total_and_no_money(self):
        before = self.money()
        self.do(action="move_stock", item="rice", qty=30, src="shop", dst="godown")
        self.assertEqual(self.at(), {"Shop": 20, "Godown": 30})
        self.do(action="move_stock", item="Rice", qty=5, src="Godown", dst="Shop")
        self.assertEqual(self.at(), {"Shop": 25, "Godown": 25})
        self.assertEqual(self.money(), before)

    def test_buy_into_and_sell_from_a_godown_and_undo_it(self):
        self.do(action="purchase", party="Kumar Traders", item="Rice", qty=20, rate=1000, paid="credit", place="Godown")
        sale = self.do(action="sale", party="Ramesh", item="Rice", qty=8, rate=1200, paid="credit", place="Godown")
        self.do(action="bill", kind="sale", party="Ramesh", paid="cash", place="Godown", lines=[{"item": "Rice", "qty": 2, "rate": 1200}, {"item": "Tea", "qty": 1, "rate": 400}])
        self.assertEqual(self.at(), {"Shop": 50, "Godown": 10})
        self.assertEqual(self.at("Tea"), {"Shop": 20, "Godown": -1})
        new = self.do(action="edit", table="sales", id=sale["id"], changes={"qty": 6})
        self.assertEqual(self.at(), {"Shop": 50, "Godown": 12})  # still from the godown
        with books.db() as con:
            last = con.execute("SELECT id FROM sales WHERE qty = 6 ORDER BY id DESC").fetchone()["id"]
        self.do(action="edit", table="sales", id=last, changes={"place": "Shop"})
        self.assertEqual(self.at(), {"Shop": 44, "Godown": 18})
        self.assertTrue(new["text"])
        with books.db() as con:
            last = con.execute("SELECT id FROM sales WHERE qty = 6 ORDER BY id DESC").fetchone()["id"]
        with self.assertRaises(ValueError):
            self.do(action="edit", table="sales", id=last, changes={"place": "Shop"})
        self.do(action="cancel", table="sales", id=last)
        self.assertEqual(self.at(), {"Shop": 50, "Godown": 18})

    def test_a_count_corrects_one_place_only(self):
        self.do(action="move_stock", item="Rice", qty=30, src="Shop", dst="Godown")
        worth = self.money()[2]
        card = books.card(books.check({"action": "count_stock", "place": "Godown", "lines": [{"item": "Rice", "qty": 28}, {"item": "Tea", "qty": 0}]}, OWNER), OWNER)
        self.assertEqual(card[1], "Rice: 30 → 28 bag (−2)")
        self.do(action="count_stock", place="Godown", lines=[{"item": "Rice", "qty": 28}, {"item": "Tea", "qty": 0}])
        self.assertEqual(self.at(), {"Shop": 20, "Godown": 28})
        self.assertAlmostEqual(self.money()[2], worth - 2000)
        for bad in ([], [{"item": "Rice", "qty": -1}], [{"item": "Rice", "qty": 1}, {"item": "rice", "qty": 2}], [{"item": "Soap", "qty": 1}]):
            with self.assertRaises(ValueError):
                self.do(action="count_stock", place="Godown", lines=bad)

    def test_names_of_places(self):
        self.do(action="edit_place", name="Shop", new_name="Main Shop")
        self.do(action="move_stock", item="Rice", qty=1, src="Main Shop", dst="Godown")
        for bad in ({"action": "add_place", "name": "godown"}, {"action": "add_place", "name": "Rice"}, {"action": "add_place", "name": "Ramesh"}, {"action": "delete_place", "name": "Godown"},
                    {"action": "delete_place", "name": "Main Shop"}, {"action": "move_stock", "item": "Rice", "qty": 1, "src": "Godown", "dst": "godown"},
                    {"action": "move_stock", "item": "Rice", "qty": 0, "src": "Main Shop", "dst": "Godown"}, {"action": "sale", "party": "Ramesh", "item": "Rice", "qty": 1, "rate": 5, "place": "Attic"}):
            with self.assertRaises(ValueError, msg=bad):
                self.do(**bad)
        self.do(action="add_place", name="Second")
        self.do(action="delete_place", name="Second")

    def test_a_closed_period_stays_closed(self):
        self.do(action="lock_books", date="2026-01-31")
        with self.assertRaises(ValueError):
            self.do(action="move_stock", item="Rice", qty=1, src="Shop", dst="Godown", date="2026-01-15")

    def test_who_may(self):
        with mock.patch.object(books, "perms_of", return_value={"sale.add", "items.view"}):
            for a in ({"action": "move_stock", "item": "Rice", "qty": 1, "src": "Shop", "dst": "Godown"}, {"action": "add_place", "name": "X1"}, {"action": "count_stock", "place": "Shop", "lines": [{"item": "Rice", "qty": 1}]}):
                with self.assertRaises(PermissionError):
                    books.check(a, {"name": "asha"})
        with mock.patch.object(books, "perms_of", return_value={"sale.add"}):
            self.assertNotIn("places", books.view("places", {"name": "asha"}))

    def test_sentences(self):
        move = {"moved 30 bags rice from shop to godown": (30, "Shop", "Godown"), "10 bori chawal dukaan se godown bheja": (10, "Shop", "Godown"),
                "10 bori chawal godown me bheja": (10, "Shop", "Godown"), "10 બોરી ચોખા દુકાનથી ગોડાઉનમાં મોકલ્યા": (10, "Shop", "Godown"),
                "10 bori chokha godownmathi dukanma lavya": (10, "Godown", "Shop"), "yesterday moved 4 bags rice to the godown": (4, "Shop", "Godown")}
        for said, want in move.items():
            a = self.read(said)
            self.assertEqual((a["action"], a["item"], a["qty"], a["src"], a["dst"]), ("move_stock", "Rice", *want), said)
        self.assertLess(a["date"], books.today())
        trade = {"sold 5 bags rice to Ramesh at 1200 from godown credit": ("sale", "Ramesh", "Godown"), "ramesh ko 5 bori chawal 1200 me becha godown se": ("sale", "Ramesh", "Godown"),
                 "રમેશને 5 બોરી ચોખા 1200 ના ભાવે ગોડાઉનમાંથી આપ્યા": ("sale", "Ramesh", "Godown"), "bought 5 bags rice from Kumar Traders at 1000 into godown": ("purchase", "Kumar Traders", "Godown"),
                 "sold 5 bags rice to Ramesh at 1200": ("sale", "Ramesh", None), "sold 5 bags rice to Ramesh at 1200 from shop": ("sale", "Ramesh", None),
                 "we picked up 5 bags rice from the godown of Kumar Traders at 1000": ("purchase", "Kumar Traders", None)}
        for said, want in trade.items():
            a = self.read(said)
            self.assertEqual((a["action"], a["party"], a.get("place")), want, said)
        self.assertEqual(self.read("paid 500 to Ramesh from shop")["party"], "Ramesh")
        self.do(action="add_party", name="Gupta Shop")  # a customer's name is not our shop
        a = self.read("sold 5 bags rice to Gupta Shop at 1200 from godown")
        self.assertEqual((a["party"], a["place"]), ("Gupta Shop", "Godown"))
        self.assertEqual(self.read("bought 5 bags rice from Gupta Shop at 1000")["party"], "Gupta Shop")
        self.assertEqual(self.read("godown rent 5000 paid")["action"], "expense")
        for said in ("bought 5 bags rice from godown at 1000", "moved 5 bags rice from godown to godown", "shifted rice to godown"):
            self.assertIsInstance(self.read(said), str, said)

    def test_a_shop_without_godowns_sees_nothing_new(self):
        self.do(action="delete_place", name="Godown")
        self.assertEqual(books.state(OWNER)["places"], [])
        self.assertNotIn("places", books.view("stock", OWNER)["stock"][0])
        self.assertIn("no godown yet", self.read("moved 5 bags rice to godown"))
        self.assertEqual(self.read("sold 5 bags rice to Ramesh at 1200 from shop")["party"], "Ramesh")

    def test_hundreds_of_random_entries_always_add_up(self):
        rnd = random.Random(7)
        self.do(action="add_place", name="Cold Store")
        where = ["Shop", "Godown", "Cold Store"]
        for _ in range(150):
            item, q = rnd.choice(["Rice", "Tea"]), rnd.randint(1, 9)
            kind = rnd.choice(["sale", "purchase", "move", "count"])
            if kind == "move":
                src, dst = rnd.sample(where, 2)
                self.do(action="move_stock", item=item, qty=q, src=src, dst=dst)
            elif kind == "count":
                self.do(action="count_stock", place=rnd.choice(where), lines=[{"item": item, "qty": q}])
            else:
                self.do(action=kind, party="Ramesh" if kind == "sale" else "Kumar Traders", item=item, qty=q, rate=100, place=rnd.choice(where))
        self.at("Rice"), self.at("Tea")
        test_ledger.LedgerTest.balanced(self)


if __name__ == "__main__":
    unittest.main()
