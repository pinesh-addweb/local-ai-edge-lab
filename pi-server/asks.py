"""Questions that cross two things: "how much did I sell to Gita this month", "top customers", "rent kitna diya is mahine",
"સૌથી વધુ શું વેચાયું". Read by rules: names and dates come from the shop's own lists and the calendar, never from a model, and a question
with a word nobody knows gets a question back. An answer about the whole shop when one person was asked for is a wrong answer."""
import calendar, datetime, re

import gujarati

_L = r"(?<![\w\u0a80-\u0aff])(?:"
_R = r")(?![\w\u0a80-\u0aff])"
G = "[\u0a80-\u0aff]*"


def _rx(s):
    return re.compile(_L + s + _R)


SELL = _rx(r"sold|sell|sells|selling|sales?|bech\w*|bik\w{1,3}|bikri|vech\w*|વેચ" + G)
BUY = _rx(r"bought|buys?|buying|purchase[sd]?|kh?ari+d\w*|khareed\w*|ખરીદ" + G + r"|took|take|liya|liye|li|lidh\w*|લીધ" + G)
SPEND = _rx(r"expenses?|spent|spend|spending|kh?arch\w*|ખર્ચ" + G + "|ખરચ" + G)
PAY = _rx(r"pay|paid|pays|payments?|paisa|paise|paiso|chukavni|diya|diye|di|aapy\w*|apy\w*|aavya|bhary\w*|mila|mile|મળ્ય" + G + "|પૈસા|ચૂકવ" + G + "|આપ્ય" + G + "|ભર્ય" + G)
MOST = _rx(r"top|best|most|highest|biggest|largest|sabse|sauthi|sau ?thi|zyada|jyada|vadhu|vadhare|સૌથી|વધુ|વધારે")
ASK = _rx(r"how|did|does|has|what|which|who|whom|when|show|total|list|tell|give|kitn[aei]|ketl\w*|kya|kaun|kaunsa|kaunsi|kisne|kisko|kis|kon|kone|kayi|kai|kaya|su|shu|batao|batavo|bata|"
          r"કેટલ" + G + "|કોણ" + G + "|કોને|કઈ|કયા|કયો|કયું|શું|બતાવો|કુલ")
NOUN = _rx(r"sales?|purchases|expenses?|payments|bikri|vechan|વેચાણ|kharidi|ખરીદી|kh?arch[aeo]?|kharcho|ખર્ચ|ખર્ચો|ખરચો")
WHO = _rx(r"who|whom|customers?|buyers?|suppliers?|people|person|kisne|kisko|kis|kaun|kon|kone|grahak\w*|gharak\w*|vepari\w*|કોણ" + G + "|કોને|ગ્રાહક" + G + "|વેપારી" + G)
SUPPLIER = _rx(r"suppliers?|vendors?")
COMPARE = _rx(r"compared?|vs|versus|than|sarkhamni|સરખામણી")
NOT_THIS = _rx(r"cancel\w*|delete|edit|change|update|export|excel|csv|file|import|invoice|staff|user|role|permissions?|allow|let|add|column|field|create|make|quotation|quote|radd?|"
               r"return\w*|wapas|pach\w*|પાછ" + G + "|રદ|stock|batch|expiry|price|rate|bhav|ભાવ|balance|baki|baaki|બાકી|udhaa?r\w*|ઉધાર|owes?")
_MADE = r"kama(?:ya|yi|ye|i|ni)|earn(?:ed|ings?)|કમાણી|કમાયા|કમાયો"  # "kitna kamaya" is the profit
EARNED = _rx(r"profit|nafo|munafa|fayda|નફો|gst|જીએસટી|" + _MADE)
OURS = _rx(r"i|we|maine|humne|hamne|me|ame|apne|aapne|મેં|અમે|આપણે")
FROM = r"\s*(?:se|thi|mathi|pase ?thi|પાસેથી|થી|માંથી)"
_DAYS_BACK = _rx(r"(?:last|past|pichh?l[ei]|chhella|chella|છેલ્લા)\s+(\d{1,3})\s+(days?|din|divas|દિવસ" + G + r"|weeks?|hafte|months?|mahin[ae]|મહિના)" + "")
_TOP = re.compile(r"\btop\s+(\d{1,2})\b")
_NEAR = ((r"today|aaj|aaje|aajn[aeiou]|આજ|આજે|આજન" + G, "today"), (r"yesterday|kal|gai ?ka+le?|ગઈ ?કાલ" + G, "yesterday"),
         (r"(?:this|is|aa|આ) (?:week|hafte|athvadiy\w*|અઠવાડિય" + G + ")", "week"), (r"(?:last|past|pichh?l[ei]|gaya|ગયા) (?:week|hafte|athvadiy\w*|અઠવાડિય" + G + ")", "last week"),
         (r"(?:this|is|aa|આ) (?:month|mahin\w*|મહિન" + G + ")", "month"), (r"(?:last|past|pichh?l[ei]|gaya|ગયા) (?:month|mahin\w*|મહિન" + G + ")", "last month"),
         (r"(?:this|is|aa|આ) (?:year|saal|varsh\w*|વર્ષ" + G + ")", "year"), (r"(?:last|past|pichh?l[ei]|gaya|ગયા) (?:year|saal|varsh\w*|વર્ષ" + G + ")", "last year"))
_LOOSE_TIME = _rx(r"since|before|after|between|until|till|week|month|year|quarter|hafte|mahin\w*|saal|athvadiy\w*|varsh\w*|diwali|મહિન" + G + "|વર્ષ" + G + "|અઠવાડિય" + G)

# words that may stand in a question without changing its answer
_FILL = set("""a an the my our me i we us you please of in on for from to by with at and or is was were are did do does has have had been so far all much many money amount value worth goods things thing stuff
any item items product products customer customers supplier suppliers people person name names shop list report summary details total number qty quantity now right business
ka ki ke ko ne se hai he hain tha thi the ho hua hui hue gaya gayi kul maal mal saman samaan vastu cheez chij mujhe mera meri mere hamara humara hamne humne maine apna apni batao bata dikhao kar karo de do dijiye
e no ni nu na ma par thi chhe che chhu hatu hato hati thayu thayo thai gayu kul batavo aapo apo mane maru mari amaru amari ame apne aapne rupiya rupaye rupees rs
થયું થયો થઈ છે હતું હતો હતી માલ વસ્તુ કુલ બતાવો આપો મને મારું મારી અમારું અમે મેં આપણે નો ની નું ના ને માં એ રૂપિયા રોકડા
cash bank credit upi running low day book daybook report today light lait bill hisab hisaab flow hand much not yet overall current entry entries history statement going doing good loss account net gross""".split())


_STRANGE = "I don't know \"{}\" in your books. Check the name, or ask like: \"sales to Ramesh this month\"."


def _cut(rx, s):
    m = re.compile(_L + rx + _R).search(s) if isinstance(rx, str) else rx.search(s)
    return (m, s[:m.start()] + " " + s[m.end():]) if m else (None, s)


def spans(text, day_meant, month, now=None):
    """The periods a question names → ([(from, to), …], the text without them); (None, text) when it names one that is not understood."""
    s, now, one, out = " " + re.sub(r"\s+", " ", text.lower().translate(gujarati._DIGITS)) + " ", now or datetime.date.today(), datetime.timedelta(days=1), []
    first, monday = now.replace(day=1), now - now.weekday() * one
    year = now.replace(month=4, day=1, year=now.year - (now.month < 4))  # the Indian financial year
    near = {"today": (now, now), "yesterday": (now - one, now - one), "week": (monday, now), "last week": (monday - 7 * one, monday - one), "month": (first, now),
            "last month": ((first - one).replace(day=1), first - one), "year": (year, now), "last year": (year.replace(year=year.year - 1), year - one)}
    m, s = _cut(_DAYS_BACK, s)
    if m:
        n, unit = int(m[1]), m[2]
        out.append((now - (n * (30 if unit[0] in "mમ" else 7 if unit[0] in "wh" else 1) - 1) * one, now))
    for rx, key in _NEAR:
        m, s = _cut(rx, s)
        if m:
            out.append(near[key])
    if not out and re.search(r"\d", _TOP.sub(" ", s)):
        day, rest = day_meant(s)
        if day is False:
            return None, s
        if day:
            out, s = [(datetime.date.fromisoformat(day),) * 2], rest
    for m in list(re.finditer(r"[a-z\u0a80-\u0aff]+", s)):
        before = s[:m.start()].split()[-1:] or [""]
        n = month(m[0]) if len(m[0]) > 3 or before[0] in ("in", "of", "for", "during") else None
        if n:
            y = now.year - (n > now.month)
            out.append((datetime.date(y, n, 1), min(now, datetime.date(y, n, calendar.monthrange(y, n)[1]))))
            s = s.replace(m[0], " ", 1)
    if _LOOSE_TIME.search(s):
        return None, s
    return [(a.isoformat(), b.isoformat()) for a, b in out], s


def _items(s, text, items, all_names):
    """The items a question names, by their own name or any common word for them (chawal, ચોખા)."""
    found = all_names(s, items)
    if found:
        return found
    said = gujarati.goods_in(text)
    return [i for i in items if said & gujarati.goods_in(i)] if said else all_names(gujarati.names_in(text, items).lower(), items)


def read(said, items, parties, categories, tools):
    """→ (action or None, question or None). (None, None): not such a question, the other rules read it.
    tools: the functions of books.py this needs (all_names, day_meant, month, side, spent_on)."""
    low = " " + re.sub(r"\s+", " ", re.sub(r"[?!,;:\"]|\.(?!\d)", " ", said.lower().replace("'s", " ").replace("’s", " "))) + " "
    earned = EARNED.search(low)  # profit and GST are counted for the whole shop, for any days
    cost = tools["spent_on"](low) or next((c for c in categories if re.search(_L + re.escape(c.lower()) + _R, low)), None)
    if NOT_THIS.search(EARNED.sub(" ", low)) or not (earned or cost or ASK.search(low) or NOUN.search(low) or MOST.search(low)):
        return None, None
    sell, buy, spend, pay, most = (rx.search(low) for rx in (SELL, BUY, SPEND, PAY, MOST))
    if not (sell or buy or spend or pay or most or earned or cost):
        return None, None
    when, rest = spans(low, tools["day_meant"], tools["month"])
    top = _TOP.search(rest)
    if re.search(r"\d", _TOP.sub(" ", rest)):
        return None, None  # a number: an entry, not a question
    odd_days = when is None or bool(when) and tools["period"](low) is False  # "in december": the plain report rules don't know these days
    people = sorted(set(tools["all_names"](gujarati.names_in(low, parties).lower(), parties)))
    goods = _items(low, low, items, tools["all_names"])
    a = {"action": "report"}
    if earned:
        if people or goods or not odd_days and not re.search(_MADE, low):
            return None, None
        a["kind"] = "gst" if earned[0] in ("gst", "જીએસટી") else "profit"
    elif spend or cost and (when or ASK.search(low)) and not sell and not buy and not people and not most:
        if not cost and (people or goods):
            return None, "I can't split expenses that way. Ask like: \"rent this month\" or \"expenses last month\"."
        if not cost and not odd_days:
            return None, None
        a.update(kind="expenses", **({"category": cost} if cost else {}))
        goods = []
    elif sell or buy or most and (WHO.search(low) or ASK.search(low) or re.search(r"\bitems?\b|\bproducts?\b", low)):
        if not (people or goods or most or odd_days or len(when or []) > 1):
            new = re.search(r"\b(?:to|from)\s+([a-z]{3,})\s*$", rest)  # "how much did I sell to Suresh"
            return None, _STRANGE.format(new[1].title()) if ASK.search(low) and new and unknown(new[1]) else None
        who = people[0] if people else ""
        name = re.escape(who.lower())
        if who and sell and not buy:  # "did Kumar sell": his sale is our purchase
            theirs = re.search(r"\b(?:did|does|has)\s+" + name + r"\s+(?:sell|sold)\b|" + name + r"\s+(?:has\s+)?sold\b", low)
            theirs = theirs or re.search(name + r"\s+ne\b.*\bbech", low) and tools["side"](who) == "purchase"
            kind = "purchases" if theirs else "sales"
        elif who and buy and not sell:  # "did Gita buy": a sale of ours; "bought from Kumar": a purchase
            from_them = OURS.search(low) or re.search(r"\bfrom\s+" + name, low) or re.search(name + FROM + r"(?![\w\u0a80-\u0aff])", low) or tools["side"](who) == "purchase"
            kind = "purchases" if from_them else "sales"
        elif buy and not sell:
            kind = "sales" if most and WHO.search(low) and not OURS.search(low) and not SUPPLIER.search(low) else "purchases"
        else:
            kind = "purchases" if SUPPLIER.search(low) else "sales"
        a["kind"] = kind
        if most and not who and (WHO.search(low) or goods):
            a["by"] = "party"
        elif goods and not who:
            a["by"] = "party"
    elif pay and (when or not people):
        if goods or cost:
            return None, None
        if not people and not NOUN.search(low):
            return None, None
        a["kind"] = "payments"
    else:
        return None, None
    if len(people) > 1:
        return None, "One person at a time, please: \"sales to " + people[0] + " this month\"."
    if len(goods) > 1:
        return None, "Which item: " + " / ".join(goods[:4]) + "?"
    if when is None or len(when) > 2:
        return None, "Which days? Ask like: \"this month\", \"last week\", \"in december\" or \"on 12 dec\"."
    strange = unknown(EARNED.sub(" ", rest), people + goods + ([a["category"]] if a.get("category") else []))
    if strange:
        return None, _STRANGE.format(strange[0])
    a.update({"party": people[0]} if people else {}, **({"item": goods[0]} if goods else {}))
    a["from"], a["to"] = when[0] if when else ("0001-01-01", datetime.date.today().isoformat())
    if len(when) == 2:
        a["vs_from"], a["vs_to"] = when[1]
    if top:
        a["top"] = int(top[1])
    return a, None


def unknown(text, names=()):
    """Words of a question that no rule knows: a person who is not in the books, a thing we can't count by."""
    s = text.lower()
    for n in names:
        s = s.replace(n.lower(), " ")
        words = s.split()
        for size in (3, 2, 1):  # કુમાર ટ્રેડર્સ પાસેથી, ગીતાએ
            for i in range(len(words) - size + 1):
                part = " ".join(words[i:i + size])
                if "\0" not in part and gujarati.names_in(part, [n]) != part:
                    words[i:i + size] = ["\0"] * size
        s = " ".join(words)
    out = []
    for w in re.findall(r"[a-z\u0a80-\u0aff]+", s):
        if len(w) < 2 or w in _FILL or any(rx.fullmatch(w) for rx in (SELL, BUY, SPEND, PAY, MOST, ASK, NOUN, WHO, SUPPLIER, COMPARE, OURS)) or \
                gujarati.norm(w) in gujarati._LEX or gujarati.goods_in(w) or gujarati.spent_on(w):
            continue
        out.append(w)
    return out


def _period(day_s, a, pre=""):
    f, t = a[pre + "from"], a[pre + "to"]
    return "all so far" if f == "0001-01-01" else day_s(f) if f == t else f"{day_s(f)} to {day_s(t)}"


def _rows(con, a, pre=""):
    """(name, unit, qty, total) per item, or per person; the whole sum is what the rows add up to."""
    by = "p.name" if a.get("by") == "party" else "i.name"
    sql = f"SELECT {by} name, i.unit, SUM(t.qty) q, SUM(t.total) tot FROM {a['kind']} t JOIN items i ON i.id = t.item_id JOIN parties p ON p.id = t.party_id WHERE t.date BETWEEN ? AND ?"
    args = [a[pre + "from"], a[pre + "to"]]
    for key, col in (("party", "p.name"), ("item", "i.name")):
        if a.get(key):
            sql += f" AND {col} = ? COLLATE NOCASE"
            args.append(a[key])
    return con.execute(sql + f" GROUP BY {by} ORDER BY tot DESC, {by}", args).fetchall()


def answer(con, a, money, qty_s, day_s, same_cost):
    """The answer to read()'s question, in the same words as the other reports."""
    period = _period(day_s, a)
    if a["kind"] == "payments":
        sums, lines = {"received": 0, "paid": 0}, []
        for r in con.execute("SELECT y.date, y.direction, y.amount, y.mode, p.name FROM payments y JOIN parties p ON p.id = y.party_id WHERE y.date BETWEEN ? AND ? "
                             "ORDER BY y.date DESC, y.id DESC", (a["from"], a["to"])):
            if not a.get("party") or r["name"].lower() == a["party"].lower():
                sums[r["direction"]] += r["amount"]
                lines.append(f"- {day_s(r['date'])}, {r['name']} {'paid you' if r['direction'] == 'received' else 'was paid'}: {money(r['amount'])}")
        return "\n".join([f"💵 **Payments{', ' + a['party'] if a.get('party') else ''}** ({period})", f"- **Received: {money(sums['received'])}**", f"- **Paid: {money(sums['paid'])}**"] +
                         (lines[:20] or ["Nothing in this period."]) + ([f"_and {len(lines) - 20} more_"] if len(lines) > 20 else []))
    if a["kind"] == "expenses":
        rows = [r for r in con.execute("SELECT date, category, amount FROM expenses WHERE date BETWEEN ? AND ? ORDER BY date DESC, id DESC", (a["from"], a["to"])) if same_cost(r["category"], a["category"])]
        return "\n".join([f"🧾 **{a['category'].capitalize()}** ({period}): **{money(sum(r['amount'] for r in rows))}**"] +
                         ([f"- {day_s(r['date'])}: {money(r['amount'])}" for r in rows[:20]] or ["Nothing in this period."]))
    sale = a["kind"] == "sales"
    head = ("💰 **Sales" if sale else "🛒 **Purchases") + (f" of {a['item']}" if a.get("item") else "") + ((" to " if sale else " from ") + a["party"] if a.get("party") else "") + "**"
    parts = []
    for pre in ("", "vs_") if a.get("vs_from") else ("",):
        rows = _rows(con, a, pre)
        total = sum(r["tot"] for r in rows)
        count = f", {qty_s(sum(r['q'] for r in rows))} {rows[0]['unit']}" if a.get("item") and rows else ""
        lines = [f"- {r['name']}: {qty_s(r['q'])} {r['unit']} = {money(r['tot'])}" if a.get("by") != "party" or a.get("item") else f"- {r['name']}: {money(r['tot'])}" for r in rows if r["q"] or r["tot"]]
        parts.append((total, [f"{head} ({_period(day_s, a, pre)}): **{money(total)}**{count}"] + (lines[:a.get("top") or 20] or ["Nothing in this period."])))
    if len(parts) == 1:
        return "\n".join(parts[0][1])
    diff = parts[0][0] - parts[1][0]
    than = f"The first is **{money(abs(diff))} {'more' if diff > 0 else 'less'}**." if diff else "Both are the same."
    return "\n".join(parts[0][1] + [""] + parts[1][1] + ["", than])
