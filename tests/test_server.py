"""Offline tests for the chat server helpers (no Ollama needed)."""
import os, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pi-server"))
import server  # noqa: E402


class ServerTest(unittest.TestCase):
    def test_follow_up_detection(self):
        # follow-ups get the previous Q+A; new questions are sent alone (small models mix them up)
        for q in ["Why does it overheat?", "and in 2020?", "What about the R3?", "Tell me more"]:
            self.assertTrue(server.is_follow_up(q), q)
        for q in ["What is the capital of Australia?", "What is the fax number of the Antarctica office?",
                  "What is the minimum password length in the IT security policy?"]:
            self.assertFalse(server.is_follow_up(q), q)

    def test_ram_need(self):
        self.assertEqual(server.ram_need_mb(1e9), 1300)

    def test_ram_check_uses_real_loaded_size_and_counts_unloads(self):
        # qwen3.5:0.8b: 1.32 GB on disk (image weights), 545 MB once loaded for text
        tags = {"models": [{"name": "small", "size": 1322e6}, {"name": "big", "size": 1359e6}, {"name": "embed", "size": 274e6}]}
        def fake(path):
            return {"/api/tags": tags, "/api/ps": {"models": self.ps}}[path]
        with tempfile.TemporaryDirectory() as d, mock.patch.object(server.llm, "_SIZES_FILE", os.path.join(d, "r.json")), \
                mock.patch.object(server.llm, "ollama_json", fake), mock.patch.object(server.llm, "mem_available_mb", lambda: 1600), \
                mock.patch.dict(os.environ, {"OLLAMA_MAX_LOADED_MODELS": "2"}):
            self.ps = [{"name": "small", "size": 545e6}]
            self.assertIsNone(server.ram_check("small"))           # loaded: always fine, size remembered
            self.ps = [{"name": "big", "size": 1500e6}]
            self.assertIsNone(server.ram_check("small"))           # 777 MB needed, not ~1670 from disk size
            self.ps = [{"name": "big", "size": 1500e6}, {"name": "embed", "size": 389e6}]
            with mock.patch.object(server.llm, "mem_available_mb", lambda: 1100):
                self.assertIsNone(server.ram_check("small"))       # Ollama unloads one model to make room
            with mock.patch.object(server.llm, "mem_available_mb", lambda: 300):
                self.assertIn("Not enough free RAM", server.ram_check("small"))

    def test_json_call_survives_ollama_being_off(self):
        with mock.patch.object(server.llm, "ollama_json", side_effect=OSError("refused")):
            self.assertIsNone(server.llm.json_call("small", "s", "u"))

    def test_small_talk_gets_an_instant_friendly_reply(self):
        for q in ["Hi", "hiii", "Hello!", "hey there", "hi how are you?", "how are you", "thanks", "bye"]:
            self.assertTrue(server.small_talk(q), q)
        self.assertIn("How may I help you", server.small_talk("Hi"))
        self.assertTrue(server.small_talk("good evening").startswith("Good evening!"))
        for q in ["Hi, what is the password length?", "hire a developer", "hello world program in python",
                  "What is the capital of Australia?"]:
            self.assertIsNone(server.small_talk(q), q)


if __name__ == "__main__":
    unittest.main()
