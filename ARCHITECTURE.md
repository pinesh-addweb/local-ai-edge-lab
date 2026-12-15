# AI Edge Lab: architecture and full flow

Plan for the next steps (internet understanding, accounts/books, our own model) so they share one design
and answers stay fast on a laptop or Raspberry Pi. Status: steps 0-5 built (✓); step 6 (training) runs on a free cloud GPU, see model/README.md.

## 1. The rule that makes it fast

**Code first, model last.** Most questions never need the model; when one does, it gets one short job.

| Step | Time on the laptop | Model? |
|---|---|---|
| Rules: greetings, notes, maths/money (calc ✓), live data ✓, news ✓, books lookups | 0-1 s | no |
| Understand: one short JSON note (≤ 80 tokens out, no thinking) | 3-8 s | small model |
| Tools: web search ✓, docs search ✓, books database, calc ✓ | 1-5 s | no |
| Answer: streamed, small context (2 doc pieces ✓, last Q+A only for follow-ups ✓) | 15-60 s | answer model |

The slowest part on weak hardware is **reading the prompt**, not writing the answer, so every step keeps prompts short.

## 2. One request, start to end

```
 browser (chat page / books page)
    │  POST /api/chat  or  /api/books/say
    ▼
 1. GATE        who is it? role + permissions (rbac)            ── refused → plain message
    ▼
 2. FAST PATH   rules, no model: small talk · notes · calc · live · news · books lookups
    │           found → answer card at once (~0 s)
    ▼
 3. UNDERSTAND  one JSON call (intent.py), only when the rules found nothing:
    │           {"use": "web|docs|calc|books|chat", "task", "queries", "answer", "fresh", "action"}
    │           cached per (question, last question); logged privately for training our model
    ▼
 4. TOOLS       picked by "use": web.search(queries) · rag.search · calc · books.prepare(action)
    │           books changes are NOT done here: they come back as a confirm card ("Do it")
    ▼
 5. ANSWER      streamed tokens + keep-alive lines ✓; numbers always from code, never the model
    ▼
 6. CHECK       numbers vs sources ✓ · off-topic warning ✓ · council (research mode only) ✓
```

The books do not need this call: rules in code read the sentence at once (section 4).

## 3. Reusable building blocks

Flat files in `pi-server/` (no sub-folders, so `make index` and the scripts keep their paths):

| Module | Job | Used by |
|---|---|---|
| `llm.py` ✓ | the only Ollama client: `generate()` (stream + keep-alive), `json_call(…, schema)` (JSON forced by a schema), one-at-a-time lock, RAM check | chat, understand, books, council, word problems |
| `intent.py` ✓ | rules for follow-ups and small talk, and the understand step (`UNDERSTAND_PROMPT`, cache, private training log) | chat |
| `checks.py` ✓ | numbers vs sources, off-topic warning, council | chat |
| `calc.py` ✓ | exact maths and money (FD, EMI, SIP, %, GST, equations) | chat, books |
| `books.py` ✓ | SQLite books, roles, permissions, users, reading sentences, reports | books page, chat |
| `ledger.py` ✓ | double entry: every sale, payment… → its debit and credit lines; stock at average cost; statements | books |
| `invoice.py` ✓ | the page to print: tax invoice or credit note | books page |
| `books_io.py`, `sheets.py` ✓ | import and export, CSV and Excel, standard library only | books page |
| `web.py`, `rag.py`, `live.py` ✓ | search, docs, live data | chat |
| `server.py` ✓ | HTTP routes and the chat flow | browser |
| `chat.html`, `books.html`, `login.html` ✓ | pages | browser |

## 4. Accounts / books (Tally-style, simple)

- **Roles:** superadmin (the owner) creates roles by chat or by buttons: *"make a role accountant that can add
  purchases, sales and see reports"*. Permissions: `items.view/edit, purchase.add/view/edit, sale.add/view/edit,
  payment.add/view/edit, expense.add/view/edit, transfer.add/view/edit, reports.view, parties.view/edit, data.import/export`. Ready-made roles: accountant,
  sales staff, store keeper.
- **Users:** superadmin creates them by chat (*"add user ravi as accountant"*) or Team → New user → a user name and a temporary
  password, shown once. At the first login Ravi must choose an own password; until then nothing else opens. Forgotten?
  *"reset password of ravi"*.
- **Entries by talking:** *"sold 5 bags rice to Ramesh at 1200 cash"* → card: *Sale · Ramesh · Rice 5 bags ×
  ₹1,200 = ₹6,000 · Cash* → **Do it**. Code computes totals, GST, stock and balances.
- **Database changes by talking:** *"add a notes column to stock"* → card: *Add column "notes" (text) to
  Items?* → **Do it** (superadmin only). The AI never writes SQL: it picks from a fixed action list and the
  server checks every field.
- **Double entry, derived** (`ledger.py`): the debit and credit lines are worked out from the entries each time, never stored, so the
  books and the reports can't disagree. Debits always equal credits; `tests/test_ledger.py` checks it on random books.
- **Reports:** day book, sales, purchases, expenses, profit and loss, balance sheet, trial balance, ledger of a person or account,
  GST by rate (CGST/SGST or IGST), who owes whom, overdue money by age, cash and bank, low stock. On screen, print or Excel.
- **Also like Tally:** bills with many items, invoice numbers per financial year, goods returned (credit note), opening balances,
  money between cash, bank and owner, and *"close books up to 31 march"*: after that no entry before that day can change.
- **Not there (on purpose, for now):** payroll, several companies or bank accounts, e-invoice, GST filing, foreign money, batches.
- **Change and delete by talking:** *"change sale 3 qty to 6"*, *"make last sale credit"*, *"delete purchase 2"*, *"change price
  of rice to 1300"*, *"rename …"*. An entry is never erased: a change is a reverse entry plus the corrected one. Items and people
  can be deleted only while no entry uses them.
- **In the main chat too** (`books.from_chat`): the same sentences give a card with **Save / No** right in the chat. Missing a rate?
  It asks, and *"1200"* is enough as the answer. Normal questions ("what is GST?") go to the assistant as before.
- **Reading a sentence**, in three steps. `books.quick`: finds the known names, the numbers and the verb in any order, and gives up
  when a word or number is left over. `books._by_facts`, for unusual ones (*"Sharma Hotel came and lifted 4 bags sugar, 2050 a bag"*):
  the names and numbers are certain, and whether this person is a customer or a supplier tells the direction; not certain → it
  asks. Last, only if `BOOKS_MODEL` is our own trained model (`edge-lab-…`): the model reads the sentence, code checks every
  name and number. General small models are not used here: on 24 unusual sentences qwen3.5:0.8b took about 8 s each and wrote
  several wrong entries. The sentences are in `tests/test_usecases.py` (T15); a wrong card fails the tests.
- **Long lists** come 20 rows a page, searched and filtered on the server (`books.view` with page, find, kind, from, to).
- **One look:** font, colours and sizes of all pages are in `pi-server/ui.css`.
- **Use cases:** `tests/USECASES.md`, each one run over HTTP by `make usecases`.
- **Import / export** (`books_io.py`, `sheets.py`): CSV and Excel, standard library only. An import is first checked (rows ready,
  problems per row, same file imported before?), then saved all or none.
- **The rule for everything:** the superadmin has full access; every other account has only what its role lists, and the
  superadmin decides that (Team → Change, or *"let accountant export"*). `books.check()` enforces it on the server for forms,
  sentences, chat and files alike. Import and export are separate permissions, off for every role at first.
- **Safe by design:** every change is in an audit log (who, when, before/after); entries are corrected by a
  reverse entry, not deleted; the superadmin reads the log under Team → Activity.

## 4b. On a server (`./books`, `deploy/`)

Two small containers: **books** (`AI=0`: no chat page, no model; read-only, no rights, only `/data` and `/backups` can be written) and
**web** (Caddy: HTTPS, compression, the only open door). `./books ai on` adds Ollama.
- The owner's account is made before the door opens (`owner.py`), and sign-up is closed: nobody else can take the first account.
- `backup.py` copies the books while people work, checks every copy, and checks an archive completely before it replaces anything.
- Reports: the ledger lines are worked out once and kept until something changes; after each save that happens in the background.
  With 40,000 entries a report takes 0.04-0.3 s instead of 1-1.5 s (2011 laptop), and the memory use is about 90 MB.

## 5. Our own model (`model/`)

One small fine-tuned model (Qwen3-1.7B or 0.6B + LoRA) trained on exactly the app's jobs: the understand
JSON, formulas for word problems, accounting entries, and honest "not found" answers. Trained on a free cloud GPU,
checked with `make fit`-style scoring, published only if it beats the base model.
Why it makes the app faster: the understand step can run on a 0.6B model that knows the JSON by heart.

## 6. Speed list

1. Rules before the model (most answers in ~0 s). ✓ for calc/live/news; books lookups next.
2. Chat: one understand call, JSON, no thinking, ≤ 80 output tokens, small `num_ctx`.
3. Fixed system prompts first, changing parts (date, question) last: Ollama reuses its prompt cache. ✓
4. Model stays loaded (`KEEP_ALIVE`) and warms up when the page opens. ✓
5. Caches: web results 1 h ✓, understand results per question, books reports by SQL with indexes.
6. Small context: 2 doc pieces ✓, history only for follow-ups ✓, web pages cut to the best passages ✓.
7. Streaming + keep-alive ✓; timings per step in the answer's footer to find what is slow.
8. Later: a small model (our fine-tune) for understanding, the bigger one only for long answers.

## 7. Build order

| Step | What | Done when |
|---|---|---|
| 0 ✓ | Split `server.py` into `llm.py`, `intent.py`, `checks.py` with no behaviour change | all tests pass, same answers |
| 1 ✓ | `intent.py`: understand step for internet questions + training log | follow-ups and vague questions search the right thing |
| 2 ✓ | `books.py`: roles, permissions, users; superadmin screen | owner can create a role and a user |
| 3 ✓ | `books.py` + books page: items, purchase, sale, payment, expense, reports, audit log | a full day of entries balances |
| 4 ✓ | Books by chat: understand → confirm card → Do it; custom columns | entries and admin by plain sentences |
| 5 ✓ | `ledger.py`, `invoice.py`: statements, GST, returns, transfers, closed periods | random books always balance |
| 6 | `model/`: dataset from the app's real prompts, train, eval, publish | our model beats the base on the app's jobs |
