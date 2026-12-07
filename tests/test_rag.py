"""Offline unit tests for pi-server/rag.py (no Ollama needed): python3 -m unittest discover -s tests"""
import contextlib, io, json, os, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pi-server"))
import rag  # noqa: E402

WORDS = ["wifi", "password", "deploy", "staging", "light", "meeting", "heating", "esp32", "server", "room"]


def fake_embed(texts, prefix):
    """Deterministic bag-of-words vectors so search can be tested without a model."""
    return [[float(t.lower().count(w)) + 0.01 for w in WORDS] for t in texts]


class RagTest(unittest.TestCase):
    def setUp(self):
        self._embed = rag.embed
        rag.embed = fake_embed
        self.tmp = tempfile.TemporaryDirectory()
        self.docs = os.path.join(self.tmp.name, "docs")
        os.makedirs(self.docs)
        self._docs, self._index = rag.DOCS, rag.INDEX
        rag.DOCS, rag.INDEX = self.docs, os.path.join(self.tmp.name, "index.json")
        rag._cache.update(mtime=None, items=[])
        self._quiet = contextlib.redirect_stdout(io.StringIO())  # hide index progress output
        self._quiet.__enter__()

    def tearDown(self):
        self._quiet.__exit__(None, None, None)
        rag.embed, rag.DOCS, rag.INDEX = self._embed, self._docs, self._index
        rag._cache.update(mtime=None, items=[])
        self.tmp.cleanup()

    def write(self, rel, text):
        p = os.path.join(self.docs, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(text)
        return p

    # ── chunking ──
    def test_chunks_carry_heading_and_respect_size(self):
        text = "# Guide\n\n## Wi-Fi\n\n" + "\n\n".join(f"Paragraph {i} about wifi password." * 3 for i in range(20))
        out = rag.chunks(text)
        self.assertGreater(len(out), 1)
        for c in out:
            self.assertTrue(c.startswith("## Guide > Wi-Fi"), c[:40])
            self.assertLess(len(c), rag.CHUNK + 200)

    def test_code_fence_kept_whole(self):
        code = "```bash\nmake setup\n\nmake start\n```"
        out = rag.chunks("## Install\n\nRun this:\n\n" + code)
        self.assertTrue(any(code in c for c in out), out)

    def test_long_block_is_split(self):
        out = rag.chunks("x" * (rag.CHUNK * 3))
        self.assertGreaterEqual(len(out), 3)

    # ── indexing ──
    def test_index_skips_secrets(self):
        self.write("faq.md", "## Deploy\n\nDeploy to staging first, then production.")
        self.write("credentials/env.md", "db password is hunter2 wifi")
        self.write("notes/.env", "SECRET=1 wifi password")
        self.write("my-password-list.txt", "wifi password 123")
        rag.build_index()
        with open(rag.INDEX) as f:
            srcs = {i["src"] for i in json.load(f)["items"]}
        self.assertEqual(srcs, {"faq.md"})

    def test_index_single_file(self):
        p = self.write("a/only.md", "## Lights\n\nLights turn off at 20:00 in every room.")
        self.write("a/other.md", "## Heating\n\nHeating is 22 degrees.")
        rag.DOCS = p
        rag.build_index()
        with open(rag.INDEX) as f:
            self.assertEqual({i["src"] for i in json.load(f)["items"]}, {"only.md"})

    # ── search + prompt ──
    def test_search_and_context(self):
        self.write("wifi.md", "## Wi-Fi\n\nThe wifi password changes every Monday.")
        self.write("deploy.md", "## Deploy\n\nDeploy to staging, deploy to production after review.")
        rag.build_index()
        ctx, hits = rag.context("what is the wifi password?")
        self.assertEqual(hits[0]["src"], "wifi.md")
        self.assertIn("password changes every Monday", ctx)
        self.assertLessEqual(len(ctx), rag.MAX_CHARS + 50)

    def test_build_messages_order(self):
        msgs = rag.build_messages("Q?", "CTX", [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "yo"}])
        self.assertEqual([m["role"] for m in msgs], ["system", "user", "assistant", "user"])
        self.assertEqual(msgs[0]["content"], rag.INSTRUCTIONS)      # fixed prefix → prompt cache reuse
        self.assertTrue(msgs[-1]["content"].endswith("QUESTION: Q?"))

    def test_reindex_reuses_unchanged_chunks(self):
        self.write("a.md", "## Wi-Fi\n\nThe wifi password changes every Monday.")
        self.write("b.md", "## Deploy\n\nDeploy to staging first.")
        rag.build_index()
        calls = []
        rag.embed = lambda texts, prefix: calls.append(len(texts)) or fake_embed(texts, prefix)
        self.write("b.md", "## Deploy\n\nDeploy to staging first, then production.")  # only b changed
        rag.build_index()
        self.assertEqual(sum(calls), 1)

    def test_resume_from_partial(self):
        self.write("a.md", "## Lights\n\nLights turn off at 20:00 in every room.")
        rag.build_index()
        os.replace(rag.INDEX, rag.INDEX + ".partial")  # simulate an interrupted run
        rag.embed = lambda texts, prefix: self.fail("should reuse the partial index")
        rag.build_index()
        self.assertFalse(os.path.exists(rag.INDEX + ".partial"))
        self.assertTrue(os.path.exists(rag.INDEX))

    def test_search_uses_query_cache(self):
        self.write("wifi.md", "## Wi-Fi\n\nThe wifi password changes every Monday.")
        rag.build_index()
        rag.search("wifi password")
        rag.embed = lambda texts, prefix: self.fail("query embedding should be cached")
        self.assertEqual(rag.search("wifi password")[0]["src"], "wifi.md")

    def test_hybrid_keyword_boost(self):
        # same embedding for both chunks (no WORDS hit): only the keyword score can pick the right one
        self.write("a.md", "## Billing\n\nInvoices are Tunisia-compliant and multi-currency.")
        self.write("b.md", "## Courses\n\nCourses are delivered through the learning platform.")
        rag.build_index()
        self.assertEqual(rag.search("Which country must invoices comply with?")[0]["src"], "a.md")

    def test_html_is_cleaned(self):
        p = self.write("faq.html", "<html><head><script>var x='tracking';</script></head><body>"
                                   "<h2>Mopping</h2><p>The R2 does <b>not</b> mop &amp; only vacuums.</p></body></html>")
        text = rag.read_file(p)
        self.assertNotIn("tracking", text)
        self.assertNotIn("<", text)
        self.assertIn("## Mopping", text)
        self.assertIn("does not mop & only vacuums", text)

    def test_csv_rows_keep_column_names(self):
        p = self.write("w.csv", "region,warranty_years\nEU,2\nUSA,1\n")
        text = rag.read_file(p)
        self.assertIn("region: USA; warranty_years: 1", text)

    def test_empty_index(self):
        self.assertEqual(rag.context("anything"), (None, []))


if __name__ == "__main__":
    unittest.main()
