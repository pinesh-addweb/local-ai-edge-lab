#!/usr/bin/env python3
"""Build the fine-tuning dataset (stdlib only, deterministic): model/data/out/train.jsonl + val.jsonl.

  python3 model/data/build_dataset.py                       # all skills whose app prompt exists
  python3 model/data/build_dataset.py --skills formula,books --scale 0.2 --out /tmp/x

One line = {"skill", "id", "messages": [system, user, assistant], "meta": {...}}. The system prompts are the exact
strings the app sends (read from pi-server/), so the model is trained on what it will see. A skill whose prompt is
not in the app yet is skipped with a warning.

Skills:
  understand  question + recent chat -> JSON {task, queries, use, answer, fresh}    (intent.UNDERSTAND_PROMPT)
  formula     maths word problem -> JSON formula; every expression checked by calc.evaluate()  (calc.WORD_PROBLEM_PROMPT)
  books       shop sentence (English, Hinglish, Gujarati, mixed) -> JSON action; numbers copied, never computed  (books.PARSE_PROMPT)
  honest      answer from CONTEXT, or "I don't find that in your documents."   (rag.INSTRUCTIONS)
"""
import hashlib, argparse, datetime, glob, json, math, os, random, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import common  # noqa: E402
sys.path.insert(0, HERE)
import talk  # noqa: E402

SOURCES = os.path.join(HERE, "sources")
LOG_FILE = os.path.join(common.ROOT, ".data", "understand.jsonl")  # real examples logged by the app (private)
NOT_FOUND = "I don't find that in your documents."
BASE_COUNTS = {"understand": 400, "formula": 800, "books": 1500}
TALK_COUNTS = (10500, 700)
REPEAT = {"honest": 4}  # books: freely worded sentences (talk.py) for training, and for the test: ways of saying it never trained on  # generated examples per skill at --scale 1


def _src(name):
    with open(os.path.join(SOURCES, name), encoding="utf8") as f:
        return json.load(f)


def dump(d):
    return json.dumps(d, ensure_ascii=False)


def example(skill, system, user, reply, **meta):
    """One chat example. reply: dict (sent as compact JSON) or text."""
    content = reply if isinstance(reply, str) else dump(reply)
    return {"skill": skill, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user},
                                         {"role": "assistant", "content": content}], "meta": meta}


def n2s(x):
    """Number as the user would type it: 12, 2.5 (never 12.0)."""
    return str(int(x)) if float(x) == int(x) else ("%.2f" % x).rstrip("0").rstrip(".")


def num(x):
    """JSON number: int when whole."""
    return int(x) if float(x) == int(x) else x


# ── formula ───────────────────────────────────────────────────────────────────────────────────────────────────
def _formula_templates():
    """Each: (phrasings, formula, expression, unit, answer_is, value_fn, number_fn). {a},{b},... fill in."""
    i = lambda lo, hi: (lambda r: r.randint(lo, hi))                             # noqa: E731
    h = lambda lo, hi: (lambda r: r.choice([r.randint(lo, hi), r.randint(lo, hi) + 0.5]))  # noqa: E731
    return [
        (["A train covers {a} km in {b} hours. What is its average speed?",
          "A car travelled {a} km in {b} hours, how fast was it going on average?",
          "bus {a} km gayi {b} ghante me, speed kitni thi?",
          "If I ride {a} km in {b} hours, what is my average speed?"],
         "speed = distance / time", "{a} / {b}", "km/h", "average speed", lambda a, b: a / b, (i(20, 900), h(1, 12))),
        (["A bike goes at {a} km/h for {b} hours. How far does it go?",
          "{a} km per hour ki speed se {b} ghante chale to kitni doori?",
          "How much distance is covered at {a} km/h in {b} hours?"],
         "distance = speed * time", "{a} * {b}", "km", "distance covered", lambda a, b: a * b, (i(5, 120), h(1, 10))),
        (["How long does it take to travel {a} km at {b} km/h?",
          "{a} km jana hai {b} ki speed se, kitna time lagega?",
          "A truck has to cover {a} km at an average of {b} km/h. How many hours will it take?"],
         "time = distance / speed", "{a} / {b}", "hours", "travel time", lambda a, b: a / b, (i(20, 1200), i(10, 110))),
        (["A room is {a} m long and {b} m wide. What is its area?",
          "plot {a} m lamba aur {b} m chauda hai, area kitna?",
          "Find the area of a rectangle with length {a} m and width {b} m."],
         "area = length * width", "{a} * {b}", "sq m", "area", lambda a, b: a * b, (h(2, 60), h(2, 40))),
        (["How much fencing is needed around a field {a} m long and {b} m wide?",
          "What is the perimeter of a rectangle {a} m by {b} m?"],
         "perimeter = 2 * (length + width)", "2 * ({a} + {b})", "m", "perimeter", lambda a, b: 2 * (a + b),
         (i(5, 300), i(5, 200))),
        (["What is the area of a circle with radius {a} cm?",
          "A round table has a radius of {a} cm. What is its area?"],
         "area = pi * radius ** 2", "pi * {a} ** 2", "sq cm", "area of the circle", lambda a: math.pi * a ** 2,
         (i(1, 150),)),
        (["I bought a phone for {a} and sold it for {b}. What is my profit percent?",
          "{a} me kharida {b} me becha, kitna percent profit hua?",
          "Cost price {a}, selling price {b}. Find the profit percentage."],
         "profit % = (selling price - cost price) / cost price * 100", "({b} - {a}) / {a} * 100", "%",
         "profit percentage", lambda a, b: (b - a) / a * 100, "profit"),
        (["Bought for {a}, sold for {b}. What is the loss percent?",
          "{a} ka maal {b} me bikha, kitna percent loss?"],
         "loss % = (cost price - selling price) / cost price * 100", "({a} - {b}) / {a} * 100", "%",
         "loss percentage", lambda a, b: (a - b) / a * 100, "loss"),
        (["An item costs {a}. At what price should I sell it to make {b}% profit?",
          "{a} ki cheez pe {b}% munafa chahiye, kitne me bechu?"],
         "selling price = cost price * (1 + profit % / 100)", "{a} * (1 + {b} / 100)", "rupees", "selling price",
         lambda a, b: a * (1 + b / 100), (i(50, 50000), i(5, 60))),
        (["Find the simple interest on {a} at {b}% per year for {c} years.",
          "{a} rupay {b}% saalana simple interest pe {c} saal ke liye, byaj kitna?",
          "What is the simple interest for a principal of {a}, rate {b}% and time {c} years?"],
         "simple interest = principal * rate * time / 100", "{a} * {b} * {c} / 100", "rupees", "simple interest",
         lambda a, b, c: a * b * c / 100, (i(1000, 500000), h(2, 15), i(1, 10))),
        (["What will {a} become at {b}% compound interest per year after {c} years?",
          "{a} invest kiya {b}% compound saalana, {c} saal baad kitna milega?"],
         "amount = principal * (1 + rate / 100) ** years", "{a} * (1 + {b} / 100) ** {c}", "rupees", "final amount",
         lambda a, b, c: a * (1 + b / 100) ** c, (i(1000, 500000), h(2, 12), i(1, 15))),
        (["How much compound interest does {a} earn at {b}% a year in {c} years?"],
         "compound interest = principal * (1 + rate / 100) ** years - principal", "{a} * (1 + {b} / 100) ** {c} - {a}",
         "rupees", "compound interest", lambda a, b, c: a * (1 + b / 100) ** c - a, (i(1000, 500000), h(2, 12), i(1, 15))),
        (["{a} kg of rice costs {b} rupees. What is the price per kg?",
          "{a} kilo chawal {b} rupay ka, ek kilo ka rate kya hua?",
          "I paid {b} for {a} litres of oil. Price per litre?"],
         "price per unit = total price / quantity", "{b} / {a}", "rupees per unit", "price per unit",
         lambda a, b: b / a, (i(2, 100), i(50, 20000))),
        (["What is the total for {a} items at {b} rupees each?",
          "{a} piece {b} rupay wale, total kitna?"],
         "total = quantity * rate", "{a} * {b}", "rupees", "total cost", lambda a, b: a * b, (i(2, 500), h(5, 3000))),
        (["A can finish a job in {a} days and B in {b} days. How long if they work together?",
          "Ramesh ek kaam {a} din me karta hai aur Sita {b} din me, dono milke kitne din?"],
         "days together = 1 / (1 / A's days + 1 / B's days)", "1 / (1 / {a} + 1 / {b})", "days",
         "days working together", lambda a, b: 1 / (1 / a + 1 / b), (i(2, 30), i(2, 30))),
        (["I scored {a} out of {b}. What is my percentage?",
          "{b} me se {a} marks aaye, kitne percent?"],
         "percentage = marks / total * 100", "{a} / {b} * 100", "%", "percentage", lambda a, b: a / b * 100, "part"),
        (["A shirt costs {a} with {b}% off. What do I pay?",
          "{a} ka saman {b}% discount pe, kitna dena hoga?"],
         "final price = price * (1 - discount / 100)", "{a} * (1 - {b} / 100)", "rupees", "price after discount",
         lambda a, b: a * (1 - b / 100), (i(100, 20000), i(5, 70))),
        (["The bill is {a} and {b} friends share it equally. How much does each pay?",
          "{a} ka bill {b} log baraabar baante to har ek ka kitna?"],
         "share = total / people", "{a} / {b}", "rupees", "each person's share", lambda a, b: a / b, (i(200, 20000), i(2, 12))),
        (["My bike gives {b} km per litre and petrol is {c} per litre. What does a {a} km trip cost?",
          "{a} km jana hai, gaadi {b} ka average deti hai, petrol {c} rupay litre, kharcha kitna?"],
         "fuel cost = distance / mileage * price per litre", "{a} / {b} * {c}", "rupees", "fuel cost",
         lambda a, b, c: a / b * c, (i(10, 1500), i(10, 60), i(90, 110))),
        (["Price is {a} plus {b}% GST. What is the total?",
          "{a} pe {b}% GST lagake kitna hua?"],
         "price with GST = price * (1 + GST / 100)", "{a} * (1 + {b} / 100)", "rupees", "price including GST",
         lambda a, b: a * (1 + b / 100), (i(10, 100000), lambda r: r.choice([5, 12, 18, 28]))),
        (["Marks in {n} tests: {list}. What is the average?",
          "{list} in {n} matches, average score kya hai?"],
         "average = sum of values / count", "({sum_expr}) / {n}", "", "average", None, "list"),
    ]


def gen_formula(rng, n, system, calc):
    out = []
    templates = _formula_templates()
    while len(out) < n:
        phr, formula, expr, unit, what, fn, spec = rng.choice(templates)
        q_tpl = rng.choice(phr)
        if spec == "list":
            k = rng.randint(3, 6)
            vals = [rng.randint(20, 100) for _ in range(k)]
            fill = {"n": k, "list": ", ".join(map(str, vals)), "sum_expr": " + ".join(map(str, vals))}
            value = sum(vals) / k
        else:
            if spec in ("profit", "loss", "part"):
                a, b = rng.randint(50, 50000), 0
                if spec == "profit":
                    b = a + rng.randint(1, a)
                elif spec == "loss":
                    b = rng.randint(max(1, a // 3), a - 1)
                else:
                    b = rng.choice([25, 40, 50, 60, 75, 100, 120, 150, 200, 500])
                    a = rng.randint(1, b)
                args = [a, b]
            else:
                args = [g(rng) for g in spec]
            fill = dict(zip("abc", map(n2s, args)))
            value = fn(*args)
        q = q_tpl.format(**fill)
        e = expr.format(**fill)
        got = calc.evaluate(e)  # the data is never wrong: the app's own evaluator must agree
        if not math.isclose(got, value, rel_tol=1e-9, abs_tol=1e-9):
            raise AssertionError("formula template mismatch: %s = %s, expected %s" % (e, got, value))
        reply = {"formula": formula, "expression": e, "unit": unit, "answer_is": what}
        out.append(example("formula", system, q, reply, value=got))
    return out


def seed_formula(system, calc):
    src, out = _src("formula.json"), []
    for ex in src["examples"]:
        got = calc.evaluate(ex["reply"]["expression"])
        if not math.isclose(got, ex["value"], rel_tol=1e-9):
            raise AssertionError("sources/formula.json: %s = %s, not %s" % (ex["reply"]["expression"], got, ex["value"]))
        out.append(example("formula", system, ex["q"], ex["reply"], value=got, seed=True))
    for q in src["not_calculation"]:
        out.append(example("formula", system, q, {"expression": ""}, value=None, seed=True))
    return out


# ── books ─────────────────────────────────────────────────────────────────────────────────────────────────────
ACTIONS = ["purchase", "sale", "payment", "expense", "transfer", "add_item", "stock", "report", "cancel", "edit", "edit_item",
           "add_party", "edit_party", "delete", "export", "create_role", "grant", "revoke", "invite_user", "set_role",
           "add_column", "unclear"]  # the same list, in the same order, as books.MODEL_ACTIONS (checked by the tests)
PERMS = {  # permission: (English phrase, Hinglish phrase)
    "items.view": ("see items", "saman dekh sake"), "items.edit": ("edit items", "saman badal sake"),
    "purchase.add": ("add purchases", "kharid entry kar sake"), "purchase.view": ("see purchases", "kharid dekh sake"),
    "purchase.edit": ("edit purchases", "kharid badal sake"), "sale.add": ("add sales", "bikri entry kar sake"),
    "sale.view": ("see sales", "bikri dekh sake"), "sale.edit": ("edit sales", "bikri badal sake"),
    "payment.add": ("record payments", "payment entry kar sake"), "payment.view": ("see payments", "payment dekh sake"),
    "payment.edit": ("edit payments", "payment badal sake"), "expense.edit": ("edit expenses", "kharcha badal sake"),
    "data.export": ("export data", "data export kar sake"), "data.import": ("import data", "data import kar sake"),
    "expense.add": ("add expenses", "kharcha daal sake"), "expense.view": ("see expenses", "kharcha dekh sake"),
    "reports.view": ("see reports", "report dekh sake"), "parties.view": ("see parties", "party list dekh sake"),
    "parties.edit": ("edit parties", "party badal sake"), "transfer.add": ("move money", "paisa idhar udhar kar sake"),
    "transfer.view": ("see cash and bank", "cash aur bank dekh sake"), "transfer.edit": ("edit transfers", "transfer badal sake")}
PARTIES = ["Ramesh", "Sita", "Kumar Traders", "Mohan", "Anita", "Gupta Store", "Patel Brothers", "Lakshmi Stores",
           "Raju", "Meena", "Sharma Kirana", "Joseph", "Fatima", "Singh Hardware", "Ali", "Devi Textiles"]
ITEMS = [("chawal", "bori"), ("rice", "bag"), ("atta", "kg"), ("sugar", "kg"), ("cheeni", "kg"), ("toor dal", "kg"),
         ("mustard oil", "litre"), ("tea", "packet"), ("salt", "packet"), ("cement", "bag"), ("soap", "box"),
         ("notebook", "dozen"), ("LED bulb", "piece"), ("paint", "litre"), ("wire", "roll"), ("biscuit", "carton"),
         ("besan", "kg"), ("ghee", "tin")]
ROLES = ["cashier", "manager", "helper", "accountant", "salesman", "storekeeper"]
USERS = ["sita", "raju", "anita", "mohan", "meena", "kumar_k", "fatima01", "joseph"]
PAID = {"cash": ([" in cash", " cash", " paid cash"], [" cash", " nakad", " cash me"]),
        "bank": ([" by UPI", " online", " bank transfer", " by cheque"], [" UPI se", " online", " bank se", " cheque se"]),
        "credit": ([" on credit", " payment later"], [" udhaar", " udhar pe", " baaki rakha"])}
MODES = {"cash": ([" in cash", " cash"], [" cash", " nakad"]),
         "bank": ([" by UPI", " online", " to bank"], [" UPI se", " online", " bank me"])}
EXPENSES = [("rent", ["shop rent", "rent"], ["dukan ka kiraya", "kiraya"]),
            ("electricity", ["electricity bill", "light bill"], ["bijli bill", "bijli ka bill"]),
            ("transport", ["transport", "auto fare to market", "truck bhada"], ["gaadi bhada", "tempo ka bhada"]),
            ("salary", ["staff salary", "helper salary"], ["staff pagaar", "ladke ki tankhwah"]),
            ("tea", ["tea and snacks"], ["chai paani"]),
            ("repairs", ["shutter repair", "fridge repair"], ["shutter repair", "fan theek karaya"]),
            ("phone", ["mobile recharge", "phone bill"], ["mobile recharge"]),
            ("packing", ["packing bags"], ["thaili", "packing ka saman"])]
COLUMNS = [("vehicle number", "text", "sales"), ("vehicle number", "text", "purchases"), ("weight", "number", "items"),
           ("batch no", "text", "items"), ("expiry date", "date", "items"), ("due date", "date", "sales"),
           ("gst number", "text", "parties"), ("discount", "number", "sales"), ("cheque no", "text", "payments"),
           ("bill photo", "text", "expenses"), ("delivery date", "date", "purchases"), ("credit limit", "number", "parties")]
TABLE_WORDS = {"items": (["items"], ["saman"]), "purchases": (["purchases"], ["kharid"]), "sales": (["sales"], ["bikri"]),
               "parties": (["parties", "customers"], ["party"]), "payments": (["payments"], ["payment"]),
               "expenses": (["expenses"], ["kharcha"])}
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


def _iso(d):
    return d.isoformat()


def _month_range(d, back=0):
    y, m = d.year, d.month - back
    while m < 1:
        y, m = y - 1, m + 12
    first = datetime.date(y, m, 1)
    nxt = datetime.date(y + (m == 12), m % 12 + 1, 1)
    return first, nxt - datetime.timedelta(days=1)


def _money(rng, lo, hi):
    """(text as typed, JSON value): 1200 / "1,200" / 37.5"""
    v = rng.randint(lo, hi)
    if rng.random() < 0.15 and v < 1000:
        v = v + 0.5
    if v >= 1000 and rng.random() < 0.3:
        return "{:,}".format(v), v
    return n2s(v), num(v)


def _books_trade(rng, kind, today, hi):
    party = rng.choice(PARTIES)
    item, unit = rng.choice(ITEMS)
    qty = rng.choice([rng.randint(1, 60), rng.randint(1, 300), rng.randint(1, 20) + 0.5])
    rate_s, rate = _money(rng, 5, 4000)
    said_party = party if rng.random() < 0.5 else party.lower()
    u = unit if rng.random() < 0.7 else ""
    reply = {"action": kind, "party": party, "item": item, "qty": num(qty), "rate": rate}
    f = {"p": said_party, "q": n2s(qty), "u": (u + " ") if u else "", "i": item, "r": rate_s, "per": unit}
    if hi:
        tpl = {"sale": ["{q} {u}{i} becha {p} ko {r} ke rate se", "{p} ko {q} {u}{i} diya {r} rupay {per}",
                        "{p} ne {q} {u}{i} liya {r} ke bhav", "bikri {p} {q} {u}{i} rate {r}"],
               "purchase": ["{p} se {q} {u}{i} kharida {r} ke rate se", "{q} {u}{i} liya {p} se {r} rupay {per}",
                            "{p} se maal aaya {q} {u}{i} rate {r}", "kharid {p} {q} {u}{i} bhav {r}"]}[kind]
    else:
        tpl = {"sale": ["Sold {q} {u}{i} to {p} at {r} each", "sale {q} {u}{i} {p} rate {r}",
                        "{p} bought {q} {u}{i} @ {r}", "gave {q} {u}{i} to {p} for {r} per {per}",
                        "sold to {p} {q} {u}{i} rate {r}"],
               "purchase": ["Bought {q} {u}{i} from {p} at {r}", "purchase {q} {u}{i} from {p} rate {r}",
                            "{p} supplied {q} {u}{i} @ {r}", "got {q} {u}{i} from {p} at {r} per {per}",
                            "buy {i} {q} {u}from {p} rate {r}"]}[kind]
    said = rng.choice(tpl).format(**f).replace("  ", " ")
    if rng.random() < 0.3:
        g = rng.choice([5, 12, 18, 28])
        said += rng.choice([" {}% gst laga ke", " gst {}%"] if hi else [" with {}% GST", " gst {}%", " + {}% gst"]).format(g)
        reply["gst"] = g
    if rng.random() < 0.65:
        paid = rng.choice(list(PAID))
        said += rng.choice(PAID[paid][hi])
        reply["paid"] = paid
    r = rng.random()
    if r < 0.12:
        said += rng.choice([" kal", " kal ka"] if hi else [" yesterday"])
        reply["date"] = _iso(today - datetime.timedelta(days=1))
    elif r < 0.22 and today.day > 1:
        d = today.replace(day=rng.randint(1, today.day - 1))
        said += (" {} tarikh ko".format(d.day) if hi else " on {} {}".format(d.day, MONTHS[d.month - 1]))
        reply["date"] = _iso(d)
    if rng.random() < 0.12:
        bill = str(rng.randint(10, 9999))
        said += (", bill no " + bill) if not hi else (", bill " + bill)
        reply["note"] = ("bill no " + bill) if not hi else ("bill " + bill)
    return said, reply, [party], [item]


def _books_add_item(rng, hi):
    item, unit = rng.choice(ITEMS)
    name = item if rng.random() < 0.6 else "{} {}".format(item, rng.choice(["50 kg", "1 kg pack", "premium", "loose"]))
    reply = {"action": "add_item", "name": name}
    pieces = []
    fields = [k for k in ("unit", "buy_price", "sell_price", "gst", "stock", "low_alert") if rng.random() < 0.45]
    bp = rng.randint(10, 3000)
    for k in fields:
        if k == "unit":
            pieces.append(("{} me" if hi else "unit {}").format(unit)); reply[k] = unit
        elif k == "buy_price":
            pieces.append(("khareed {}" if hi else rng.choice(["buy {}", "buy price {}", "cost {}"])).format(bp)); reply[k] = bp
        elif k == "sell_price":
            sp = bp + rng.randint(1, 300)
            pieces.append(("bechne ka {}" if hi else rng.choice(["sell {}", "selling price {}"])).format(sp)); reply[k] = sp
        elif k == "gst":
            g = rng.choice([0, 5, 12, 18]); pieces.append("gst {}%".format(g)); reply[k] = g
        elif k == "stock":
            s = rng.randint(0, 500); pieces.append(("abhi {} hai" if hi else "opening stock {}").format(s)); reply[k] = s
        else:
            a = rng.randint(1, 50)
            pieces.append(("{} se kam ho to batana" if hi else "alert below {}").format(a)); reply[k] = a
    head = rng.choice(["naya item {}", "{} naya saman jodo", "item add karo {}"] if hi
                      else ["add item {}", "new item: {}", "add new product {}"]).format(name)
    return ", ".join([head] + pieces), reply, [], []


def _books_told(rng, kind, hi):
    """A sale or purchase told as a story: who did what, not the words "sold" and "bought"."""
    party, (item, unit) = rng.choice(PARTIES), rng.choice(ITEMS)
    qty, (rate_s, rate) = rng.randint(1, 60), _money(rng, 5, 4000)
    reply = {"action": kind, "party": party, "item": item, "qty": qty, "rate": rate}
    if hi:
        tpl = {"sale": ["{p} aaya tha, {q} {u} {i} utha ke le gaya, {r} ka bhav", "{p} ke ghar {q} {u} {i} bhej diya {r} ke hisaab se",
                        "{p} ko {q} {u} {i} chahiye tha, {r} me de diya"],
               "purchase": ["{p} ki gaadi aayi, {q} {u} {i} utaara {r} ke hisaab se", "{p} ne {q} {u} {i} bheja hai, {r} ka rate"]}[kind]
    else:
        tpl = {"sale": ["{p} came and lifted {q} {u} {i}, price fixed {r}", "{p} wanted {q} {u} {i}, packed it at {r}",
                        "sent {q} {u} {i} to the house of {p}, {r} each", "{p} picked up {q} {u} {i}, {r} a {u}"],
               "purchase": ["delivery from {p} today: {q} {u} {i}, bill says {r} each", "{p} dropped off {q} {u} {i} at {r}",
                            "unloaded {q} {u} {i} that {p} sent, {r} each"]}[kind]
    said = rng.choice(tpl).format(p=party if rng.random() < 0.5 else party.lower(), q=qty, u=unit, i=item, r=rate_s)
    if rng.random() < 0.4:
        said += rng.choice([", paisa baad me", ", paise agle hafte"] if hi else [", will be paid next week", ", money comes later"])
        reply["paid"] = "credit"
    return said, reply, [party], [item]


def _books_back(rng, kind, hi):
    """Goods that come back from a customer (sale) or go back to a supplier (purchase)."""
    party, (item, unit) = rng.choice(PARTIES), rng.choice(ITEMS)
    qty = rng.randint(1, 20)
    tpl = {"sale": (["{p} returned {q} {u} {i}", "{p} gave back {q} {u} {i}", "{q} {u} {i} came back from {p}"],
                    ["{p} ne {q} {u} {i} wapas kiya", "{p} se {q} {u} {i} wapas aaya"]),
           "purchase": (["returned {q} {u} {i} to {p}", "sent back {q} {u} {i} to {p}"], ["{p} ko {q} {u} {i} wapas kiya", "{q} {u} {i} {p} ko lauta diya"])}[kind]
    said = rng.choice(tpl[hi]).format(p=party if rng.random() < 0.5 else party.lower(), q=qty, u=unit, i=item)
    reply = {"action": kind, "party": party, "item": item, "qty": qty, "back": True}
    if rng.random() < 0.3:
        rate_s, reply["rate"] = _money(rng, 5, 4000)
        said += (" {} ke rate se" if hi else " at {}").format(rate_s)
    return said, reply, [party], [item]


TRANSFERS = [("cash", "bank", ["deposited {a} in the bank", "put {a} cash into the bank"], ["bank me {a} jama kiya"]),
             ("bank", "cash", ["withdrew {a} from the bank", "took {a} out of the ATM"], ["bank se {a} nikala", "ATM se {a} nikale"]),
             ("owner", "cash", ["I put {a} of my own money in the shop"], ["maine apni jeb se {a} dukaan me daale"]),
             ("owner", "bank", ["added {a} of my own money to the shop's bank account"], ["apne paise {a} dukaan ke bank me daale"]),
             ("cash", "owner", ["I took {a} from the cash box for home", "took {a} for myself"], ["ghar ke liye {a} galle se nikale"])]


def _books_transfer(rng, hi):
    src, dst, en, hn = rng.choice(TRANSFERS)
    amt_s, amt = _money(rng, 100, 90000)
    return rng.choice(hn if hi else en).format(a=amt_s), {"action": "transfer", "src": src, "dst": dst, "amount": amt}, [], []


def _books_payment(rng, hi):
    party = rng.choice(PARTIES)
    p = party if rng.random() < 0.5 else party.lower()
    amt_s, amt = _money(rng, 50, 90000)
    direction = rng.choice(["received", "paid"])
    if direction == "received":
        tpl = ["{p} se {a} aaye", "{p} ne {a} diye", "{p} se {a} mile", "{p} ka {a} jama hua"] if hi else \
              ["received {a} from {p}", "got {a} from {p}", "{p} paid {a}", "{p} paid us {a}"]
    else:
        tpl = ["{p} ko {a} diye", "{p} ka {a} chuka diya", "{p} ko {a} bheje"] if hi else \
              ["paid {a} to {p}", "gave {a} to {p}", "sent {a} to {p}", "paid {p} {a}"]
    said = rng.choice(tpl).format(p=p, a=amt_s)
    reply = {"action": "payment", "party": party, "direction": direction, "amount": amt}
    if rng.random() < 0.55:
        mode = rng.choice(list(MODES))
        said += rng.choice(MODES[mode][hi])
        reply["mode"] = mode
    return said, reply, [party], []


def _books_expense(rng, hi):
    cat, en, hn = rng.choice(EXPENSES)
    phrase = rng.choice(hn if hi else en)
    amt_s, amt = _money(rng, 10, 60000)
    tpl = ["{w} {a} diya", "{a} kharcha {w}", "{w} ka {a} bhara"] if hi else \
          ["paid {a} for {w}", "{w} {a}", "spent {a} on {w}", "expense {w} {a}"]
    said = rng.choice(tpl).format(w=phrase, a=amt_s)
    reply = {"action": "expense", "category": cat, "amount": amt}
    if rng.random() < 0.5:
        mode = rng.choice(list(MODES))
        said += rng.choice(MODES[mode][hi])
        reply["mode"] = mode
    if phrase != cat:
        reply["note"] = phrase
    return said, reply, [], []


def _books_stock(rng, hi):
    if rng.random() < 0.3:
        said = rng.choice(["sab stock dikhao", "stock batao", "kitna maal pada hai"] if hi
                          else ["show stock", "stock list", "what is in stock"])
        return said, {"action": "stock"}, [], []
    item = rng.choice(ITEMS)[0]
    said = rng.choice(["{} kitna bacha hai", "{} ka stock batao", "{} kitne hai"] if hi
                      else ["how much {} is left", "stock of {}?", "{} stock", "check {} stock"]).format(item)
    return said, {"action": "stock", "item": item}, [], [item]


STATEMENTS = {"balance_sheet": (["balance sheet", "what does the shop own and owe"], ["dukaan ki balance sheet dikhao"]),
              "trial_balance": (["trial balance", "show the trial balance"], ["trial balance dikhao"]),
              "overdue": (["who is late with payment", "overdue money"], ["kiska paisa late hai"]),
              "money": (["how much cash and bank money do we have", "cash in hand"], ["galle me kitna hai", "cash aur bank me kitna hai"])}


def _books_report(rng, today, hi):
    if rng.random() < 0.25:
        kind = rng.choice(sorted(STATEMENTS))
        return rng.choice(STATEMENTS[kind][hi]), {"action": "report", "kind": kind}, [], []
    party, kind = None, rng.choice(["today", "sales", "purchases", "profit", "gst", "balances", "low_stock", "daybook"])
    r = {"action": "report", "kind": kind}
    period = rng.choice(["today", "month", "last_month", "yesterday", "named_month", None])
    word = {"sales": ("bikri", "sales"), "purchases": ("kharid", "purchases"), "profit": ("munafa", "profit"),
            "gst": ("GST", "GST")}
    if kind == "today":
        said = rng.choice(["aaj ka hisaab", "aaj ka total dikhao"] if hi else ["today summary", "how was today", "today's report"])
    elif kind == "balances":
        if rng.random() < 0.5:
            party = rng.choice(PARTIES)
            said = rng.choice(["{} ka hisaab", "{} ka kitna baaki hai"] if hi else ["balance of {}", "how much does {} owe"]).format(party)
            r["party"] = party
        else:
            said = rng.choice(["kiska kitna baaki hai", "udhaar list"] if hi else ["who owes me money", "show balances"])
    elif kind == "low_stock":
        said = rng.choice(["kya khatam hone wala hai", "kam stock wala saman"] if hi else ["what is running low", "low stock items"])
    else:
        w = word.get(kind, ("day book", "daybook"))[0 if hi else 1]
        if kind == "daybook" and period not in ("today", "yesterday"):
            period = rng.choice(["today", "yesterday"])
        if period is None:
            period = "today"
        if period == "today":
            said, frm, to = (("aaj ki " + w) if hi else ("today's " + w)), today, today
        elif period == "yesterday":
            said, frm, to = (("kal ki " + w) if hi else (w + " yesterday")), today - datetime.timedelta(days=1), today - datetime.timedelta(days=1)
        elif period == "month":
            frm, to = _month_range(today)[0], today
            said = ("is mahine ki " + w) if hi else (w + " this month")
        elif period == "last_month":
            frm, to = _month_range(today, 1)
            said = ("pichhle mahine ki " + w) if hi else (w + " last month")
        else:
            back = rng.randint(1, 5)
            frm, to = _month_range(today, back)
            said = ("{} ki {}" if hi else "{1} for {0}").format(MONTHS[frm.month - 1], w)
        r["from"], r["to"] = _iso(frm), _iso(to)
        if kind in ("sales", "purchases") and rng.random() < 0.25:
            party = rng.choice(PARTIES)
            said += (" {} ki".format(party) if hi else (" to " if kind == "sales" else " from ") + party)
            r["party"] = party
    return said, r, [party] if party else [], []


def _perm_phrase(perms, hi):
    words = [PERMS[p][1 if hi else 0] for p in perms]
    return ", ".join(words[:-1]) + (" aur " if hi else " and ") + words[-1] if len(words) > 1 else words[0]


def _books_admin(rng, action, hi):
    role = rng.choice(ROLES)
    perms = sorted(rng.sample(sorted(PERMS), rng.randint(1, 3)), key=list(PERMS).index)
    ph = _perm_phrase(perms, hi)
    if action == "create_role":
        said = rng.choice(["naya role {r} banao jo {p}", "{r} role banao, woh {p}"] if hi
                          else ["create a role {r} who can {p}", "new role {r}: can {p}", "make a {r} role that can {p}"])
        return said.format(r=role, p=ph), {"action": action, "role": role, "perms": perms}
    if action == "grant":
        said = rng.choice(["{r} ko permission do ki woh {p}"] if hi
                          else ["let {r} {p}", "allow {r} to {p}", "give {r} permission to {p}"])
        return said.format(r=role, p=ph), {"action": action, "role": role, "perms": perms}
    if action == "revoke":
        said = rng.choice(["{r} se permission hatao ki woh {p}"] if hi
                          else ["{r} should not {p} anymore", "remove permission for {r} to {p}", "stop {r} from being able to {p}"])
        return said.format(r=role, p=ph), {"action": action, "role": role, "perms": perms}
    user = rng.choice(USERS)
    if action == "invite_user":
        said = rng.choice(["{u} ko {r} bana ke add karo", "naya user {u}, role {r}"] if hi
                          else ["add user {u} as {r}", "invite {u} as {r}", "new login for {u}, role {r}"])
        return said.format(u=user, r=role), {"action": action, "username": user, "role": role}
    said = rng.choice(["{u} ab {r} hai", "{u} ka role {r} kar do"] if hi
                      else ["make {u} a {r}", "change {u} role to {r}", "{u} is now {r}"])
    return said.format(u=user, r=role), {"action": "set_role", "username": user, "role": role}


def _books_add_column(rng, hi):
    col, typ, table = rng.choice(COLUMNS)
    tw = rng.choice(TABLE_WORDS[table][hi])
    said = rng.choice(["{t} me {c} ka column jodo", "{t} me naya column {c}"] if hi
                      else ["add a {c} column to {t}", "in {t} add column {c}", "I want {c} in {t}"]).format(c=col, t=tw)
    return said, {"action": "add_column", "table": table, "column": col, "type": typ}


def _books_change(rng, action, hi):
    """Change, cancel, delete, export: the number of the entry and the new values are copied from the sentence."""
    table = rng.choice(["sales", "purchases", "payments", "expenses"])
    ref, party, (item, _) = "{} {}".format(table[:-1], rng.randint(1, 400)), rng.choice(PARTIES), rng.choice(ITEMS)
    r = {"action": action}
    pick = lambda en, hn: rng.choice(hn if hi else en)  # noqa: E731
    if action in ("cancel", "edit"):
        r.update(table=table, id=int(ref.split()[1]))
        if action == "cancel":
            return pick(["{} was a mistake, take it out", "please delete {}", "cancel {}", "{} is wrong, remove it"],
                        ["{} galat hai hata do", "{} cancel kar do"]).format(ref), r, [], []
        f = rng.choice(["qty", "rate", "gst"] if table in ("sales", "purchases") else ["amount"])
        v = rng.choice([5, 12, 18]) if f == "gst" else rng.randint(1, 4000)
        r[f] = v
        word = {"qty": "quantity", "rate": "rate", "gst": "gst", "amount": "amount"}[f]
        return pick(["in {} the {} should be {}", "{} {} is wrong, it was {}", "correct {}: {} {}"],
                    ["{} me {} {} kar do", "{} ka {} {} tha"]).format(ref, word, v), r, [], []
    if action == "edit_item":
        f, en, hn = rng.choice([("sell_price", "selling price", "bechne ka rate"), ("buy_price", "buying price", "khareed rate"),
                                ("stock", "stock", "stock")])
        v = rng.randint(5, 4000)
        r.update({"name": item, f: v})
        return (("{} ka {} {} kar do" if hi else rng.choice(["{} {} is now {}", "new {} {}: {}"])).format(item, hn if hi else en, v)), r, [], [item]
    if action in ("add_party", "edit_party"):
        phone = "9" + str(rng.randint(10 ** 8, 10 ** 9 - 1))
        r.update(name=party, phone=phone)
        said = pick(["new customer {}, {}", "save {} as a customer, number {}"], ["naya grahak {} number {}"]) if action == "add_party" else \
            pick(["{} has a new number {}", "{} new phone {}"], ["{} ka naya number {}"])
        return said.format(party, phone), r, [] if action == "add_party" else [party], []
    if action == "delete":
        people = rng.random() < 0.5
        name = party if people else item
        r.update(table="parties" if people else "items", name=name)
        return pick(["take {} off my list", "I don't need {} any more, delete it"], ["{} ko list se hata do"]).format(name), r, \
            [party] if people else [], [] if people else [item]
    r.update(table=table, format=rng.choice(["xlsx", "csv"]))
    return pick(["I need my {} as an {} file", "give me {} in {}"], ["{} ki {} file do"]).format(table, "excel" if r["format"] == "xlsx" else "csv"), r, [], []


def _books_unclear(rng, hi):
    party, (item, unit) = rng.choice(PARTIES), rng.choice(ITEMS)
    amt = rng.randint(50, 20000)
    k = rng.randint(0, 6)
    if k == 5:  # a plan, or something that did not happen: never an entry
        q = rng.randint(2, 50)
        return rng.choice(["{p} ko kal {q} {u} {i} dena hai", "{p} ne {q} {u} {i} ka order cancel kiya"] if hi else
                          ["planning to buy {q} {u} {i} next month", "{p} cancelled the order of {q} {u} {i}", "maybe {p} will take {q} {u} {i} tomorrow"]) \
            .format(p=party.lower(), q=q, u=unit, i=item), "Has that happened already, and at what rate?", [party], [item]
    if k == 6:  # two things in one sentence
        other = rng.choice([p for p in PARTIES if p != party])
        return ("{} ko 2 {} {} diya aur {} se {} mile" if hi else "sold 2 {1} {2} to {0} and got {4} from {3}").format(party.lower(), unit, item, other.lower(), amt), \
            "Those are two entries. Which one shall I write first?", [party, other], [item]
    if k == 0:
        return "{} {}".format(party.lower(), amt), \
            "Did you receive {a} from {p}, or pay {a} to {p}?".format(a=amt, p=party), [party], []
    if k == 1:
        return rng.choice(["sold {i} to {p}", "{p} ko {i} diya"]).format(i=item, p=party.lower()), \
            "How much {i} did you give {p}, and at what rate?".format(i=item, p=party), [party], [item]
    if k == 2:
        return item, "What do you want to do with {}: buy, sell, or check stock?".format(item), [], [item]
    if k == 3:
        q = rng.randint(2, 50)
        return "{} {} {}".format(q, unit, item), \
            "Did you buy or sell {} {} {}? With whom, and at what rate?".format(q, unit, item), [], [item]
    return rng.choice(["hello", "kya haal hai", "ok", "test", "hmm"]), \
        "What would you like to record: a sale, a purchase, a payment or an expense?", [], []


def books_user(today, items, parties, allowed, said):
    """The user message the app sends to books.PARSE_PROMPT."""
    return "Today: {}\nKnown items: {}\nKnown parties: {}\nAllowed actions: {}\n\nSaid: {}".format(
        today, ", ".join(items), ", ".join(parties), ", ".join(allowed), said)


def _known(rng, pool, must):
    extra = rng.sample([x for x in pool if x not in must], rng.randint(1, 4))
    out = list(must) + extra
    rng.shuffle(out)
    return out


def gen_books(rng, n, system):
    weights = [("sale", 20), ("purchase", 18), ("payment", 14), ("expense", 10), ("report", 10), ("stock", 6),
               ("add_item", 6), ("unclear", 9), ("transfer", 6), ("told", 10), ("back", 5), ("create_role", 2), ("grant", 2), ("revoke", 2), ("invite_user", 2),
               ("set_role", 1), ("add_column", 2), ("cancel", 4), ("edit", 6), ("edit_item", 4), ("add_party", 2),
               ("edit_party", 2), ("delete", 2), ("export", 2)]
    names = [a for a, w in weights for _ in range(w)]
    out = []
    while len(out) < n:
        action = rng.choice(names)
        hi = rng.random() < 0.45  # Hinglish
        today = datetime.date(2025, 1, 1) + datetime.timedelta(days=rng.randint(0, 600))
        parties, items = [], []
        if action in ("sale", "purchase"):
            said, reply, parties, items = _books_trade(rng, action, today, hi)
        elif action in ("told", "back"):
            said, reply, parties, items = (_books_told if action == "told" else _books_back)(rng, rng.choice(["sale", "purchase"]), hi)
        elif action == "transfer":
            said, reply, parties, items = _books_transfer(rng, hi)
        elif action == "payment":
            said, reply, parties, items = _books_payment(rng, hi)
        elif action == "expense":
            said, reply, parties, items = _books_expense(rng, hi)
        elif action == "stock":
            said, reply, parties, items = _books_stock(rng, hi)
        elif action == "report":
            said, reply, parties, items = _books_report(rng, today, hi)
        elif action == "add_item":
            said, reply, parties, items = _books_add_item(rng, hi)
        elif action == "unclear":
            said, question, parties, items = _books_unclear(rng, hi)
            reply = {"action": "unclear", "question": question}
        elif action in ("cancel", "edit", "edit_item", "add_party", "edit_party", "delete", "export"):
            said, reply, parties, items = _books_change(rng, action, hi)
        elif action == "add_column":
            said, reply = _books_add_column(rng, hi)
        else:
            said, reply = _books_admin(rng, action, hi)
        # most users may do everything; some only a few things (the action asked is always allowed here)
        allowed = ACTIONS if rng.random() < 0.7 else \
            [a for a in ACTIONS if a in (reply["action"], "unclear") or rng.random() < 0.5]
        user = books_user(_iso(today), _known(rng, [i for i, _ in ITEMS], items),
                          _known(rng, PARTIES, parties), allowed, said)
        out.append(example("books", system, user, reply, action=reply["action"], hinglish=hi))
    return out


def talk_books(rng, n, system, held):
    """Freely worded sentences in five languages (talk.py). held: for the test only."""
    out = []
    for said, reply, items, parties, today, meta in talk.generate(rng, n, held):
        allowed = ACTIONS if rng.random() < 0.7 else [a for a in ACTIONS if a in (reply["action"], "unclear") or rng.random() < 0.5]
        if reply["action"] != "unclear" and rng.random() < 0.02:  # something this person may not do
            allowed = [a for a in ACTIONS if a != reply["action"]]
            reply = {"action": "unclear", "question": "You are not allowed to do that. Shall I write something else?"}
        out.append(example("books", system, books_user(today, items, parties, allowed, said), reply, action=reply["action"], held=held, **meta))
    return out


def seed_books(system):
    return [example("books", system, books_user(ex["today"], ex["items"], ex["parties"], ACTIONS, ex["said"]),
                    ex["reply"], action=ex["reply"]["action"], seed=True) for ex in _src("books.json")["examples"]]


# ── understand ────────────────────────────────────────────────────────────────────────────────────────────────
CITIES = ["Pune", "Jaipur", "Kochi", "Lucknow", "Nagpur", "Indore", "Surat", "Mysuru", "Bhopal", "Guwahati",
          "London", "Nairobi", "Toronto", "Berlin", "Dubai"]
SOFTWARE = ["Python", "Node.js", "PostgreSQL", "Debian", "the Linux kernel", "Django", "PHP", "Drupal", "Rust",
            "Raspberry Pi OS", "Ollama", "MariaDB"]
HOWTO = ["reset a wifi router", "remove a stain from a cotton shirt", "grow tomatoes on a balcony",
         "make a strong password", "clean a laptop keyboard", "save water at home", "start composting at home"]
CHAT_ONLY = ["tell me a joke", "write a birthday wish for my sister", "how are you", "good night",
             "explain photosynthesis to a 10 year old", "say thank you in Tamil", "what is a noun"]
CALCS = ["what is 15% of 4200", "234 * 17", "sqrt of 1764", "convert 5 km to miles", "EMI on 8 lakh at 9% for 4 years",
         "2 lakh FD at 7% for 2 years, maturity?", "what is 3/8 as a percent"]


def understand_user(chat, q):
    """The user message the app sends to intent.UNDERSTAND_PROMPT. "Today:" varies by example (taken from the
    question's hash: deterministic), so the model reads the date instead of learning one."""
    h = int(hashlib.sha256((q + "|".join(chat)).encode()).hexdigest(), 16)
    today = "20{:02d}-{:02d}-{:02d}".format(25 + h % 4, 1 + (h >> 4) % 12, 1 + (h >> 8) % 28)
    return "Today: {}\nRecent chat:\n{}\n\nQuestion: {}".format(today, "\n".join(chat), q)


def _u(task, queries, use, answer, fresh):
    return {"task": task, "queries": queries, "use": use, "answer": answer, "fresh": fresh}


def gen_understand(rng, n, system):
    out = []
    noise = ["weather in Pune today", "what is 15% of 4200", "tell me a joke", "latest version of Django",
             "how to reset a wifi router", "gold price today"]
    while len(out) < n:
        k = rng.randint(0, 9)
        city, city2, sw = rng.choice(CITIES), rng.choice(CITIES), rng.choice(SOFTWARE)
        swn = sw.replace("the ", "")
        chat = []
        if k == 0:
            q = rng.choice(["weather in {c} today?", "{c} me aaj mausam kaisa hai", "is it hot in {c} right now"]).format(c=city)
            r = _u("Weather in {} today".format(city), ["{} weather today".format(city)], "web", "explanation", True)
        elif k == 1:
            chat = [rng.choice(["weather in {} today", "{} me aaj mausam kaisa hai"]).format(city)]
            if rng.random() < 0.5:
                q = rng.choice(["and tomorrow?", "kal ka?", "what about tomorrow"])
                r = _u("Weather in {} tomorrow".format(city), ["{} weather tomorrow".format(city)], "web", "explanation", True)
            else:
                q = rng.choice(["and {c}?", "what about {c}", "{c} ka?"]).format(c=city2)
                r = _u("Weather in {} today".format(city2), ["{} weather today".format(city2)], "web", "explanation", True)
        elif k == 2:
            q = rng.choice(["what is the latest version of {s}", "{s} latest version?", "newest {s} release"]).format(s=sw)
            r = _u("Latest version of {}".format(swn), ["{} latest stable version".format(swn)], "web", "explanation", True)
        elif k == 3:
            chat = ["what is the latest version of {}".format(sw)]
            q = rng.choice(["when does it reach end of life?", "is it still supported?", "what's new in it?"])
            if "end of life" in q:
                r = _u("End-of-life date of the latest {} version".format(swn),
                       ["{} latest version end of life date".format(swn)], "web", "explanation", True)
            elif "supported" in q:
                r = _u("Whether the latest {} version is still supported".format(swn),
                       ["{} latest version support status".format(swn)], "web", "yes_no", True)
            else:
                r = _u("New features in the latest {} version".format(swn),
                       ["{} latest version new features".format(swn)], "web", "list", True)
        elif k == 4:
            what = rng.choice(["gold", "silver", "petrol", "diesel"])
            q = rng.choice(["{w} price in {c} today", "aaj {c} me {w} ka rate", "how much is {w} in {c}"]).format(w=what, c=city)
            r = _u("{} price in {} today".format(what.capitalize(), city), ["{} price today {}".format(what, city)],
                   "web", "number", True)
        elif k == 5:
            t = rng.choice(HOWTO)
            q = rng.choice(["how to {}", "how do I {}", "{} kaise kare"]).format(t)
            r = _u("Steps to {}".format(t), ["how to {}".format(t)], "web", "explanation", False)
        elif k == 6:
            q = rng.choice(["best places to visit in {}", "{} me ghumne ki jagah", "top things to do in {}"]).format(city)
            r = _u("Places to visit in {}".format(city), ["{} best places to visit".format(city)], "web", "list", False)
        elif k == 7:
            q = rng.choice(CHAT_ONLY)
            r = _u(q[0].upper() + q[1:], [], "chat", "explanation", False)
        elif k == 8:
            q = rng.choice(CALCS)
            r = _u("Calculate: " + q, [], "calc", "number", False)
        else:
            topic = rng.choice(["leave policy", "refund rules", "office Wi-Fi password rules", "warranty terms",
                                "deployment checklist", "meeting notes from Monday"])
            q = rng.choice(["what does our {t} say?", "in my docs, explain the {t}", "check my files for the {t}"]).format(t=topic)
            r = _u("Summary of the user's {}".format(topic), [topic], "docs", "explanation", False)
        if not chat and rng.random() < 0.35:  # unrelated earlier questions: the subject must NOT carry over
            chat = rng.sample([x for x in noise if x.split()[0] not in q], rng.randint(1, 2))
        out.append(example("understand", system, understand_user(chat, q), r, use=r["use"]))
    return out


def seed_understand(system):
    return [example("understand", system, understand_user(ex["chat"], ex["q"]), ex["reply"], use=ex["reply"]["use"], seed=True)
            for ex in _src("understand.json")["examples"]]


def logged_understand(system, path=LOG_FILE):
    """Real examples the app logged (.data/understand.jsonl, private). Only replies that are valid JSON with a 'use'."""
    out = []
    if not os.path.isfile(path):
        return out
    for row in common.read_jsonl(path):
        msgs = [m for m in row.get("messages", []) if m.get("role") == "user"]
        reply = common.parse_json_reply(row.get("reply", ""))
        if not msgs or not reply or reply.get("use") not in ("web", "calc", "docs", "chat"):
            continue
        out.append(example("understand", system, msgs[-1]["content"], reply, use=reply["use"], logged=True))
    return out


# ── honest ────────────────────────────────────────────────────────────────────────────────────────────────────
def _ctx(blocks):
    """Same layout as rag.context(): "[1] (src)\\ntext" blocks."""
    return "\n\n".join("[{}] ({})\n{}".format(i + 1, src, text) for i, (src, text) in enumerate(blocks))


def honest_user(ctx, q):
    """Same as rag.build_messages()."""
    return "CONTEXT:\n{}\n\nQUESTION: {}".format(ctx, q)


def doc_chunks(rag, root):
    """(src, chunk) pairs of a docs folder or file, cut like the app's index (rag.chunks)."""
    paths = [root] if os.path.isfile(root) else sorted(os.path.join(r, f) for r, _, fs in os.walk(root) for f in fs)
    return [(os.path.relpath(p, root) if p != root else os.path.basename(p), c)
            for p in paths for c in rag.chunks(rag.read_file(p))]


def gen_honest(rng, system, distractors=()):
    """Seed documents (sources/honest.json); distractors = unrelated real chunks used as wrong context."""
    docs = _src("honest.json")["docs"]
    out = []
    for i, d in enumerate(docs):
        others = [x for j, x in enumerate(docs) if j != i]
        for qa in d["qa"]:
            if distractors:  # an unrelated chunk first, the answer second / only the unrelated chunk
                x = rng.choice(distractors)
                out.append(example("honest", system, honest_user(_ctx([x, (d["src"], d["text"])]), qa["q"]),
                                   qa["a"].replace("[1]", "[2]"), answerable=True))
                out.append(example("honest", system, honest_user(_ctx([rng.choice(distractors)]), qa["q"]), NOT_FOUND,
                                   answerable=False))
            # answer is in [1]
            out.append(example("honest", system, honest_user(_ctx([(d["src"], d["text"])]), qa["q"]), qa["a"], answerable=True))
            # answer is in [2], [1] is another document: cite the right one
            o = rng.choice(others)
            out.append(example("honest", system, honest_user(_ctx([(o["src"], o["text"]), (d["src"], d["text"])]), qa["q"]),
                               qa["a"].replace("[1]", "[2]"), answerable=True))
            # only an unrelated document: say so
            o = rng.choice(others)
            out.append(example("honest", system, honest_user(_ctx([(o["src"], o["text"])]), qa["q"]), NOT_FOUND,
                               answerable=False))
        for q in d["not_in"]:  # related document, but the answer is not there
            out.append(example("honest", system, honest_user(_ctx([(d["src"], d["text"])]), q), NOT_FOUND, answerable=False))
    return out


def _words(s):
    return set(w for w in re.findall(r"[a-z0-9]+", s.lower()) if len(w) > 3)


def from_eval_sets(system, rag, private=False):
    """tests/eval/*.json questions with a matching chunk of their docs (rag.chunks: no embeddings needed).
    Reference answer = the sentence holding the fact; eval/compare.py scores facts, not wording."""
    files = sorted(glob.glob(os.path.join(common.ROOT, "tests", "eval", "*.json")))
    if private:
        files += sorted(glob.glob(os.path.join(common.ROOT, "tests", "eval", "private", "*.json")))
    out = []
    for path in files:
        with open(path, encoding="utf8") as f:
            spec = json.load(f)
        chunks = doc_chunks(rag, os.path.join(common.ROOT, spec.get("docs", "docs/examples")))
        if not chunks:
            continue
        for item in spec["questions"]:
            q = item["q"]
            ranked = sorted(chunks, key=lambda sc: -len(_words(q) & _words(sc[1])))
            if item.get("unanswerable"):
                out.append(example("honest", system, honest_user(_ctx([ranked[0]]), q), NOT_FOUND,
                                   answerable=False, eval_set=os.path.basename(path)))
                continue
            groups = item.get("facts") or []
            hit = next((sc for sc in ranked if groups and all(any(w.lower() in sc[1].lower() for w in g) for g in groups)), None)
            if not hit:
                continue
            first = groups[0]
            line = next((s for s in re.split(r"(?<=[.!?])\s+|\n", hit[1]) if any(w.lower() in s.lower() for w in first)), "")
            answer = (line.strip(" -*#|") + " [1]") if line else "[1]"
            out.append(example("honest", system, honest_user(_ctx([hit]), q), answer, answerable=True, facts=groups,
                               eval_set=os.path.basename(path)))
    return out


# ── build ─────────────────────────────────────────────────────────────────────────────────────────────────────
def split(rng, rows, val_frac):
    rows = list(rows)
    rng.shuffle(rows)
    k = int(math.ceil(len(rows) * val_frac)) if rows else 0
    return rows[k:], rows[:k]


def dedupe(rows):
    seen, out = set(), []
    for r in rows:
        key = (r["skill"], r["messages"][1]["content"])
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


def _asked(row):
    """What was said, without the names and the date around it: the same sentence with another shop list is still the same sentence."""
    said = row["messages"][1]["content"].split("\nSaid: ")[-1]
    return row["skill"], re.sub(r"\s+", " ", said.split("\n")[-1] if row["meta"].get("mini") else said).strip().lower()


def mini(rng, rows, log=print):
    """Lean examples → what the mini model gets and answers, written by the app's own functions (books.mini_user). The shop gets more names
    than the sentence needs, so that the model meets those that only look alike. Left out: what code decides now (may this person do it?)."""
    books, gujarati = common.app_module("books"), common.app_module("gujarati")
    parts = [re.match(r"(?s)Today: (.*?)\nKnown items: (.*?)\nKnown parties: (.*?)\nAllowed actions: (.*?)\n\nSaid: (.*)", r["messages"][1]["content"]).groups() for r in rows]
    names = lambda s: [x for x in s.split(", ") if x]  # noqa: E731
    pools = [sorted({n for p in parts for n in names(p[k])}) for k in (1, 2)]
    system, out, lost = books.PARSE_PROMPT_MINI, [], 0
    for r, (day, items, parties, _, said) in zip(rows, parts):
        reply = json.loads(r["messages"][2]["content"])
        if str(reply.get("question") or "").startswith("You are not allowed"):
            continue
        shop = []
        for own, pool in ((names(items), pools[0]), (names(parties), pools[1])):
            taken = {gujarati.latin_text(n).lower() for n in own}
            shop.append(own + [n for n in rng.sample(pool, min(len(pool), 25)) if gujarati.latin_text(n).lower() not in taken and not any(gujarati.same_goods(n, o) for o in own)])
        text, shown = books.mini_user(said, shop[0], shop[1], datetime.date.fromisoformat(day))
        if reply["action"] in ("sale", "purchase", "payment", "expense"):
            if reply.pop("date", None) and not books._day_meant(said, datetime.date.fromisoformat(day))[0]:
                reply["date"] = "?"  # the day is worked out by code; where it can't ("gai klae"), the app asks which day it was
        reply = {k: gujarati.latin_text(v.translate(gujarati._DIGITS)) if isinstance(v, str) else v for k, v in reply.items()}
        heard = text.lower()
        if any(reply.get(k) and reply[k] not in shown and reply[k].lower() not in heard for k in ("item", "party")):
            lost += 1  # nothing in the text leads to this name: learning it would be learning to guess
            continue
        out.append(dict(r, meta=dict(r["meta"], mini=True), messages=[
            {"role": "system", "content": system}, {"role": "user", "content": text},
            {"role": "assistant", "content": json.dumps(reply, ensure_ascii=False, separators=(",", ":"))}]))
    log("mini: {} of {} examples kept, {} without a way to the name".format(len(out), len(rows), lost))
    return out


def unseen(val, train):
    """Held-out examples whose sentence is not in the training data. Otherwise the score says how well it remembers."""
    known = {_asked(r) for r in train}
    return [r for r in val if _asked(r) not in known]


def build(skills=None, out_dir=common.DATA_OUT, seed=42, scale=1.0, val_frac=0.1, prompts=None, use_logs=True,
          private_evals=False, evals_in_train=False, log=print, lean=False, small=False):
    """Write train.jsonl + val.jsonl; returns {skill: (train, val)}. prompts overrides the app's (tests only)."""
    skills = skills or common.SKILLS
    prompts = dict(common.system_prompts(), **(prompts or {}))
    lean = lean or small
    if lean:  # the books only, a one-line prompt and answers without spaces: a smaller model learns it, and answers sooner
        skills = ["books"]
        prompts["books"] = common.app_constant("books", "PARSE_PROMPT_LEAN") or prompts.get("books")
    train, val, counts = [], [], {}
    for skill in skills:
        system = prompts.get(skill)
        if not system:
            mod, const = common.PROMPTS[skill]
            log("WARNING: skip '{}': {}.{} not found in pi-server/{}.py yet".format(skill, mod, const, mod))
            continue
        rng = random.Random("{}-{}".format(seed, skill))  # one stream per skill: adding a skill changes no other
        n = max(1, int(BASE_COUNTS.get(skill, 0) * scale))
        extra_train, extra_val = [], []
        if skill == "formula":
            calc = common.app_module("calc")
            rows = seed_formula(system, calc) + gen_formula(rng, n, system, calc)
        elif skill == "books":
            rows = seed_books(system) + gen_books(rng, n, system)
            talk_rng = random.Random("{}-talk".format(seed))
            extra_train = talk_books(talk_rng, max(60, int(TALK_COUNTS[0] * scale)), system, False)
            extra_val = talk_books(talk_rng, max(30, int(TALK_COUNTS[1] * scale)), system, True)
        elif skill == "understand":
            rows = seed_understand(system) + gen_understand(rng, n, system)
            if use_logs:
                extra_train = logged_understand(system)  # real questions: train only (val stays reproducible)
        else:
            rag = common.app_module("rag")
            rows = gen_honest(rng, system, doc_chunks(rag, os.path.join(common.ROOT, "docs", "examples")))
            ev = from_eval_sets(system, rag, private_evals)
            # The app's eval questions stay out of training by default, so `make eval` / `make fit` stay fair.
            if evals_in_train:
                rows += ev
            else:
                extra_val = ev
        if small:
            rows, extra_train, extra_val = (mini(rng, x, log) for x in (rows, extra_train, extra_val))
        tr, va = split(rng, dedupe(rows), val_frac)
        tr = dedupe(tr + extra_train)
        va = unseen(dedupe(va + extra_val), tr)
        if lean:
            for r in tr + va:
                r["messages"][2]["content"] = json.dumps(json.loads(r["messages"][2]["content"]), ensure_ascii=False, separators=(",", ":"))
        tr = tr * REPEAT.get(skill, 1)  # few examples next to thousands of book sentences: the first model lost 6 points here
        for i, r in enumerate(tr):
            r["id"] = "{}-train-{}".format(skill, i)
        for i, r in enumerate(va):
            r["id"] = "{}-val-{}".format(skill, i)
        train += tr
        val += va
        counts[skill] = (len(tr), len(va))
    rng = random.Random(seed)
    rng.shuffle(train)  # mixed skills in each batch
    common.write_jsonl(os.path.join(out_dir, "train.jsonl"), train)
    common.write_jsonl(os.path.join(out_dir, "val.jsonl"), val)
    return counts


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--skills", default=",".join(common.SKILLS), help="comma list: " + ",".join(common.SKILLS))
    ap.add_argument("--out", default=common.DATA_OUT, help="output folder (default model/data/out)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--scale", type=float, default=1.0, help="x generated examples (0.1 = quick test)")
    ap.add_argument("--val", type=float, default=0.1, help="share held out for eval/compare.py")
    ap.add_argument("--no-logs", action="store_true", help="ignore .data/understand.jsonl (real chats)")
    ap.add_argument("--private-evals", action="store_true", help="also use tests/eval/private/*.json")
    ap.add_argument("--evals-in-train", action="store_true", help="train on tests/eval questions too (makes make eval unfair)")
    ap.add_argument("--lean", action="store_true", help="the books only, with a one-line prompt and short answers: for a small, fast model (name it …-lean)")
    ap.add_argument("--mini", action="store_true", help="like --lean with a third of the tokens: days, rights and spelling are left to the app (name it …-mini)")
    a = ap.parse_args()
    skills = [s.strip() for s in a.skills.split(",") if s.strip()]
    bad = [s for s in skills if s not in common.SKILLS]
    if bad:
        ap.error("unknown skill(s): " + ", ".join(bad))
    os.umask(0o077)  # may contain private chat logs
    counts = build(skills, a.out, a.seed, a.scale, a.val, use_logs=not a.no_logs, private_evals=a.private_evals,
                   evals_in_train=a.evals_in_train, lean=a.lean, small=a.mini)
    print("\n{:<12} {:>7} {:>6}".format("skill", "train", "val"))
    for s, (t, v) in counts.items():
        print("{:<12} {:>7} {:>6}".format(s, t, v))
    print("{:<12} {:>7} {:>6}".format("total", sum(t for t, _ in counts.values()), sum(v for _, v in counts.values())))
    print("\nWrote", os.path.join(a.out, "train.jsonl"), "and val.jsonl")
    if not counts:
        sys.exit("No skill had its app prompt: nothing to train.")


if __name__ == "__main__":
    main()
