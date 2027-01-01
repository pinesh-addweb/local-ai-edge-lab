---
license: apache-2.0
base_model: {{BASE_MODEL}}
pipeline_tag: text-generation
language:
  - en
  - hi
  - gu
tags:
  - gguf
  - ollama
  - granite
  - lora
  - edge
  - json
  - accounting
  - bookkeeping
  - gujarati
---

# {{NAME}}

A very small model (350M parameters, 237 MB) with one job: it turns what a shopkeeper types into **one JSON entry for the
account books**. It reads English, Hindi typed in English letters, and Gujarati (in Gujarati script it needs one small step first, see below).
It runs on an ordinary laptop, without a graphics card and without internet.

```
Said:  ramesh ne 5 bori chokha 1200 na bhave aapya, udhaar
Reply: {"action":"sale","party":"Ramesh","item":"Rice","qty":5,"rate":1200,"paid":"credit"}
```

It is [{{BASE_MODEL}}](https://huggingface.co/{{BASE_MODEL}}) with a LoRA fine-tune, merged and quantised to Q4_K_M. **It is not a chat model**:
outside this job it is useless. It never computes an amount: totals, GST, stock and reports belong in ordinary code.

## Before you use it

**Show every entry to the person before you save it.** The model alone gets about one in four of our generated test sentences wrong or incomplete.
Its weak spot is *who paid whom* when only a word ending says so. A real example:

| Said | Meaning | The model answers |
|---|---|---|
| `rameshne 500 rokda aapya` | we paid Ramesh | `"direction":"paid"`, right |
| `rameshe 500 rokda aapya` | Ramesh paid us | `"direction":"paid"`, **wrong** |

The [app this model was made for](https://github.com/pinesh-addweb/local-ai-edge-lab) checks the grammar of the sentence in ordinary code and asks the
person when it does not agree with the model.

## Scores

**The model alone**, on generated sentences that were not in its training. The whole JSON must be exactly right:

{{SCORES_TABLE}}

The base model scores 0 because the short prompt does not describe the JSON: it only makes sense to the fine-tuned model.

**Inside the whole app** (rules read the easy sentences, this model reads the others, code checks the answer and asks when in doubt):

| Test | Right | Asked the person | Wrong |
|---|---|---|---|
| 180 new generated sentences, first look | 145 | 31 (22 of them had to be asked) | 4 |

Measured 2027-01-01. How to read this:

- None of these 180 sentences was used to correct the app before they were counted. 4 wrong of 180 can mean between about 1 and 6 in 100.
- On an earlier set of 180, before the last corrections, it was 10 wrong. Sets the app was already corrected with score better (1 wrong of 540); that is not a fair test.
- The sentences come from a program or from the developers. **No test with sentences of real shopkeepers has been done yet.**

## Use it with Ollama

Download the `.gguf` and the `Modelfile` into one folder, then:

```bash
ollama create {{NAME}} -f Modelfile
```

The system prompt must be exactly `Shop entry as JSON.`, with temperature 0. The user message has the shop's own names that fit the sentence
(at most 6 items and 6 people; leave a line out when nothing fits), then the sentence:

```bash
curl http://localhost:11434/api/chat -d '{
  "model": "{{NAME}}", "stream": false, "options": {"temperature": 0},
  "messages": [
    {"role": "system", "content": "Shop entry as JSON."},
    {"role": "user", "content": "Items: Rice\nPeople: Ramesh\nsold 5 bags rice to Ramesh at 1200"}]}'
```

More real answers:

| Said | Answer |
|---|---|
| `kumar traders se 10 bori chini 1850 me kharidi, upi` | `{"action":"purchase","party":"Kumar Traders","item":"Sugar","qty":10,"rate":1850,"paid":"bank"}` |
| `bijli bill 1340 cash bhara` | `{"action":"expense","category":"electricity","amount":1340,"mode":"cash"}` |
| `ramesh 5 rice` | `{"action":"unclear","question":"…"}`: it wants to ask something |

Three things the app does in code, and you have to do too:

- **Gujarati script** is written in English letters first (`રમેશને` → `rameshne`): `latin_text()` in `pi-server/gujarati.py`. That takes about 3 times fewer tokens.
- **The day** ("gai kale", "12 dec") is worked out by code and taken out of the sentence: `_day_meant()` in `pi-server/books.py`.
- **The names** shown to the model are picked by code: `mini_user()` in `pi-server/books.py`.

## Speed

About 1 to 3 seconds for a sentence (median) on a laptop processor with 8 threads and no graphics card, sometimes much longer when the laptop is busy.
A request is about 25 to 50 tokens and an answer 20 to 30.

## Limits

- Who paid whom, and sale or purchase, when only a word ending says it.
- One entry per sentence.
- Hindi only in English letters: Devanagari was not trained or tested. Other languages neither.
- Regional Gujarati words (Kathiyawadi, Surati and others) are handled by the app, not by the model. Native speakers have not checked them yet.
- Permissions, stock and balances are not its job. It does not replace an accountant.

## Files

| File | |
|---|---|
| `{{NAME}}.{{QUANT}}.gguf` | the model, ready for Ollama or llama.cpp |
| `Modelfile` | chat format and settings for Ollama |
| `lora/` | the LoRA adapter alone, to use with the base model |
| `train_info.json`, `results.json` | training settings and scores |

## Training

- LoRA (rank 16) on the reply only, in full precision, on one free cloud GPU (T4), {{TRAIN_TIME}}.
- {{TRAIN_COUNTS}} made by a program (`model/data/` in the project). All names and shops are made up. No customer data.

## Credits

Developed by Pinesh, with the support of AddWeb Solution.

## License

Apache-2.0, see `LICENSE`. This is a modified version of {{BASE_MODEL}} (Copyright IBM, Apache-2.0). The changes: the LoRA fine-tune described above,
merged into the weights, and quantisation. This project is not connected with IBM.
