"""Fine-tune dataset builder (model/data/build_dataset.py): offline, no Ollama, no packages."""
import json, os, random, re, shutil, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "model", "data"))
sys.path.insert(0, os.path.join(ROOT, "pi-server"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import build_dataset as bd  # noqa: E402
import calc  # noqa: E402

# Skills whose app prompt may not exist yet get a stand-in, so their generators are still tested.
STAND_IN = {"understand": "TEST UNDERSTAND PROMPT", "books": "TEST BOOKS PROMPT"}


def read(path):
    with open(path, encoding="utf8") as f:
        return [json.loads(line) for line in f]


class BuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        prompts = {k: v for k, v in STAND_IN.items() if not bd.common.system_prompts().get(k)}
        cls.counts = bd.build(out_dir=os.path.join(cls.tmp, "a"), scale=0.15, prompts=prompts, use_logs=False,
                              log=lambda *a: None)
        bd.build(out_dir=os.path.join(cls.tmp, "b"), scale=0.15, prompts=prompts, use_logs=False, log=lambda *a: None)
        cls.train = read(os.path.join(cls.tmp, "a", "train.jsonl"))
        cls.val = read(os.path.join(cls.tmp, "a", "val.jsonl"))
        cls.rows = cls.train + cls.val

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def of(self, skill):
        rows = [r for r in self.rows if r["skill"] == skill]
        self.assertTrue(rows, skill + ": no examples")
        return rows

    def test_every_skill_built(self):
        self.assertEqual(sorted(self.counts), sorted(bd.common.SKILLS))
        for skill, (tr, va) in self.counts.items():
            self.assertGreater(tr, 0, skill)
            self.assertGreater(va, 0, skill)

    def test_nothing_held_out_was_trained_on(self):
        known = {bd._asked(r) for r in self.train}
        self.assertEqual([r["id"] for r in self.val if bd._asked(r) in known], [])
        for name in ("app_exam.jsonl", "app_exam2.jsonl", "app_exam3.jsonl"):  # the exams written by hand
            for r in read(os.path.join(ROOT, "model", "eval", name)):
                self.assertNotIn(("books", re.sub(r"\s+", " ", r["said"]).strip().lower()), known)

    def test_chat_format(self):
        for r in self.rows:
            roles = [m["role"] for m in r["messages"]]
            self.assertEqual(roles, ["system", "user", "assistant"], r["id"])
            self.assertTrue(all(isinstance(m["content"], str) and m["content"] for m in r["messages"]), r["id"])
            self.assertIn(r["skill"], bd.common.SKILLS)

    def test_app_prompts_used_exactly(self):
        prompts = dict(bd.common.system_prompts(), **STAND_IN)
        real = bd.common.system_prompts()
        for r in self.rows:
            want = real.get(r["skill"]) or prompts[r["skill"]]
            self.assertEqual(r["messages"][0]["content"], want, r["id"])
        self.assertEqual(real["formula"], calc.WORD_PROBLEM_PROMPT)

    def test_formula_expressions_evaluate(self):
        for r in self.of("formula"):
            d = json.loads(r["messages"][2]["content"])
            if not d["expression"]:
                continue  # "not a calculation"
            self.assertEqual(set(d), {"formula", "expression", "unit", "answer_is"})
            v = calc.evaluate(d["expression"])
            self.assertAlmostEqual(v, r["meta"]["value"], places=6, msg=d["expression"])
            # the app accepts it and shows the exact number
            self.assertIsNotNone(calc.word_problem_answer(r["messages"][2]["content"]), d["expression"])

    def test_books_actions_and_numbers(self):
        for r in self.of("books"):
            d = json.loads(r["messages"][2]["content"])
            self.assertIn(d["action"], bd.ACTIONS)
            user = r["messages"][1]["content"]
            allowed = user.split("Allowed actions: ")[1].split("\n")[0].split(", ")
            self.assertIn(d["action"], allowed, user)
            said = user.split("Said: ", 1)[1].replace(",", "").translate({0x0AE6 + i: str(i) for i in range(10)})
            said = re.sub(r"(\d+) (thousand|hazaa?r|hajar|હજાર|lakh|લાખ)", lambda m: str(int(m[1]) * (100000 if m[2] in ("lakh", "લાખ") else 1000)), said, flags=re.I)
            for k in ("qty", "rate", "amount", "buy_price", "sell_price", "stock", "low_alert"):
                if k in d:  # copied from the sentence, never computed
                    self.assertIn(bd.n2s(d[k]), said, (k, said))
            for p in d.get("perms", []):
                self.assertIn(p, bd.PERMS)
            if d["action"] not in ("unclear",):  # every example is an action the app itself accepts
                import books
                books._clean(dict(d))
            if d["action"] == "unclear":
                self.assertTrue(d["question"].endswith("?"))

    def test_books_data_matches_the_app(self):
        import books
        self.assertEqual(bd.ACTIONS, books.MODEL_ACTIONS)
        self.assertEqual(set(bd.PERMS), set(books.PERMS))
        replies = [json.loads(r["messages"][2]["content"]) for r in self.of("books")]
        for kind in ("transfer", "report", "sale", "purchase", "unclear"):
            self.assertTrue(any(d["action"] == kind for d in replies), kind)
        self.assertTrue(any(d.get("back") for d in replies))
        for d in replies:
            self.assertLessEqual(set(d), set(books.PARSE_SCHEMA["properties"]), d)  # the app lets the model write it
        # the sentences the app is tested with are never trained on
        from test_usecases import ODD
        said = {r["messages"][1]["content"].split("Said: ", 1)[1].lower() for r in self.of("books")}
        self.assertFalse(said & {x[0].lower() for x in ODD})

    def test_the_exam_asks_new_ways_of_saying_it(self):
        frames = lambda rows: {r["meta"]["frame"] for r in rows if r["meta"].get("frame")}  # noqa: E731
        self.assertTrue(frames(self.val))
        self.assertFalse(frames(self.train) & frames(self.val))
        self.assertEqual({r["meta"]["lang"] for r in self.train if r["meta"].get("frame")}, {"gu", "gu_latin", "hi", "en", "mix"})

    def test_talk_is_varied(self):
        rows = bd.talk.generate(random.Random(3), 2000, False)
        self.assertEqual(len(rows), 2000)
        self.assertGreater(len({x[0] for x in rows}), 1900)
        self.assertGreater(len({x[5]["frame"] for x in rows}), 250)
        for said, reply, items, parties, today, meta in rows:
            self.assertNotRegex(said, r"[{}|]")
            if meta["lang"] == "gu_latin":
                self.assertNotRegex(said, "[\u0a80-\u0aff]")

    def test_the_rules_never_read_it_differently(self):
        """The app's rules may ask, but when they do read such a sentence it must be the same entry. This found "light bill
        4 thousand" entered as 4, and "yesterday gave 768 to Peter" as money received from "Yesterday"."""
        import books
        keys = ("action", "direction", "qty", "amount", "back")
        for said, reply, items, parties, _, meta in bd.talk.generate(random.Random(11), 1500, False) + bd.talk.generate(random.Random(12), 300, True):
            a = books.quick(said, items, parties)
            if a:
                self.assertEqual([a.get(k) for k in keys], [reply.get(k) for k in keys], (said, a))
                if a.get("party") and reply.get("party") in parties:
                    self.assertTrue(a["party"].startswith(reply["party"]), (said, a))  # "Fatima Piad": a typing mistake of "paid"

    def test_understand_shape(self):
        for r in self.of("understand"):
            d = json.loads(r["messages"][2]["content"])
            self.assertEqual(set(d), {"task", "queries", "use", "answer", "fresh"})
            self.assertIn(d["use"], ("web", "calc", "docs", "chat"))
            self.assertIn(d["answer"], ("number", "list", "explanation", "yes_no"))
            self.assertIsInstance(d["fresh"], bool)
            self.assertLessEqual(len(d["queries"]), 2)
            if d["use"] == "web":
                self.assertTrue(d["queries"])
            self.assertTrue(r["messages"][1]["content"].startswith("Today: "))

    def test_honest_refusals_and_citations(self):
        rows = self.of("honest")
        self.assertTrue(any(r["messages"][2]["content"] == bd.NOT_FOUND for r in rows))
        for r in rows:
            self.assertIn("CONTEXT:\n[1] (", r["messages"][1]["content"])
            if r["meta"]["answerable"]:
                self.assertRegex(r["messages"][2]["content"], r"\[\d\]")

    def test_eval_questions_not_in_train(self):
        # tests/eval questions are only for scoring unless --evals-in-train
        self.assertFalse(any(r["meta"].get("eval_set") for r in self.train))
        self.assertTrue(any(r["meta"].get("eval_set") for r in self.val))

    def test_deterministic(self):
        for name in ("train.jsonl", "val.jsonl"):
            with open(os.path.join(self.tmp, "a", name), "rb") as a, open(os.path.join(self.tmp, "b", name), "rb") as b:
                self.assertEqual(a.read(), b.read(), name)

    def test_no_train_val_overlap(self):
        key = lambda r: (r["skill"], r["messages"][1]["content"])  # noqa: E731
        self.assertFalse({key(r) for r in self.train} & {key(r) for r in self.val})


class ScoreTest(unittest.TestCase):
    """eval/compare.py: the reference reply scores 1, a wrong one 0."""
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, os.path.join(ROOT, "model", "eval"))
        import compare
        cls.cmp = compare
        cls.tmp = tempfile.mkdtemp()
        bd.build(out_dir=cls.tmp, scale=0.05, prompts=STAND_IN, use_logs=False, log=lambda *a: None)
        cls.rows = read(os.path.join(cls.tmp, "val.jsonl")) + read(os.path.join(cls.tmp, "train.jsonl"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def test_reference_scores_full(self):
        for r in self.rows:
            if r["skill"] == "honest" and r["meta"].get("facts"):
                continue  # reference sentence for eval-set questions need not hold every fact word
            self.assertEqual(self.cmp.score(r, r["messages"][2]["content"], calc), 1, r["id"])

    def test_wrong_replies_score_zero(self):
        for r in self.rows:
            wrong = "I don't find that in your documents." if r["meta"].get("answerable") else "It is 42 [1]."
            if r["skill"] in ("formula", "books", "understand"):
                wrong = '{"action": "nope", "expression": "1 + 1", "use": "nope"}'
                if r["skill"] == "formula" and r["meta"]["value"] == 2:
                    continue
            self.assertEqual(self.cmp.score(r, wrong, calc), 0, r["id"])

    def test_books_number_text_equals_number(self):
        ref = {"skill": "books", "messages": [{}, {}, {"content": '{"action": "payment", "party": "Ramesh", '
                                                                  '"direction": "received", "amount": 2000}'}]}
        self.assertEqual(self.cmp.score_books(ref, '{"action":"payment","party":"ramesh","direction":"received",'
                                                   '"amount":"2,000","mode":null}'), 1)
        self.assertEqual(self.cmp.score_books(ref, '{"action":"payment","party":"Ramesh","direction":"paid",'
                                                   '"amount":2000}'), 0)


class ConfigTest(unittest.TestCase):
    def test_config_reads(self):
        cfg = bd.common.read_config()
        self.assertEqual(cfg["base_model"], "Qwen/Qwen3-1.7B")
        self.assertIsInstance(cfg["lora_r"], int)
        self.assertIsInstance(cfg["learning_rate"], float)
        self.assertIn("q_proj", cfg["lora_targets"])


class TrainingArgs(unittest.TestCase):
    def test_old_and_new_transformers(self):
        """Colab installs the newest transformers: version 5 dropped warmup_ratio and group_by_length, and training stopped."""
        import sys
        import types
        from unittest import mock
        sys.path.insert(0, os.path.join(ROOT, "model", "train"))
        import train_lora
        same = ("output_dir per_device_train_batch_size per_device_eval_batch_size gradient_accumulation_steps num_train_epochs max_steps "
                "learning_rate lr_scheduler_type logging_steps save_strategy save_total_limit bf16 fp16 seed report_to remove_unused_columns").split()
        a = types.SimpleNamespace(cfg=train_lora.common.read_config(), epochs=2, max_steps=-1, lr=2e-4)
        for own in (["evaluation_strategy", "warmup_ratio", "group_by_length"], ["eval_strategy", "warmup_ratio", "group_by_length"],
                    ["eval_strategy", "warmup_steps", "train_sampling_strategy"]):
            space = {}
            exec("def TrainingArguments(*, %s): return locals()" % ", ".join(same + own), space)
            with mock.patch.dict(sys.modules, transformers=types.SimpleNamespace(TrainingArguments=space["TrainingArguments"])):
                got = train_lora.training_args(a, "out", 5, False)
            self.assertEqual([got[own[0]], got[own[1]]], ["epoch", 0.03])
            self.assertIn(got[own[2]], (True, "group_by_length"))


class LeanTest(unittest.TestCase):
    def test_books_only_short_prompt_short_answers(self):
        sys.path.insert(0, os.path.join(ROOT, "model", "data"))
        import build_dataset
        with tempfile.TemporaryDirectory() as d:
            counts = build_dataset.build(out_dir=d, scale=0.05, use_logs=False, log=lambda *a: None, lean=True)
            self.assertEqual(list(counts), ["books"])
            rows = [json.loads(l) for l in open(os.path.join(d, "train.jsonl"), encoding="utf-8")]
        self.assertTrue(rows)
        for r in rows:
            system, user, reply = (m["content"] for m in r["messages"])
            self.assertLess(len(system), 80)
            self.assertIn("Said: ", user)
            self.assertNotIn('": ', reply)
            self.assertTrue(json.loads(reply)["action"])


class MiniTest(unittest.TestCase):
    def test_trained_on_what_the_app_sends(self):
        sys.path.insert(0, os.path.join(ROOT, "model", "data"))
        import build_dataset
        with tempfile.TemporaryDirectory() as d:
            build_dataset.build(out_dir=d, scale=0.05, use_logs=False, log=lambda *a: None, small=True)
            with open(os.path.join(d, "train.jsonl"), encoding="utf-8") as f:
                rows = [json.loads(line) for line in f]
        self.assertGreater(len(rows), 300)
        for r in rows:
            system, user, reply = (m["content"] for m in r["messages"])
            self.assertLess(len(system), 30)
            self.assertNotRegex(user + reply, "[\u0a80-\u0aff]")  # Gujarati letters cost 3 times the tokens
            a = json.loads(reply)
            if a["action"] in ("sale", "purchase", "payment", "expense"):
                self.assertIn(a.get("date"), (None, "?"), user)
            elif any(re.match(r"\d{4}-\d\d-\d\d", str(v)) for v in a.values()):
                self.assertIn("Today: ", user)  # else it would learn to make up a day


class OtherBaseTest(unittest.TestCase):
    def test_the_turn_ends_as_the_base_model_ends_it(self):
        sys.path.insert(0, os.path.join(ROOT, "model", "train"))
        import train_lora
        for end, path in (("<|im_end|>", "Modelfile"), ("<|end_of_text|>", "Modelfile.granite")):
            tok = mock.Mock(apply_chat_template=lambda *a, end=end, **k: "user x" + end + "\n")
            self.assertEqual(train_lora.turn_end(tok), end + "\n")
            with open(os.path.join(ROOT, "model", "export", path), encoding="utf-8") as f:
                self.assertIn("PARAMETER stop " + end, f.read())
        with self.assertRaises(SystemExit):
            train_lora.turn_end(mock.Mock(apply_chat_template=lambda *a, **k: "x"))


class NothingLearnedTest(unittest.TestCase):
    def test_a_run_that_learns_nothing_is_seen(self):
        """2027-01-01: Granite in half precision logged loss 0 and gradient nan, and went on to the end."""
        sys.path.insert(0, os.path.join(ROOT, "model", "train"))
        import train_lora
        for logs, good in (({"loss": "0", "grad_norm": "nan"}, False), ({"loss": 0.0}, False), ({"loss": float("nan")}, False), ({"loss": "1.84"}, True), ({"eval_loss": 2.7}, True)):
            self.assertEqual(train_lora.learns(logs), good, logs)
        self.assertFalse(train_lora.half_fits("ibm-granite/granite-4.0-350m"))
        self.assertTrue(train_lora.half_fits("Qwen/Qwen3-0.6B"))


class TwinTest(unittest.TestCase):
    def test_twins_mean_the_opposite(self):
        """રમેશે 500 આપ્યા / રમેશને 500 આપ્યા: same words, other ending, other answer, and the app's own grammar agrees."""
        import sides
        import talk
        rows = talk.generate(random.Random(5), 1500, False)
        pairs = [(rows[i - 1], r) for i, r in enumerate(rows) if r[5].get("twin")]
        self.assertGreater(len(pairs), 100)
        for (_, one, *_), (said, other, *_) in pairs:
            side = "direction" if one["action"] == "payment" else "action"
            self.assertEqual(talk.TURNED[one[side]], other[side], said)
            self.assertEqual({k: v for k, v in one.items() if k != side}, {k: v for k, v in other.items() if k != side}, said)
            self.assertIn(sides.said(said, other["party"], "money" if side == "direction" else "goods"), (None, other[side]), said)

    def test_the_test_has_none_and_no_twin_is_from_the_test(self):
        import talk
        self.assertFalse([r for r in talk.generate(random.Random(5), 200, True) if r[5].get("twin")])
        self.assertFalse([r[5]["frame"] for r in talk.generate(random.Random(5), 1500, False) if talk.held_out(r[5]["frame"])])


class LayerTypesTest(unittest.TestCase):
    def test_layers_keep_the_names_of_the_base(self):
        """2027-01-01: the Granite GGUF did not load, "ssm_in.weight not found"."""
        sys.path.insert(0, os.path.join(ROOT, "model", "export"))
        import merge_lora
        with tempfile.TemporaryDirectory() as tmp:
            base, saved = os.path.join(tmp, "base.json"), os.path.join(tmp, "config.json")
            for kinds, want in ((["attention"] * 2, ["attention"] * 2), (None, ["full_attention"] * 2)):
                with open(base, "w") as f:
                    json.dump({"layer_types": kinds} if kinds else {}, f)
                with open(saved, "w") as f:
                    json.dump({"layer_types": ["full_attention"] * 2, "vocab_size": 9}, f)
                merge_lora.keep_layer_types(tmp, base)
                with open(saved) as f:
                    self.assertEqual(json.load(f), {"layer_types": want, "vocab_size": 9})


class ResumeTest(unittest.TestCase):
    def test_last_complete_checkpoint(self):
        sys.path.insert(0, os.path.join(ROOT, "model", "train"))
        import train_lora
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(train_lora.last_checkpoint(os.path.join(d, "none")))
            for step, done in ((100, True), (900, True), (1000, False)):  # 1000 was cut off while it was written
                os.makedirs(os.path.join(d, "checkpoint-%d" % step))
                if done:
                    open(os.path.join(d, "checkpoint-%d" % step, "trainer_state.json"), "w").close()
            self.assertTrue(train_lora.last_checkpoint(d).endswith("checkpoint-900"))


class NotebookTest(unittest.TestCase):
    def test_cells_are_python_and_files_exist(self):
        for name in ("colab.ipynb", "colab_lean.ipynb", "kaggle.ipynb"):
            with open(os.path.join(ROOT, "model", "train", name), encoding="utf-8") as f:
                cells = ["".join(c["source"]) for c in json.load(f)["cells"] if c["cell_type"] == "code"]
            for c in cells:
                compile(re.sub(r"(?m)^(\s*)[!%].*$", r"\1pass", c), name, "exec")
            for path in re.findall(r"(?:python3|bash) (model/\S+)", "\n".join(cells)):
                self.assertTrue(os.path.exists(os.path.join(ROOT, path)), path)



class PublishTest(unittest.TestCase):
    def test_the_model_page(self):
        sys.path.insert(0, os.path.join(ROOT, "model", "publish"))
        import push_hf
        scores = {"tuned": "edge-lab-0.6b-lean", "base": "qwen3:0.6b", "passed": True, "date": "2026-12-31T00:00:00",
                  "skills": {"books": {"n": 300, "base": {"score": 0.0}, "tuned": {"score": 73.3}}}, "overall": {"qwen3:0.6b": 0.0, "edge-lab-0.6b-lean": 73.3}}
        with tempfile.TemporaryDirectory() as tmp:
            push_hf.write_card(tmp, "edge-lab-0.6b-lean-r3", "", push_hf.common.read_config(), scores)
            with open(os.path.join(tmp, "README.md"), encoding="utf8") as f:
                card = f.read()
            self.assertNotIn("{{", card)
            self.assertIn("base_model: Qwen/Qwen3-0.6B", card)
            self.assertIn("73.3%", card)
            with open(os.path.join(tmp, "LICENSE"), encoding="utf8") as f:
                self.assertIn("Apache License", f.read())

    def test_the_granite_page(self):
        sys.path.insert(0, os.path.join(ROOT, "model", "publish"))
        import push_hf
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "train_info.json"), "w") as f:
                json.dump({"base_model": "ibm-granite/granite-4.0-350m", "train_examples": 11328, "minutes": 35.5}, f)
            push_hf.write_card(tmp, "edge-lab-granite-350m-mini-r1", "", push_hf.common.read_config(), None)
            with open(os.path.join(tmp, "README.md"), encoding="utf8") as f:
                card = f.read()
        self.assertNotIn("{{", card)
        self.assertNotIn("qwen", card.lower())
        self.assertIn("11,328 examples", card)
        import books
        self.assertIn(books.PARSE_PROMPT_MINI, card)  # a page with another prompt would make the model useless


class SureTest(unittest.TestCase):
    def test_the_least_certain_word_counts(self):
        import llm
        self.assertAlmostEqual(llm._sure([{"logprob": 0.0}, {"logprob": -0.6931}, {"logprob": -0.1}]), 0.5, 3)
        for nothing in (None, [], ["x"], [{}], [{"logprob": None}]):
            self.assertIsNone(llm._sure(nothing))
        self.assertEqual(llm.Reply({"action": "sale"}), {"action": "sale"})

if __name__ == "__main__":
    unittest.main()
