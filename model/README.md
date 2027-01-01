# Our own small accounting model

> **Status (1 January 2027): trained and tested, not published yet.** The first Granite model (r1) reads the unusual sentences of the
> [books](../README.md#books-accounting-for-a-small-shop). A second training (r2) with more "who paid whom" sentences is next.

| Model | Base | Job | Size | State |
|---|---|---|---|---|
| `edge-lab-granite-350m-mini-r1` | IBM Granite 4.0 350M (Apache-2.0) | the books only | 237 MB | our choice: as accurate as the one below, and about 3 times faster |
| `edge-lab-0.6b-lean-r3` | Qwen3-0.6B (Apache-2.0) | the books only | 397 MB | the version before it, kept to compare |

**The Granite model alone** gets 76.7% of 300 test sentences exactly right (the base model: 0%, it does not know the format). **Inside the app**, where
rules and checks help it: 145 right, 31 asked, 4 wrong of 180 sentences never seen before. All of them are made up by a program; the details are in
[`MODEL_CARD_MINI.md`](MODEL_CARD_MINI.md).

**Train it again:** open [`train/colab_lean.ipynb`](train/colab_lean.ipynb) in Google Colab (Runtime → T4 GPU) and Run all. It is set for Granite; about 70 minutes of training.

## The idea

We take a small open model, teach it narrow skills with LoRA on a free cloud GPU, check it really beats the original, and publish it for Ollama.
The name picks the training data: `-mini` = the books with the shortest prompt, `-lean` = the books with a short prompt, anything else = all four skills:

| Skill | The app asks | The model answers (JSON or text) |
|---|---|---|
| understand | question + recent chat, before a web search | `{"task", "queries", "use": "web\|calc\|docs\|chat", "answer", "fresh"}` |
| formula | a maths word problem | `{"formula", "expression", "unit", "answer_is"}`: code computes the number |
| books | "5 bori chawal becha Ramesh ko 1200 ke rate se cash" | `{"action": "sale", "party": "Ramesh", "qty": 5, "rate": 1200, ...}` |
| honest | CONTEXT from your files + question | short answer citing [1], or "I don't find that in your documents." |

The training prompts are **the exact strings the app sends** (read from `pi-server/` when the data is built), so
the model is trained on what it will see. A skill whose prompt is not in the app yet is skipped with a warning.

## How it works

```
  1. DATA (laptop)        2. TRAIN (free GPU)      3. EXPORT (GPU)          4. EVAL                 5. PUBLISH
  build_dataset.py  ──▶  train_lora.py      ──▶  to_gguf.sh         ──▶  compare.py       ──▶  push_hf.py
  train/val.jsonl        LoRA adapter            Q4_K_M .gguf +          ours vs base,           push_ollama.sh
  stdlib, seeded         ~3 h on a T4            Modelfile               must beat it            (only if it passed)
```

## Run it (all four skills, 1.7B)

**On the laptop** (plain python3, no packages):
```bash
python3 model/data/build_dataset.py              # → model/data/out/train.jsonl + val.jsonl, counts per skill
python3 model/data/build_dataset.py --skills books,formula --scale 0.2   # fewer skills / examples
python3 -m unittest tests.test_model_data        # data checks: format, every formula evaluates, determinism
```

**On a free GPU:** open [`train/colab.ipynb`](train/colab.ipynb) in Google Colab (Runtime → T4 GPU) and run the cells.
Or [`train/kaggle.ipynb`](train/kaggle.ipynb) on Kaggle (GPU T4 x2, Internet on, Save & Run All): it runs in the background.
Before spending GPU time, `bash model/train/cpu_test/test.sh` runs the Kaggle notebook end to end here in Docker, on CPU, with a tiny
stand-in model (about 30 min): it catches broken steps, not quality.
It clones the repo, builds the data, then runs:
```bash
pip install -r model/train/requirements.txt
python3 model/train/train_lora.py                # → model/outputs/edge-lab-1.7b/lora/
bash model/export/to_gguf.sh                     # → model/outputs/edge-lab-1.7b/edge-lab-1.7b.Q4_K_M.gguf + Modelfile
python3 model/eval/compare.py                    # base vs ours in Ollama → model/eval/results.json
HF_TOKEN=... python3 model/publish/push_hf.py --repo your-user/edge-lab-1.7b
```
The notebook uses the code on GitHub: commit and push `model/` (and the app's prompts) first.

**Back on the laptop:** download the `.gguf` and `Modelfile` into one folder, then
```bash
ollama create edge-lab-1.7b -f Modelfile         # then MODEL=edge-lab-1.7b in .env
python3 model/eval/compare.py --limit 10         # the real speed on this machine (slow CPU: ~10 s per example)
bash model/publish/push_ollama.sh your-ollama-user/edge-lab-1.7b
```

Settings are in [`config.yaml`](config.yaml): base model, LoRA size, epochs, learning rate, names.
For the smaller model: `--base Qwen/Qwen3-0.6B --name edge-lab-0.6b` (and `--base qwen3:0.6b` for compare.py).

## The rule: publish only if it beats the base

`compare.py` asks the base model and ours the same held-out questions, with the app's settings (no thinking,
temperature 0, JSON mode), and scores each skill:

| Skill | Right when |
|---|---|
| formula | the expression has the same value as the reference (computed by the app's `calc.evaluate`) |
| books | same action and exactly the same fields and numbers |
| understand | same tool (`use`), and search queries given when they should be |
| honest | says "not found" when the answer is not in the context; otherwise gives the facts |

It passes when ours is better overall **and** no skill is more than 5 points worse. `push_hf.py` and
`push_ollama.sh` refuse otherwise (`--force` / `FORCE=1` to override, and say so in the model card).
The app's own test questions (`tests/eval/*.json`) are used only for scoring, never for training, so
`make eval` and `make fit` stay fair.

## The data

- **Generated, seeded, checked.** `build_dataset.py` writes the same files every run (`--seed`). Every formula is
  computed by the app's calculator when the data is built, so no wrong maths goes into training.
- **Numbers are copied, never computed** by the model: totals, interest and GST are done by code.
- **The same list as the app.** Books actions and permissions are compared with `pi-server/books.py` by the tests, and the
  sentences the app is tested with (`tests/test_usecases.py`) are never trained on.
- **Free talk, not fixed sentences** (`data/talk.py`): a random event comes first (who, what, which way, numbers, payment, day),
  then one of 300+ ways to say it, with the parts in any order, synonyms, typing mistakes, 55 names, 29 goods and the shop's
  own spelling ("Rice", "chawal", "ચોખા"). English, Hindi in English letters, Gujarati, Gujarati in English letters, and mixed.
- **The test asks new sentences.** About every 7th way of saying things is never trained on, only tested, so the score shows
  whether the model understands, not whether it remembers. `compare.py` prints that score per language.
- **Hand-written seeds** in `data/sources/*.json`: add your own examples there (fictional names only).
- **Real questions**: the app logs `understand` requests to `.data/understand.jsonl`; they are added to training
  (not to the eval set). They are private: `model/data/out/` is git-ignored. `--no-logs` leaves them out.

## Costs and limits

| | Free option | Limit |
|---|---|---|
| Training GPU | Google Colab T4 | a few hours a day, not guaranteed, session lost when closed |
| | Kaggle T4 (`train/kaggle.ipynb`) | 30 GPU hours a week, 12 h per session, phone number needed; runs in the background. Choose T4, not P100 |
| Hugging Face | free account | public models free; a write token for uploads |
| Ollama | free account at ollama.com | add your machine's key to push |

One full run (1.7B, about 8200 examples, 2 epochs) takes about 3 hours of training on a T4 (6700 examples took 146 minutes) plus 10 minutes of export on
a T4. The 0.6B model trains in about half that. Nothing here needs a paid service.

**Limits:** a 1.7B model still makes mistakes. The app checks its JSON, computes numbers in code and shows sources.
See [`MODEL_CARD.md`](MODEL_CARD.md) for the published card.

## Files

| Path | What |
|---|---|
| `config.yaml` | all settings |
| `common.py` | shared helpers: config, reading the app's prompts |
| `data/build_dataset.py`, `data/sources/` | dataset builder + hand-written seeds; output in `data/out/` (git-ignored) |
| `train/train_lora.py`, `train/colab.ipynb`, `train/requirements.txt` | training (GPU) |
| `export/merge_lora.py`, `export/to_gguf.sh`, `export/Modelfile` | GGUF for Ollama |
| `eval/compare.py` | base vs ours → `eval/results.json` |
| `publish/push_hf.py`, `publish/push_ollama.sh` | publish (only after a passing eval) |
| `MODEL_CARD_MINI.md`, `MODEL_CARD_LEAN.md`, `MODEL_CARD.md` | Hugging Face pages for Granite, the lean and the full model (scores filled in by push_hf.py) |

License: the base models are Apache-2.0 (fine-tuning and sharing allowed; keep its license and say what changed),
so a published model is Apache-2.0 too. The code here is MIT like the rest of the repo.
