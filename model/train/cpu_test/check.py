import json, os, subprocess, sys
W = "/kaggle/working"; NAME = "edge-lab-1.7b"
sys.path.insert(0, "/kaggle/tmp/ai-edge-lab/model/llama.cpp/gguf-py")
print("kept:", sorted(os.listdir(W)))
for f in (NAME + ".Q4_K_M.gguf", "Modelfile", "train_info.json", "results.json"):
    assert os.path.exists(os.path.join(W, f)), "missing " + f
import gguf
r = gguf.GGUFReader(os.path.join(W, NAME + ".Q4_K_M.gguf"))
meta = {k: r.fields[k] for k in r.fields}
arch = bytes(meta["general.architecture"].parts[-1]).decode()
assert arch == "qwen3", arch
assert "tokenizer.chat_template" in meta
print("gguf:", arch, len(r.tensors), "tensors, chat template inside")
info = json.load(open(os.path.join(W, "train_info.json")))
print("train_info:", {k: info[k] for k in ("engine", "train_examples", "val_examples", "dropped_too_long", "train_loss", "eval_loss", "gpu")})
res = json.load(open(os.path.join(W, "results.json")))
print("results.json keys:", sorted(res)[:12])
ran = json.load(open(os.path.join(W, "ran.ipynb")))
errs = [o for c in ran["cells"] for o in c.get("outputs", []) if o.get("output_type") == "error"]
assert not errs, errs
print("ALL STEPS RAN")
