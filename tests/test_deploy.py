"""The server version: books only (AI=0), behind a proxy, owner account, backups. Offline, no Docker."""
import gzip, json, os, shutil, subprocess, sys, tarfile, tempfile, threading, time, unittest, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PI = os.path.join(ROOT, "pi-server")
sys.path.insert(0, PI)
import access, accounts, backup, books  # noqa: E402,E401


class Data(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.old = {k: os.environ.get(k) for k in ("ACCOUNTS_DIR", "BACKUP_DIR")}
        os.environ.update(ACCOUNTS_DIR=os.path.join(self.tmp, "data"), BACKUP_DIR=os.path.join(self.tmp, "backups"))
        accounts._fails.clear()

    def tearDown(self):
        for k, v in self.old.items():
            os.environ.pop(k) if v is None else os.environ.__setitem__(k, v)
        shutil.rmtree(self.tmp)


class BackupTest(Data):
    def shop(self):
        accounts.signup("ravi", "a-good-password")
        self.owner = dict(accounts.users()["ravi"], name="ravi")
        self.sell(5)

    def sell(self, qty):
        books.do({"action": "sale", "party": "Sita", "item": "Rice", "qty": qty, "rate": 100}, self.owner)

    def sales(self):
        with books.db() as con:
            return [r[0] for r in con.execute("SELECT qty FROM sales")]

    def test_backup_and_restore(self):
        self.shop()
        accounts.save_chat(self.owner, {"id": "c1", "title": "x", "msgs": []})
        name = os.path.basename(backup.make())
        self.assertEqual(os.stat(os.path.join(backup.folder(), name)).st_mode & 0o777, 0o600)
        with tarfile.open(os.path.join(backup.folder(), name)) as tar:
            self.assertNotIn("sessions.json", tar.getnames())
        time.sleep(1.1)
        self.sell(7)
        was = backup.restore(name)
        self.assertEqual(self.sales(), [5])
        self.assertEqual(len(accounts.chats(self.owner)), 1)
        backup.restore(os.path.basename(was))  # and back again: nothing was lost
        self.assertEqual(self.sales(), [5, 7])

    def test_the_home_list_is_the_start_of_the_full_list(self):
        self.shop()
        for i in range(30):
            books.do({"action": ("sale", "purchase")[i % 2], "party": "Sita", "item": "Rice", "qty": i + 1, "rate": 100, "date": "2026-11-%02d" % (i * 7 % 28 + 1)}, self.owner)
            books.do({"action": "expense", "category": "tea", "amount": 10 + i, "date": "2026-11-%02d" % (i * 5 % 28 + 1)}, self.owner)
        every = lambda **k: [(e["table"], e["id"]) for n in range(1, 6) for e in books.view("entries", self.owner, dict(k, page=n))["entries"]]  # noqa: E731
        rows = every()
        self.assertEqual((len(rows) >= 61, len(set(rows))), (True, 61))
        self.assertEqual([(e["table"], e["id"]) for e in books.view("home", self.owner)["entries"]], rows[:8])
        with books.db() as con:
            days = [con.execute(f"SELECT date, created, id FROM {t} WHERE id = ?", (i,)).fetchone() for t, i in rows[:61]]
            self.assertEqual(books.money_now(con), books.money_now(con, "9999"))
        self.assertEqual([tuple(d) for d in days], sorted((tuple(d) for d in days), reverse=True))

    def test_reports_follow_a_restore(self):
        self.shop()
        stock = lambda: list(books.ledger.in_stock(books.db()).values())[0][0]  # noqa: E731
        name = backup.make()
        self.sell(7)
        self.assertEqual(stock(), -12)
        backup.restore(name)
        self.assertEqual(stock(), -5)

    def test_bad_files_change_nothing(self):
        self.shop()
        good = backup.make()
        evil = os.path.join(self.tmp, "evil.tar.gz")
        with tarfile.open(evil, "w:gz") as tar:
            tar.add(good, "../../outside")
        half = os.path.join(self.tmp, "half.tar.gz")
        with open(good, "rb") as f, open(half, "wb") as g:
            g.write(f.read()[:-200])
        damaged = os.path.join(self.tmp, "damaged.tar.gz")
        junk = os.path.join(self.tmp, "junk")
        with open(junk, "wb") as f:
            f.write(b"SQLite format 3\0" + b"x" * 5000)
        with tarfile.open(damaged, "w:gz") as tar:
            tar.add(os.path.join(accounts.data_dir(), "users.json"), "users.json")
            tar.add(junk, "books.db")
        for path in (evil, half, damaged, junk, os.path.join(self.tmp, "missing")):
            with self.assertRaises(ValueError, msg=path):
                backup.restore(path)
            self.assertEqual(self.sales(), [5])
        self.assertFalse([f for f in os.listdir(accounts.data_dir()) if f.startswith(".restore")])

    def test_while_people_work(self):
        self.shop()
        stop = threading.Event()

        def work():
            while not stop.is_set():
                self.sell(1)
        t = threading.Thread(target=work)
        t.start()
        try:
            names = [backup.make(w) for w in ("a", "b", "c")]
        finally:
            stop.set()
            t.join()
        for n in names:
            backup.restore(n)
            with books.db() as con:
                self.assertEqual(con.execute("SELECT SUM(qty) FROM sales").fetchone()[0], -con.execute("SELECT stock FROM items").fetchone()[0])

    def test_which_are_kept(self):
        os.makedirs(backup.folder())
        for y, m, d in [(2025, m, d) for m in range(1, 13) for d in range(1, 29)] + [(2026, 1, d) for d in range(1, 29)]:
            for hour in ("090000", "200000"):
                open(os.path.join(backup.folder(), f"books-{y}-{m:02}-{d:02}_{hour}.tar.gz"), "w").close()
        open(os.path.join(backup.folder(), "my-own-copy.tar.gz"), "w").close()
        backup._tidy()
        left = backup.all_backups()
        self.assertEqual({f[6:16] for f in left if f[6:13] == "2026-01"}, {"2026-01-01"} | {f"2026-01-{d}" for d in range(15, 29)})
        self.assertEqual(len({f[6:13] for f in left}), 12)
        self.assertTrue(os.path.exists(os.path.join(backup.folder(), "my-own-copy.tar.gz")))

    def test_when(self):
        self.assertTrue(backup.due())
        self.shop()
        backup.make()
        self.sell(1)
        self.assertFalse(backup.due())                          # a few seconds ago
        self.assertTrue(backup.due(time.time() + 7 * 3600))
        for f in os.listdir(accounts.data_dir()):
            os.utime(os.path.join(accounts.data_dir(), f), (1, 1))
        self.assertFalse(backup.due(time.time() + 7 * 3600))    # nothing changed: the old one is still right

    def test_owner(self):
        self.assertEqual(accounts.set_owner("Ravi", "a-good-password"), "ravi")
        token = accounts.new_session("ravi")
        with self.assertRaises(ValueError):
            accounts.set_owner("eve", "another-password")
        accounts.set_owner("", "another-password")
        self.assertIsNone(accounts.session_user(token))
        self.assertTrue(accounts.login("ravi", "another-password"))
        self.assertTrue(accounts.users()["ravi"]["admin"])


class GuessingTest(Data):
    def test_one_visitor_can_not_lock_the_others_out(self):
        accounts.signup("ravi", "a-good-password")
        for _ in range(5):
            self.assertIsNone(accounts.login("ravi", "wrong", "9.9.9.9"))
        with self.assertRaises(PermissionError):
            accounts.login("ravi", "a-good-password", "9.9.9.9")
        self.assertTrue(accounts.login("ravi", "a-good-password", "8.8.8.8"))

    def test_many_names_from_one_address(self):
        accounts.signup("ravi", "a-good-password")
        accounts._fails.update({("9.9.9.9", f"n{i}"): [time.time()] for i in range(30)})
        with self.assertRaises(PermissionError):
            accounts.login("ravi", "a-good-password", "9.9.9.9")

    def test_the_address_is_the_one_the_proxy_saw(self):
        was, access.BEHIND_PROXY = access.BEHIND_PROXY, True
        try:
            self.assertEqual(access.client_ip("172.18.0.3", {"X-Forwarded-For": "1.1.1.1, 9.9.9.9"}), "9.9.9.9")
            access.BEHIND_PROXY = False
            self.assertEqual(access.client_ip("5.5.5.5", {"X-Forwarded-For": "1.1.1.1"}), "5.5.5.5")
        finally:
            access.BEHIND_PROXY = was


class BooksOnlyTest(Data):
    def test_server_without_ai(self):
        accounts.signup("ravi", "a-good-password")
        port = "18473"
        env = dict(os.environ, AI="0", PORT=port, BIND="127.0.0.1", BEHIND_PROXY="1", ALLOWED_HOSTS="shop.example.com", SIGNUP="0",
                   OLLAMA_URL="http://127.0.0.1:9")
        p = subprocess.Popen([sys.executable, os.path.join(PI, "server.py")], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        class Stay(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a):
                return None
        web = urllib.request.build_opener(Stay)

        def call(path, body=None, cookie="", host="shop.example.com"):
            h = {"X-Forwarded-Host": host, "X-Forwarded-Proto": "https", "X-Forwarded-For": "9.9.9.9", "Cookie": cookie}
            if body is not None:
                h.update({"Content-Type": "application/json", "Origin": "https://" + host})
            try:
                r = web.open(urllib.request.Request(f"http://127.0.0.1:{port}{path}", None if body is None else json.dumps(body).encode(), h), timeout=10)
                return r.status, r.headers, r.read().decode()
            except urllib.error.HTTPError as e:
                return e.code, e.headers, e.read().decode()
        try:
            for _ in range(50):
                try:
                    code, _, text = call("/health")
                    break
                except OSError:
                    time.sleep(0.2)
            self.assertEqual((code, text), (200, '{"ok": true}'))  # nothing about the server to strangers
            self.assertEqual(call("/books")[1]["Location"], "/login")
            self.assertEqual(call("/books", host="evil.example.net")[0], 403)
            self.assertEqual(call("/api/signup", {"username": "eve", "password": "eves-password"})[0], 400)
            code, h, _ = call("/api/login", {"username": "ravi", "password": "a-good-password"})
            self.assertEqual(code, 200)
            self.assertIn("Secure", h["Set-Cookie"])
            me = h["Set-Cookie"].split(";")[0]
            self.assertEqual(call("/", cookie=me)[1]["Location"], "/books")
            self.assertFalse(json.loads(call("/api/books/state", {}, me)[2])["ai"])
            # text travels packed, and the browser does not fetch the same page twice
            def raw(path, **h):
                h = dict({"X-Forwarded-Host": "shop.example.com", "X-Forwarded-Proto": "https", "X-Forwarded-For": "9.9.9.9", "Cookie": me}, **{k.replace("_", "-"): v for k, v in h.items()})
                try:
                    with web.open(urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers=h), timeout=10) as r:
                        return r.status, r.headers, r.read()
                except urllib.error.HTTPError as e:
                    return e.code, e.headers, e.read()
            for path in ("/books", "/words.js", "/ui.css"):
                code, h, packed = raw(path, Accept_Encoding="gzip, br")
                plain = raw(path)[2]
                self.assertEqual((h["Content-Encoding"], gzip.decompress(packed), int(h["Content-Length"])), ("gzip", plain, len(packed)), path)
                self.assertLess(len(packed), len(plain) * .6)
                self.assertIsNone(raw(path, Accept_Encoding="gzip;q=0")[1]["Content-Encoding"])
                self.assertEqual([raw(path, If_None_Match=h["ETag"])[i] for i in (0, 2)], [304, b""])
                self.assertEqual(raw(path, If_None_Match='W/"old"')[0], 200)
            self.assertIn("max-age", raw("/fonts/InterVariable.woff2")[1]["Cache-Control"])
            self.assertEqual(json.loads(call("/api/books/view", {"view": "typing"}, me)[2]), {"warming": False})  # no AI here
            for path in ("/api/chat", "/ask", "/api/today", "/api/send", "/api/settings"):
                self.assertEqual(call(path, {}, me)[0], 404, path)
            self.assertIn("card", json.loads(call("/api/books/say", {"text": "sold 5 bags rice to Sita at 1200"}, me)[2]))
            for _ in range(50):  # the first backup comes by itself
                if backup.all_backups():
                    break
                time.sleep(0.2)
            self.assertEqual(len(backup.all_backups()), 1)
            self.assertEqual(call("/api/books/backup")[0] in (302, 303, 401), True)  # a stranger gets nothing
            req = urllib.request.Request(f"http://127.0.0.1:{port}/api/books/backup", headers={"X-Forwarded-Host": "shop.example.com", "X-Forwarded-Proto": "https", "X-Forwarded-For": "9.9.9.9", "Cookie": me})
            with web.open(req, timeout=10) as r:
                got = os.path.join(self.tmp, "got.tar.gz")
                with open(got, "wb") as f:
                    f.write(r.read())
            with tarfile.open(got) as tar:
                self.assertIn("books.db", tar.getnames())
        finally:
            p.terminate()
            p.wait()


if __name__ == "__main__":
    unittest.main()
