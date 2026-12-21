#!/usr/bin/env python3
"""A canvas's ink, as a PDF.

    python3 test/burn.py

`burn.canvas_pdf` writes one white page per inked page, cropped to its ink as
the slate crops a picture (`pngBox`) and drawn as vector paths. The server is
standard library, so the PDF is written by hand.

What is guarded here is the arithmetic, not the appearance: a highlighter is
paled and painted under the pen, a pen colour is darkened for white paper, the
box includes the slate's margin, and a page is scaled to fit CANVAS_MAX_PT.
The PDF itself is checked for one page per inked page, no image and vector
content; the HTTP route is covered by `test/canvas.py`.
"""

import os
import re
import shutil
import sys
import tempfile
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tutorboard.course import burn                                   # noqa: E402

fails = []


def check(name, cond):
    if cond:
        print("ok   " + name)
    else:
        fails.append(name)
        print("FAIL " + name)


def stroke(points, w=2, c="#101010", hl=False):
    return {"c": c, "w": w, "hl": hl, "pts": points}


def page_streams(raw):
    """Every content stream of a PDF, inflated: this writer compresses each."""
    out = []
    for m in re.finditer(rb"stream\n(.*?)\nendstream", raw, re.S):
        try:
            out.append(zlib.decompress(m.group(1)).decode("latin-1"))
        except zlib.error:
            out.append(m.group(1).decode("latin-1"))
    return out


# ---- colours ---------------------------------------------------------------
check("a hex colour becomes three PDF numbers",
      burn._rgb("#ff0000") == (1.0, 0.0, 0.0))
check("an unreadable colour falls back to the pen's",
      burn._rgb("nonsense") == burn._rgb("#e0b45c"))

check("a dark pen colour reads unchanged on white paper",
      burn._for_paper("#101010") == burn._rgb("#101010"))
grey = burn._for_paper("#ffffff")
check("a pale grey is darkened to ink for white paper",
      grey == (26 / 255.0, 27 / 255.0, 30 / 255.0))
r, g, b = burn._for_paper("#ffff00")
check("a bright colour is darkened for white paper",
      0.2126 * r + 0.7152 * g + 0.0722 * b <= 0.30 + 1e-9 and r < 1.0)

check("an invalid highlighter colour falls back to the highlighter's",
      burn._as_highlight("nonsense") == (1.0, 224 / 255.0, 138 / 255.0))
r, g, b = burn._as_highlight("#ffff00")
check("a highlighter's colour is paled toward white",
      abs(r - 225 / 255.0) < 1e-9 and abs(g - 225 / 255.0) < 1e-9
      and abs(b - 90 / 255.0) < 1e-9)

# ---- the box and the operators --------------------------------------------
check("a page with no ink has no box", burn._canvas_box([]) is None)
box = burn._canvas_box([stroke([[10, 20], [30, 40]], w=2)])
pad = burn.CANVAS_PAD
check("the box is the ink plus CANVAS_PAD",
      box == (8 - pad, 18 - pad, 20 + 4 + 2 * pad, 20 + 4 + 2 * pad))
hl_box = burn._canvas_box([stroke([[0, 0]], w=2, hl=True)])
check("a highlighter's wider nib is in its box",
      hl_box == (-6 - pad, -6 - pad, 12 + 2 * pad, 12 + 2 * pad))

area = (0.0, 0.0, 100.0, 100.0)
pen_st = stroke([[10, 20, 0.5], [30, 40, 0.5]], w=2, c="#101010")
hl_st = stroke([[10, 20, 0.5], [30, 40, 0.5]], w=2, c="#ffff00", hl=True)
ops = burn._canvas_ops([pen_st, hl_st], area, 1.0).decode("latin-1")
hl_rg = "%.4f %.4f %.4f RG" % burn._as_highlight("#ffff00")
pen_rg = "%.4f %.4f %.4f RG" % burn._for_paper("#101010")
check("highlighters are drawn under the pen",
      ops.find(hl_rg) >= 0 and ops.find(pen_rg) >= 0 and ops.find(hl_rg) < ops.find(pen_rg))
check("the y axis is flipped to the PDF's bottom-up page",
      "10.000 80.000 m" in ops and "30.000 60.000 l" in ops)
check("a highlighter's line width is its nib, not tapered",
      "%.3f w" % (2 * 6 * 1.0) in burn._canvas_ops([hl_st], area, 1.0).decode("latin-1"))
dot = burn._canvas_ops([stroke([[50, 50, 0.9]], w=3)], area, 1.0).decode("latin-1")
check("a single tap is drawn as a filled dot", dot.rstrip().endswith("f\nQ"))

# ---- the PDF ----------------------------------------------------------------
tmp = tempfile.mkdtemp(prefix="tutor-canvas-pdf-")
try:
    out = os.path.join(tmp, "canvas.pdf")
    pages = [
        {"strokes": []},
        {"strokes": [pen_st]},
        {"strokes": [hl_st]},
        {},
    ]
    n = burn.canvas_pdf(pages, out)
    raw = open(out, "rb").read()
    check("one page per inked page, empty pages left out",
          n == 2 and len(re.findall(rb"/Type /Page[^s]", raw)) == 2)
    check("the file is a complete PDF",
          raw[:5] == b"%PDF-" and raw.rstrip().endswith(b"%%EOF"))
    check("drawn as vector ink: no image in it",
          b"/Subtype /Image" not in raw and b"/XObject" not in raw)
    streams = page_streams(raw)
    check("each page has its content stream", len(streams) == 2)
    check("page order is kept: the pen's page, then the highlighter's",
          len(streams) == 2 and pen_rg in streams[0] and hl_rg in streams[1]
          and hl_rg not in streams[0])
    check("each page's operators are one balanced state",
          all(s.startswith("q\n") and s.rstrip().endswith("Q") for s in streams))

    empty = os.path.join(tmp, "empty.pdf")
    check("a canvas with no ink writes no file and returns zero",
          burn.canvas_pdf([{"strokes": []}, {}], empty) == 0
          and not os.path.exists(empty))

    huge = os.path.join(tmp, "huge.pdf")
    burn.canvas_pdf([{"strokes": [stroke([[0, 0, 0.5], [100000, 0, 0.5]], w=1)]}],
                    huge)
    hraw = open(huge, "rb").read()
    m = re.search(rb"/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]", hraw)
    check("a page is scaled to fit CANVAS_MAX_PT on its longest side",
          m and abs(float(m.group(1)) - burn.CANVAS_MAX_PT) < 0.01
          and float(m.group(2)) <= burn.CANVAS_MAX_PT)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("%d FAILURES" % len(fails) if fails else "a canvas's ink is a PDF")
sys.exit(1 if fails else 0)
