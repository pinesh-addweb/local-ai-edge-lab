"""The Gujarati and Hindi words of the Books page."""
import os
import re
import unittest

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pi-server")
read = lambda n: open(os.path.join(HERE, n), encoding="utf8").read()  # noqa: E731


class Words(unittest.TestCase):
    def setUp(self):
        self.js = read("words.js")
        self.rows = [line.split("|") for line in self.js.split("`")[1].strip().split("\n")]

    def test_every_word_has_both_languages_in_its_own_letters(self):
        self.assertGreater(len(self.rows), 250)
        for r in self.rows:
            self.assertEqual(len(r), 3, r)
            self.assertTrue(all(x.strip() for x in r), r)
            self.assertFalse(re.search("[\u0900-\u0963\u0966-\u097f]", r[1]), r)  # no Hindi letters in Gujarati (the full stop is shared)
            self.assertFalse(re.search("[\u0a80-\u0aff]", r[2]), r)
        names = [r[0] for r in self.rows]
        self.assertEqual(len(names), len(set(names)))

    def test_goods_and_expenses_people_type_are_never_swapped(self):
        names = {r[0].lower() for r in self.rows}
        self.assertFalse(names & {"tea", "rice", "sugar", "rent", "salary", "electricity", "transport"})

    def test_the_main_menu_is_there(self):
        page, names = read("books.html"), {r[0] for r in self.rows}
        for x in ("Home", "Entries", "Stock", "People", "Reports", "Team", "Sale", "Purchase", "Payment", "Expense", "Continue", "Check and save"):
            self.assertIn(x, page)
            self.assertIn(x, names)
        self.assertLess(page.index("/words.js"), page.index("<script>\n{"))


if __name__ == "__main__":
    unittest.main()
