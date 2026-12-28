#!/usr/bin/env bash
# Runs model/train/kaggle.ipynb end to end on this computer's CPU before spending GPU time: newest packages, data,
# 3 training steps, merge, GGUF export, Ollama comparison, kept files. A tiny random Qwen3 (real tokenizer) stands in
# for Qwen3-1.7B, so it says nothing about quality. Needs Docker; about 30 min, 2.5 GB RAM, 4 cores, ~0.7 GB downloads.
#   bash model/train/cpu_test/test.sh        # results in model/train/cpu_test/out/ (git-ignored)
set -euo pipefail
cd "$(dirname "$0")"
here="$(pwd)"; repo="$(cd ../../.. && pwd)"
rm -rf out && mkdir out
docker run --rm --name edge-lab-cpu-test -m 2500m --memory-swap 2500m --cpuset-cpus 0-3 --entrypoint bash \
  -v "$repo":/repo:ro -v "$here":/t:ro -v "$here/out":/kaggle/working ollama/ollama:latest /t/run.sh
