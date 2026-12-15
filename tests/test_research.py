"""Notes to yourself, official facts, stock detection, number fact check. No network, no model."""
import json, os, sys, tempfile, time, unittest, urllib.parse
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pi-server"))
import live, notes, official, server  # noqa: E402


class NotesTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.e = mock.patch.dict(os.environ, {"TODAY_NOTES": os.path.join(self.d.name, "n.md")}); self.e.start()

    def tearDown(self):
        self.e.stop(); self.d.cleanup()

    def test_parse(self):
        self.assertEqual(notes.parse("note: call the bank"), ("add", "call the bank"))
        self.assertEqual(notes.parse("send to myself: buy milk"), ("add", "buy milk"))
        self.assertEqual(notes.parse("remember to renew the domain"), ("add", "renew the domain"))
        self.assertEqual(notes.parse("remind me to pay rent"), ("add", "pay rent"))
        self.assertEqual(notes.parse("show my notes"), ("list", None))
        for q in ["send sam: hi", "What is a note in music?", "remember what I said?", "take note of this", "notes"]:
            self.assertIsNone(notes.parse(q), q)

    def test_saved_privately_and_listed(self):
        self.assertIn("no notes yet", notes.reply("list"))
        self.assertIn("Saved to your notes", notes.reply("add", "call the bank"))
        notes.reply("add", "renew the domain")
        self.assertEqual(oct(os.stat(os.environ["TODAY_NOTES"]).st_mode & 0o777), "0o600")
        out = notes.reply("list")
        self.assertIn("1. call the bank", out); self.assertIn("2. renew the domain", out)
        self.assertNotIn("_(", out)


class OfficialTest(unittest.TestCase):
    def setUp(self):
        official._cache.clear()

    def fake(self, url, seconds=3600):
        if "endoflife.date/api/drupal" in url:
            return json.dumps([{"cycle": "11.4", "latest": "11.4.14", "latestReleaseDate": "2026-11-25",
                                "support": "2027-01-01", "eol": "2027-04-21"}])
        if "release-history/webform" in url:
            return ("<project><title>Webform</title><releases><release><version>6.4.0-beta1</version><status>published"
                    "</status><date>1790000000</date></release><release><version>6.3.1</version><status>published</status>"
                    "<core_compatibility>^10.3 || ^11.0</core_compatibility><date>1790000000</date></release></releases></project>")
        raise OSError("not found")

    def test_drupal_versions_and_module(self):
        with mock.patch.object(official, "_get", self.fake):
            lines, src = official.facts("Drupal 11 custom module using the webform module")
        self.assertIn("Drupal 11.4: latest 11.4.14 (2026-11-25); active support until 2027-01-01; "
                      "security support until 2027-04-21", lines)
        self.assertTrue(any("Webform (webform): latest stable 6.3.1" in l and "^10.3 || ^11.0" in l for l in lines))
        self.assertEqual(src, ["https://endoflife.date/drupal", "https://www.drupal.org/project/webform"])

    def test_nothing_for_ordinary_questions(self):
        with mock.patch.object(official, "_get", side_effect=AssertionError("network used")):
            self.assertEqual(official.facts("What is the capital of Australia?"), ([], []))
        self.assertEqual(official.topic_sites("drupal 11 hook_form_alter"), ["new.drupal.org", "www.drupal.org", "api.drupal.org"])
        self.assertEqual(official.topic_sites("react useEffect cleanup")[0], "react.dev")
        self.assertIsNone(official.topic_site("capital of australia"))


class StockTest(unittest.TestCase):
    def test_detect(self):
        with mock.patch.dict(os.environ, {"LIVE": "1"}):
            self.assertEqual(live.detect("reliance share price"), ("stock", "reliance"))
            self.assertEqual(live.detect("TCS stock analysis"), ("stock", "TCS"))
            self.assertEqual(live.detect("sensex today"), ("stock", "sensex"))
            self.assertEqual(live.detect("nifty 50 trend"), ("stock", "nifty 50"))
            self.assertIsNone(live.detect("how do I share a file in Drupal"))


class StockLogicTest(unittest.TestCase):
    def test_wrong_above_below_statements_are_caught(self):
        L = {"price": 1249.0, "50-day": 1119.86, "200-day": 1158.58, "52-week high": 1728.0, "52-week low": 980.4}
        a = ("It is below its 52-week high [1]. The price is above the 50-day moving average but below the 200-day one. "
             "Shares trade well below their 52-week low. The 50-day moving average is above the 200-day line. "
             "The 50-day is below the 200-day.")
        wrong = live.check_levels(a, L)
        self.assertEqual(len(wrong), 3, wrong)
        self.assertTrue(any("below the 52-week low" in w for w in wrong))
        self.assertEqual(live.check_levels("It trades above its 200-day average and below its 52-week high.", L), [])


class FollowUpTest(unittest.TestCase):
    def test_follow_ups_get_the_previous_subject(self):
        def chat(prev, q):
            return [{"role": "user", "content": prev}, {"role": "assistant", "content": "..."}, {"role": "user", "content": q}]
        cases = [("let me know about Canara Bank stocks analiysis", "what about its target price?",
                  "Canara Bank stock: what about its target price?"),
                 ("let me know about Canara Bank stocks analiysis", "and TCS?", "let me know about TCS stocks analiysis"),
                 ("weather in Pune today", "and tomorrow?", "weather in Pune tomorrow"),
                 ("weather in Pune today", "what about Mumbai?", "weather in Mumbai today"),
                 ("What is the latest Drupal 11 version?", "and React?", "What is the latest React version?"),
                 ("what time is it in London", "and Tokyo?", "what time is it in Tokyo"),
                 ("reliance share price", "What is the capital of Australia?", "What is the capital of Australia?"),
                 ("Hi", "and TCS?", "and TCS?"),
                 ("TCS stock analysis", "HDFC Bank share price", "HDFC Bank share price")]
        with mock.patch.dict(os.environ, {"LIVE": "1"}):
            for prev, q, want in cases:
                self.assertEqual(server.resolve_follow_up(q, chat(prev, q)), want, q)
        h = []
        for q, want in [("Canara Bank share price", "Canara Bank share price"),
                        ("what about its target price?", "Canara Bank stock: what about its target price?"),
                        ("and TCS?", "TCS stock: what about its target price?"), ("and Infosys?", "Infosys stock: what about its target price?")]:
            h.append({"role": "user", "content": q})
            self.assertEqual(server.resolve_follow_up(q, h), want)       # chains of follow-ups keep the subject
            h.append({"role": "assistant", "content": "**X (X.NS): 1 INR**\n- 52-week range: 1 – 2 INR"})
        self.assertTrue(server.LIVE_CARD.search(h[-1]["content"]))


class FactCheckTest(unittest.TestCase):
    def test_numbers_outside_code_must_be_in_sources(self):
        ctx = "[1] (official)\nDrupal 11.4: latest 11.4.14 (2026-11-25)\n[2] (web: x)\nPrice 1,310.20 INR"
        r = server.check_numbers("Drupal 11.4.14 [1] costs 1310.20 INR [2], or 12 items [3].\n```php\n$x = 99;\n```", ctx)
        self.assertEqual(r["missing"], ["12"]); self.assertEqual(r["bad_cites"], [3])
        self.assertEqual(server.check_numbers("All good [1].", ctx), {"checked": 0, "missing": [], "bad_cites": []})


    def test_council_checks_fact_sentences_against_cited_sources(self):
        a = ("Infosys trades at 1,251.60 INR [1]. It is 27.8% below the 52-week high [1].\n```php\n$x = 1;\n```\n"
             "Not financial advice.")
        self.assertEqual(server.claims(a), ["Infosys trades at 1,251.60 INR [1].", "It is 27.8% below the 52-week high [1]."])
        replies = iter(['{"supported": true}', '{"supported": false}'])
        class R:
            def __init__(self): self.body = json.dumps({"message": {"content": next(replies)}}).encode()
            def read(self, *a): return self.body
            def __enter__(self): return self
            def __exit__(self, *a): pass
        seen = []
        with mock.patch.object(server.checks, "with_think_fallback", lambda body: seen.append(body) or R()):
            r = server.council_review(a, [{"role": "user", "content": "CONTEXT: [1] price 1,251.60"}], "m")
        self.assertEqual((r["verdict"], r["checked"], r["issues"]), ("issues", 2, ["It is 27.8% below the 52-week high."]))
        # same conversation: the answer's prompt first (cached by Ollama), then the answer, then the claim
        self.assertEqual(seen[0]["messages"][0]["content"], "CONTEXT: [1] price 1,251.60")
        self.assertEqual(seen[0]["messages"][1], {"role": "assistant", "content": a})


class MoversTest(unittest.TestCase):
    def test_detect(self):
        k = live.detect("in india sticks todays best gaine stocsk?")
        self.assertEqual((k[0], k[3], k[4]), ("movers", False, 5))
        k = live.detect("top 10 losers in nifty midcap today")
        self.assertEqual((k[1], k[3], k[4]), ("Nifty Midcap 100", True, 10))
        self.assertIsNone(live.movers_kind("how do I share a file"))
        self.assertIsNone(live.movers_kind("top gainers on nasdaq today"))  # other markets: web search
        self.assertEqual(live.detect("TCS share price")[0], "stock")

    def test_ranked_card(self):
        def fake(url, seconds):
            syms = urllib.parse.unquote(url.split("symbols=")[1]).split(",")
            return {"spark": {"result": [{"symbol": x, "response": [{"meta": {
                "symbol": x, "longName": x[:-3] + " Ltd", "regularMarketPrice": 100 + i,
                "regularMarketChangePercent": i - 3.0, "regularMarketTime": 1_700_000_000}}]} for i, x in enumerate(syms)]}}
        with mock.patch.object(live, "_members", return_value=["AAA", "BBB", "CCC", "DDD"]), \
                mock.patch.object(live, "_cached", side_effect=fake):
            r = live.movers("Nifty 50", ["nifty50"], losers=False, n=2)
            self.assertIn("1. DDD Ltd (DDD): 103.00 INR, **+0.00%**", r["answer"])
            self.assertIn("2. CCC Ltd (CCC)", r["answer"])
            self.assertIn("not financial advice", r["answer"].lower())
            self.assertIn("1. AAA Ltd (AAA)", live.movers("Nifty 50", ["nifty50"], losers=True, n=2)["answer"])

    def test_follow_up(self):
        msgs = [{"role": "user", "content": "todays top gainers stocks in india"}, {"role": "assistant", "content": "…"},
                {"role": "user", "content": "deep check please and give the list top 10"}]
        out = server.resolve_follow_up(msgs[-1]["content"], msgs)
        k = live.detect(out)
        self.assertEqual((k[0], k[4]), ("movers", 10))


class HonestyTest(unittest.TestCase):
    def test_future_results(self):
        nxt = time.localtime().tm_year + 3
        self.assertIn("hasn't happened yet", server.future_result(f"Who won the FIFA World Cup {nxt}?"))
        self.assertIsNone(server.future_result(f"who will host the world cup {nxt}"))
        self.assertIsNone(server.future_result("Who won the World Cup 2022?"))


if __name__ == "__main__":
    unittest.main()
