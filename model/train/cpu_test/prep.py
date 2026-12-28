"""The Kaggle notebook as it is, with only test settings changed (each change asserted to apply once)."""
import json, sys
nb = json.load(open(sys.argv[1])); cells = nb["cells"]
def sub(i, a, b):
    s = "".join(cells[i]["source"]); assert s.count(a) == 1, (i, a); cells[i]["source"] = s.replace(a, b).splitlines(True)
code = [i for i, c in enumerate(cells) if c["cell_type"] == "code"]
sub(code[0], '"https://github.com/pinesh-addweb/local-ai-edge-lab.git"', '"/src"')
sub(code[0], 'BASE = "Qwen/Qwen3-1.7B"', 'BASE = "/work/tiny"')
sub(code[0], 'BASE_OLLAMA = "qwen3:1.7b"', 'BASE_OLLAMA = "edge-lab-1.7b"')   # the tiny model against itself: tests the steps, not the score
sub(code[0], 'MAX_STEPS = -1', 'MAX_STEPS = 3')
cmp = next(i for i in code if "compare.py" in "".join(cells[i]["source"]))
sub(cmp, "!curl -fsSL https://ollama.com/install.sh | sh > /dev/null\n", "")  # Ollama is already in this image
sub(cmp, "--limit 300", "--limit 2")
small = {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": [
    "import re\n", "p = 'model/config.yaml'; s = open(p).read()\n",
    "for k, v in (('batch_size', 1), ('grad_accum', 1), ('max_seq_len', 512), ('epochs', 1)):\n",
    "    s = re.sub(r'(?m)^%s:.*$' % k, '%s: %s' % (k, v), s)\n", "open(p, 'w').write(s)  # CPU test: fits in 2.5 GB\n"]}
cells.insert(code[1] + 1, small)
json.dump(nb, open(sys.argv[2], "w"), indent=1)
