"""Exact maths in code, never by the model: small models get arithmetic wrong.

answer(q, previous_questions) → {"answer": markdown, "kind": ...} or None, in ~0 ms, no model:
  - money: FD / simple and compound interest, loan EMI, SIP; amounts like ₹50,00,000, 50 lakh, 50L, 2 cr, 10k
    (follow-ups such as "per month?" or "50 lakh, not 50 litres" reuse the earlier question's numbers)
  - percent: "15% of 2000", "30 is what % of 200", "increase 500 by 10%", "18% GST on 1000", "20% off 1500",
    "percentage change from 80 to 100"
  - arithmetic: "what is (12+3)^2 / 5", "sqrt(144) + 2 times 3", "5!"
  - equations in x: "solve 2x + 3 = 11", "x^2 - 5x + 6 = 0"
Word problems ("a train goes 120 km in 1.5 hours…"): the model writes the formula as JSON (WORD_PROBLEM_PROMPT),
evaluate() computes it, word_problem_answer() shows formula and exact result.
"""
import ast, json, math, operator, re

# ── numbers ──────────────────────────────────────────────────────────────────────────────────────────────────
_MONEY_UNITS = [(r"crores?|cr", 1e7), (r"lakhs?|lakhas?|lacs?|lac", 1e5), (r"thousand|k", 1e3),
                (r"millions?|mn", 1e6), (r"billions?|bn", 1e9)]
_NUM = r"(\d[\d,]*(?:\.\d+)?|\.\d+)"
_RATE = re.compile(_NUM + r"\s*(?:%|percent\b|per\s*cent\b|pc\b)", re.I)
_YEARS = re.compile(_NUM + r"\s*(?:-\s*)?(?:years?|yrs?|y)\b", re.I)
_MONTHS = re.compile(_NUM + r"\s*(?:-\s*)?(?:months?|mons?|mths?|mo)\b", re.I)
_CURRENCY = r"(?:₹|rs\.?|inr|rupees?|\$|usd|€|eur|£)"
_AMOUNT = re.compile(r"(?P<cur>" + _CURRENCY + r")?\s*" + _NUM +
                     r"\s*(?P<unit>" + "|".join(u for u, _ in _MONEY_UNITS) + r"|l)?\b(?!\s*(?:%|percent|per\s*cent))",
                     re.I)

FINANCE = re.compile(r"(?i)\b(fd|fds|fixed\s+deposits?|deposits?|interest|invest(?:ed|ing|ment)?|maturity|"
                     r"compound(?:ed|ing)?|simple\s+interest|principal|returns?|emi|loans?|mortgage|sip|"
                     r"savings?|p\.?a\.?|per\s+annum)\b")
_EMI = re.compile(r"(?i)\b(emi|loans?|mortgage|borrow(?:ed|ing)?)\b")
_SIP = re.compile(r"(?i)\b(sip|systematic\s+investment|every\s+month\s+invest|invest\w*\s+\S+\s+(?:per|every|a)\s+month|"
                  r"monthly\s+invest\w*)\b")
_SIMPLE = re.compile(r"(?i)\bsimple\s+interest\b|\bsi\b")
_COMPOUND = re.compile(r"(?i)\bcompound(?:ed|ing)?\b|\bci\b|\bcumulative\b")
_FREQ = [(r"monthly|every\s+month", 12), (r"quarterly|every\s+quarter|every\s+3\s+months", 4),
         (r"half[-\s]?yearly|semi[-\s]?annual(?:ly)?|every\s+6\s+months", 2), (r"daily|every\s+day", 365),
         (r"yearly|annually|every\s+year", 1)]
# what the user wants to see: "per month?", "how much yearly"
_ASK_MONTH = re.compile(r"(?i)\b(per\s+month|a\s+month|monthly|each\s+month|every\s+month|month)\b")
_ASK_YEAR = re.compile(r"(?i)\b(per\s+year|a\s+year|yearly|annual(?:ly)?|each\s+year|every\s+year|per\s+annum|year)\b")
_ASK_DAY = re.compile(r"(?i)\b(per\s+day|a\s+day|daily|each\s+day)\b")
# "6.75% annual interest", "8% p.a.": describes the rate, not what to show
_RATE_DESC = re.compile(r"(?i)(%|percent|per\s*cent)\s*(?:annual(?:ly)?|p\.?\s*a\.?|per\s+annum|a\s+year|per\s+year|"
                        r"yearly|annual\s+interest)")
_INDIAN = re.compile(r"(?i)₹|\brs\.?\b|\binr\b|rupee|lakh|lakha|\blacs?\b|crore|\bcr\b|\bfd\b|\bemi\b|\bsip\b|\b\d+\s*l\b")


def _num(s):
    return float(s.replace(",", ""))


def fmt(x, indian=False, decimals=2):
    """1234567.5 → '12,34,567.50' (Indian) or '1,234,567.50'; whole numbers without decimals."""
    neg, x = x < 0, abs(x)
    x = round(x, decimals)
    whole, frac = divmod(x, 1)
    whole = int(whole)
    frac_s = f"{x:.{decimals}f}".split(".")[1] if decimals and round(frac, decimals) else ""
    s = str(whole)
    if indian and len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = ",".join(re.findall(r"\d{1,2}", head[::-1]))[::-1]
        s = head + "," + tail
    elif not indian:
        s = f"{whole:,}"
    return ("-" if neg else "") + s + ("." + frac_s if frac_s else "")


def number(x):
    """A result for display: up to 10 significant digits, no float noise (0.1+0.2 → 0.3)."""
    if isinstance(x, int):
        return f"{x:,}" if abs(x) < 10 ** 30 else f"{x:.6e}"
    if math.isnan(x) or math.isinf(x):
        return str(x)
    if x == int(x) and abs(x) < 1e15:
        return f"{int(x):,}"
    if abs(x) >= 1e15 or abs(x) < 1e-6:
        return f"{x:.6e}"
    return f"{float(f'{x:.10g}'):,}".rstrip("0").rstrip(".") if "." in f"{float(f'{x:.10g}')}" else f"{x:,}"


# ── money: FD / interest, EMI, SIP ─────────────────────────────────────────────────────────────────────────────
def money_params(q):
    """What a sentence says about money: principal, rate, years/months, kind, what to show."""
    p = {}
    text = q
    m = _RATE.search(text)
    if m:
        p["rate"] = _num(m[1])
    masked = _RATE.sub(" ", text)
    y = _YEARS.search(masked)
    mo = _MONTHS.search(masked)
    if y:
        p["years"] = _num(y[1])
    elif mo:
        p["years"] = _num(mo[1]) / 12
    masked = _YEARS.sub(" ", _MONTHS.sub(" ", masked))
    finance = bool(FINANCE.search(q))
    for a in _AMOUNT.finditer(masked):
        unit = (a["unit"] or "").lower()
        val = _num(a[2])
        if unit == "l" and not (finance or a["cur"] or "rate" in p):
            continue  # "50L" is litres unless the sentence is about money
        mult = 1e5 if unit == "l" else next((v for u, v in _MONEY_UNITS if re.fullmatch(u, unit)), 1)
        if not (a["cur"] or unit or val >= 1000):
            continue  # bare small numbers ("in 2 parts") are not amounts
        p["principal"] = val * mult
        p["money_unit"] = bool(a["cur"] or unit)
        break
    if _EMI.search(q):
        p["kind"] = "emi"
    elif _SIP.search(q):
        p["kind"] = "sip"
    elif finance:
        p["kind"] = "deposit"
    elif p.pop("money_unit", False) and "rate" in p and ("years" in p or _ASK_YEAR.search(q) or _ASK_MONTH.search(q)):
        p["kind"] = "deposit"  # "10 lakh at 7% for 2 years"
    p.pop("money_unit", None)
    if _SIMPLE.search(q):
        p["method"] = "simple"
    elif _COMPOUND.search(q):
        p["method"] = "compound"
    for pat, n in _FREQ:
        if re.search(r"(?i)\b(?:compounded\s+|compounding\s+)?(?:" + pat + r")\s+compound", q) or \
                re.search(r"(?i)compound(?:ed|ing)?\s+(?:" + pat + r")", q):
            p["freq"] = n
            break
    ask = _RATE_DESC.sub("%", q)
    if _ASK_MONTH.search(ask):
        p["ask"] = "month"
    elif _ASK_DAY.search(ask):
        p["ask"] = "day"
    elif _ASK_YEAR.search(ask):
        p["ask"] = "year"
    p["indian"] = bool(_INDIAN.search(q))
    return p


_FOLLOW = re.compile(r"(?i)^\W*(?:and|ok(?:ay)?|so|then|what\s+about|how\s+about|per|for|in|with|if|not|no|i\s+mean|"
                     r"monthly|yearly|daily|quarterly|how\s+much)\b|\b(it|that|this|same|above|previous|not)\b")


def _merged(q, previous):
    """This question's numbers, the missing ones filled from the last money question(s) of the chat."""
    p = money_params(q)
    if p.get("kind") and "principal" in p and "rate" in p:
        return p
    adds = any(k in p for k in ("principal", "rate", "years", "method", "freq"))
    if not (adds or (("ask" in p or _FOLLOW.search(q)) and len(q.split()) <= 5)) or len(q) > 400:
        return p
    merged, used = dict(p), False
    for prev in reversed(previous[-4:]):
        pp = money_params(prev)
        if not (pp.get("kind") or ("rate" in pp and "principal" in pp)):
            continue
        for k, v in pp.items():
            if k == "indian":
                merged["indian"] = merged.get("indian") or v
            elif k not in merged:
                merged[k] = v
                used = True
        if merged.get("kind") and "principal" in merged and "rate" in merged:
            break
    merged["followup"] = used
    return merged


def _deposit(p):
    P, R, T, ind = p["principal"], p["rate"], p.get("years") or 1, p["indian"]
    cur = "₹" if ind else ""
    f = lambda x: cur + fmt(x, ind)
    t_note = "" if p.get("years") else " (1 year assumed: add the period, e.g. \"for 3 years\", for another one)"
    T_s = number(T)
    simple_year = P * R / 100
    simple_total = simple_year * T
    lines = [f"**{f(P)} at {number(R)}% a year, for {T_s} year{'s' if T != 1 else ''}**{t_note}", ""]
    ask = p.get("ask") or "year"
    method = p.get("method")
    if method != "compound":
        head = {"month": f"**{f(simple_year / 12)} a month**", "day": f"**{f(simple_year / 365)} a day**",
                "year": f"**{f(simple_year)} a year**"}[ask]
        lines += [f"Simple interest (interest paid out, principal stays {f(P)}): {head}",
                  f"- Formula: Interest = P × R × T ÷ 100 = {fmt(P, ind)} × {number(R)} × {T_s} ÷ 100 = **{f(simple_total)}**",
                  f"- Per year {f(simple_year)} · per month {f(simple_year / 12)} · per day {f(simple_year / 365)}",
                  f"- After {T_s} year{'s' if T != 1 else ''}: {f(P + simple_total)}"]
    if method != "simple":
        n = p.get("freq") or (4 if p["kind"] == "deposit" and method is None else 1)
        nname = {1: "yearly", 2: "half-yearly", 4: "quarterly", 12: "monthly", 365: "daily"}.get(n, f"{n}× a year")
        A = P * (1 + R / (100 * n)) ** (n * T)
        first = P * ((1 + R / (100 * n)) ** n - 1)
        eff = ((1 + R / (100 * n)) ** n - 1) * 100
        why = " (cumulative FD: Indian banks add interest every quarter)" if n == 4 and method is None else ""
        lines += ([""] if lines[-1] else []) + [f"Compound interest, added {nname}{why}:",
                  f"- Formula: A = P × (1 + R ÷ (100 × n))^(n × T) = {fmt(P, ind)} × (1 + {number(R)} ÷ {100 * n})^{number(n * T)}"
                  f" = **{f(A)}**",
                  f"- Interest earned: **{f(A - P)}** (first year {f(first)}, about {f(first / 12)} a month)",
                  f"- Effective yearly rate: {eff:.2f}%"]
    lines += ["", "_Before tax (interest is taxable; banks may deduct TDS). Monthly-payout FDs pay a slightly lower "
                  "monthly rate than this. Calculated exactly by code._"]
    return "\n".join(lines)


def _emi(p):
    P, R, ind = p["principal"], p["rate"], p["indian"]
    if not p.get("years"):
        return None
    cur = "₹" if ind else ""
    f = lambda x: cur + fmt(x, ind)
    n = round(p["years"] * 12)
    i = R / 12 / 100
    emi = P / n if i == 0 else P * i * (1 + i) ** n / ((1 + i) ** n - 1)
    total = emi * n
    return "\n".join([
        f"**Loan {f(P)} at {number(R)}% a year for {n} months: EMI {f(emi)} a month**", "",
        f"- Formula: EMI = P × r × (1 + r)^n ÷ ((1 + r)^n − 1), r = {number(R)} ÷ 12 ÷ 100 = {i:.6f}, n = {n}",
        f"- Total paid: {f(total)} · total interest: **{f(total - P)}**", "",
        "_Reducing-balance EMI, as banks calculate it; processing fees not included. Calculated exactly by code._"])


def _sip(p):
    P, R, ind = p["principal"], p["rate"], p["indian"]
    if not p.get("years"):
        return None
    cur = "₹" if ind else ""
    f = lambda x: cur + fmt(x, ind)
    n = round(p["years"] * 12)
    i = R / 12 / 100
    fv = P * n if i == 0 else P * ((1 + i) ** n - 1) / i * (1 + i)
    return "\n".join([
        f"**SIP {f(P)} a month for {n} months at {number(R)}% a year: about {f(fv)}**", "",
        f"- Formula: FV = P × ((1 + r)^n − 1) ÷ r × (1 + r), r = {number(R)} ÷ 12 ÷ 100, n = {n}",
        f"- You invest {f(P * n)} · estimated gain **{f(fv - P * n)}**", "",
        "_Assumes the same return every month; market returns are not guaranteed. Calculated exactly by code._"])


_NOT_A_SUM = re.compile(r"(?i)\b(which|best|compare|highest|lowest|latest|current|today|news|vs)\b")
_A_SUM = re.compile(r"(?i)\b(calculate|how\s+much|how\s+many|kitna|interest|maturity|emi|returns?|per\s+month|monthly|"
                    r"yearly|per\s+year|earn|get)\b")


def money(q, previous=()):
    if _NOT_A_SUM.search(q) and not _A_SUM.search(q):
        return None  # "which bank has the best FD rate today?": a web question, not a sum
    p = _merged(q, list(previous))
    if not (p.get("kind") and "principal" in p and "rate" in p):
        return None
    if not 0 < p["rate"] <= 100 or p["principal"] <= 0 or (p.get("years") or 1) > 100:
        return None
    text = {"emi": _emi, "sip": _sip}.get(p["kind"], _deposit)(p)
    if not text:
        return None
    return {"answer": text, "kind": p["kind"], "followup": p.get("followup", False)}


# ── percent ───────────────────────────────────────────────────────────────────────────────────────────────────
_N = r"(-?\d[\d,]*(?:\.\d+)?)"
_P = r"\s*(?:%|percent|per\s*cent)"


def percent(q):
    s = q.replace("₹", "").strip()
    m = re.search(r"(?i)(?:what\s+(?:is\s+)?(?:the\s+)?)?percent(?:age)?\s+change\s+(?:from\s+)?" + _N + r"\s+to\s+" + _N, s)
    if m:
        a, b = _num(m[1]), _num(m[2])
        if a:
            ch = (b - a) / a * 100
            return f"**{number(round(ch, 4))}%** {'increase' if ch >= 0 else 'decrease'}\n\n- Formula: (new − old) ÷ old × 100 = ({number(b)} − {number(a)}) ÷ {number(a)} × 100"
    m = re.search(r"(?i)" + _N + _P + r"\s+(gst|vat|tax)\s+(?:on|for)\s+" + _N, s) or \
        re.search(r"(?i)(gst|vat|tax)\s+(?:of\s+)?" + _N + _P + r"\s+(?:on|for)\s+" + _N, s)
    if m:
        g = m.groups()
        rate, amt = (_num(g[0]), _num(g[2])) if g[0][0].isdigit() or g[0][0] == "-" else (_num(g[1]), _num(g[2]))
        tax = amt * rate / 100
        return (f"**Total {number(round(amt + tax, 2))}** ({number(rate)}% tax = {number(round(tax, 2))})\n\n"
                f"- Formula: tax = amount × rate ÷ 100 = {number(amt)} × {number(rate)} ÷ 100; total = amount + tax")
    m = re.search(r"(?i)" + _N + _P + r"\s+(?:off|discount)\s+(?:on\s+)?" + _N, s) or \
        re.search(r"(?i)discount\s+(?:of\s+)?" + _N + _P + r"\s+on\s+" + _N, s)
    if m:
        rate, amt = _num(m[1]), _num(m[2])
        off = amt * rate / 100
        return (f"**You pay {number(round(amt - off, 2))}** (you save {number(round(off, 2))})\n\n"
                f"- Formula: price − price × discount ÷ 100 = {number(amt)} − {number(amt)} × {number(rate)} ÷ 100")
    m = re.search(r"(?i)(increase|decrease|raise|reduce|add|subtract)\s+" + _N + r"\s+by\s+" + _N + _P, s)
    if m:
        up = m[1].lower() in ("increase", "raise", "add")
        a, r = _num(m[2]), _num(m[3])
        out = a * (1 + r / 100) if up else a * (1 - r / 100)
        return (f"**{number(round(out, 6))}**\n\n- Formula: {number(a)} × (1 {'+' if up else '−'} {number(r)} ÷ 100)")
    m = re.search(r"(?i)" + _N + r"\s+is\s+what\s+(?:%|percent(?:age)?)\s+of\s+" + _N, s) or \
        re.search(r"(?i)what\s+(?:%|percent(?:age)?)\s+(?:of\s+" + _N + r"\s+is\s+" + _N + r"|is\s+" + _N + r"\s+of\s+" + _N + ")", s) or \
        re.search(r"(?i)" + _N + r"\s+(?:out\s+of|of)\s+" + _N + r"\s+(?:in|as\s+a?)\s*(?:%|percent(?:age)?)", s)
    if m:
        g = [x for x in m.groups() if x is not None]
        part, whole = (_num(g[0]), _num(g[1]))
        if "what" in m[0].lower() and re.search(r"(?i)of\s+" + re.escape(g[0]) + r"\s+is", m[0]):
            part, whole = _num(g[1]), _num(g[0])
        if whole:
            return f"**{number(round(part / whole * 100, 6))}%**\n\n- Formula: part ÷ whole × 100 = {number(part)} ÷ {number(whole)} × 100"
    m = re.search(r"(?i)" + _N + _P + r"\s+of\s+" + _N, s)
    if m:
        r, a = _num(m[1]), _num(m[2])
        return f"**{number(round(a * r / 100, 10))}**\n\n- Formula: {number(a)} × {number(r)} ÷ 100"
    return None


# ── arithmetic: a safe evaluator (no eval(): only numbers, + − × ÷ ^ and maths functions) ─────────────────────────
_FUNCS = {"sqrt": math.sqrt, "cbrt": lambda x: math.copysign(abs(x) ** (1 / 3), x), "sin": math.sin, "cos": math.cos,
          "tan": math.tan, "asin": math.asin, "acos": math.acos, "atan": math.atan, "log": math.log10,
          "log10": math.log10, "log2": math.log2, "ln": math.log, "exp": math.exp, "abs": abs, "round": round,
          "floor": math.floor, "ceil": math.ceil, "factorial": None, "radians": math.radians, "degrees": math.degrees}
_CONSTS = {"pi": math.pi, "e": math.e, "π": math.pi}
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}


def _fact(x):
    if x != int(x) or x < 0 or x > 170:
        raise ValueError("factorial needs a whole number 0-170")
    return math.factorial(int(x))


def evaluate(expr, x=None):
    """Value of an arithmetic expression; ValueError when it is not one (or too big to compute safely)."""
    expr = normalize(expr)
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError:
        raise ValueError("not an expression")

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.Name):
            if n.id == "x" and x is not None:
                return x
            if n.id in _CONSTS:
                return _CONSTS[n.id]
            raise ValueError(f"unknown name {n.id}")
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            v = ev(n.operand)
            return -v if isinstance(n.op, ast.USub) else v
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow):
                if abs(b) > 1000 or (abs(a) > 1e6 and abs(b) > 50):
                    raise ValueError("number too big")
                if a < 0 and b != int(b):
                    raise ValueError("no real result")
            if isinstance(n.op, (ast.Div, ast.FloorDiv, ast.Mod)) and b == 0:
                raise ValueError("division by zero")
            return _OPS[type(n.op)](a, b)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FUNCS and not n.keywords:
            args = [ev(a) for a in n.args]
            if n.func.id == "factorial":
                return _fact(*args)
            try:
                return _FUNCS[n.func.id](*args)
            except (TypeError, OverflowError):
                raise ValueError("bad function call")
        raise ValueError("not allowed")

    try:
        v = ev(tree)
    except (ArithmeticError, TypeError) as e:
        raise ValueError(str(e))
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        raise ValueError("no finite result")
    return v


_WORDS = [(r"\bmultiplied\s+by\b|\btimes\b|\binto\b", "*"), (r"\bdivided\s+by\b|\bover\b", "/"),
          (r"\bplus\b|\badded\s+to\b", "+"), (r"\bminus\b|\bless\b", "-"), (r"\bmod(?:ulo)?\b", "%"),
          (r"\bto\s+the\s+power\s+(?:of\s+)?|\braised\s+to\s+(?:the\s+power\s+(?:of\s+)?)?|\bpower\s+of\b", "**"),
          (r"\bsquared\b", "**2"), (r"\bcubed\b", "**3"),
          (r"\bsquare\s+root\s+of\s+(\d[\d.]*)", r"sqrt(\1)"), (r"\bcube\s+root\s+of\s+(\d[\d.]*)", r"cbrt(\1)")]


def normalize(expr):
    """'2 × 3 ÷ 4', '2^3', '5!', '2x', '(1)(2)' → Python syntax."""
    s = expr.replace("×", "*").replace("÷", "/").replace("−", "-").replace("^", "**").replace("√", "sqrt")
    s = re.sub(r"(\d),(?=\d{2,3}\b)", r"\1", s)  # 1,000 and 50,00,000
    s = re.sub(r"(\d+(?:\.\d+)?|\))\s*!", r"factorial(\1)", s)
    if "=" not in s:  # no equation: "2 x 3" is times
        s = re.sub(r"(?<=[\d)])\s*[xX]\s*(?=[\d(])", "*", s)
    s = re.sub(r"(\d|\))\s*(?=[a-zA-Z(πx])", r"\1*", s)  # 2x → 2*x, 2(3) → 2*(3), 2pi → 2*pi
    s = re.sub(r"\)\s*(?=\d)", ")*", s)
    s = re.sub(r"\bx\s*(?=\()", "x*", s)
    s = re.sub(r"(?<![\w.])(sqrt|cbrt|sin|cos|tan|log|ln|exp|abs)\s*\*\s*\(", r"\1(", s)
    s = re.sub(r"(?<![\w.])(sqrt|cbrt|sin|cos|tan|log|ln|exp|abs)\s*\*?\s*(\d+(?:\.\d+)?)", r"\1(\2)", s)
    return s


_LEAD = re.compile(r"(?i)^[\s?¿\"']*(?:please\s+)?(?:what\s+is|what's|whats|calculate|compute|evaluate|find|solve|work\s+out|"
                   r"how\s+much\s+is|tell\s+me|can\s+you\s+(?:calculate|solve|tell\s+me))?\s*(?:the\s+)?(?:value\s+of\s+)?")
_EXPR_CHARS = re.compile(r"^[\d\s.+\-*/%()^×÷−√!,πx]*$|^[\d\s.+\-*/%()^×÷−√!,a-z]*$", re.I)


def arithmetic(q):
    """'what is 23 * 45 + 12?', 'sqrt(144) + 2 times 3' → the exact result, or None for anything else."""
    s = _LEAD.sub("", q.strip()).strip().rstrip("?.= ").strip()
    if not s or "=" in s:
        return None
    for pat, rep in _WORDS:
        s = re.sub(r"(?i)" + pat, rep, s)
    s = s.strip()
    words = re.findall(r"[a-zA-Z]+", s)
    if any(w.lower() not in _FUNCS and w.lower() not in _CONSTS and w.lower() not in ("x", "of") for w in words):
        return None
    if not re.search(r"\d", s) or not (re.search(r"[\d)]\s*([+\-*/%^×÷x]|\*\*)\s*[\d(a-z√]", s, re.I) or
                                        re.search(r"[a-z√]\s*\(|√|\d\s*!", s, re.I)):
        return None
    s = re.sub(r"(?i)\bof\b", "*", s)
    try:
        v = evaluate(s)
    except ValueError:
        return None
    shown = normalize(s).replace("**", "^").replace("*", " × ").replace("/", " ÷ ")
    shown = re.sub(r"\s+", " ", shown).strip()
    return f"**{number(v)}**\n\n- {shown} = {number(v)}"


# ── equations in x ────────────────────────────────────────────────────────────────────────────────────────────
def equation(q):
    """'solve 2x + 3 = 11', 'x^2 - 5x + 6 = 0' (linear or quadratic in x) → the solutions, exactly checked."""
    s = _LEAD.sub("", q.strip()).strip().rstrip("?.! ")
    s = re.sub(r"(?i)\s*(?:for\s+x|,?\s*find\s+x|what\s+is\s+x)\s*$", "", s)
    if s.count("=") != 1 or not re.search(r"\bx\b|\dx\b|x\^|x\*\*", s):
        return None
    if re.search(r"[a-wyzA-WYZ]{2,}", re.sub(r"\b(sqrt|pi)\b", "", s)):
        return None
    lhs, rhs = s.split("=")
    f = lambda x: evaluate(f"({lhs}) - ({rhs})", x)
    try:
        c = f(0)
        a = (f(1) + f(-1) - 2 * c) / 2
        b = (f(1) - f(-1)) / 2
        for t in (2.5, -3.7, 10):  # really linear / quadratic?
            if not math.isclose(f(t), a * t * t + b * t + c, rel_tol=1e-9, abs_tol=1e-9):
                return None
    except (ValueError, ZeroDivisionError):
        return None
    eq = re.sub(r"\s+", " ", s.replace("**", "^").replace("*", "")).strip()
    if abs(a) < 1e-12:
        if abs(b) < 1e-12:
            return f"**{'Every x is a solution' if abs(c) < 1e-12 else 'No solution'}** ({eq})"
        x = -c / b
        return f"**x = {number(round(x, 10))}**\n\n- {eq} → {number(b)}x + {number(c)} = 0 → x = −({number(c)}) ÷ {number(b)}\n- Check: putting x = {number(round(x, 10))} back in gives 0 ✓"
    d = b * b - 4 * a * c
    head = (f"{eq} → {number(a)}x² + {number(b)}x + {number(c)} = 0\n"
            f"- Formula: x = (−b ± √(b² − 4ac)) ÷ 2a, with b² − 4ac = {number(round(d, 10))}")
    if d < -1e-12:
        re_, im = -b / (2 * a), math.sqrt(-d) / (2 * abs(a))
        return f"**No real solution** (x = {number(round(re_, 10))} ± {number(round(im, 10))}i)\n\n- {head}"
    r = math.sqrt(max(d, 0))
    x1, x2 = (-b + r) / (2 * a), (-b - r) / (2 * a)
    sol = f"x = {number(round(x1, 10))}" if abs(d) < 1e-12 else f"x = {number(round(x1, 10))} or x = {number(round(x2, 10))}"
    return f"**{sol}**\n\n- {head}"


# ── word problems: the model writes the formula, code computes it ──────────────────────────────────────────────
_MATH_CUE = re.compile(r"(?i)\b(calculate|compute|solve|how\s+(?:much|many|long|far|fast)|total|average|mean|sum|"
                       r"speed|distance|area|volume|perimeter|circumference|radius|diameter|profit|loss|cost|price|"
                       r"ratio|percent(?:age)?|interest|rate|per|each|share|split|divide|km|kg|litres?|liters?|"
                       r"hours?|minutes?|seconds?|meters?|metres?|cm|mm|units?|formula|equation)\b")

WORD_PROBLEM_PROMPT = (
    "You turn a math word problem into ONE formula. Do not calculate anything yourself. Reply ONLY with JSON: "
    '{"formula": "<the formula in words and symbols, e.g. speed = distance / time>", '
    '"expression": "<the same formula with the numbers from the question: digits, + - * / ** ( ), sqrt(), pi only>", '
    '"unit": "<unit of the answer, or empty>", "answer_is": "<what the number means, a few words>"} '
    "If the question is not a calculation, reply {\"expression\": \"\"}.")


WORD_PROBLEM_SCHEMA = {"type": "object", "required": ["formula", "expression", "unit", "answer_is"], "properties": {
    "formula": {"type": "string"}, "expression": {"type": "string"}, "unit": {"type": "string"},
    "answer_is": {"type": "string"}}}


def is_word_problem(q):
    """Two or more numbers and a maths word: worth asking the model for a formula."""
    return len(re.findall(r"\d+(?:\.\d+)?", q)) >= 2 and bool(_MATH_CUE.search(q)) and len(q) <= 600


def word_problem_answer(model_reply):
    """The model's JSON → markdown with the exactly computed value, or None if it is not a usable formula."""
    try:
        m = re.search(r"\{.*\}", model_reply or "", re.S)
        d = json.loads(m[0]) if m else {}
    except ValueError:
        return None
    expr = str(d.get("expression") or "").strip()
    if not expr or len(expr) > 300 or re.search(r"[a-wyzA-WYZ_]{2,}", re.sub(r"\b(sqrt|pi|cbrt|log|ln|exp|abs)\b", "", expr)):
        return None
    try:
        v = evaluate(expr)
    except ValueError:
        return None
    unit = str(d.get("unit") or "").strip()[:30]
    what = str(d.get("answer_is") or "").strip()[:80]
    formula = str(d.get("formula") or "").strip()[:200]
    if re.search(r"\d", what) or (unit and unit.lower() in what.lower()):
        what = ""  # "80 km/h" as the label: the headline says it already
    if not unit and re.search(r"(?i)percent|%|\*\s*100\b", formula + " " + expr + " " + what):
        unit = "%"
    shown = re.sub(r"\s+", " ", normalize(expr).replace("**", "^").replace("*", " × ").replace("/", " ÷ ")).strip()
    shown_v = number(round(v, 6)) if isinstance(v, float) else number(v)
    lines = [f"**{shown_v}{unit if unit == '%' else (' ' + unit if unit else '')}**{f' ({what})' if what else ''}", ""]
    if formula:
        lines.append(f"- Formula: {formula}")
    lines += [f"- Calculation: {shown} = {number(v)}", "",
              "_The formula was set up by the AI, the number computed exactly by code: check the formula fits your question._"]
    return "\n".join(lines)


# ── entry point ───────────────────────────────────────────────────────────────────────────────────────────────
def answer(q, previous=()):
    """Exact answer for a maths / money question, or None (then the normal model path runs)."""
    q = (q or "").strip()
    if not q or len(q) > 600:
        return None
    try:
        own_money = bool(money_params(q).get("kind"))
        if own_money:  # "50 lakh FD at 7%": money first
            r = money(q, previous)
            if r:
                return r
        for kind, fn in (("equation", equation), ("percent", percent), ("arithmetic", arithmetic)):
            text = fn(q)  # plain maths: never mixed with an earlier money question
            if text:
                return {"answer": text + ("\n\n_Calculated exactly by code._" if "by code" not in text else ""),
                        "kind": kind, "followup": False}
        if not own_money:  # "per month?", "50 lakh not 50 litres": the earlier money question's numbers
            return money(q, previous)
    except (ValueError, ArithmeticError, OverflowError, RecursionError):
        return None
    return None
