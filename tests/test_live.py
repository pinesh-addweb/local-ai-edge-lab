"""Live answers (weather, currency, crypto, time), recent-only web search, automatic internet. No network."""
import os, sys, unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pi-server"))
import live, web  # noqa: E402

GEO = {"results": [{"name": "Pune", "admin1": "Maharashtra", "country": "India", "latitude": 18.5, "longitude": 73.8,
                    "timezone": "Asia/Kolkata"}]}
FORECAST = {"timezone_abbreviation": "GMT+5:30", "utc_offset_seconds": 19800,
            "current": {"time": "2026-12-08T19:30", "temperature_2m": 27.9, "apparent_temperature": 28.4,
                        "relative_humidity_2m": 41, "weather_code": 0, "wind_speed_10m": 4.2, "precipitation": 0},
            "daily": {"time": ["2026-12-08", "2026-12-09", "2026-12-10"], "temperature_2m_max": [33, 32, 31],
                      "temperature_2m_min": [19, 18, 18], "precipitation_probability_max": [0, 40, 10],
                      "weather_code": [0, 61, 2]}}


def fake_json(url):
    if "geocoding" in url:
        return GEO
    if "forecast" in url:
        return FORECAST
    if "frankfurter" in url:
        return {"amount": 1.0, "base": "USD", "date": "2026-12-07", "rates": {"INR": 92.73}}
    if "coingecko" in url:
        return {"bitcoin": {"usd": 47648, "inr": 4411626, "usd_24h_change": 2.07, "last_updated_at": 1796738592}}
    raise AssertionError(url)


class DetectTest(unittest.TestCase):
    def setUp(self):
        self.e = mock.patch.dict(os.environ, {"LIVE_CURRENCY": "INR", "LIVE": "1", "LIVE_CITY": ""}); self.e.start()

    def tearDown(self):
        self.e.stop()

    def test_kinds(self):
        cases = {"weather in Pune tomorrow?": ("weather", "Pune"), "Ahmedabad weather": ("weather", "Ahmedabad"),
                 "will it rain tomorrow in New Delhi": ("weather", "New Delhi"),
                 "what time is it in London": ("time", "London"), "what is the date?": ("time", None),
                 "convert 100 usd to inr": ("currency", "USD", "INR", 100.0),
                 "dollar rate today": ("currency", "USD", "INR", 1.0),
                 "how much is 5k aed in rupees": ("currency", "AED", "INR", 5000.0),
                 "bitcoin price": ("crypto", "bitcoin"), "euro to rupees": ("currency", "EUR", "INR", 1.0)}
        for q, want in cases.items():
            self.assertEqual(live.detect(q), want, q)

    def test_ordinary_questions_are_not_live(self):
        for q in ["what date is the deadline in the policy", "who won the match today",
                  "What is the minimum password length?", "What is the capital of Australia?", "I won the bet"]:
            self.assertIsNone(live.detect(q), q)

    def test_off_switch(self):
        with mock.patch.dict(os.environ, {"LIVE": "0"}):
            self.assertIsNone(live.detect("bitcoin price"))


class LookupTest(unittest.TestCase):
    def setUp(self):
        live._cache.clear()
        self.p = mock.patch.object(live, "_json", fake_json); self.p.start()
        self.e = mock.patch.dict(os.environ, {"LIVE_CURRENCY": "INR", "LIVE_CITY": ""}); self.e.start()

    def tearDown(self):
        self.p.stop(); self.e.stop()

    def test_weather_has_exact_numbers_and_time(self):
        r = live.lookup("weather in Pune tomorrow?")
        self.assertIn("Weather in Pune, Maharashtra, India", r["answer"])
        self.assertIn("28 °C", r["answer"])
        self.assertIn("Tomorrow: 18–32 °C, light rain, rain chance 40%", r["answer"])
        self.assertTrue(r["asof"].startswith("2026-12-08 19:30"))
        self.assertFalse(r["think"])                                     # plain lookup: answered without the model

    def test_advice_goes_to_the_model(self):
        self.assertTrue(live.lookup("should I carry an umbrella in Pune tomorrow")["think"])

    def test_no_city_asks_for_one(self):
        self.assertIn("Which city?", live.lookup("what's the weather like today")["answer"])

    def test_currency_and_crypto(self):
        self.assertIn("100.00 USD = 9,273.00 INR", live.lookup("convert 100 usd to inr")["answer"])
        r = live.lookup("bitcoin price")
        self.assertIn("4,411,626 INR", r["answer"]); self.assertIn("+2.1%", r["answer"])
        self.assertIn("coingecko.com/en/coins/bitcoin", r["source"])

    def test_clock_sends_nothing(self):
        with mock.patch.object(live, "_json", side_effect=AssertionError("network used")):
            self.assertIn("this computer's clock", live.lookup("what is the date?")["answer"])


class FreshWebTest(unittest.TestCase):
    def test_recency_and_needs_web(self):
        self.assertEqual(web.recency("gold price today"), "day")
        self.assertEqual(web.recency("latest iphone model"), "week")
        self.assertIsNone(web.recency("capital of australia"))
        self.assertTrue(web.needs_web("gold rate in Surat"))
        self.assertTrue(web.needs_web("latest Python version"))
        self.assertFalse(web.needs_web("What is the minimum password length in the IT security policy?"))

    def test_recent_first_then_older_marked(self):
        calls = []
        def search(q, n=3, news=False, time_range=None):
            calls.append(time_range)
            return [] if time_range else [{"title": "Gold rate Surat", "url": "https://g.example", "snippet": "Gold rate in Surat is 7,000."}]
        with mock.patch.object(web, "search", search):
            ctx, results = web.context("gold rate in Surat today")
        self.assertEqual(calls, ["day", None])
        self.assertTrue(results[0]["older"])


class HeadlinesTest(unittest.TestCase):
    def test_plain_news_lists_headlines_once(self):
        res = [{"title": "Big storm hits coast", "url": "https://a.example/1", "snippet": "Our newsletter..."},
               {"title": "Big storm hits coast!", "url": "https://b.example/1", "snippet": ""},
               {"title": "Team wins final", "url": "https://c.example/2", "snippet": ""}]
        with mock.patch.object(web, "search", return_value=res):
            self.assertEqual([r["url"] for r in web.headlines("top 5 news today")], ["https://a.example/1", "https://c.example/2"])
            self.assertEqual(len(web.headlines("top 1 news")), 1)
            self.assertEqual(web.headlines("why is the storm news important"), [])   # needs the model
            self.assertEqual(web.headlines("capital of australia"), [])


class ServerLiveTest(unittest.TestCase):
    def test_auto_web_only_when_docs_found_nothing(self):
        import server
        with mock.patch.object(server.rag, "context", return_value=("[1] doc text", [{"src": "policy.md"}])), \
                mock.patch.object(server.web, "context", side_effect=AssertionError("web used")):
            ctx, sources, _, info = server.build_context("latest password policy", True, False, auto_web=True)
        self.assertEqual(sources, ["policy.md"]); self.assertNotIn("auto", info)
        with mock.patch.object(server.rag, "context", return_value=(None, [])), mock.patch.object(server.rag, "_load", return_value=True), \
                mock.patch.object(server.web, "context", return_value=("[1] (web: x)\nnews", [{"url": "https://n.example", "snippet": "news"}])):
            ctx, sources, _, info = server.build_context("latest news", True, False, auto_web=True)
        self.assertTrue(info["auto"]); self.assertIn("https://n.example", sources); self.assertIn("asof", info)


if __name__ == "__main__":
    unittest.main()
