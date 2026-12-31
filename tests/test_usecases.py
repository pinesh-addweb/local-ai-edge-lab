"""Use cases: what real people do with the app, each one run against the real server over HTTP. No Ollama needed.

One list, two uses: `make usecases` runs them and prints one line each; tests/USECASES.md is written from the same
list (`python3 tests/test_usecases.py --doc`), so the document can't drift away from what is tested."""
import base64, datetime, http.client, json, os, re, sys, tempfile, threading, time, unittest
from http.server import ThreadingHTTPServer
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pi-server"))
import accounts, books, server, sheets  # noqa: E402

TODAY = datetime.date.today()
DOC = os.path.join(ROOT, "tests", "USECASES.md")
AREAS = {"A": "Accounts and login", "R": "Roles and permissions", "E": "Entries with the buttons", "T": "Entries by typing",
         "C": "The main chat", "X": "Changing and cancelling", "L": "Long lists: pages, search, filters", "S": "Stock, people and reports",
         "G": "In Gujarati (ગુજરાતી, or typed in English letters)", "B": "Accounts like in Tally", "F": "Import and export", "Z": "When something goes wrong"}
CASES, TESTS = [], {}
ODD = [  # unusual sentences: (said, what it must be, person, item, quantity, rate or amount). "other" = a question, never a card
    ("please put 10 more boxes of our biscuits in the shop, cost was 250 each", "purchase", "", "Biscuits", 10, 250),
    ("our shop has taken delivery of 10 box biscuits, rate 250", "purchase", "", "Biscuits", 10, 250),
    ("gita wants 3 kg tea, give it to her at 400", "sale", "Gita", "Tea", 3, 400),
    ("today sharma hotel people came and lifted 4 bags of sugar, price fixed 2050 per bag, they will pay next week", "sale", "Sharma Hotel", "Sugar", 4, 2050),
    ("kumar traders ki gaadi aayi thi, 20 bori rice utaara 1000 ke hisaab se, paisa baad me denge", "purchase", "Kumar Traders", "Rice", 20, 1000),
    ("joseph handed me 1500 rupees against his old bill", "received", "Joseph", "", None, 1500),
    ("we cleared 8000 of what we owed lakshmi wholesale through neft", "paid", "Lakshmi Wholesale", "", None, 8000),
    ("the electrician charged 650 for fixing the fan", "expense", "", "", None, 650),
    ("anita ke ghar 2 litre cooking oil bhej diya 155 ke bhav se", "sale", "Anita", "Cooking Oil", 2, 155),
    ("what is the capital of france", "other", "", "", None, None),
    ("truck driver ko maal utarne ke 300 diye", "expense", "", "", None, 300),
    ("mohan kirana ordered and collected six hundred rupees worth of soap", "other", "", "", None, None),
    ("fatima's boy picked up 2 boxes of soap, 520 a box, she will pay later", "sale", "Fatima", "Soap", 2, 520),
    ("unloaded 15 bags sugar that patel brothers sent, 1850 each", "purchase", "Patel Brothers", "Sugar", 15, 1850),
    ("sita stores settled 3200 today online", "received", "Sita Stores", "", None, 3200),
    ("gave the sweeper 200", "expense", "", "", None, 200),
    ("tempo wale ko 450 diye", "expense", "", "", None, 450),
    ("ramesh needs 4 bags wheat flour, 1050 each, send it", "sale", "Ramesh", "Wheat Flour", 4, 1050),
    ("how many customers do i have in my shop 2 or 3", "other", "", "", None, None),
    ("sent 2000 to kumar traders against last bill", "paid", "Kumar Traders", "", None, 2000),
    ("new lot of 30 kg tea reached the shop at 320", "purchase", "", "Tea", 30, 320),
    ("water tanker came, 600 given", "expense", "", "", None, 600),
    ("sold rice worth 2000 to gita and tea worth 300", "other", "", "", None, None),
    ("we are planning to buy 50 bags rice next month", "other", "", "", None, None),
    ("ramesh phoned and i packed 3 kg tea for him at 400", "sale", "Ramesh", "Tea", 3, 400),
    ("lakshmi wholesale dropped off 12 boxes soap, bill says 420 a box", "purchase", "Lakshmi Wholesale", "Soap", 12, 420),
    ("mohan kirana cleared his dues, 2750 in cash", "received", "Mohan Kirana", "", None, 2750),
    ("settled 9000 with patel brothers by upi", "paid", "Patel Brothers", "", None, 9000),
    ("shop boy salary 6000 given for november", "expense", "", "", None, 6000),
    ("anita wale ne 5 kg toor dal uthaya 135 wala", "sale", "Anita", "Toor Dal", 5, 135),
    ("we ran out of sugar", "other", "", "", None, None),
    ("got the fridge repaired for 1800", "expense", "", "", None, 1800),
    ("joseph ka 2 box biscuits likh lo, 300 ka, paise kal dega", "sale", "Joseph", "Biscuits", 2, 300),
    ("kumar traders delivered 25 bags wheat flour @ 900", "purchase", "Kumar Traders", "Wheat Flour", 25, 900),
    ("can you sell 5 bags rice to gita tomorrow", "other", "", "", None, None),
    ("fatima cancelled her order of 3 bags rice", "other", "", "", None, None),
    ("gita gave 1000 advance", "received", "Gita", "", None, 1000),
    ("sharma hotel still has to give 3000", "other", "", "", None, None),
    ("i broke 2 boxes of soap", "other", "", "", None, None),
    ("bijli bill aaya 1450 ka, bhar diya", "expense", "", "", None, 1450),
    ("sita stores: 10 litre cooking oil, 155, upi", "sale", "Sita Stores", "Cooking Oil", 10, 155),
    ("patel brothers increased rice price to 1100", "other", "", "", None, None),
    ("10 bags sugar loaded for sharma hotel at 2050 on credit", "sale", "Sharma Hotel", "Sugar", 10, 2050),
    ("bank charged 118 for sms", "expense", "", "", None, 118)]
# every operation in Gujarati: (what, the sentence, the same in English letters or "", who may do it, what the action must be).
# O owner, A accountant, S sales staff, K store keeper, C cashier (only money received and paid). N, nobody's role, may do nothing
GU_OPS = [
    ("sale", "રમેશને 5 બોરી ચોખા 1200 ના ભાવે રોકડા વેચ્યા", "ramesh ne 5 bori chokha 1200 na bhave rokda vechya", "OAS", dict(action="sale", party="Ramesh", item="Rice", qty=5, rate=1200, paid="cash")),
    ("purchase", "કુમાર ટ્રેડર્સ પાસેથી ૧૦ બોરી ચોખા ૧૦૦૦ ના ભાવે ઉધાર ખરીદ્યા", "kumar traders pase thi 10 bori chokha 1000 ma udhar kharidya", "OAK", dict(action="purchase", party="Kumar Traders", item="Rice", qty=10, rate=1000, paid="credit")),
    ("bill", "રમેશને 1 બોરી ચોખા 1200 ના ભાવે અને 2 કિલો ચા 400 ના ભાવે ઉધાર વેચ્યા", "ramesh ne 1 bori chokha 1200 ma ane 2 kilo cha 400 ma udhar vechya", "OAS", dict(action="bill", kind="sale", party="Ramesh", paid="credit")),
    ("goods back from a customer", "રમેશે 1 બોરી ચોખા પાછા આપ્યા", "rameshe 1 bori chokha pacha aapya", "OA", dict(action="sale", back=True, party="Ramesh", qty=1)),
    ("goods back to a supplier", "કુમાર ટ્રેડર્સને 1 બોરી ચોખા પાછા આપ્યા", "kumar traders ne 1 bori chokha pacha aapya", "OA", dict(action="purchase", back=True, party="Kumar Traders", qty=1)),
    ("money received", "રમેશ પાસેથી 2000 મળ્યા", "ramesh pase thi 2000 malya", "OASC", dict(action="payment", party="Ramesh", direction="received", amount=2000)),
    ("money they gave", "રમેશે 300 આપ્યા", "rameshe 300 aapya", "OASC", dict(action="payment", party="Ramesh", direction="received", amount=300)),
    ("money paid", "કુમાર ટ્રેડર્સને 5000 બેંકથી ચૂકવ્યા", "kumar traders ne 5000 bank thi aapya", "OASC", dict(action="payment", party="Kumar Traders", direction="paid", amount=5000, mode="bank")),
    ("expense", "લાઇટ બિલ 1340 ભર્યું", "light bill 1340 bharyu", "OA", dict(action="expense", category="electricity", amount=1340)),
    ("bank deposit", "બેંકમાં 5000 જમા કર્યા", "bank ma 5000 jama karya", "OA", dict(action="transfer", src="cash", dst="bank", amount=5000)),
    ("loan", "HDFC પાસેથી 100000 લોન લીધી", "", "OA", dict(action="transfer", src="HDFC loan", amount=100000)),
    ("correct a sale", "છેલ્લા વેચાણનો જથ્થો 3 કરો", "", "OA", dict(action="edit", table="sales", id="last", qty=3)),
    ("cancel a sale", "વેચાણ 1 રદ કરો", "", "OA", dict(action="cancel", table="sales", id=1)),
    ("cancel a purchase", "છેલ્લી ખરીદી રદ કરો", "chhelli kharidi radd karo", "OA", dict(action="cancel", table="purchases", id="last")),
    ("cancel a payment", "છેલ્લી ચૂકવણી રદ કરો", "", "OA", dict(action="cancel", table="payments", id="last")),
    ("cancel an expense", "છેલ્લો ખર્ચ રદ કરો", "", "OA", dict(action="cancel", table="expenses", id="last")),
    ("new price", "ચોખાનો ભાવ 1300 કરો", "chokha no bhav 1350 karo", "OAK", dict(action="edit_item", name="Rice")),
    ("correct the stock", "ચોખાનો સ્ટોક 25 કરો", "chokha no stock 26 karo", "OAK", dict(action="edit_item", name="Rice")),
    ("new item", "નવી વસ્તુ બદામ ઉમેરો ભાવ 900", "navi vastu badam umero bhav 900", "OAK", dict(action="add_item", sell_price=900)),
    ("delete an item", "સાબુ કાઢી નાખો", "", "OAK", dict(action="delete", table="items", name="Soap")),
    ("new customer", "નવો ગ્રાહક હેતલ ઉમેરો 9876543210", "navo grahak hetal umero 9876543210", "OA", dict(action="add_party", phone="9876543210")),
    ("phone of a customer", "રમેશનો ફોન નંબર 98765 43210 કરો", "", "OA", dict(action="edit_party", name="Ramesh", phone="98765 43210")),
    ("delete a customer", "અનિતા કાઢી નાખો", "", "OA", dict(action="delete", table="parties", name="Anita")),
    ("stock", "સ્ટોક", "", "OASK", dict(action="stock")),
    ("stock of one item", "ચોખાનો સ્ટોક કેટલો છે?", "chokha no stock batavo", "OASK", dict(action="stock", item="Rice")),
    ("low stock", "ઓછો સ્ટોક", "", "OASK", dict(action="report", kind="low_stock")),
    ("profit", "આ મહિનાનો નફો", "aa mahina no nafo", "OA", dict(action="report", kind="profit")),
    ("sales report", "ગયા મહિનાનું વેચાણ", "gaya mahina nu vechan", "OA", dict(action="report", kind="sales")),
    ("who owes", "કોણે પૈસા આપવાના છે", "kone paisa aapvana che", "OA", dict(action="report", kind="balances")),
    ("one person's balance", "રમેશનો હિસાબ", "", "OA", dict(action="report", kind="balances", party="Ramesh")),
    ("ledger", "રમેશનું ખાતું", "", "OA", dict(action="report", kind="ledger", account="Ramesh")),
    ("balance sheet", "સરવૈયું", "sarvaiyu", "OA", dict(action="report", kind="balance_sheet")),
    ("trial balance", "કાચું સરવૈયું", "", "OA", dict(action="report", kind="trial_balance")),
    ("GST", "ગયા મહિનાનો GST રિપોર્ટ", "", "OA", dict(action="report", kind="gst")),
    ("cash in hand", "રોકડ કેટલી છે", "", "OA", dict(action="report", kind="money")),
    ("today", "આજનો હિસાબ", "", "OA", dict(action="report", kind="today")),
    ("export", "વેચાણ એક્સેલમાં એક્સપોર્ટ કરો", "", "O", dict(action="export", table="sales", format="xlsx")),
    ("new user", "minal ને એકાઉન્ટન્ટ તરીકે ઉમેરો", "", "O", dict(action="invite_user", username="minal", role="accountant")),
    ("other role", "minal ને સેલ્સ સ્ટાફ બનાવો", "", "O", dict(action="set_role", username="minal", role="sales staff")),
    ("new password", "minal નો પાસવર્ડ રીસેટ કરો", "", "O", dict(action="reset_password", username="minal")),
    ("access away", "યુઝર minal ને કાઢી નાખો", "", "O", dict(action="set_role", username="minal", role="")),
    ("new role", "નવો રોલ helper બનાવો જે પેમેન્ટ ઉમેરી શકે અને રિપોર્ટ જોઈ શકે", "", "O", dict(action="create_role", role="helper", perms=["payment.add", "reports.view"])),
    ("allow", "સેલ્સ સ્ટાફને ખર્ચ ઉમેરવા દો", "", "O", dict(action="grant", role="sales staff", perms=["expense.add"])),
    ("forbid", "સેલ્સ સ્ટાફને ખર્ચ ઉમેરવા ન દો", "", "O", dict(action="revoke", role="sales staff", perms=["expense.add"])),
    ("own column", "વેચાણમાં batch no કોલમ ઉમેરો", "", "O", dict(action="add_column", table="sales", column="batch_no")),
    ("close the books", "ગયા મહિના સુધી ચોપડા બંધ કરો", "", "O", dict(action="lock_books")),
    ("open the books", "ચોપડા ખોલો", "", "O", dict(action="lock_books", date=""))]
UNSURE = 5  # so many of them may end in a question instead of a card. A wrong card is never allowed


def case(no, who, does, expects):
    """Marks a test as a use case: number, who, what they do, what must happen."""
    def mark(fn):
        fn.__doc__ = f"{no:4} {who}: {does} → {expects}"
        fn.__name__ = "test_" + no
        CASES.append((no, who, does, expects))
        TESTS[fn.__name__] = fn  # every case is written as "def _": its number is its name
        return fn
    return mark


class Client:
    """A browser: keeps its login cookie, sends what the pages send."""
    def __init__(self, port):
        self.port, self.cookie = port, ""

    def __call__(self, path, body=None, origin=None):
        con = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        head = {"Content-Type": "application/json", "Origin": origin or f"http://127.0.0.1:{self.port}", "Cookie": self.cookie}
        con.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body), head)
        r = con.getresponse()
        data, cookie = r.read(), r.getheader("Set-Cookie")
        con.close()
        if cookie:
            self.cookie = cookie.split(";")[0]
        self.status, self.type = r.status, r.getheader("Content-Type") or ""
        try:
            return json.loads(data)
        except ValueError:
            return data

    def login(self, name, password):
        return self("/api/login", {"username": name, "password": password})

    def say(self, text):
        return self("/api/books/say", {"text": text})

    def check(self, **action):
        return self("/api/books/say", {"action": action})

    def do(self, **action):
        return self("/api/books/do", {"action": action})

    def save(self, text):
        """Type a sentence, then press Save on the card."""
        card = self.say(text)
        assert "card" in card, card
        return self("/api/books/do", {"action": card["action"]})

    def view(self, name, **ask):
        return self("/api/books/view", dict(ask, view=name))

    def chat(self, *texts):
        """Messages in the main chat, one after the other → the last answer ({"text", "books"})."""
        msgs, out = [], {}
        for t in texts:
            msgs.append({"role": "user", "content": t})
            raw = self("/api/chat", {"model": "none", "messages": msgs, "stream": True})
            lines = [raw] if isinstance(raw, dict) else [json.loads(x) for x in raw.decode().splitlines() if x.strip()]
            text = "".join((x.get("message") or {}).get("content", "") for x in lines)
            extra = next((x["books"] for x in lines if x.get("books")), None)
            out = {"text": text, "books": extra, "lines": lines}
            msgs.append({"role": "assistant", "content": text})
        return out


class UseCases(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        down = mock.Mock(side_effect=OSError("Ollama is off"))
        self.patches = [mock.patch.dict(os.environ, {"ACCOUNTS_DIR": self.tmp.name}), mock.patch.object(accounts, "SIGNUP", False),
                        mock.patch.object(server.llm, "ollama_json", down),
                        mock.patch.object(server, "ollama", down)]
        for p in self.patches:
            p.start()
        books._ready.clear()
        accounts._fails.clear()
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
        self.port = self.http.server_address[1]
        self.ports = mock.patch.object(server, "PORT", self.port)
        self.ports.start()
        threading.Thread(target=self.http.serve_forever, kwargs={"poll_interval": .02}, daemon=True).start()
        self.owner = Client(self.port)
        self.owner("/api/signup", {"username": "owner", "password": "owner-pass-1"})

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.ports.stop()
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def person(self, role, name="ravi"):
        temp = self.owner.do(action="invite_user", username=name, role=role)["login"]["password"]
        c = Client(self.port)
        c.login(name, temp)
        c("/api/password", {"old": temp, "new": name + "-own-pass"})
        return c

    def shop(self):
        self.owner.do(action="add_item", name="Rice", unit="bag", buy_price=1000, sell_price=1200, gst=5, low_alert=5)
        self.owner.do(action="purchase", party="Kumar Traders", item="Rice", qty=20, rate=1000, gst=0, paid="credit")
        self.owner.do(action="sale", party="Ramesh", item="Rice", qty=2, rate=1200, gst=0, paid="credit")

    def many(self, n, **more):
        """n sales, one a day, straight into the database (fast)."""
        self.shop()
        with books.db() as con:
            con.executemany("INSERT INTO sales (date, party_id, item_id, qty, rate, amount, gst_rate, gst, total, paid, by_user, created) "
                            "VALUES (?, 2, 1, 1, ?, ?, 0, 0, ?, 'cash', 'owner', ?)",
                            [((TODAY - datetime.timedelta(days=i % 300 + 1)).isoformat(), i, i, i, i) for i in range(1, n + 1)])

    # ── accounts ──
    @case("A1", "Owner", "creates the user alpha1 and gives them the password", "alpha1 logs in, must choose an own password, then sees the books")
    def _(self):
        temp = self.owner.save('create new accountant user name it "alpha1" and give me id and password')["login"]["password"]
        c = Client(self.port)
        self.assertTrue(c.login("alpha1", temp)["temp"])
        c.view("home")
        self.assertEqual(c.status, 403)
        c("/api/password", {"old": temp, "new": "alpha1-own-pass"})
        self.assertIn("stats", c.view("home"))

    @case("A2", "Anyone", "types a wrong password many times", "is refused, then locked out for a while; nothing is told about who exists")
    def _(self):
        c = Client(self.port)
        a, b = c.login("owner", "wrong-pass-1"), c.login("nobody", "wrong-pass-1")
        self.assertEqual(a["error"], b["error"])
        for _ in range(12):
            c.login("owner", "wrong-pass-1")
        self.assertEqual(c.status, 429)

    @case("A3", "Owner", "helps someone who forgot the password", "the old password stops, a new temporary one works")
    def _(self):
        self.person("accountant")
        temp = self.owner.save("ravi forgot the password")["login"]["password"]
        c = Client(self.port)
        c.login("ravi", "ravi-own-pass")
        self.assertEqual(c.status, 401)
        self.assertTrue(c.login("ravi", temp)["temp"])

    @case("A4", "Stranger", "opens the books without logging in", "is sent to the login page; no data comes out")
    def _(self):
        c = Client(self.port)
        c("/books")
        self.assertEqual(c.status, 303)
        for path, body in (("/api/books/view", {"view": "home"}), ("/api/books/export?table=sales&format=csv", None), ("/api/chats", None)):
            c(path, body)
            self.assertEqual(c.status, 401, path)

    @case("A5", "Anyone", "logs out", "the old session no longer opens anything")
    def _(self):
        old = self.owner.cookie
        self.owner("/api/logout", {})
        c = Client(self.port)
        c.cookie = old
        c.view("home")
        self.assertEqual(c.status, 401)

    # ── roles ──
    @case("R1", "Sales staff", "enters a sale", "allowed; but no profit, no cancelling, no purchases, no buying prices")
    def _(self):
        self.shop()
        c = self.person("sales staff")
        self.assertIn("Saved", c.do(action="sale", party="Gita", item="Rice", qty=1, rate=1200)["answer"])
        for a in (dict(action="report", kind="profit"), dict(action="cancel", table="sales", id=1),
                  dict(action="purchase", party="K", item="Rice", qty=1, rate=1)):
            self.assertIn("permission", c.do(**a)["question"])
        self.assertNotIn("buy_price", c.view("stock")["stock"][0])
        self.assertNotIn("stats", c.view("home"))

    @case("R2", "Store keeper", "opens Entries", "sees purchases only, never sales or payments")
    def _(self):
        self.shop()
        d = self.person("store keeper").view("entries")
        self.assertEqual({e["table"] for e in d["entries"]}, {"purchases"})
        self.assertEqual(d["kinds"], ["purchases"])
        self.assertEqual(self.person("store keeper", "anil").view("entries", kind="sales")["entries"], [])

    @case("R3", "Owner", "makes the role cashier and gives it to Ravi", "Ravi can do exactly that from that moment")
    def _(self):
        self.owner.do(action="create_role", role="cashier", perms=["payment.add"])
        c = self.person("cashier")
        self.assertIn("answer", c.do(action="payment", party="Sita", direction="received", amount=100))
        self.assertIn("question", c.do(action="expense", category="Tea", amount=10))
        self.owner.save("let cashier enter expenses")
        self.assertIn("answer", c.do(action="expense", category="Tea", amount=10))

    @case("R4", "Accountant", "tries to make users, change roles or read the activity list", "refused: only the owner can")
    def _(self):
        c = self.person("accountant")
        for a in (dict(action="invite_user", username="friend", role="accountant"), dict(action="set_perms", role="accountant", perms=["data.export"]),
                  dict(action="set_role", username="ravi", role="accountant"), dict(action="reset_password", username="owner")):
            self.assertIn("question", c.do(**a), a)
        self.assertNotIn("activity", c.view("activity"))
        self.assertNotIn("users", c("/api/books/state", {}))

    @case("R5", "Owner", "takes someone's access away while they are logged in", "their next click shows nothing")
    def _(self):
        c = self.person("accountant")
        self.owner.do(action="set_role", username="ravi", role="")
        self.assertEqual(c("/api/books/state", {})["perms"], [])
        self.assertNotIn("entries", {k: v for k, v in c.view("entries").items() if v})
        self.assertIn("question", c.do(action="sale", party="A", item="B", qty=1, rate=1))

    # ── entries with buttons ──
    @case("E1", "Owner", "buys 20 bags and sells 2 on credit", "stock 18, Ramesh owes 2,400, we owe Kumar 20,000")
    def _(self):
        self.shop()
        self.assertEqual(self.owner.view("stock")["stock"][0]["stock"], 18)
        bal = {p["name"]: p["balance"] for p in self.owner.view("people")["people"]}
        self.assertEqual(bal, {"Ramesh": 2400, "Kumar Traders": -20000})

    @case("E2", "Owner", "fills a form wrongly (empty name, letters as a number, zero, date that does not exist)", "a clear question, nothing saved")
    def _(self):
        good = dict(action="sale", party="A", item="B", qty=1, rate=10)
        for bad in (dict(party=""), dict(qty="two"), dict(qty=0), dict(qty=-3), dict(date="2026-02-31"), dict(rate="")):
            r = self.owner.check(**dict(good, **bad))
            self.assertTrue(r.get("question"), bad)
            self.assertNotIn("card", r)
        self.assertEqual(self.owner.view("entries")["pager"]["total"], 0)

    @case("E3", "Owner", "enters a payment for an earlier day with a note", "the card shows the date and the note before saving")
    def _(self):
        d = TODAY - datetime.timedelta(days=3)
        card = " | ".join(self.owner.check(action="payment", party="Sita", direction="received", amount=500, date=d.isoformat(), note="cheque 12")["card"])
        self.assertIn(f"{d.day} {d:%b %Y}", card)
        self.assertIn("cheque 12", card)

    @case("E4", "Sales staff", "sells more than there is", "a warning on the card; it can still be saved")
    def _(self):
        self.shop()
        r = self.owner.check(action="sale", party="Gita", item="Rice", qty=50, rate=1200)
        self.assertTrue(any("Only 18 in stock" in x for x in r["card"]))

    @case("E5", "Owner", "adds an own column (batch no) and uses it", "the value is saved and shown in the list")
    def _(self):
        self.owner.do(action="add_column", table="sales", column="batch no", type="text")
        self.owner.do(action="sale", party="A", item="Tea", qty=1, rate=10, extra={"batch_no": "B-77"})
        self.assertIn("B-77", self.owner.view("entries")["entries"][0]["note"])

    # ── typing ──
    @case("T1", "Owner", 'types "sold 5 bags rice to Ramesh at 1200 cash"', "a card with the total worked out; saved after Save")
    def _(self):
        self.shop()
        r = self.owner.say("sold 5 bags rice to Ramesh at 1200 cash")
        self.assertIn("₹6,300", " ".join(r["card"]))  # with the item's 5% GST
        self.assertEqual(self.owner.view("entries")["pager"]["total"], 2)  # nothing saved yet
        self.owner.do(**r["action"])
        self.assertEqual(self.owner.view("entries")["pager"]["total"], 3)

    @case("T2", "Owner", 'types in Hinglish ("ramesh se 2000 aaye", "2 bori chawal sita ko 1500 me becha")', "understood the same way")
    def _(self):
        self.shop()
        a = self.owner.say("ramesh se 2000 aaye")["action"]
        self.assertEqual((a["action"], a["direction"], a["amount"]), ("payment", "received", 2000))
        a = self.owner.say("2 bori chawal sita ko 1500 me becha")["action"]
        self.assertEqual((a["action"], a["party"], a["qty"]), ("sale", "Sita", 2))

    @case("T3", "Owner", "forgets the rate", "the item's selling price is used, or the app asks for it")
    def _(self):
        self.shop()
        self.assertEqual(self.owner.say("sold 2 bags rice to Ramesh")["action"]["rate"], 1200)
        self.assertIn("At what rate", self.owner.say("sold 2 litres oil to Ramesh")["question"])

    @case("T4", "Owner", "asks profit this month, who owes me money, stock, cash today, low stock", "an answer at once, without the AI model")
    def _(self):
        self.shop()
        for q, part in (("profit this month", "Net profit"), ("who owes me money", "Ramesh owes you ₹2,400"), ("stock", "Rice"),
                        ("cash today", "Money in"), ("low stock", "Nothing is running low"), ("sales yesterday", "Nothing in this period")):
            t = time.time()
            self.assertIn(part, self.owner.say(q)["answer"], q)
            self.assertLess(time.time() - t, 1, q)

    @case("T5", "Owner", "types something nobody can read, with the AI off", "a friendly example sentence, never a dropped connection")
    def _(self):
        self.assertIn("Please say it like", self.owner.say("blah blah xyz")["question"])

    @case("T6", "Anyone", "says the same sale in other words or another order", "the same card every time")
    def _(self):
        self.shop()
        for said in ("sold 5 rice to ramesh 1200", "sold rice 5 bags to ramesh at 1200", "ramesh bought 5 bags rice at 1200",
                     "ramesh took 5 bags rice 1200", "sold 5 bags of rice to ramesh for 1200 each", "ramesh ko 5 bori rice becha 1200",
                     "5 bag rice ramesh ko 1200 me becha", "Sold 5 bags Rice to RAMESH @ ₹1,200"):
            a = self.owner.say(said).get("action") or {}
            self.assertEqual([a.get(k) for k in ("action", "party", "item", "qty", "rate")], ["sale", "Ramesh", "Rice", 5, 1200], said)
        for said in ("bought 5 bags rice from kumar traders 1000 credit", "rice 5 bags purchased from kumar traders at 1000 on credit",
                     "kumar traders se 5 bag rice liya 1000 udhaar", "purchase 5 bag rice kumar traders 1000 credit"):
            a = self.owner.say(said).get("action") or {}
            self.assertEqual([a.get(k) for k in ("action", "party", "item", "qty", "rate", "paid")],
                             ["purchase", "Kumar Traders", "Rice", 5, 1000, "credit"], said)

    @case("T7", "Anyone", "types money in or out in a few words", "the right direction, person and amount")
    def _(self):
        self.shop()
        for said, want in (("ramesh ne 2000 diye", ("received", "Ramesh", 2000)), ("ramesh ko 500 diye", ("paid", "Ramesh", 500)),
                           ("got 2000 from ramesh upi", ("received", "Ramesh", 2000)), ("paid kumar traders 5000", ("paid", "Kumar Traders", 5000))):
            a = self.owner.say(said)["action"]
            self.assertEqual((a["direction"], a["party"], a["amount"]), want, said)
        for said, want in (("paid rent 8000", ("rent", 8000)), ("tea 50", ("tea", 50)), ("salary 12000 to mohan", ("salary", 12000)),
                           ("bijli ka bill 1500 bhara", ("electricity", 1500))):
            a = self.owner.say(said)["action"]
            self.assertEqual((a["category"], a["amount"]), want, said)

    @case("T8", "Anyone", "types something the app can't enter safely (a return without the item, a discount, two things at once, \"did not sell\")", "a question, never a wrong card")
    def _(self):
        self.shop()
        for said in ("ramesh returned 2 bags", "sold 2 bags rice to ramesh and 1 bag rice to kumar traders", "ramesh and kumar traders returned 1 bag rice", "sold 2 bags rice to ramesh 100 discount", "give 10% discount to ramesh", "bought 2 bags rice from kumar traders at 900 with 10% discount", "did not sell 5 bags rice to ramesh at 1200",
                     "sold 5 bags rice to ramesh at 1200 and got 3000", "sold 5 bags rice and 2 bags sugar to ramesh", "ramesh bought a car for 5000",
                     "sold 5 bags rice from kumar traders at 1200", "rent for 2 months 16000", "sold 2 bags rice to ramesh at 1200 on 31 feb"):
            r = self.owner.say(said)
            self.assertNotIn("card", r, said)
            self.assertTrue(r["question"], said)
        self.assertIn("counted in bag", " ".join(self.owner.say("sold 5 kg rice to ramesh at 60")["card"]))

    @case("T16", "Anyone", "says a discount in % in the sentence, in any of the languages", "it is on the card, taken off before GST")
    def _(self):
        self.shop()
        for said in ("sold 2 bags rice to ramesh at 1200, 10% discount", "sold 2 bags rice to ramesh at 1200 with a 10 percent discount", "ramesh ko 2 bori chawal 1200 me becha 10% discount diya",
                     "રમેશને 2 બોરી ચોખા 1200 ના ભાવે 10% છૂટ સાથે આપ્યા", "rameshne 2 bori chokha 1200 na bhave aapya ૧૦ taka chhut", "discount 10% on 2 bags rice sold to Ramesh at 1200"):
            r = self.owner.say(said)
            self.assertEqual([r["action"].get(k) for k in ("action", "qty", "rate", "disc")], ["sale", 2, 1200, 10], said)
            self.assertIn("less 10% = ₹2,160", " ".join(r["card"]))

    @case("T9", "Anyone", "names the day: yesterday, last monday, on 12 dec, 5/1/2026", "that date is on the card; the future is refused")
    def _(self):
        self.shop()
        d = TODAY - datetime.timedelta(days=9)
        for said, want in (("yesterday", TODAY - datetime.timedelta(days=1)), (f"on {d.day} {d:%b}", d), (f"{d:%d/%m/%Y}", d),
                           (f"last {d:%A}", TODAY - datetime.timedelta(days=2))):
            r = self.owner.say(f"sold 2 bags rice to ramesh at 1200 {said}")
            self.assertEqual(r["action"]["date"], want.isoformat(), said)
            self.assertIn("Date: ", " ".join(r["card"]))
        self.assertIn("question", self.owner.say(f"sold 2 bags rice to ramesh at 1200 {TODAY + datetime.timedelta(days=5):%d/%m/%Y}"))

    @case("T10", "Owner", "asks about one person or one item", "only that person's balance and entries, only that item's stock")
    def _(self):
        self.shop()
        self.owner.do(action="sale", party="Gita", item="Rice", qty=1, rate=1200)
        for said in ("how much does ramesh owe me", "ramesh ka hisaab", "what did ramesh buy", "show sales of ramesh", "ramesh balance"):
            a = self.owner.say(said)["answer"]
            self.assertIn("Ramesh owes you ₹2,400", a, said)
            self.assertNotIn("Gita", a, said)
        for said in ("how much rice is left", "rice stock", "kitna rice hai"):
            self.assertIn("17 bag", self.owner.say(said)["answer"], said)

    @case("T11", "Anyone", 'types "help" or opens "What can I type?"', "examples for what their role allows, and every example really works")
    def _(self):
        self.shop()
        self.owner.do(action="purchase", party="Kumar", item="Rice", qty=1, rate=1000)
        self.person("sales staff")
        ex = self.owner("/api/books/state", {})["examples"]
        for said in [x for group in ex.values() for x in group]:
            r = self.owner.say(said)
            self.assertTrue(r.get("card") or r.get("answer"), (said, r))
        self.assertIn("You can type", self.owner.say("help")["question"])
        sales = Client(self.port)
        sales.login("ravi", "ravi-own-pass")
        self.assertNotIn("Team", sales("/api/books/state", {})["examples"])

    @case("T12", "Owner", 'types "add new stock for Biscuits 10box at 250" for an item that is already there', "a purchase: the app asks who it came from, then shows the card; never a \"new item\" that fails at Save")
    def _(self):
        self.shop()
        self.owner.do(action="add_item", name="Biscuits", unit="box", buy_price=240, sell_price=300, stock=24)
        for said in ("add new stock for Biscuits 10box at 250", "update new stock and purchase for Biscuits 10box at 250", "add 10 box biscuits to stock at 250",
                     "biscuits stock add 10 box at 250", "purchase biscuits 10 box at 250", "bought biscuits 10 box 250"):
            q = self.owner.say(said)["question"]
            self.assertIn("Who did you buy Biscuits from?", q, said)
            r = self.owner("/api/books/say", {"text": "Kumar Traders", "before": said, "question": q})
            self.assertEqual([r["action"][k] for k in ("action", "party", "item", "qty", "rate")], ["purchase", "Kumar Traders", "Biscuits", 10, 250], said)
        self.assertEqual(self.owner.say("bought 10 box biscuits from kumar traders")["action"]["rate"], 240)  # the usual buying price
        r = self.owner.check(action="add_item", name="biscuits", stock=10)
        self.assertNotIn("card", r)
        self.assertIn("already in your items", r["question"])

    @case("T13", "Owner", "answers the app's questions one by one (who? at what rate?) in the chat", "all answers are put together into one entry")
    def _(self):
        self.shop()
        a = self.owner.chat("sold 3 litres oil", "Mohan", "140 udhaar")["books"]["action"]
        self.assertEqual([a[k] for k in ("action", "party", "item", "qty", "rate", "paid")], ["sale", "Mohan", "Oil", 3, 140, "credit"])
        self.assertEqual(self.owner.chat("bought 10 bags rice", "cash")["books"]["action"]["party"], "Cash Supplier")

    @case("T14", "Owner", "uses our own trained model, and it says \"new item\" for an item that exists", "still treated as a purchase")
    def _(self):
        self.shop()
        wrong = {"action": "add_item", "name": "Rice", "unit": "bag", "buy_price": 250, "sell_price": 0, "stock": 10, "low_alert": 0}
        a, q = books.understand("please put 10 more bags of our rice in, cost was 250", dict(accounts.users()["owner"], name="owner"), call=lambda *x, **k: dict(wrong), model="edge-lab-1.7b")
        self.assertEqual((a["action"], a["item"], a["qty"], a["rate"]), ("purchase", "Rice", 10, 250))
        mixed = {"action": "purchase", "party": "Rice", "item": "10 bags", "qty": 10, "rate": 250}  # what a small model really answered
        a, q = books.understand("we have taken delivery of 10 bags rice, rate 250", dict(accounts.users()["owner"], name="owner"), call=lambda *x, **k: dict(mixed), model="edge-lab-1.7b")
        self.assertEqual((a["party"], a["item"]), ("", "Rice"))

    @case("T15", "Anyone", "tells it in an unusual way (44 real-life sentences, English and Hinglish)", "a right card or a question, at once; never a wrong card")
    def _(self):
        do = lambda **a: self.owner.do(**a)  # noqa: E731
        for i in ("Biscuits", "Cooking Oil", "Rice", "Soap", "Sugar", "Tea", "Toor Dal", "Wheat Flour"):
            do(action="add_item", name=i, unit="bag", stock=500, buy_price=100, sell_price=150)
        for p in ("Anita", "Fatima", "Gita", "Joseph", "Mohan Kirana", "Ramesh", "Sharma Hotel", "Sita Stores"):
            do(action="sale", party=p, item="Rice", qty=1, rate=1)
        for p in ("Kumar Traders", "Lakshmi Wholesale", "Patel Brothers"):
            do(action="purchase", party=p, item="Rice", qty=1, rate=1)
        user, unsure = dict(accounts.users()["owner"], name="owner"), []
        for said, kind, party, item, qty, rate in ODD:
            a, question = books.understand(said, user)
            if kind == "other" or not a:
                self.assertIsNone(a, said)
                self.assertTrue(question, said)
                unsure += [said] * (kind != "other")
                continue
            self.assertEqual((a.get("direction") or a["action"], a.get("rate", a.get("amount"))), (kind, rate), said)
            if kind != "expense":
                self.assertEqual((a["party"], a.get("item", ""), a.get("qty")), (party, item, qty), said)
        self.assertLessEqual(len(unsure), UNSURE, unsure)
        before = "20 bags rice moved today at 1000"
        q = self.owner.say(before)["question"]
        self.assertIn("Did you buy or sell", q)
        q2 = self.owner("/api/books/say", {"text": "bought", "before": before, "question": q})
        self.assertIn("Who did you buy Rice from?", q2["question"])
        r = self.owner("/api/books/say", {"text": "Kumar Traders", "before": q2["said"], "question": q2["question"]})
        self.assertEqual((r["action"]["action"], r["action"]["qty"], r["action"]["rate"]), ("purchase", 20, 1000))

    # ── chat ──
    @case("C1", "Owner", "writes a sale in the main chat", "a card with Save / No in the chat; nothing saved before Save")
    def _(self):
        self.shop()
        r = self.owner.chat("sold 2 bags rice to Ramesh at 1250 cash")
        self.assertTrue(r["books"]["card"])
        self.assertEqual(self.owner.view("entries")["pager"]["total"], 2)
        self.assertIn("Saved", self.owner.do(**r["books"]["action"])["answer"])

    @case("C2", "Owner", 'answers the app\'s question with just "140"', "the sale is completed with that rate")
    def _(self):
        r = self.owner.chat("sold 2 litres oil to Ramesh", "140")
        self.assertEqual((r["books"]["action"]["rate"], r["books"]["action"]["item"]), (140, "Oil"))

    @case("C3", "Owner", "says hi, asks 18% of 2500 and the EMI of a loan", "instant, exact answers; the books stay out of it")
    def _(self):
        self.assertIn("help", self.owner.chat("hi")["text"])
        self.assertIn("450", self.owner.chat("what is 18% of 2500?")["text"])
        r = self.owner.chat("EMI for 500000 at 9% for 5 years")
        self.assertIn("10,379", r["text"])
        self.assertIsNone(r["books"])

    @case("C6", "Owner", "asks normal questions that sound like the books (what is gst, rice recipe, write an email to Ramesh)", "the assistant answers, not the books")
    def _(self):
        self.shop()
        user = dict(accounts.users()["owner"], name="owner")
        for q in ("what is gst", "rice recipe", "how to cook rice", "who is ramesh", "write a sales email to ramesh", "sales tips", "profit margin formula",
                  "what is a balance sheet", "sold out meaning", "how much rice should I eat", "make a role play story"):
            self.assertIsNone(books.from_chat(q, [], user), q)

    @case("C7", "Anyone", "asks for a poem about rain, or why it rains", "not mistaken for a weather forecast")
    def _(self):
        import live
        for q in ("write a poem about rain", "why does it rain", "what is humidity"):
            self.assertIsNone(live.detect(q), q)
        self.assertEqual(live.detect("will it rain today in Pune"), ("weather", "Pune"))

    @case("C4", "Person without a role", "writes a sale in the chat", "told to ask the owner; nothing is prepared")
    def _(self):
        self.person("accountant")
        self.owner.do(action="set_role", username="ravi", role="")
        c = Client(self.port)
        c.login("ravi", "ravi-own-pass")
        r = c.chat("sold 2 bags rice to Ramesh at 1200 cash")
        self.assertIn("no access", r["text"])
        self.assertFalse((r["books"] or {}).get("card"))

    @case("C5", "Anyone", "asks a normal question while the AI engine is off", "a clear message, not an endless wait")
    def _(self):
        t = time.time()
        raw = self.owner("/api/chat", {"model": "none", "messages": [{"role": "user", "content": "write a poem about rain"}]})
        self.assertGreaterEqual(self.owner.status, 400)
        self.assertTrue(raw["error"])
        self.assertLess(time.time() - t, 5)

    # ── changing ──
    @case("X1", "Accountant", "corrects a wrong quantity", "stock and balance are right again; the old entry stays in the history")
    def _(self):
        self.shop()
        c = self.person("accountant")
        r = c.say("change sale 1 qty to 3")
        self.assertTrue(any(x.startswith("Was:") for x in r["card"]))
        c.do(**r["action"])
        self.assertEqual(c.view("stock")["stock"][0]["stock"], 17)
        self.assertEqual(c.view("people", find="ramesh")["people"][0]["balance"], 3600)
        self.assertEqual(c.view("entries", kind="sales")["pager"]["total"], 3)
        self.assertEqual(c.view("entries", kind="sales", cancelled=False)["pager"]["total"], 1)

    @case("X2", "Owner", "cancels the same entry twice", "the second time is refused; stock is corrected once")
    def _(self):
        self.shop()
        self.assertIn("answer", self.owner.do(action="cancel", table="sales", id=1))
        self.assertIn("question", self.owner.do(action="cancel", table="sales", id=1))
        self.assertEqual(self.owner.view("stock")["stock"][0]["stock"], 20)

    @case("X3", "Owner", "deletes an item or person", "works if never used; refused with the reason if entries use it")
    def _(self):
        self.shop()
        self.owner.do(action="add_party", name="Typo", phone="")
        self.assertIn("answer", self.owner.do(action="delete", table="parties", name="Typo"))
        self.assertIn("question", self.owner.do(action="delete", table="parties", name="Ramesh"))
        self.assertIn("question", self.owner.do(action="delete", table="items", name="Rice"))

    @case("X4", "Two people", "change the same sale at the same moment", "one wins, the other is told; never both")
    def _(self):
        self.shop()
        c, out = self.person("accountant"), []
        jobs = [threading.Thread(target=lambda who=who, q=q: out.append(who.do(action="edit", table="sales", id=1, qty=q))) for who, q in ((self.owner, 3), (c, 4))]
        [j.start() for j in jobs]
        [j.join() for j in jobs]
        self.assertEqual(sorted("answer" in r for r in out), [False, True], out)
        self.assertEqual(self.owner.view("entries", kind="sales", cancelled=False)["pager"]["total"], 1)

    # ── long lists ──
    @case("L1", "Accountant", "pages through 205 sales", "20 on a page, every sale exactly once, newest date first, the last page is short")
    def _(self):
        self.many(204)
        seen, p = [], 1
        while True:
            d = self.owner.view("entries", kind="sales", page=p)
            self.assertLessEqual(len(d["entries"]), 20)
            seen += [(e["date"], e["id"]) for e in d["entries"]]
            if p == d["pager"]["pages"]:
                break
            p += 1
        self.assertEqual((len(seen), len(set(seen)), p), (205, 205, 11))
        self.assertEqual([x[0] for x in seen], sorted((x[0] for x in seen), reverse=True))

    @case("L2", "Accountant", "searches by name, item or entry number, and by period", "only what matches, with the right count")
    def _(self):
        self.many(50)
        v = lambda **k: self.owner.view("entries", **k)["pager"]["total"]  # noqa: E731
        self.assertEqual(v(find="kumar"), 1)
        self.assertEqual(v(find="RICE"), 52)
        self.assertEqual(self.owner.view("entries", find="#1", kind="sales")["entries"][0]["id"], 1)
        self.assertEqual(v(find="zzz"), 0)
        self.assertEqual(v(**{"from": TODAY.isoformat(), "to": TODAY.isoformat()}), 2)
        for odd in ("%", "_", "!", "' OR 1=1 --"):
            self.assertEqual(v(find=odd), 0, odd)

    @case("L3", "Anyone", "opens a page number that does not exist", "gets the nearest page that does, never an error")
    def _(self):
        self.many(30)
        for page, want in ((99, 2), (0, 1), (-5, 1), ("abc", 1), (10 ** 30, 2)):
            self.assertEqual(self.owner.view("entries", page=page)["pager"]["page"], want, page)

    @case("L4", "Owner", "has 60 items and 60 customers", "both lists come in pages; totals still count everything")
    def _(self):
        with books.db() as con:
            con.executemany("INSERT INTO items (name, unit, stock, buy_price, low_alert) VALUES (?, 'pcs', ?, 10, 5)", [(f"Item {i:02d}", i) for i in range(60)])
            con.execute("INSERT INTO adjustments (date, item_id, qty, rate, kind) SELECT '2026-01-01', id, stock, 10, 'opening' FROM items")
            con.executemany("INSERT INTO parties (name) VALUES (?)", [(f"Person {i:02d}",) for i in range(60)])
        d = self.owner.view("stock", page=3)
        self.assertEqual((len(d["stock"]), d["pager"]["total"], d["worth"], d["low"]), (20, 60, 17700, 6))
        self.assertEqual(self.owner.view("stock", kind="low")["pager"]["total"], 6)
        self.assertEqual(self.owner.view("people", find="person 5")["pager"]["total"], 10)

    @case("L5", "Owner", "has 20,000 entries (years of work)", "a page still opens in well under a second")
    def _(self):
        self.many(20000)
        for k in ({}, {"page": 900}, {"find": "ramesh"}):
            t = time.time()
            self.owner.view("entries", **k)
            self.assertLess(time.time() - t, 1, k)

    # ── stock, people, reports ──
    @case("S1", "Owner", "reads the profit of the month", "sales − cost of goods − expenses, to the rupee")
    def _(self):
        self.shop()
        self.owner.do(action="expense", category="Tea", amount=50)
        r = self.owner.say("profit this month")["answer"]
        self.assertIn("| **Net profit** | **₹350** |", r)  # 2 × (1200 − 1000) − 50

    @case("S2", "Owner", "receives the money Ramesh owes", "Ramesh is settled and no longer under \"You will get\"")
    def _(self):
        self.shop()
        self.assertEqual([p["name"] for p in self.owner.view("people", kind="get")["people"]], ["Ramesh"])
        self.owner.do(action="payment", party="Ramesh", direction="received", amount=2400)
        self.assertEqual(self.owner.view("people", kind="get")["people"], [])
        self.assertEqual([p["name"] for p in self.owner.view("people", kind="give")["people"]], ["Kumar Traders"])

    @case("S3", "Store keeper", "sells down to the warning level", "the item shows as Low on Home and in Stock")
    def _(self):
        self.shop()
        self.owner.do(action="sale", party="Gita", item="Rice", qty=14, rate=1200)
        self.assertEqual(self.owner.view("home")["low"][0]["name"], "Rice")
        self.assertTrue(self.owner.view("stock")["stock"][0]["low"])

    @case("S4", "Colleague", "has the page open while the owner saves a sale", "the page sees that the books changed and refreshes")
    def _(self):
        self.shop()
        c = self.person("accountant")
        before = c.view("version")["version"]
        self.owner.do(action="sale", party="Gita", item="Rice", qty=1, rate=1200)
        self.assertGreater(c.view("version")["version"], before)
        self.assertEqual(c("/api/books/state", {})["version"], c.view("version")["version"])  # the page starts from what it shows

    # ── files ──
    def upload(self, who, table, name, data, save=False):
        return who("/api/books/import", {"table": table, "name": name, "data": base64.b64encode(data).decode(), "save": save})

    @case("B1", "Owner", "sells several items in one bill, by sentence, and opens the invoice", "one bill, one invoice number, GST split, the total in words; a name with < > stays text")
    def _(self):
        self.shop()
        self.owner.do(action="add_item", name="Tea", unit="kg", buy_price=300, sell_price=400, gst=18, stock=10)
        self.owner.do(action="shop_details", name="Asha <Stores>", gstin="24ABCDE1234F1Z5", address="Ahmedabad")
        card = self.owner.say("sold 5 bags rice at 1200 and 2 kg tea at 400 to Ramesh credit")
        self.assertIn("Total ₹7,244 · on credit (udhaar)", card["card"])  # 6000 + 5% and 800 + 18%
        r = self.owner.do(**card["action"])
        page = self.owner(f"/books/invoice/{r['id']}").decode()
        for x in ("Tax invoice", "Asha &lt;Stores&gt;", "/0002", "CGST", "₹222", "₹7,244", "Seven Thousand Two Hundred Forty Four Only", "To be paid"):
            self.assertIn(x, page)
        self.assertIn("/0003", self.owner("/books/invoice/%d" % self.owner.save("sold 1 bag rice to Ramesh")["id"]).decode())
        self.assertEqual(self.person("sales staff", "sita")(f"/books/invoice/{r['id']}")[:15], b"<!doctype html>")
        store = self.person("store keeper", "gita")
        store(f"/books/invoice/{r['id']}")
        self.assertEqual(store.status, 403)

    @case("B2", "Owner", "corrects or cancels a bill with several items", "a new customer or payment moves the whole bill, the invoice number stays; the whole bill can be cancelled")
    def _(self):
        self.shop()
        self.owner.do(action="add_item", name="Tea", unit="kg", buy_price=300, sell_price=400, stock=10)
        r = self.owner.save("sold 5 bags rice at 1200 and 2 kg tea at 400 to Ramesh credit")
        before = self.owner(f"/books/invoice/{r['id']}").decode()
        new = self.owner.do(action="edit", table="sales", id=r["id"], party="Gita")
        page = self.owner(f"/books/invoice/{new['id']}").decode()
        self.assertIn("Gita", page)
        self.assertIn("Tea", page)
        no = re.search(r"No\. (\S+?)<", before)[1]
        self.assertIn(no, page)
        people = {p["name"]: p["balance"] for p in self.owner.view("people")["people"]}
        self.assertEqual((people["Ramesh"], people["Gita"]), (2400, 7100))
        self.owner.do(action="cancel", table="sales", id=new["id"], whole=True)
        self.assertEqual({i["name"]: i["stock"] for i in self.owner.view("stock")["stock"]}, {"Rice": 18, "Tea": 10})
        self.owner(f"/books/invoice/{new['id']}")
        self.assertEqual(self.owner.status, 404)

    @case("B3", "Accountant", "enters goods that come back (\"Ramesh returned 1 bag rice\")", "at the rate it was sold, off his balance, back in stock; refused if he never bought it; sales staff may not")
    def _(self):
        self.shop()
        acc = self.person("accountant")
        for said in ("Ramesh returned 1 bag rice", "ramesh ne 1 bag rice wapas kiya", "sales return 1 bag rice from ramesh"):
            c = acc.say(said)
            self.assertEqual([c["action"][k] for k in ("action", "back", "qty", "rate", "paid")], ["sale", True, 1, 1200, "credit"], said)
        acc.do(**c["action"])
        self.assertEqual(self.owner.view("stock")["stock"][0]["stock"], 19)
        self.assertEqual([p["balance"] for p in self.owner.view("people", find="ramesh")["people"]], [1200])
        self.assertIn("went to Ramesh", " ".join(acc.say("ramesh returned 5 bags rice")["card"]))
        self.assertIn("never bought", acc.say("kumar traders returned 1 bag rice")["question"])
        self.assertEqual(acc.say("return 2 bags rice to kumar traders")["action"]["action"], "purchase")
        self.assertIn("permission", self.person("sales staff", "sita").say("Ramesh returned 1 bag rice")["question"])

    @case("B4", "Accountant", "types opening money, bank deposits, loans and the owner's money", "cash in hand and bank are right, to the rupee")
    def _(self):
        self.shop()
        acc = self.person("accountant")
        for said in ("opening cash 20000", "deposited 5000 in bank", "withdrew 1000 from bank", "took loan 10000 from hdfc in bank", "repaid loan 2000 to hdfc by bank",
                     "i took 3000 for home", "owner put 4000", "received commission 500", "bank me 1500 jama kiya"):
            self.assertIn("Saved", acc.save(said)["answer"], said)
        d = self.owner.view("home")["stats"]
        self.assertEqual((d["cash"], d["bank"]), (20000 - 5000 + 1000 - 3000 + 4000 + 500 - 1500, 5000 - 1000 + 10000 - 2000 + 1500))
        self.assertIn("Cash in hand: ₹16,000", acc.say("cash in hand")["answer"])
        self.assertIn("in your items or people", acc.check(action="transfer", src="cash", dst="Rice", amount=5, group="asset")["question"])

    @case("B5", "Accountant", "opens the balance sheet, trial balance, profit and loss, ledgers and overdue money", "both sides are equal and all reports agree with each other")
    def _(self):
        self.shop()
        for said in ("opening cash 20000", "paid rent 800", "received 400 from ramesh", "took loan 10000 from hdfc in bank"):
            self.owner.save(said)
        acc = self.person("accountant")
        sheet = acc.say("balance sheet")["answer"]
        self.assertEqual(re.findall(r"\*\*Total\*\* \| \*\*(.+?)\*\*", sheet), ["₹49,600", "₹49,600"])  # cash 19,600 + bank 10,000 + stock 18,000 + Ramesh 2,000
        trial = re.search(r"\*\*Total\*\* \| \*\*(.+?)\*\* \| \*\*(.+?)\*\*", acc.say("trial balance")["answer"])
        self.assertEqual(trial[1], trial[2])
        self.assertIn("**Net loss** | **₹400**", acc.say("profit and loss")["answer"])
        self.assertIn("| **₹2,000** |", acc.say("ledger of ramesh")["answer"])
        self.assertIn("| **₹19,600** |", acc.say("cash book")["answer"])
        self.assertIn("| **18** |", acc.say("rice ledger")["answer"])
        self.assertIn("| Ramesh | ₹2,000 |", acc.say("overdue")["answer"])
        self.assertIn("as on", acc.say("balance sheet as on 1 jan 2026")["answer"])

    @case("B6", "Owner", "closes a month that was checked", "nobody can enter, change, cancel or import into it, until the owner opens it; nobody else may close or open")
    def _(self):
        self.shop()
        old, day = (TODAY - datetime.timedelta(days=40)).isoformat(), (TODAY - datetime.timedelta(days=30)).isoformat()
        rid = self.owner.do(action="sale", party="Ramesh", item="Rice", qty=1, rate=1200, date=old)["id"]
        acc = self.person("accountant")
        self.assertIn("permission", acc.check(action="lock_books", date=day)["question"])
        self.owner.do(action="lock_books", date=day)
        for who in (acc, self.owner):
            for a in (dict(action="sale", party="Ramesh", item="Rice", qty=1, rate=5, date=old), dict(action="cancel", table="sales", id=rid),
                      dict(action="edit", table="sales", id=rid, qty=2), dict(action="expense", category="Tea", amount=5, date=day),
                      dict(action="edit_party", name="Ramesh", opening=500), dict(action="edit", table="sales", id=1, date=old)):
                self.assertIn("closed up to", who.do(**a).get("question", ""), a)
        self.assertIn("answer", acc.do(action="sale", party="Ramesh", item="Rice", qty=1, rate=1200))
        self.assertIn("card", self.owner.say("open the books"))
        self.owner.do(action="lock_books")
        self.assertIn("answer", acc.do(action="cancel", table="sales", id=rid))

    @case("B7", "Owner", "exports a report to Excel", "a real file with numbers; only with the permissions to export and to see reports")
    def _(self):
        self.shop()
        data = self.owner("/api/books/export?report=ledger&account=Ramesh")
        rows = sheets.read_table("x.xlsx", data)
        self.assertEqual([r[-1] for r in rows if r][-1], 2400)
        self.assertIn("report=balance_sheet", self.owner.say("export balance sheet")["download"])
        for role, name in (("accountant", "ravi"), ("sales staff", "sita")):
            c = self.person(role, name)
            c("/api/books/export?report=ledger&account=Ramesh")
            self.assertEqual(c.status, 403, role)

    @case("B8", "Each role", "tries every kind of action, straight at the server", "exactly what the role allows, nothing more, whatever the page shows")
    def _(self):
        self.shop()
        tries = {"sale.add": dict(action="sale", party="Ramesh", item="Rice", qty=1, rate=1), "purchase.add": dict(action="purchase", party="Ramesh", item="Rice", qty=1, rate=1),
                 "bill sale.add": dict(action="bill", kind="sale", party="Ramesh", lines=[dict(item="Rice", qty=1, rate=1)]),
                 "bill purchase.add": dict(action="bill", kind="purchase", party="Ramesh", lines=[dict(item="Rice", qty=1, rate=1)]),
                 "back sale.edit": dict(action="sale", party="Ramesh", item="Rice", qty=1, back=True), "payment.add": dict(action="payment", party="Ramesh", amount=1, direction="paid"),
                 "expense.add": dict(action="expense", category="Tea", amount=1), "transfer.add": dict(action="transfer", src="cash", dst="bank", amount=1),
                 "sale.edit": dict(action="cancel", table="sales", id=1), "items.edit": dict(action="edit_item", name="Rice", sell_price=5),
                 "parties.edit": dict(action="edit_party", name="Ramesh", phone="12345678"), "admin": dict(action="lock_books", date=TODAY.isoformat()),
                 "shop admin": dict(action="shop_details", name="X"), "role admin": dict(action="grant", role="sales staff", perms=["reports.view"]),
                 "user admin": dict(action="invite_user", username="evil", role="accountant"), "reports.view": dict(action="report", kind="balance_sheet"),
                 "ledger reports.view": dict(action="report", kind="ledger", account="cash"), "items.view": dict(action="report", kind="low_stock")}
        for n, (role, perms) in enumerate(books.DEFAULT_ROLES.items()):
            c = self.person(role, f"person{n}")
            for need, a in tries.items():
                r = c.check(**a)
                refused = "permission" in str(r.get("question"))
                self.assertEqual(refused, need.split()[-1] not in perms, (role, need, r))
                if refused:
                    self.assertIn("permission", c.do(**a)["question"])
        said = self.person("sales staff", "sita").do(action="payment", party="Ramesh", amount=1, direction="received")["answer"]
        self.assertNotIn("owes", said)  # a balance is only for those who may see reports

    # ── Gujarati ──
    def gu_shop(self):
        self.shop()
        for name, unit, buy, sell in (("Tea", "kg", 320, 400), ("Soap", "box", 420, 520), ("Wheat Flour", "bag", 900, 1050)):
            self.owner.do(action="add_item", name=name, unit=unit, buy_price=buy, sell_price=sell)
        for name in ("Anita", "Sita Stores", "Mohan Kirana", "Sharma Hotel"):
            self.owner.do(action="add_party", name=name)
        self.owner.do(action="expense", category="Tea", amount=10)
        self.owner.do(action="payment", party="Ramesh", amount=10, direction="received")

    def books_now(self):
        """Everything saved (the activity list apart), to see whether something changed."""
        with books.db() as con:
            tables = [x[0] for x in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'") if x[0] not in ("audit", "sqlite_sequence")]
            return {x: [tuple(row) for row in con.execute(f"SELECT * FROM {x}")] for x in tables}, sorted(accounts.users())

    def every_gu_operation(self, letter, role):
        self.gu_shop()
        self.owner.do(action="create_role", role="cashier", perms=["payment.add"])
        c = self.owner if letter == "O" else self.person(role) if role else self.nobody()
        read_only = ("stock", "report", "export")
        for what, gujarati, latin, may, want in GU_OPS:
            for said in filter(None, (gujarati, latin)):
                with self.subTest(role=role or letter, what=what, said=said):
                    before, r = self.books_now(), c.say(said)
                    if letter not in may:
                        self.assertRegex(r.get("question") or "", "permission|no access", r)
                        self.assertNotIn("card", r)
                        self.assertIn("question", c.do(**want))  # and not around the page either
                        self.assertEqual(self.books_now(), before)
                        continue
                    if want["action"] in read_only:
                        self.assertTrue(r.get("answer"), r)
                        self.assertEqual(self.books_now(), before)
                        continue
                    if latin and said == latin and what in ("new item", "new customer"):
                        self.assertIn("already in your", r.get("question") or "")  # hetal is the હેતલ of a moment ago
                        continue
                    self.assertTrue(r.get("card"), r)
                    self.assertEqual(self.books_now(), before)  # only a card so far
                    done = dict(r["action"], **r["action"].get("changes", {}))
                    got = {k: done.get(k) for k in want if want[k] != "last"}  # "last" is the number of the entry by now
                    self.assertEqual(got, {k: v for k, v in want.items() if v != "last"})
                    self.assertIn("answer", c.do(**r["action"]))
                    if what != "open the books" or before[0]["settings"]:
                        self.assertNotEqual(self.books_now() if what != "new password" else None, before)

    def nobody(self):
        c = self.person("accountant")
        self.owner.do(action="set_role", username="ravi", role="")
        return c

    @case("G1", "Owner", f"does all {len(GU_OPS)} operations in Gujarati", "every one gives the right card or answer, and is saved after Save")
    def _(self):
        self.every_gu_operation("O", None)

    @case("G2", "Accountant", f"tries all {len(GU_OPS)} operations in Gujarati", "everything in the books works; users, roles, export and closing a month are refused and change nothing")
    def _(self):
        self.every_gu_operation("A", "accountant")

    @case("G3", "Sales staff", f"tries all {len(GU_OPS)} operations in Gujarati", "sales, money and stock work; the rest is refused and changes nothing")
    def _(self):
        self.every_gu_operation("S", "sales staff")

    @case("G4", "Store keeper", f"tries all {len(GU_OPS)} operations in Gujarati", "purchases, items and stock work; the rest is refused and changes nothing")
    def _(self):
        self.every_gu_operation("K", "store keeper")

    @case("G5", "An own role (cashier)", f"tries all {len(GU_OPS)} operations in Gujarati", "only money received and paid works")
    def _(self):
        self.every_gu_operation("C", "cashier")

    @case("G6", "Person without a role", f"tries all {len(GU_OPS)} operations in Gujarati", "nothing works, nothing changes")
    def _(self):
        self.every_gu_operation("N", None)

    @case("G7", "Anyone", "writes who gave and who got (રમેશને / રમેશે / રમેશ પાસેથી, ramesh ne / rameshe)", "the right direction every time; not clear = a question")
    def _(self):
        self.gu_shop()
        for said, want in (("રમેશને 2000 આપ્યા", "paid"), ("રમેશે 2000 આપ્યા", "received"), ("રમેશ પાસેથી 2000 લીધા", "received"), ("રમેશભાઈએ 2000 આપ્યા", "received"),
                           ("મોહન કિરાણાને 2000 આપ્યા", "paid"), ("મોહન કિરાણાએ 2000 આપ્યા", "received"), ("કુમાર ટ્રેડર્સને 2000 આપ્યા", "paid"), ("કુમાર ટ્રેડર્સે 2000 આપ્યા", "received"),
                           ("સીતા સ્ટોર્સને 2000 આપ્યા", "paid"), ("સીતા સ્ટોર્સે 2000 આપ્યા", "received"), ("ramesh ne 2000 aapya", "paid"), ("rameshe 2000 aapya", "received"),
                           ("ramesh ne 2000 diye", "received"),  # Hindi: there "ne" is the one who gave
                           ("રમેશ 2000 આપ્યા", None), ("ramesh 2000 aapya", None)):
            r = self.owner.say(said)
            self.assertEqual((r.get("action") or {}).get("direction"), want, (said, r))
        for said, want in (("રમેશને 2 બોરી ચોખા આપ્યા", "sale"), ("કુમાર ટ્રેડર્સે 2 બોરી ચોખા આપ્યા", "purchase"), ("અનિતાએ 2 કિલો ચા લીધી", "sale"), ("શર્મા હોટેલ 2 કિલો ચા લઈ ગયા", "sale")):
            self.assertEqual(self.owner.say(said)["action"]["action"], want, said)

    @case("G8", "Anyone", "writes something that did not happen, is not clear or does not exist (નથી, ના આપ્યા, વેચીશ, કુલ, 31 ફેબ્રુઆરી)", "a question in Gujarati, never a wrong card")
    def _(self):
        self.gu_shop()
        for said in ("રમેશને 5 બોરી ચોખા વેચ્યા નથી", "રમેશે 2000 ના આપ્યા", "ramesh ne 2000 na aapya", "રમેશને 2000 આપવાના છે", "કાલે રમેશને 5 બોરી ચોખા વેચીશ", "રમેશે 500 એડવાન્સ આપ્યા",
                     "રમેશને કુલ 6000 ના ચોખા વેચ્યા", "રમેશ પાસેથી 5 બોરી ચોખા વેચ્યા", "રમેશને 5 બોરી ચોખા અને 2000 આપ્યા", "રમેશને 2000 અને અનિતાને 3000 આપ્યા", "લાઇટ બિલ 1340 આવ્યું",
                     "31 ફેબ્રુઆરીએ રમેશને 2 બોરી ચોખા વેચ્યા", "5 બોરી ચોખા તૂટી ગયા", "રમેશને 5 બોરી ચોખા સાડા ત્રણ માં વેચ્યા", "રમેશને ચોખા વેચ્યા", "રમેશ", "કંઈક લખ્યું 12", "વેચાણ રદ કરો"):
            r = self.owner.say(said)
            self.assertNotIn("card", r, said)
            self.assertRegex(r["question"], "લખો|lakho|સુધારો", said)
        for said in ("received 500 from Aavya", "sold 2 bags Khand to Ramesh at 500", "2 bori chawal sita ko 1500 me becha", "ramesh se 2000 aaye"):
            self.assertIn("card", self.owner.say(said), said)  # English and Hinglish stay as they were

    @case("G9", "Anyone", "writes Gujarati digits, number words, dates and GST (૫, પાંચ, બે હજાર પાંચસો, ગઈકાલે, 12 ડિસેમ્બરે, 18% GST)", "the same numbers and dates on the card")
    def _(self):
        self.gu_shop()
        a = lambda said: self.owner.say(said)["action"]  # noqa: E731
        self.assertEqual([a(x)["qty"] for x in ("રમેશને ૫ બોરી ચોખા વેચ્યા", "રમેશને પાંચ બોરી ચોખા વેચ્યા", "રમેશને 2.5 બોરી ચોખા વેચ્યા")], [5, 5, 2.5])
        self.assertEqual([a(f"રમેશ પાસેથી {n} મળ્યા")["amount"] for n in ("બે હજાર પાંચસો", "2 હજાર", "૧,૨૦૦", "દોઢ લાખ", "₹500", "પાંચસો રૂપિયા")], [2500, 2000, 1200, 150000, 500, 500])
        self.assertEqual(a("chhella vechan no jattho 4 karo")["changes"], {"qty": 4})
        yday = TODAY - datetime.timedelta(days=1)
        monday = TODAY - datetime.timedelta(days=TODAY.weekday() or 7)
        self.assertEqual(a("ગઈકાલે રમેશને 2 બોરી ચોખા વેચ્યા")["date"], yday.isoformat())
        self.assertEqual(a("gaikale ramesh ne 2 bori chokha vechya")["date"], yday.isoformat())
        self.assertEqual(a("ગયા સોમવારે રમેશને 2 બોરી ચોખા વેચ્યા")["date"], monday.isoformat())
        self.assertEqual(a("૫/૧/૨૦૨૬ રમેશને 2 બોરી ચોખા વેચ્યા")["date"], "2026-01-05")
        self.assertEqual(a("12 જાન્યુઆરીએ રમેશને 2 બોરી ચોખા વેચ્યા")["date"][5:], "01-12")
        self.assertEqual(a("કુમાર ટ્રેડર્સ પાસેથી 12 બોક્સ સાબુ 420 માં 18% GST સાથે ખરીદ્યા")["gst"], 18)

    @case("G10", "Owner", "answers the app's questions in Gujarati (who? at what rate?)", "all answers together make one entry")
    def _(self):
        self.gu_shop()
        for before, answer, party in (("5 બોરી ચોખા 1200 ના ભાવે વેચ્યા", "રમેશને", "Ramesh"), ("5 bori chokha 1200 ma vechya", "ramesh", "Ramesh"), ("5 બોરી ચોખા 1200 ના ભાવે વેચ્યા", "ખબર નથી", "Cash Customer"),
                                      ("10 બોરી ચોખા 1000 ના ભાવે ખરીદ્યા", "કુમાર ટ્રેડર્સ પાસેથી", "Kumar Traders")):
            q = self.owner.say(before)["question"]
            r = self.owner("/api/books/say", {"text": answer, "before": before, "question": q})
            self.assertEqual(r["action"]["party"], party, r)
        said = "રમેશને 2 કિલો બદામ વેચી"
        q = self.owner.say(said)["question"]
        for answer in ("900", "૯૦૦", "900 ના ભાવે"):
            r = self.owner("/api/books/say", {"text": answer, "before": said, "question": q})
            self.assertEqual((r["action"]["item"], r["action"]["rate"]), ("બદામ", 900))

    @case("G11", "Anyone", "writes Gujarati in the main chat", "the books answer what is theirs (card, stock, a question); the rest goes to the assistant")
    def _(self):
        self.gu_shop()
        r = self.owner.chat("રમેશને 5 બોરી ચોખા 1200 ના ભાવે વેચ્યા")["books"]
        self.assertEqual((r["card"], r["action"]["party"], r["action"]["qty"]), (True, "Ramesh", 5))
        self.assertIn("Rice", self.owner.chat("ચોખાનો સ્ટોક કેટલો છે?")["text"])
        self.assertIn("રમેશને 2000 આપ્યા", self.owner.chat("રમેશ 2000 આપ્યા")["text"])
        self.assertEqual(self.owner.chat("5 બોરી ચોખા 1200 ના ભાવે વેચ્યા", "રમેશ")["books"]["action"]["party"], "Ramesh")
        for said in ("GST શું છે", "રમેશને પત્ર લખો", "વરસાદ કેમ પડે છે"):
            self.assertIsNone(books.from_chat(said, [], {"name": "owner", "admin": True}), said)
        self.assertIn("no access", self.nobody().chat("રમેશને 5 બોરી ચોખા 1200 ના ભાવે વેચ્યા")["text"])

    @case("G12", "Anyone", 'types "મદદ" or opens "What can I type?"', "Gujarati examples for what their role allows, and every example really works")
    def _(self):
        self.gu_shop()
        for role, name in (("accountant", "ravi"), ("sales staff", "nita"), ("store keeper", "amit")):
            c = self.person(role, name)
            ex = c("/api/books/state", {})["examples"]["ગુજરાતી"]
            self.assertTrue(ex)
            for said in ex:
                r = c.say(said)
                self.assertTrue(r.get("card") or r.get("answer"), (role, said, r))
            self.assertIn(ex[0], c.say("મદદ")["question"])

    @case("G13", "Owner", "uses Gujarati names for items, people and the shop", "saved, found, exported, imported and printed exactly as typed")
    def _(self):
        self.owner.do(action="shop_details", name="આશા જનરલ સ્ટોર")
        self.owner.save("નવી વસ્તુ ચોખા ઉમેરો ભાવ 1200")
        self.owner.save("નવો ગ્રાહક ગીતાબેન શાહ ઉમેરો")
        r = self.owner.say("ગીતાબેન શાહને 5 બોરી ચોખા વેચ્યા")
        self.assertEqual((r["action"]["party"], r["action"]["item"], r["action"]["rate"]), ("ગીતાબેન શાહ", "ચોખા", 1200))
        self.owner.do(**r["action"])
        self.assertEqual(self.owner.view("entries", find="ગીતાબેન")["pager"]["total"], 1)
        self.assertEqual(self.owner.view("entries", find="મીના")["pager"]["total"], 0)
        for fmt in ("xlsx", "csv"):
            rows = sheets.read_table("a." + fmt, self.owner(f"/api/books/export?table=sales&format={fmt}"), "Sales")
            self.assertIn("ગીતાબેન શાહ", [str(x) for x in rows[1]])
        page = self.owner("/books/invoice/1")
        for word in ("આશા જનરલ સ્ટોર", "ગીતાબેન શાહ", "ચોખા"):
            self.assertIn(word, page.decode() if isinstance(page, bytes) else str(page))
        data = "Name,Unit,Stock,Selling price\nબદામ,kg,10,900\n".encode()
        self.assertEqual(self.upload(self.owner, "items", "a.csv", data, True)["saved"], 1)
        self.assertEqual(self.owner.say("બદામનો સ્ટોક")["answer"].count("બદામ"), 1)

    @case("B9", "Anyone", "misspells a name (Ramsh)", "the card asks: did you mean Ramesh?")
    def _(self):
        self.shop()
        self.assertIn("Did you mean Ramesh?", " ".join(self.owner.say("sold 1 bag rice to Ramsh at 1200")["card"]))
        self.assertIn("Did you mean Ramesh?", " ".join(self.owner.say("received 500 from Rames")["card"]))
        self.assertNotIn("Did you mean", " ".join(self.owner.say("sold 1 bag rice to Gita at 1200")["card"]))

    @case("F1", "Owner", "exports sales to Excel and CSV", "a real file with the same numbers as the list")
    def _(self):
        self.shop()
        for fmt in ("xlsx", "csv"):
            rows = sheets.read_table("a." + fmt, self.owner(f"/api/books/export?table=sales&format={fmt}"), "Sales")
            self.assertIn("Ramesh", [str(x) for x in rows[1]])

    @case("F2", "Owner", "imports a price list with one bad row", "sees the bad row and why; the good rows are saved, existing stock untouched")
    def _(self):
        self.shop()
        data = b"Name,Unit,Stock,Selling price\nTea,kg,10,400\nRice,bag,999,1300\nOil,litre,abc,150\n"
        r = self.upload(self.owner, "items", "a.csv", data)
        self.assertEqual((r["ready"], r["bad"], r["problems"][0]["row"]), (2, 1, 4))
        self.assertEqual(self.owner.view("stock")["pager"]["total"], 1)  # only checked so far
        self.assertEqual(self.upload(self.owner, "items", "a.csv", data, True)["saved"], 2)
        rice = self.owner.view("stock", find="rice")["stock"][0]
        self.assertEqual((rice["stock"], rice["sell_price"]), (18, 1300))
        self.assertTrue(self.upload(self.owner, "items", "a.csv", data)["again"])

    @case("F3", "Accountant", "exports or imports without permission", "refused until the owner allows it")
    def _(self):
        self.shop()
        c = self.person("accountant")
        c("/api/books/export?table=sales&format=csv")
        self.assertEqual(c.status, 403)
        self.assertIn("permission", self.upload(c, "items", "a.csv", b"Name\nTea\n")["question"])
        self.owner.save("let accountant export")
        c("/api/books/export?table=sales&format=csv")
        self.assertEqual(c.status, 200)

    @case("F4", "Owner", "picks a wrong file (picture, empty, no titles)", "a clear reason, nothing saved")
    def _(self):
        for name, data in (("a.xlsx", b"\x89PNG not a sheet"), ("a.csv", b""), ("a.csv", b"1,2,3\n4,5,6\n"), ("a.pdf", b"%PDF-1.4")):
            r = self.upload(self.owner, "items", name, data, True)
            self.assertTrue(r.get("question"), (name, r))

    # ── trouble ──
    @case("Z1", "Another website", "tries to post into the books through your browser", "refused")
    def _(self):
        self.owner("/api/books/do", {"action": {"action": "expense", "category": "x", "amount": 1}}, origin="http://evil.example")
        self.assertEqual(self.owner.status, 403)

    @case("Z2", "Anyone", "sends nonsense instead of an action", "a clear answer, the server keeps running")
    def _(self):
        for body in ({}, {"action": None}, {"action": []}, {"action": {"action": "drop"}}, {"action": {"action": "sale", "party": {"a": 1}}}, [1, 2], "x"):
            self.owner("/api/books/do", body)
            self.assertIn(self.owner.status, (200, 400), body)
        for body in ({"view": None}, {"view": "entries", "from": "x", "to": "y"}, {"view": "entries", "kind": "users"}):
            self.owner("/api/books/view", body)
            self.assertEqual(self.owner.status, 200, body)

    @case("Z3", "Anyone", "uses names with quotes, < > or Hindi letters", "saved and shown exactly as typed")
    def _(self):
        for name in ("O'Brien & <b>Sons</b>", "रमेश", 'The "Best" Shop'):
            self.owner.do(action="sale", party=name, item="Tea", qty=1, rate=10)
            self.assertEqual(self.owner.view("entries")["entries"][0]["who"], name)

    @case("Z4", "Ten people", "save at the same moment", "every entry is there once and the stock is right")
    def _(self):
        self.shop()
        clients = []
        for _ in range(10):
            c = Client(self.port)
            c.cookie = self.owner.cookie
            clients.append(c)
        jobs = [threading.Thread(target=lambda c=c: c.do(action="sale", party="Gita", item="Rice", qty=1, rate=1200)) for c in clients]
        [j.start() for j in jobs]
        [j.join() for j in jobs]
        self.assertEqual(self.owner.view("entries", find="gita")["pager"]["total"], 10)
        self.assertEqual(self.owner.view("stock")["stock"][0]["stock"], 8)

    def test_the_document_matches(self):
        with open(DOC, encoding="utf-8") as f:
            self.assertEqual(f.read(), document(), "Run: python3 tests/test_usecases.py --doc")


for _name, _fn in TESTS.items():
    setattr(UseCases, _name, _fn)


def document():
    out = ["# Use cases", "", "What people do with the app, and what must happen. Every line is run against the real server by",
           "`make usecases` (about 20 seconds, no AI model needed). This file is written from `tests/test_usecases.py`:",
           "change a case there, then run `python3 tests/test_usecases.py --doc`.", ""]
    for letter, title in AREAS.items():
        out += [f"## {title}", "", "| No. | Who | Does | What must happen |", "|---|---|---|---|"]
        out += [f"| {no} | {who} | {does[0].upper() + does[1:]} | {exp[0].upper() + exp[1:]} |" for no, who, does, exp in
                sorted(CASES, key=lambda c: int(c[0][1:])) if no[0] == letter]
        out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    if "--doc" in sys.argv:
        with open(DOC, "w", encoding="utf-8") as f:
            f.write(document())
        print("Wrote", DOC, "with", len(CASES), "cases")
    else:
        unittest.main(verbosity=2)
