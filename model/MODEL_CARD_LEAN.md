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
  - qwen3
  - edge
  - json
  - accounting
  - bookkeeping
---

# {{NAME}}

A very small model (0.6B parameters, 397 MB) that does one job: it turns what a shopkeeper types into **one JSON entry for the
account books**. It reads English, Hindi typed in English letters, and Gujarati in both scripts, and it runs on an ordinary
laptop without a graphics card or internet.

```
Said:  ramesh ne 5 bori chokha 1200 na bhave aapya, udhaar
Reply: {"action": "sale", "party": "Ramesh", "item": "Rice", "qty": 5, "rate": 1200, "paid": "credit"}
```

It is {{BASE_MODEL}} with a LoRA fine-tune, merged and quantised. **It is not a chat model**: outside this job it is useless.
It never computes an amount. Totals, GST, stock and reports come from ordinary code in the app.

## Scores

Generated examples it never saw in training, where the whole JSON must be exactly right:

{{SCORES_TABLE}}

The base model scores 0 because this short prompt does not describe the JSON; it only makes sense to the fine-tuned model.

More honest is the next table: 80 generated sentences in the words people use, never looked at before, run through the **whole app** (its rules read the
easy sentences, this model the others, and the app refuses what the model invented):

| | Sentences |
|---|---|
| read right | 42 of 80 |
| asked the person instead of guessing | 30 of 80 |
| **wrong** | **8 of 80** |

So about one sentence in ten came out wrong (the sample is small: somewhere from 5 to 19 in 100). No exam with sentences of real shopkeepers has been done yet. That is why **every entry must be shown to the person before it is saved**.

## Use it

```bash
ollama create {{NAME}} -f Modelfile      # in the folder with the .gguf and the Modelfile
```

Use exactly this prompt, `think: false`, temperature 0:

```
system: Shop account book. Reply with ONE JSON action for what was said.
user:   Today: 2027-01-01
        Known items: Rice, Sugar
        Known parties: Kumar, Ramesh
        Allowed actions: purchase, sale, payment, expense, unclear

        Said: sold 5 bags rice to Ramesh at 1200
```

`{"action": "unclear", "question": …}` means it wants to ask something. Give it at most about 60 names of each kind.

## Speed

On a laptop processor without a graphics card: about 2 to 6 seconds for a sentence (median), now and then much longer.

## Limits

- Typical mistakes: who paid whom, sale or purchase when a sentence names two parties, quantity and rate swapped.
- One entry per sentence.
- Dates, permissions, stock and balances are checked by the app, not by the model.
- Other languages and Devanagari script were not trained or tested.
- No replacement for an accountant.

## Training

- LoRA on the reply only, Qwen3 chat format, thinking off, on one free cloud GPU (T4).
- Data: made by a program (`model/data/` in the project), {{TRAIN_COUNTS}}. All names and shops are made up. No customer data.

## Credits

Developed by Pinesh, with the support of AddWeb Solution.

## License

Apache-2.0. A modified version of {{BASE_MODEL}} (Copyright 2024 Alibaba Cloud, Apache-2.0); the change is the fine-tune described above.
