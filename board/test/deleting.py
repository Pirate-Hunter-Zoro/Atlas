#!/usr/bin/env python3
"""Delete from the iPad, against a real server: a subject (its name typed,
no open session or coding session), a material and a session (each after a second tap on the page,
which is `test/uploads.js`'s and `test/home.js`'s), and the trash pruned
after 30 days.

One server on an ephemeral port over a temp Atlas tree with git, and a trash
of its own (TUTORBOARD_TRASH).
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

tmp = tempfile.mkdtemp(prefix="tutor-deleting-")
atlas = os.path.join(os.path.realpath(tmp), "Atlas")
TRASH = os.path.join(tmp, ".trash")
os.environ["BOARD_STATE_DIR"] = os.path.join(tmp, ".state")
os.environ["TUTORBOARD_TRASH"] = TRASH
os.environ["XDG_CONFIG_HOME"] = os.path.join(tmp, ".config")
os.environ["TUTORBOARD_COURSES"] = atlas
os.environ["TUTORBOARD_PAGES"] = os.path.join(tmp, ".pages")
for k, v in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@t"),
             ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@t")):
    os.environ[k] = v

from tutorboard import artifacts, sessions                    # noqa: E402
from tutorboard.server import app                             # noqa: E402
from tutorboard.server.routes import writing                  # noqa: E402
from tutorboard.runner import service as runner_service       # noqa: E402

fails = []


def check(name, cond):
    if cond:
        print("ok   " + name)
    else:
        fails.append(name)
        print("FAIL " + name)


runner_service.wake = lambda repo: False


def put(rel, text):
    p = os.path.join(atlas, *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(text)
    return p


def git(*args):
    return subprocess.run(["git", "-C", atlas] + list(args), check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          universal_newlines=True).stdout


def commits():
    return int(git("rev-list", "--count", "HEAD").strip())


put(".gitignore", "/sessions/\nmaterials/\n.ink/\n")
for slug in ("Gone", "Open", "Coded", "Keep", "Many"):
    put("courses/%s/tutorboard.json" % slug, json.dumps({"name": slug}))
    put("courses/%s/TUTOR.md" % slug, "# %s\n" % slug)
put("courses/Gone/hw/set1.tex", "\\documentclass{article}\n")
put("courses/Gone/materials/book.pdf", "%PDF-1.4 not really\n")      # ignored residue
put("projects/Plain/tutorboard.json", json.dumps({"name": "Plain"}))
put("media/Story-Manga/tutorboard.json",
    json.dumps({"name": "Story-Manga", "medium": "manga"}))
put("media/Story-Manga/progress.json",
    json.dumps({"positions": ["ch 1", "ch 2"]}))
subprocess.run(["git", "init", "-q", atlas], check=True)
git("add", "-A")
git("-c", "commit.gpgsign=false", "commit", "-q", "-m", "fixture")

open_one = sessions.new("open on Open", base=atlas)
sessions.bind(open_one["id"], "courses/Open", base=atlas)
coded = sessions.new("coding on Coded", base=atlas)
sessions.bind(coded["id"], "courses/Coded", base=atlas)
sessions.end(coded["id"], base=atlas)
rec = sessions.get(coded["id"], atlas)
rec["code"] = {"subject": "courses/Coded", "ref": "code/%s" % coded["id"]}
with open(os.path.join(sessions.path(coded["id"], atlas), "session.json"), "w") as fh:
    json.dump(rec, fh)

many = [sessions.new("first on Many", base=atlas, now=1.7e9),
        sessions.new("second on Many", base=atlas, now=1.7e9 + 1)]
for one in many:
    sessions.bind(one["id"], "courses/Many", base=atlas)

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


def listed():
    return [s["id"] for s in ask("GET", "/subjects.json")[1].get("subjects", [])]


def gone(subject, typed):
    return ask("POST", "/subject/delete", {"subject": subject, "typed": typed})


# ---------------------------------------------------------------------------
# a subject
# ---------------------------------------------------------------------------
n = commits()
status, got = gone("../x", "x")
check("../x gets 400", status == 400)
status, _ = gone("courses/../courses/Gone", "Gone")
check("a path that only resolves to a subject gets 400", status == 400)
status, got = gone("courses/Gone", "gone")
check("a typed name that is not the slug gets 400, naming the slug",
      status == 400 and "Gone" in got.get("error", ""))
status, got = gone("courses/Open", "Open")
check("an open session on it gets 409, naming the session",
      status == 409 and open_one["id"] in got.get("error", ""))
status, got = gone("courses/Coded", "Coded")
check("a session holding a coding session on it gets 409",
      status == 409 and "coding" in got.get("error", ""))
check("nothing refused moved or committed",
      commits() == n and all(os.path.isdir(os.path.join(atlas, s)) for s in (
          "courses/Open", "courses/Coded"))
      and not os.path.isdir(TRASH))

# /subjects.json carries each subject's id, kind, slug and name; a media
# subject adds its medium and live progress; a project adds its blueprint's
# current and next (null when it has no blueprint). Courses keep the four,
# and every reply carries no path.
status, got = ask("GET", "/subjects.json")
base_keys = {"id", "kind", "slug", "name"}
project_keys = base_keys | {"current", "next"}
courses = [one for one in got.get("subjects", []) if one.get("kind") == "course"]
projects = [one for one in got.get("subjects", []) if one.get("kind") == "project"]
media_ones = [one for one in got.get("subjects", []) if one.get("kind") == "media"]
check("/subjects.json carries exactly id, kind, slug and name per course",
      status == 200 and courses
      and all(set(one) == base_keys for one in courses))
check("/subjects.json adds current and next to a project, null when no blueprint",
      projects
      and all(set(one) == project_keys for one in projects)
      and any(one["id"] == "projects/Plain"
              and one["current"] is None and one["next"] is None
              for one in projects))
check("/subjects.json adds medium, positions and current to a media subject",
      len(media_ones) == 1
      and set(media_ones[0]) == base_keys | {"medium", "positions", "current"}
      and media_ones[0]["id"] == "media/Story-Manga"
      and media_ones[0]["medium"] == "manga"
      and media_ones[0]["positions"] == ["ch 1", "ch 2"]
      and media_ones[0]["current"] == "ch 2")
check("and /subjects.json leaks no filesystem path",
      atlas not in json.dumps(got) and "/tmp" not in json.dumps(got))

# The read-only check the delete sheet asks first.
def asked(subject):
    return ask("GET", "/subject/delete?subject=%s" % subject)


n = commits()
status, got = asked("projects/Plain")
check("the check names the subject, and a project nothing blocks may go",
      status == 200 and got.get("ok") and got.get("why") == ""
      and got.get("subject") == "projects/Plain" and got.get("slug") == "Plain"
      and got.get("kind") == "project" and got.get("name") == "Plain")
status, got = asked("courses/Open")
check("an open session is why open-session, listed in sessions and the sentence",
      status == 200 and got.get("why") == "open-session"
      and got.get("sessions") == [open_one["id"]]
      and open_one["id"] in got.get("blocker", ""))
status, got = asked("courses/Coded")
check("a coding session is why coding",
      status == 200 and got.get("why") == "coding" and got.get("sessions") == []
      and "board code --end" in got.get("blocker", ""))
status, got = asked("courses/Many")
said = got.get("blocker", "")
check("every blocker is listed in one sentence: both open sessions",
      status == 200 and got.get("why") == "open-session"
      and sorted(got.get("sessions") or []) == sorted(m["id"] for m in many)
      and all(m["id"] in said for m in many)
      and said.count("courses/Many") == 1 and "\n" not in said)
status, got = gone("courses/Many", "Many")
check("and the delete refuses with that same sentence",
      status == 409 and got.get("error") == said)
status, got = asked("courses/Gone")
check("a subject nothing blocks has why and blocker empty",
      status == 200 and got.get("why") == "" and got.get("blocker") == ""
      and got.get("sessions") == [])
check("an unknown id, ../x or a bare slug is 404",
      asked("courses/Nope")[0] == 404 and asked("../x")[0] == 404
      and asked("Gone")[0] == 404 and asked("")[0] == 404)
check("the check moved nothing and committed nothing",
      commits() == n and not os.path.isdir(TRASH)
      and os.path.isdir(os.path.join(atlas, "courses", "Gone")))

n = commits()
status, got = gone("courses/Gone", "Gone")
check("a fixture subject is deleted", status == 200 and got.get("ok"))
check("and the reply names the trash directory it went to, under the trash",
      os.path.isdir(got.get("trash") or "") and got["trash"].startswith(TRASH + os.sep)
      and got["trash"].endswith("courses-Gone"))
check("in one commit", commits() == n + 1)
check("its tracked files left git",
      git("ls-files", "--", "courses/Gone").strip() == "")
check("the commit holds only its files",
      all(l.startswith("courses/Gone/") for l in
          git("show", "--name-only", "--format=", "HEAD").split()))
check("and it is off /subjects.json",
      "courses/Gone" not in listed() and "courses/Keep" in listed())
stamped = [os.path.join(TRASH, d) for d in sorted(os.listdir(TRASH))]
residue = [os.path.join(d, "courses-Gone", "materials", "book.pdf") for d in stamped]
check("its ignored residue went to the trash with the rest",
      any(os.path.isfile(p) for p in residue) and
      not os.path.exists(os.path.join(atlas, "courses", "Gone")))
check("a session can bind to it no longer",
      ask("POST", "/s/%s/bind" % open_one["id"], {"subject": "courses/Gone"})[0] == 400)

# ---------------------------------------------------------------------------
# a material
# ---------------------------------------------------------------------------
put("courses/Keep/materials/book.pdf", "%PDF-1.4 a book\n")
put("courses/Keep/materials/notes/week1.pdf", "%PDF-1.4 notes\n")
ident = sessions.ink_ident("materials/book.pdf")
ink = put("courses/Keep/.ink/%s.json" % writing.ann_file("doc/%s/p1" % ident),
          json.dumps({"card": "doc/%s/p1" % ident, "strokes": []}))
status, got = ask("GET", "/materials.json?subject=courses/Keep")
names = [m["name"] for m in got.get("materials", [])]
check("/materials.json lists a subject's materials, nested ones by path",
      status == 200 and sorted(names) == ["book.pdf", "notes/week1.pdf"])
status, _ = ask("GET", "/s/%s/materials.json" % open_one["id"])
check("and a session's own subject's, under /s/<id>/", status == 200)
reader = sessions.new("reading the book", base=atlas, now=1.7e9 + 50)
sessions.bind(reader["id"], "courses/Keep", base=atlas)
sessions.repo(reader["id"], atlas).set_state(
    doc={"id": ident, "page": 1, "name": "book.pdf"})
n = commits()
status, _ = ask("POST", "/material/delete?subject=courses/Keep", {"name": "../TUTOR.md"})
check("a material delete of ../TUTOR.md is 404", status == 404 and
      os.path.isfile(os.path.join(atlas, "courses", "Keep", "TUTOR.md")))
status, got = ask("POST", "/material/delete?subject=courses/Keep",
                  {"subject": "courses/Keep", "name": "book.pdf"})
check("a material goes to the trash", status == 200 and not os.path.exists(
    os.path.join(atlas, "courses", "Keep", "materials", "book.pdf")))
check("with its ink", not os.path.exists(ink) and any(
    os.path.isfile(os.path.join(TRASH, d, ".ink", os.path.basename(ink)))
    for d in os.listdir(TRASH)))
check("and a session reading it forgets the document",
      (sessions.get(reader["id"], atlas).get("doc") is None))
check("and no commit, the file being ignored", commits() == n)
status, _ = ask("POST", "/material/delete?subject=courses/Keep", {"name": "book.pdf"})
check("asked again it is 404", status == 404)

put("courses/Keep/materials/notes.pdf", "%PDF-1.4 notes\n")
put("courses/Keep/materials/notes.txt", "the notes' source\n")
notes_id = sessions.ink_ident("materials/notes.pdf")
notes_reader = sessions.new("reading notes", base=atlas, now=1.7e9 + 70)
sessions.bind(notes_reader["id"], "courses/Keep", base=atlas)
sessions.repo(notes_reader["id"], atlas).set_state(
    doc={"id": notes_id, "page": 2, "name": "notes.pdf"})
status, _ = ask("POST", "/material/delete?subject=courses/Keep",
                {"subject": "courses/Keep", "name": "notes.txt"})
check("deleting notes.txt leaves a session reading notes.pdf alone",
      status == 200 and (sessions.get(notes_reader["id"], atlas).get("doc") or {})
      .get("id") == notes_id)
status, _ = ask("POST", "/material/delete?subject=courses/Keep",
                {"subject": "courses/Keep", "name": "notes.pdf"})
check("and deleting the PDF itself clears it",
      status == 200 and sessions.get(notes_reader["id"], atlas).get("doc") is None)

# ---------------------------------------------------------------------------
# a document
# ---------------------------------------------------------------------------
art = artifacts.create(os.path.join(atlas, "courses", "Keep"), "Delete me")
put(os.path.relpath(os.path.join(art["dir"], art["source"]), atlas), "# Delete me\n")
keep_a = sessions.new("first reading it", base=atlas, now=1.7e9 + 80)
keep_b = sessions.new("second reading it", base=atlas, now=1.7e9 + 81)
for one in (keep_a, keep_b):
    sessions.bind(one["id"], "courses/Keep", base=atlas)
    sessions.repo(one["id"], atlas).set_state(
        doc={"id": art["id"], "page": 1, "name": "Delete me"})
away = sessions.new("reading it elsewhere", base=atlas, now=1.7e9 + 82)
sessions.bind(away["id"], "courses/Many", base=atlas)
sessions.repo(away["id"], atlas).set_state(
    doc={"id": art["id"], "page": 1, "name": "Delete me"})
status, got = ask("POST", "/doc/delete?subject=courses/Keep",
                  {"subject": "courses/Keep", "id": art["id"]})
check("POST /doc/delete clears every session on that subject reading it",
      status == 200 and got.get("ok")
      and sessions.get(keep_a["id"], atlas).get("doc") is None
      and sessions.get(keep_b["id"], atlas).get("doc") is None)
check("and leaves a session on another subject with that id alone",
      (sessions.get(away["id"], atlas).get("doc") or {}).get("id") == art["id"])

# ---------------------------------------------------------------------------
# a session
# ---------------------------------------------------------------------------
doomed = sessions.new("doomed", base=atlas)
status, _ = ask("GET", "/s/%s/board" % doomed["id"])
check("a session's board answers", status == 200)
status, got = ask("POST", "/session/delete", {"id": doomed["id"]})
check("a session is deleted", status == 200 and got.get("ok"))
check("to the trash", not sessions.path(doomed["id"], atlas) and any(
    os.path.isdir(os.path.join(TRASH, d, doomed["id"])) for d in os.listdir(TRASH)))
check("and its board is gone with it",
      ask("GET", "/s/%s/board" % doomed["id"])[0] == 404)
check("no such session is 404",
      ask("POST", "/session/delete", {"id": doomed["id"]})[0] == 404
      and ask("POST", "/session/delete", {"id": "../x"})[0] == 404)
check("under /s/<id>/ the delete routes are not served",
      ask("POST", "/s/%s/session/delete" % open_one["id"],
          {"id": open_one["id"]})[0] == 404
      and sessions.path(open_one["id"], atlas))


class Busy(object):
    def busy(self, sid=None):
        return sid == open_one["id"]


runner_service.RUNNER = Busy()
status, _ = ask("POST", "/session/delete", {"id": open_one["id"]})
check("a session whose turn runs gets 409", status == 409
      and sessions.path(open_one["id"], atlas))
runner_service.RUNNER = None

# ---------------------------------------------------------------------------
# a session hides from Continue without being deleted
# ---------------------------------------------------------------------------
status, got = ask("POST", "/session/hide", {"id": open_one["id"]})
check("a session can be hidden, not deleted",
      status == 200 and got.get("ok") and got.get("hidden") is True
      and sessions.path(open_one["id"], atlas)
      and sessions.get(open_one["id"], atlas).get("hidden") is True)
status, listing = ask("GET", "/sessions.json")
check("/sessions.json lists it, marked hidden",
      status == 200 and any(r.get("id") == open_one["id"]
                            and r.get("hidden") is True
                            for r in listing.get("sessions", [])))
status, got = ask("POST", "/session/hide",
                  {"id": open_one["id"], "hidden": False})
check("and show puts it back in Continue",
      status == 200 and sessions.get(open_one["id"], atlas).get("hidden") is None)
check("a bad hidden value is 400 and changes nothing",
      ask("POST", "/session/hide",
          {"id": open_one["id"], "hidden": "yes"})[0] == 400
      and sessions.get(open_one["id"], atlas).get("hidden") is None)
check("no such session is 404",
      ask("POST", "/session/hide", {"id": "../x"})[0] == 404)

# ---------------------------------------------------------------------------
# the trash, pruned at 30 days
# ---------------------------------------------------------------------------
now = time.time()
old = time.strftime(sessions.STAMP, time.localtime(now - 31 * 86400))
young = time.strftime(sessions.STAMP, time.localtime(now - 29 * 86400))
for name in (old, old + "-2", young, "not-a-stamp"):
    os.makedirs(os.path.join(TRASH, name, "x"))
pruned = sessions.prune_trash(now=now)
check("the trash drops entries older than 30 days",
      sorted(pruned) == [old, old + "-2"]
      and not os.path.exists(os.path.join(TRASH, old)))
check("and keeps younger ones, and anything it did not make",
      os.path.isdir(os.path.join(TRASH, young))
      and os.path.isdir(os.path.join(TRASH, "not-a-stamp")))
src = open(os.path.join(ROOT, "tutorboard", "server", "app.py")).read()
check("the server prunes it at startup", "sessions.prune_trash()" in src)

httpd.shutdown()
if fails:
    print("\n%d failed" % len(fails))
    sys.exit(1)
print("\nall passed")
