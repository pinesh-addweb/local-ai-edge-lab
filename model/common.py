"""Shared helpers for model/ (stdlib only, Python 3.8+): paths, config.yaml, the app's prompts.

The system prompts are read from the app's own modules (pi-server/*.py) so training matches inference exactly.
"""
import ast, json, os, re, sys

MODEL_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(MODEL_DIR)
APP_DIR = os.path.join(ROOT, "pi-server")
CONFIG = os.path.join(MODEL_DIR, "config.yaml")
DATA_OUT = os.path.join(MODEL_DIR, "data", "out")
OUTPUTS = os.path.join(MODEL_DIR, "outputs")
RESULTS = os.path.join(MODEL_DIR, "eval", "results.json")

# Skill → (module in pi-server/, name of its system prompt constant)
PROMPTS = {"understand": ("intent", "UNDERSTAND_PROMPT"),
           "formula": ("calc", "WORD_PROBLEM_PROMPT"),
           "books": ("books", "PARSE_PROMPT"),
           "honest": ("rag", "INSTRUCTIONS")}
SKILLS = list(PROMPTS)


def _scalar(v):
    v = v.strip()
    if not v:
        return ""
    if v[0] in "\"'" and v[-1] == v[0] and len(v) >= 2:
        return v[1:-1]
    if v.startswith("[") and v.endswith("]"):
        return [_scalar(x) for x in v[1:-1].split(",") if x.strip()]
    if v.lower() in ("true", "false"):
        return v.lower() == "true"
    for cast in (int, float):
        try:
            return cast(v)
        except ValueError:
            pass
    return v


def read_config(path=CONFIG):
    """Flat YAML ("key: value", [lists], # comments): enough for config.yaml, no PyYAML needed."""
    cfg = {}
    with open(path, encoding="utf8") as f:
        for line in f:
            line = re.sub(r"\s+#.*$", "", line.rstrip())  # trailing comment
            if not line.strip() or line.lstrip().startswith("#") or ":" not in line:
                continue
            k, v = line.split(":", 1)
            cfg[k.strip()] = _scalar(v)
    return cfg


def app_module(name):
    """Import pi-server/<name>.py (None if missing or broken)."""
    if APP_DIR not in sys.path:
        sys.path.insert(0, APP_DIR)
    try:
        return __import__(name)
    except Exception:
        return None


def app_constant(module, name):
    """A string constant from pi-server/<module>.py, or None when the file or constant does not exist.
    Read from the source first (no import side effects); imported only if it is built at run time."""
    path = os.path.join(APP_DIR, module + ".py")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf8") as f:
        tree = ast.parse(f.read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            try:
                value = ast.literal_eval(node.value)
                return value if isinstance(value, str) else None
            except ValueError:  # e.g. "a" + B: needs the real module
                mod = app_module(module)
                value = getattr(mod, name, None) if mod else None
                return value if isinstance(value, str) else None
    return None


def system_prompts():
    """{skill: prompt or None}"""
    return {skill: app_constant(mod, const) for skill, (mod, const) in PROMPTS.items()}


def read_jsonl(path):
    with open(path, encoding="utf8") as f:
        return [json.loads(line) for line in f if line.strip()]


def write_jsonl(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def parse_json_reply(text):
    """The first {...} object in a model reply, or None."""
    text = re.sub(r"(?s)<think>.*?</think>", "", text or "")
    m = re.search(r"(?s)\{.*\}", text)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except ValueError:
        return None
    return d if isinstance(d, dict) else None
