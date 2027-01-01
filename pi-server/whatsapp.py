"""Messages for WhatsApp: a bill, a quotation or a reminder, in three languages. The page opens WhatsApp with the message ready and a
person presses send there. Nothing is sent from here, and no WhatsApp account or paid service is needed."""
import re

MOST = 25  # items written out in one message
SAY = {
    "en": {"dear": "Hello {},", "bill": "Bill {}, {}", "back": "Credit note {}, {}", "quote": "Quotation {}, {}", "less": "less {}%", "more": "and {} more", "gst": "GST: {}", "total": "Total: {}",
           "cash": "Paid in cash.", "bank": "Paid by bank / UPI.", "credit": "To be paid: {}", "gave": "Given back: {}", "off": "Taken off your balance: {}", "upi": "UPI ID: {}", "valid": "Valid until {}.",
           "due": "{} is still to be paid at our shop, as on {}.", "paid": "If you have paid already, please ignore this message.", "thanks": "Thank you."},
    "gu": {"dear": "નમસ્તે {},", "bill": "બિલ {}, {}", "back": "ક્રેડિટ નોટ {}, {}", "quote": "કોટેશન {}, {}", "less": "{}% છૂટ", "more": "અને બીજી {} વસ્તુ", "gst": "GST: {}", "total": "કુલ: {}",
           "cash": "રોકડા મળ્યા.", "bank": "બેંક / UPI થી મળ્યા.", "credit": "ચૂકવવાના બાકી: {}", "gave": "પાછા આપ્યા: {}", "off": "તમારા બાકીમાંથી ઓછા કર્યા: {}", "upi": "UPI ID: {}", "valid": "{} સુધી માન્ય.",
           "due": "{} પ્રમાણે અમારી દુકાને તમારા {} ચૂકવવાના બાકી છે.", "paid": "જો તમે ચૂકવી દીધા હોય તો આ મેસેજ ધ્યાનમાં ન લેશો.", "thanks": "આભાર."},
    "hi": {"dear": "नमस्ते {},", "bill": "बिल {}, {}", "back": "क्रेडिट नोट {}, {}", "quote": "कोटेशन {}, {}", "less": "{}% छूट", "more": "और {} सामान", "gst": "GST: {}", "total": "कुल: {}",
           "cash": "नकद मिले।", "bank": "बैंक / UPI से मिले।", "credit": "देना बाकी: {}", "gave": "वापस दिए: {}", "off": "आपके बकाया से घटाए: {}", "upi": "UPI ID: {}", "valid": "{} तक मान्य।",
           "due": "{} तक हमारी दुकान पर आपके {} देना बाकी है।", "paid": "अगर आपने दे दिए हैं तो इस संदेश पर ध्यान न दें।", "thanks": "धन्यवाद।"}}


def number(phone):
    """A phone number the way WhatsApp wants it (919876543210), or "" when it can't be one. Ten digits are an Indian mobile."""
    said = str(phone or "").strip()
    d = re.sub(r"\D", "", said)
    if said.startswith("+") or d.startswith("00"):
        d = d[2:] if d.startswith("00") else d
        return d if 8 <= len(d) <= 15 and d[0] != "0" and not (d.startswith("91") and not re.fullmatch(r"91[6-9]\d{9}", d)) else ""
    d = re.sub(r"^(?:0|91)(?=[6-9]\d{9}$)", "", d)
    return "91" + d if re.fullmatch(r"[6-9]\d{9}", d) else ""


def _plain(s):
    return re.sub(r"[*_~`\s]+", " ", str(s or "")).strip()  # * and _ make letters bold in WhatsApp


def _thanks(t, v):
    return [t["thanks"], _plain(v["shop"]["name"])]


def about(v):
    """books.invoice() or quotes.sheet() → {"phone", "text": {language: message}}."""
    import books
    m, out = books.money, {}
    for lang, t in SAY.items():
        kind = "quote" if v.get("quote") else "back" if v["back"] else "bill"
        rows = [t["dear"].format(_plain(v["party"]["name"])), "", "*" + t[kind].format(v["no"], books.day_s(v["date"])) + "*"]
        for x in v["lines"][:MOST]:
            rows.append(f"• {_plain(x['item'])}: {books.qty_s(x['qty'])} {_plain(x['unit'])} × {m(x['rate'])}" + (", " + t["less"].format(books.fmt(x["disc"])) if x["disc"] else "") + f" = {m(x['amount'])}")
        if len(v["lines"]) > MOST:
            rows.append("• " + t["more"].format(len(v["lines"]) - MOST))
        if v["gst"] > 0:
            rows.append(t["gst"].format(m(v["gst"])))
        rows.append("*" + t["total"].format(m(v["total"])) + "*")
        if kind == "quote":
            rows.append(t["valid"].format(books.day_s(v["valid"])))
        elif kind == "back":
            rows.append(t["off" if v["paid"] == "credit" else "gave"].format(m(v["total"])))
        else:
            rows.append(t[v["paid"]].format(m(v["total"])))
            if v["paid"] == "credit" and v["shop"]["upi"]:
                rows.append(t["upi"].format(v["shop"]["upi"]))
        if v["note"]:
            rows.append(_plain(v["note"]))
        out[lang] = "\n".join(rows + [""] + [x for x in _thanks(t, v) if x])
    return {"phone": number(v["party"]["phone"]), "name": v["party"]["name"], "text": out}


def due(con, party, user):
    """A reminder for somebody who owes money."""
    import books
    if "reports.view" not in books.perms_of(user):
        raise PermissionError("You don't have permission to see balances. Ask the owner.")
    p = books._same(con, "parties", party, "customer or supplier")
    owed = books.balance_of(con, p["id"])
    if owed <= 0.005:
        raise ValueError(f"{p['name']} owes you nothing.")
    me, out = books.shop(con), {}
    for lang, t in SAY.items():
        words = (books.money(owed), books.day_s(books.today())) if lang == "en" else (books.day_s(books.today()), books.money(owed))
        out[lang] = "\n".join([t["dear"].format(_plain(p["name"])), "", t["due"].format(*words)] + ([t["upi"].format(me["upi"])] if me["upi"] else []) + [t["paid"], ""] + [x for x in _thanks(t, {"shop": me}) if x])
    return {"phone": number(p["phone"]), "name": p["name"], "text": out}


def ready(con, ask, user):
    """What the page asks for: {"kind": "bill" / "quote" / "due", "id" or "party"}."""
    import books
    kind, i = ask.get("kind"), ask.get("id")
    if kind == "due":
        return due(con, str(ask.get("party") or ""), user)
    if kind not in ("bill", "quote") or not isinstance(i, int) or isinstance(i, bool):
        raise ValueError("Which bill?")
    return about(books.invoice(con, i, user) if kind == "bill" else books.quotes.sheet(con, i, user))
