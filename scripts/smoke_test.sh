#!/usr/bin/env bash
# End-to-end test against the RUNNING services (make start first).
#   make smoke            # quick: uses MODEL from .env
set -uo pipefail
. "$(dirname "$0")/lib.sh"
fail=0
check() { local name="$1"; shift; if out=$("$@" 2>&1); then c_ok "$name ${out:+→ $out}"; else c_err "$name ${out:+→ $out}"; fail=1; fi; }
json() { python3 -c "import sys,json; d=json.load(sys.stdin); $1"; }

check "Ollama reachable"          bash -c "curl -sf -m 5 $OLLAMA_URL/api/version | python3 -c \"import sys,json;print(json.load(sys.stdin)['version'])\""
check "chat model $MODEL present" bash -c "curl -sf $OLLAMA_URL/api/tags | python3 -c \"import sys,json;n=[m['name'] for m in json.load(sys.stdin)['models']];sys.exit(0 if '$MODEL' in n or '$MODEL:latest' in n else 'missing: make models')\""
check "chat page /"               bash -c "curl -sf -m 5 -o /dev/null -w '%{http_code}' http://localhost:$PORT/"
check "model list /api/tags"      bash -c "curl -sf -m 10 http://localhost:$PORT/api/tags | python3 -c \"import sys,json;print(len(json.load(sys.stdin)['models']),'models')\""
check "ESP32 /ask answers"        bash -c "curl -sf -m 300 -X POST http://localhost:$PORT/ask -d '{\"q\":\"Say hello in 3 words.\"}' | python3 -c \"import sys,json;a=json.load(sys.stdin)['a'];assert a.strip();print(repr(a[:60]))\""
check "browser chat streams"      bash -c "curl -sf -m 300 http://localhost:$PORT/api/chat -d '{\"model\":\"$MODEL\",\"stream\":true,\"think\":false,\"messages\":[{\"role\":\"user\",\"content\":\"Reply with OK\"}],\"options\":{\"num_predict\":10}}' | python3 -c \"import sys,json;l=[json.loads(x) for x in sys.stdin if x.strip()];assert l[-1].get('done');print(len(l),'chunks streamed')\""
if [ -f "$ROOT/rag-index.json" ]; then
  check "doc search (RAG)"        bash -c "cd '$ROOT' && python3 -c \"import sys;sys.path.insert(0,'pi-server');import rag;h=rag.search('help');assert h;print(len(h),'hits, best',h[0]['score'],h[0]['src'])\""
  check "chat with docs streams"  bash -c "curl -sf -m 300 http://localhost:$PORT/api/chat -d '{\"model\":\"$MODEL\",\"stream\":true,\"think\":false,\"rag\":true,\"messages\":[{\"role\":\"user\",\"content\":\"What is in my documents?\"}],\"options\":{\"num_predict\":30}}' | python3 -c \"import sys,json;l=[json.loads(x) for x in sys.stdin if x.strip()];assert 'sources' in l[0] and l[-1].get('done');print('sources:',l[0]['sources'])\""
else c_warn "no doc index: skipped RAG checks (make index)"; fi

[ $fail = 0 ] && c_ok "ALL SMOKE TESTS PASSED" || { c_err "SOME TESTS FAILED"; exit 1; }
