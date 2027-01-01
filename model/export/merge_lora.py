#!/usr/bin/env python3
"""Merge the LoRA adapter into the base model: model/outputs/<name>/merged/ (full weights, for GGUF conversion).

  python3 model/export/merge_lora.py [--name edge-lab-1.7b]     # needs torch, transformers, peft
Runs on CPU too (1.7B needs about 8 GB RAM); called by to_gguf.sh.
"""
import argparse, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import common  # noqa: E402


def keep_layer_types(merged, base_config):
    """Name the layers as the base does. transformers 5 renames Granite's "attention" to "full_attention" when saving; llama.cpp
    then takes every layer for another kind, and the GGUF is written but does not load."""
    path = os.path.join(merged, "config.json")
    with open(base_config, encoding="utf8") as f:
        kinds = json.load(f).get("layer_types")
    with open(path, encoding="utf8") as f:
        config = json.load(f)
    if kinds and config.get("layer_types") != kinds:
        config["layer_types"] = kinds
        with open(path, "w", encoding="utf8") as f:
            json.dump(config, f, indent=2)


def main():
    cfg = common.read_config()
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--name", default=cfg["output_name"])
    ap.add_argument("--base", default=None, help="default: the base the adapter was trained on")
    a = ap.parse_args()
    out = os.path.join(common.OUTPUTS, a.name)
    lora = os.path.join(out, "lora")
    if not os.path.isdir(lora):
        sys.exit("No adapter at %s: run model/train/train_lora.py first" % lora)
    base = a.base
    if not base:
        with open(os.path.join(lora, "adapter_config.json")) as f:
            base = json.load(f).get("base_model_name_or_path") or cfg["base_model"]

    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer
    print("merging %s + %s" % (base, lora))
    model = AutoModelForCausalLM.from_pretrained(base, torch_dtype=torch.float16)  # full precision base, not 4-bit
    model = PeftModel.from_pretrained(model, lora).merge_and_unload()
    merged = os.path.join(out, "merged")
    model.save_pretrained(merged)
    AutoTokenizer.from_pretrained(lora).save_pretrained(merged)
    from huggingface_hub import hf_hub_download
    keep_layer_types(merged, os.path.join(base, "config.json") if os.path.isdir(base) else hf_hub_download(base, "config.json"))
    try:  # Apache-2.0: recipients get a copy of the base model's license
        import shutil
        shutil.copy(hf_hub_download(base, "LICENSE"), os.path.join(out, "LICENSE"))
    except Exception as e:
        print("could not copy the base LICENSE (%s): add it by hand before publishing" % e)
    print("merged model:", merged)


if __name__ == "__main__":
    main()
