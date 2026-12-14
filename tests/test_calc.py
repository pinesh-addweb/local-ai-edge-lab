"""Exact maths in code (pi-server/calc.py): no Ollama needed."""
import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pi-server"))
import calc  # noqa: E402
import server  # noqa: E402


def first(q, prev=()):
    r = calc.answer(q, prev)
    return r and r["answer"]


class MoneyTest(unittest.TestCase):
    def test_fd_chat_from_the_screenshot(self):
        # the chat the model got wrong (fuel, litres, MPs' allowances): every turn now exact
        chat = ["50L in FD 6.75 % let me know yearly", "50 lakh not 50 litir", "50 lakha  6.75% how amy yearly?",
                "If you invest ₹50 lakh (₹50,00,000) in an FD at 6.75% annual interest:", "per month?",
                "check above chat and answer based on that please\nwe talking about \"If you invest ₹50 lakh "
                "(₹50,00,000) in an FD at 6.75% annual interest:\" and i ask for per month"]
        for i, q in enumerate(chat):
            a = first(q, chat[:i])
            self.assertIn("₹3,37,500", a, q)          # 50,00,000 × 6.75% = 3,37,500 a year (simple)
            self.assertIn("₹28,125", a, q)            # per month
            self.assertIn("₹50,00,000", a, q)
        self.assertIn("**₹28,125 a month**", first("per month?", chat[:4]))
        self.assertIn("**₹3,37,500 a year**", first(chat[0]))
        self.assertIn("quarter", first(chat[0]))     # cumulative FD: quarterly compounding shown too

    def test_compound_and_simple(self):
        a = first("1 crore at 7% compound interest for 5 years compounded monthly")
        self.assertIn("₹1,41,76,252.60", a)           # 1e7 × (1 + 0.07/12)^60
        self.assertNotIn("Simple interest", a)
        a = first("simple interest on 10000 at 5% for 3 years")
        self.assertIn("1,500", a)
        self.assertNotIn("Compound", a)

    def test_emi_and_sip(self):
        self.assertIn("₹26,034.7", first("home loan 30 lakh at 8.5% for 20 years emi"))
        self.assertIn("₹23,23,390", first("SIP 10000 per month 12% for 10 years"))

    def test_amounts(self):
        for q, want in [("₹50,00,000 FD 7%", 5e6), ("2 cr FD at 7%", 2e7), ("10k deposit at 5%", 1e4),
                        ("50L FD 7%", 5e6), ("Rs. 1,50,000 interest 6%", 1.5e5)]:
            self.assertEqual(calc.money_params(q)["principal"], want, q)
        self.assertNotIn("principal", calc.money_params("Is a 50L tank enough for 3 days?"))  # litres

    def test_follow_ups_and_non_sums(self):
        chat = ["10 lakh FD at 7%"]
        self.assertIn("3 years", first("what about for 3 years?", chat))
        self.assertIsNone(first("and SBI FD rates today?", chat))           # a web question
        self.assertIsNone(first("which bank has the best FD rate per year", chat))
        self.assertIn("**12**", first("what's 15 % of 80?", chat))          # plain maths stays plain
        self.assertIsNone(first("per month?", ["What is the capital of Australia?"]))


class MathsTest(unittest.TestCase):
    def test_arithmetic(self):
        for q, want in [("what is 23*45+12", "1,047"), ("(12+3)^2/5", "45"), ("5!", "120"), ("what is 2 x 3", "**6**"),
                        ("2(3+4)", "14"), ("0.1+0.2", "**0.3**"), ("square root of 81", "**9**"), ("10 mod 3", "**1**"),
                        ("sqrt(144) + 2 times 3", "**18**"), ("2^3^2", "512"), ("-5 + 3", "**-2**")]:
            self.assertIn(want, first(q), q)

    def test_percent(self):
        for q, want in [("15% of 2000", "**300**"), ("30 is what % of 200", "**15%**"), ("increase 500 by 10%", "**550**"),
                        ("18% gst on 1000", "Total 1,180"), ("20% off 1500", "You pay 1,200"),
                        ("percentage change from 80 to 100", "**25%** increase")]:
            self.assertIn(want, first(q), q)

    def test_equations(self):
        self.assertIn("x = 4", first("solve 2x + 3 = 11"))
        a = first("x^2 - 5x + 6 = 0")
        self.assertIn("x = 3", a)
        self.assertIn("x = 2", a)
        self.assertIn("No real solution", first("x^2 + 1 = 0"))

    def test_safe(self):
        for q in ["2**99999", "__import__('os').system('id')", "().__class__", "factorial(100000)"]:
            self.assertIsNone(first(q), q)
        with self.assertRaises(ValueError):
            calc.evaluate("open('x')")

    def test_not_maths(self):
        for q in ["What is the capital of Australia?", "What should I do when the robot shows error E04?",
                  "how are you", "Hello!", "What is the minimum password length in the IT security policy?"]:
            self.assertIsNone(first(q), q)

    def test_word_problem(self):
        self.assertTrue(calc.is_word_problem("A train covers 120 km in 1.5 hours. What is its speed?"))
        self.assertFalse(calc.is_word_problem("What is the capital of Australia?"))
        a = calc.word_problem_answer('{"formula": "speed = distance / time", "expression": "120 / 1.5", '
                                     '"unit": "km/h", "answer_is": "speed"}')
        self.assertIn("**80 km/h** (speed)", a)
        b = calc.word_problem_answer('{"formula": "profit % = (sell - cost) / cost * 100", '
                                     '"expression": "(15000 - 12000) / 12000 * 100", "unit": "", "answer_is": "profit"}')
        self.assertIn("**25%** (profit)", b)
        self.assertIn("speed = distance / time", a)
        self.assertIsNone(calc.word_problem_answer('{"expression": "import os"}'))
        self.assertIsNone(calc.word_problem_answer('{"expression": ""}'))
        self.assertIsNone(calc.word_problem_answer("not json"))


class SearchFollowUpTest(unittest.TestCase):
    def test_follow_up_search_keeps_the_topic(self):
        msgs = [{"role": "user", "content": "Canara Bank FD rates for seniors"},
                {"role": "assistant", "content": "…"}, {"role": "user", "content": "and per month?"}]
        self.assertEqual(server.search_topic("and per month?", msgs), "Canara Bank FD rates for seniors and per month?")
        msgs[-1]["content"] = "What is the capital of Australia?"
        self.assertEqual(server.search_topic("What is the capital of Australia?", msgs), "What is the capital of Australia?")

    def test_off_topic_sources(self):
        ctx = "[1] The Constituency Allowance for MPs is ₹87,000 per month, office allowance ₹75,000."
        self.assertFalse(server.on_topic("50L in FD 6.75 % let me know yearly per month?", ctx))
        self.assertTrue(server.on_topic("allowance for MPs per month", ctx))


if __name__ == "__main__":
    unittest.main()
