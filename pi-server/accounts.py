"""Accounts: sign up, log in, and each person's chats saved on this computer (standard library only).

- Passwords: PBKDF2-SHA256 with a random salt per account (never stored or logged in plain text).
- Sessions: a random token in an HttpOnly, SameSite=Strict cookie; only its SHA-256 is stored.
- Chats: one private file per account (.data/chats/<id>.json, mode 600).
- The first account is the owner (admin): only it can use Plan my day, notes, sending messages and Connections,
  because those read this computer's mail and chat accounts.
"""
import hashlib, hmac, json, os, re, secrets, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ACCOUNTS = os.environ.get("ACCOUNTS", "1") == "1"          # 0 = no sign-in (the old single-user behaviour)
SIGNUP = os.environ.get("SIGNUP", "1") == "1"              # 0 = no new accounts (the first one is always allowed)
SESSION_DAYS = int(os.environ.get("SESSION_DAYS", "30"))
MAX_CHATS = int(os.environ.get("ACCOUNT_MAX_CHATS", "200"))
MAX_CHATS_BYTES = int(os.environ.get("ACCOUNT_MAX_BYTES", str(20_000_000)))  # per account: oldest chats go first
ITERATIONS = 200_000
COOKIE = "edge_session"
USERNAME = re.compile(r"^[a-z0-9][a-z0-9_.-]{2,31}$")
CHAT_ID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_lock = threading.Lock()
_fails = {}  # (ip, username) → [times of failed logins]: slows down password guessing


def data_dir():
    return os.environ.get("ACCOUNTS_DIR") or os.path.join(ROOT, ".data")


def _path(*parts):
    return os.path.join(data_dir(), *parts)


def _read(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write(path, data):
    """Atomic, private (600) write."""
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = path + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def _hash(password, salt, iterations=ITERATIONS):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), iterations).hex()


def users():
    return _read(_path("users.json"), {})


def has_users():
    return bool(users())


def signup_open():
    return ACCOUNTS and (SIGNUP or not has_users())


def check_new(username, password):
    """Clean username, or ValueError with a message for the sign-up form."""
    name = (username or "").strip().lower()
    if not USERNAME.match(name):
        raise ValueError("Username: 3-32 characters, letters, numbers, dot, dash or underscore.")
    if not isinstance(password, str) or not 8 <= len(password) <= 200:
        raise ValueError("Password: at least 8 characters.")
    if password.lower() == name or password.isdigit() and len(set(password)) < 3:
        raise ValueError("Password is too easy to guess.")
    return name


def signup(username, password):
    """New account → its record. The first account becomes the owner."""
    name = check_new(username, password)
    with _lock:
        all_users = users()
        if name in all_users:
            raise ValueError("That username is taken.")
        if all_users and not SIGNUP:
            raise ValueError("Sign-up is closed on this server. Ask its owner for an account.")
        salt = secrets.token_hex(16)
        rec = {"id": secrets.token_hex(8), "salt": salt, "hash": _hash(password, salt), "iter": ITERATIONS,
               "admin": not all_users, "created": int(time.time())}
        all_users[name] = rec
        _write(_path("users.json"), all_users)
    return dict(rec, name=name)


TEMP_DAYS = 7


def give_password(username, new):
    """The owner makes an account (new=True) or helps someone who forgot: → a temporary password, shown once. It works
    for TEMP_DAYS, and the only thing it opens is "choose your own password" (server.py _gate)."""
    letters = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I: easy to read out on the phone
    password = "-".join("".join(secrets.choice(letters) for _ in range(4)) for _ in range(3))
    name, salt = check_new(username, password), secrets.token_hex(16)
    with _lock:
        all_users = users()
        if new == (name in all_users):
            raise ValueError(f"\"{name}\" already has an account." if new else f"There is no user \"{name}\".")
        if all_users.get(name, {}).get("admin"):
            raise ValueError("The owner's password can't be replaced this way.")
        rec = all_users.get(name) or {"id": secrets.token_hex(8), "admin": False, "created": int(time.time())}
        all_users[name] = dict(rec, salt=salt, hash=_hash(password, salt), iter=ITERATIONS, temp=int(time.time()) + TEMP_DAYS * 86400)
        _write(_path("users.json"), all_users)
        _drop_sessions(name)
    return password


def set_owner(username, password):
    """The first account, or a new password for the owner who forgot it (owner.py, on the server itself) → the name."""
    if not has_users():
        return signup(username, password)["name"]
    name = next(n for n, u in users().items() if u.get("admin"))
    if (username or "").strip().lower() not in ("", name):
        raise ValueError(f"The owner of these books is \"{name}\".")
    check_new(name, password)
    with _lock:
        all_users, salt = users(), secrets.token_hex(16)
        all_users[name].update(salt=salt, hash=_hash(password, salt), iter=ITERATIONS)
        _write(_path("users.json"), all_users)
        _drop_sessions(name)
    return name


def login(username, password, ip=""):
    """Account record when the password is right, else None. 5 wrong tries for a name, or 30 in all, in 10 min → wait."""
    name = str(username or "").strip().lower()[:40]
    key, now = (ip, name), time.time()
    if len(_fails) > 5000:  # someone tries many names: forget the old tries
        for k in [k for k, v in list(_fails.items()) if not v or now - v[-1] > 600]:
            _fails.pop(k, None)
    recent = [t for t in _fails.get(key, []) if now - t < 600]
    if len(recent) >= 5 or sum(now - t < 600 for (i, _), v in list(_fails.items()) if i == ip for t in v) >= 30:
        raise PermissionError("Too many wrong passwords. Wait 10 minutes and try again.")
    rec = users().get(name)
    # same work whether or not the user exists: response time does not reveal usernames
    good = _hash(str(password or "")[:200], rec["salt"] if rec else "00" * 16, rec["iter"] if rec else ITERATIONS)
    if rec and hmac.compare_digest(good, rec["hash"]):
        _fails.pop(key, None)
        if rec.get("temp") and rec["temp"] < now:
            raise PermissionError("This temporary password has expired. Ask the owner for a new one.")
        return dict(rec, name=name)
    _fails[key] = recent + [now]
    return None


def change_password(username, old, new):
    rec = login(username, old)
    if not rec:
        raise ValueError("Current password is wrong.")
    check_new(username, new)
    if new == old:
        raise ValueError("Please choose a password that is different from the old one.")
    with _lock:
        all_users = users()
        salt = secrets.token_hex(16)
        all_users[rec["name"]].update(salt=salt, hash=_hash(new, salt), iter=ITERATIONS)
        all_users[rec["name"]].pop("temp", None)
        _write(_path("users.json"), all_users)
        _drop_sessions(rec["name"])  # other devices must log in again


# ── sessions ──
def _sessions():
    now = time.time()
    return {k: v for k, v in _read(_path("sessions.json"), {}).items() if v.get("exp", 0) > now}


def new_session(name):
    token = secrets.token_urlsafe(32)
    with _lock:
        s = _sessions()
        s[hashlib.sha256(token.encode()).hexdigest()] = {"user": name, "exp": time.time() + SESSION_DAYS * 86400}
        _write(_path("sessions.json"), s)
    return token


def session_user(token):
    """The logged-in account for a session token, or None."""
    if not token or not ACCOUNTS:
        return None
    s = _sessions().get(hashlib.sha256(token.encode()).hexdigest())
    if not s:
        return None
    rec = users().get(s["user"])
    return dict(rec, name=s["user"]) if rec else None


def end_session(token):
    with _lock:
        s = _sessions()
        s.pop(hashlib.sha256((token or "").encode()).hexdigest(), None)
        _write(_path("sessions.json"), s)


def _drop_sessions(name):
    s = {k: v for k, v in _sessions().items() if v["user"] != name}
    _write(_path("sessions.json"), s)


def cookie(headers):
    for part in (headers.get("Cookie") or "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == COOKIE:
            return v
    return ""


def set_cookie(token, max_age=None, secure=False):
    age = SESSION_DAYS * 86400 if max_age is None else max_age
    return f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}" + ("; Secure" if secure else "")


# ── chats ──
def _chats_file(user):
    return _path("chats", user["id"] + ".json")


def chats(user):
    return _read(_chats_file(user), [])


def _clean_chat(c):
    if not isinstance(c, dict) or not CHAT_ID.match(str(c.get("id", ""))) or not isinstance(c.get("msgs"), list):
        raise ValueError("bad chat")
    return {"id": c["id"], "title": str(c.get("title", ""))[:200], "t": int(c.get("t") or time.time() * 1000),
            "msgs": [m for m in c["msgs"] if isinstance(m, dict) and m.get("role") in ("user", "assistant")]}


def save_chat(user, chat):
    chat = _clean_chat(chat)
    with _lock:
        all_chats = [c for c in chats(user) if c.get("id") != chat["id"]] + [chat]
        all_chats.sort(key=lambda c: c.get("t", 0), reverse=True)
        all_chats = all_chats[:MAX_CHATS]
        while len(all_chats) > 1 and len(json.dumps(all_chats)) > MAX_CHATS_BYTES:
            all_chats.pop()  # oldest first
        _write(_chats_file(user), all_chats)


def import_chats(user, items):
    """Chats that were saved in the browser before accounts: added once, newest kept."""
    n = 0
    for c in items if isinstance(items, list) else []:
        try:
            save_chat(user, c)
            n += 1
        except ValueError:
            pass
    return n


def delete_chat(user, chat_id):
    with _lock:
        _write(_chats_file(user), [c for c in chats(user) if c.get("id") != chat_id])


def delete_all_chats(user):
    with _lock:
        _write(_chats_file(user), [])
