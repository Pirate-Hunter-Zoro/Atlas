#!/usr/bin/env python3
"""The project blueprint over HTTP: the /blueprint.json payload addressed by
exact subject id, the /blueprint page, the service-worker shell, the project
current/next fields in /subjects.json, and a project-bound session's state.

One server on an ephemeral port over a temp Atlas tree with git; no path is
ever leaked in a reply.
"""

import hashlib
import http.client
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

tmp = tempfile.mkdtemp(prefix="tutor-blueprint-server-")
atlas = os.path.realpath(os.path.join(tmp, "Atlas"))
os.environ["BOARD_STATE_DIR"] = os.path.join(tmp, ".state")
os.environ["TUTORBOARD_TRASH"] = os.path.join(tmp, ".trash")
os.environ["XDG_CONFIG_HOME"] = os.path.join(tmp, ".config")
os.environ["TUTORBOARD_COURSES"] = atlas
os.environ["TUTORBOARD_PAGES"] = os.path.join(tmp, ".pages")
for k, v in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@t"),
             ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@t")):
    os.environ[k] = v

from tutorboard import brief, paths, sessions                 # noqa: E402
from tutorboard.server import app                             # noqa: E402
from tutorboard.server.routes import pages as pages_route     # noqa: E402
from tutorboard.runner import service as runner_service       # noqa: E402

fails = []


def check(name, cond, detail=""):
    if cond:
        print("ok   " + name)
    else:
        fails.append(name)
        print("FAIL " + name + (("\n       " + str(detail)[:500]) if detail else ""))


WAKE_CALLS = []


def _record_wake(repo):
    WAKE_CALLS.append(getattr(repo, "live", None))
    return False


runner_service.wake = _record_wake


def put(rel, text):
    p = os.path.join(atlas, *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(text)
    return p


def put_json(rel, obj):
    return put(rel, json.dumps(obj, indent=2) + "\n")


def git(*args):
    return subprocess.run(["git", "-C", atlas] + list(args), check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          universal_newlines=True).stdout


BLUEPRINT = {
    "components": [
        {"id": "engine", "name": "Engine", "kind": "module",
         "summary": "Runs the turns.", "status": "active"},
        {"id": "store", "name": "Store", "kind": "module",
         "summary": "Saves the data.", "status": "done"},
        {"id": "ui", "name": "UI", "kind": "surface",
         "summary": "Draws the pages.", "status": "planned"},
    ],
    "relations": [
        {"id": "engine-store", "from": "engine", "to": "store",
         "label": "writes", "explanation": "Engine writes the store."},
        {"id": "ui-engine", "from": "ui", "to": "engine",
         "label": "calls", "explanation": "UI calls the engine."},
    ],
    "parts": [
        {"id": "route", "component": "engine", "name": "Route",
         "kind": "file", "summary": "Answers requests.", "status": "active"},
        {"id": "hub", "component": "engine", "name": "Hub",
         "kind": "file", "summary": "Pushes payloads.", "status": "planned"},
    ],
    "part_relations": [
        {"id": "route-hub", "from": "route", "to": "hub",
         "label": "dirties", "explanation": "A route dirties the hub."},
    ],
    "progress": [
        {"seq": 1, "component": "store", "text": "Store written."},
        {"seq": 2, "component": "engine", "text": "Engine runs a turn."},
    ],
    "next": {"component": "ui", "text": "Draw the master view."},
    "current": "engine",
    "overview": {
        "what": "A fixture project for the blueprint.",
        "use": "Open it and tap a component.",
        "flow": "Components call each other through the engine.",
        "output": "A working engine and pages."
    },
}

put(".gitignore", "/sessions/\nmaterials/\n.ink/\n")
put_json("courses/Course/tutorboard.json", {"name": "Course"})
put_json("media/Story-Manga/tutorboard.json",
         {"name": "Story-Manga", "medium": "manga"})
put_json("media/Story-Manga/progress.json", {"positions": ["ch 1", "ch 2"]})
put_json("projects/Proj/tutorboard.json", {"name": "Proj"})
put_json("projects/Proj/blueprint.json", BLUEPRINT)
put_json("projects/Empty/tutorboard.json", {"name": "Empty"})
put_json("projects/BadJson/tutorboard.json", {"name": "BadJson"})
put("projects/BadJson/blueprint.json", "{not json\n")
put("projects/BadConfig/tutorboard.json", "{not json\n")
put_json("projects/BadConfig/blueprint.json", BLUEPRINT)
subprocess.run(["git", "init", "-q", atlas], check=True)
git("add", "-A")
git("-c", "commit.gpgsign=false", "commit", "-q", "-m", "fixture")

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
        return r.status, raw.decode("utf-8", "replace")


def until(fn, seconds=8.0):
    deadline = time.time() + seconds
    while time.time() < deadline:
        got = fn()
        if got:
            return got
        time.sleep(0.1)
    return fn()


def leaks(value):
    """Any string carrying the Atlas path, or a `root` key, in a payload."""
    bad = []

    def walk(v, where):
        if isinstance(v, dict):
            for k, x in v.items():
                if k in ("root", "path"):
                    bad.append(where + "." + k)
                walk(x, where + "." + str(k))
        elif isinstance(v, list):
            for i, x in enumerate(v):
                walk(x, where + "[%d]" % i)
        elif isinstance(v, str):
            if atlas in v or "/tmp/" in v or "tutor-blueprint-server" in v:
                bad.append(where + "=" + v[:80])
    walk(value, "$")
    return bad


# ---------------------------------------------------------------------------
# /blueprint.json, addressed by exact subject id
# ---------------------------------------------------------------------------
status, got = ask("GET", "/blueprint.json?subject=projects%2FProj")
check("/blueprint.json answers a project subject by id (%d)" % status,
      status == 200 and got.get("ok")
      and got.get("subject") == {"id": "projects/Proj", "name": "Proj",
                                 "slug": "Proj"}, got)
check("the payload carries the whole filtered blueprint store",
      set(got) == {"ok", "subject", "components", "relations", "parts",
                   "part_relations", "progress", "next", "current",
                   "overview"}
      and got.get("overview") == BLUEPRINT["overview"]
      and got.get("components") == BLUEPRINT["components"]
      and got.get("relations") == BLUEPRINT["relations"]
      and got.get("parts") == BLUEPRINT["parts"]
      and got.get("part_relations") == BLUEPRINT["part_relations"]
      and got.get("progress") == BLUEPRINT["progress"]
      and got.get("next") == BLUEPRINT["next"]
      and got.get("current") == "engine", got)
check("/blueprint.json leaks no filesystem path", not leaks(got), leaks(got))

status, got = ask("GET", "/blueprint.json?subject=projects%2FEmpty")
check("a project with no blueprint.json answers an empty store",
      status == 200 and got.get("ok")
      and got.get("components") == [] and got.get("relations") == []
      and got.get("parts") == [] and got.get("part_relations") == []
      and got.get("progress") == [] and got.get("next") is None
      and got.get("current") is None and got.get("overview") is None, got)

status, got = ask("GET", "/blueprint.json?subject=projects%2FNope")
check("an unknown subject id is 404 no such subject",
      status == 404 and got.get("ok") is False
      and got.get("error") == "no such subject", got)
status, got = ask("GET", "/blueprint.json?subject=Proj")
check("a bare slug is refused: blueprint data is addressed by subject id only",
      status == 404 and got.get("ok") is False, got)
status, got = ask("GET", "/blueprint.json?subject=" + urllib.parse.quote(
    os.path.join(atlas, "projects", "Proj"), safe=""))
check("a filesystem path is refused: blueprint data is addressed by subject id only",
      status == 404 and got.get("ok") is False, got)
status, got = ask("GET", "/blueprint.json?subject=" + urllib.parse.quote(
    "projects/../courses/Course", safe=""))
check("a path-like subject is refused as no such subject",
      status == 404 and got.get("ok") is False, got)
status, got = ask("GET", "/blueprint.json?subject=courses%2FCourse")
check("a course is 404: not a project subject",
      status == 404 and "not a project subject" in got.get("error", ""), got)
status, got = ask("GET", "/blueprint.json?subject=media%2FStory-Manga")
check("a media subject is 404: not a project subject",
      status == 404 and "not a project subject" in got.get("error", ""), got)
status, got = ask("GET", "/blueprint.json?subject=projects%2FBadJson")
check("malformed blueprint.json is 404 unreadable",
      status == 404 and got.get("error")
      == "the blueprint data could not be read", got)
status, got = ask("GET", "/blueprint.json?subject=projects%2FBadConfig")
check("malformed tutorboard.json is 404 unreadable",
      status == 404 and got.get("error")
      == "the blueprint data could not be read", got)
status, got = ask("GET", "/blueprint.json")
check("/blueprint.json with no subject named is 400",
      status == 400 and "subject" in got.get("error", ""), got)

# ---------------------------------------------------------------------------
# /subjects.json: project rows carry current and next
# ---------------------------------------------------------------------------
status, got = ask("GET", "/subjects.json")
by_id = dict((s["id"], s) for s in got.get("subjects", []))
base_keys = {"id", "kind", "slug", "name"}
project_rows = [s for s in got.get("subjects", []) if s.get("kind") == "project"]
course_rows = [s for s in got.get("subjects", []) if s.get("kind") == "course"]
media_rows = [s for s in got.get("subjects", []) if s.get("kind") == "media"]
check("/subjects.json lists every subject",
      status == 200 and got.get("ok")
      and sorted(by_id) == sorted([
          "courses/Course", "media/Story-Manga", "projects/Proj",
          "projects/Empty", "projects/BadJson", "projects/BadConfig"]), sorted(by_id))
check("a project row carries its blueprint current and next",
      by_id["projects/Proj"].get("current") == "engine"
      and by_id["projects/Proj"].get("next") == {
          "component": "ui", "text": "Draw the master view."}
      and set(by_id["projects/Proj"]) == base_keys | {"current", "next"},
      by_id["projects/Proj"])
check("a project with no or unreadable blueprint lists null current and next",
      all(s["current"] is None and s["next"] is None
          for s in project_rows if s["id"] != "projects/Proj")
      and all(set(s) == base_keys | {"current", "next"} for s in project_rows),
      [s for s in project_rows if s["id"] != "projects/Proj"])
check("course rows keep exactly id, kind, slug and name",
      course_rows and all(set(s) == base_keys for s in course_rows))
check("media rows keep medium, positions and current, with no next",
      media_rows and all(set(s) == base_keys | {"medium", "positions",
                                                "current"} for s in media_rows))
check("/subjects.json leaks no filesystem path", not leaks(got), leaks(got))

# ---------------------------------------------------------------------------
# POST /blueprint/start-tutor
# ---------------------------------------------------------------------------
_bp_file = os.path.join(atlas, "projects", "Proj", "blueprint.json")
_bp_before = open(_bp_file, "rb").read()
_status, _before_payload = ask("GET", "/blueprint.json?subject=projects%2FProj")
check("GET /blueprint.json carries the project overview object",
      _status == 200 and _before_payload.get("overview")
      == BLUEPRINT["overview"], _before_payload.get("overview"))
_sessions_before = set(os.listdir(os.path.join(atlas, "sessions"))) \
    if os.path.isdir(os.path.join(atlas, "sessions")) else set()
WAKE_CALLS.clear()
status, started = ask("POST", "/blueprint/start-tutor?subject=projects%2FProj",
                      {"component": "engine"})
_sid = started.get("id") if isinstance(started, dict) else None
check("POST /blueprint/start-tutor creates a session, returns id and url",
      status == 200 and started.get("ok") is True
      and started.get("component") == "engine"
      and isinstance(_sid, str) and sessions.ID_RE.match(_sid)
      and started.get("url") == "/s/%s/board" % _sid
      and set(started) == {"ok", "id", "url", "component"}, started)
_rec = sessions.get(_sid, atlas) if _sid else None
check("the started session is bound to the project, focused on the component, "
      "and titled after both",
      _rec is not None and _rec.get("subject") == "projects/Proj"
      and _rec.get("focus") == "engine"
      and _rec.get("mode") == "teach" and _rec.get("view") == "board"
      and "Engine" in (_rec.get("title") or "")
      and "Proj" in (_rec.get("title") or ""), _rec)
_inbox = os.path.join(atlas, "sessions", _sid or "", "inbox", "messages.jsonl")
_turns = os.path.join(atlas, "sessions", _sid or "", "turns.jsonl")
_msgs = []
if os.path.isfile(_inbox):
    with open(_inbox, encoding="utf-8") as fh:
        _msgs = [json.loads(line) for line in fh if line.strip()]
_turn_rows = []
if os.path.isfile(_turns):
    with open(_turns, encoding="utf-8") as fh:
        _turn_rows = [json.loads(line) for line in fh if line.strip()]
check("the tutor's begin turn was written and woken",
      any(m.get("signal") == "begin" and "[begin]" in (m.get("text") or "")
          for m in _msgs)
      and any(r.get("signal") == "begin" for r in _turn_rows)
      and any(os.path.basename(p or "") == _sid for p in WAKE_CALLS),
      (_msgs, _turn_rows, WAKE_CALLS))
check("start-tutor does not change the blueprint current or the file",
      open(_bp_file, "rb").read() == _bp_before
      and ask("GET", "/blueprint.json?subject=projects%2FProj")[1]
          .get("current") == "engine")
status, got = ask("GET", "/s/%s/blueprint.json" % _sid)
check("the started session opens on the bound project's blueprint",
      status == 200 and got.get("ok") is True
      and got.get("current") == "engine"
      and got.get("overview") == BLUEPRINT["overview"], got)
_brief_block = brief.project_sense(sessions.repo(_sid, atlas),
                                   sessions.get(_sid, atlas))
check("the started session's brief carries overview, current/next, status, "
      "progress and the focus component's parts and part relations",
      "overview what: " + BLUEPRINT["overview"]["what"] in _brief_block
      and "overview use: " + BLUEPRINT["overview"]["use"] in _brief_block
      and "overview flow: " + BLUEPRINT["overview"]["flow"] in _brief_block
      and "overview output: " + BLUEPRINT["overview"]["output"] in _brief_block
      and "current: engine; next: ui -- Draw the master view." in _brief_block
      and "1 done component (Store)" in _brief_block
      and "1 active component (Engine)" in _brief_block
      and "1 planned component" in _brief_block
      and "1. Store: Store written." in _brief_block
      and "2. Engine: Engine runs a turn." in _brief_block
      and "focus component: Engine [engine, module, active]" in _brief_block
      and "summary: Runs the turns." in _brief_block
      and "- Route [file, active]: Answers requests." in _brief_block
      and "- Hub [file, planned]: Pushes payloads." in _brief_block
      and "- Route -> Hub: dirties -- A route dirties the hub."
          in _brief_block, _brief_block)

_sessions_after_start = set(os.listdir(os.path.join(atlas, "sessions")))
for label, body, why in [
    ("a missing component is 400", {}, "component"),
    ("a malformed component id is 400", {"component": "Bad_ID"}, "component"),
    ("a non-string component is 400", {"component": 7}, "component"),
    ("an unknown component is 400", {"component": "ghost"}, "no component"),
    ("a path-like component is 400", {"component": "../engine"}, "component"),
]:
    status, got = ask("POST",
                      "/blueprint/start-tutor?subject=projects%2FProj", body)
    check("POST /blueprint/start-tutor refuses %s" % label,
          status == 400 and got.get("ok") is False
          and why in got.get("error", ""), got)
check("refused start-tutor calls create no session",
      set(os.listdir(os.path.join(atlas, "sessions")))
      == _sessions_after_start)
for label, path in [
    ("an unknown subject is 404",
     "/blueprint/start-tutor?subject=projects%2FNope"),
    ("a bare slug is 404", "/blueprint/start-tutor?subject=Proj"),
    ("a filesystem path is 404", "/blueprint/start-tutor?subject="
     + urllib.parse.quote(os.path.join(atlas, "projects", "Proj"), safe="")),
    ("a path-like subject is 404",
     "/blueprint/start-tutor?subject=" + urllib.parse.quote(
         "projects/../courses/Course", safe="")),
]:
    status, got = ask("POST", path, {"component": "store"})
    check("POST /blueprint/start-tutor refuses %s" % label,
          status == 404 and got.get("ok") is False, got)
for label, subj in [("a course", "courses%2FCourse"),
                    ("a media subject", "media%2FStory-Manga")]:
    status, got = ask("POST",
                      "/blueprint/start-tutor?subject=" + subj,
                      {"component": "store"})
    check("POST /blueprint/start-tutor refuses %s as not a project subject"
          % label,
          status == 404 and "not a project subject" in got.get("error", ""),
          got)
status, got = ask("POST", "/blueprint/start-tutor?subject=projects%2FBadJson",
                  {"component": "store"})
check("POST /blueprint/start-tutor refuses an unreadable blueprint as 404",
      status == 404 and got.get("error")
      == "the blueprint data could not be read", got)

# ---------------------------------------------------------------------------
# the page, and the service-worker shell
# ---------------------------------------------------------------------------
status, page = ask("GET", "/blueprint")
check("GET /blueprint serves the Blueprint page",
      status == 200 and "/static/blueprint.js" in page
      and "/static/blueprint.css" in page, str(page)[:120])
status, page = ask("GET", "/blueprint/")
check("and /blueprint/ does too",
      status == 200 and "/static/blueprint.js" in page)

status, shell = ask("GET", "/sw.js")
check("the service worker shell includes the Blueprint page and its assets",
      status == 200 and '"/blueprint"' in shell
      and '"/static/blueprint.html"' in shell
      and '"/static/blueprint.css"' in shell
      and '"/static/blueprint.js"' in shell, str(shell)[:200])
with open(os.path.join(paths.WEB, "sw.js"), encoding="utf-8") as fh:
    sw_src = fh.read()
digest = hashlib.sha256(sw_src.encode("utf-8"))
for url in pages_route.shell_urls(sw_src):
    digest.update(b"\0" + url.encode("utf-8") + b"\0")
    with open(pages_route.shell_file(url), "rb") as fh:
        digest.update(fh.read())
want_version = "board-shell-" + digest.hexdigest()[:16]
check("the served service worker hashes the Blueprint shell files into VERSION",
      status == 200 and '"board-shell-dev"' not in shell
      and ('"%s"' % want_version) in shell, want_version)

# ---------------------------------------------------------------------------
# a project-bound session: state, payload and page under /s/<id>/
# ---------------------------------------------------------------------------
status, made = ask("POST", "/sessions/new", {"title": "on the project"})
SID = made.get("id")
status, got = ask("POST", "/s/%s/bind" % SID, {"subject": "projects/Proj"})
check("a session binds to a project subject",
      status == 200 and got.get("changed") is True, got)


def project_state():
    status, got = ask("GET", "/s/%s/board.json" % SID)
    st = (got.get("state") or {}) if isinstance(got, dict) else {}
    return st if st.get("subject_kind") == "project" else None


st = until(project_state) or {}
check("the project session's state carries its subject id and project kind",
      st.get("subject") == "projects/Proj"
      and st.get("subject_id") == "projects/Proj"
      and st.get("subject_kind") == "project"
      and not st.get("medium"), st)
status, got = ask("GET", "/s/%s/blueprint.json" % SID)
check("under the session, /blueprint.json answers the bound project's payload",
      status == 200 and got.get("ok")
      and got.get("subject", {}).get("id") == "projects/Proj"
      and got.get("current") == "engine"
      and len(got.get("components") or []) == 3, got)
status, got = ask("GET", "/s/%s/blueprint" % SID)
check("and the Blueprint page itself is served inside a session",
      status == 200 and "/static/blueprint.js" in got)

status, got = ask("POST", "/s/%s/blueprint/start-tutor" % SID,
                  {"component": "ui"})
check("under a project-bound session, start-tutor uses that project",
      status == 200 and got.get("ok") is True
      and got.get("component") == "ui"
      and sessions.get(got.get("id"), atlas).get("subject")
      == "projects/Proj"
      and sessions.get(got.get("id"), atlas).get("focus") == "ui", got)

status, made = ask("POST", "/sessions/new", {"title": "on the course"})
COURSE_SID = made.get("id")
ask("POST", "/s/%s/bind" % COURSE_SID, {"subject": "courses/Course"})
status, got = ask("GET", "/s/%s/blueprint.json" % COURSE_SID)
check("a course-bound session refuses /blueprint.json as not a project subject",
      status == 404 and "not a project subject" in got.get("error", ""), got)
status, got = ask("POST", "/s/%s/blueprint/start-tutor" % COURSE_SID,
                  {"component": "store"})
check("a course-bound session refuses start-tutor as not a project subject",
      status == 404 and "not a project subject" in got.get("error", ""), got)
status, got = ask("GET", "/s/%s/blueprint.json" % made.get("id"))
check("a course-bound session still gets the page itself",
      ask("GET", "/s/%s/blueprint" % COURSE_SID)[0] == 200)

status, made = ask("POST", "/sessions/new", {"title": "unbound"})
status, got = ask("GET", "/s/%s/blueprint.json" % made.get("id"))
check("an unbound session has no project to answer",
      status == 404 and got.get("ok") is False, got)

httpd.shutdown()
if fails:
    print("\n%d FAILED" % len(fails))
    sys.exit(1)
print("\nblueprint over HTTP: payloads by subject id, the page and shell, "
      "project current/next, and no path leaked")
