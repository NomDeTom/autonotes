"""Synthetic PDFs for the tests: vendor PDFs cannot ship in the repo.

A page is a list of items:
  ("text", x, y, size, "string")            one line of Helvetica (y from the bottom, points)
  ("table", x, y_top, [col widths], rows)    a ruled grid, first row the header; rows are lists of strings
Pages are A4. Only the PDF features the readers need: a text layer with a standard font and
ruling lines that pdfplumber can turn into tables.
"""
from pathlib import Path

A4 = (595, 842)
ROW_H = 16


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _text(x, y, size, s):
    return f"BT /F1 {size} Tf {x} {y} Td ({_esc(s)}) Tj ET"


def _table(x, y_top, widths, rows, size=8):
    ops, total = ["0.5 w"], sum(widths)
    y_bottom = y_top - ROW_H * len(rows)
    for i in range(len(rows) + 1):
        y = y_top - ROW_H * i
        ops.append(f"{x} {y} m {x + total} {y} l S")
    cx = x
    for w in [0, *widths]:
        cx += w
        ops.append(f"{cx} {y_top} m {cx} {y_bottom} l S")
    for r, row in enumerate(rows):
        cx = x
        for w, cell in zip(widths, row):
            if cell != "":
                ops.append(_text(cx + 3, y_top - ROW_H * (r + 1) + 5, size, str(cell)))
            cx += w
    return ops


def page_stream(items) -> bytes:
    ops = []
    for it in items:
        if it[0] == "text":
            ops.append(_text(*it[1:]))
        elif it[0] == "table":
            ops += _table(*it[1:])
        else:
            raise ValueError(f"unknown item {it[0]!r}")
    return "\n".join(ops).encode("latin-1")


def write_pdf(path: Path, pages, title: str = "") -> Path:
    """Write `pages` (a list of item lists) as a PDF at `path`."""
    objs = []                                  # object bodies, numbered from 1

    def add(body: bytes) -> int:
        objs.append(body)
        return len(objs)

    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    pages_id = add(b"")                        # filled in below, once the kids are known
    kids = []
    for items in pages:
        data = page_stream(items)
        content = add(b"<< /Length %d >>\nstream\n" % len(data) + data + b"\nendstream")
        kids.append(add(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %d %d] "
                        b"/Resources << /Font << /F1 %d 0 R >> >> /Contents %d 0 R >>"
                        % (pages_id, A4[0], A4[1], font, content)))
    objs[pages_id - 1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
        b" ".join(b"%d 0 R" % k for k in kids), len(kids))
    info = add(b"<< /Title (%s) /Producer (autonotes tests) >>" % _esc(title).encode("latin-1"))
    catalog = add(b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id)

    out, offsets = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
    for n, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objs) + 1, catalog, info, xref)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(out))
    return path


# ---- the documents the tests use ---------------------------------------------------------------

def buck_datasheet(part="TSTB1234", rev="Rev 1.0", extra=""):
    """A two-page datasheet for a made-up synchronous buck converter."""
    p1 = [
        ("text", 50, 790, 18, f"{part}"),
        ("text", 50, 768, 12, "3-A, 17-V Input Synchronous Buck Converter"),
        ("text", 50, 750, 9, f"Test Semiconductor Inc.   {rev}"),
        ("text", 50, 720, 11, "1 Features"),
        ("text", 60, 704, 9, "Input voltage range: 4.5 V to 17 V"),
        ("text", 60, 692, 9, "Output current up to 3 A"),
        ("text", 60, 680, 9, "Switching frequency 600 kHz"),
        ("text", 60, 668, 9, "Quiescent current 40 uA"),
        ("text", 50, 640, 11, "2 Description"),
        ("text", 60, 624, 9, f"The {part} is a synchronous step-down converter with integrated MOSFETs."),
    ]
    if extra:
        p1.append(("text", 60, 612, 9, extra))
    p2 = [
        ("text", 50, 790, 11, "6.5 Electrical Characteristics"),
        ("text", 50, 776, 8, "TJ = -40 C to 125 C, VIN = 12 V (unless otherwise noted)"),
        ("table", 50, 760, [130, 60, 120, 50, 50, 50, 40], [
            ["PARAMETER", "SYMBOL", "TEST CONDITIONS", "MIN", "TYP", "MAX", "UNIT"],
            ["Input voltage range", "VIN", "", "4.5", "", "17", "V"],
            ["Quiescent current", "IQ", "No load, not switching", "", "40", "60", "uA"],
            ["Feedback voltage", "VFB", "", "0.588", "0.6", "0.612", "V"],
            ["Switching frequency", "FSW", "", "540", "600", "660", "kHz"],
            ["High-side on-resistance", "RDS(on)", "VBOOT-SW = 5 V", "", "95", "", "mOhm"],
        ]),
    ]
    return [p1, p2]


def user_manual(part="TSTB1234"):
    return [[
        ("text", 50, 790, 18, f"{part} Evaluation Module"),
        ("text", 50, 768, 12, "User Manual"),
        ("text", 50, 740, 9, f"This user manual describes the {part} evaluation module and its setup."),
    ]]


def app_note():
    return [[
        ("text", 50, 790, 16, "Application Note"),
        ("text", 50, 768, 12, "Choosing an inductor for a synchronous buck converter"),
        ("text", 50, 740, 9, "This application note explains inductor ripple and saturation current."),
    ]]
