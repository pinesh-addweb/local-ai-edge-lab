#!/usr/bin/env python3
"""LoRA fine-tune of the base model on model/data/out/train.jsonl. Needs a GPU (free Colab T4 / Kaggle).

  pip install -r model/train/requirements.txt        # on the GPU machine, not on the laptop
  python3 model/train/train_lora.py                  # settings from model/config.yaml
  python3 model/train/train_lora.py --base Qwen/Qwen3-0.6B --name edge-lab-0.6b
  python3 model/train/train_lora.py --max-steps 20   # quick check that everything runs

Uses Unsloth when installed (about 2x faster, less memory), else transformers + peft. Either way the same data
prep: Qwen3 chat template with thinking disabled (what the app sends: "think": false), and the loss is on the
assistant's reply only (system + user tokens are masked), so the model learns to answer, not to repeat prompts.
Output: model/outputs/<name>/lora/ (adapter + tokenizer) and train_info.json.
"""
import argparse, json, os, sys, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import common  # noqa: E402

TURN_ENDS = ("<|im_end|>", "<end_of_turn>", "<|end_of_text|>")  # Qwen, Gemma, IBM Granite: what closes a turn; Ollama stops on it


def turn_end(tok):
    """How this base model ends a turn, from its own chat template."""
    text = tok.apply_chat_template([{"role": "user", "content": "x"}], tokenize=False, add_generation_prompt=False, enable_thinking=False)
    for end in TURN_ENDS:
        if end in text:
            return end + "\n"
    raise SystemExit("Unknown chat format: add the turn end of this base model to TURN_ENDS, and a Modelfile for it")


def args():
    cfg = common.read_config()
    ap = argparse.ArgumentParser(description="LoRA fine-tune (GPU)")
    ap.add_argument("--base", default=cfg["base_model"])
    ap.add_argument("--name", default=cfg["output_name"])
    ap.add_argument("--data", default=common.DATA_OUT, help="folder with train.jsonl / val.jsonl")
    ap.add_argument("--epochs", type=float, default=cfg["epochs"])
    ap.add_argument("--lr", type=float, default=cfg["learning_rate"])
    ap.add_argument("--max-steps", type=int, default=-1, help="stop after N steps (quick test)")
    ap.add_argument("--checkpoints", default="", help="folder that outlives the session (Google Drive): a run that was cut off goes on from there")
    ap.add_argument("--save-steps", type=int, default=0, help="save a checkpoint every N steps (0 = once per epoch)")
    ap.add_argument("--no-unsloth", action="store_true", help="use plain transformers + peft")
    a = ap.parse_args()
    a.cfg = cfg
    return a


def gpu():
    import torch
    return torch.cuda.is_available()


def has_bf16():
    """True on GPUs that really have bfloat16 (Ampere and later). A T4 only emulates it, slowly, yet torch's own check says yes."""
    import torch
    return torch.cuda.is_available() and torch.cuda.get_device_capability()[0] >= 8


def half_fits(base):
    """Granite multiplies its numbers up inside: in half precision (T4) they overflow, every gradient is nan and nothing is learned."""
    return "granite" not in base.lower()


def learns(logs):
    """False when a log line of the trainer shows that nothing is being learned: a loss of exactly 0, or not a number."""
    loss = logs.get("loss")
    return loss is None or 0 < float(loss) < float("inf")


def load_model(a):
    """(model with LoRA attached, tokenizer, engine name)"""
    cfg = a.cfg
    if not a.no_unsloth:
        try:
            from unsloth import FastLanguageModel  # must be imported before transformers
            model, tok = FastLanguageModel.from_pretrained(model_name=a.base, max_seq_length=cfg["max_seq_len"],
                                                           load_in_4bit=cfg["load_in_4bit"], dtype=None)
            model = FastLanguageModel.get_peft_model(
                model, r=cfg["lora_r"], lora_alpha=cfg["lora_alpha"], lora_dropout=cfg["lora_dropout"],
                target_modules=cfg["lora_targets"], use_gradient_checkpointing="unsloth", random_state=cfg["seed"])
            return model, tok, "unsloth"
        except ImportError:
            print("Unsloth not installed: using transformers + peft")
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    dtype = torch.bfloat16 if has_bf16() else torch.float16 if torch.cuda.is_available() and half_fits(a.base) else torch.float32
    kw = {"torch_dtype": dtype, "device_map": "auto"}
    if cfg["load_in_4bit"]:
        from transformers import BitsAndBytesConfig
        kw["quantization_config"] = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                                       bnb_4bit_compute_dtype=dtype)
    tok = AutoTokenizer.from_pretrained(a.base)
    model = AutoModelForCausalLM.from_pretrained(a.base, **kw)
    if cfg["load_in_4bit"]:
        model = prepare_model_for_kbit_training(model)
    else:
        model.gradient_checkpointing_enable()
        model.enable_input_require_grads()
    model = get_peft_model(model, LoraConfig(r=cfg["lora_r"], lora_alpha=cfg["lora_alpha"],
                                             lora_dropout=cfg["lora_dropout"], target_modules=cfg["lora_targets"],
                                             task_type="CAUSAL_LM"))
    for p in model.parameters():  # fp16 mixed precision needs fp32 trainable weights
        if p.requires_grad:
            p.data = p.data.float()
    model.print_trainable_parameters()
    return model, tok, "transformers+peft"


def encode(tok, row, max_len):
    """input_ids + labels; labels = -100 (ignored) everywhere except the assistant reply."""
    msgs = row["messages"]
    prompt = tok.apply_chat_template(msgs[:-1], tokenize=False, add_generation_prompt=True, enable_thinking=False)
    p_ids = tok(prompt, add_special_tokens=False)["input_ids"]
    a_ids = tok(msgs[-1]["content"] + turn_end(tok), add_special_tokens=False)["input_ids"]
    if len(p_ids) + len(a_ids) > max_len:
        return None
    return {"input_ids": p_ids + a_ids, "labels": [-100] * len(p_ids) + a_ids}


def check_template(tok, row):
    """Our prompt + reply must equal the template's own rendering of the whole chat (same tokens as inference)."""
    msgs = row["messages"]
    ours = tok.apply_chat_template(msgs[:-1], tokenize=False, add_generation_prompt=True,
                                   enable_thinking=False) + msgs[-1]["content"] + turn_end(tok)
    theirs = tok.apply_chat_template(msgs, tokenize=False, enable_thinking=False)
    if ours.strip() != theirs.strip():
        print("NOTE: chat template renders the reply differently from the generation prompt.\n--- ours\n%s\n--- template\n%s"
              % (ours[-300:], theirs[-300:]))


def collate(pad_id):
    import torch

    def fn(batch):
        n = max(len(b["input_ids"]) for b in batch)
        ids = [b["input_ids"] + [pad_id] * (n - len(b["input_ids"])) for b in batch]
        lab = [b["labels"] + [-100] * (n - len(b["labels"])) for b in batch]
        att = [[1] * len(b["input_ids"]) + [0] * (n - len(b["input_ids"])) for b in batch]
        return {"input_ids": torch.tensor(ids), "labels": torch.tensor(lab), "attention_mask": torch.tensor(att)}
    return fn


def training_args(a, out, n_val, bf16, fp16=True):
    import inspect
    from transformers import TrainingArguments
    cfg = a.cfg
    kw = dict(output_dir=getattr(a, "checkpoints", "") or os.path.join(out, "checkpoints"), per_device_train_batch_size=cfg["batch_size"],
              per_device_eval_batch_size=cfg["batch_size"], gradient_accumulation_steps=cfg["grad_accum"],
              num_train_epochs=a.epochs, max_steps=a.max_steps, learning_rate=a.lr, lr_scheduler_type="cosine",
              logging_steps=10, save_strategy="epoch", save_total_limit=1,
              bf16=bf16, fp16=fp16 and not bf16, seed=cfg["seed"], report_to="none", remove_unused_columns=False)
    # names that changed: eval_strategy (4.41), train_sampling_strategy and warmup_steps as a share of all steps (5)
    known = inspect.signature(TrainingArguments).parameters
    kw["eval_strategy" if "eval_strategy" in known else "evaluation_strategy"] = "epoch" if n_val else "no"
    if getattr(a, "save_steps", 0):
        kw.update(save_strategy="steps", save_steps=a.save_steps)
    kw["warmup_ratio" if "warmup_ratio" in known else "warmup_steps"] = cfg["warmup_ratio"]
    if "group_by_length" in known:
        kw["group_by_length"] = True
    elif "train_sampling_strategy" in known:
        kw["train_sampling_strategy"] = "group_by_length"
    return TrainingArguments(**kw)


def last_checkpoint(folder):
    """The newest complete checkpoint in the folder, or None: where a run that was cut off goes on."""
    found = []
    for name in os.listdir(folder) if os.path.isdir(folder) else []:
        step = name[len("checkpoint-"):]
        if name.startswith("checkpoint-") and step.isdigit() and os.path.exists(os.path.join(folder, name, "trainer_state.json")):
            found.append((int(step), os.path.join(folder, name)))
    return max(found)[1] if found else None


def sample_replies(model, tok, val):
    """One reply per skill after training: a quick look that it answers in the right shape."""
    import torch
    seen = set()
    model.eval()
    for row in val:
        if row["skill"] in seen:
            continue
        seen.add(row["skill"])
        prompt = tok.apply_chat_template(row["messages"][:-1], tokenize=False, add_generation_prompt=True,
                                         enable_thinking=False)
        ids = tok(prompt, return_tensors="pt", add_special_tokens=False).to(model.device)
        with torch.no_grad():
            out = model.generate(**ids, max_new_tokens=150, do_sample=False)
        reply = tok.decode(out[0][ids["input_ids"].shape[1]:], skip_special_tokens=True)
        print("\n[%s] %s\n  want: %s\n  got:  %s" % (row["skill"], row["messages"][1]["content"][-120:].replace("\n", " | "),
                                                    row["messages"][2]["content"][:200], reply.strip()[:200]))


def main():
    a = args()
    out = os.path.join(common.OUTPUTS, a.name)
    os.makedirs(out, exist_ok=True)
    train_rows = common.read_jsonl(os.path.join(a.data, "train.jsonl"))
    val_rows = common.read_jsonl(os.path.join(a.data, "val.jsonl"))
    print("data: %d train, %d val" % (len(train_rows), len(val_rows)))

    import torch
    if not torch.cuda.is_available() and not os.environ.get("EDGE_LAB_CPU_TEST"):  # on a CPU one step takes many minutes
        sys.exit("No GPU here. In Colab: Runtime > Change runtime type > T4 GPU > Save, then run all cells again.")
    model, tok, engine = load_model(a)
    from transformers import Trainer, TrainerCallback

    class StopWhenNothingIsLearned(TrainerCallback):
        def on_log(self, args, state, control, logs=None, **kw):
            if not learns(logs or {}):
                sys.exit("Stopped at step %d: loss %s, gradient %s. Nothing is being learned (see half_fits in train_lora.py)."
                         % (state.global_step, logs.get("loss"), logs.get("grad_norm")))
    if tok.pad_token_id is None:
        tok.pad_token = tok.eos_token
    check_template(tok, train_rows[0])
    max_len = a.cfg["max_seq_len"]
    train = [e for e in (encode(tok, r, max_len) for r in train_rows) if e]
    val = [e for e in (encode(tok, r, max_len) for r in val_rows) if e]
    dropped = len(train_rows) - len(train)
    if dropped:
        print("dropped %d training examples longer than max_seq_len=%d" % (dropped, max_len))

    trainer = Trainer(model=model, args=training_args(a, out, len(val), has_bf16(), gpu() and half_fits(a.base)), train_dataset=train,
                      eval_dataset=val or None, data_collator=collate(tok.pad_token_id), callbacks=[StopWhenNothingIsLearned()])
    t0 = time.time()
    resume = last_checkpoint(trainer.args.output_dir)
    if resume:
        print("going on from", resume)
    result = trainer.train(resume_from_checkpoint=resume)
    minutes = (time.time() - t0) / 60

    lora = os.path.join(out, "lora")
    model.save_pretrained(lora)
    tok.save_pretrained(lora)
    metrics = trainer.evaluate() if val else {}
    info = {"name": a.name, "base_model": a.base, "engine": engine, "train_examples": len(train),
            "val_examples": len(val), "dropped_too_long": dropped, "minutes": round(minutes, 1),
            "train_loss": round(result.training_loss, 4), "eval_loss": metrics.get("eval_loss"),
            "skills": {s: sum(1 for r in train_rows if r["skill"] == s) for s in common.SKILLS},
            "config": dict({k: v for k, v in a.cfg.items() if k not in ("base_ollama", "hf_repo", "ollama_repo")}, base_model=a.base, output_name=a.name, epochs=a.epochs, learning_rate=a.lr, max_steps=a.max_steps),
            "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "none"}
    with open(os.path.join(out, "train_info.json"), "w") as f:
        json.dump(info, f, indent=1)
    print("\nSaved LoRA adapter to %s (%.1f min, train loss %.3f, eval loss %s)"
          % (lora, minutes, result.training_loss, metrics.get("eval_loss")))
    if engine == "unsloth":
        from unsloth import FastLanguageModel
        FastLanguageModel.for_inference(model)
    sample_replies(model, tok, val_rows)
    print("\nNext: bash model/export/to_gguf.sh %s" % a.name)


if __name__ == "__main__":
    main()
