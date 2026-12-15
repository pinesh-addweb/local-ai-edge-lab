"""The understand step (pi-server/intent.py) with a fake model: no Ollama needed."""
import json, os, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pi-server"))
import intent  # noqa: E402
import accounts  # noqa: E402


class UnderstandTest(unittest.TestCase):
    def setUp(self):
        intent._cache.clear()
        self.mode = mock.patch.object(intent, "UNDERSTAND", "always")
        self.mode.start()
        self.addCleanup(self.mode.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"ACCOUNTS_DIR": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def fake(self, reply):
        self.calls = []

        def call(model, system, user, **kw):
            self.calls.append((model, system, user))
            return reply
        return call

    def test_user_message_format_matches_training_data(self):
        u = intent.understand_user("per month?", ["a", "b", "50L in FD 6.75%", ], today="2026-12-14")
        self.assertEqual(u, "Today: 2026-12-14\nRecent chat:\na\nb\n50L in FD 6.75%\n\nQuestion: per month?")
        self.assertEqual(intent.understand_user("hi", today="2026-12-14"), "Today: 2026-12-14\nRecent chat:\n\n\nQuestion: hi")

    def test_invented_numbers_are_caught(self):
        said = "50L in FD 6.75% let me know yearly"
        self.assertTrue(intent.numbers_from("monthly interest on 50 lakh FD at 6.75%", said))
        self.assertFalse(intent.numbers_from("50 lakh FD at 1.2% for 3 years", said))

    def test_note_is_cleaned_cached_and_logged(self):
        call = self.fake({"task": "SBI FD rate for seniors", "queries": ["SBI FD interest rate senior citizen", "x", "y"],
                          "use": "web", "answer": "number", "fresh": "true", "extra": "ignored"})
        note = intent.understand("sbi fd rate seniors?", [], "m", call=call)
        self.assertEqual(note, {"task": "SBI FD rate for seniors", "queries": ["SBI FD interest rate senior citizen", "x"],
                                "use": "web", "answer": "number", "fresh": True})
        intent.understand("sbi fd rate seniors?", [], "m", call=call)
        self.assertEqual(len(self.calls), 1)  # cached
        with open(os.path.join(accounts.data_dir(), "understand.jsonl")) as f:
            row = json.loads(f.readline())
        self.assertEqual(row["messages"][0]["content"], intent.UNDERSTAND_PROMPT)
        self.assertEqual(json.loads(row["reply"])["use"], "web")
        self.assertEqual(os.stat(os.path.join(accounts.data_dir(), "understand.jsonl")).st_mode & 0o777, 0o600)

    def test_bad_notes_are_dropped(self):
        for reply in [None, {}, {"use": "hack"}, {"use": "web", "queries": []}, "text", {"use": "web", "queries": "q"}]:
            intent._cache.clear()
            self.assertIsNone(intent.understand("q?", [], "m", call=self.fake(reply)), reply)

    def test_only_where_rules_are_weak(self):
        with mock.patch.object(intent, "UNDERSTAND", "auto"):
            self.assertTrue(intent.worth_understanding("per month?", ["50L FD 7%"]))
            self.assertTrue(intent.worth_understanding("gold rate?", []))
            self.assertFalse(intent.worth_understanding("What is the current SBI FD interest rate for senior citizens?", []))
            self.assertTrue(intent.worth_understanding("and what about the same thing for HDFC bank customers?", ["SBI FD rate"]))

    def test_calc_note_needs_no_queries(self):
        note = intent.understand("per month?", ["50L FD 6.75%"], "m",
                                 call=self.fake({"task": "monthly interest on 50 lakh FD at 6.75%", "queries": [],
                                                 "use": "calc", "answer": "number", "fresh": False}))
        self.assertEqual(note["use"], "calc")
        self.assertEqual(note["answer"], "number")

    def test_off_switch(self):
        with mock.patch.object(intent, "UNDERSTAND", "0"):
            self.assertIsNone(intent.understand("q?", [], "m", call=self.fake({"use": "chat"})))


if __name__ == "__main__":
    unittest.main()
