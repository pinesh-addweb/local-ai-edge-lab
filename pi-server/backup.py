#!/usr/bin/env python3
"""Backups of everything people entered: books, accounts and saved chats, in one .tar.gz (standard library only).

  python3 backup.py now            make one
  python3 backup.py list           what there is
  python3 backup.py restore FILE   put one back (stop the server first; the present data is backed up before)

The server makes them by itself (in BACKUP_DIR, or .data/backups): every 6 hours if something changed. Kept: the last one of 14 days and the first one of each of
the last 12 months. A backup holds the whole shop: keep a copy on another computer, and keep it private.
"""
import io, os, re, shutil, sqlite3, sys, tarfile, tempfile, threading, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import accounts  # noqa: E402

NAME = re.compile(r"books-(\d{4})-(\d\d)-(\d\d)_(\d{6})(-[a-z]+)?\.tar\.gz")
WANTED = re.compile(r"books\.db|users\.json|my-notes\.md|chats/[0-9a-f]{1,64}\.json")  # sessions are left out: after a restore, log in again
HOURS, DAYS, MONTHS, OTHERS = 6, 14, 12, 5
_lock = threading.Lock()


def folder():
    return os.environ.get("BACKUP_DIR") or os.path.join(accounts.data_dir(), "backups")


def all_backups():
    """File names, newest first."""
    try:
        return sorted((f for f in os.listdir(folder()) if NAME.fullmatch(f)), key=lambda f: f[6:23], reverse=True)
    except OSError:
        return []


def _check_db(path):
    con = sqlite3.connect(path)
    try:
        if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("The books in this backup are damaged.")
        con.execute("SELECT COUNT(*) FROM audit").fetchone()
    except sqlite3.DatabaseError:
        raise ValueError("The books in this backup are damaged.")
    finally:
        con.close()


def make(why=""):
    """A new backup, checked → its path. People can keep working: SQLite copies the books as they are at one moment."""
    data = accounts.data_dir()
    with _lock, tempfile.TemporaryDirectory(prefix="books-backup-") as tmp:
        os.makedirs(folder(), mode=0o700, exist_ok=True)
        files = []
        if os.path.exists(os.path.join(data, "books.db")):
            src, dst = sqlite3.connect(os.path.join(data, "books.db"), timeout=30), sqlite3.connect(os.path.join(tmp, "books.db"))
            src.backup(dst)
            dst.execute("PRAGMA journal_mode=DELETE")  # one file, nothing next to it
            dst.close()
            src.close()
            _check_db(os.path.join(tmp, "books.db"))
            files.append((os.path.join(tmp, "books.db"), "books.db"))
        for name in ["users.json", "my-notes.md"] + ["chats/" + f for f in (os.listdir(os.path.join(data, "chats")) if os.path.isdir(os.path.join(data, "chats")) else [])]:
            if WANTED.fullmatch(name) and os.path.isfile(os.path.join(data, name)):
                files.append((os.path.join(data, name), name))
        if not files:
            raise ValueError("There is nothing to back up yet.")
        path = os.path.join(folder(), time.strftime("books-%Y-%m-%d_%H%M%S") + (f"-{why}" if why else "") + ".tar.gz")
        part = path + ".part"
        with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
            with tarfile.open(fileobj=f, mode="w:gz") as tar:
                for real, name in files:
                    with open(real, "rb") as src:  # read first: a file that is replaced meanwhile can't break the archive
                        body = src.read()
                    info = tarfile.TarInfo(name)
                    info.size, info.mode, info.mtime = len(body), 0o600, int(time.time())
                    tar.addfile(info, io.BytesIO(body))
            f.flush()
            os.fsync(f.fileno())
        os.replace(part, path)
        _tidy()
    return path


def _tidy():
    """Daily ones: the last DAYS, and the first of each of the last MONTHS months. Others (before an update …): the last few."""
    have = all_backups()
    daily, others = [f for f in have if not NAME.fullmatch(f)[5]], [f for f in have if NAME.fullmatch(f)[5]]
    days, months = {}, {}
    for f in daily:  # newest first
        days.setdefault(f[6:16], f)
    for f in reversed(daily):
        months.setdefault(f[6:13], f)
    keep = set(daily[:3]) | {days[d] for d in sorted(days)[-DAYS:]} | {months[m] for m in sorted(months)[-MONTHS:]} | set(others[:OTHERS])
    for f in have:
        if f not in keep:
            os.remove(os.path.join(folder(), f))


def restore(name):
    """Puts a backup back, after checking all of it. → what the present data was saved as (or None when there was none)."""
    path = name if os.path.sep in name else os.path.join(folder(), name)
    if not os.path.isfile(path):
        raise ValueError(f"There is no backup {name}. See the list with: backups")
    data = accounts.data_dir()
    os.makedirs(data, mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".restore-", dir=data) as tmp:  # same disk: the files are moved in one step
        try:
            with tarfile.open(path, "r:gz") as tar:
                for m in tar:
                    if not m.isfile() or not WANTED.fullmatch(m.name):  # never a path outside, a link or an unknown file
                        raise ValueError("This file is not a backup of the books.")
                    to = os.path.join(tmp, m.name)
                    os.makedirs(os.path.dirname(to), mode=0o700, exist_ok=True)
                    with os.fdopen(os.open(to, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                        shutil.copyfileobj(tar.extractfile(m), f)
        except (tarfile.TarError, EOFError, OSError) as e:
            raise ValueError(f"This backup can't be read: {e}")
        if not os.path.exists(os.path.join(tmp, "users.json")):
            raise ValueError("This backup has no accounts in it: nobody could log in. Nothing was changed.")
        if os.path.exists(os.path.join(tmp, "books.db")):
            _check_db(os.path.join(tmp, "books.db"))
        before = None
        if os.path.exists(os.path.join(data, "users.json")):
            before = make("beforerestore")
        for old in ("books.db", "books.db-wal", "books.db-shm", "users.json", "sessions.json", "my-notes.md"):
            if os.path.exists(os.path.join(data, old)):
                os.remove(os.path.join(data, old))
        shutil.rmtree(os.path.join(data, "chats"), ignore_errors=True)
        for f in os.listdir(tmp):
            os.replace(os.path.join(tmp, f), os.path.join(data, f))
    return before


def due(now=None):
    """Has something changed since the last backup, and is that one HOURS old? (_tidy keeps the last one of each day)"""
    daily = [f for f in all_backups() if not NAME.fullmatch(f)[5]]
    if not daily:
        return True
    made = time.mktime(time.strptime(daily[0][6:23], "%Y-%m-%d_%H%M%S"))
    files = [os.path.join(accounts.data_dir(), f) for f in ("books.db", "books.db-wal", "users.json", "chats")]
    changed = max((os.path.getmtime(f) for f in files if os.path.exists(f)), default=0)
    return (now or time.time()) - made >= HOURS * 3600 and changed >= made


def every_day():
    """In the background, as long as the server runs: a backup every few hours when something changed."""
    import books
    def work():
        while True:
            try:
                if accounts.has_users() and due():
                    books.db().close()  # a new shop: the books exist from now on
                    print("Backup made:", make(), flush=True)
            except Exception as e:  # a full disk must not stop the shop, but it must be seen
                print("! BACKUP FAILED:", e, flush=True)
            time.sleep(900)
    threading.Thread(target=work, daemon=True).start()


if __name__ == "__main__":
    os.umask(0o077)
    what = sys.argv[1] if len(sys.argv) > 1 else "list"
    try:
        if what == "now":
            print(make(sys.argv[2] if len(sys.argv) > 2 and sys.argv[2].isalpha() else ""))
        elif what == "restore" and len(sys.argv) == 3:
            was = restore(sys.argv[2])
            print("Restored." + (f" What was there before is in {os.path.basename(was)}." if was else ""))
        elif what == "list":
            for f in all_backups():
                print(f"{f}  {os.path.getsize(os.path.join(folder(), f)) / 1000:.0f} KB")
        else:
            sys.exit(__doc__)
    except (ValueError, OSError, sqlite3.Error) as e:
        sys.exit(f"! {e}")
