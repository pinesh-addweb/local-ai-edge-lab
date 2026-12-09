#!/usr/bin/env python3
"""Notes to yourself from the chat page: "note: call the bank tomorrow", "remember to renew the domain".

Saved as a to-do line in a private markdown file on this computer (TODAY_NOTES, default my-notes.md in the
project, never committed). Plan my day reads the same file, so every note shows up in your plan.
  note: …  /  add note …  /  save note …  /  remember (that/to) …  /  note to self: …  /  send to myself: …
  show my notes  /  my notes  /  list notes
Like Plan my day, notes work only from this computer (TODAY_ALLOW_LAN=1 allows your network).
"""
import os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT = os.path.join(ROOT, "my-notes.md")

ADD = re.compile(r"(?is)^\s*(?:please\s+|pls\s+|can you\s+)?(?:"
                 r"(?:add|save|make|write|take|create)\s+(?:a\s+|this\s+|the\s+)?(?:note|todo|to-do)s?(?:\s+(?:to\s+(?:my\s+)?(?:self|myself|notes?)|for\s+me))?|"
                 r"note\s+to\s+(?:self|myself)|notes?|todo|to-do|"
                 r"(?:send|sent|message|msg|dm|write)\s+(?:it\s+|this\s+|a\s+(?:message|note)\s+)?(?:to\s+)?(?:me|myself|self)|"
                 r"remember(?:\s+(?:that|this))?|remind\s+me(?:\s+to)?|don'?t\s+(?:let\s+me\s+)?forget(?:\s+to)?)"
                 r"\s*[:\-–,]?\s+(?P<text>\S.*)$")
LIST = re.compile(r"(?i)^\s*(?:please\s+)?(?:show|list|read|open|see|view|what are|what's in|whats in|give me)?\s*"
                  r"(?:me\s+)?(?:all\s+)?(?:my|the)\s+(?:saved\s+)?(?:notes|todos|to-dos|to-do list|todo list)\s*\??\s*$")


def path():
    return os.path.expanduser(os.environ.get("TODAY_NOTES") or DEFAULT)


def parse(text):
    """('add', note) / ('list', None) / None."""
    if LIST.match(text):
        return ("list", None)
    m = ADD.match(text.strip())
    if m:
        note = re.sub(r"(?i)^(?:to|that|of)\s+", "", " ".join(m["text"].split()).strip(" \"'“”"))
        if re.match(r"(?i)\s*remember", text) and note.endswith("?"):
            return None  # "remember what I said?" is a question, not a note
        if note and not re.fullmatch(r"(?i)(it|this|that|something|a note|note)\W*", note):
            return ("add", note[:500])
    return None


def add(note):
    """Append one to-do line; first use also points TODAY_NOTES at the file so Plan my day reads it."""
    p = path()
    first = not os.path.exists(p)
    with open(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "a", encoding="utf-8") as f:
        if first:
            f.write("# My notes\n\nAdded from the chat page. Plan my day reads this file.\n\n")
        f.write(f"- [ ] {note}  _(added {time.strftime('%a %d %b, %H:%M').replace(' 0', ' ')})_\n")
    if not os.environ.get("TODAY_NOTES"):
        os.environ["TODAY_NOTES"] = p
        try:
            import settings
            if not settings.env_file().get("TODAY_NOTES"):
                settings.write_env({"TODAY_NOTES": p})
        except Exception:
            pass  # still saved; Plan my day finds it after the next restart once TODAY_NOTES is set
    return p


def items():
    p = path()
    if not os.path.isfile(p):
        return []
    return [l[2:].strip() for l in open(p, encoding="utf-8", errors="ignore").read().splitlines()
            if re.match(r"\s*[-*]\s+", l)]


def reply(kind, note=None):
    if kind == "add":
        p = add(note)
        n = len(items())
        return (f"✅ Saved to your notes: “{note}”\n\nYou have {n} note{'s' if n != 1 else ''} in {os.path.basename(p)}. "
                "Plan my day will include it. Say “show my notes” to see them all.")
    lines = items()
    if not lines:
        return "You have no notes yet. Add one like this: “note: call the bank tomorrow”."
    shown = lines[-30:]
    start = len(lines) - len(shown) + 1
    clean = [re.sub(r"\s*_\((added [^)]*)\)_", r"  · \1", re.sub(r"^\[[ xX]\]\s*", "", l)) for l in shown]
    return f"**Your notes** ({len(lines)})\n" + "\n".join(f"{i}. {l}" for i, l in enumerate(clean, start))
