"""Offline unit tests for pi-server/web.py (network is mocked)."""
import json, os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pi-server"))
import web  # noqa: E402


class WebTest(unittest.TestCase):
    def setUp(self):
        self._get, self._provider = web._get, web.PROVIDER
        web._search_cached.cache_clear()

    def tearDown(self):
        web._get, web.PROVIDER = self._get, self._provider
        web._search_cached.cache_clear()

    def test_wikipedia_parsing(self):
        data = {"query": {"pages": {
            "2": {"index": 2, "title": "Orange Pi", "extract": "Orange Pi is a board."},
            "1": {"index": 1, "title": "Raspberry Pi", "extract": "The Raspberry Pi is a computer."},
            "3": {"index": 3, "title": "Empty", "extract": ""}}}}
        out = web.parse_wikipedia(data, "en")
        self.assertEqual([r["title"] for r in out], ["Raspberry Pi", "Orange Pi"])  # sorted, empty dropped
        self.assertEqual(out[0]["url"], "https://en.wikipedia.org/wiki/Raspberry_Pi")

    def test_searxng_mapping(self):
        web.PROVIDER = "searxng"
        web._get = lambda url, data=None: json.dumps({"results": [
            {"title": "Buy a Raspberry Pi 5", "url": "https://example.org/pi5", "content": "Pi 5 8GB costs $80."}]})
        r = web.search("raspberry pi 5 price")
        self.assertEqual(r[0]["url"], "https://example.org/pi5")
        self.assertIn("$80", r[0]["snippet"])

    def test_off_topic_results_dropped(self):
        web.PROVIDER = "searxng"
        web._get = lambda url, data=None: json.dumps({"results": [
            {"title": "Gaming controller", "url": "https://a.example", "content": "RGB wireless gamepad."},
            {"title": "Lumora R2 warranty", "url": "https://b.example", "content": "Lumora R2 battery warranty is 6 months in the USA."}]})
        ctx, results = web.context("Lumora R2 battery warranty USA", start=3)
        self.assertNotIn("gamepad", ctx)
        self.assertIn("[3] (web: Lumora R2 warranty", ctx)  # numbering continues after doc chunks

    def test_failure_is_readable(self):
        web.PROVIDER = "searxng"
        def boom(url, data=None):
            raise OSError("connection refused")
        web._get = boom
        with self.assertRaisesRegex(RuntimeError, "searxng.*connection refused"):
            web.search("anything")

    def test_query_cleaning(self):
        self.assertEqual(web.clean_query("use internet and let me knnow todays date?"), "todays date?")
        self.assertEqual(web.clean_query("Please search the web for raspberry pi 5 price"), "raspberry pi 5 price")
        self.assertEqual(web.clean_query("raspberry pi"), "raspberry pi")

    def test_unknown_provider(self):
        web.PROVIDER = "bogus"
        with self.assertRaisesRegex(RuntimeError, "Unknown WEB_SEARCH"):
            web.search("x")


if __name__ == "__main__":
    unittest.main()
