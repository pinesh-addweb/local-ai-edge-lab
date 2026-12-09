#!/usr/bin/env python3
"""Connections window in the chat page: a FALLBACK for connecting chat, mail, calendar and notes.

.env is the source of truth. A section that is already complete in .env is shown read-only here: change it in .env
(then make restart). Only missing sections can be filled in the form, and the form saves them into .env too.

Values are saved in .env (only this computer can read it: mode 600) and take effect at once, no restart.
Secrets (passwords, tokens) are never sent back to the browser: the page only learns that one is saved.
Works only from this computer (the server checks that), like Plan my day.
"""
import datetime, imaplib, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import today  # noqa: E402

ENV_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")

# section → [(key, label, secret)]
SECTIONS = {
    "chat": [("ROCKETCHAT_URL", "Chat address", False), ("ROCKETCHAT_USER_ID", "User ID", False),
             ("ROCKETCHAT_TOKEN", "Access token", True)],
    "mail": [("IMAP_HOST", "Mail server", False), ("IMAP_PORT", "Port", False), ("IMAP_USER", "Email address", False),
             ("IMAP_PASSWORD", "App password", True), ("IMAP_FOLDER", "Folder", False)],
    "calendar": [("TODAY_ICS", "Calendar link or .ics file", True)],   # private iCal links are secret too
    "notes": [("TODAY_NOTES", "To-do / notes file", False)],
}
REQUIRED = {"chat": ["ROCKETCHAT_URL", "ROCKETCHAT_USER_ID", "ROCKETCHAT_TOKEN"],
            "mail": ["IMAP_HOST", "IMAP_USER", "IMAP_PASSWORD"], "calendar": ["TODAY_ICS"], "notes": ["TODAY_NOTES"]}
KEYS = {k: secret for fields in SECTIONS.values() for k, _, secret in fields}
SAFE = re.compile(r"^[^\x00-\x1f\x7f]{0,500}$")  # one line, printable


def _quote(value):
    """Single-quoted for the shell loader in scripts/lib.sh: nothing inside is ever run or expanded."""
    return "'" + value.replace("'", "'\\''") + "'"


def write_env(updates, path=None):
    """Set (or with value None, empty) keys in .env, keeping every other line and comment as it is."""
    path = path or ENV_FILE  # looked up at call time (tests point ENV_FILE at a temporary file)
    lines = open(path).read().splitlines() if os.path.exists(path) else []
    done = set()
    for i, line in enumerate(lines):
        m = re.match(r"\s*([A-Za-z_]\w*)=", line)
        if m and m[1] in updates:
            v = updates[m[1]]
            lines[i] = f"{m[1]}=" + (_quote(v) if v else "")
            done.add(m[1])
    lines += [f"{k}=" + (_quote(v) if v else "") for k, v in updates.items() if k not in done]
    tmp = path + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(tmp, path)
    os.chmod(path, 0o600)


def env_file(path=None):
    """KEY → value as written in .env (quotes removed)."""
    path = path or ENV_FILE
    out = {}
    if os.path.exists(path):
        for line in open(path).read().splitlines():
            m = re.match(r"\s*([A-Za-z_]\w*)=(.*)$", line)
            if m:
                v = m[2].strip()
                if len(v) >= 2 and v[0] == v[-1] == "'":
                    v = v[1:-1].replace("'\\''", "'")
                elif len(v) >= 2 and v[0] == v[-1] == '"':
                    v = v[1:-1]
                out[m[1]] = v
    return out


def locked(section):
    """True when .env already has every key the section needs: then .env wins and the form only shows it."""
    values = env_file()
    return all(values.get(k) for k in REQUIRED[section])


def view():
    """What the page may see: values of normal fields, only 'saved: yes/no' for secrets."""
    out = {}
    for name, fields in SECTIONS.items():
        out[name] = {"locked": locked(name),
                     "fields": [{"key": k, "label": label, "secret": secret,
                                 **({"saved": bool(os.environ.get(k))} if secret else {"value": os.environ.get(k, "")})}
                                for k, label, secret in fields]}
    return out


def save(section, values, clear=False):
    """Save one section. An empty secret keeps the saved one; clear=True removes the whole section."""
    if section not in SECTIONS:
        raise ValueError("unknown section")
    if locked(section):
        raise ValueError("Already set in .env. To change it, edit .env and run make restart.")
    updates = {}
    for k, _, secret in SECTIONS[section]:
        if clear:
            updates[k] = None
            continue
        v = str(values.get(k, "")).strip()
        if not SAFE.match(v):
            raise ValueError(f"{k}: one line of text only")
        if secret and not v:
            continue  # keep the saved secret
        if v and (k == "ROCKETCHAT_URL" or (k == "TODAY_ICS" and re.match(r"(?i)^(https?|webcal)://", v))):
            today.secure_url(re.sub(r"(?i)^webcal://", "https://", v), k)  # ValueError: shown in the window
        updates[k] = v or None
    write_env(updates)
    for k, v in updates.items():  # live at once: no restart needed
        if v:
            os.environ[k] = v
        else:
            os.environ.pop(k, None)
    try:
        import send
        send._subs_cache[:] = [0.0, []]
    except Exception:
        pass


def test(section):
    """Try the connection, read-only. Returns (ok, message)."""
    env = os.environ.get
    try:
        if section == "chat":
            if not all(env(k) for k in ("ROCKETCHAT_URL", "ROCKETCHAT_USER_ID", "ROCKETCHAT_TOKEN")):
                return False, "Fill in all three fields."
            me = today._rc_get("me")
            return True, f"Connected as {me.get('name')} (@{me.get('username')})."
        if section == "mail":
            if not all(env(k) for k in ("IMAP_HOST", "IMAP_USER", "IMAP_PASSWORD")):
                return False, "Fill in server, email address and app password."
            since = (datetime.date.today() - datetime.timedelta(days=today.MAIL_DAYS)).strftime("%d-%b-%Y")
            with today.open_imap(env("IMAP_HOST"), int(env("IMAP_PORT") or 993)) as box:
                box.login(env("IMAP_USER"), env("IMAP_PASSWORD"))
                ok, _ = box.select(env("IMAP_FOLDER") or "INBOX", readonly=True)
                if ok != "OK":
                    return False, f"Logged in, but there is no folder “{env('IMAP_FOLDER') or 'INBOX'}”."
                _, data = box.search(None, "SINCE", since)
            return True, f"Connected. {len(data[0].split())} mails in the last {today.MAIL_DAYS} days (read-only)."
        if section == "calendar":
            if not env("TODAY_ICS"):
                return False, "Fill in a calendar link or file."
            return True, f"Connected. {len(today.calendar())} events today."
        if section == "notes":
            path = os.path.expanduser(env("TODAY_NOTES") or "")
            if not os.path.isfile(path):
                return False, f"File not found: {path or '(empty)'}"
            return True, f"Found ({os.path.getsize(path)} bytes)."
    except imaplib.IMAP4.error as e:
        return False, (f"Login refused: {e}. Zoho: turn on IMAP Access in Zoho Mail settings and use an "
                       "app-specific password, not your normal one.")
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"
    return False, "unknown section"
