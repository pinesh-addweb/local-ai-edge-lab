# AI Edge Lab

**A private AI helper that reads your documents and answers your questions, on your own computer.**
Before it starts, it **tests which AI model works best on your machine**, so even an old laptop or a Raspberry Pi gives good answers.

**[Website and full guide →](https://pinesh-addweb.github.io/local-ai-edge-lab/)**

[What it does](#what-it-does) · [Books for a small shop](#books-accounting-for-a-small-shop) · [On a server](#the-books-on-your-server) · [How it works](#how-it-works) · [Start in 3 steps](#start-in-3-steps) · [Find the best model](#find-the-best-model-make-fit) · [Use it](#use-it) · [Settings](#settings) · [Help](#help) · [Full guide](https://pinesh-addweb.github.io/local-ai-edge-lab/guide.html)

---

## What it does

1. **You give it your files.** Notes, manuals, policies, spreadsheets (CSV), web pages, code.
2. **You ask a question.** *"When does the guest Wi-Fi password change?"*
3. **It finds the right part of your files and answers**, and shows where it found it.
4. **If the answer is not in your files, it says so** instead of guessing. Small models still make mistakes:
   check the sources it shows.

Your files and the AI stay on your computer: no cloud AI, no account, no cost per question.
It goes online only for live facts (weather, prices, news, "latest" questions) and web search, sending just the
question. To never go online, set `AUTO_WEB=0` and `LIVE=0` in `.env`.

## Books: accounting for a small shop

> The newest version of the books is on the branch `granite`: add `-b granite` to the `git clone` commands below. `main` is the version before it.

Open **http://localhost:8080/books** and write what happened, in simple English, Hindi (typed in English letters) or Gujarati (ગુજરાતી, or typed in English letters):

| You type | It shows a card to check, then saves |
|---|---|
| `sold 5 bags rice to Ramesh at 1200 cash` | a sale with GST, stock and cash updated, and an invoice to print |
| `ramesh ne 2000 diye upi` | money received in the bank, the balance goes down |
| `Ramesh returned 1 bag rice` | goods back, a credit note |
| `deposited 5000 in bank` | cash to bank |
| `balance sheet` · `profit this month` · `who owes me money` | the report, at once |
| `how much did I sell to Gita this month` · `ગીતાએ ગયા મહિને કેટલું લીધું` | only Gita's figures |

- **Questions in your own words:** about one person, item, kind of expense or period: `top 3 customers`, `rent last month`, `kumar traders se kitna chawal kharida`, `compare sales of this month and last month`. A name that is not in your books gets a question back, never somebody else's figures.
- **Everyday quantities and slips:** `dedh kilo` is 1.5 kg, `saadhe teen` is 3.5, `baki` is credit. The card warns when a price is far from the usual one or the stock is too low. `2 bag rice kharab ho gaya` takes spoiled goods out of the stock.
- **Godowns:** keep goods in several places, move them, count each place, and say it in a sentence: `moved 30 bags rice from shop to godown`, `10 બોરી ચોખા દુકાનથી ગોડાઉનમાં મોકલ્યા`.
- **Several bank accounts:** `received 5000 from Ramesh in SBI`, `moved 5000 from HDFC to SBI`, `SBI balance`.
- **Quotations:** `quotation for Ramesh: 5 bags rice at 1200`. Print it, and make it a sale with one press when they agree.
- **WhatsApp:** a bill, a quotation or a payment reminder, written in English, Gujarati or Hindi. WhatsApp opens with the message ready and you press send; no paid WhatsApp service.
- **Barcodes, batches and expiry dates:** scan goods into a bill with a USB or Bluetooth scanner. What expires first is sold first, goods past their date can't be sold by batch, and the home page shows what expires within 30 days. `what will expire soon`
- **Gujarati dialects:** common words of Surti, Kathiyawadi, Bhavnagari, Mehsani, Charotari and Amdavadi (આઇપા, દીધેલ, આલ્યા, ગ્યો, ચેટલા) are read by themselves, nothing to choose. The list is in `pi-server/dialects.py`; native speakers are welcome to add to it.
- **Screens in English, Gujarati and Hindi**, and a GST Excel file for the accountant.
- **Real double-entry books:** ledgers, trial balance, profit and loss, balance sheet, GST by rate, overdue money, stock at average cost. Both sides always agree: the tests check it on random books.
- **Code does all the maths.** Nothing is saved before you press Save. If a sentence is not clear, it asks instead of guessing.
- **Nothing is erased.** A change is a reverse entry plus the corrected one; every step is in the activity log; old periods can be closed.
- **The owner decides who may do what.** Roles for cashier, accountant, store keeper or your own, checked on the server for every page, form, sentence and file.
- **Forms, Excel and CSV** import and export too. Try it with made-up data: `make demo`.

### Our own small model

Common sentences are read by rules, **without any AI model**, at once, even on an old laptop. For the unusual ones we trained our own:
IBM's open [Granite 4.0 350M](https://huggingface.co/ibm-granite/granite-4.0-350m), fine-tuned only for shop entries. It is 237 MB and answers in
about 1 to 3 seconds on a laptop from 2011, without a graphics card and without the internet.

The whole app on 180 made-up sentences it had never seen (1 January 2027):

| Right | Asked the person | Wrong |
|---|---|---|
| 145 | 31 (22 of them had to be asked) | 4 |

A wrong reading shows on the card before you save: always look at the card. **Not tested with sentences of real shopkeepers yet**; if you have
some, without real names, please open an issue.

The model is **not published yet**: a second training is planned first. Without it the app works too, and asks more often. How it is made and tested:
[`model/`](model/README.md).

**What it is not:** a replacement for Oracle, Tally or your accountant. It has one shop and one cash box, and
no payroll, e-invoice, GST return filing or foreign money. Hindi has to be typed in English letters. Let an accountant check the GST and the reports before you rely on them.

## The books on your server

You need a Linux server with [Docker](https://docs.docker.com/engine/install/), 512 MB of memory and 1 GB of disk. It asks for three things: the web address, the owner's name and a password.

```bash
git clone https://github.com/pinesh-addweb/local-ai-edge-lab.git ai-edge-lab && cd ai-edge-lab
./books install
```

| Address you give | What you get |
|---|---|
| `shop.example.com` (its DNS points to the server, ports 80 and 443 are open) | HTTPS; the certificate comes and is renewed by itself |
| `wifi` | every device on your network, **not encrypted**: only where you trust everybody |
| *(nothing)* | this computer only, to try it |

| Command | What it does |
|---|---|
| `./books update` | backup, newest version, start; if that does not start, it goes back to the old one by itself |
| `./books backup` / `backups` / `restore NAME` | every 6 hours one is made by itself when something changed; 14 days and 12 months are kept in `deploy/backups` |
| `./books ai on` / `off` | the AI chat: needs about 3 GB more memory and 8 GB of disk |
| `./books password` | a new password for the owner |

Copy `deploy/backups` to another computer now and then: a backup on the same disk does not help when the disk breaks.
One installation is for one shop.

## How it works

```
  1. READ                    2. TEST                          3. ANSWER
  your files  ──────▶  write questions from your files  ──▶  you ask in the browser
  cut into small       try every AI model that fits          it finds the 2 best pieces
  pieces + index       pick the best + fastest one           the AI answers from them
```

- **Read:** your files are cut into small pieces and indexed, so it can find the right piece quickly (meaning *and* exact words).
- **Test:** `make fit` checks your computer's free memory, writes test questions from your files, and scores each model on them.
- **Answer:** only the best matching pieces go to the AI, which keeps answers fast on weak hardware.

Most "which model can I run?" tools only guess from your computer's specs.
This one **measures** answer quality on **your** documents, on **your** machine.

## Start in 3 steps

You need Linux or a Raspberry Pi (64-bit), Python 3.8+, about 4 GB of free RAM and 5 GB of disk.

```bash
git clone https://github.com/pinesh-addweb/local-ai-edge-lab.git ai-edge-lab && cd ai-edge-lab
make setup     # 1. installs everything (no sudo, no Python packages) and downloads a model
make fit       # 2. finds the best model for your files on this machine
make start     # 3. open http://localhost:8080
```

It starts with example files, so you can try it at once. To use **your** files, put their folder in `.env` (`RAG_DOCS=/path/to/your/files`), then run `make index` and `make fit`.

## Find the best model (`make fit`)

```
make fit
```
It checks your computer's free memory, writes test questions from your files (plus trick questions that are
**not** in them), runs every model that fits, and saves the winner to `.env`.
**The winner** is the fastest model that is as honest as the best one and within 5 points of its score.

Real run on the test laptop: ThinkPad W520 from 2011 (Intel i7-2760QM, no graphics card, 3.7 GB free memory),
10 questions written from the example files + 2 trick questions, **6 minutes** in total:

| Model | Score | Right answers | Said "not found" (trick questions) | First word | Memory |
|---|---|---|---|---|---|
| **qwen3.5:0.8b** ← winner | 100% | 10/10 | 2/2 | 9.3 s | 2.4 GB |
| qwen3:1.7b | 100% | 10/10 | 2/2 | 13.0 s | 2.3 GB |

Both were perfect on these files, so the faster one won. Twelve questions can't tell two good models apart
reliably (a 10/10 fits a true accuracy anywhere above about 72%), so `make fit` now writes 20 by default. For general chat without documents qwen3:1.7b is
clearly better, so a fresh setup starts with it and `make fit` then picks for **your** files.

| Option | What it does |
|---|---|
| `make fit DOCS=~/my-files` | test on another folder |
| `make fit N=40` | more questions (more exact, slower) |
| `make fit PULL=1 CLEAN=1` | also download recommended small models that fit, delete the ones that lose |

The questions are saved in `.run/`: you can read and edit them.

## Use it

| Where | How |
|---|---|
| **Browser** | `make start` → http://localhost:8080 → create your account → tick **use my docs** |
| **Accounts** | everyone signs up and gets their own saved chats (on this server). The **first account is the owner**: only it can use Plan my day, notes, sending and Connections. `SIGNUP=0` closes sign-up |
| **Phone or other PC** | set `BIND=0.0.0.0` (and a password: `ACCESS_TOKEN`) in `.env` → same Wi-Fi → `http://<this-computer's-IP>:8080` |
| **Terminal** | `make ask Q="How do we deploy?"` |
| **ESP32 board** | `BIND=0.0.0.0` in `.env`, then send `{"q": "..."}` to `http://<IP>:8080/ask` ([example](esp32/pi_bridge_client/pi_bridge_client.ino)) |
| **Internet search** (optional) | tick **use internet** in the chat (only the question is sent) |
| **Plan my day** (optional) | button in the chat: today's to-do list from your mail, team chat, calendar and notes (read-only, this computer only). Connect them in `.env` or **⚙ Connections**: [guide](GUIDE.md#7b-plan-my-day) |
| **Send a chat message** (optional) | type `send sam: build is ready` or `ask sam if the PR is merged`: the AI drafts it, **you click Send** |
| **Online test (free)** | GitHub → **Code → Codespaces → Create codespace**: installs everything and starts the chat (5–10 min the first time). Port 8080 is made public: `https://<codespace>-8080.app.github.dev`, sign-in required. About 60 free hours a month; it sleeps after 30 min idle |
| **Always-on home server** | Docker, with Home Assistant, Jellyfin and Tailscale: [home-server/README.md](home-server/README.md) |

## Settings

Everything is in `.env` (created by `make setup`). The ones you may change:

| Setting | Example | Meaning |
|---|---|---|
| `RAG_DOCS` | `/home/me/notes` | your files (a folder or one file) |
| `MODEL` | `qwen3:1.7b` | the AI model (`make fit` sets it) |
| `PORT` | `8080` | web page port |
| `BIND` | `127.0.0.1` | `0.0.0.0` lets phones, other PCs and the ESP32 in |
| `ACCOUNTS` / `SIGNUP` | `1` / `1` | sign-in with saved chats per account / new accounts allowed |
| `ACCESS_TOKEN` | *(random text)* | API password for devices without an account (the ESP32: `X-Token` header) |
| `MIN_FREE_MB` | `700` | RAM always kept free, so the computer never freezes |
| `WEB_SEARCH` | `wikipedia` | internet search: `wikipedia` or your own `searxng` |

All settings: [GUIDE.md → Configuration](GUIDE.md#3-configuration-env).

| Command | What it does |
|---|---|
| `make start` / `make stop` | start / stop |
| `make index` | re-read your files after changes |
| `make fit` | pick the best model again |
| `make status` | what is running, free RAM |
| `make test` | offline tests |
| `make demo` / `make usecases` | fill empty books with made-up data / run every accounting use case |
| `make help` | all commands |

## Help

| Problem | Fix |
|---|---|
| Page does not open | `make start`, then `make status` |
| *"Not enough free RAM"* | close some apps, or run `make fit` to pick a smaller model |
| Answers are slow | normal on old CPUs (5–20 s); keep fewer apps open |
| *"I don't find that"* for something in your files | `make index` again; check `RAG_DOCS` in `.env` |

More: [GUIDE.md](GUIDE.md) (every detail) · [home-server/README.md](home-server/README.md) (Docker).

## Credits

- **Developer:** Pinesh ([pinesh-addweb](https://github.com/pinesh-addweb))
- **Supporting organization:** AddWeb Solution

## License

[MIT](LICENSE): free to use, change and share.

The chat page uses the [Inter](https://rsms.me/inter/) font, bundled under the [SIL Open Font License](pi-server/fonts/Inter-LICENSE.txt).
