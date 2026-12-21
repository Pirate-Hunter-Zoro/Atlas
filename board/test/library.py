#!/usr/bin/env python3
"""Everything a workspace has written, and the ink on one of them.

The shape is discovered rather than registered, and the two layouts that already
exist in this repository have to satisfy it without moving: a flat pair of
`.tex`/`.pdf` walkthroughs in a `docs/` directory, and four stems -- manuscript,
supplement, cover letter, checklist -- sharing one `paperN-*` directory in three
formats each.

What is guarded here is that, the document pages coming back with their ink, the
formal turn-in copy beside the reading one, and the routes that remain. Document
feedback rounds, the ledger and the revision turns are gone: their routes must
404 and their library machinery must not be there.
"""

import importlib.util
import json
import os
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tutorboard.course import library
from tutorboard.course import repo as course_repo
from tutorboard.server import handler, hub, tikz
from tutorboard.runner import service as runner_service  # noqa: E402

fails = []


def check(name, cond, detail=""):
    if cond:
        print("ok   " + name)
    else:
        fails.append(name)
        print("FAIL " + name + (("\n       " + str(detail)[:600]) if detail else ""))


# ---------------------------------------------------------------------------
# a workspace in both of the shapes that already exist
# ---------------------------------------------------------------------------
tmp = tempfile.mkdtemp(prefix="tutor-library-")
with open(os.path.join(tmp, "tutorboard.json"), "w", encoding="utf-8") as fh:
    json.dump({"name": "Test Workspace"}, fh)


def put(rel, text="", size=0):
    where = os.path.join(tmp, rel)
    os.makedirs(os.path.dirname(where), exist_ok=True)
    with open(where, "w", encoding="utf-8") as fh:
        fh.write(text or ("x" * size))
    return where


def put_pdf(rel, pages=1):
    """A real, valid PDF, so the page renderer can draw it. Written out here
    rather than compiled: this suite must run with no LaTeX."""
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
    where = os.path.join(tmp, rel)
    os.makedirs(os.path.dirname(where), exist_ok=True)
    with open(where, "wb") as fh:
        fh.write(out)
    return where


# Speech-Lab's shape: a beamer source and its PDF, in `docs/`.
put("docs/stage1_pipeline_walkthrough.tex",
    "\\documentclass[aspectratio=169]{beamer}\n\\usetheme{Boadilla}\n"
    "\\title{How Audio Becomes a Transcript}\n")
put("docs/stage1_pipeline_walkthrough.pdf", size=40000)
# A second document in the same directory, whose source is newer than its PDF.
put("docs/stage2_reference_walkthrough.pdf", size=40000)
time.sleep(0.02)
put("docs/stage2_reference_walkthrough.tex",
    "\\documentclass[aspectratio=169]{beamer}\n"
    "\\title{Did the Computer Hear It Right?}\n")

# Cohort-Study's shape: four stems in one directory, three formats each.
for stem, title in (("manuscript", "TRD prediction from EHR text"),
                    ("supplement", "Supplement M1. Source data"),
                    ("cover_letter", "Cover letter"),
                    ("tripod_ai_checklist", "Completed TRIPOD+AI checklist")):
    put("paper1-trd/%s.md" % stem, "<!-- built, not edited -->\n\n# %s\n" % title)
    put("paper1-trd/%s.pdf" % stem, size=30000)
    put("paper1-trd/%s.docx" % stem, size=30000)

# A piece of a document: one section, cut from the manuscript above.
put("paper1-trd/parts/manuscript/04-methods.md", "# Methods\n")
put("paper1-trd/parts/manuscript/04-methods.docx", size=30000)

# AND THE DIRECTORY NOTHING MAY OFFER. `references/` is papers by other
# people. A document that reaches a person's library is a document they may
# then hand to a turn.
put("references/e_value_ann_intern_med.pdf", size=60000)

library.forget()
found = library.documents(tmp)
by_id = {d["id"]: d for d in found}
where = sorted(set(d["dir"] for d in found))


def one(title):
    for d in found:
        if d["title"] == title:
            return d
    return None


check("the flat pair in docs/ is two documents, not four files",
      len([d for d in found if d["dir"] == "docs"]) == 2)
check("and the four stems in one directory are four documents, not twelve",
      len([d for d in found if d["dir"] == "paper1-trd"]) == 4)
check("a document carries every format it has",
      sorted(one("TRD prediction from EHR text")["formats"])
      == ["docx", "md", "pdf"])

# NOTHING IS DECLARED. The title and the kind come out of the source.
check("a .tex source is an article",
      one("How Audio Becomes a Transcript")["kind"] == "article")
check("and a .md source is Markdown",
      one("TRD prediction from EHR text")["kind"] == "markdown")
check("the title comes from the .tex rather than from the filename",
      bool(one("Did the Computer Hear It Right?")))
check("and from the first heading of a .md, past the comment above it",
      bool(one("Completed TRIPOD+AI checklist")))
check("a document whose source names no title is called after its file",
      library._from_source("", "fleet_walkthrough")[0] == "fleet walkthrough")

# STALE IS ARITHMETIC, not a record.
check("a source newer than its PDF is reported stale",
      one("Did the Computer Hear It Right?")["stale"] is True)
check("and one older than its PDF is not",
      one("How Audio Becomes a Transcript")["stale"] is False)

# A PIECE IS OFFERED, so a section can be read alone -- tagged, after every
# whole, and naming the whole it was cut from.
pieces = [d for d in found if "parts" in (d["dir"] or "")]
check("a piece of a document is offered as a piece of the one it was cut from",
      len(pieces) == 1 and pieces[0]["piece"] is True
      and pieces[0]["whole"] == one("TRD prediction from EHR text")["id"])
check("and it comes after every whole document",
      found.index(pieces[0]) == len(found) - 1)
check("and it is not counted among the documents of its directory's parent",
      len([d for d in found if d["dir"] == "paper1-trd"]) == 4)
check("somebody else's reference library is not in the library",
      not [d for d in found if "references" in (d["dir"] or "")])

# AN ID, NEVER A PATH.
ident = one("How Audio Becomes a Transcript")["id"]
check("a document is found by the id it was given",
      (library.find(tmp, ident) or {}).get("title")
      == "How Audio Becomes a Transcript")
for bad in ("docs/stage1_pipeline_walkthrough.pdf", "../../etc/passwd",
            "references-e-value-ann-intern-med", ""):
    check("a name that is not one of ours resolves to nothing: %r" % bad,
          library.find(tmp, bad) is None)
check("every id is distinct, so two documents never answer to one name",
      len(by_id) == len(found))

# ---------------------------------------------------------------------------
# the write-up's two PDFs
# ---------------------------------------------------------------------------
repo = course_repo.Repo(tmp, os.path.join(tmp, "live"))
flat = one("TRD prediction from EHR text")
put("writeups/serve-harness/serve-harness.tex",
    "\\documentclass{article}\n\\title{How the serve harness works}\n")
put_pdf("writeups/serve-harness/serve-harness.pdf", pages=2)
# The formal turn-in copy beside it: an alternate of the same document, not a
# second row (`_walk` skips its stem).
put_pdf("writeups/serve-harness/serve-harness-formal.pdf")
library.forget()
found = library.documents(tmp)
mine = one("How the serve harness works")
check("a document the board made in writeups/ is found the same way", bool(mine))
check("and its formal turn-in copy is an alternate of that same document",
      mine.get("turnin_pdf") is True
      and mine.get("turnin") == "writeups/serve-harness/serve-harness-formal.pdf"
      and not any(d.get("stem") == "serve-harness-formal" for d in found),
      (mine.get("turnin"), [d.get("stem") for d in found]))
check("document records carry no feedback rounds, ledger or wiped ink",
      all(not any(k in d for k in ("notes", "ledger", "wiped")) for d in found))

# ---------------------------------------------------------------------------
# ink on a document page
# ---------------------------------------------------------------------------
from tutorboard.server.routes import writing as writing_route          # noqa: E402


def ink(key, strokes=3, png=True):
    """Marks on one page, saved exactly the way `/annotate/save` saves them."""
    os.makedirs(repo.notes, exist_ok=True)
    stem = writing_route.ann_file(key)
    with open(os.path.join(repo.notes, stem + ".json"), "w", encoding="utf-8") as fh:
        json.dump({"card": key, "sent": False,
                   "strokes": [{"p": [[0.1, 0.1], [0.2, 0.2]]}] * strokes}, fh)
    if png:
        with open(os.path.join(repo.notes, stem + ".png"), "wb") as fh:
            fh.write(b"\x89PNG\r\n\x1a\n")


check("every id is short enough to be an annotation key",
      all(len(d["id"]) <= library.IDENT_MAX for d in library.documents(tmp)))

marked = mine
idents = library.mark_idents(tmp, marked)
check("a document can be marked under its library name",
      marked["id"] in idents)
check("and under the drawer's name for the same file, which is where marking "
      "works today",
      library.drawer_ident(tmp, library.path_of(tmp, marked, ".pdf")) in idents)

ink("doc/%s/p1" % marked["id"], strokes=4)
ink("doc/%s/p2" % idents[-1], strokes=2, png=False)
back = library.ink(repo, marked)
check("the pages of a document carry the strokes already on them",
      sorted(back) == sorted(["doc/%s/p1" % marked["id"],
                              "doc/%s/p2" % idents[-1]]))
check("as coordinates, which is what puts them back in the same place",
      len(back["doc/%s/p1" % marked["id"]]) == 4)
check("and a document nobody has drawn on carries none, rather than somebody "
      "else's marks",
      library.ink(repo, [d for d in library.documents(tmp)
                         if d["title"] == "How Audio Becomes a Transcript"][0])
      == {})
counts = {d["id"]: d["marks"] for d in library.status(repo)["documents"]}
check("the document's row says how much ink is on it",
      counts.get(marked["id"]) == {"pages": 2, "strokes": 6})
check("and the status carries no ledger or wiped ink",
      not any(any(k in d for k in ("ledger", "notes", "wiped"))
              for d in library.status(repo)["documents"]))

# ---------------------------------------------------------------------------
# a machine with no poppler on it
# ---------------------------------------------------------------------------
# HOW MANY PAGES is asked of `pdfinfo`, because a modern PDF keeps its page tree
# in a compressed object stream and counting `/Type /Page` in the bytes finds
# nothing at all. A machine without poppler therefore has to show NO count
# rather than a wrong one -- and every other thing the library knows about a
# document comes off the source file, so nothing else may go with it.
from tutorboard.course import paper as course_paper                   # noqa: E402

ONE_PAGE = (b"%PDF-1.4\n"
            b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
            b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
            b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\n"
            b"trailer<</Root 1 0 R/Size 4>>\n%%EOF\n")
os.makedirs(os.path.join(tmp, "writeups", "one-page"), exist_ok=True)
with open(os.path.join(tmp, "writeups", "one-page", "one-page.tex"), "w",
          encoding="utf-8") as fh:
    fh.write("\\documentclass{article}\n\\title{A document of one page}\n")
with open(os.path.join(tmp, "writeups", "one-page", "one-page.pdf"), "wb") as fh:
    fh.write(ONE_PAGE)

real_env = course_paper.raster_env
course_paper.raster_env = lambda: dict(os.environ, PATH="/nonexistent")
library.forget()
blind = library.documents(tmp)
course_paper.raster_env = real_env
library.forget()
sighted = library.documents(tmp)

check("with no poppler on the machine, every document is still listed",
      len(blind) == len(sighted) and len(blind) >= 7)
check("and every one of them still has its title, its kind and its formats",
      [(d["title"], d["kind"], d["formats"]) for d in blind]
      == [(d["title"], d["kind"], d["formats"]) for d in sighted])
counted = {d["title"]: d["pages"] for d in sighted}
check("a machine WITH poppler counts the pages of a document that has some",
      counted.get("A document of one page") == 1)
check("and what is missing without it is the count, missing rather than wrong",
      all(d["pages"] == 0 for d in blind))
check("and staleness still works, because it is arithmetic on two mtimes",
      [d["stale"] for d in blind] == [d["stale"] for d in sighted])

# ---------------------------------------------------------------------------
# the routes, over real HTTP
# ---------------------------------------------------------------------------
woken = []
runner_service.wake = lambda r: woken.append(r) or True

worker = tikz.TikzWorker(repo)
worker.start()
board = hub.Hub(repo, worker)
board.payload = json.dumps(board.build())

sock = socket.socket()
sock.bind(("127.0.0.1", 0))
port = sock.getsockname()[1]
sock.close()

httpd = ThreadingHTTPServer(("127.0.0.1", port), handler.Handler)
httpd.daemon_threads = True
httpd.repo = repo
httpd.hub = board
threading.Thread(target=httpd.serve_forever, daemon=True).start()
BASE = "http://127.0.0.1:%d" % port


def get(path):
    try:
        with urllib.request.urlopen(BASE + path, timeout=30) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(raw)
        except ValueError:
            return exc.code, raw


def post(path, body):
    req = urllib.request.Request(BASE + path, method="POST",
                                 data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(raw)
        except ValueError:
            return exc.code, raw


try:
    with open(repo.state_path, "w", encoding="utf-8") as fh:
        json.dump({"course": "Test Workspace", "session": "lecture",
                   "chapter": "Ch 2 — the estimator"}, fh)
    with open(os.path.join(repo.cards, "0001-lesson.md"), "w",
              encoding="utf-8") as fh:
        fh.write("---\nkind: lesson\n---\nSomebody is mid-proof.\n")
    state_before = open(repo.state_path, encoding="utf-8").read()

    status, body = get("/library.json")
    check("the page can ask what this workspace has written",
          status == 200 and len(body.get("documents") or []) >= 7)
    check("and is told where a new document goes",
          body.get("writeups") == "writeups")
    check("state.json is byte-identical after reading the library",
          open(repo.state_path, encoding="utf-8").read() == state_before)
    check("no card was written",
          [n for n in sorted(os.listdir(repo.cards)) if n.endswith(".md")]
          == ["0001-lesson.md"])

    status, body = get("/library/view/" + marked["id"])
    check("asking for the pages of a document draws them and returns its ink",
          status == 200 and body.get("ok") is True
          and len(body.get("pages") or []) == 2
          and "doc/%s/p1" % marked["id"] in (body.get("ink") or {})
          and "doc/%s/p2" % idents[-1] in (body.get("ink") or {}),
          body)
    check("with the build on the glass and the rebuilt flag",
          isinstance(body.get("build"), dict) and body["build"].get("digest")
          and "rebuilt" in body)
    check("and nothing about a wipe or a ledger in the reply",
          "wiped" not in body and "builds" not in body and "ledger" not in body)
    status, body = get("/library/view/not-a-document")
    check("and a name that is not one of ours draws nothing",
          status == 200 and body.get("ok") is False and body.get("why") == "none")

    # THE TURN-IN COPY IS A ROUTE OF ITS OWN, for the same document. The
    # formal PDF beside the reading one is drawn by the same renderer, tagged
    # so the reader can say which copy is on the glass.
    status, body = get("/library/turnin/" + mine["id"])
    check("a write-up's formal turn-in copy is served as pages too",
          status == 200 and body.get("ok") is True
          and body.get("kind") == "turn-in", body)
    status, body = get("/library/turnin/not-a-document")
    check("and a document nobody has has no turn-in copy",
          status == 200 and body.get("ok") is False and body.get("why") == "none")
    with urllib.request.urlopen(BASE + "/library/download/" + mine["id"],
                                timeout=30) as resp:
        head = resp.read(5)
    check("and the formal turn-in PDF downloads as a file",
          head == b"%PDF-", head)

    # THE ROUND ROUTES ARE GONE.
    for path in ("/library/stamp", "/library/note/%s/2026-01-01-v1.md" % marked["id"],
                 "/library/ledger/" + marked["id"],
                 "/library/evidence/%s/a/b" % marked["id"],
                 "/library/feedback"):
        status, body = get(path)
        check("removed GET %s is 404" % path, status == 404, (status, body))
    for path in ("/library/feedback", "/library/ledger/preview",
                 "/library/ledger/state"):
        status, body = post(path, {"document": marked["id"], "text": "x"})
        check("removed POST %s is 404" % path, status == 404, (status, body))
    check("reading the library woke no turn", not woken)
finally:
    httpd.shutdown()

# ---------------------------------------------------------------------------
# the removed machinery is not in the modules or the prompts
# ---------------------------------------------------------------------------
from tutorboard import sense, sessions                              # noqa: E402
from tutorboard.runner import prompts as runner_prompts             # noqa: E402
from tutorboard.runner import turn as runner_turn                   # noqa: E402

check("the ledger module is gone",
      importlib.util.find_spec("tutorboard.course.ledger") is None)
check("library.py has no notes, rounds or wiping functions",
      not any(hasattr(library, name) for name in (
          "notes", "note_text", "next_note", "feedback_dir", "write_note",
          "marks", "clean_ask", "last_round_landed", "wipe_delivered", "strip",
          "wiped", "buried_all", "hand_over", "_settle", "stamp", "find_any")))
check("sessions has no round settling step", not hasattr(sessions, "_settle"))
check("sense has no REVISE_SENSE or revise_sense",
      not hasattr(sense, "REVISE_SENSE") and not hasattr(sense, "revise_sense"))
check("there is no revise prompt or revise routing",
      not hasattr(runner_prompts, "HEADLESS_REVISE_PROMPT")
      and not os.path.isfile(os.path.join(
          os.path.dirname(runner_prompts.__file__), "prompts", "revise.md"))
      and runner_turn.turn_prompt("revise") is runner_prompts.HEADLESS_FIRST_PROMPT
      and runner_turn.context_plan("revise") == (True, True))

print()
if fails:
    print("%d FAILURES" % len(fails))
    sys.exit(1)
print("a workspace's documents are one list, with ink on them and no feedback rounds")
