#!/usr/bin/env bash
# Publish the GGUF to ollama.com, so anyone can:  ollama pull <user>/edge-lab-1.7b
#
#   bash model/publish/push_ollama.sh [user/name]     # default: ollama_repo in model/config.yaml
#
# One-time: make an account on https://ollama.com, then add this machine's key
# (cat ~/.ollama/id_ed25519.pub) under Settings > Ollama keys. Refuses unless eval/compare.py passed (FORCE=1 to skip).
set -euo pipefail
cd "$(dirname "$0")/.."                       # model/
cfg() { python3 -c "import common; print(common.read_config()['$1'])"; }
NAME="$(cfg output_name)"
REPO="${1:-$(cfg ollama_repo)}"
[ -n "$REPO" ] || { echo "Give the target: bash model/publish/push_ollama.sh <ollama-user>/$NAME"; exit 1; }
[ -f "outputs/$NAME/Modelfile" ] || { echo "No outputs/$NAME/Modelfile: run model/export/to_gguf.sh first"; exit 1; }
if [ "${FORCE:-0}" != 1 ]; then
  python3 - "$NAME" <<'PY' || { echo "Not publishing: the eval did not pass (FORCE=1 to override)"; exit 1; }
import json, sys, common
r = json.load(open(common.RESULTS))
sys.exit(0 if r.get("passed") and r.get("tuned", "").split(":")[0] == sys.argv[1] else 1)
PY
fi
cd "outputs/$NAME"
ollama create "$REPO" -f Modelfile
ollama push "$REPO"
echo "Published: https://ollama.com/$REPO   (ollama pull $REPO)"
