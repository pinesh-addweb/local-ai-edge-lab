"""Offline tests for the chat server helpers (no Ollama needed)."""
import os, sys, unittest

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


if __name__ == "__main__":
    unittest.main()
