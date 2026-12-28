import sys, torch
from transformers import AutoConfig, AutoModelForCausalLM, AutoTokenizer
out = sys.argv[1]
tok = AutoTokenizer.from_pretrained("Qwen/Qwen3-1.7B")
cfg = AutoConfig.from_pretrained("Qwen/Qwen3-1.7B")
cfg.update(dict(hidden_size=256, intermediate_size=512, num_hidden_layers=2, num_attention_heads=4, num_key_value_heads=2, head_dim=64))
if hasattr(cfg, "layer_types"):
    cfg.layer_types = cfg.layer_types[:2]
torch.manual_seed(0)
model = AutoModelForCausalLM.from_config(cfg, dtype=torch.float16)
model.save_pretrained(out); tok.save_pretrained(out)
print("tiny model:", sum(p.numel() for p in model.parameters()), "params")
