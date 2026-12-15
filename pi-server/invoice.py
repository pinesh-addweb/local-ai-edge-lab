"""One invoice as a page to print or save as PDF (Ctrl+P). Everything is escaped; the numbers come from books.invoice()."""
from html import escape as e

import books
from ledger import r2

ONES = ("", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen",
        "Sixteen", "Seventeen", "Eighteen", "Nineteen")
TENS = ("", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety")


def _small(n):
    return ((ONES[n // 100] + " Hundred ") if n >= 100 else "") + (ONES[n % 100] if n % 100 < 20 else (TENS[n % 100 // 10] + " " + ONES[n % 10]).strip())


def in_words(amount):
    """1234.5 → Rupees One Thousand Two Hundred Thirty Four and Fifty Paise Only (lakh and crore, as in India)."""
    paise = int(round(amount * 100))
    n, p, out = paise // 100, paise % 100, []
    if n >= 10 ** 7:
        crore = n // 10 ** 7
        out.append((in_words(crore)[7:-5] if crore > 999 else _small(crore).strip()) + " Crore")
    for size, word, top in ((10 ** 5, "Lakh", 100), (1000, "Thousand", 100)):
        if n // size % top:
            out.append(_small(n // size % top).strip() + " " + word)
    if n % 1000:
        out.append(_small(n % 1000).strip())
    return "Rupees " + (" ".join(out) or "Zero") + (f" and {_small(p).strip()} Paise" if p else "") + " Only"


def page(v):
    """books.invoice() → HTML."""
    m, tax = books.money, v["gst"] > 0
    title = "Credit note" if v["back"] else "Tax invoice" if v["shop"]["gstin"] else "Invoice"
    shop, to = v["shop"], v["party"]
    lines = "".join(f"<tr><td>{n}</td><td>{e(x['item'])}{'<small>HSN ' + e(x['hsn']) + '</small>' if x['hsn'] else ''}</td><td class=n>{books.qty_s(x['qty'])} {e(x['unit'])}</td>"
                    f"<td class=n>{m(x['rate'])}</td>" + (f"<td class=n>{m(x['amount'])}</td><td class=n>{books.fmt(x['gst_rate'])}%</td>" if tax else "")
                    + f"<td class=n>{m(x['total'])}</td></tr>" for n, x in enumerate(v["lines"], 1))
    half = r2(v["gst"] / 2)
    sums = [("Amount", v["amount"])] + ([("IGST", v["gst"])] if v["away"] else [("CGST", half), ("SGST", r2(v["gst"] - half))]) if tax else []
    paid = {"cash": "Paid in cash", "bank": "Paid by bank / UPI", "credit": "To be paid"}[v["paid"]]
    if v["back"]:
        paid = {"cash": "Given back in cash", "bank": "Given back by bank / UPI", "credit": "Taken off your balance"}[v["paid"]]
    br = lambda *x: "<br>".join(e(t) for t in x if t)  # noqa: E731
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} {e(v['no'])}</title><link rel="stylesheet" href="/ui.css"><style>
body{{display:block;height:auto;overflow:auto;background:#f4f4f6;color:#1c1c1f;color-scheme:light;font-size:13px;line-height:1.5;margin:0;padding:24px 12px}}
main{{display:block;max-width:720px;margin:0 auto;background:#fff;padding:36px;border-radius:10px;overflow:visible}}
h1{{font-size:20px;margin:0;letter-spacing:-.02em}}h2{{font-size:13px;margin:0 0 2px;color:#6b6b73;font-weight:550}}
.row{{display:flex;justify-content:space-between;gap:24px;margin-bottom:24px}}.r{{text-align:right}}
table{{width:100%;border-collapse:collapse}}th{{text-align:left;font-weight:550;color:#6b6b73;font-size:12px}}th,td{{padding:8px 6px;border-bottom:1px solid #e6e6ea;vertical-align:top}}
.n{{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}}td small{{display:block;color:#6b6b73;font-size:11.5px}}
.sum{{width:260px;margin:12px 0 0 auto}}.sum td{{border:0;padding:3px 6px}}.sum .t td{{font-size:16px;font-weight:650;border-top:1px solid #1c1c1f;padding-top:8px}}
.foot{{margin-top:28px;color:#6b6b73}}.bar{{max-width:720px;margin:0 auto 12px;text-align:right}}
.bar button{{font:inherit;font-weight:550;padding:7px 14px;border:0;border-radius:7px;background:#0067d8;color:#fff;cursor:pointer}}
@media print{{body{{background:#fff;padding:0}}main{{padding:0;max-width:none}}.bar{{display:none}}}}
@media(max-width:560px){{main{{padding:18px}}th,td{{padding:7px 3px}}}}
</style></head><body><div class="bar"><button onclick="print()">Print or save as PDF</button></div><main>
<div class="row"><div><h1>{e(shop['name']) or 'Your shop'}</h1>{br(*shop['address'].splitlines(), shop['phone'], 'GSTIN ' + shop['gstin'] if shop['gstin'] else '')}</div>
<div class="r"><h1>{title}</h1>{br('No. ' + v['no'], books.day_s(v['date']))}</div></div>
<div class="row"><div><h2>{'From' if v['back'] else 'Bill to'}</h2><b>{e(to['name'])}</b><br>{br(to['phone'], 'GSTIN ' + to['gstin'] if to['gstin'] else '')}</div></div>
<table><thead><tr><th>#</th><th>Item</th><th class=n>Quantity</th><th class=n>Rate</th>{'<th class=n>Amount</th><th class=n>GST</th>' if tax else ''}<th class=n>Total</th></tr></thead><tbody>{lines}</tbody></table>
<table class="sum">{''.join(f'<tr><td>{k}</td><td class=n>{m(x)}</td></tr>' for k, x in sums)}<tr class="t"><td>Total</td><td class=n>{m(v['total'])}</td></tr></table>
<p>{in_words(v['total'])}</p><p class="foot">{paid}.{' ' + e(v['note']) if v['note'] else ''}</p></main></body></html>"""
