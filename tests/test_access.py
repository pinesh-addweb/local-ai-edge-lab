"""Access control: Host check (DNS rebinding), same-site posts, access token, request limits, safe web fetches.
A real server runs in-process on a free port; no Ollama, no network."""
import http.client, json, os, sys, threading, unittest
from http.server import ThreadingHTTPServer
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pi-server"))
import access, server, web  # noqa: E402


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


class ServerAccessTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": f"localhost:{self.port}"}
        h.update(headers or {})
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data, r

    def test_health_and_page(self):
        self.assertEqual(self.req("GET", "/health")[0], 200)
        self.assertEqual(self.req("GET", "/")[0], 200)

    def test_foreign_host_refused(self):  # DNS rebinding
        self.assertEqual(self.req("GET", "/health", headers={"Host": "evil.example.com"})[0], 403)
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
            self.assertEqual(self.req("GET", "/health")[0], 401)
            self.assertEqual(self.req("GET", "/health", headers={"X-Token": "s3cret-test"})[0], 200)
            self.assertEqual(self.req("GET", "/login")[0], 200)
            self.assertEqual(self.req("POST", "/login", b"token=wrong",
                                      {"Content-Type": "application/x-www-form-urlencoded"})[0], 401)
            st, _, r = self.req("POST", "/login", b"token=s3cret-test",
                                {"Content-Type": "application/x-www-form-urlencoded"})
            self.assertEqual(st, 303)
            cookie = r.getheader("Set-Cookie")
            self.assertIn("HttpOnly", cookie)
            self.assertIn("SameSite=Strict", cookie)
            self.assertEqual(self.req("GET", "/health", headers={"Cookie": cookie.split(";")[0]})[0], 200)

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
        self.assertEqual(self.req("GET", "/health", headers={"Host": "192.168.1.50:8080"})[0], 200)

    def test_settings_and_send_stay_on_this_computer(self):
        with mock.patch.object(access, "is_local", return_value=False):
            self.assertEqual(self.req("POST", "/api/settings", b"{}", {"Content-Type": "application/json"})[0], 403)
            self.assertEqual(self.req("POST", "/api/send", b"{}", {"Content-Type": "application/json"})[0], 403)


if __name__ == "__main__":
    unittest.main()
