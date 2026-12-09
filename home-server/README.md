# Home server (Docker): local AI + SearXNG + Jellyfin + Home Assistant + Tailscale

One `docker compose` setup, same files on a laptop (x86_64) and a Raspberry Pi 5 (arm64).
Use it instead of `make start` when you want everything to run as always-on services that restart on boot.

| Service | What | Open | Profile |
|---|---|---|---|
| **ollama** | AI engine (reuses `../models`, no re-download) | http://localhost:11434 (this machine only: it has no login) | always |
| **edge-lab** | chat page, "use my docs", "use internet", ESP32 `/ask` | http://IP:8080 | always |
| **searxng** | private web search for "use internet" | http://localhost:8888 (this machine only) | `search` |
| **jellyfin** | movies / music / photos streaming | http://IP:8096 | `media` |
| **homeassistant** | smart home; can use the local AI as its assistant | http://IP:8123 | `home` |
| **tailscale** | private VPN: reach everything from your phone anywhere | your Tailscale name/IP | `vpn` |

```
 phone / laptop (anywhere) ──Tailscale──┐
                                        ▼
ESP32 ──Wi-Fi──▶ [ home server: Pi 5 or laptop ]
                  ├─ edge-lab :8080 ──▶ ollama :11434 ◀── Home Assistant :8123 (Assist)
                  │        └──────────▶ searxng :8888 ──▶ web (only when "use internet" is ticked)
                  ├─ jellyfin :8096
                  └─ your docs (read-only)
```

---

## 1. Requirements

- Docker Engine 24+ with Compose v2 (`docker compose version`). Raspberry Pi OS 64-bit: `curl -fsSL https://get.docker.com | sh`,
  then `sudo usermod -aG docker $USER` and log in again.
- The project cloned and `make setup` run once (creates `.env`, downloads models into `../models`).
  On a machine with no models yet, see step 4.
- Free RAM: AI only ~3 GB; + SearXNG ~0.3 GB; + Jellyfin ~0.5 GB; + Home Assistant ~0.5 GB.

## 2. Configure

```bash
cd ~/ai-edge-lab/home-server
cp .env.example .env          # first time only
nano .env
```
| Setting | Default | Meaning |
|---|---|---|
| `DOCS_DIR` | `../docs` | your documents, mounted read-only |
| `MODELS_DIR` | `../models` | models folder shared with `make setup` |
| `MODEL` | `qwen3:1.7b` | model for ESP32 `/ask` (the chat page lets you pick any) |
| `RAG` | `1` | ESP32 `/ask` answers from your docs |
| `CHAT_PORT` / `OLLAMA_PORT` | `8080` / `11434` | host ports (change them to run next to `make start`) |
| `ACCESS_TOKEN` | – | password for the chat from other devices (sign-in page; ESP32 `X-Token` header). Set it: the chat is open to your network |
| `ALLOWED_HOSTS` | – | extra names the chat is opened at (IP addresses always work), e.g. your Tailscale name |
| `OLLAMA_MEM_LIMIT` | `6g` | hard RAM cap for the AI engine |
| `UID` / `GID` | `1000` | your ids (`id -u`, `id -g`): files the chat writes stay yours |
| `WEB_SEARCH` | `wikipedia` | `searxng` after starting the `search` profile |
| `SEARXNG_SECRET` | `change-me` | random string: `openssl rand -hex 32` |
| `MEDIA_DIR` | `./media` | Jellyfin library folder |
| `TZ` | `Asia/Kolkata` | time zone for Home Assistant |
| `TS_AUTHKEY` / `TS_HOSTNAME` | – / `edge-lab` | Tailscale auth key and device name |

**Not available in Docker:** Plan my day, sending chat messages, ⚙ Connections and notes to yourself. They read your
mail and chat accounts, so they only answer requests from the computer itself, and behind Docker's port map no
request looks like that. Use `make start` for them.

## 3. Start

The Docker stack uses the same ports as `make start`: stop that first (or change the ports in `.env`).
```bash
cd ~/ai-edge-lab && make stop
cd home-server
docker compose up -d                                 # AI only (recommended on a 4–8 GB machine)
docker compose --profile search up -d                # + SearXNG, then set WEB_SEARCH=searxng in .env
docker compose --profile media --profile search up -d   # profiles can be combined
docker compose --profile all up -d                   # everything (Pi 5 8 GB+)
docker compose ps                                    # status (edge-lab shows "healthy" when ready)
docker compose logs -f edge-lab                      # logs
docker compose --profile all down                    # stop everything
```
Shortcut from the project root: `make docker-up` / `make docker-down`.
Services restart automatically after a reboot (`restart: unless-stopped`).

## 4. Models and documents (inside Docker)

```bash
docker compose exec ollama ollama list                       # models it sees (from MODELS_DIR)
docker compose exec ollama ollama pull qwen3:1.7b            # chat model (needed on a fresh machine)
docker compose exec ollama ollama pull nomic-embed-text      # search model for "use my docs"
docker compose exec edge-lab python3 pi-server/rag.py index  # index DOCS_DIR
```
Models pulled inside Docker are written as root into `MODELS_DIR`; that is fine for Docker, but a non-Docker
Ollama running as your user cannot delete them later (`sudo rm` or `docker compose exec ollama ollama rm <name>`).
Indexing an old CPU does ~5–10 chunks/min; it saves progress and resumes if stopped.
PDFs need `pdftotext`, which the slim Python image lacks: convert them to `.md`/`.txt`, or use `.docx`.

## 5. Check it works

```bash
curl -s http://localhost:8080/health                            # {"ok": true, "model": ..., "free_mb": ...}
curl -s -X POST http://localhost:8080/ask -d '{"q":"Hello"}'   # ESP32 endpoint
```
Then open http://localhost:8080 (or http://<server-ip>:8080 from another device on your Wi-Fi).

## 6. SearXNG (internet search for the AI)

`docker compose --profile search up -d`, set `WEB_SEARCH=searxng` in **this** `.env` (Docker) or in `~/ai-edge-lab/.env`
(with `make start`, also set `SEARXNG_URL=http://localhost:8888`), then restart the chat.
SearXNG only listens on 127.0.0.1. It queries Google, Bing, DuckDuckGo… on your behalf: no API key, no tracking.
Config: `searxng/settings.yml` (JSON output must stay enabled).

## 7. Home Assistant ⇄ your local AI

1. `docker compose --profile home up -d` → open http://IP:8123 → create the owner account.
2. Settings → Devices & services → Add integration → **Ollama** → URL `http://localhost:11434` → model `qwen3:1.7b`.
3. Settings → Voice assistants → Assist → Conversation agent: **Ollama**. Enable "Control Home Assistant" to let it switch lights etc.
4. ESP32 voice satellites: use **ESPHome** (the add-on store is not available in Docker installs; run the ESPHome
   dashboard container or the `esphome` CLI).

## 8. Jellyfin

`docker compose --profile media up -d` → put media in `MEDIA_DIR` (`Movies/`, `Music/`, …) → http://IP:8096 →
setup wizard → add a library pointing at `/media/...`. Phone/TV: "Jellyfin" app → `http://IP:8096`
(or the Tailscale name when away). An old CPU can't transcode 4K: play files in formats your devices support directly.

## 9. Tailscale (remote access without opening ports)

1. Create an auth key: https://login.tailscale.com/admin/settings/keys → put it in `.env` as `TS_AUTHKEY`.
2. `docker compose --profile vpn up -d` → install Tailscale on your phone with the same account.
3. With MagicDNS on (default), open `http://edge-lab:8080`, `:8096`, `:8123` from anywhere. Nothing is exposed to the public internet.

## Data & backups

Service settings live in `home-server/data/` (git-ignored). Back up that folder and `.env`.

## Resource guide

| Machine | Suggested |
|---|---|
| Old laptop (~4 GB free RAM) | AI only, or AI + SearXNG; close other apps |
| Pi 5 8 GB | everything; model `qwen3:1.7b` |
| Pi 5 16 GB | everything; can try a 3–4B model (score it first with `make eval`) |

## Troubleshooting

| Problem | Fix |
|---|---|
| `port is already allocated` | `make stop` in the project root, or change `CHAT_PORT` / `OLLAMA_PORT` |
| edge-lab `unhealthy` | `docker compose logs edge-lab`; check `ollama` is running |
| "use internet" says *web search failed* | `docker compose --profile search up -d`; with Docker the chat reaches it at `http://searxng:8080` automatically |
| Chat: *Not enough free RAM* | RAM guard: stop other services/apps or use a smaller model |
| Permission denied on `rag-index.json` | set `UID`/`GID` in `.env` to your `id -u` / `id -g`, then `docker compose up -d` |
