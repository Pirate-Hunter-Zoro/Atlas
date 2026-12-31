#!/usr/bin/env python3
"""Annotating a PDF (T40).

    python3 test/annotating.py

A real server (`serve.py --port 0`) on a temp Atlas with one course, and a fake
opencode standing in for DeepSeek: it records its prompt.

  An uploaded slides.pdf renders in the reader, its ink persists, the upload
  wakes nothing, and after `board file` the PDF is in materials/ and its ink
  follows. The start screen's way, `POST /file` with a subject bound, does the
  same.
"""

import json
import os
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
BOARD = os.path.dirname(HERE)
ROOT = os.path.dirname(BOARD)
sys.path.insert(0, BOARD)

box = os.path.realpath(tempfile.mkdtemp(prefix="tutor-annotating-"))
CONFIG_HOME = os.path.join(box, "config")
os.environ["XDG_CONFIG_HOME"] = CONFIG_HOME
os.environ["BOARD_STATE_DIR"] = os.path.join(box, "state")
os.environ["BOARD_NO_TAILNET"] = "1"
os.environ["TUTORBOARD_TRASH"] = os.path.join(box, "trash")
for k in ("TUTORBOARD_SESSION", "TUTORBOARD_TURN", "TUTORBOARD_PORT"):
    os.environ.pop(k, None)

from tutorboard import sessionbranch, sessions  # noqa: E402
from tutorboard.course import burn, paper  # noqa: E402
from tutorboard.server.routes import writing  # noqa: E402


def session_subject(sid, rel="courses/Demo"):
    """The subject directory `rel` inside session `sid`'s branch worktree:
    a session writes tracked and filed files there, and main receives them
    only at End."""
    ws = sessionbranch.workspace(sid, atlas)
    if not ws:
        raise RuntimeError("no branch worktree for session %s" % sid)
    return os.path.join(ws["root"], *rel.split("/"))

fails = []


def check(name, cond, detail=""):
    if cond:
        print("ok   " + name)
    else:
        fails.append(name)
        print("FAIL " + name + (("\n       " + str(detail)[:800]) if detail else ""))


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb" if isinstance(data, bytes) else "w") as fh:
        fh.write(data)


def git(*args):
    return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t",
                           "-c", "commit.gpgsign=false"] + list(args), cwd=atlas,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True)


# ---------------------------------------------------------------------------
# the fake opencode
# ---------------------------------------------------------------------------
CALLS = os.path.join(box, "calls.jsonl")
FAKE = os.path.join(box, "bin", "fake-provider")
write(FAKE, r'''#!/usr/bin/env python3
import json, os, sys
prompt = sys.argv[-1]
sid = os.path.basename(os.environ.get("TUTORBOARD_SESSION", ""))
rec = {"sid": sid, "prompt": prompt, "cwd": os.getcwd()}
with open(%(calls)r, "a") as fh:
    fh.write(json.dumps(rec) + "\n")
''' % {"calls": CALLS})
os.chmod(FAKE, 0o755)
write(os.path.join(CONFIG_HOME, "tutor-board", "config.json"), json.dumps({
    "concurrency": 2,
    "headless_timeout": 120, "doing_timeout": 180, "handoff_timeout": 60,
}))
write(os.path.join(CONFIG_HOME, "tutor-board", "keys.env"), "DEEPSEEK_API_KEY=sk-test\n")
os.chmod(os.path.join(CONFIG_HOME, "tutor-board", "keys.env"), 0o600)
os.environ["TUTORBOARD_OPENCODE"] = FAKE


def calls(sid):
    try:
        with open(CALLS) as fh:
            return [r for r in map(json.loads, fh) if r["sid"] == sid]
    except OSError:
        return []


# ---------------------------------------------------------------------------
# a temp Atlas: one course, the root's ignore rules
# ---------------------------------------------------------------------------
atlas = os.path.join(box, "atlas")
write(os.path.join(atlas, "courses", "Demo", "tutorboard.json"),
      json.dumps({"name": "Demo"}))
write(os.path.join(atlas, "courses", "Demo", "TUTOR.md"), "# Demo\n")
shutil.copyfile(os.path.join(ROOT, ".gitignore"), os.path.join(atlas, ".gitignore"))
git("init", "-q", "-b", "main")
git("add", "-A")
git("commit", "-qm", "fixture")
demo = os.path.join(atlas, "courses", "Demo")


def png(path, w=120, h=160, rgb=(250, 250, 245)):
    """An 8-bit RGB PNG, plain enough for `burn._png_parts`."""
    row = b"\x00" + bytes(rgb) * w
    raw = zlib.compress(row * h)

    def chunk(kind, body):
        return (struct.pack(">I", len(body)) + kind + body
                + struct.pack(">I", zlib.crc32(kind + body) & 0xffffffff))
    write(path, b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(
        ">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", raw) + chunk(b"IEND", b""))
    return path


def a_pdf(path):
    """A one-page PDF, written by `burn._write_pdf` from a plain picture."""
    pic = png(os.path.join(box, "page.png"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    burn._write_pdf(path, [(pic, 120, 160, b"", 360.0, 480.0)])
    return path


class Server(object):
    def __init__(self):
        self.p = subprocess.Popen(
            [sys.executable, os.path.join(BOARD, "serve.py"), "--port", "0",
             "--atlas", atlas], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            universal_newlines=True, start_new_session=True)
        self.port = None
        self.lines = []
        for line in self.p.stderr:
            self.lines.append(line)
            if "listening on http://" in line:
                self.port = int(line.split("http://", 1)[1].split("/")[0].split(":")[1])
                break
        threading.Thread(target=self._drain, daemon=True).start()

    def _drain(self):
        for line in self.p.stderr:
            self.lines.append(line)

    def call(self, path, body=None, raw=None, headers=None):
        data = raw if raw is not None else (
            json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(
            "http://127.0.0.1:%d%s" % (self.port, path), data=data,
            method="POST" if data is not None else "GET",
            headers=headers or {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.status, r.read(), r.headers
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read(), exc.headers

    def js(self, path, body=None, **kw):
        status, raw, _h = self.call(path, body, **kw)
        try:
            return status, json.loads(raw.decode("utf-8"))
        except ValueError:
            return status, {}

    def stop(self):
        try:
            self.p.send_signal(signal.SIGTERM)
            self.p.wait(30)
        except (OSError, subprocess.TimeoutExpired):
            self.p.kill()


def upload(server, sid, name, data):
    b = "----annotating"
    body = ("--%s\r\nContent-Disposition: form-data; name=\"f0\"; filename=\"%s\"\r\n"
            "Content-Type: application/pdf\r\n\r\n" % (b, name)).encode() + data
    body += ("\r\n--%s--\r\n" % b).encode()
    return server.js("/s/%s/upload" % sid, raw=body, headers={
        "Content-Type": "multipart/form-data; boundary=%s" % b})


def stroke(y):
    p = []
    for i in range(12):
        p += [0.2 + 0.05 * i, y]
    return {"c": "#d01010", "w": 3.0, "p": p, "pr": [0.6] * 12, "pg": 1}


def inbox(sid):
    try:
        with open(os.path.join(atlas, "sessions", sid, "inbox", "messages.jsonl")) as fh:
            return [json.loads(l) for l in fh if l.strip()]
    except OSError:
        return []


server = None
try:
    server = Server()
    check("serve.py comes up on an ephemeral port", server.port, "".join(server.lines))

    # -----------------------------------------------------------------------
    # annotating a PDF
    # -----------------------------------------------------------------------
    if not paper.renderer(paper.raster_env()):
        print("-- no pdftoppm and no Ghostscript here; the PDF half is skipped")
        raise SystemExit
    status, got = server.js("/sessions/new", {"title": "Annotate slides.pdf"})
    sa = got["id"]
    with open(a_pdf(os.path.join(box, "in", "slides.pdf")), "rb") as fh:
        original = fh.read()
    status, got = upload(server, sa, "slides.pdf", original)
    check("an uploaded slides.pdf lands in the session's uploads/, with the id the "
          "reader opens it as",
          status == 200 and got.get("files") == [{"name": "slides.pdf",
                                                  "size": len(original),
                                                  "doc": "uploads-slides"}], got)
    lines = inbox(sa)
    check("the upload wakes nothing: one [uploaded] line, wake false",
          len(lines) == 1 and lines[0]["text"].startswith("[uploaded] slides.pdf (")
          and lines[0]["wake"] is False, lines)
    # The payload is rebuilt on the hub's next tick, about a second away.
    for _ in range(50):
        state = server.js("/s/%s/board.json" % sa)[1]
        if state.get("uploads"):
            break
        time.sleep(0.1)
    check("the session drawer lists it as a readable PDF",
          [u.get("doc") for u in state.get("uploads", [])] == ["uploads-slides"])

    status, seen = server.js("/s/%s/seen" % sa, {
        "doc": {"id": "uploads-slides", "page": 1, "name": "slides.pdf"}})
    rec = json.load(open(os.path.join(atlas, "sessions", sa, "session.json")))
    check("POST /seen records the document on the glass",
          status == 200 and seen.get("ok")
          and rec.get("doc") == {"id": "uploads-slides", "page": 1,
                                 "name": "slides.pdf"}, rec.get("doc"))
    start = [s for s in server.js("/sessions.json")[1].get("sessions", [])
             if s["id"] == sa]
    check("and the start screen's row resumes it, on its page",
          start and start[0]["url"] == "/s/%s/board#/s/%s/doc/uploads-slides/p1"
          % (sa, sa), start)

    for bad in (float("inf"), True, "5", 0, 10000):
        status, seen = server.js("/s/%s/seen" % sa,
                                 {"doc": {"id": "uploads-slides", "page": bad}})
        rec = json.load(open(os.path.join(atlas, "sessions", sa, "session.json")))
        check("POST /seen refuses a page of %r and records nothing" % (bad,),
              status == 400 and rec.get("doc") == {
                  "id": "uploads-slides", "page": 1, "name": "slides.pdf"},
              (status, rec.get("doc")))

    status, view = server.js("/s/%s/view/doc/uploads-slides" % sa)
    check("it renders in the reader", status == 200 and view.get("ok")
          and len(view.get("pages") or []) == 1, view)
    key = "doc/uploads-slides/p1"
    status, _ = server.js("/s/%s/annotate/save" % sa, {"card": key,
                                                      "strokes": [stroke(0.5)]})
    check("ink on its page is saved", status == 200)
    view = server.js("/s/%s/view/doc/uploads-slides" % sa)[1]
    check("and comes back with the pages, as a reload asks for them",
          (view.get("ink") or {}).get(key) == [stroke(0.5)], view.get("ink"))
    check("no turn ran for any of it", not calls(sa))

    sessions.bind(sa, "courses/Demo", base=atlas)
    p = subprocess.run([sys.executable, os.path.join(BOARD, "bin", "board"), "file",
                        "slides.pdf", "--session", sa], cwd=atlas,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       universal_newlines=True, env=dict(os.environ,
                                                         TUTORBOARD_COURSES=atlas))
    check("`board file` puts the PDF in materials/",
          p.returncode == 0
          and os.path.isfile(os.path.join(session_subject(sa), "materials",
                                          "slides.pdf"))
          and not os.path.isfile(os.path.join(demo, "materials",
                                              "slides.pdf")), p.stdout)
    rec = json.load(open(os.path.join(atlas, "sessions", sa, "session.json")))
    check("filing rewrites the stored document id to the new one",
          (rec.get("doc") or {}).get("id") == "materials-slides"
          and rec["doc"].get("page") == 1, rec.get("doc"))
    start = [s for s in server.js("/sessions.json")[1].get("sessions", [])
             if s["id"] == sa]
    check("and its resume address follows the document",
          start and start[0]["url"]
          == "/s/%s/board#/s/%s/doc/materials-slides/p1" % (sa, sa), start)
    status, _ = server.js("/s/%s/seen" % sa, {"doc": None})
    rec = json.load(open(os.path.join(atlas, "sessions", sa, "session.json")))
    start = [s for s in server.js("/sessions.json")[1].get("sessions", [])
             if s["id"] == sa]
    check("POST /seen {doc: null} clears it, back to the bare board",
          rec.get("doc") is None and start and start[0]["url"] == "/s/%s/board" % sa,
          (rec.get("doc"), start))
    status, lib = server.js("/library.json?subject=courses/Demo")
    mats = [d for d in lib.get("documents", []) if d.get("group") == "material"]
    check("the library lists it as a material", [d["id"] for d in mats]
          == ["materials-slides"], [d.get("id") for d in lib.get("documents", [])])
    view = server.js("/s/%s/view/doc/materials-slides" % sa)[1]
    check("and its ink follows, under the id the library gives it",
          (view.get("ink") or {}).get("doc/materials-slides/p1") == [stroke(0.5)]
          and key not in (view.get("ink") or {}), view.get("ink"))
    status, mj = server.js("/s/%s/materials.json" % sa)
    check("the drawer's materials row opens it in the reader",
          [m.get("doc") for m in mj.get("materials", [])] == ["materials-slides"], mj)
    lv = server.js("/library/view/materials-slides?subject=courses/Demo")[1]
    check("and the library's reader shows the same ink",
          (lv.get("ink") or {}).get("doc/materials-slides/p1") == [stroke(0.5)])
    check("still no waking line in the session",
          not [l for l in inbox(sa) if l.get("wake") is not False] and not calls(sa),
          inbox(sa))

    # The start screen's way: bound first, then POST /file.
    sb = server.js("/sessions/new", {"title": "Annotate deck.pdf"})[1]["id"]
    server.js("/s/%s/bind" % sb, {"subject": "courses/Demo"})
    upload(server, sb, "deck.pdf", original)
    server.js("/s/%s/annotate/save" % sb, {"card": "doc/uploads-deck/p1",
                                          "strokes": [stroke(0.3)]})
    status, filed = server.js("/s/%s/file" % sb, {"upload": "deck.pdf"})
    check("POST /file files the upload into materials/ and names its new id",
          status == 200 and filed.get("doc") == "materials-deck"
          and filed.get("to") == "materials/deck.pdf", filed)
    check("and the ink drawn while bound followed it",
          os.path.isfile(writing.ann_path(type("R", (), {"doc_ink": os.path.join(
              session_subject(sb), ".ink"), "notes": ""}),
              "doc/materials-deck/p1")))
    status, _ = server.js("/s/%s/file" % sb, {"upload": "deck.pdf"})
    check("a second filing of it is refused", status == 400)
except SystemExit:
    pass
finally:
    if server is not None:
        server.stop()
    shutil.rmtree(box, ignore_errors=True)

print("%d FAILURES" % len(fails) if fails else
      "a PDF is written on, kept and filed")
sys.exit(1 if fails else 0)
