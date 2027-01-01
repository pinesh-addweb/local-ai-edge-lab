"""Gujarati dialects: regional words are read, and what is no dialect stays as it is. python3 -m unittest tests.test_dialects"""
import json, os, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "pi-server"), os.path.join(ROOT, "model", "eval")]
import app_exam  # noqa: E402
import books  # noqa: E402
import dialects  # noqa: E402


class WordsTest(unittest.TestCase):
    def test_every_region(self):
        for said, plain in (("સીતાએ 500 આઇપા", "સીતાએ 500 આપ્યા"), ("રમેશ 500 દઈ ગ્યો", "રમેશ 500 આપી ગયો"), ("રમેશને 2000 આલ્યા", "રમેશને 2000 આપ્યા"),
                            ("રમેશ જોડેથી ખોંડ લીધી", "રમેશ પાસેથી ખાંડ લીધી"), ("રમેશ 500 આપી ગયો બકા", "રમેશ 500 આપી ગયો"), ("સીતાબૂનને 500 દીધેલ", "સીતાબેનને 500 આપ્યા"),
                            ("sita ne 700 aaipa", "sita ne 700 aapya"), ("sita jodethi 500 malya", "sita pase thi 500 malya")):
            self.assertEqual(dialects.standard(said), plain)

    def test_not_given_is_never_given(self):
        for said in ("રમેશે 500 નો દીધા", "સીતાએ 500 ની આઇપા", "રમેશે પૈહા નથ દીધા"):
            self.assertIn("નથી", dialects.standard(said))
        self.assertEqual(dialects.standard("ખાંડ ની ખરીદી 500 ની કરી"), "ખાંડ ની ખરીદી 500 ની કરી")

    def test_numbers(self):
        self.assertIn("સાત સો", dialects.standard("હાત હો રૂપિયા મળ્યા"))
        self.assertIn("છ બોરી", dialects.standard("રમેશને છ બોરી ચોખા આલ્યા"))

    def test_what_is_no_dialect_stays(self):
        for said in ("sold 5 bags rice to Ramesh at 1200", "ramesh 5 bag rice le gya", "yaar sita ko 400 diye boss", "aaliya ne 500 aaya", "lai lidhela 5 kilo pachha aapya",
                     "રમેશને 5 કિલો સારું ચોખા આપ્યા", "ગીતા પાસેથી લીધેલા 5 કિલો પાછા આપ્યા"):
            self.assertEqual(dialects.standard(said), said)
        self.assertIn("બોસ", dialects.standard("બોસ ટ્રેડર્સને 500 આલ્યા", ["બોસ ટ્રેડર્સ"]))  # a name of the shop


class ExamTest(unittest.TestCase):
    def test_no_dialect_sentence_is_read_wrong(self):
        right = 0
        owner = {"name": "o", "admin": True}
        rows = app_exam.by_hand("app_exam_dialect.jsonl")
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, ACCOUNTS_DIR=tmp):
            for n in rows[0][3]:
                books.do({"action": "add_item", "name": n, "unit": "bag", "stock": 100}, owner)
            for n in rows[0][4]:
                books.do({"action": "add_party", "name": n, "kind": "both"}, owner)
            for _, said, want, _, _, _ in rows:  # reading saves nothing: one shop is enough
                got, _ = books.understand(said, owner)
                if got:
                    self.assertEqual(app_exam.same(want, got), [], said)
                right += bool(got)
        self.assertGreaterEqual(right, 64)

    def test_the_note_keeps_what_was_typed(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, ACCOUNTS_DIR=tmp):
            got, _ = books.understand("દુકોનનું ભાડું 8000 આલ્યું", {"name": "o", "admin": True})
        self.assertEqual((got["category"], got["amount"]), ("rent", 8000))
        self.assertNotIn("આપ્યું", got.get("note") or "")


if __name__ == "__main__":
    unittest.main()
