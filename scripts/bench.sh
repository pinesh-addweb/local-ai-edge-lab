#!/usr/bin/env bash
# Benchmark Ollama models: response delay + tokens/sec. Output -> results/*.csv
# Each model: 1 warm-up run (loads into RAM), then measured run.
. "$(dirname "$0")/lib.sh"; cd "$ROOT"
URL="$OLLAMA_URL"
mkdir -p results
OUT="results/bench-$(hostname)-$(date +%F).csv"
PROMPT="${PROMPT:-Explain in 3 short sentences what a Raspberry Pi is.}"
echo "model,first_token_s,total_s,gen_tok_s,prompt_tok_s,gen_tokens,cold_load_s" > "$OUT"
for m in ${BENCH_MODELS:-$("$OLLAMA_BIN" list | awk 'NR>1 && $1 !~ /embed/{print $1}')}; do
  echo ">> $m"
  req="{\"model\":\"$m\",\"prompt\":\"$PROMPT\",\"stream\":false,\"think\":false,\"keep_alive\":\"5m\",\"options\":{\"num_predict\":100}}"
  cold=$(curl -s "$URL/api/generate" -d "$req" | python3 -c "import sys,json;print('%.1f'%(json.load(sys.stdin).get('load_duration',0)/1e9))" 2>/dev/null)
  curl -s "$URL/api/generate" -d "$req" | python3 -c "
import sys,json; r=json.load(sys.stdin)
if 'error' in r: print('$m,ERROR,'+r['error'].replace(',',';')); sys.exit()
s=lambda k:r.get(k,0)/1e9
pe=r.get('prompt_eval_count',0)/max(s('prompt_eval_duration'),1e-9)
ge=r.get('eval_count',0)/max(s('eval_duration'),1e-9)
print('$m,%.2f,%.1f,%.1f,%.1f,%d,$cold'%(s('load_duration')+s('prompt_eval_duration'),s('total_duration'),ge,pe,r.get('eval_count',0)))" | tee -a "$OUT"
  curl -s "$URL/api/generate" -d "{\"model\":\"$m\",\"keep_alive\":0}" >/dev/null  # unload to free RAM
done
echo "Saved: $OUT"
