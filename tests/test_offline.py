"""OFFLINE=1: nothing gets out, and the books work as always. python3 -m unittest tests.test_offline"""
import os, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
START = "import sys; sys.path.insert(0, %r); import offline, socket, urllib.request; offline.lock()\n" % os.path.join(ROOT, "pi-server")


def run(code, **env):  # the lock cannot be taken back: a program of its own
    with tempfile.TemporaryDirectory() as tmp:
        return subprocess.run([sys.executable, "-c", START + code], env=dict(os.environ, ACCOUNTS_DIR=tmp, **env), capture_output=True, text=True, timeout=60)


class OfflineTest(unittest.TestCase):
    def test_nothing_gets_out(self):
        r = run("""
import live, official, web
for go in (lambda: urllib.request.urlopen("https://example.com", timeout=3), lambda: socket.create_connection(("8.8.8.8", 53), 3), lambda: socket.gethostbyname_ex("example.com"),
           lambda: socket.create_connection(("192.168.1.77", 80), 3), lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", ("8.8.8.8", 53))):
    try:
        go()
        print("OUT")
    except Exception as e:
        print("blocked" if "OFFLINE" in str(e) else "other " + repr(e))
""")
        self.assertEqual(r.stdout.split("\n")[:5], ["blocked"] * 5, r.stdout + r.stderr)

    def test_this_computer_still_works(self):
        r = run("""
s = socket.socket(); s.bind(("127.0.0.1", 0)); s.listen(1)
socket.create_connection(("localhost", s.getsockname()[1]), 3); socket.create_connection(("127.0.0.1", s.getsockname()[1]), 3)
import access, books
o = {"name": "o", "admin": True}
books.do({"action": "add_item", "name": "Rice", "unit": "bag", "stock": 9}, o); books.do({"action": "add_party", "name": "Ramesh"}, o)
a, q = books.understand("sold 2 bags rice to Ramesh at 100", o)
books.do(a, o)
print(a["qty"], books.understand("profit", o)[0]["kind"])
""")
        self.assertEqual(r.stdout.strip(), "2 profit" if "2 profit" in r.stdout else "2.0 profit", r.stdout + r.stderr)

    def test_books_never_ask_for_the_internet(self):
        """Without the switch too: no part of the books even has the means to."""
        names = ("books", "books_io", "gujarati", "dialects", "ledger", "lots", "banks", "places", "quotes", "whatsapp", "accounts", "backup")
        for name in names:
            path = os.path.join(ROOT, "pi-server", name + ".py")
            with open(path, encoding="utf8") as f:
                code = f.read()
            for word in ("urllib.request", "http.client", "import socket", "smtplib", "ftplib"):
                self.assertNotIn(word, code, name)


if __name__ == "__main__":
    unittest.main()
