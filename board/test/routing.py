#!/usr/bin/env python3
"""The two-session harness: one server, two sessions bound to different
subjects, and no route reads or writes across them.

Every route each module answers is discovered from its source, and every one
is in DRIVE with its class -- the class the module's own table gives it:

    session   driven under `/s/A/` and `/s/B/`: its writes land only in that
              session or its subject, its reply and the commands it runs carry
              nothing of the other, and unprefixed it is 404
    subject   the same under both prefixes, and unprefixed with `?subject=`
              it writes only that subject, or the session `runner_route`
              chose, and nothing of the other session
    atlas     unprefixed only: it writes into neither session (unless it is an
              ask, checked by name below), and under `/s/A/` it is 404
    both      a session route that the handler also answers unprefixed with an
              answer of its own (`/health`, the library page, `/paper/`)

A route the modules answer that DRIVE does not list fails the harness.

The unprefixed table is driven too, and the asks that reach another subject's
tutor are followed into the session they land in.
"""

import hashlib
import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

tmp = tempfile.mkdtemp(prefix="tutor-routing-")
atlas = os.path.join(os.path.realpath(tmp), "Atlas")
os.environ["BOARD_STATE_DIR"] = os.path.join(tmp, ".state")
os.environ["TUTORBOARD_TRASH"] = os.path.join(tmp, ".trash")
os.environ["XDG_CONFIG_HOME"] = os.path.join(tmp, ".config")
os.environ["TUTORBOARD_COURSES"] = atlas
os.environ["TUTORBOARD_PAGES"] = os.path.join(tmp, ".pages")

import threading                                              # noqa: E402

from tutorboard import mapbuild, sessions                     # noqa: E402
from tutorboard.course import repo as course_repo             # noqa: E402
from tutorboard.server import app, handler, registry          # noqa: E402
from tutorboard.runner import service as runner_service  # noqa: E402

fails = []


def check(name, cond):
    if cond:
        print("ok   " + name)
    else:
        fails.append(name)
        print("FAIL " + name)


# A closed stream is noticed at the next ping; make that quick.
handler.PING_SECONDS = 0.5

# ---------------------------------------------------------------------------
# nothing here starts a process: every command a route would run is recorded
# ---------------------------------------------------------------------------
CALLS = []


def _wake(repo):
    CALLS.append({"fn": "wake", "session": repo.live, "root": repo.root})
    return False


from tutorboard.lesson import git as lesson_git               # noqa: E402

runner_service.wake = _wake


def recorder(name, answer):
    """A stand-in for a builder or a push: records what it was handed."""
    def run(*args, **kw):
        CALLS.append({"fn": name, "args": [getattr(a, "live", a) for a in args
                                           if isinstance(a, str) or hasattr(a, "live")],
                      "root": [getattr(a, "root", None) for a in args],
                      "kw": dict(kw)})
        return dict(answer)
    return run


lesson_git.run_push = recorder("push", {"ok": True, "detail": "pushed"})
lesson_git.run_hw_build = recorder("hw", {"ok": True, "detail": "built"})

# ---------------------------------------------------------------------------
# the fixture: an Atlas tree with three subjects and a session on two of them
# ---------------------------------------------------------------------------
SUBJECT = {"A": "courses/Alpha", "B": "courses/Beta"}
LONE = "courses/Gamma"           # a course with no session open on it
PROJECT = "projects/Delta"       # a project holds no write-up
MEDIA = {"A": "media/Media-A", "B": "media/Media-B"}
MMARK = {"A": "media-alpha-marker-4b6e", "B": "media-beta-marker-8c1d"}
MARK = {"A": "alpha-marker-7f3c", "B": "beta-marker-91d2"}
DOC = {"A": "alpha-notes", "B": "beta-notes"}


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


for who, rel in list(SUBJECT.items()) + [("G", LONE)] + [("P", PROJECT)]:
    write(os.path.join(atlas, rel, "tutorboard.json"),
          json.dumps({"name": os.path.basename(rel)}))
    if who in DOC:
        d = os.path.join(atlas, rel, "docs", DOC[who])
        write(os.path.join(d, "doc.json"), json.dumps(
            {"title": "notes " + MARK[who], "source": DOC[who] + ".md",
             "sessions": [], "asked_at": "2026-10-01 10:00:00"}))
        write(os.path.join(d, DOC[who] + ".md"), "# Notes\n\n%s\n" % MARK[who])
        # One tracked source file at the same path in each, for /source/.
        write(os.path.join(atlas, rel, "src", "tool.py"),
              "# %s\n" % MARK[who] + "def tool(x):\n    return x\n" * 12)

for who, rel in MEDIA.items():
    write(os.path.join(atlas, rel, "tutorboard.json"),
          json.dumps({"name": os.path.basename(rel), "medium": "book"}))
    write(os.path.join(atlas, rel, "progress.json"),
          json.dumps({"positions": [MMARK[who]]}))
    write(os.path.join(atlas, rel, "guide.json"), json.dumps({"sections": {
        "Cast": [], "Places and factions": [], "Terms": [], "Timeline": [],
        "Open questions": [], "Previously": []}}))
    write(os.path.join(atlas, rel, "map.json"), json.dumps({
        "books": [{"id": "mb", "title": "Book " + MMARK[who],
                   "revealed_at": MMARK[who]}],
        "chapters": [{"id": "mc", "book": "mb", "title": "Chap",
                      "revealed_at": MMARK[who],
                      "summary": [{"text": MMARK[who],
                                   "revealed_at": MMARK[who]}]}],
        "characters": [{"id": "mh", "name": "Hero " + MMARK[who],
                        "aliases": [], "first_known": MMARK[who],
                        "chapter": "mc"}],
        "connections": []}))

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
subprocess.run(["git", "init", "-q", atlas], check=True)
write(os.path.join(atlas, ".gitignore"), "/sessions/\n**/.ink/\n")
subprocess.run(GIT + ["-C", atlas, "add", "-A"], check=True)
subprocess.run(GIT + ["-C", atlas, "commit", "-q", "-m", "projects/Beta: the fixture"],
               check=True)

SID = {}
DIR = {}
for n, who in enumerate(("A", "B")):
    rec = sessions.new("session " + who, base=atlas, now=1.7e9 + n)
    SID[who] = rec["id"]
    DIR[who] = sessions.path(rec["id"], atlas)
    course_repo.Repo(atlas, session=DIR[who], create=False).set_state(subject=SUBJECT[who])
    write(os.path.join(DIR[who], "cards", "0001-start.md"),
          "---\ntitle: start\n---\n\nThe card of %s.\n" % MARK[who])
    for sub, name in (("answers", "own.png"), ("uploads", "own.png"),
                      ("slate", "page-01.png")):
        write(os.path.join(DIR[who], sub, name), MARK[who])
# Compiled TikZ is one cache beside the sessions, keyed by source and macros.
write(os.path.join(atlas, "sessions", ".tikz", "abc123.svg"), "<svg>shared figure</svg>")
# Rendered PDF pages are one cache outside the tree (`paths.PAGES`).
write(os.path.join(os.environ["TUTORBOARD_PAGES"], "abcdef12", "abcdef12-1.png"),
      "a shared page")
OTHER = {"A": "B", "B": "A"}

httpd = app.make_server(atlas, 0)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
PORT = httpd.server_port


def ask(method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=60)
    data = body
    if isinstance(body, (dict, list)):
        data = json.dumps(body).encode("utf-8")
        headers = dict(headers or {}, **{"Content-Type": "application/json"})
    conn.request(method, path, body=data, headers=headers or {})
    r = conn.getresponse()
    out = r.status, r.read()
    conn.close()
    return out


def snapshot():
    """{path relative to the fixture: digest} for every file in it."""
    out = {}
    for top, dirs, files in os.walk(atlas):
        if ".git" in dirs:
            dirs.remove(".git")
        for f in files:
            p = os.path.join(top, f)
            try:
                with open(p, "rb") as fh:
                    out[os.path.relpath(p, atlas)] = hashlib.sha1(fh.read()).hexdigest()
            except OSError:
                pass
    return out


def changed(before, after):
    keys = set(before) | set(after)
    return sorted(k for k in keys if before.get(k) != after.get(k))


def scope(who):
    """What a request in session `who` may write: its session and its subject."""
    return (os.path.relpath(DIR[who], atlas) + os.sep, SUBJECT[who] + os.sep)


def inside(rel, prefixes):
    return any(rel.startswith(p) for p in prefixes)


def foreign(who):
    """Strings that name the other session or its subject."""
    o = OTHER[who]
    return (SID[o], MARK[o], SUBJECT[o], os.path.basename(SUBJECT[o]))


# The session directory of a sessionless Repo: nothing is ever written under it.
NONE = os.path.join("sessions", registry.NONE) + os.sep


# ---------------------------------------------------------------------------
# every route, from the modules' own source
# ---------------------------------------------------------------------------
LITERAL = re.compile(r'path(?: ==|\.startswith\() ?"(/[^"]*)"')
TUPLE = re.compile(r'path in \(([^)]*)\)')


def routes_of(src, func):
    """The paths `def func(h, repo, path)` compares against."""
    at = src.find("\ndef %s(h, repo, path)" % func)
    if at < 0:
        return set()
    end = src.find("\ndef ", at + 1)
    body = src[at:end if end > 0 else len(src)]
    found = set(LITERAL.findall(body))
    for group in TUPLE.findall(body):
        found.update(re.findall(r'"(/[^"]*)"', group))
    return found


ROUTES = os.path.join(ROOT, "tutorboard", "server", "routes")
EVERY = set()
for name in sorted(os.listdir(ROUTES)):
    if not name.endswith(".py") or name == "__init__.py":
        continue
    src = open(os.path.join(ROUTES, name), encoding="utf-8").read()
    mod = name[:-3]
    EVERY.update(("GET", p, mod) for p in routes_of(src, "get"))
    EVERY.update(("POST", p, mod) for p in routes_of(src, "post"))
for p in ("/board", "/slate", "/library", "/slate/page-"):
    EVERY.add(("GET", p, "handler"))

# Served only unprefixed, by the handler's own table; driven in part 3.
UNPREFIXED_ONLY = {("GET", "/static/", "pages"), ("GET", "/sw.js", "pages"),
                   ("GET", "/manifest.webmanifest", "pages")}
# Driven last, on its own: End ends the session it is asked of, and every ask
# routed to a subject before it needs that session open.
DRIVEN_LAST = {("POST", "/end", "lesson")}


def multipart(name, data):
    b = "----routing"
    body = ("--%s\r\nContent-Disposition: form-data; name=\"file\"; filename=\"%s\"\r\n"
            "Content-Type: text/plain\r\n\r\n" % (b, name)).encode("utf-8")
    body += data + ("\r\n--%s--\r\n" % b).encode("utf-8")
    return body, {"Content-Type": "multipart/form-data; boundary=%s" % b}


def upload(who):
    return multipart("hand-in.txt", MARK[who].encode("utf-8"))


# DRIVE: route -> (class, [(path, body, statuses[, unprefixed[, no subject]])]).
# `{mark}` and `{doc}` are filled in per session, and a body may be a function
# of the session. `statuses` None means anything under 500; a subject route's
# unprefixed ones, with `?subject=` and without, default to the same.
OK = (200,)
REFUSED = (400,)
DRIVE = {
    # handler's own pages
    ("GET", "/board", "handler"): ("session", [("/board", None, OK)]),
    ("GET", "/slate", "handler"): ("session", [("/slate", None, OK)]),
    ("GET", "/slate/page-", "handler"): ("session", [("/slate/page-01.png", None, OK)]),
    ("GET", "/library", "handler"): ("both", [("/library", None, OK)]),
    # lesson
    ("GET", "/board.json", "lesson"): ("session", [("/board.json", None, OK)]),
    ("GET", "/events", "lesson"): ("stream", []),
    ("GET", "/cards", "lesson"): ("session", [("/cards?before=9999", None, OK),
                                             ("/cards?before=x", None, REFUSED)]),
    ("GET", "/subject.json", "lesson"): ("session", [("/subject.json", None, OK)]),
    ("GET", "/canvas.pdf", "lesson"): ("session", [("/canvas.pdf", None, None)]),
    ("POST", "/give", "lesson"): ("session", [("/give", {}, REFUSED)]),
    ("POST", "/mode", "lesson"): ("session", [("/mode", {"mode": "do"}, OK),
                                             ("/mode", {"mode": "nope"}, (400,))]),
    ("POST", "/bind", "lesson"): ("session", [
        ("/bind", lambda who: {"subject": SUBJECT[who]}, OK),
        ("/bind", {"subject": "../x"}, REFUSED),
        ("/bind", {"subject": "courses/Nowhere"}, REFUSED)]),
    ("POST", "/problem", "lesson"): ("session", [
        ("/problem", {"label": "{mark}"}, REFUSED),
        ("/problem", {"label": ""}, OK)]),
    # Refused here; a send that lands files the session's uploads, so it is
    # driven after every read of them, before End.
    ("POST", "/send", "lesson"): ("session", [
        ("/send", {"subject": "../x"}, REFUSED),
        ("/send", {"subject": "courses/Nowhere"}, REFUSED)]),
    ("POST", "/dismiss-finish", "lesson"): ("session", [("/dismiss-finish", {}, OK)]),
    ("POST", "/session", "lesson"): ("session", [
        ("/session", {"session": "lecture"}, None),
        ("/session", {"session": "nope"}, (400,))]),
    ("POST", "/say", "lesson"): ("session", [("/say", {"text": "said {mark}"}, OK)]),
    ("POST", "/poke", "lesson"): ("session", [("/poke", {}, OK)]),
    ("POST", "/text/save", "lesson"): ("session", [
        ("/text/save", {"question": "1", "text": "typed {mark}"}, OK)]),
    # writing
    ("GET", "/slate/state", "writing"): ("session", [("/slate/state", None, OK)]),
    # saving
    ("POST", "/push", "saving"): ("session", [
        ("/push", {"message": "{mark}", "include_memo": True}, OK)]),
    ("POST", "/hw/build", "saving"): ("session", [("/hw/build", {}, OK)]),
    # story: a course/project is refused as not media; the stories index is
    # cross-subject, unprefixed only.
    ("GET", "/story.json", "story"): ("subject", [("/story.json", None, (404,))]),
    ("GET", "/stories.json", "story"): ("atlas", [("/stories.json", None, OK)]),
    ("GET", "/map.json", "story"): ("subject", [("/map.json", None, (404,))]),
    ("GET", "/map/build.json", "story"): ("subject", [
        ("/map/build.json", None, (404,))]),
    ("POST", "/map/build", "story"): ("subject", [
        ("/map/build", {"book": "b", "event": "e"}, (404,))]),
    ("POST", "/map/ask", "story"): ("subject", [
        ("/map/ask", {"chapter": "c1", "question": "q"}, (404,))]),
    # blueprint: a course or media subject is refused as not a project; the
    # page itself is served by the handler's table, driven in part 3.
    ("GET", "/blueprint.json", "blueprint"): ("subject", [
        ("/blueprint.json", None, (404,))]),
    ("POST", "/blueprint/enter", "blueprint"): ("subject", [
        ("/blueprint/enter", {"component": "nope"}, (404,))]),
    ("POST", "/blueprint/ask", "blueprint"): ("subject", [
        ("/blueprint/ask", {"component": "nope",
                            "messages": [{"role": "user", "text": "hi"}]},
         (404,))]),
    ("POST", "/blueprint/leave", "blueprint"): ("subject", [
        ("/blueprint/leave", {"component": "nope", "transcript": []},
         (404,))]),
    ("POST", "/blueprint/start-tutor", "blueprint"): ("subject", [
        ("/blueprint/start-tutor", {"component": "nope"}, (404,))]),
    # library
    ("GET", "/library.json", "library"): ("subject", [("/library.json", None, OK)]),
    ("GET", "/library/view/", "library"): ("subject", [("/library/view/{doc}", None, OK)]),
    ("GET", "/library/turnin/", "library"): ("subject", [
        ("/library/turnin/{doc}", None, OK)]),
    ("GET", "/library/download/", "library"): ("subject", [
        ("/library/download/nope", None, (404,))]),
    ("POST", "/doc/delete", "library"): ("subject", [
        ("/doc/delete", {"id": "nope"}, (404,))]),
    ("GET", "/materials.json", "library"): ("subject", [("/materials.json", None, OK)]),
    ("POST", "/material/delete", "library"): ("subject", [
        ("/material/delete", {"name": "nope.pdf"}, (404,)),
        ("/material/delete", {"name": "../TUTOR.md"}, (404,))]),
    # machines
    ("GET", "/sync.json", "machines"): ("atlas", [("/sync.json", None, OK)]),
    ("POST", "/seen", "machines"): ("session", [("/seen", {}, OK)]),
    ("GET", "/health", "machines"): ("both", [("/health", None, OK)]),
    ("POST", "/client-error", "machines"): ("both", [
        ("/client-error", {"page": "board", "what": "script", "src": "/static/x.js",
                           "msg": "{mark}"}, OK),
        ("/client-error", [1], REFUSED)]),
    # pages
    ("GET", "/answers/", "pages"): ("session", [("/answers/own.png", None, OK)]),
    ("GET", "/uploads/", "pages"): ("session", [("/uploads/own.png", None, OK)]),
    ("GET", "/figure/", "pages"): ("session", [("/figure/abc123.svg", None, OK)]),
    # The Atlas root has no `src/tool.py` of its own, so with no subject it is 404.
    ("GET", "/source/", "pages"): ("subject?", [("/source/src/tool.py", None, OK, OK, (404,)),
                                               ("/source/nope.py", None, (404,))]),
    # taking
    ("GET", "/download/homework", "taking"): ("session", [
        ("/download/homework", None, None)]),
    ("GET", "/download/homework-formal", "taking"): ("session", [
        ("/download/homework-formal", None, None)]),
    ("GET", "/view/homework", "taking"): ("session", [("/view/homework", None, OK)]),
    ("GET", "/view/homework-formal", "taking"): ("session", [
        ("/view/homework-formal", None, OK)]),
    ("GET", "/view/doc/", "taking"): ("session", [("/view/doc/{doc}", None, None)]),
    ("GET", "/paper/", "taking"): ("both", [("/paper/abcdef12-1.png", None, OK),
                                           ("/paper/nope.png", None, (404,))]),

    ("POST", "/slate/save", "writing"): ("session", [
        ("/slate/save", {"page": 2, "w": 10, "h": 10,
                         "strokes": [{"pts": [[1, 1]], "m": "{mark}"}]}, OK)]),
    ("POST", "/annotate/save", "writing"): ("subject?", [
        ("/annotate/save", {"card": "0001",
                            "strokes": [{"pts": [[2, 2]], "m": "{mark}"}]}, OK, REFUSED),
        ("/annotate/save", {"card": "doc/notes/p1",
                            "strokes": [{"pts": [[3, 3]], "m": "{mark}"}]}, OK),
        ("/annotate/save", {"card": "doc/notes/p2", "send": True,
                            "strokes": [{"pts": [[3, 3]], "m": "{mark}"}]}, OK, REFUSED)]),
    ("POST", "/upload", "writing"): ("session", [("/upload", upload, OK)]),
    ("POST", "/fetch", "writing"): ("session", [
        ("/fetch", {"url": "file:///etc/hosts"}, REFUSED),
        ("/fetch", {"url": "ftp://127.0.0.1/x.pdf"}, REFUSED),
        ("/fetch", {}, REFUSED)]),
    ("POST", "/file", "writing"): ("session", [
        ("/file", {"upload": "nope.pdf"}, REFUSED),
        ("/file", {"upload": "../session.json"}, REFUSED)]),
    # speaking: a take with no language, on a subject that sets none, is refused
    ("POST", "/speech/say", "speaking"): ("session", [("/speech/say", upload, REFUSED)]),
    ("POST", "/speech/card", "speaking"): ("session", [
        ("/speech/card", {"card": "../x"}, REFUSED),
        ("/speech/card", {"card": "9999"}, (404,))]),
    ("GET", "/speech/last.json", "speaking"): ("session", [("/speech/last.json", None, OK)]),
    # textbook
    ("GET", "/textbook.json", "textbook"): ("subject", [("/textbook.json", None, OK)]),
    ("POST", "/textbook", "textbook"): ("session", [
        ("/textbook", {"upload": "nope.pdf"}, REFUSED),
        ("/textbook", {"upload": "../session.json"}, REFUSED)]),
}


def fill(value, who):
    """`value` with `{mark}` and `{doc}` made `who`'s."""
    if callable(value):
        return value(who)
    if isinstance(value, str):
        return value.replace("{mark}", MARK[who]).replace("{doc}", DOC[who])
    if isinstance(value, list):
        return [fill(v, who) for v in value]
    if isinstance(value, dict):
        return dict((k, fill(v, who)) for k, v in value.items())
    return value


def request(method, path, body):
    headers = None
    if isinstance(body, tuple):
        body, headers = body
    return ask(method, path, body, headers)


# A POST that ignores its body (here /hw/build) must not leave those bytes in
# the keep-alive socket: the next request on the connection is parsed into them
# as "{}GET ..." and answered 501, which is what "save a copy" reported. Both
# requests go out on ONE socket; with the fix the server closes after the POST.
_c = socket.socket()
_c.settimeout(20)
_c.connect(("127.0.0.1", PORT))
_c.sendall(
    ("POST /s/%s/hw/build HTTP/1.1\r\nHost: board\r\n"
     "Content-Length: 2\r\n\r\n{}" % SID["A"]).encode("ascii")
    + ("GET /s/%s/board.json HTTP/1.1\r\nHost: board\r\n"
       "Connection: close\r\n\r\n" % SID["A"]).encode("ascii"))
_raw = b""
while True:
    try:
        _chunk = _c.recv(65536)
    except socket.timeout:
        break
    if not _chunk:
        break
    _raw += _chunk
_c.close()
check("a POST that ignores its body does not poison the next request",
      _raw.startswith(b"HTTP/1.1 200") and b" 501 " not in _raw)


# A POST that DOES read its body (here /push, `read_body`) must leave the
# connection usable: both responses arrive on the one socket.
_pbody = b'{"include_memo": true}'
_p = socket.socket()
_p.settimeout(20)
_p.connect(("127.0.0.1", PORT))
_p.sendall(
    ("POST /s/%s/push HTTP/1.1\r\nHost: board\r\nContent-Type: application/json\r\n"
     "Content-Length: %d\r\n\r\n" % (SID["A"], len(_pbody))).encode("ascii")
    + _pbody
    + ("GET /s/%s/board.json HTTP/1.1\r\nHost: board\r\n"
       "Connection: close\r\n\r\n" % SID["A"]).encode("ascii"))
_praw = b""
while True:
    try:
        _piece = _p.recv(65536)
    except socket.timeout:
        break
    if not _piece:
        break
    _praw += _piece
_p.close()
check("a POST that reads its body keeps the connection alive",
      _praw.count(b"HTTP/1.1 200") >= 2 and b" 501 " not in _praw)


# A multipart POST that DOES read its body (here /upload) must leave the
# connection usable: save_parts consumes the whole Content-Length and marks it
# read, so the GET sent after it on the same socket is answered, not dropped.
_mbody, _mhead = upload("A")
_m = socket.socket()
_m.settimeout(20)
_m.connect(("127.0.0.1", PORT))
_m.sendall(
    ("POST /s/%s/upload HTTP/1.1\r\nHost: board\r\n"
     "Content-Type: %s\r\nContent-Length: %d\r\n\r\n"
     % (SID["A"], _mhead["Content-Type"], len(_mbody))).encode("ascii")
    + _mbody
    + ("GET /s/%s/board.json HTTP/1.1\r\nHost: board\r\n"
       "Connection: close\r\n\r\n" % SID["A"]).encode("ascii"))
_mraw = b""
while True:
    try:
        _piece = _m.recv(65536)
    except socket.timeout:
        break
    if not _piece:
        break
    _mraw += _piece
_m.close()
check("a multipart POST that reads its body keeps the connection alive",
      _mraw.count(b"HTTP/1.1 200") >= 2 and b" 501 " not in _mraw)


def drive_one(method, path, body, who):
    """`(status, reply, files written, commands run)`."""
    before = snapshot()
    n = len(CALLS)
    status, reply = request(method, path, fill(body, who))
    return status, reply, changed(before, snapshot()), CALLS[n:]


def judged(label, who, status, reply, wrote, calls, statuses, allowed):
    """The checks every driven request gets."""
    stray = [w for w in wrote if not inside(w, allowed)]
    check(label + " answers (%d)" % status,
          status < 500 if statuses is None else status in statuses)
    check(label + " writes only its own session and subject"
          + (" (stray: %s)" % stray if stray else ""), not stray)
    bad = [f for f in foreign(who) if f.encode("utf-8") in reply]
    check(label + " reads nothing of the other session" + (" (%s)" % bad if bad else ""),
          not bad)
    said = json.dumps(calls)
    bad = [f for f in foreign(who) if f in said]
    check(label + " runs nothing on the other session" + (" (%s)" % bad if bad else ""),
          not bad)


# Where an unprefixed ask of a subject's tutor may land: the newest open
# session on it, which `runner_route` chooses.
ROUTED = dict((who, (os.path.relpath(DIR[who], atlas) + os.sep,)) for who in ("A", "B"))
SESSIONS = tuple(os.path.relpath(DIR[who], atlas) + os.sep for who in ("A", "B"))


def first_event(who):
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=30)
    conn.request("GET", "/s/%s/events" % SID[who])
    r = conn.getresponse()
    got = ""
    deadline = time.time() + 20
    while time.time() < deadline:
        line = r.fp.readline().decode("utf-8")
        if line.startswith("data: "):
            got = line[len("data: "):]
            break
    conn.close()
    return got


# ---------------------------------------------------------------------------
# 1. every route, in its class
# ---------------------------------------------------------------------------
missing = sorted(EVERY - set(DRIVE) - UNPREFIXED_ONLY - DRIVEN_LAST,
                 key=lambda r: (r[2], r[1], r[0]))
check("every route the modules answer is driven in its class"
      + (": not %s" % ["%s %s (%s)" % m for m in missing] if missing else ""), not missing)
gone = sorted(set(DRIVE) - EVERY)
check("every driven route is one the modules really answer"
      + (": not %s" % gone if gone else ""), not gone)

for route in sorted(DRIVE, key=lambda r: (r[2], r[1], r[0])):
    cls, asks = DRIVE[route]
    method = route[0]
    if cls == "stream":
        for who in ("A", "B"):
            before = snapshot()
            event = first_event(who)
            judged("GET /events in session %s" % who, who, 200 if event else 0,
                   event.encode("utf-8"), changed(before, snapshot()), [], OK, scope(who))
            check("session %s's stream carries its own card" % who, MARK[who] in event)
        continue
    for one in asks:
        path, body, statuses = one[:3]
        bare = one[3] if len(one) > 3 else statuses
        nobody = one[4] if len(one) > 4 else bare
        for who in ("A", "B"):
            status, reply, wrote, calls = drive_one(
                method, "/s/%s%s" % (SID[who], fill(path, who)), body, who)
            label = "%s %s in session %s" % (method, fill(path, who), who)
            if cls == "atlas":
                check(label + " is 404: it is served outside a session",
                      status == 404 and not wrote)
                continue
            judged(label, who, status, reply, wrote, calls, statuses, scope(who))
        if cls == "session":
            before = snapshot()
            status, _ = request(method, fill(path, "A"), fill(body, "A"))
            check("unprefixed %s %s is 404 and writes nothing" % (method, fill(path, "A")),
                  status == 404 and not changed(before, snapshot()))
        if cls in ("subject", "subject?"):
            # The subject named, from outside any session: it writes that
            # subject, or the session an ask of its tutor was routed to.
            for who in ("A", "B"):
                there = fill(path, who)
                there += ("&" if "?" in there else "?") + "subject=" + SUBJECT[who]
                status, reply, wrote, calls = drive_one(method, there, body, who)
                judged("unprefixed %s %s" % (method, there), who, status, reply, wrote,
                       calls, bare, (SUBJECT[who] + os.sep,) + ROUTED[who])
        if cls == "subject?":
            # And no subject named: the Atlas root's, which is no session's
            # and no subject's.
            status, reply, wrote, calls = drive_one(method, fill(path, "A"), body, "A")
            stray = [w for w in wrote if w.startswith("sessions" + os.sep)
                     or any(w.startswith(r + os.sep) for r in SUBJECT.values())]
            check("unprefixed %s %s, no subject, answers (%d) and writes no session or "
                  "subject%s" % (method, fill(path, "A"), status,
                                 " (stray: %s)" % stray if stray else ""),
                  (status < 500 if nobody is None else status in nobody) and not stray)
        if cls == "atlas":
            # Over every subject, from no session: it writes into none.
            status, reply, wrote, calls = drive_one(method, fill(path, "A"), body, "A")
            stray = [w for w in wrote if any(w.startswith(r) for r in SESSIONS)]
            check("unprefixed %s %s answers (%d) and writes no session%s"
                  % (method, fill(path, "A"), status, " (stray: %s)" % stray if stray else ""),
                  (status < 500 if statuses is None else status in statuses) and not stray)


# ---------------------------------------------------------------------------
# 1b. media subjects: Story map routes under a media-bound session ignore
# ?subject= and cannot read or write another subject
# ---------------------------------------------------------------------------
MEDIA_SID = {}
for who in ("A", "B"):
    rec = sessions.new("media " + who, base=atlas, now=1.7e9 + 10 + len(MEDIA_SID))
    MEDIA_SID[who] = rec["id"]
    course_repo.Repo(atlas, session=sessions.path(rec["id"], atlas),
                     create=False).set_state(subject=MEDIA[who])
media_asks = []
media_builds = []
_real_ask = mapbuild.ask_chapter
_real_start = mapbuild.start_build


def _rec_media_ask(root, subject_id, chapter_id, question, history=()):
    media_asks.append({"root": root, "subject": subject_id,
                       "chapter": chapter_id})
    return {"ok": True, "refused": False, "answer": "inside " + subject_id}


def _rec_media_build(root, subject_id, book, event, clarification=None,
                     base=None):
    media_builds.append({"root": root, "subject": subject_id, "base": base})
    return True


mapbuild.ask_chapter = _rec_media_ask
mapbuild.start_build = _rec_media_build
try:
    for who in ("A", "B"):
        other = OTHER[who]
        sid = MEDIA_SID[who]
        for route in ("map.json", "story.json", "map/build.json"):
            before = snapshot()
            status, reply = ask(
                "GET", "/s/%s/%s?subject=%s"
                % (sid, route, MEDIA[other].replace("/", "%2F")))
            body = json.loads(reply.decode("utf-8"))
            got_id = (body.get("subject") or {}).get("id")
            check("GET /s/%s/%s ignores ?subject= and stays on %s"
                  % (sid, route, MEDIA[who]),
                  status == 200
                  and (got_id == MEDIA[who] if route != "map/build.json"
                       else body.get("build", {}).get("state") == "idle")
                  and MMARK[other] not in reply.decode("utf-8")
                  and not changed(before, snapshot()))
    for who in ("A", "B"):
        other = OTHER[who]
        sid = MEDIA_SID[who]
        before = snapshot()
        media_asks.clear()
        status, reply = ask(
            "POST", "/s/%s/map/ask?subject=%s"
            % (sid, MEDIA[other].replace("/", "%2F")),
            {"chapter": "mc", "question": "q"})
        check("POST /s/%s/map/ask ignores ?subject= and asks %s only"
              % (sid, MEDIA[who]),
              status == 200 and len(media_asks) == 1
              and media_asks[0]["subject"] == MEDIA[who]
              and os.path.realpath(media_asks[0]["root"])
              == os.path.realpath(os.path.join(atlas, MEDIA[who]))
              and MMARK[other] not in reply.decode("utf-8")
              and not changed(before, snapshot()))
        before = snapshot()
        media_builds.clear()
        status, reply = ask(
            "POST", "/s/%s/map/build?subject=%s"
            % (sid, MEDIA[other].replace("/", "%2F")),
            {"book": "B", "event": "e"})
        check("POST /s/%s/map/build ignores ?subject= and builds %s only"
              % (sid, MEDIA[who]),
              status == 200 and len(media_builds) == 1
              and media_builds[0]["subject"] == MEDIA[who]
              and os.path.realpath(media_builds[0]["root"])
              == os.path.realpath(os.path.join(atlas, MEDIA[who]))
              and not changed(before, snapshot()))
    media_asks.clear()
    status, reply = ask(
        "POST", "/map/ask?subject=%s" % MEDIA["B"].replace("/", "%2F"),
        {"chapter": "mc", "question": "q"})
    check("unprefixed POST /map/ask?subject= asks that exact media subject",
          status == 200 and len(media_asks) == 1
          and media_asks[0]["subject"] == MEDIA["B"]
          and media_asks[0]["chapter"] == "mc")
    media_builds.clear()
    status, reply = ask(
        "POST", "/map/build?subject=%s" % MEDIA["B"].replace("/", "%2F"),
        {"book": "B", "event": "e"})
    check("unprefixed POST /map/build?subject= builds that exact media subject",
          status == 200 and len(media_builds) == 1
          and media_builds[0]["subject"] == MEDIA["B"])
    for route in ("map.json", "story.json"):
        status, reply = ask(
            "GET", "/%s?subject=%s" % (route, MEDIA["A"].replace("/", "%2F")))
        body = json.loads(reply.decode("utf-8"))
        check("unprefixed GET /%s?subject= serves the named media subject" % route,
              status == 200
              and (body.get("subject") or {}).get("id") == MEDIA["A"]
              and MMARK["B"] not in reply.decode("utf-8"))
    for route in ("map.json", "story.json", "map/build.json"):
        status, reply = ask("GET", "/%s?subject=Media-A" % route)
        check("unprefixed GET /%s?subject= refuses a bare slug" % route,
              status == 404 and json.loads(reply.decode("utf-8")).get("ok") is False)
finally:
    mapbuild.ask_chapter = _real_ask
    mapbuild.start_build = _real_start

# ---------------------------------------------------------------------------
# 2. where the writes landed, and the ink routing
# ---------------------------------------------------------------------------
for who in ("A", "B"):
    sdir = DIR[who]
    with open(os.path.join(sdir, "turns.jsonl"), encoding="utf-8") as fh:
        turns = fh.read()
    check("a /say in %s is %s's turn" % (who, who), MARK[who] in turns
          and MARK[OTHER[who]] not in turns)
    check("card ink in %s stays in the session" % who,
          os.path.isfile(os.path.join(sdir, "annotations", "0001.json")))
    ink = os.path.join(atlas, SUBJECT[who], ".ink")
    held = sorted(os.listdir(ink)) if os.path.isdir(ink) else []
    check("document ink in %s goes to %s/.ink/" % (who, SUBJECT[who]),
          any(n.startswith("doc-notes-p1-") for n in held)
          and not any(n.startswith("doc-") for n in os.listdir(
              os.path.join(sdir, "annotations"))))
    check("an upload in %s lands in its uploads/" % who,
          any(n.endswith("hand-in.txt") for n in os.listdir(os.path.join(sdir, "uploads"))))

# Document ink saved outside a session: the named subject's .ink/, or the
# Atlas root's with none named.
before = snapshot()
ask("POST", "/annotate/save?subject=" + SUBJECT["B"],
    {"card": "doc/beta-notes/p3", "strokes": [{"pts": [[5, 5]]}]})
ask("POST", "/annotate/save", {"card": "doc/notes/p1", "strokes": [{"pts": [[6, 6]]}]})
wrote = changed(before, snapshot())
check("unprefixed document ink lands in the named subject's .ink/, or the Atlas root's",
      len(wrote) == 2 and wrote[0].startswith(os.path.join(".ink", "doc-notes-p1-"))
      and wrote[1].startswith(os.path.join(SUBJECT["B"], ".ink", "doc-beta-notes-p3-")))

for who in ("A", "B"):
    done = [c for c in CALLS if c["fn"] in ("push", "hw")
            and (DIR[who] in c["args"] or os.path.join(atlas, SUBJECT[who]) in c["args"])]
    check("a push and a build in %s each ran on %s's session or subject"
          % (who, who), sorted(set(c["fn"] for c in done)) == ["hw", "push"])
    pushes = [c for c in done if c["fn"] == "push"]
    check("POST /push in %s asks run_push to commit TUTOR.md" % who,
          bool(pushes) and all(c["kw"].get("commit_memo") is True for c in pushes))

# A second session on Alpha sees Alpha's document ink, and none of its cards'.
rec = sessions.new("second on Alpha", base=atlas, now=1.7e9 + 5)
SECOND = sessions.path(rec["id"], atlas)
course_repo.Repo(atlas, session=SECOND, create=False).set_state(subject=SUBJECT["A"])
status, reply = ask("GET", "/s/%s/board.json" % rec["id"])
notes = json.loads(reply.decode("utf-8")).get("notes") or {}
check("a second session on one subject carries none of the first's card ink",
      status == 200 and "0001" not in notes and "doc/notes/p1" not in notes)
from tutorboard.lesson import notes as lesson_notes           # noqa: E402
check("and reads that subject's document ink, which comes with the pages",
      "doc/notes/p1" in lesson_notes.doc_ink(sessions.repo(rec["id"], atlas),
                                             "notes")[0])

# ---------------------------------------------------------------------------
# 2b. an ask of a subject's tutor lands in that subject's newest open session
# ---------------------------------------------------------------------------
# An unbound session keeps document ink in its own annotations.
loose = sessions.new("unbound", base=atlas, now=1.7e9 + 6)
before = snapshot()
status, _ = ask("POST", "/s/%s/annotate/save" % loose["id"],
                {"card": "doc/notes/p1", "strokes": [{"pts": [[4, 4]]}]})
wrote = changed(before, snapshot())
check("an unbound session's document ink stays in the session",
      status == 200 and wrote and all(
          w.startswith(os.path.join("sessions", loose["id"], "annotations")) for w in wrote))

# ---------------------------------------------------------------------------
# 3. the unprefixed table, and nothing else unprefixed
# ---------------------------------------------------------------------------
for path in ("/", "/sw.js", "/manifest.webmanifest", "/static/board.js", "/health",
             "/sessions.json", "/subjects.json", "/notices.json", "/library",
             "/story", "/stories.json",
             "/blueprint", "/blueprint/",
             "/blueprint.json?subject=projects/Delta",
             "/library.json?subject=courses/Alpha",
             "/paper/abcdef12-1.png"):
    named = path.split("subject=", 1)[1] + os.sep if "subject=" in path else None
    before = snapshot()
    status, reply = ask("GET", path)
    stray = [w for w in changed(before, snapshot())
             if not (named and w.startswith(named))]
    check("unprefixed GET %s answers and writes no other subject and no session%s"
          % (path, " (stray: %s)" % stray if stray else ""), status == 200 and not stray)

before = snapshot()
status, reply = ask("POST", "/client-error", {"page": "home", "what": "resource",
                                             "src": "/static/home.js", "msg": "502"})
check("unprefixed POST /client-error answers ok and writes nothing",
      status == 200 and json.loads(reply.decode("utf-8")).get("ok")
      and not changed(before, snapshot()))

status, reply = ask("GET", "/sessions.json")
listed = [r["id"] for r in json.loads(reply.decode("utf-8"))["sessions"]]
check("/sessions.json lists both sessions", SID["A"] in listed and SID["B"] in listed)
status, reply = ask("GET", "/subjects.json")
check("/subjects.json lists every subject",
      sorted(s["id"] for s in json.loads(reply.decode("utf-8"))["subjects"])
      == sorted(list(SUBJECT.values()) + [LONE, PROJECT]
                + list(MEDIA.values())))
check("/subjects.json names no meetings subject",
      "meetings" not in json.loads(reply.decode("utf-8")))
check("and names no catch-all where the tree has no courses/Random",
      "scratch" in json.loads(reply.decode("utf-8"))
      and json.loads(reply.decode("utf-8"))["scratch"] is None)
check("a library route without ?subject= is refused",
      ask("GET", "/library.json")[0] == 400)
check("a library route naming no subject is 404",
      ask("GET", "/library.json?subject=courses/Nope")[0] == 404)

before = snapshot()
status, reply = ask("POST", "/sessions/new", {"title": "fresh"})
made = json.loads(reply.decode("utf-8"))
wrote = changed(before, snapshot())
check("POST /sessions/new opens an unbound session in teach, and touches no other",
      status == 200 and made.get("url") == "/s/%s/board" % made.get("id")
      and made["session"]["subject"] is None and made["session"]["mode"] == "teach"
      and wrote and all(w.startswith(os.path.join("sessions", made["id"])) for w in wrote))

check("a session that does not exist is 404",
      ask("GET", "/s/20990101-000000/board.json")[0] == 404
      and ask("GET", "/s/../board.json")[0] == 404)
for path in ("/library/results.json", "/library/table/x", "/result/x",
             "/doc/stage2-walk/1.png", "/library/stamp", "/library/note/x/y",
             "/library/ledger/x", "/library/evidence/x/a/b", "/library/feedback",
             "/library/marked/notes/notes-marked.pdf",
             "/marked/homework/hw01-marked.pdf"):
    check("removed GET %s is 404 unprefixed and in a session" % path,
          ask("GET", path)[0] == 404
          and ask("GET", "/s/%s%s" % (SID["A"], path))[0] == 404)
for path in ("/library/feedback", "/library/ledger/preview", "/library/ledger/state",
             "/annotate/burn"):
    check("removed POST %s is 404 unprefixed and in a session" % path,
          ask("POST", path, {})[0] == 404
          and ask("POST", "/s/%s%s" % (SID["A"], path), {})[0] == 404)
check("nothing is written into a sessionless Repo's session",
      not [w for w in snapshot() if w.startswith(NONE)])

# ---------------------------------------------------------------------------
# 4. the registry: a bind moves the root, idle sessions are dropped
# ---------------------------------------------------------------------------
reg = httpd.registry
entry = reg.get(loose["id"])
hub_was = entry.hub
check("an unbound session roots at the Atlas root", entry.repo.root == atlas)
course_repo.Repo(atlas, session=sessions.path(loose["id"], atlas),
                 create=False).set_state(subject=SUBJECT["B"])
entry = reg.get(loose["id"])
check("binding it moves its root to the subject and keeps its hub",
      entry.repo.root == os.path.join(atlas, SUBJECT["B"]) and entry.hub is hub_was
      and entry.repo.doc_ink == os.path.join(atlas, SUBJECT["B"], ".ink"))

# A closed stream leaves its hub at the next ping, within 15 s.
deadline = time.time() + 30
while time.time() < deadline and any(e.hub.clients for e in list(reg.entries.values())):
    time.sleep(0.2)
served = reg.loaded()
gone = reg.sweep(now=time.monotonic() + registry.IDLE_SECONDS + 1)
check("after IDLE_SECONDS with no stream, every session is dropped",
      sorted(gone) == served and reg.loaded() == [] and hub_was.stopped.is_set())
status, reply = ask("GET", "/s/%s/board.json" % SID["A"])
check("and the next request builds it again",
      status == 200 and MARK["A"].encode("utf-8") in reply and SID["A"] in reg.loaded())

conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=30)
conn.request("GET", "/s/%s/events" % SID["B"])
r = conn.getresponse()
r.fp.readline()
deadline = time.time() + 10
while time.time() < deadline and not reg.entries.get(SID["B"]):
    time.sleep(0.05)
while time.time() < deadline and not reg.entries[SID["B"]].hub.clients:
    time.sleep(0.05)
kept = reg.sweep(now=time.monotonic() + registry.IDLE_SECONDS + 1)
check("a session with a stream open is kept", SID["B"] not in kept
      and SID["B"] in reg.loaded())
conn.close()

# A send that lands: session A files its uploads into its own subject only.
for who in ("A", "B"):
    status, reply, wrote, calls = drive_one(
        "POST", "/s/%s/send" % SID[who], {"subject": SUBJECT[who]}, who)
    judged("POST /send to its own subject in session %s" % who, who, status, reply,
           wrote, calls, OK, scope(who))
    check("and it filed session %s's upload into %s/materials/" % (who, SUBJECT[who]),
          any(w.startswith(os.path.join(SUBJECT[who], "materials") + os.sep)
              for w in wrote))

# End, last.
before = snapshot()
status, reply = ask("POST", "/end")
check("unprefixed POST /end is 404 and writes nothing",
      status == 404 and not changed(before, snapshot()))
status, reply = ask("POST", "/s/%s/end" % SID["A"])
wrote = changed(before, snapshot())
got = json.loads(reply.decode("utf-8")) if status == 200 else {}
check("POST /s/A/end ends session A and no other, writing only into A",
      status == 200 and (got.get("session") or {}).get("ended")
      and sessions.get(SID["A"], atlas).get("ended")
      and not sessions.get(SID["B"], atlas).get("ended")
      and wrote and all(w.startswith(os.path.join("sessions", SID["A"]) + os.sep)
                        for w in wrote))
if not (status == 200 and wrote):
    print("       %s %s %s" % (status, got, wrote))
check("and with no runner in this server, no wrap-up is queued",
      got.get("wrapup") is False)

sessions.delete(SID["A"], base=atlas)
check("a deleted session is 404 and leaves the registry",
      ask("GET", "/s/%s/board.json" % SID["A"])[0] == 404
      and SID["A"] not in reg.loaded())

httpd.shutdown()
shutil.rmtree(tmp, ignore_errors=True)
print()
if fails:
    print("%d FAILURES" % len(fails))
    sys.exit(1)
print("every route, in its class, under two sessions: neither reads or writes the other")
