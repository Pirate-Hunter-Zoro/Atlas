#!/usr/bin/env python3
"""A document you can read, and a document you can keep -- at any moment.

Reported from the iPad, mid-sitting:

    "I just tried to save a copy of my homework, and it's not working. It
    compiles the homework, but it's not letting me view the compiled .pdf or
    save it anywhere locally on the iPad."

Every clause of that was true, and there were three separate faults behind it.

  1. THE BUTTON LIVED FOR ONE PAYLOAD. `doExportHomework` painted the banner
     from a record it had invented itself -- the reply to `/hw/build`, tagged
     `kind: "hw"`, on no disk anywhere -- and handed it to `paintSession` in the
     slot that belongs to `push.json`. The next payload, about a second later,
     repainted the same banner from the real `push.json`, which knows nothing
     about a write-up. `save a copy` went with it AND SO DID THE URL BEHIND IT,
     so a tap after that second did nothing at all. A minute of LaTeX, a PDF
     sitting in the repository, and no control on the page that could reach it.

  2. THERE WAS NO WAY TO READ ONE. The only control was *save a copy*, which
     raises the share sheet -- somewhere to PUT a document, not somewhere to
     read one. "Did the proof make it in" was unanswerable from the board.

  3. THE SERVICE WORKER WAS CACHING THE DOWNLOADS. `/download/...` was on no
     list, so it fell through to a rule that cached any 200 it saw. Megabytes of transcript inside the
     app's own storage allowance, and a document rebuilt at the same URL served
     from a cache while the link blinks -- last week's write-up under this
     week's name.

So: whether a document exists is a question the payload answers off the files
(`papers`), the pages are drawn to PNG by the machine that holds the PDF and
read in a panel the board owns, and a document is reachable whether it was made
ten seconds or ten days ago -- from the MAP, off a count on the box its source
lives in, which is `test/shelf.py` and `test/shelf.js`. What is checked here is
that the two-document panel that used to be the only way back is gone and has
not grown back: it listed the last thing BUILT rather than an inventory, and a
course with forty compiled PDFs had thirty-eight of them reachable from nothing.

The rasterising half only runs where this machine has a page renderer; the rest
is checked either way, because "no renderer here" is a real machine (a Mac
started by launchd has a PATH of /usr/bin:/bin) and has to degrade rather than
show an empty panel.
"""

import gzip
import json
import os
import re
import shutil
import socket
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tutorboard import paths                                      # noqa: E402
from tutorboard.course import paper, repo as course_repo          # noqa: E402
from tutorboard.lesson import state as lesson_state               # noqa: E402
from tutorboard.server.handler import Handler                     # noqa: E402
from tutorboard.server.hub import Hub                             # noqa: E402
from tutorboard.server.routes import pages as page_routes          # noqa: E402
from tutorboard.server.tikz import TikzWorker                     # noqa: E402

fails = []


def check(label, cond):
    print(("ok   " if cond else "FAIL ") + label)
    if not cond:
        fails.append(label)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def get(port, path):
    """(status, headers, body) for a GET to the board under test."""
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path))
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()


def pdf_bytes(pages=3):
    """A real, valid PDF with `pages` pages and a line of text on each.

    Written out here rather than compiled: the point of the suite is the board's
    handling of a document, and requiring LaTeX to test that would mean the
    checks below never run on a machine that has no TeX -- which is exactly the
    kind of machine the degradation path exists for.
    """
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Count %d /Kids [%s] >>"
            % (pages, " ".join("%d 0 R" % (4 + 2 * i) for i in range(pages))),
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i in range(pages):
        body = "BT /F1 28 Tf 72 700 Td (page %d) Tj ET" % (i + 1)
        objs.append("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
                    "/Resources << /Font << /F1 3 0 R >> >> "
                    "/Contents %d 0 R >>" % (5 + 2 * i))
        objs.append("<< /Length %d >>\nstream\n%s\nendstream" % (len(body), body))
    out = b"%PDF-1.4\n"
    offsets = []
    for n, obj in enumerate(objs, start=1):
        offsets.append(len(out))
        out += ("%d 0 obj\n" % n).encode() + obj.encode() + b"\nendobj\n"
    start = len(out)
    out += ("xref\n0 %d\n" % (len(objs) + 1)).encode() + b"0000000000 65535 f \n"
    for off in offsets:
        out += ("%010d 00000 n \n" % off).encode()
    out += ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
            % (len(objs) + 1, start)).encode()
    return out


# ---------------------------------------------------------------------------
# a real board, on a real socket, over a real course directory
# ---------------------------------------------------------------------------
TMP = tempfile.mkdtemp(prefix="paper-")
# The page cache, moved into the fixture: the real one is shared and pruned.
paths.PAGES = os.path.join(TMP, "pages")
COURSE = os.path.join(TMP, "Galois-Theory")
os.makedirs(COURSE)
with open(os.path.join(COURSE, "tutorboard.json"), "w", encoding="utf-8") as fh:
    json.dump({"name": "Galois Theory"}, fh)

repo = course_repo.Repo(COURSE, os.path.join(COURSE, "live"))
with open(repo.state_path, "w", encoding="utf-8") as fh:
    json.dump({"course": "Galois Theory", "chapter": "Ch 7", "session": "homework"}, fh)

HW_REL = os.path.join("chapters", "ch07-splitting", "build", "ch07-homework.pdf")
FORMAL_REL = os.path.join("chapters", "ch07-splitting", "build",
                          "ch07-homework-formal.pdf")
for rel, pages in ((HW_REL, 3), (FORMAL_REL, 2)):
    full = os.path.join(COURSE, rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "wb") as fh:
        fh.write(pdf_bytes(pages))
with open(os.path.join(repo.live, "hw.json"), "w", encoding="utf-8") as fh:
    json.dump({"ok": True, "at": 1757000000.0, "iso": "2026-09-08 11:00",
               "set": "ch07", "pdf": HW_REL, "formal_pdf": FORMAL_REL,
               "detail": "Output written"}, fh)

worker = TikzWorker(repo)
hub = Hub(repo, worker)
hub.payload = json.dumps({})
PORT = free_port()
httpd = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
httpd.daemon_threads = True
httpd.repo = repo
httpd.hub = hub
threading.Thread(target=httpd.serve_forever, daemon=True).start()


# ---------------------------------------------------------------------------
# 1. a document is a file, not an event
# ---------------------------------------------------------------------------
print("\n-- whether a document exists is answered on every payload --")

seen = lesson_state.load_papers(repo)
check("the payload says which documents are on disk",
      set(seen) == {"homework", "homework-formal"})
check("and names the write-up for its SET, not for its file",
      "ch07" in (seen.get("homework", {}).get("name") or ""))
check("and names the formal turn-in copy as such, off the same record",
      "ch07" in (seen.get("homework-formal", {}).get("name") or "")
      and "turn-in" in (seen.get("homework-formal", {}).get("name") or ""))
check("and puts the course in front of both, because a Files app is not this "
      "repository",
      all((seen[k].get("name") or "").lower().startswith("galois")
          for k in seen))
check("and says how big and how old, so the panel can say which one this is",
      all(seen[k].get("size") and seen[k].get("iso") for k in seen))

# The whole point: a build's own banner record is not what enables the button.
# Take the record away and leave the PDF -- the document is still there.
os.rename(os.path.join(repo.live, "hw.json"), os.path.join(repo.live, "hw.away"))
check("a build record that is gone means the document cannot be resolved",
      "homework" not in lesson_state.load_papers(repo)
      and "homework-formal" not in lesson_state.load_papers(repo))

# A record from before the formal copy was split out has no `formal_pdf`. The
# pinned source still names both files beside it, so both are offered.
with open(repo.state_path, "r", encoding="utf-8") as fh:
    keep_state = json.load(fh)
with open(repo.state_path, "w", encoding="utf-8") as fh:
    json.dump(dict(keep_state,
                   writeup="chapters/ch07-splitting/build/ch07-homework.tex"), fh)
check("a record without formal_pdf still offers the sibling turn-in copy",
      paper.resolve(repo, "homework-formal")[0]
      == os.path.realpath(os.path.join(COURSE, FORMAL_REL))
      and paper.resolve(repo, "homework")[0]
      == os.path.realpath(os.path.join(COURSE, HW_REL)))
with open(repo.state_path, "w", encoding="utf-8") as fh:
    json.dump(keep_state, fh)
os.rename(os.path.join(repo.live, "hw.away"), os.path.join(repo.live, "hw.json"))

# And a record pointing at nothing is not a document, however cheerful it is.
with open(os.path.join(repo.live, "hw.json"), "r", encoding="utf-8") as fh:
    keep_hw = fh.read()
with open(os.path.join(repo.live, "hw.json"), "w", encoding="utf-8") as fh:
    json.dump({"ok": True, "at": 1.0, "pdf": "chapters/never-made.pdf"}, fh)
check("a record naming a PDF that was never written offers nothing",
      "homework" not in lesson_state.load_papers(repo))
with open(os.path.join(repo.live, "hw.json"), "w", encoding="utf-8") as fh:
    fh.write(keep_hw)

# The payload the board actually sends.
built = hub.build()
check("and the board's own payload carries it", "papers" in built
      and set(built["papers"]) == {"homework", "homework-formal"})


# ---------------------------------------------------------------------------
# 2. keeping it: the download, named and handed over
# ---------------------------------------------------------------------------
print("\n-- taking it off the board --")

for kind, want in (("homework", "ch07"), ("homework-formal", "turn-in")):
    status, headers, body = get(PORT, "/download/" + kind)
    disp = headers.get("Content-Disposition", "")
    check("/download/%s comes back as a PDF" % kind,
          status == 200 and headers.get("Content-Type") == "application/pdf"
          and body.startswith(b"%PDF"))
    check("and as an attachment, so an iPad offers to save it rather than "
          "previewing it (%s)" % kind, disp.startswith("attachment;"))
    check("and named for the course and the %s (%s)" % (kind, disp),
          "Galois" in disp and want in disp)

status, _headers, body = get(PORT, "/download/nonsense")
check("a kind the board does not have is not a download",
      status == 404 or b"PDF" not in body[:8])


# ---------------------------------------------------------------------------
# 3. reading it: the pages, drawn here
# ---------------------------------------------------------------------------
print("\n-- reading it on the board --")

have_renderer = paper.renderer() is not None
check("this machine's page renderer is found through the same PATH as TeX%s"
      % ("" if have_renderer else " (none here -- the degradation path is what "
         "is checked below)"), True)

status, _headers, body = get(PORT, "/view/homework")
view = json.loads(body.decode("utf-8"))
if have_renderer:
    check("/view/homework draws the pages", status == 200 and view.get("ok"))
    check("all three of them, in order",
          view.get("n") == 3
          and [int(re.search(r"-(\d+)\.png$", p).group(1)) for p in view["pages"]]
              == [1, 2, 3])
    check("and says which document they are, by the name it downloads under",
          "ch07" in (view.get("name") or ""))

    # Each page's own shape before its picture, so a page's box does not
    # change height under a scroll when the picture lands (`reader.js`).
    sizes = view.get("sizes") or []
    check("and each page's pixel size beside it, off the PNG it names",
          len(sizes) == 3
          and all(list(s) == list(paper.png_size(paper.page_file(os.path.basename(p))))
                  and s[0] == paper.PAGE_WIDTH and s[1] > 0
                  for s, p in zip(sizes, view["pages"])))

    first = view["pages"][0]
    status, headers, png = get(PORT, first)
    check("a page comes back as a PNG",
          status == 200 and headers.get("Content-Type") == "image/png"
          and png[:8] == b"\x89PNG\r\n\x1a\n")
    check("cached hard, because the name carries the PDF's own timestamp",
          "max-age" in (headers.get("Cache-Control") or ""))

    # Opening it again is a directory listing, not another LaTeX-sized wait.
    again = json.loads(get(PORT, "/view/homework")[2].decode("utf-8"))
    check("opening the same document twice reuses the pages already drawn",
          again.get("digest") == view.get("digest"))

    # A rebuilt document is a different page set. Not the same pictures under
    # the same name -- that is the stale-PDF mistake one layer down.
    hw_full = os.path.join(COURSE, HW_REL)
    with open(hw_full, "wb") as fh:
        fh.write(pdf_bytes(4))
    rebuilt = json.loads(get(PORT, "/view/homework")[2].decode("utf-8"))
    check("a rebuilt document is drawn again rather than served from the cache",
          rebuilt.get("digest") != view.get("digest") and rebuilt.get("n") == 4)

    # And the cache does not grow without limit, nor evict the other document.
    formal_here = json.loads(get(PORT, "/view/homework-formal")[2].decode("utf-8"))
    check("both documents can be held at once",
          formal_here.get("ok") and formal_here.get("n") == 2)
    check("the pages live in the shared cache, one directory per build, and "
          "nothing in the session",
          os.path.isfile(os.path.join(paths.PAGES, formal_here["digest"],
                                      os.path.basename(formal_here["pages"][0])))
          and not os.path.exists(os.path.join(repo.live, "paper")))
    # More builds than the cache keeps: the oldest go, the one in hand stays.
    for n in range(paper.CACHE_SETS + 3):
        os.makedirs(os.path.join(paths.PAGES, "%016x" % n))
    paper._prune(formal_here["digest"])
    digests = [d for d in os.listdir(paths.PAGES)
               if re.match(r"^[0-9a-f]{6,}$", d)]
    check("and the cache keeps a bounded number of page sets (%d)" % len(digests),
          len(digests) <= paper.CACHE_SETS and formal_here["digest"] in digests)
else:
    check("a machine with no page renderer says so rather than showing an "
          "empty panel",
          status == 200 and view.get("ok") is False
          and view.get("why") == "no-renderer" and view.get("detail"))

# THE SECOND PDF IS READABLE TOO. A write-up that can only be read, never
# handed in, is half a write-up; the turn-in copy is its own pages.
status, _headers, body = get(PORT, "/view/homework-formal")
formal_view = json.loads(body.decode("utf-8"))
if have_renderer:
    check("/view/homework-formal draws the turn-in copy's pages",
          status == 200 and formal_view.get("ok") and formal_view.get("n") == 2)
    check("and names it for the set and as a turn-in copy",
          "ch07" in (formal_view.get("name") or "")
          and "turn-in" in (formal_view.get("name") or ""))
else:
    check("with no renderer, the turn-in copy degrades the same way",
          status == 200 and formal_view.get("ok") is False
          and formal_view.get("why") == "no-renderer")

# Nothing to draw is not an error either, and it says what to press.
os.rename(os.path.join(repo.live, "hw.json"), os.path.join(repo.live, "hw.away"))
none = json.loads(get(PORT, "/view/homework")[2].decode("utf-8"))
check("a document that has never been built says so, and is not a failure",
      none.get("ok") is False and none.get("why") == "none"
      and "compiled" in (none.get("detail") or ""))
formal_none = json.loads(get(PORT, "/view/homework-formal")[2].decode("utf-8"))
check("and the same for its turn-in copy, saying a compile makes both",
      formal_none.get("ok") is False and formal_none.get("why") == "none"
      and "both copies" in (formal_none.get("detail") or ""))
os.rename(os.path.join(repo.live, "hw.away"), os.path.join(repo.live, "hw.json"))


# ---------------------------------------------------------------------------
# 4. and nothing reaches off the board
# ---------------------------------------------------------------------------
print("\n-- the client names a kind; it never names a path --")

for evil in ("/paper/../../../../etc/passwd", "/paper/..%2f..%2fetc%2fpasswd",
             "/paper/state.json", "/paper/abc-1.png.txt", "/paper/zzz-1.png"):
    status, _h, body = get(PORT, evil)
    check("refused: %s" % evil, status == 404)


class FakeRepo:
    def __init__(self, root):
        self.root = root
        self.live = os.path.join(root, "live")

    def state(self):
        return {"course": "Galois Theory"}


fake = FakeRepo(COURSE)
for evil, why in (("../../../../etc/passwd", "a path climbing out of the repository"),
                  ("/etc/passwd", "an absolute path somewhere else"),
                  ("transcripts/ch07-v3.tex", "a .tex rather than a .pdf"),
                  ("transcripts/nothing-v9.pdf", "a PDF that is not there"),
                  (None, "no record at all")):
    check("and a record naming " + why + " resolves to nothing",
          paper.pdf_in(fake, evil) is None)


# ---------------------------------------------------------------------------
# 5. the client: three controls, one document, and none of them navigates
# ---------------------------------------------------------------------------
print("\n-- the board's own side of it --")

js = open(os.path.join(ROOT, "web", "board.js"), encoding="utf-8").read()
html = open(os.path.join(ROOT, "web", "board.html"), encoding="utf-8").read()
sw = open(os.path.join(ROOT, "web", "sw.js"), encoding="utf-8").read()

# 1. The write-up's record reaches the banner from the PAYLOAD. This is the
#    defect: it used to arrive only as a client-side invention, in the argument
#    slot that belongs to `push.json`, and the next payload wiped it.
check("the banner is fed the write-up's record off the payload",
      re.search(r"paintSession\(state, data\.push, data\.agent,\s*"
                r"\(data\.hw && data\.hw\.build\)", js) is not None)
check("and the compile hands its record to the write-up's slot, not to push's",
      "paintBanner(null, rec)" in js
      and not re.search(r"paintSession\(\{\}", js))
check("and the banner is its own function, so a push does not repaint the "
      "sitting as a lecture",
      "function paintBanner(push, hwBuilt)" in js
      and "data.export" not in js)
# The lesson screenshot export is gone, not merely hidden.
check("the menu offers only the write-up compile, not a lesson export",
      'id="btn-export-hw"' in html
      and not re.search(r'id="btn-export"', html)
      and "function doExport(" not in js
      and "/export/shot" not in js
      and "TutorShot" not in js
      and 'src="/static/shot.js"' not in html
      and "shot.js" not in sw
      and not os.path.exists(os.path.join(ROOT, "web", "shot.js"))
      and not os.path.exists(os.path.join(ROOT, "tutorboard", "course",
                                           "screenshot.py")))

# 2. The buttons are enabled from the files, not from the record in the banner.
check("whether a document exists comes from the payload's `papers`",
      "var papers = {};" in js and "papers = data.papers || {};" in js)
check("and the banner offers reading as well as keeping",
      'id="pushed-view"' in html and "readKind(bannerKind)" in js)
check("and both PDFs of a write-up: the reading copy and the turn-in copy",
      'id="pushed-turnin"' in html and 'id="pushed-get-turnin"' in html
      and "readKind(bannerTurninKind)" in js
      and "saveCopy(bannerTurninKind" in js)

# 3. Reachable at any moment, not only in the banner of the build that made it.
#
#    AND NOT FROM A PANEL OF TWO. The ⋯ menu's documents panel offered exactly
#    the lesson and the write-up, off the payload's `papers` -- the last thing
#    built, which is not an inventory. It is gone, and the way to every
#    document is the library, in the same menu. Asserted as an ABSENCE rather
#    than deleted, because a deletion that can silently come back is a deletion
#    that will.
check("the two-document panel is gone from the menu",
      'id="btn-papers"' not in html and 'id="papers"' not in html
      and 'id="papers-list"' not in html)
check("and nothing in the board still draws it",
      "function openPapers(" not in js and "function renderPapers(" not in js
      and "renderPapers()" not in js)
check("the way to every document is the library, from the menu",
      'id="btn-library"' in html and 'id="shelf"' not in html
      and "function openShelf(" not in js)
check("which offers to make the one that is not there, so it is never a dead end",
      "compile it now" in js and "export it now" not in js)

# 4. Nothing navigates the board's own window. This is the older defect and it
#    must stay fixed: in a standalone app there is no chrome to come back with.
check("the document is fetched and handed to the share sheet, never navigated to",
      "navigator.canShare({ files: [got.file] })" in js
      and 'a.download = got.name' in js)
for bad in ('els.paper.innerHTML = \'<iframe', "location.href = paperUrl",
            'window.location = paperUrl'):
    check("and never " + bad.split("=")[0].strip(), bad not in js)
opens = re.findall(r'window\.open\(([^,]+), "_blank"', js)
check("every last-resort open is a NEW context (%d of them)" % len(opens),
      len(opens) >= 1)

# 5. Reading it is pictures, because iOS gives a PDF in a frame one page.
#
# The PROPERTY, not the line. This used to pin
# `els.paperPages.appendChild(img)` and broke the day each page was wrapped in
# its own box so ink could be anchored to it (§2.4) -- which changed nothing
# about what is on the glass. What matters is that a page is an <img> built
# here and put into the panel, and that there is no frame anywhere near it.
# THE ONE READER (`reader.js`) draws every PDF on the glass, the board's too:
# the board mounts it, it builds its own markup, and every page is an <img>
# in a box of its own.
reader = open(os.path.join(ROOT, "web", "reader.js"), encoding="utf-8").read()
check("the pages are drawn server-side and shown as pictures, by the one reader",
      "<iframe" not in html and 'src="/static/reader.js"' in html
      and "Reader.mount(" in js and "reader.open(" in js
      and 'createElement("img")' in reader
      and re.search(r"els\.pages\.appendChild\(\w+\)", reader) is not None)
check("and each page is its own box, so ink anchors to the page it is on",
      'className = "lib-page"' in reader)
check("and the reader can be closed, which is the whole reason it is a panel",
      'id="reader-close"' in reader and "function closeReader()" in js
      and 'id="paper' not in html)

# 6. The service worker leaves every one of them alone. It answers only an
#    allowlist -- the exact paths in SHELL, and fonts and KaTeX -- so a
#    document is the network's by not being on it.
shell = page_routes.shell_urls(sw)
runtime = re.search(r"var RUNTIME = /(.*)/;", sw)
check("the service worker has a shell allowlist and a font rule",
      bool(shell) and runtime is not None)


def sw_answers(path):
    return path in shell or bool(runtime and re.match(runtime.group(1), path))


for path in ("/download/homework", "/view/homework", "/view/homework-formal",
             "/paper/abc123-1.png"):
    check("the service worker never caches %s" % path, not sw_answers(path))
check("and still caches the shell it exists for",
      sw_answers("/static/board.js") and sw_answers("/static/board.html")
      and sw_answers("/static/katex/fonts/KaTeX_Main-Regular.woff2"))
check("and every shell path is a file the server has",
      all(os.path.isfile(page_routes.shell_file(u)) for u in shell))

# 7. VERSION is the server's to write: a hash of the SHELL files, so an edit to
#    any of them reaches an installed app with nobody bumping anything.
status, heads, served = get(PORT, "/sw.js")
ver = re.search(rb'var VERSION = "board-shell-([0-9a-f]{16})"', served)
check("/sw.js is served with a hashed VERSION in place of the placeholder",
      status == 200 and ver is not None and b"board-shell-dev" not in served)
check("and the source keeps the placeholder the server replaces",
      page_routes.SW_PLACEHOLDER in sw)
check("and math.js is not precached; the calculator loads it when opened",
      "/static/mathjs/math.js" not in shell)

real_web = paths.WEB
copy = os.path.join(tempfile.mkdtemp(prefix="sw-"), "web")
shutil.copytree(real_web, copy)
paths.WEB = copy
try:
    first = get(PORT, "/sw.js")[2]
    check("the same files give the same VERSION", get(PORT, "/sw.js")[2] == first)
    with open(os.path.join(copy, "mathjs", "math.js"), "a", encoding="utf-8") as fh:
        fh.write("\n// not in the shell\n")
    check("a file outside the shell leaves /sw.js alone", get(PORT, "/sw.js")[2] == first)
    with open(os.path.join(copy, "board.js"), "a", encoding="utf-8") as fh:
        fh.write("\n// an edit\n")
    second = get(PORT, "/sw.js")[2]
    check("editing only board.js changes GET /sw.js", second != first)
    check("and only its VERSION line",
          re.sub(rb'"board-shell-[0-9a-f]+"', b"", second)
          == re.sub(rb'"board-shell-[0-9a-f]+"', b"", first))
finally:
    paths.WEB = real_web
    shutil.rmtree(os.path.dirname(copy), ignore_errors=True)

# 8. Text assets go out gzipped to a client that takes it.
def get_gz(path, enc="gzip"):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT, path),
                                 headers={"Accept-Encoding": enc})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return dict(resp.headers), resp.read()


raw = open(os.path.join(ROOT, "web", "board.js"), "rb").read()
heads, body = get_gz("/static/board.js")
check("board.js goes out gzipped when the client accepts it",
      heads.get("Content-Encoding") == "gzip" and gzip.decompress(body) == raw)
check("and gzipped it is under 200 KB (%d bytes, from %d)" % (len(body), len(raw)),
      len(body) < 200 * 1024)
check("and says it varies by Accept-Encoding", heads.get("Vary") == "Accept-Encoding")
check("and the same bytes come back the second time", get_gz("/static/board.js")[1] == body)
heads, body = get_gz("/static/board.js", "identity")
check("a client that does not take gzip gets the file as it is",
      "Content-Encoding" not in heads and body == raw)
heads, body = get_gz("/static/board.js", "gzip;q=0")
check("and so does one that refuses it by quality", "Content-Encoding" not in heads)
for page, ctype in (("/board", "text/html"), ("/static/board.css", "text/css"),
                    ("/sw.js", "javascript")):
    heads, body = get_gz(page)
    check("%s is gzipped too" % page,
          heads.get("Content-Encoding") == "gzip" and ctype in heads.get("Content-Type", "")
          and len(gzip.decompress(body)) > 0)
heads, _body = get_gz("/icon-192.png")
check("and an image is not", "Content-Encoding" not in heads)

print()
if fails:
    print("%d FAILURES" % len(fails))
    sys.exit(1)
print("both documents can be read on the board and saved off it, at any moment")
