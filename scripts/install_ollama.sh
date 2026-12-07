#!/usr/bin/env bash
# Install Ollama (the AI engine).
#   bash scripts/install_ollama.sh           # into ./ollama (no sudo; needs zstd)
#   bash scripts/install_ollama.sh system    # official installer, system-wide (sudo; best on Raspberry Pi)
set -euo pipefail
. "$(dirname "$0")/lib.sh"

if [ "${1:-local}" = "system" ]; then
  curl -fsSL https://ollama.com/install.sh | sh
  exit
fi
if [ -n "$OLLAMA_BIN" ]; then c_ok "Ollama already installed: $OLLAMA_BIN"; exit 0; fi

case "$(uname -m)" in
  x86_64|amd64) arch=amd64 ;;
  aarch64|arm64) arch=arm64 ;;
  *) c_err "Unsupported CPU $(uname -m)"; exit 1 ;;
esac
if ! command -v zstd >/dev/null; then
  c_err "zstd is needed to unpack Ollama. Install it, or install Ollama system-wide:"
  echo "    sudo apt install zstd && make setup"
  echo "    or: bash scripts/install_ollama.sh system"
  exit 1
fi
url="https://ollama.com/download/ollama-linux-$arch.tar.zst"
c_step "Downloading Ollama ($arch, ~1.5 GB) into $ROOT/ollama"
mkdir -p "$ROOT/ollama"
curl -fL --progress-bar "$url" | zstd -d | tar -x -C "$ROOT/ollama"
"$ROOT/ollama/bin/ollama" --version && c_ok "Ollama installed in ./ollama (no sudo)"
