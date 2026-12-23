#!/usr/bin/env python3
"""The session header against a real server: the chip binds, the toggle flips
`mode`, End ends, and an ended session refuses what would write to it. End
with a subject sends an unbound lecture there first, and /send sends one that
ended unbound.

One server on an ephemeral port over a temp Atlas tree with git. The board's
side of the same controls (four of them, a second tap for End, the chip
updated without a reload) is `test/link.js`'s.
"""

import http.client
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

tmp = tempfile.mkdtemp(prefix="tutor-header-")
atlas = os.path.join(os.path.realpath(tmp), "Atlas")
os.environ["BOARD_STATE_DIR"] = os.path.join(tmp, ".state")
os.environ["TUTORBOARD_TRASH"] = os.path.join(tmp, ".trash")
os.environ["XDG_CONFIG_HOME"] = os.path.join(tmp, ".config")
os.environ["TUTORBOARD_COURSES"] = atlas
os.environ["TUTORBOARD_PAGES"] = os.path.join(tmp, ".pages")
for k, v in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@t"),
             ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@t")):
    os.environ[k] = v

from tutorboard import sessions                               # noqa: E402
from tutorboard.server import app                             # noqa: E402
from tutorboard.runner import service as runner_service       # noqa: E402

fails = []


def check(name, cond):
    if cond:
        print("ok   " + name)
    else:
        fails.append(name)
        print("FAIL " + name)


# No turn is ever started here.
WOKEN = []
runner_service.wake = lambda repo: WOKEN.append(repo.live) or False

os.makedirs(os.path.join(atlas, "projects", "Beta"))
with open(os.path.join(atlas, "projects", "Beta", "tutorboard.json"), "w") as fh:
    json.dump({"name": "Beta"}, fh)
with open(os.path.join(atlas, ".gitignore"), "w") as fh:
    fh.write("/sessions/\n")
subprocess.run(["git", "init", "-q", atlas], check=True)
subprocess.run(["git", "-C", atlas, "add", "-A"], check=True)
subprocess.run(["git", "-C", atlas, "-c", "commit.gpgsign=false", "commit", "-q",
                "-m", "fixture"], check=True)

httpd = app.make_server(atlas, 0)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
PORT = httpd.server_port


def ask(method, path, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=60)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    conn.request(method, path, body=data,
                 headers={"Content-Type": "application/json"} if data else {})
    r = conn.getresponse()
    raw = r.read()
    conn.close()
    try:
        return r.status, json.loads(raw.decode("utf-8"))
    except ValueError:
        return r.status, {}


def record(sid):
    return sessions.get(sid, atlas)


def board_state(sid):
    return ask("GET", "/s/%s/board.json" % sid)[1].get("state") or {}


def until(fn, seconds=8.0):
    deadline = time.time() + seconds
    while time.time() < deadline:
        got = fn()
        if got:
            return got
        time.sleep(0.1)
    return fn()


class Stream(object):
    """The board's event stream, read on a thread: every frame's state."""

    def __init__(self, sid):
        self.states = []
        self.conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=30)
        self.conn.request("GET", "/s/%s/events" % sid)
        self.resp = self.conn.getresponse()
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        try:
            while True:
                line = self.resp.fp.readline()
                if not line:
                    return
                line = line.decode("utf-8")
                if line.startswith("data: "):
                    try:
                        frame = json.loads(line[len("data: "):])
                    except ValueError:
                        continue
                    if isinstance(frame, dict) and isinstance(frame.get("state"), dict):
                        self.states.append(frame["state"])
        except Exception:                                     # noqa: BLE001
            return


# ---------------------------------------------------------------------------
# a new session, unbound, in teach
# ---------------------------------------------------------------------------
status, made = ask("POST", "/sessions/new", {})
SID = made.get("id")
check("a new session opens", status == 200 and SID)
st = until(lambda: board_state(SID).get("id") and board_state(SID))
check("its payload says unbound and teach",
      st.get("subject") is None and st.get("mode") == "teach" and not st.get("ended"))

stream = Stream(SID)
until(lambda: stream.states)
check("the board's stream is open", bool(stream.states))

# ---------------------------------------------------------------------------
# the chip: make a course, then bind to it
# ---------------------------------------------------------------------------
status, got = ask("POST", "/subjects/new", {"kind": "course", "name": "Linear Algebra"})
check("the chip's + new course makes and commits it",
      status == 200 and got.get("subject", {}).get("id") == "courses/Linear-Algebra")
status, got = ask("POST", "/s/%s/bind" % SID, {"subject": "courses/Linear-Algebra"})
check("POST /s/<id>/bind binds it (%d)" % status,
      status == 200 and got.get("changed") is True
      and got.get("subject", {}).get("name") == "Linear Algebra")
check("session.json says so", record(SID).get("subject") == "courses/Linear-Algebra")
with open(os.path.join(sessions.path(SID, atlas), "inbox", "messages.jsonl")) as fh:
    lines = [json.loads(x) for x in fh if x.strip()]
check("with one non-waking [bind] line",
      [x["text"] for x in lines if x.get("signal") == "bind"] == ["[bind] courses/Linear-Algebra"]
      and all(x.get("wake") is False for x in lines if x.get("signal") == "bind"))
check("and no turn woken", not WOKEN)
entry = httpd.registry.get(SID)
check("the hub now serves the subject's root",
      os.path.realpath(entry.hub.repo.root)
      == os.path.realpath(os.path.join(atlas, "courses", "Linear-Algebra")))
check("the open stream carries the bound subject and its name, so no reload is needed",
      until(lambda: any(s.get("subject") == "courses/Linear-Algebra"
                        and s.get("course") == "Linear Algebra" for s in stream.states)))

status, got = ask("POST", "/s/%s/bind" % SID, {"subject": "courses/Linear-Algebra"})
check("binding again changes nothing", status == 200 and got.get("changed") is False)
for bad in ("../x", "/etc", "courses/Nowhere", ""):
    status, got = ask("POST", "/s/%s/bind" % SID, {"subject": bad})
    check("binding to %r is refused (%d)" % (bad, status), status == 400)
check("and the session stays bound", record(SID).get("subject") == "courses/Linear-Algebra")
status, got = ask("POST", "/s/%s/bind" % SID, {"subject": "projects/Beta"})
check("rebinding to another subject is allowed",
      status == 200 and record(SID).get("subject") == "projects/Beta")
# A session that already left its write-up in a subject moves off it only
# when the owner confirms: one stray tap otherwise misfiles every later turn.
def set_record(sid, rec):
    """session.json replaced whole, as the server's own writes are: a reader
    never sees it half-written."""
    where = os.path.join(sessions.path(sid, atlas), "session.json")
    with open(where + ".tmp", "w") as fh:
        json.dump(rec, fh)
    os.replace(where + ".tmp", where)


before = record(SID)
set_record(SID, dict(before, writeup="projects/Beta/docs/x/writeup.tex"))
status, got = ask("POST", "/s/%s/bind" % SID, {"subject": "courses/Linear-Algebra"})
check("a move off a subject holding its write-up asks first (%d)" % status,
      status == 409 and got.get("confirm") is True
      and "projects/Beta/docs/x/writeup.tex" in (got.get("error") or "")
      and record(SID).get("subject") == "projects/Beta")
status, got = ask("POST", "/s/%s/bind" % SID,
                  {"subject": "courses/Linear-Algebra", "force": True})
check("and makes it when confirmed",
      status == 200 and record(SID).get("subject") == "courses/Linear-Algebra")
status, got = ask("POST", "/s/%s/bind" % SID, {"subject": "projects/Beta"})
check("a move off a subject it left nothing in needs no confirmation",
      status == 200 and record(SID).get("subject") == "projects/Beta")
set_record(SID, dict(record(SID), writeup=before.get("writeup")))
status, _ = ask("POST", "/bind", {"subject": "projects/Beta"})
check("unprefixed, /bind is no route (%d)" % status, status == 404)

# ---------------------------------------------------------------------------
# the toggle
# ---------------------------------------------------------------------------
status, got = ask("POST", "/s/%s/mode" % SID, {"mode": "do"})
check("the toggle's POST /mode do is taken", status == 200 and got.get("mode") == "do")
check("session.json mode is do", record(SID).get("mode") == "do")
check("and the stream says do",
      until(lambda: any(s.get("mode") == "do" for s in stream.states)))
status, got = ask("POST", "/s/%s/mode" % SID, {"mode": "teach"})
check("and back to teach", status == 200 and record(SID).get("mode") == "teach")

# ---------------------------------------------------------------------------
# End, and read-only after it
# ---------------------------------------------------------------------------
status, got = ask("POST", "/s/%s/end" % SID, {})
check("End ends it (%d)" % status, status == 200 and record(SID).get("ended"))
check("and the stream says ended", until(lambda: any(s.get("ended") for s in stream.states)))
for path, body in (("/say", {"text": "hello"}), ("/mode", {"mode": "do"}),
                   ("/bind", {"subject": "courses/Linear-Algebra"}),
                   ("/slate/save", {"page": 1, "w": 10, "h": 10, "strokes": []})):
    status, got = ask("POST", "/s/%s%s" % (SID, path), body)
    check("an ended session refuses %s (%d)" % (path, status),
          status == 409 and "read-only" in (got.get("error") or ""))
check("its mode and subject are untouched",
      record(SID).get("mode") == "teach" and record(SID).get("subject") == "projects/Beta")
status, _ = ask("GET", "/s/%s/board.json" % SID)
check("it still reads", status == 200)
status, got = ask("POST", "/s/%s/end" % SID, {})
check("and a second End only retries the commit", status == 200 and got.get("ok"))

# ---------------------------------------------------------------------------
# End with a subject: an unbound lecture is sent there, then ended
# ---------------------------------------------------------------------------
def upload_into(sid, name):
    with open(os.path.join(sessions.path(sid, atlas), "uploads", name), "wb") as fh:
        fh.write(b"%PDF-1.4 lecture\n")


def refused_then(status):
    """A refusal is answered before its handler returns: give the handler
    time to run on, so state it wrongly changed after replying is seen."""
    time.sleep(0.3)
    return status


LA = os.path.join(atlas, "courses", "Linear-Algebra")
status, made = ask("POST", "/sessions/new", {})
U1 = made.get("id")
upload_into(U1, "lecture.pdf")
status, got = ask("POST", "/s/%s/end" % U1, {"subject": "courses/Nowhere"})
check("End naming no subject is refused (%d), and the session stays open and unbound"
      % status, refused_then(status) == 400 and not record(U1).get("ended")
      and record(U1).get("subject") is None)
status, got = ask("POST", "/s/%s/end" % U1, {"subject": "courses/Linear-Algebra"})
check("End with a subject sends it there and ends it (%d)" % status,
      status == 200 and record(U1).get("ended")
      and record(U1).get("subject") == "courses/Linear-Algebra"
      and (got.get("sent") or {}).get("name") == "Linear Algebra")
check("its uploads are filed into the subject's materials/, and the reply says so",
      os.path.isfile(os.path.join(LA, "materials", "lecture.pdf"))
      and [f.get("to") for f in got.get("filed") or []] == ["materials/lecture.pdf"]
      and got.get("refused") == [])
check("the hub serves the subject's root at once",
      os.path.realpath(httpd.registry.get(U1).hub.repo.root) == os.path.realpath(LA))
status, got = ask("POST", "/s/%s/end" % U1, {"subject": "projects/Beta"})
check("an ended session cannot be ended into another subject (%d)" % status,
      refused_then(status) == 409 and "courses/Linear-Algebra" in (got.get("error") or "")
      and record(U1).get("subject") == "courses/Linear-Algebra")
status, got = ask("POST", "/s/%s/end" % U1, {"subject": "courses/Linear-Algebra"})
check("the same subject again is a plain End retry", status == 200 and got.get("ok"))

# ---------------------------------------------------------------------------
# /send: a lecture that ended unbound goes to its subject afterwards
# ---------------------------------------------------------------------------
status, made = ask("POST", "/sessions/new", {})
U2 = made.get("id")
upload_into(U2, "late.pdf")
status, got = ask("POST", "/s/%s/end" % U2, {})
check("an unbound session ends with nothing sent", status == 200
      and record(U2).get("ended") and record(U2).get("subject") is None
      and "sent" not in got)
status, got = ask("POST", "/s/%s/send" % U2, {"subject": "projects/Beta"})
check("an ended unbound session answers /send (%d): bound and its uploads filed"
      % status, status == 200 and record(U2).get("subject") == "projects/Beta"
      and os.path.isfile(os.path.join(atlas, "projects", "Beta", "materials", "late.pdf"))
      and (got.get("sent") or {}).get("id") == "projects/Beta")
check("it stays ended, and with no runner in this server no wrap-up is queued",
      record(U2).get("ended") and got.get("wrapup") is False)
status, got = ask("POST", "/s/%s/send" % U2, {"subject": "courses/Linear-Algebra"})
check("sent once it has ended, it cannot be sent elsewhere (%d)" % status,
      refused_then(status) == 409 and record(U2).get("subject") == "projects/Beta")
status, got = ask("POST", "/s/%s/bind" % U2, {"subject": "courses/Linear-Algebra"})
check("and /bind on it is still read-only (%d)" % status, status == 409)
status, made = ask("POST", "/sessions/new", {})
U3 = made.get("id")
status, got = ask("POST", "/s/%s/send" % U3, {"subject": "courses/Linear-Algebra"})
check("an open session answers /send by binding it, and stays open (%d)" % status,
      status == 200 and record(U3).get("subject") == "courses/Linear-Algebra"
      and not record(U3).get("ended"))
status, got = ask("POST", "/s/%s/send" % U3, {"subject": "courses/Nowhere"})
check("a /send to no subject is refused (%d)" % status,
      refused_then(status) == 400 and record(U3).get("subject") == "courses/Linear-Algebra")

# ---------------------------------------------------------------------------
# a media-bound session: its state carries kind, medium and live progress
# ---------------------------------------------------------------------------
status, got = ask("POST", "/subjects/new",
                  {"kind": "media", "name": "Story-Manga", "medium": "manga"})
check("the chip's + new media makes a media subject with its medium",
      status == 200 and got.get("subject", {}).get("kind") == "media"
      and got.get("subject", {}).get("medium") == "manga")
with open(os.path.join(atlas, "media", "Story-Manga", "progress.json"),
          "w", encoding="utf-8") as fh:
    json.dump({"positions": ["ch 1", "ch 2"]}, fh)
status, made = ask("POST", "/sessions/new", {})
M1 = made.get("id")
status, got = ask("POST", "/s/%s/bind" % M1, {"subject": "media/Story-Manga"})
check("binding to a media subject names its medium in the reply",
      status == 200 and got.get("subject", {}).get("kind") == "media"
      and got.get("subject", {}).get("medium") == "manga")
mst = until(lambda: (board_state(M1).get("subject_kind") == "media"
                     and board_state(M1)) or None)
check("the media session's board state carries its id, kind, medium, "
      "positions and current",
      mst and mst.get("subject") == "media/Story-Manga"
      and mst.get("subject_id") == "media/Story-Manga"
      and mst.get("subject_kind") == "media" and mst.get("medium") == "manga"
      and mst.get("positions") == ["ch 1", "ch 2"] and mst.get("current") == "ch 2")
status, made = ask("POST", "/sessions/new", {})
N1 = made.get("id")
status, got = ask("POST", "/s/%s/bind" % N1, {"subject": "courses/Linear-Algebra"})
until(lambda: board_state(N1).get("subject") == "courses/Linear-Algebra" or None)
check("a non-media bound session carries no medium fields",
      status == 200 and "medium" not in board_state(N1)
      and "subject_kind" not in board_state(N1))

httpd.shutdown()
if fails:
    print("\n%d FAILURES" % len(fails))
    sys.exit(1)
print("\nheader: the chip binds, the toggle flips mode, End ends or sends, and an "
      "ended session is read-only but can still be sent")
