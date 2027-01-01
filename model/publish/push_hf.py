#!/usr/bin/env python3
"""Publish the model to Hugging Face: LoRA adapter, GGUF, Modelfile and the model card (with the eval scores).

  export HF_TOKEN=hf_...                                  # a "write" token: https://huggingface.co/settings/tokens
  python3 model/publish/push_hf.py --repo your-user/edge-lab-1.7b
  python3 model/publish/push_hf.py --dry-run              # only write the card and list the files

The token is read from the HF_TOKEN environment variable only and never written to disk.
Refuses when model/eval/results.json is missing or did not pass (eval/compare.py), unless --force.
Needs: pip install huggingface_hub (not for --dry-run).
"""
import argparse, fnmatch, json, os, shutil, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import common  # noqa: E402

CARD = os.path.join(common.MODEL_DIR, "MODEL_CARD.md")
CARD_LEAN = os.path.join(common.MODEL_DIR, "MODEL_CARD_LEAN.md")  # the small model that only reads entries for the books
UPLOAD = ["README.md", "LICENSE", "Modelfile", "*.gguf", "lora/*", "train_info.json", "results.json"]
SKIP = ["*.f16.gguf", "merged/*", "checkpoints/*"]

CARD_MINI = os.path.join(common.MODEL_DIR, "MODEL_CARD_MINI.md")  # the same job on IBM Granite, with the shortest prompt


def eval_ok(name):
    """(passed, results or None, reason)"""
    own = os.path.join(common.OUTPUTS, name, "results.json")  # the scores that came with this model
    path = own if os.path.isfile(own) else common.RESULTS
    if not os.path.isfile(path):
        return False, None, "no eval results: run python3 model/eval/compare.py"
    with open(path) as f:
        r = json.load(f)
    if not name.startswith(r.get("tuned", "-").split(":")[0]):  # "…-lean-r3" is round 3 of "…-lean"
        return False, r, "results.json is for %s, not %s" % (r.get("tuned"), name)
    if not r.get("passed"):
        return False, r, "the fine-tuned model did not beat the base (%s)" % r.get("rule")
    return True, r, ""


def scores_table(r):
    if not r:
        return "_Not evaluated yet._"
    lines = ["| Skill | Examples | %s (base) | %s (this model) |" % (r["base"], r["tuned"]), "|---|---|---|---|"]
    for s, v in r["skills"].items():
        lines.append("| %s | %d | %.1f%% | %.1f%% |" % (s, v["n"], v["base"]["score"], v["tuned"]["score"]))
    lines.append("| **overall** | | **%.1f%%** | **%.1f%%** |" % (r["overall"][r["base"]], r["overall"][r["tuned"]]))
    return "\n".join(lines) + "\n\nMeasured %s with `model/eval/compare.py` (temperature 0, no thinking, Q4_K_M)." % r["date"][:10]


def write_card(out, name, repo, cfg, r):
    info = {}
    if os.path.isfile(os.path.join(out, "train_info.json")):
        with open(os.path.join(out, "train_info.json")) as f:
            info = json.load(f)
    lean = "-lean" in name or "-mini" in name
    granite = "granite" in info.get("base_model", name).lower()
    with open(CARD_MINI if granite else CARD_LEAN if lean else CARD, encoding="utf8") as f:
        text = f.read()
    counts = ", ".join("%s %d" % kv for kv in info.get("skills", {}).items() if kv[1]) or "the recipe is in the project"
    counts = "{:,} examples".format(info["train_examples"]) if granite and info.get("train_examples") else counts
    for k, v in {"NAME": name, "HF_REPO": repo or "your-user/" + name, "BASE_MODEL": info.get("base_model", "ibm-granite/granite-4.0-350m" if granite else "Qwen/Qwen3-0.6B" if lean else cfg["base_model"]),
                 "TRAIN_TIME": "%.0f minutes" % info["minutes"] if info.get("minutes") else "under an hour",
                 "BASE_OLLAMA": "granite4:350m" if granite else "qwen3:0.6b" if lean else cfg["base_ollama"], "QUANT": cfg["quant"], "SCORES_TABLE": scores_table(r),
                 "TRAIN_COUNTS": counts, "OLLAMA_REPO": cfg.get("ollama_repo") or "your-user/" + name}.items():
        text = text.replace("{{%s}}" % k, str(v))
    with open(os.path.join(out, "README.md"), "w", encoding="utf8") as f:
        f.write(text)
    shutil.copyfile(os.path.join(common.MODEL_DIR, "LICENSE"), os.path.join(out, "LICENSE"))  # Apache-2.0, as the base model asks
    if r:
        with open(os.path.join(out, "results.json"), "w") as f:
            json.dump(r, f, indent=1)


def main():
    cfg = common.read_config()
    ap = argparse.ArgumentParser(description="Publish to Hugging Face")
    ap.add_argument("--repo", default=cfg.get("hf_repo"), help="your-user/model-name")
    ap.add_argument("--name", default=cfg["output_name"])
    ap.add_argument("--private", action="store_true", help="create the repo as private")
    ap.add_argument("--force", action="store_true", help="publish even if the eval did not pass")
    ap.add_argument("--dry-run", action="store_true", help="write the card, list files, upload nothing")
    a = ap.parse_args()

    out = os.path.join(common.OUTPUTS, a.name)
    if not os.path.isdir(out):
        sys.exit("No %s: train and export first" % out)
    ok, r, why = eval_ok(a.name)
    if not ok and not a.force and not a.dry_run:
        sys.exit("Not publishing: %s. (--force to publish anyway)" % why)
    write_card(out, a.name, a.repo, cfg, r)
    files = sorted(os.path.relpath(os.path.join(d, f), out) for d, _, fs in os.walk(out) for f in fs
                   if not os.path.relpath(d, out).startswith(("merged", "checkpoints")) and not f.endswith(".f16.gguf"))
    files = [f for f in files if any(fnmatch.fnmatch(f, p) for p in UPLOAD)]  # what is really sent
    print("Model card: %s\nFiles:\n  %s" % (os.path.join(out, "README.md"), "\n  ".join(files)))
    if a.dry_run:
        print("(dry run: nothing uploaded%s)" % ("" if ok else "; eval: " + why))
        return
    if not a.repo:
        sys.exit("Give --repo your-user/%s (or hf_repo in model/config.yaml)" % a.name)
    token = os.environ.get("HF_TOKEN")
    if not token:
        sys.exit("Set HF_TOKEN (a write token from https://huggingface.co/settings/tokens) in the environment")
    from huggingface_hub import HfApi
    api = HfApi(token=token)
    api.create_repo(a.repo, repo_type="model", private=a.private, exist_ok=True)
    api.upload_folder(folder_path=out, repo_id=a.repo, repo_type="model", allow_patterns=UPLOAD, ignore_patterns=SKIP,
                      commit_message="%s: LoRA + GGUF + card" % a.name)
    print("Published: https://huggingface.co/%s" % a.repo)


if __name__ == "__main__":
    main()
