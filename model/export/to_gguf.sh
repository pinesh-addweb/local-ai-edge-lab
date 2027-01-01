#!/usr/bin/env bash
# LoRA adapter -> merged model -> GGUF (f16) -> quantized GGUF (Q4_K_M) + Modelfile, for Ollama.
#
#   bash model/export/to_gguf.sh [name]      # name defaults to output_name in model/config.yaml
#
# Needs: python packages from model/train/requirements.txt, git, cmake, a C++ compiler (all on Colab/Kaggle).
# llama.cpp is cloned into model/llama.cpp (git-ignored). Output: model/outputs/<name>/<name>.<QUANT>.gguf + Modelfile
set -euo pipefail
cd "$(dirname "$0")/.."                       # model/
cfg() { python3 -c "import common; print(common.read_config()['$1'])"; }
NAME="${1:-$(cfg output_name)}"
QUANT="${QUANT:-$(cfg quant)}"
OUT="outputs/$NAME"

[ -d "$OUT/lora" ] || { echo "No adapter in $OUT/lora: train first (model/train/train_lora.py)"; exit 1; }

echo "== 1/4 merge LoRA into the base model"
python3 export/merge_lora.py --name "$NAME"

echo "== 2/4 llama.cpp (converter + quantizer)"
[ -d llama.cpp ] || git clone --depth 1 https://github.com/ggml-org/llama.cpp llama.cpp
# only the converter's own package: the full requirements file would replace the GPU torch build
pip install -q ./llama.cpp/gguf-py sentencepiece protobuf
if [ ! -x llama.cpp/build/bin/llama-quantize ]; then
  cmake -S llama.cpp -B llama.cpp/build -DGGML_CUDA=OFF -DLLAMA_CURL=OFF >/dev/null
  cmake --build llama.cpp/build --target llama-quantize -j "$(nproc)" >/dev/null
fi

echo "== 3/4 convert to GGUF (f16)"
python3 llama.cpp/convert_hf_to_gguf.py "$OUT/merged" --outtype f16 --outfile "$OUT/$NAME.f16.gguf"

echo "== 4/4 quantize to $QUANT"
llama.cpp/build/bin/llama-quantize "$OUT/$NAME.f16.gguf" "$OUT/$NAME.$QUANT.gguf" "$QUANT"
[ "${KEEP_F16:-0}" = 1 ] || rm -f "$OUT/$NAME.f16.gguf"
MF=export/Modelfile; grep -qi granite "$OUT/train_info.json" 2>/dev/null && MF=export/Modelfile.granite   # each base has its own chat format
sed "s|^FROM .*|FROM ./$NAME.$QUANT.gguf|" "$MF" > "$OUT/Modelfile"

ls -lh "$OUT/$NAME.$QUANT.gguf"
echo "Done. Try it:  cd model/$OUT && ollama create $NAME -f Modelfile && ollama run $NAME"
