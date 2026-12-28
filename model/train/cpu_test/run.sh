#!/bin/bash
# Runs model/train/kaggle.ipynb end to end on CPU, with a tiny random Qwen3 (real tokenizer) in place of Qwen3-1.7B.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive PIP_DISABLE_PIP_VERSION_CHECK=1 EDGE_LAB_CPU_TEST=1
apt-get -qq update >/dev/null && apt-get -qq install -y python3-venv python3-dev git cmake g++ curl zstd >/dev/null
python3 -m venv /venv && . /venv/bin/activate
pip install -q torch --index-url https://download.pytorch.org/whl/cpu
pip install -q nbconvert ipykernel
python3 -m ipykernel install --sys-prefix --name python3 >/dev/null
git config --global --add safe.directory '*'
# the repo as it is on disk, uncommitted changes included, as a git repo the notebook can clone
git clone -q /repo /src
cd /repo && git status --porcelain --untracked-files=all | awk '{print $NF}' | while read f; do mkdir -p "/src/$(dirname "$f")"; cp -r "$f" "/src/$f"; done
cd /src && git add -A && git -c user.email=t@t -c user.name=t commit -qm test --allow-empty && cd /
printf '#!/bin/sh\necho "name, memory.total [MiB]"; echo "CPU test (no GPU), 0 MiB"\n' > /usr/local/bin/nvidia-smi && chmod +x /usr/local/bin/nvidia-smi
mkdir -p /kaggle/working
pip install -q -r /src/model/train/requirements.txt
python3 /t/tiny.py /work/tiny
python3 /t/prep.py /src/model/train/kaggle.ipynb /work/test.ipynb
pip list 2>/dev/null | grep -iE "^(torch|transformers|peft|accelerate|bitsandbytes) "
cd /work && timeout 5400 jupyter nbconvert --to notebook --execute --ExecutePreprocessor.timeout=3000 --output /kaggle/working/ran.ipynb test.ipynb
python3 /t/check.py
