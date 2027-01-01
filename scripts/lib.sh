#!/usr/bin/env bash
# Shared helpers: sourced by the other scripts (not run directly).
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# New files only for you: the doc index, fit questions and results hold the text of your documents
umask 077
RUN_DIR="$ROOT/.run"
mkdir -p "$RUN_DIR"

# Load .env (fall back to the example so scripts work right after clone)
_envf="$ROOT/.env"; [ -f "$_envf" ] || _envf="$ROOT/.env.example"
_load_env() {  # values already set in the environment win: MODEL=x make ask
  local line key
  while IFS= read -r line || [ -n "$line" ]; do
    [[ "$line" =~ ^[[:space:]]*([A-Za-z_][A-Za-z0-9_]*)= ]] || continue
    key="${BASH_REMATCH[1]}"
    [ -n "${!key+x}" ] || eval "export $line"
  done < "$1"
}
_load_env "$_envf"

export OLLAMA_URL="${OLLAMA_URL:-http://localhost:11434}"
export OLLAMA_HOST="${OLLAMA_URL#http://}"     # so the ollama CLI talks to the same server
export PORT="${PORT:-8080}"
export OLLAMA_MAX_LOADED_MODELS="${OLLAMA_MAX_LOADED_MODELS:-2}" OLLAMA_NUM_PARALLEL="${OLLAMA_NUM_PARALLEL:-1}"
export OLLAMA_NO_CLOUD="${OLLAMA_NO_CLOUD:-1}"   # the AI engine does not call ollama.com by itself; models still download when you ask
export OLLAMA_CONTEXT_LENGTH="${OLLAMA_CONTEXT_LENGTH:-4096}"   # fixed: big defaults waste RAM on GPU machines
export LLAMA_ARG_CACHE_RAM="${LLAMA_ARG_CACHE_RAM:-128}"   # MB of old prompts kept for reuse; the default (8192) grew to 5 GB in an hour

# Ollama binary: project-local install wins, then system one
if [ -x "$ROOT/ollama/bin/ollama" ]; then
  OLLAMA_BIN="$ROOT/ollama/bin/ollama"
  export OLLAMA_MODELS="${OLLAMA_MODELS:-$ROOT/models}"   # local install keeps models in the project
else
  OLLAMA_BIN="$(command -v ollama || true)"
fi

c_ok()   { printf '\033[32m✓\033[0m %s\n' "$*"; }
c_warn() { printf '\033[33m!\033[0m %s\n' "$*"; }
c_err()  { printf '\033[31m✗\033[0m %s\n' "$*" >&2; }
c_step() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }

ollama_up()  { curl -sf -m 3 "$OLLAMA_URL/api/version" >/dev/null; }
server_up()  { curl -sf -m 3 -o /dev/null "http://localhost:$PORT/"; }
wait_for()   { local i; for i in $(seq 1 "${2:-30}"); do "$1" && return 0; sleep 1; done; return 1; }
has_model()  { "$OLLAMA_BIN" list 2>/dev/null | awk 'NR>1{print $1}' | grep -qx -e "$1" -e "$1:latest"; }
