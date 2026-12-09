"""Offline tests for make fit (no Ollama needed): RAM fit, question filter, answer check, winner, .env update."""
import os, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "pi-server"))
import fit  # noqa: E402
import eval_models as ev  # noqa: E402


def row(model, score, refusals="3/3", first=5.0, avg=8.0):
    return dict(model=model, score=score, refusals=refusals, first_word_s=first, avg_total_s=avg)


class FitTest(unittest.TestCase):
    def test_fits_uses_ram_guard_rule(self):
        # 1.4 GB model needs ~1760 MB; with 700 MB kept free it needs ~2460 MB available
        self.assertTrue(fit.fits(1.4e9, 2500, min_free=700))
        self.assertFalse(fit.fits(1.4e9, 2400, min_free=700))

    def test_plan_models(self):
        installed = {"big:7b": 4.7e9, "qwen3:1.7b": 1.4e9, "qwen3.5:0.8b": 1.3e9}
        test, pull, big = fit.plan_models(installed, 3000)
        self.assertEqual(test, ["qwen3.5:0.8b", "qwen3:1.7b"])   # smallest first
        self.assertEqual(big, ["big:7b"])
        self.assertIn("qwen3:0.6b", pull)
        self.assertNotIn("qwen3:1.7b", pull)                     # already installed
        self.assertNotIn("qwen3:4b", pull)                       # does not fit in 3000 MB
        test, pull, _ = fit.plan_models(installed, 3000, wanted=["qwen3:1.7b", "new:1b"])
        self.assertEqual((test, pull), (["qwen3:1.7b"], ["new:1b"]))

    def test_good_pair_keeps_only_grounded_questions(self):
        text = "Error E04: battery too hot. Let the robot cool for 30 minutes below 35 °C."
        self.assertTrue(fit.good_pair("How long should the robot cool after error E04?", "30 minutes", text))
        self.assertFalse(fit.good_pair("How long should it cool?", "2 hours", text))            # not in text
        self.assertFalse(fit.good_pair("Does it cool for 30 minutes after E04?", "30 minutes", text))  # given away
        self.assertFalse(fit.good_pair("Why?", "30 minutes", text))                               # too short
        self.assertFalse(fit.good_pair("How long should the robot cool after error E04?", "30 minutes", text,
                                       seen={"how long should the robot cool after error e04?"}))  # duplicate

    def test_parse_pair(self):
        self.assertEqual(fit._parse_pair('ok {"question": "Q?", "answer": "A"} '), ("Q?", "A"))
        self.assertEqual(fit._parse_pair("no json"), (None, None))

    def test_judge_expected_answer(self):
        item = {"q": "How long?", "answer": "30 minutes"}
        self.assertTrue(ev.judge(item, "Let it cool for 30 minutes [1]."))
        self.assertFalse(ev.judge(item, "Let it cool for 2 hours."))
        self.assertFalse(ev.judge(item, "I don't find that in your documents."))
        dated = {"q": "When?", "answer": "2026-09-10"}
        self.assertTrue(ev.judge(dated, "Firmware 3.2.0 was released on September 10, 2026 [1]."))
        self.assertTrue(ev.judge(dated, "On 10 Sept 2026."))
        self.assertFalse(ev.judge(dated, "On 9 October 2026."))
        self.assertTrue(ev.judge({"q": "When?", "answer": "28 November 2026"}, "The ticket is dated 2026-11-28."))

    def test_pick_chunks_spreads_over_files(self):
        items = [{"src": s, "text": "x" * 200 + str(i)} for s in ("a.md", "b.md", "c.md") for i in range(5)]
        items.append({"src": "d.md", "text": "tiny"})
        picked = fit.pick_chunks(items, 6)
        self.assertEqual(sorted(p["src"] for p in picked), ["a.md", "a.md", "b.md", "b.md", "c.md", "c.md"])

    def test_winner_fast_honest_and_close_to_best(self):
        rows = [row("big", 95, avg=20), row("small", 92, avg=6), row("liar", 97, refusals="1/3", avg=4)]
        self.assertEqual(fit.pick_winner(rows)["model"], "small")      # liar invents answers; big is slower
        self.assertEqual(fit.pick_winner(rows, tolerance=0)["model"], "big")
        slow = [row("slow", 99, first=80), row("ok", 80, first=10)]
        self.assertEqual(fit.pick_winner(slow, max_wait=40)["model"], "ok")
        self.assertIsNone(fit.pick_winner([]))

    def test_save_env_sets_model_and_keeps_backup(self):
        with tempfile.TemporaryDirectory() as d:
            env = os.path.join(d, ".env")
            with open(env, "w") as f:
                f.write('MODELS="qwen3.5:0.8b"\nMODEL=qwen3.5:0.8b\nPORT=8080\n')
            old = fit.ROOT
            fit.ROOT = d
            try:
                fit.save_env("qwen3:1.7b")
            finally:
                fit.ROOT = old
            with open(env) as f:
                text = f.read()
            with open(env + ".bak") as f:
                backup = f.read()
            self.assertIn("MODEL=qwen3:1.7b\n", text)
            self.assertIn('MODELS="qwen3:1.7b qwen3.5:0.8b"', text)
            self.assertIn("PORT=8080", text)
            self.assertIn("MODEL=qwen3.5:0.8b", backup)

    def test_save_env_files_are_private(self):
        with tempfile.TemporaryDirectory() as d:
            env = os.path.join(d, ".env")
            with open(env, "w") as f:
                f.write("MODEL=a\nMAIL_PASSWORD=x\n")
            os.chmod(env, 0o644)
            with open(env + ".bak", "w") as f:
                f.write("old\n")
            os.chmod(env + ".bak", 0o664)  # an older backup readable by others
            old = fit.ROOT
            fit.ROOT = d
            try:
                fit.save_env("b")
            finally:
                fit.ROOT = old
            for p in (env, env + ".bak"):
                self.assertEqual(os.stat(p).st_mode & 0o777, 0o600, p)
            self.assertFalse(os.path.exists(env + ".tmp"))

    def test_fit_does_not_load_the_server(self):
        import subprocess
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        code = ("import sys; sys.path[:0] = ['pi-server', 'scripts']; import fit; "
                "assert 'server' not in sys.modules, 'fit loaded server.py'")
        r = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(fit.ram_need_mb(1e9), 1300)


if __name__ == "__main__":
    unittest.main()
