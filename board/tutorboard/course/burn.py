"""A canvas's ink, put into a PDF.

The slate's pages are written by hand as a PDF: the server is standard
library, so one white page per inked page is written directly, cropped to its
ink as the slate crops a picture (`pngBox`) and its strokes drawn as vector
paths.
"""

import datetime
import os
import re
import struct
import zlib


def _rgb(colour):
    """`#rrggbb` to three PDF numbers. An unreadable colour draws as the pen's."""
    m = re.match(r"\A#?([0-9a-fA-F]{6})\Z", str(colour or ""))
    hexed = m.group(1) if m else "e0b45c"
    return tuple(int(hexed[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


# ---------------------------------------------------------------------------
# THE FILE
# ---------------------------------------------------------------------------

def _png_parts(path):
    """`(width, height, colours, data)` of a PNG a PDF can embed as-is (IDAT
    under `FlateDecode` with `/Predictor 15`): 8-bit grey or RGB, not
    interlaced; else None."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError:
        return None
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    at, head, data = 8, None, []
    while at + 8 <= len(raw):
        length, kind = struct.unpack(">I4s", raw[at:at + 8])
        body = raw[at + 8:at + 8 + length]
        if kind == b"IHDR":
            head = struct.unpack(">IIBBBBB", body[:13])
        elif kind == b"IDAT":
            data.append(body)
        elif kind == b"IEND":
            break
        at += 12 + length
    if not head or not data:
        return None
    w, h, depth, colour, _comp, _filt, interlace = head
    if depth != 8 or interlace or colour not in (0, 2):
        return None
    return w, h, (1 if colour == 0 else 3), b"".join(data)


def _image_obj(path, w_px, h_px):
    """One page picture as a PDF image object, JPEG or PNG, or None."""
    if path.lower().endswith(".png"):
        got = _png_parts(path)
        if not got:
            return None
        w, h, colours, data = got
        return (b"<< /Type /XObject /Subtype /Image /Width %d /Height %d "
                b"/ColorSpace /%s /BitsPerComponent 8 /Filter /FlateDecode "
                b"/DecodeParms << /Predictor 15 /Colors %d /BitsPerComponent 8 "
                b"/Columns %d >> /Length %d >>\nstream\n"
                % (w, h, b"DeviceGray" if colours == 1 else b"DeviceRGB",
                   colours, w, len(data))
                + data + b"\nendstream")
    with open(path, "rb") as fh:
        data = fh.read()
    return (b"<< /Type /XObject /Subtype /Image /Width %d /Height %d "
            b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode "
            b"/Length %d >>\nstream\n" % (w_px, h_px, len(data))
            + data + b"\nendstream")


def _write_pdf(out_path, pages):
    """A PDF of `pages`, each `(image, w_px, h_px, ink_ops, w_pt, h_pt)`.

    One image plus one content stream per page; JPEG and PNG go in untouched.
    An `image` of None is a white page with only the ink on it. The page size
    comes with the page, because the ink was scaled to it.
    """
    objs = [b""]                       # 1-indexed; slot 0 is never written

    def add(body):
        objs.append(body)
        return len(objs) - 1            # objs[n] IS object n; slot 0 is the free head

    kids, page_objs = [], []
    for image, w_px, h_px, ink, w_pt, h_pt in pages:
        if image is None:
            img_num = None
            content = (b"q\n1 1 1 rg\n0 0 %.4f %.4f re f\nQ\n" % (w_pt, h_pt)) + ink
        else:
            body = _image_obj(image, w_px, h_px)
            if body is None:
                raise ValueError("unreadable page picture: %s" % os.path.basename(image))
            img_num = add(body)
            content = (b"q\n%.4f 0 0 %.4f 0 0 cm\n/Im0 Do\nQ\n"
                       % (w_pt, h_pt)) + ink
        packed = zlib.compress(content)
        con_num = add(b"<< /Length %d /Filter /FlateDecode >>\nstream\n"
                      % len(packed) + packed + b"\nendstream")
        page_objs.append((img_num, con_num, w_pt, h_pt))

    # Pages is numbered before its children, which name it as /Parent.
    pages_num = len(objs) + len(page_objs)
    for img_num, con_num, w_pt, h_pt in page_objs:
        res = (b"<< /XObject << /Im0 %d 0 R >> >>" % img_num
               if img_num is not None else b"<< >>")
        num = add(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %.4f %.4f] "
                  b"/Resources %s /Contents %d 0 R >>"
                  % (pages_num, w_pt, h_pt, res, con_num))
        kids.append(num)

    pages_obj = add(b"<< /Type /Pages /Kids [%s] /Count %d >>"
                    % (b" ".join(b"%d 0 R" % k for k in kids), len(kids)))
    root = add(b"<< /Type /Catalog /Pages %d 0 R >>" % pages_obj)

    stamp = datetime.datetime.now().strftime("D:%Y%m%d%H%M%S")
    info = add(b"<< /Producer (Tutor-Board) /CreationDate (%s) >>"
               % stamp.encode("latin-1"))

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0] * (len(objs) + 1)
    for num in range(1, len(objs)):
        offsets[num] = len(out)
        out += b"%d 0 obj\n" % num + objs[num] + b"\nendobj\n"
    start = len(out)
    out += b"xref\n0 %d\n" % len(objs)
    out += b"0000000000 65535 f \n"
    for num in range(1, len(objs)):
        out += b"%010d 00000 n \n" % offsets[num]
    out += (b"trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n"
            % (len(objs), root, info, start))

    tmp = out_path + ".part"
    with open(tmp, "wb") as fh:
        fh.write(bytes(out))
    os.replace(tmp, out_path)
    return out_path


# ---------------------------------------------------------------------------
# A CANVAS, AS A PDF
# ---------------------------------------------------------------------------
# The slate's own crop and colours (`slate-core.js`): a margin of PNG_PAD
# logical units round the ink, as `pngBox` frames a page; ink as `forPaper`
# darkens it for white; a highlighter as `asHighlight` pales it, under the pen.
CANVAS_PAD = 26.0
# The longest side of a page, in points: an A4 page's.
CANVAS_MAX_PT = 842.0


def _for_paper(colour):
    """`forPaper`: a colour as it reads on white, as three PDF numbers."""
    r, g, b = _rgb(colour if re.match(r"\A#?[0-9a-fA-F]{6}\Z", str(colour or ""))
                   else "#1a1b1e")
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    if lum <= 0.45:
        return r, g, b
    if max(r, g, b) - min(r, g, b) < 12 / 255.0:
        return 26 / 255.0, 27 / 255.0, 30 / 255.0
    k = 0.30 / max(lum, 0.001)
    return tuple(max(0.0, min(1.0, v * k)) for v in (r, g, b))


def _as_highlight(colour):
    """`asHighlight`: a highlighter's colour, paled toward white."""
    if not re.match(r"\A#?[0-9a-fA-F]{6}\Z", str(colour or "")):
        return 1.0, 224 / 255.0, 138 / 255.0
    rgb = [v * 255 for v in _rgb(colour)]
    k = 245.0 / max(max(rgb), 1)
    return tuple(min(255.0, round(200 + (v * k - 200) * 0.55)) / 255.0 for v in rgb)


def _canvas_box(strokes):
    """The ink's box plus `CANVAS_PAD`, in logical units, or None."""
    x0 = y0 = float("inf")
    x1 = y1 = float("-inf")
    for st in strokes:
        pad = float(st.get("w") or 1) * (3 if st.get("hl") else 1)
        for q in st.get("pts") or []:
            try:
                x, y = float(q[0]), float(q[1])
            except (TypeError, ValueError, IndexError):
                continue
            x0, x1 = min(x0, x - pad), max(x1, x + pad)
            y0, y1 = min(y0, y - pad), max(y1, y + pad)
    if not x1 > x0:
        return None
    return (x0 - CANVAS_PAD, y0 - CANVAS_PAD,
            (x1 - x0) + 2 * CANVAS_PAD, (y1 - y0) + 2 * CANVAS_PAD)


def _canvas_ops(strokes, box, k):
    """One canvas page's strokes as content-stream operators: highlighters
    first, then the pen, each segment as wide as the slate paints it
    (`paintStroke`), in points `k` per logical unit, y flipped."""
    x0, y0, w, h = box
    hpt = h * k
    ops = ["q", "1 J", "1 j"]
    order = [st for st in strokes if st.get("hl")] + [st for st in strokes if not st.get("hl")]
    for st in order:
        pts = []
        for q in st.get("pts") or []:
            try:
                pr = float(q[2]) if len(q) > 2 else 0.5
                pts.append(((float(q[0]) - x0) * k, hpt - (float(q[1]) - y0) * k, pr))
            except (TypeError, ValueError, IndexError):
                continue
        if not pts:
            continue
        hl = bool(st.get("hl"))
        r, g, b = _as_highlight(st.get("c")) if hl else _for_paper(st.get("c"))
        base = float(st.get("w") or 2) * (6 if hl else 1) * k
        ops.append("%.4f %.4f %.4f RG" % (r, g, b))
        ops.append("%.4f %.4f %.4f rg" % (r, g, b))

        def wide(a, c):
            if hl:
                return base
            return round(base * (0.5 + 0.85 * ((a[2] + c[2]) / 2.0)) * 4) / 4.0
        if len(pts) == 1:
            x, y, p = pts[0]
            rad = base * (0.5 + 0.85 * p) / 2.0
            c = rad * 0.5523
            ops += ["%.3f %.3f m" % (x - rad, y),
                    "%.3f %.3f %.3f %.3f %.3f %.3f c" % (x - rad, y + c, x - c, y + rad, x, y + rad),
                    "%.3f %.3f %.3f %.3f %.3f %.3f c" % (x + c, y + rad, x + rad, y + c, x + rad, y),
                    "%.3f %.3f %.3f %.3f %.3f %.3f c" % (x + rad, y - c, x + c, y - rad, x, y - rad),
                    "%.3f %.3f %.3f %.3f %.3f %.3f c" % (x - c, y - rad, x - rad, y - c, x - rad, y),
                    "f"]
            continue
        i = 1
        while i < len(pts):
            w_ = wide(pts[i - 1], pts[i])
            ops.append("%.3f w" % max(w_, 0.1))
            ops.append("%.3f %.3f m" % (pts[i - 1][0], pts[i - 1][1]))
            ops.append("%.3f %.3f l" % (pts[i][0], pts[i][1]))
            i += 1
            while i < len(pts) and wide(pts[i - 1], pts[i]) == w_:
                ops.append("%.3f %.3f l" % (pts[i][0], pts[i][1]))
                i += 1
            ops.append("S")
    ops.append("Q")
    return "\n".join(ops).encode("latin-1", "replace")


def canvas_pdf(pages, out_path):
    """A canvas's inked pages as a PDF at `out_path`: one white page each, in
    the order given, cropped to its ink as the slate crops a picture
    (`pngBox`), its strokes drawn as vector paths. `pages` are slate page
    records (`{strokes: [{c, w, hl, pts: [[x, y, pressure], ...]}]}`); one
    with no ink is left out. The number of pages written; none writes no
    file."""
    out = []
    for page in pages:
        strokes = [st for st in (page or {}).get("strokes") or []
                   if isinstance(st, dict) and st.get("pts")]
        box = _canvas_box(strokes)
        if not box:
            continue
        k = min(1.0, CANVAS_MAX_PT / max(box[2], box[3]))
        out.append((None, 0, 0, _canvas_ops(strokes, box, k), box[2] * k, box[3] * k))
    if out:
        _write_pdf(out_path, out)
    return len(out)
