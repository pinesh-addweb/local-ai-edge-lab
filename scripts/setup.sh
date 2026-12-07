#!/usr/bin/env bash
# One-command setup after `git clone` (like `ddev start`):
#   make setup            # or: bash scripts/setup.sh
# Options (env): SKIP_MODELS=1 (no model downloads), SKIP_INDEX=1, OLLAMA_INSTALL=system
set -euo pipefail
cd "$(dirname "$0")/.."

c_step() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
c_step "1/6 Checking requirements"
command -v python3 >/dev/null || { echo "python3 is required"; exit 1; }
python3 -c 'import sys; assert sys.version_info >= (3, 8), "Python 3.8+ required"'
command -v curl >/dev/null || { echo "curl is required"; exit 1; }
echo "python3 $(python3 -V | cut -d' ' -f2), curl ok, $(uname -m), $(free -h | awk '/Mem:/{print $7}') RAM available"

c_step "2/6 Config (.env)"
if [ -f .env ]; then echo ".env exists: kept"; else cp .env.example .env && echo "created .env from .env.example (edit it to change models/docs)"; fi

. scripts/lib.sh
c_step "3/6 Ollama (AI engine)"
if [ -z "$OLLAMA_BIN" ]; then bash scripts/install_ollama.sh "${OLLAMA_INSTALL:-local}"; . scripts/lib.sh; fi
c_ok "using $OLLAMA_BIN"
bash scripts/lab.sh ollama || exit 1

c_step "4/6 Models"
if [ "${SKIP_MODELS:-0}" = 1 ]; then c_warn "skipped (SKIP_MODELS=1)"; else
  for m in $MODELS $EMBED_MODEL; do
    if has_model "$m"; then c_ok "$m (already downloaded)"
    else echo ">> pulling $m"; "$OLLAMA_BIN" pull "$m" || c_warn "$m failed: check the name at https://ollama.com/library"; fi
  done
fi

c_step "5/6 Document index (RAG)"
if [ "${SKIP_INDEX:-0}" = 1 ] || ! has_model "$EMBED_MODEL"; then c_warn "skipped (run: make index)"
elif [ -f rag-index.json ]; then c_ok "rag-index.json exists (rebuild: make index)"
else python3 pi-server/rag.py index; fi

c_step "6/6 Tests"
python3 -m unittest discover -s tests -q

c_step "Done"
cat <<MSG
  make start     start Ollama + chat server  → http://localhost:${PORT}
  make status    what is running
  make smoke     end-to-end test against the running services
  make help      all commands
MSG
