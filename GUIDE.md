# AI Edge Lab: full guide

Everything in detail: every setting, tuning for weak hardware, testing, troubleshooting.
New here? Start with the short [README](README.md).

## Contents
1. [Quick start](#1-quick-start)
2. [Requirements](#2-requirements)
3. [Configuration (.env)](#3-configuration-env)
4. [Answer from your documents (RAG)](#4-answer-from-your-documents-rag) · [Internet search](#4b-internet-search-optional)
5. [Models: which one and why](#5-models-which-one-and-why)
6. [Limited hardware: what is protected and tuned](#6-limited-hardware-what-is-protected-and-tuned)
7. [ESP32](#7-esp32) · [Plan my day](#7b-plan-my-day)
8. [Home server (Docker): Jellyfin, Home Assistant, Tailscale](#8-home-server-docker)
9. [Testing](#9-testing)
10. [All commands](#10-all-commands)
11. [Troubleshooting](#11-troubleshooting)
12. [Project layout](#12-project-layout)
13. [RAG vs fine-tuning](#13-rag-vs-fine-tuning)

---

## 1. Quick start

```bash
git clone https://github.com/pinesh-addweb/local-ai-edge-lab.git ai-edge-lab && cd ai-edge-lab
make setup      # creates .env, installs Ollama (no sudo), downloads models, indexes example docs, runs tests
make start      # starts Ollama + chat server
```
Open **http://localhost:8080**, tick **use my docs**, ask *"When does the guest Wi-Fi password change?"*.

Then point it at your own files:
```bash
nano .env               # RAG_DOCS=/path/to/your/docs   (folder or a single file)
make index              # build the search index
make ask Q="How do we deploy?"
```

`make setup` is safe to re-run: it keeps your `.env`, skips models already downloaded and skips the index if it exists.
First run downloads Ollama (~1.5 GB) and the models in `MODELS` (~1–3 GB): allow 10–40 min depending on your connection.

---

## 2. Requirements

| | Minimum | Recommended |
|---|---|---|
| OS | Linux x86_64 or arm64 (Ubuntu 20.04+, Raspberry Pi OS 64-bit) | same |
| RAM | 4 GB total, **≥ 2.5 GB free** | 8 GB+ |
| Disk | 5 GB free | 10 GB+ |
| CPU | any 4-core with AVX (2011+) / Raspberry Pi 5 | AVX2 CPU or Pi 5 with active cooler |
| Software | `python3` 3.8+, `curl`, `make` | `zstd` (for the no-sudo Ollama install) |
| Optional | Docker + Compose v2 (home server) | `pdftotext` (`poppler-utils`) for PDFs |

```bash
sudo apt install -y python3 curl make zstd poppler-utils     # Debian / Ubuntu / Raspberry Pi OS
```

**Ollama install options** (`make setup` picks automatically):
- Ollama already installed system-wide → it is used.
- Otherwise it is installed into `./ollama/` **without sudo** (needs `zstd`); models then live in `./models/`.
- Prefer a system install (recommended on Raspberry Pi): `OLLAMA_INSTALL=system make setup`.

Check what your machine can run: `make check` (RAM, CPU features, temperature, suggested model size).

---

## 3. Configuration (.env)

`make setup` copies `.env.example` → `.env`. Edit `.env`, then `make restart`.
`.env` is private (git-ignored). Any setting can also be given for one command: `MODEL=qwen3:1.7b make ask Q="..."`.

**Models**
| Setting | Default | Meaning |
|---|---|---|
| `MODELS` | `"qwen3:1.7b"` | models `make setup` / `make models` downloads (space separated) |
| `MODEL` | `qwen3:1.7b` | model for ESP32 `/ask` and `make ask` (`make fit` sets it) (the browser page lets you pick any) |
| `EMBED_MODEL` | `nomic-embed-text` | search (embedding) model. Changing it needs `make index` |

**Server**
| Setting | Default | Meaning |
|---|---|---|
| `PORT` | `8080` | chat page + ESP32 endpoint |
| `BIND` | `127.0.0.1` | who can connect: `127.0.0.1` this computer only, `0.0.0.0` also phones / PCs / ESP32 on your network |
| `ACCOUNTS` | `1` | sign up / log in; each account's chats are saved on the server in `.data/` (private files, passwords hashed with PBKDF2). The first account is the owner: only it can use Plan my day, notes, sending and Connections. `0` = no sign-in, chats stay in the browser |
| `SIGNUP` / `SESSION_DAYS` | `1` / `30` | `0` = no new accounts (the first one is always allowed) / days you stay signed in |
| `ACCESS_TOKEN` | *(empty)* | API password for devices without an account (the ESP32: `X-Token` or `Authorization: Bearer` header). With `ACCOUNTS=0` also the chat page's sign-in password |
| `ALLOWED_HOSTS` | *(empty)* | extra host names the page is opened at (IP addresses and this computer's name always work); blocks DNS-rebinding attacks from web pages |
| `MAX_BODY_BYTES` / `MAX_NUM_CTX` / `MAX_NUM_PREDICT` | `1000000` / `8192` / `4096` | request limits: body size, and the largest context / answer a client may ask the model for |
| `RAG` | `0` | `1` = ESP32 `/ask` also answers from your docs |
| `CHAT_SYSTEM` | "helpful, same language as user, concise" | system prompt for browser chat without docs |
| `SYSTEM` | short voice-assistant prompt | system prompt for plain (non-doc) ESP32 answers |

**Your documents (RAG)**
| Setting | Default | Meaning |
|---|---|---|
| `RAG_DOCS` | `./docs` | folder **or single file** to index |
| `RAG_K` | `2` | chunks sent to the model per question (more = more complete, slower) |
| `RAG_CHUNK` | `600` | chunk size in characters (re-index after changing) |
| `RAG_MAX_CHARS` | `1400` | hard cap on document text per question |
| `RAG_KEYWORD_WEIGHT` | `0.15` | hybrid search: weight of exact keyword matches (0 = meaning only) |
| `RAG_SKIP` | *(empty)* | extra folder names to skip, comma separated |
| `RAG_TEMPERATURE` | `0.1` | lower = sticks closer to the documents |
| `RAG_MAX_TOKENS` | `200` | max answer length for doc questions |
| `RAG_BATCH` | `8` | chunks embedded per request while indexing (lower = gentler on CPU) |

**Internet (optional: only when "use internet" is ticked)**
| Setting | Default | Meaning |
|---|---|---|
| `WEB_SEARCH` | `wikipedia` | `wikipedia` (no setup, general facts) or `searxng` (full web, your own SearXNG) |
| `SEARXNG_URL` | `http://localhost:8888` | your SearXNG (start: `cd home-server && docker compose --profile search up -d`) |
| `WEB_RESULTS` | `4` | web results given to the model |
| `WEB_FETCH` | `0` | also read the full text of the top N result pages (more accurate, slower) |
| `WEB_MIN_MATCH` | `0.4` | drop results containing less than 40% of the question's key words |
| `WEB` | `0` | `1` = ESP32 `/ask` also searches the internet |

**Ollama / limited hardware**
| Setting | Default | Meaning |
|---|---|---|
| `OLLAMA_URL` | `http://localhost:11434` | AI engine address |
| `KEEP_ALIVE` | `5m` | idle time before a model is unloaded from RAM |
| `OLLAMA_MAX_LOADED_MODELS` | `2` | models in RAM at once (chat + search) |
| `OLLAMA_NUM_PARALLEL` | `1` | parallel requests per model |
| `OLLAMA_CONTEXT_LENGTH` | `4096` | max prompt+answer tokens |
| `LAB_NICE` | `10` | CPU priority of the engine (0 normal … 19 lowest): desktop stays responsive |
| `MIN_FREE_MB` | `700` | **RAM guard**: refuse to load a model if less RAM would stay free |
| `MAX_HISTORY` | `6` | chat messages sent per request (older ones dropped) |
| `CHAT_MAX_TOKENS` | `400` | max answer length in normal chat |
| `THINK_MAX_TOKENS` | `1500` | budget when "think" is ticked (reasoning + answer) |

Never-indexed folders: `credentials`, `secrets`, `docs-removed-from-repo`, `.git`, `node_modules`, `vendor`, …
Never-indexed files: names containing `credential`, `secret`, `password`, and `.env`, `.key`, `.pem`.

---

## 4. Answer from your documents (RAG)

Small models don't know your project and **invent answers**. RAG fixes that: before answering, the most relevant
pieces of *your* files are found and given to the model with the instruction to answer **only** from them, citing
the source, or to say *"I don't find that in your documents."*

```
make index:  your files → paragraphs/code blocks → ~600-char chunks (+ section heading) → embeddings → rag-index.json
question:    hybrid search (meaning + keywords) → top 2 chunks → model answers from them → reply + sources
```

**Steps**
```bash
nano .env                        # RAG_DOCS=/home/me/project/docs   (or one file)
make index                       # build/refresh the index
make search Q="refund policy"    # see which chunks match (no model needed)
make ask Q="What happens on a refund?"
make start                       # browser: tick "use my docs"
```
- **Supported:** `.md .txt .rst .csv .json .yml .html .xml .pdf .docx` and code (`.php .module .twig .js .ts .py .css .sql .ino` …). Files > 2 MB and scanned PDFs (images) are skipped.
- **Re-index after changing files.** Unchanged chunks are reused, so updates take seconds.
- **Large folders:** indexing shows time left, saves progress every ~80 chunks and **resumes** where it stopped
  (Ctrl+C is safe). On an old CPU expect ~5–10 chunks/min; on a Pi 5 or modern laptop much faster.
  Index what you actually ask about: `RAG_DOCS` can be one folder or one file, `RAG_SKIP` excludes folders.
- The index (`rag-index.json`) is a local file: questions are answered from it, not from the original files.

**Tips for accurate answers**
- Clear `##` sections and plain facts beat huge dumps. Each chunk carries its heading, so headings matter.
- Wrong answer? `make search Q="..."`: if the right text is not in the top 2, add a FAQ line or raise `RAG_K=3`.
- Measure it: put your questions in `tests/eval/private/<name>.json` and run `make eval` (see [Testing](#9-testing)).

---

## 4b. Internet search (optional)

Tick **use internet** in the chat to answer from fresh web results (prices, news, versions) with clickable sources.
Tick **use my docs** too and the model gets both, and is told to prefer your documents when they disagree:
a quick way to **validate** your documents against the web.

| `WEB_SEARCH` | Setup | Good for |
|---|---|---|
| `wikipedia` (default) | none | general facts, definitions, history |
| `searxng` | `cd home-server && docker compose --profile search up -d` | everything: queries Google, Bing, DuckDuckGo… for you, no API key, no tracking |

- **Privacy:** off by default. Only when ticked is the *question* sent to the search engine; your documents never leave the machine.
- **Off-topic results are dropped** (`WEB_MIN_MATCH`) before the model sees them: junk results made small models answer wrong in tests.
- **Speed:** web snippets add ~4 results of context: expect a slower first word on weak CPUs (~25 s on the test laptop).
- Test from the terminal: `WEB_SEARCH=searxng python3 pi-server/web.py "raspberry pi 5 price"`.
- Public search pages (e.g. DuckDuckGo HTML) block scripts, so they are not scraped; use SearXNG for full web search.

---

## 5. Models: which one and why

Scored with `make eval` on the 46-question Lumora test set (facts, tables, identifiers, multi-part,
reasoning, and questions that are **not** in the documents, where the right answer is "I don't find that").
Laptop: ThinkPad W520, 4-bit builds, `RAG_K=2`.

| Model | RAM | Accuracy | Says "not found" when it should | Notes |
|---|---|---|---|---|
| **qwen3:1.7b** (default) | ~1.7 GB | **98%** | 7/7 | best overall; also good at general chat and "use internet" |
| qwen3.5:0.8b | ~1.0 GB | good on docs | yes | smallest/fastest; weak at general questions (can drift into Chinese) |
| LFM2-1.2B-RAG | ~1.2 GB | good on docs | **no**: invents answers | not recommended |

More retrieved chunks fix the last misses: `RAG_K=3 RAG_MAX_CHARS=2000` found 62/62 answers (vs 61/62 with K=2),
at the cost of a slower first word.

Change model: edit `MODEL` / `MODELS` in `.env` → `make models` → `make restart`.
Try any model: `ollama pull <name>` (library: https://ollama.com/library, or GGUF from Hugging Face: `hf.co/<user>/<repo>:Q4_K_M`),
then `EVAL_MODELS="<name>" make eval` to score it on your questions.

**Prefer 4-bit (Q4_K_M) builds** on weak hardware: ~1.6× faster and ~30% less RAM than Q8, with little quality loss.
Avoid 7B+ models on a Pi or old laptop (< 2 tok/s).

---

## 6. Limited hardware: what is protected and tuned

Measured on a 2011 ThinkPad W520 (i7-2760QM, AVX only, ~4 GB free RAM, CPU often at 90 °C+).

| Problem seen | Fix in this project | Result |
|---|---|---|
| Laptop froze: 3 models loaded, swap 100% full | max 2 models in RAM, unload after 5 min idle, **RAM guard** (`MIN_FREE_MB`) refuses to load a model that would starve the system | no more swap storms; clear error in chat instead |
| Doc answers took 60–70 s | 2 small chunks instead of 4 large (1,400 → ~200–500 prompt tokens), fixed instructions first so Ollama reuses its prompt cache | 5–15 s |
| Long chats got slower every message | only the last `MAX_HISTORY` messages are sent | flat response time |
| Desktop unusable while the AI thinks | engine runs with `nice 10` | desktop stays responsive |
| Q8 models slow and large | 4-bit (Q4_K_M) models | ~1.6× faster, ~30% less RAM |
| Wrong text found for exact terms (names, codes) | hybrid search: meaning + keywords | test set: 21/22 → 22/22 found |
| Re-indexing a big folder = hours | incremental index (unchanged chunks reused), checkpoint + resume | edits re-index in seconds |
| Two requests at once doubled RAM/CPU | one generation at a time (others wait) | stable |

Tested and **not** worth it on this CPU: more threads than physical cores (slower), flash attention / q8 KV cache
(KV cache is only 4–34 MB here; model weights dominate RAM).

Free more RAM before heavy work: close Chrome/IDE, `sudo systemctl stop mysql clamav-daemon`.
Results are invalid if the CPU is above ~90 °C (it throttles): `make check` shows the temperature.

---

## 7. ESP32

The ESP32 can't run a useful model itself; it is the voice / sensor / relay front-end and asks the server over Wi-Fi.

```bash
curl -X POST http://localhost:8080/ask -d '{"q":"Hello, who are you?"}'     # simulate the ESP32 → {"a": "..."}
```
1. Arduino IDE → board **esp32** (Espressif) + library **ArduinoJson** v7.
2. Open `esp32/pi_bridge_client/pi_bridge_client.ino`, set `WIFI_SSID`, `WIFI_PASS`, `PI_URL` (`http://<server-ip>:8080/ask`)
   and `TOKEN` (the server's `ACCESS_TOKEN`, if set). The server needs `BIND=0.0.0.0` in `.env`.
3. Upload → Serial Monitor 115200 → type a question.
4. `RAG=1` in `.env` makes the ESP32 answer from your documents. Firewall: `sudo ufw allow 8080/tcp`.

Planned voice pipeline: `ESP32 mic → whisper.cpp (speech-to-text) → Ollama → Piper (text-to-speech) → ESP32 speaker`.

---

## 7b. Plan my day

The **Plan my day** button in the chat page writes today's to-do list (Meetings, Reply to, Do) from your mail,
chats, calendar and notes. It works only on this computer itself (`http://localhost:8080`), because it reads your mail.

Set any of these in `.env`, then `make restart`:

| Setting | Example | What it reads |
|---|---|---|
| `TODAY_NOTES` | `~/todo.md` | your own to-do or notes file: the quickest way to try it |
| `TODAY_ICS` | `~/calendar.ics` or a private iCal link | today's meetings (single, daily and weekly events) |
| `IMAP_HOST` `IMAP_USER` `IMAP_PASSWORD` | `imappro.zoho.in`, `you@company.com`, app password | mail from the last 2 days (`TODAY_MAIL_DAYS`) |
| `TODAY_MBOX` | Thunderbird `INBOX` file | mail stored on this computer, no password needed |
| `ROCKETCHAT_URL` `ROCKETCHAT_USER_ID` `ROCKETCHAT_TOKEN` | `https://chat.yourcompany.com` + token | your direct messages and messages that @mention you |

**Zoho Mail:** Settings → Mail Accounts → IMAP Access → enable. With two-step login, create an app-specific
password and use that. Use the exact server name Zoho shows on that page (organization accounts: `imappro.zoho.…`).
**Rocket.Chat:** your avatar → Profile → **Personal Access Tokens** → Add. Copy the token and user ID it shows
(only once) into `.env`. If the option is missing, your admin has to allow personal access tokens.
**Gmail:** turn on 2-step verification, create an app password, `IMAP_HOST=imap.gmail.com`.

**Send chat messages:** with Rocket.Chat connected, type for example `send sam: build is ready`, `tell sam that …`
or `ask sam if the PR is merged`. Simple wordings are understood instantly, others by the local model. A card shows
the person and the text, both editable: **nothing is sent until you click Send**. Only direct messages to one person.

**⚙ Connections** (chat page, this computer only): a fallback form for what is not in `.env` yet. It saves into `.env`;
anything already set in `.env` is shown read-only there (edit `.env`, then `make restart`).

Safety:
- **Read-only:** Plan my day opens mail read-only (nothing marked as read) and never sends, deletes or runs anything. Messages are only sent by your own click on Send.
- **Phishing never reaches the AI:** mails that ask for passwords or money, or try to give an AI instructions,
  are hidden from the model and listed as "possible phishing, check it yourself".
- **Private:** everything stays on this computer. Other devices are refused unless `TODAY_ALLOW_LAN=1` (with `BIND=0.0.0.0`; set `ACCESS_TOKEN` too).
- Terminal version: `python3 pi-server/today.py`.

## 8. Home server (Docker)

One `docker compose` file runs the AI plus optional services; same files on a laptop or Pi 5.
Full guide: [`home-server/README.md`](home-server/README.md).

| Service | Port | Profile |
|---|---|---|
| Ollama + chat/docs server | 11434, 8080 | always |
| Jellyfin (media) | 8096 | `media` |
| Home Assistant (can use the local AI as its assistant) | 8123 | `home` |
| Tailscale (private remote access) | – | `vpn` |
| SearXNG (private web search for "use internet") | 127.0.0.1:8888 | `search` |

```bash
make stop                                    # the Docker stack uses the same ports
cd home-server && cp .env.example .env && nano .env
docker compose up -d                         # AI only (recommended on a 4–8 GB machine)
docker compose --profile all up -d           # everything (Pi 5 8 GB+)
```

---

## 9. Testing

| Command | Needs | Checks |
|---|---|---|
| `make test` | nothing (offline) | 28 unit tests: make fit (RAM fit, question filter, winner choice, .env update), chunking, secret skipping, single-file index, incremental re-index, resume, hybrid search, HTML/CSV reading, prompt layout, web search parsing/filtering |
| `make smoke` | `make start` | end-to-end: Ollama, models, chat page, `/api/tags`, ESP32 `/ask`, streaming chat, doc search, chat with docs |
| `make eval` | `make start` | **accuracy + speed + RAM** of models on question sets with known answers |

**Built-in test data** (`docs/examples/`, fictional, safe to share). It is indexed by default, so a fresh clone can be
tested and models compared without any private data:

| File | Type | Tests |
|---|---|---|
| `smart-office-faq.md` | Markdown | simple facts, small reasoning |
| `lumora/product-manual.md` | Markdown + tables | specs, error-code table lookups |
| `lumora/it-security-policy.md`, `hr-handbook.md` | Markdown | rules, applying a rule to a situation |
| `lumora/api-reference.md` | Markdown + code | exact identifiers (`X-Lumora-Key`, `/v2/devices/{id}/commands`, status codes) |
| `lumora/release-notes.md` | Markdown | near-identical versions (3.2.0 vs 3.2.1): distractors |
| `lumora/meeting-notes-2026-11.md` | Markdown | people, dates, decisions |
| `lumora/warranty.csv` | CSV | table rows (read as `column: value`) |
| `lumora/device-inventory.json` | JSON | structured data |
| `lumora/faq.html` | HTML | tags/scripts stripped, headings kept |
| `lumora/office-network.yml` | YAML | config values |
| `lumora/lab-safety-checklist.docx` | Word | .docx reading |
| `lumora/support-chat-2026-11-28.txt` | plain text | conversation transcript |

Question sets: `tests/eval/example-faq.json` (16) and `tests/eval/lumora.json` (46), each question tagged by type
(`fact`, `table`, `identifier`, `multi`, `reasoning`, `version`, `meeting`, `format-*`, `unanswerable`): the report
shows per-type scores, so you see *where* a model is weak.

**Accuracy test on your own documents**: create `tests/eval/private/mydocs.json` (git-ignored):
```json
{"docs": "docs/mydocs",
 "questions": [
   {"q": "Which database is used?", "facts": [["mariadb"]]},
   {"q": "When are we not allowed to deploy?", "facts": [["friday"], ["15:00", "3 pm"]]},
   {"q": "What is the project budget?", "unanswerable": true},
   {"q": "Battery warranty in the USA?", "facts": [["6 month"]], "evidence": "region: USA", "type": "table"}
 ]}
```
`facts`: every group must appear in the answer (any word of a group). `unanswerable`: the model must say it is not in
the documents (catches invented answers). `evidence` (optional): text the search must retrieve, when the answer is
phrased differently from the source. `type` (optional): groups the score. Then:
```bash
EVAL_MODELS="qwen3.5:0.8b qwen3:1.7b" make eval      # table + results/eval-<date>.csv
```
It also reports **search misses** (the needed text was not retrieved), so you can tell search problems from model problems.

---

## 10. All commands

```
make setup      First-time setup after clone: .env, Ollama, models, doc index, tests
make fit        Best model for YOUR docs on THIS machine → .env  (DOCS=path N=20 PULL=1 CLEAN=1)
make start      Start Ollama + chat/ESP32 server (http://localhost:8080)
make stop       Stop what `make start` started
make restart    Restart (after editing .env)
make status     Running services, models in RAM, doc index, free RAM
make logs       Follow logs (.run/*.log)
make models     Download the models listed in MODELS / EMBED_MODEL
make index      (Re)build the doc index from RAG_DOCS or ./docs
make search     Show best doc chunks:   make search Q="wifi password"
make ask        Answer from your docs:  make ask Q="How do we deploy?"
make chat       Chat in the terminal with MODEL
make test       Offline unit tests
make smoke      End-to-end test against running services
make eval       Accuracy + speed + RAM test of models on your docs
make bench      Raw speed benchmark → results/*.csv
make check      System check: RAM, CPU, temperature, what model size fits
make docker-up  Home server in Docker (AI only)
make docker-down Stop the Docker home server
make clean      Remove generated files (keeps models, Ollama, .env)
```

---

## 11. Troubleshooting

| Problem | Fix |
|---|---|
| `zstd is needed to unpack Ollama` | `sudo apt install zstd && make setup`, or `OLLAMA_INSTALL=system make setup` |
| `Ollama not installed: run make setup` | run `make setup` |
| Chat shows *"Not enough free RAM for …"* | the RAM guard worked: close apps, choose a smaller model, or lower `MIN_FREE_MB` (risky) |
| Very slow / laptop hot | `make check`; close apps; keep `RAG_K=2`; use a Q4 model; let the CPU cool |
| *"I don't find that in your documents"* but it is there | `make search Q="..."`; if the text isn't in the top 2, reword the doc/add a FAQ line or `RAG_K=3`; if it is, use a stronger model (see §5) |
| Answers from old content | `make index` after changing files |
| `address already in use` on 8080 / 11434 | already running (`make status`), or the Docker stack is up (`make docker-down`) |
| `model not found` | `make models` (or `ollama pull <name>`) |
| PDFs not indexed | `sudo apt install poppler-utils`; scanned PDFs need OCR first |
| Free disk space | `ollama rm <model>` (with a local install: `./ollama/bin/ollama rm <model>`) |
| Logs | `make logs` (files in `.run/`) |

---

## 12. Project layout

```
ai-edge-lab/
├── Makefile                 all commands (make help)
├── .env.example             configuration template → .env (private)
├── pi-server/
│   ├── server.py            chat page + ESP32 /ask + RAM guard (stdlib only)
│   ├── rag.py               indexing + hybrid search + prompt building
│   ├── web.py               optional internet search (Wikipedia / SearXNG)
│   └── chat.html            browser chat
├── scripts/
│   ├── setup.sh             one-command setup
│   ├── lab.sh               start / stop / status / logs
│   ├── install_ollama.sh    Ollama install (local no-sudo, or system)
│   ├── fit.py               make fit: questions from your docs → score models → pick + save winner
│   ├── eval_models.py       accuracy + speed + RAM benchmark (shared scoring code)
│   ├── smoke_test.sh        end-to-end test
│   ├── bench.sh             raw speed benchmark
│   ├── check_system.sh      hardware check
│   └── lib.sh               shared helpers (.env loading, paths)
├── tests/
│   ├── test_rag.py          offline unit tests
│   └── eval/                question sets (private/ is git-ignored)
├── docs/examples/           fictional test dataset, 13 files in 8 formats (your docs/ files are git-ignored)
├── results/examples/        example benchmark output
├── esp32/pi_bridge_client/  Arduino sketch
└── home-server/             Docker: AI + Jellyfin + Home Assistant + Tailscale
```
Not in git (created by `make setup`/use): `ollama/`, `models/`, `rag-index.json`, `.run/`, `.env`, your `docs/`.

---

## 13. RAG vs fine-tuning

| | RAG (this project) | Fine-tuning (LoRA) |
|---|---|---|
| Teaches | facts from your documents | style / format / behaviour |
| Update | change files → `make index` (seconds–minutes) | retrain (hours) |
| Hardware | this laptop / Pi | NVIDIA GPU ≥ 8 GB or cloud (Colab, Unsloth) |
| Made-up answers | low: answers from retrieved text, cites sources, says "not found" | still invents facts |

Use **RAG for knowledge**. Fine-tune only to change *how* the model answers (e.g. always output your device-command
JSON), on a GPU machine, then export GGUF → `ollama create` → run it here.
