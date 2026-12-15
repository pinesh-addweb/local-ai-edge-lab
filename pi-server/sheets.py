"""Read and write CSV and Excel (.xlsx) tables. Standard library only: an .xlsx file is a zip of small XML files.

read_table(filename, bytes, sheet) → rows (lists of str / float). write_csv / write_xlsx(tables) → bytes.
Files come from people, so reading is strict: size limits (a tiny zip can unpack to gigabytes), no XML entities.
"""
import csv, datetime, io, re, zipfile
from xml.etree import ElementTree
from xml.sax.saxutils import escape

MAX_FILE = 5_000_000        # the uploaded file
MAX_XML = 40_000_000        # one unpacked part of an .xlsx
MAX_ROWS, MAX_COLS = 5000, 60
_NS = re.compile(r"\{[^}]*\}")
_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")   # not allowed in XML
_FORMULA = ("=", "+", "-", "@", "\t", "\r")


def read_table(filename, data, sheet=None):
    """The rows of a .csv or .xlsx file (the sheet called `sheet` if there is one, else the first). Empty rows are kept
    as [] so that row numbers match what the person sees."""
    if len(data) > MAX_FILE:
        raise ValueError(f"The file is too big (limit {MAX_FILE // 1_000_000} MB).")
    try:
        rows = _read_xlsx(data, sheet) if data[:4] == b"PK\x03\x04" else _read_csv(data)
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, csv.Error, IndexError, RuntimeError, NotImplementedError):
        raise ValueError("This file can't be read. Save it again as .xlsx or .csv and try once more.")
    while rows and not rows[-1]:
        rows.pop()
    if len(rows) > MAX_ROWS + 1:
        raise ValueError(f"Too many rows ({len(rows) - 1}): at most {MAX_ROWS} at a time. Split the file.")
    return rows


def _read_csv(data):
    if data[:4] == b"\xd0\xcf\x11\xe0":
        raise ValueError("This is an old Excel file (.xls). Open it and save it as .xlsx first.")
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = data.decode("utf-16", errors="replace")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")
    if "\x00" in text:
        raise ValueError("This is not a CSV or Excel file.")
    head = text.split("\n", 1)[0]
    sep = max(",;\t", key=head.count)
    out = []
    for row in csv.reader(io.StringIO(text), delimiter=sep):
        row = [_unquote(c.strip()) for c in row[:MAX_COLS]]
        out.append(row if any(row) else [])
        if len(out) > MAX_ROWS * 4:
            raise ValueError(f"Too many rows: at most {MAX_ROWS} at a time. Split the file.")
    return out


def _unquote(c):
    return c[1:] if len(c) > 1 and c[0] == "'" and c[1] in _FORMULA else c


def _part(z, name):
    if z.getinfo(name).file_size > MAX_XML:
        raise ValueError("The file is too big when unpacked.")
    with z.open(name) as f:
        raw = f.read(MAX_XML + 1)
    if len(raw) > MAX_XML:
        raise ValueError("The file is too big when unpacked.")
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw or raw[:2] in (b"\xff\xfe", b"\xfe\xff") or b"\x00" in raw[:200]:
        raise ValueError("This file can't be read. Save it again as .xlsx and try once more.")
    return ElementTree.fromstring(raw)


def _tag(e):
    return _NS.sub("", e.tag)


def _text(e):
    """All text of a cell or shared string, without the phonetic hints some Asian files carry."""
    return "".join(t.text or "" for r in e for t in ([r] if _tag(r) == "t" else r if _tag(r) == "r" else []) if _tag(t) == "t")


def _read_xlsx(data, sheet):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        book = _part(z, "xl/workbook.xml")
        rels = {r.get("Id"): r.get("Target") for r in _part(z, "xl/_rels/workbook.xml.rels")}
        sheets = [(s.get("name") or "", next((v for k, v in s.attrib.items() if k.endswith("}id")), None))
                  for s in book.iter() if _tag(s) == "sheet"]
        rid = next((r for n, r in sheets if sheet and n.strip().lower() == sheet.lower()), sheets[0][1])
        target = rels[rid]
        path = target.lstrip("/") if target.startswith("/") else "xl/" + target
        base1904 = any(_tag(e) == "workbookPr" and e.get("date1904") in ("1", "true") for e in book.iter())
        strings = [_text(si) for si in _part(z, "xl/sharedStrings.xml")] if "xl/sharedStrings.xml" in z.namelist() else []
        rows = []
        for row in (e for e in _part(z, path).iter() if _tag(e) == "row"):
            at = int(row.get("r") or len(rows) + 1)
            if at > MAX_ROWS * 4:
                break
            while len(rows) < at - 1:
                rows.append([])
            cells = []
            for c in row:
                col = _col(c.get("r")) if c.get("r") else len(cells)
                if col >= MAX_COLS:
                    break
                cells += [""] * (col + 1 - len(cells))
                kind, v = c.get("t"), next((x.text for x in c if _tag(x) == "v"), None)
                if kind == "s" and v is not None:
                    val = strings[int(v)].strip()
                elif kind == "inlineStr":
                    val = "".join(_text(x) for x in c if _tag(x) == "is").strip()
                elif kind in ("str", "d", "b"):
                    val = (v or "").strip()
                elif kind == "e" or v is None:
                    val = ""
                else:
                    val = float(v) + (1462 if base1904 and float(v) > 20000 else 0)
                cells[col] = _unquote(val) if isinstance(val, str) else val
            rows.append(cells if any(c != "" for c in cells) else [])
        return rows


def _col(ref):
    n = 0
    for ch in re.match(r"[A-Z]+", ref)[0]:
        n = n * 26 + ord(ch) - 64
    return n - 1


def excel_date(n):
    """Excel's day number → a date."""
    return datetime.date(1899, 12, 30) + datetime.timedelta(days=int(n))


# ── writing ──────────────────────────────────────────────────────────────────────────────────────────────────
def write_csv(rows):
    """UTF-8 with a mark, so that Excel shows ₹ and Hindi correctly. Text that looks like a formula gets a ' in front:
    a customer called "=cmd(…)" must not run when the file is opened."""
    out = io.StringIO()
    w = csv.writer(out)
    for row in rows:
        w.writerow(["" if c is None else ("'" + c if isinstance(c, str) and c.startswith(_FORMULA) else _plain(c)) for c in row])
    return ("﻿" + out.getvalue()).encode("utf-8")


def _plain(c):
    return int(c) if isinstance(c, float) and c.is_integer() and abs(c) < 1e15 else c.isoformat() if isinstance(c, datetime.date) else c


def _cell(ref, c, style):
    if c is None or c == "":
        return ""
    if isinstance(c, datetime.date):
        return f'<c r="{ref}" s="2"><v>{(c - datetime.date(1899, 12, 30)).days}</v></c>'
    if isinstance(c, (int, float)):
        return f'<c r="{ref}"><v>{_plain(c)!r}</v></c>'
    return f'<c r="{ref}" t="inlineStr"{style}><is><t xml:space="preserve">{escape(_BAD.sub("", str(c))[:32000])}</t></is></c>'


def _letter(i):
    return (chr(64 + i // 26) if i >= 26 else "") + chr(65 + i % 26)


def write_xlsx(tables):
    """[(sheet name, rows)] → an Excel file: bold header that stays in view, filters, real dates and numbers."""
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    main = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pkg = "http://schemas.openxmlformats.org/package/2006"
    app = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    n = range(1, len(tables) + 1)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", head + f'<Types xmlns="{pkg}/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   f'<Override PartName="/xl/workbook.xml" ContentType="{app}.sheet.main+xml"/>'
                   f'<Override PartName="/xl/styles.xml" ContentType="{app}.styles+xml"/>'
                   + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="{app}.worksheet+xml"/>' for i in n) + "</Types>")
        z.writestr("_rels/.rels", head + f'<Relationships xmlns="{pkg}/relationships"><Relationship Id="rId1" '
                   f'Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", head + f'<workbook {main} xmlns:r="{rel}"><sheets>'
                   + "".join(f'<sheet name="{escape(tables[i - 1][0][:31])}" sheetId="{i}" r:id="rId{i}"/>' for i in n) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", head + f'<Relationships xmlns="{pkg}/relationships">'
                   + "".join(f'<Relationship Id="rId{i}" Type="{rel}/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in n)
                   + f'<Relationship Id="rId{len(tables) + 1}" Type="{rel}/styles" Target="styles.xml"/></Relationships>')
        z.writestr("xl/styles.xml", head + f'<styleSheet {main}><numFmts count="1"><numFmt numFmtId="164" formatCode="yyyy\\-mm\\-dd"/></numFmts>'
                   '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
                   '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
                   '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="3"><xf xfId="0"/>'
                   '<xf xfId="0" fontId="1" applyFont="1"/><xf xfId="0" numFmtId="164" applyNumberFormat="1"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
        for i, (_, rows) in zip(n, tables):
            width = max([len(r) for r in rows] or [1])
            wide = [min(40, max([len(str(r[c])) for r in rows[:200] if c < len(r) and r[c] is not None] or [8]) + 3) for c in range(width)]
            body = "".join(f'<row r="{y}">' + "".join(_cell(f"{_letter(x)}{y}", c, ' s="1"' if y == 1 else "") for x, c in enumerate(r))
                           + "</row>" for y, r in enumerate(rows, 1))
            z.writestr(f"xl/worksheets/sheet{i}.xml", head + f'<worksheet {main}><sheetViews><sheetView workbookViewId="0">'
                       '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>'
                       + "".join(f'<col min="{c}" max="{c}" width="{w}" customWidth="1"/>' for c, w in enumerate(wide, 1))
                       + f'</cols><sheetData>{body}</sheetData><autoFilter ref="A1:{_letter(width - 1)}{max(len(rows), 1)}"/></worksheet>')
    return out.getvalue()
