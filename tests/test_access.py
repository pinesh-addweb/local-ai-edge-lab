"""Access control: Host check (DNS rebinding), same-site posts, access token, request limits, safe web fetches.
A real server runs in-process on a free port; no Ollama, no network."""
import http.client, json, os, sys, tempfile, threading, unittest
from http.server import ThreadingHTTPServer
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pi-server"))
import access, accounts, server, web  # noqa: E402

# the defaults, whatever this machine's .env says (a codespace sets BEHIND_PROXY=1 and its own host name)
_DEFAULTS = [mock.patch.object(access, "BEHIND_PROXY", False), mock.patch.object(access, "ALLOWED_HOSTS", set()),
             mock.patch.object(access, "ACCESS_TOKEN", ""), mock.patch.object(accounts, "ACCOUNTS", True),
             mock.patch.object(accounts, "SIGNUP", True), mock.patch.object(server, "TODAY_ALLOW_LAN", False)]


def setUpModule():
    for p in _DEFAULTS:
        p.start()


def tearDownModule():
    for p in _DEFAULTS:
        p.stop()


class AccessRulesTest(unittest.TestCase):
    def test_host_names(self):
        self.assertEqual(access.host_name("LocalHost:8080"), "localhost")
        self.assertEqual(access.host_name("[::1]:8080"), "::1")
        self.assertTrue(access.host_ok("localhost:8080"))
        self.assertTrue(access.host_ok("127.0.0.1"))
        self.assertFalse(access.host_ok("evil.example.com:8080"))  # DNS rebinding: a page's own domain
        self.assertFalse(access.host_ok(None))
        with mock.patch.object(access, "ALLOWED_HOSTS", {"pi.tailnet.ts.net"}):
            self.assertTrue(access.host_ok("pi.tailnet.ts.net:8080"))
        with mock.patch.object(access, "ALLOWED_HOSTS", {"*"}):
            self.assertTrue(access.host_ok("anything"))

    def test_same_site(self):
        ok = {"Host": "localhost:8080", "Origin": "http://localhost:8080", "Content-Type": "application/json"}
        self.assertTrue(access.same_site(ok))
        self.assertTrue(access.same_site({"Host": "localhost:8080"}))  # curl / scripts: no Origin
        self.assertFalse(access.same_site(dict(ok, Origin="http://evil.example.com")))
        self.assertFalse(access.same_site(dict(ok, Origin="http://localhost:9999")))  # another local app
        self.assertFalse(access.same_site(dict(ok, **{"Content-Type": "text/plain"})))  # form posts
        lan = access.own_names() - {"localhost", "127.0.0.1", "::1"}
        ip = next((n for n in lan if n.count(".") == 3), None)
        if ip:  # a phone on the LAN: the page's own address is fine too
            self.assertTrue(access.same_site({"Host": f"{ip}:8080", "Origin": f"http://{ip}:8080",
                                              "Content-Type": "application/json"}))

    def test_token(self):
        with mock.patch.object(access, "ACCESS_TOKEN", ""):
            self.assertTrue(access.authorized("192.168.1.9", {}))  # no token set: open (as before)
        with mock.patch.object(access, "ACCESS_TOKEN", "s3cret-test"):
            self.assertTrue(access.authorized("127.0.0.1", {}))  # this computer: always
            self.assertFalse(access.authorized("192.168.1.9", {}))
            self.assertFalse(access.authorized("192.168.1.9", {"X-Token": "wrong"}))
            self.assertTrue(access.authorized("192.168.1.9", {"X-Token": "s3cret-test"}))
            self.assertTrue(access.authorized("192.168.1.9", {"Authorization": "Bearer s3cret-test"}))
            self.assertTrue(access.authorized("192.168.1.9", {"Cookie": "a=1; edge_token=s3cret-test"}))

    def test_body_length(self):
        self.assertEqual(access.body_length({"Content-Length": "10"}), 10)
        self.assertEqual(access.body_length({}), 0)
        self.assertIsNone(access.body_length({"Content-Length": "abc"}))
        self.assertIsNone(access.body_length({"Content-Length": "-1"}))
        self.assertIsNone(access.body_length({"Content-Length": str(access.MAX_BODY + 1)}))

    def test_options_whitelist(self):
        out = server.clean_options({"temperature": 0.3, "num_ctx": 999999, "num_predict": "50", "keep_alive": -1,
                                    "num_gpu": 99, "use_mmap": False})
        self.assertEqual(out, {"temperature": 0.3, "num_ctx": server.MAX_NUM_CTX, "num_predict": 50})
        self.assertEqual(server.clean_options("junk"), {})
        self.assertEqual(server.clean_options({"num_ctx": "lots"}), {})


class ProxyTest(unittest.TestCase):
    """Codespaces / tunnels forward from localhost: those visitors are never "this computer"."""
    def test_forwarded_requests_are_not_local(self):
        self.assertTrue(access.is_local("127.0.0.1", {}))
        for h in ("X-Forwarded-For", "X-Forwarded-Host", "Cf-Connecting-Ip", "Forwarded"):
            self.assertFalse(access.is_local("127.0.0.1", {h: "203.0.113.9"}), h)
        with mock.patch.object(access, "BEHIND_PROXY", True):
            self.assertFalse(access.is_local("127.0.0.1", {}))  # proxy mode: nobody is local

    def test_forwarded_host_and_https(self):
        h = {"Host": "localhost:8080", "X-Forwarded-Host": "demo-8080.app.github.dev", "X-Forwarded-Proto": "https",
             "Origin": "https://demo-8080.app.github.dev", "Content-Type": "application/json"}
        with mock.patch.object(access, "BEHIND_PROXY", True), \
                mock.patch.object(access, "ALLOWED_HOSTS", {"demo-8080.app.github.dev"}):
            self.assertEqual(access.request_host(h), "demo-8080.app.github.dev")
            self.assertTrue(access.same_site(h))
            self.assertTrue(access.https(h))
            self.assertFalse(access.host_ok("other-8080.app.github.dev"))
        with mock.patch.object(access, "ALLOWED_HOSTS", {".app.github.dev"}):
            self.assertTrue(access.host_ok("anything-8080.app.github.dev"))
            self.assertFalse(access.host_ok("app.github.dev.evil.example"))
        self.assertEqual(access.request_host(h), "localhost:8080")  # not behind a proxy: the Host header
        self.assertIn("; Secure", accounts.set_cookie("t", secure=True))


class PublicUrlTest(unittest.TestCase):
    def test_only_public_web_pages(self):
        for url in ("http://127.0.0.1:8080/api/today", "http://localhost:11434/api/tags", "http://192.168.1.1/",
                    "http://10.0.0.5/", "http://169.254.169.254/latest/meta-data", "http://[::1]/",
                    "file:///etc/passwd", "ftp://example.com/x", "http://100.100.100.100/"):
            self.assertFalse(web.public_url(url), url)
        with mock.patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.215.14", 443))]):
            self.assertTrue(web.public_url("https://example.com/page"))
        with mock.patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.215.14", 443)),
                                                            (2, 1, 6, "", ("127.0.0.1", 443))]):
            self.assertFalse(web.public_url("https://rebind.example/"))  # any private address: no

    def test_fetch_refuses_private(self):
        with self.assertRaises(Exception):
            web.fetch_page("http://127.0.0.1:8080/api/today")


class LiveServer(unittest.TestCase):
    """A real server on a free port, with accounts in a temporary folder."""
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.env = mock.patch.dict(os.environ, {"ACCOUNTS_DIR": cls.tmp.name})
        cls.env.start()
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.env.stop()
        cls.tmp.cleanup()

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": f"localhost:{self.port}"}
        h.update(headers or {})
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data, r


class ServerAccessTest(LiveServer):
    """ACCOUNTS=0: the single-user mode (this computer is the owner, ACCESS_TOKEN signs other devices in)."""
    def setUp(self):
        self.off = mock.patch.object(accounts, "ACCOUNTS", False)
        self.off.start()

    def tearDown(self):
        self.off.stop()

    def test_health_and_page(self):
        self.assertEqual(self.req("GET", "/api/today/status")[0], 200)
        self.assertEqual(self.req("GET", "/")[0], 200)

    def test_foreign_host_refused(self):  # DNS rebinding
        self.assertEqual(self.req("GET", "/api/today/status", headers={"Host": "evil.example.com"})[0], 403)
        self.assertEqual(self.req("POST", "/api/today", b"{}", {"Host": "evil.example.com"})[0], 403)

    def test_plan_my_day_needs_the_chat_page(self):
        st, data, _ = self.req("POST", "/api/today", b"{}", {"Origin": "http://evil.example.com",
                                                            "Content-Type": "application/json"})
        self.assertEqual(st, 403)
        self.assertIn(b"chat page", data)

    def test_too_big_or_bad_body(self):
        self.assertEqual(self.req("POST", "/api/chat", headers={"Content-Length": "abc"})[0], 413)
        self.assertEqual(self.req("POST", "/api/chat", headers={"Content-Length": str(access.MAX_BODY + 1)})[0], 413)
        self.assertEqual(self.req("POST", "/api/warm", b"not json")[0], 400)

    def test_token_for_other_devices(self):
        with mock.patch.object(access, "ACCESS_TOKEN", "s3cret-test"), \
                mock.patch.object(access, "is_local", return_value=False):
            st, _, r = self.req("GET", "/")
            self.assertEqual((st, r.getheader("Location")), (303, "/login"))
            self.assertEqual(self.req("GET", "/api/today/status")[0], 401)
            self.assertEqual(self.req("GET", "/api/today/status", headers={"X-Token": "s3cret-test"})[0], 200)
            self.assertEqual(self.req("GET", "/login")[0], 200)
            self.assertEqual(self.req("POST", "/login", b"token=wrong",
                                      {"Content-Type": "application/x-www-form-urlencoded"})[0], 401)
            st, _, r = self.req("POST", "/login", b"token=s3cret-test",
                                {"Content-Type": "application/x-www-form-urlencoded"})
            self.assertEqual(st, 303)
            cookie = r.getheader("Set-Cookie")
            self.assertIn("HttpOnly", cookie)
            self.assertIn("SameSite=Strict", cookie)
            self.assertEqual(self.req("GET", "/api/today/status", headers={"Cookie": cookie.split(";")[0]})[0], 200)

    def test_plan_my_day_from_the_lan(self):
        lan = f"192.168.1.50:{self.port}"  # a phone opening http://<this computer's IP>:port
        h = {"Host": lan, "Origin": f"http://{lan}", "Content-Type": "application/json"}
        with mock.patch.object(access, "is_local", return_value=False), \
                mock.patch.object(server.today, "configured", return_value=False):
            with mock.patch.object(server, "TODAY_ALLOW_LAN", False):
                st, data, _ = self.req("POST", "/api/today", b"{}", h)
                self.assertEqual(st, 403)
                self.assertIn(b"TODAY_ALLOW_LAN", data)
            with mock.patch.object(server, "TODAY_ALLOW_LAN", True):
                st, data, _ = self.req("POST", "/api/today", b"{}", h)
                self.assertEqual(st, 400)  # let in; stops only because nothing is connected in the test
                self.assertIn(b"nothing to read", data)
                h2 = dict(h, Origin="http://evil.example.com")
                self.assertEqual(self.req("POST", "/api/today", b"{}", h2)[0], 403)  # other website: never

    def test_ip_hosts_pass(self):  # any IP literal is safe: DNS rebinding needs a domain name
        self.assertTrue(access.host_ok("10.1.2.3:8080"))
        self.assertTrue(access.host_ok("[fe80::1]:8080"))
        self.assertEqual(self.req("GET", "/api/today/status", headers={"Host": "192.168.1.50:8080"})[0], 200)

    def test_settings_and_send_stay_on_this_computer(self):
        with mock.patch.object(access, "is_local", return_value=False):
            self.assertEqual(self.req("POST", "/api/settings", b"{}", {"Content-Type": "application/json"})[0], 403)
            self.assertEqual(self.req("POST", "/api/send", b"{}", {"Content-Type": "application/json"})[0], 403)



class AccountsTest(LiveServer):
    """ACCOUNTS=1: sign up, log in, chats per account, the owner's private features."""
    def setUp(self):
        for f in ("users.json", "sessions.json"):
            p = os.path.join(self.tmp.name, f)
            if os.path.exists(p):
                os.remove(p)
        accounts._fails.clear()

    def api(self, path, body, cookie=None, origin=True):
        h = {"Content-Type": "application/json"}
        if origin:
            h["Origin"] = f"http://localhost:{self.port}"
        if cookie:
            h["Cookie"] = cookie
        st, data, r = self.req("POST", path, json.dumps(body).encode(), h)
        set_cookie = r.getheader("Set-Cookie") or ""
        return st, json.loads(data or b"{}"), set_cookie.split(";")[0]

    def signup(self, name, pw="correct horse 1"):
        st, j, c = self.api("/api/signup", {"username": name, "password": pw})
        self.assertEqual(st, 200, j)
        return c, j

    def test_page_needs_login_and_first_account_is_owner(self):
        st, _, r = self.req("GET", "/", headers={"Cookie": "x=1"})
        self.assertEqual((st, r.getheader("Location")), (303, "/login"))
        self.assertEqual(self.req("GET", "/login")[0], 200)
        me = json.loads(self.req("GET", "/api/me")[1])
        self.assertTrue(me["first"])
        owner, j = self.signup("Owner")
        self.assertEqual((j["user"], j["admin"]), ("owner", True))
        _, j2 = self.signup("guest")
        self.assertFalse(j2["admin"])
        self.assertEqual(self.req("GET", "/", headers={"Cookie": owner})[0], 200)
        self.assertIn("HttpOnly", self.api("/api/login", {"username": "owner", "password": "correct horse 1"})[0] and
                      self.req("POST", "/api/login", json.dumps({"username": "owner", "password": "correct horse 1"}).encode(),
                               {"Content-Type": "application/json"})[2].getheader("Set-Cookie"))

    def test_passwords_are_hashed_and_files_private(self):
        self.signup("owner", "my secret pw 9")
        raw = open(os.path.join(self.tmp.name, "users.json")).read()
        self.assertNotIn("my secret pw 9", raw)
        self.assertIn("hash", raw)
        for f in ("users.json", "sessions.json"):
            self.assertEqual(os.stat(os.path.join(self.tmp.name, f)).st_mode & 0o777, 0o600)

    def test_login_logout_and_wrong_password(self):
        self.signup("owner")
        self.assertEqual(self.api("/api/login", {"username": "owner", "password": "nope nope"})[0], 401)
        self.assertEqual(self.api("/api/login", {"username": "nobody", "password": "nope nope"})[0], 401)
        st, j, c = self.api("/api/login", {"username": "OWNER", "password": "correct horse 1"})
        self.assertEqual((st, j["user"]), (200, "owner"))
        self.assertEqual(self.req("GET", "/api/chats", headers={"Cookie": c})[0], 200)
        self.api("/api/logout", {}, c)
        self.assertEqual(self.req("GET", "/api/chats", headers={"Cookie": c})[0], 401)  # session ended

    def test_signup_rules(self):
        self.assertEqual(self.api("/api/signup", {"username": "ab", "password": "long enough"})[0], 400)
        self.assertEqual(self.api("/api/signup", {"username": "owner", "password": "short"})[0], 400)
        self.signup("owner")
        self.assertEqual(self.api("/api/signup", {"username": "owner", "password": "another one 1"})[0], 400)
        with mock.patch.object(accounts, "SIGNUP", False):
            self.assertEqual(self.api("/api/signup", {"username": "late", "password": "another one 1"})[0], 400)

    def test_other_websites_cannot_log_in_or_sign_up(self):
        h = {"Content-Type": "application/json", "Origin": "http://evil.example.com"}
        body = json.dumps({"username": "owner", "password": "correct horse 1"}).encode()
        self.assertEqual(self.req("POST", "/api/signup", body, h)[0], 403)
        self.assertEqual(self.req("POST", "/api/login", body, h)[0], 403)

    def test_guessing_is_slowed_down(self):
        self.signup("owner")
        for _ in range(5):
            self.api("/api/login", {"username": "owner", "password": "wrong pass"})
        self.assertEqual(self.api("/api/login", {"username": "owner", "password": "correct horse 1"})[0], 429)

    def test_chats_are_per_account(self):
        a, _ = self.signup("owner")
        b, _ = self.signup("guest")
        chat = {"id": "c1", "title": "Hello", "t": 1, "msgs": [{"role": "user", "content": "hi"}]}
        self.assertEqual(self.api("/api/chats/save", {"chat": chat}, a)[0], 200)
        self.assertEqual(json.loads(self.req("GET", "/api/chats", headers={"Cookie": a})[1])[0]["title"], "Hello")
        self.assertEqual(json.loads(self.req("GET", "/api/chats", headers={"Cookie": b})[1]), [])  # not shared
        self.assertEqual(self.api("/api/chats/save", {"chat": {"id": "../x", "msgs": []}}, a)[0], 400)
        self.assertEqual(self.api("/api/chats/import", {"chats": [dict(chat, id="c2"), {"bad": 1}]}, a)[1]["added"], 1)
        self.api("/api/chats/delete", {"id": "c1"}, a)
        self.assertEqual([c["id"] for c in json.loads(self.req("GET", "/api/chats", headers={"Cookie": a})[1])], ["c2"])
        self.api("/api/chats/delete", {"all": True}, a)
        self.assertEqual(json.loads(self.req("GET", "/api/chats", headers={"Cookie": a})[1]), [])
        self.assertEqual(self.api("/api/chats/save", {"chat": chat})[0], 401)  # not signed in

    def test_only_the_owner_reads_mail_and_notes(self):
        owner, _ = self.signup("owner")
        guest, _ = self.signup("guest")
        h = {"Origin": f"http://localhost:{self.port}", "Content-Type": "application/json"}
        with mock.patch.object(server.today, "configured", return_value=False):
            st, data, _ = self.req("POST", "/api/today", b"{}", dict(h, Cookie=guest))
            self.assertEqual(st, 403)
            self.assertIn(b"owner", data)
            self.assertEqual(self.req("POST", "/api/today", b"{}", dict(h, Cookie=owner))[0], 400)  # let in
        self.assertFalse(json.loads(self.req("GET", "/api/today/status", headers={"Cookie": guest})[1])["allowed"])
        self.assertEqual(self.req("GET", "/api/settings", headers={"Cookie": guest})[0], 403)
        self.assertEqual(self.req("POST", "/api/send", b"{}", dict(h, Cookie=guest))[0], 403)
        st, data, _ = self.req("POST", "/api/chat", json.dumps({"messages": [{"role": "user", "content": "show my notes"}]}).encode(),
                               dict(h, Cookie=guest))
        self.assertIn(b"only the owner", data)

    def test_proxied_visitors_need_an_account(self):
        # through Codespaces / a tunnel the request comes from 127.0.0.1 but is not this computer
        self.assertEqual(self.req("GET", "/api/today/status", headers={"X-Forwarded-For": "203.0.113.9"})[0], 401)
        st, data, _ = self.req("POST", "/api/chat", b'{"messages":[{"role":"user","content":"hi"}]}',
                               {"X-Forwarded-For": "203.0.113.9", "Content-Type": "application/json"})
        self.assertEqual(st, 401)

    def test_other_devices_need_an_account_or_the_api_token(self):
        with mock.patch.object(access, "is_local", return_value=False):
            self.assertEqual(self.req("GET", "/api/today/status")[0], 401)
            with mock.patch.object(access, "ACCESS_TOKEN", "s3cret-test"):
                self.assertEqual(self.req("GET", "/api/today/status", headers={"X-Token": "s3cret-test"})[0], 200)  # ESP32
            c, _ = self.signup("owner")
            self.assertEqual(self.req("GET", "/api/today/status", headers={"Cookie": c})[0], 200)


if __name__ == "__main__":
    unittest.main()


class ProxyOriginTest(unittest.TestCase):
    """Codespaces' proxy may forward the host with ':443' or not at all: the page's own posts must still pass."""
    H = "demo-8080.app.github.dev"

    def check(self, xfh, origin):
        h = {"Content-Type": "application/json", "Host": "localhost:8080", "Origin": origin}
        if xfh:
            h.update({"X-Forwarded-Host": xfh, "X-Forwarded-Proto": "https"})
        with mock.patch.object(access, "BEHIND_PROXY", True), mock.patch.object(access, "ALLOWED_HOSTS", {self.H}):
            return access.same_site(h)

    def test_own_page_passes(self):
        for xfh in (self.H, self.H + ":443", None):
            self.assertTrue(self.check(xfh, "https://" + self.H), xfh)

    def test_other_sites_blocked(self):
        self.assertFalse(self.check(self.H, "https://evil.example"))
        self.assertFalse(self.check(self.H, "http://" + self.H))
        self.assertFalse(self.check(None, "https://evil.example"))

    def test_codespaces_rewritten_origin(self):
        # the Codespaces proxy turns the page's own Origin into http://localhost:<port>
        self.assertTrue(self.check(self.H, "http://localhost:%d" % access.PORT))
        self.assertFalse(self.check(self.H, "http://localhost:1"))
        with mock.patch.object(access, "BEHIND_PROXY", False):
            self.assertFalse(access.same_site({"Content-Type": "application/json", "Host": self.H,
                                               "Origin": "http://localhost:%d" % access.PORT}))
