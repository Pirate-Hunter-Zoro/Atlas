#!/usr/bin/env python3
"""The media subject over HTTP: /subjects.json fields, creation with a medium,
the Story payloads addressed by subject id, and no path ever leaked.

One server on an ephemeral port over a temp Atlas tree with git; a media
subject's guide and progress are read from its files, and the Story routes are
addressed by subject id, never a filesystem path.
"""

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

tmp = tempfile.mkdtemp(prefix="tutor-media-server-")
atlas = os.path.realpath(os.path.join(tmp, "Atlas"))
os.environ["BOARD_STATE_DIR"] = os.path.join(tmp, ".state")
os.environ["TUTORBOARD_TRASH"] = os.path.join(tmp, ".trash")
os.environ["XDG_CONFIG_HOME"] = os.path.join(tmp, ".config")
os.environ["TUTORBOARD_COURSES"] = atlas
os.environ["TUTORBOARD_PAGES"] = os.path.join(tmp, ".pages")
for k, v in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@t"),
             ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@t")):
    os.environ[k] = v

from tutorboard import media, sessions                        # noqa: E402
from tutorboard.server import app                             # noqa: E402
from tutorboard.runner import service as runner_service       # noqa: E402

fails = []


def check(name, cond, detail=""):
    if cond:
        print("ok   " + name)
    else:
        fails.append(name)
        print("FAIL " + name + (("\n       " + str(detail)[:500]) if detail else ""))


runner_service.wake = lambda repo: False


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


put(".gitignore", "/sessions/\nmaterials/\n.ink/\n")
put_json("courses/Course/tutorboard.json", {"name": "Course"})
put_json("projects/Proj/tutorboard.json", {"name": "Proj"})
put_json("media/Story-Manga/tutorboard.json",
         {"name": "Story-Manga", "medium": "manga"})
put_json("media/Story-Manga/progress.json", {"positions": ["ch 1", "ch 2"]})
put_json("media/Story-Manga/guide.json", {"sections": {
    "Cast": [{"id": "caiman", "title": "Caiman", "aliases": ["Lizard head"],
              "body": "A lizard-headed man.", "revealed_at": "ch 1",
              "links": ["smoke"]}],
    "Places and factions": [],
    "Terms": [{"id": "smoke", "title": "Smoke", "aliases": ["Black smoke"],
               "body": "What a sorcerer expels.", "revealed_at": "ch 2",
               "links": ["caiman"]}],
    "Timeline": [], "Open questions": [], "Previously": []}})
put_json("media/Story-Manga/docs/secret/doc.json",
         {"title": "Hidden write-up", "source": "secret.md",
          "sessions": [], "asked_at": None})
put("media/Story-Manga/docs/secret/secret.md", "# Hidden write-up\n")
put("media/Story-Manga/materials/page.pdf", "%PDF-1.4 page\n")
put_json("media/Story-Anime/tutorboard.json",
         {"name": "Story-Anime", "medium": "anime"})
put_json("media/Story-Anime/progress.json", {"positions": ["s2e1"]})
put_json("media/Story-Anime/guide.json", {"sections": {
    "Cast": [{"id": "caiman", "title": "Caiman (anime)", "aliases": [],
              "body": "The anime's Caiman.", "revealed_at": "s2e1",
              "links": []}],
    "Places and factions": [], "Terms": [], "Timeline": [],
    "Open questions": [], "Previously": []}})
put_json("media/NoMedium/tutorboard.json", {"name": "NoMedium"})
put_json("media/BadMedium/tutorboard.json",
         {"name": "BadMedium", "medium": "novel"})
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
            if atlas in v or "/tmp/" in v or "tutor-media-server" in v:
                bad.append(where + "=" + v[:80])
    walk(value, "$")
    return bad


# ---------------------------------------------------------------------------
# creating a media subject through /subjects/new
# ---------------------------------------------------------------------------
before = int(git("rev-list", "--count", "HEAD").strip())
status, got = ask("POST", "/subjects/new",
                  {"kind": "media", "name": "Story-Show", "medium": "show"})
check("POST /subjects/new makes a media subject with its medium (%d)" % status,
      status == 200 and got.get("ok")
      and got.get("subject", {}).get("id") == "media/Story-Show"
      and got.get("subject", {}).get("kind") == "media"
      and got.get("subject", {}).get("medium") == "show"
      and got.get("subject", {}).get("name") == "Story-Show", got)
check("its tutorboard.json holds {name, medium}, and it is committed",
      json.load(open(os.path.join(atlas, "media", "Story-Show", "tutorboard.json")))
      == {"name": "Story-Show", "medium": "show"}
      and os.path.isfile(os.path.join(atlas, "media", "Story-Show", "TUTOR.md"))
      and int(git("rev-list", "--count", "HEAD").strip()) == before + 1
      and "media/Story-Show/tutorboard.json" in git(
          "show", "--name-only", "--format=", "HEAD").split())
check("a request for a media subject with no medium is refused, naming the media",
      ask("POST", "/subjects/new", {"kind": "media", "name": "NoMedium2"})[0] == 400
      and "medium" in ask("POST", "/subjects/new",
                          {"kind": "media", "name": "NoMedium2"})[1].get("error", ""))
status, got = ask("POST", "/subjects/new",
                  {"kind": "media", "name": "BadMedium2", "medium": "novel"})
check("an invalid medium is refused and makes nothing",
      status == 400 and "manga" in got.get("error", "")
      and not os.path.exists(os.path.join(atlas, "media", "BadMedium2")))
status, got = ask("POST", "/subjects/new", {"kind": "family", "name": "X"})
check("an unknown kind is refused, naming course, project and media",
      status == 400 and "media" in got.get("error", ""))
status, got = ask("POST", "/subjects/new", {"kind": "course", "name": "Fresh"})
check("a course made from the same route still carries no medium field",
      status == 200 and got.get("subject", {}).get("kind") == "course"
      and "medium" not in got.get("subject", {}), got)

# ---------------------------------------------------------------------------
# /subjects.json
# ---------------------------------------------------------------------------
status, got = ask("GET", "/subjects.json")
listed = got.get("subjects", [])
base_keys = {"id", "kind", "slug", "name"}
by_id = dict((s["id"], s) for s in listed)
courses = [s for s in listed if s.get("kind") == "course"]
projects = [s for s in listed if s.get("kind") == "project"]
media_ones = [s for s in listed if s.get("kind") == "media"]
check("/subjects.json lists courses, projects and media",
      status == 200 and got.get("ok")
      and "courses/Course" in by_id and "projects/Proj" in by_id
      and "media/Story-Manga" in by_id and "media/Story-Anime" in by_id
      and "media/Story-Show" in by_id)
check("course records keep exactly id, kind, slug and name",
      courses and all(set(s) == base_keys for s in courses))
check("project records add current and next, null with no blueprint",
      projects and all(set(s) == base_keys | {"current", "next"} for s in projects)
      and all(s["current"] is None and s["next"] is None for s in projects))
valid_media = [s for s in media_ones
               if s["id"] in ("media/Story-Manga", "media/Story-Anime",
                              "media/Story-Show")]
check("valid media records add medium, positions and current",
      valid_media
      and all(set(s) == base_keys | {"medium", "positions", "current"}
              for s in valid_media)
      and by_id["media/Story-Manga"]["medium"] == "manga"
      and by_id["media/Story-Manga"]["positions"] == ["ch 1", "ch 2"]
      and by_id["media/Story-Manga"]["current"] == "ch 2"
      and by_id["media/Story-Anime"]["current"] == "s2e1"
      and by_id["media/Story-Show"]["medium"] == "show")
check("an invalid or missing medium lists as empty, with its reason and no position",
      by_id["media/NoMedium"]["medium"] == ""
      and by_id["media/NoMedium"]["current"] == ""
      and "names no medium" in by_id["media/NoMedium"]["medium_problem"]
      and by_id["media/BadMedium"]["medium"] == ""
      and by_id["media/BadMedium"]["positions"] == []
      and "novel" in by_id["media/BadMedium"]["medium_problem"])
check("only invalid or missing media carry medium_problem",
      all("medium_problem" not in s for s in valid_media))
check("/subjects.json leaks no filesystem path", not leaks(got), leaks(got))

# ---------------------------------------------------------------------------
# /story.json, addressed by subject id
# ---------------------------------------------------------------------------
status, got = ask("GET", "/story.json?subject=media%2FStory-Manga")
check("/story.json answers a media subject by id (%d)" % status,
      status == 200 and got.get("ok")
      and got.get("subject", {}).get("id") == "media/Story-Manga"
      and got.get("subject", {}).get("name") == "Story-Manga"
      and got.get("subject", {}).get("medium") == "manga"
      and got.get("subject", {}).get("positions") == ["ch 1", "ch 2"]
      and got.get("subject", {}).get("current") == "ch 2", got)
check("it lists the six fixed sections, in order",
      got.get("sections") == list(media.SECTIONS)
      and list(got.get("guide", {}).get("sections", {}).keys())
      == list(media.SECTIONS))
entries = got.get("entries") or []
extras = [e for e in entries if e.get("id") in ("caiman", "smoke")]
check("each entry carries its section, title, aliases, body, revealed_at and links",
      len(entries) == 2 and len(extras) == 2
      and sorted(e["section"] for e in entries) == ["Cast", "Terms"]
      and all(set(e) >= {"id", "title", "aliases", "body", "revealed_at",
                         "links", "section"} for e in entries)
      and any(e["id"] == "caiman" and e["aliases"] == ["Lizard head"]
              and e["revealed_at"] == "ch 1" and e["links"] == ["smoke"]
              for e in entries)
      and any(e["id"] == "smoke" and e["revealed_at"] == "ch 2"
              and e["links"] == ["caiman"] for e in entries), entries)
check("the guide payload has nothing ahead of the current position",
      all(e["revealed_at"] in ("ch 1", "ch 2") for e in entries)
      and all(e["revealed_at"] != "ch 3" for e in entries))
check("/story.json leaks no filesystem path", not leaks(got), leaks(got))

status, got = ask("GET", "/story.json?subject=Story-Manga")
check("a bare slug is refused: Story data is addressed by subject id only",
      status == 404 and got.get("ok") is False, got)
status, got = ask("GET", "/story.json?subject=" + urllib.parse.quote(
    os.path.join(atlas, "media", "Story-Manga"), safe=""))
check("a filesystem path is refused: Story data is addressed by subject id only",
      status == 404 and got.get("ok") is False, got)
status, got = ask("GET", "/story.json?subject=media%2FStory-Anime")
check("a second medium of the same story returns its own guide and position alone",
      status == 200 and got["subject"]["medium"] == "anime"
      and got["subject"]["positions"] == ["s2e1"]
      and [e["title"] for e in got["entries"]] == ["Caiman (anime)"]
      and all(e["id"] != "smoke" for e in got["entries"]))
status, got = ask("GET", "/story.json?subject=media%2FNope")
check("an unknown subject id is 404", status == 404 and got.get("ok") is False)
status, got = ask("GET", "/story.json?subject=courses%2FCourse")
check("a course is 404: not a media subject",
      status == 404 and "not a media subject" in got.get("error", ""))
status, got = ask("GET", "/story.json?subject=projects%2FProj")
check("a project is 404: not a media subject",
      status == 404 and "not a media subject" in got.get("error", ""))
status, got = ask("GET", "/story.json?subject=media%2FNoMedium")
check("a media subject with no valid medium is 404",
      status == 404 and "medium" in got.get("error", ""))
status, got = ask("GET", "/story.json?subject=media%2FBadMedium")
check("a media subject with an invalid medium is 404",
      status == 404 and "medium" in got.get("error", ""))
status, got = ask("GET", "/story.json?subject=media%2F..%2Fmedia%2FStory-Manga")
check("a path-like subject is refused as no such subject",
      status == 404 and got.get("ok") is False)
status, got = ask("GET", "/story.json")
check("/story.json with no subject named is 400",
      status == 400 and "subject" in got.get("error", ""))

# ---------------------------------------------------------------------------
# /stories.json
# ---------------------------------------------------------------------------
status, got = ask("GET", "/stories.json")
check("/stories.json lists every media subject and no course or project",
      status == 200 and got.get("ok")
      and sorted(s["id"] for s in got.get("subjects", []))
      == sorted(["media/Story-Manga", "media/Story-Anime", "media/NoMedium",
                 "media/BadMedium", "media/Story-Show"])
      and all(s.get("kind") is None for s in got.get("subjects", []))
      and all("medium" in s and "current" in s and "positions" in s
              for s in got.get("subjects", [])))
every = got.get("entries", [])
check("/stories.json carries every revealed entry, named by its subject",
      sorted((e["subject"], e["id"]) for e in every)
      == [("media/Story-Anime", "caiman"), ("media/Story-Manga", "caiman"),
          ("media/Story-Manga", "smoke")]
      and all(set(e) >= {"subject", "subject_name", "medium", "id", "title",
                         "aliases", "section", "revealed_at"} for e in every)
      and any(e["subject"] == "media/Story-Manga" and e["id"] == "caiman"
              and e["subject_name"] == "Story-Manga" and e["medium"] == "manga"
              and e["section"] == "Cast" and e["revealed_at"] == "ch 1"
              for e in every), every)
check("/stories.json leaks no filesystem path", not leaks(got), leaks(got))

# ---------------------------------------------------------------------------
# the page, a media-bound session, and the library
# ---------------------------------------------------------------------------
status, page = ask("GET", "/story")
check("GET /story serves the Story page",
      status == 200 and 'id="story-tabs"' in page and "/static/story.js" in page)
status, page = ask("GET", "/story/")
check("and /story/ does too", status == 200 and 'id="story-tabs"' in page)
status, shell = ask("GET", "/sw.js")
check("the service worker shell prefers /story and the Story assets",
      status == 200 and '"/story"' in shell and '"/static/story.js"' in shell
      and '"/static/story.css"' in shell)

status, made = ask("POST", "/sessions/new", {"title": "on the manga"})
SID = made.get("id")
status, got = ask("POST", "/s/%s/bind" % SID, {"subject": "media/Story-Manga"})
check("a session binds to a media subject, and the reply names its medium",
      status == 200 and got.get("changed") is True
      and got.get("subject", {}).get("kind") == "media"
      and got.get("subject", {}).get("medium") == "manga")
def media_state():
    status, got = ask("GET", "/s/%s/board.json" % SID)
    st = (got.get("state") or {}) if isinstance(got, dict) else {}
    return st if st.get("subject_kind") == "media" else None


st = until(media_state) or {}
check("the media session's state carries its kind, medium, positions and current",
      st.get("subject") == "media/Story-Manga"
      and st.get("subject_id") == "media/Story-Manga"
      and st.get("subject_kind") == "media" and st.get("medium") == "manga"
      and st.get("positions") == ["ch 1", "ch 2"] and st.get("current") == "ch 2",
      st)
status, got = ask("GET", "/s/%s/story.json" % SID)
check("under the session, /story.json answers the bound media subject's payload",
      status == 200 and got.get("subject", {}).get("id") == "media/Story-Manga"
      and len(got.get("entries") or []) == 2)
status, got = ask("GET", "/s/%s/story" % SID)
check("and the Story page itself is served inside a session",
      status == 200 and 'id="story-tabs"' in got)

status, got = ask("GET", "/library.json?subject=media%2FStory-Manga")
docs = got.get("documents") or []
rels = [d.get("rel") or "" for d in docs]
check("a media subject's library lists no docs/ write-up and no current write-up",
      status == 200 and got.get("current") is None
      and not any(r.startswith("docs/") or "/docs/" in r for r in rels)
      and "materials/page.pdf" in rels, rels)
status, got = ask("GET", "/materials.json?subject=media%2FStory-Manga")
check("its materials are listed like a course's",
      status == 200 and [m["name"] for m in got.get("materials", [])]
      == ["page.pdf"])
status, got = ask("GET", "/story.json?subject=media%2FStory-Show")
check("a subject just made through the API answers its own Story payload",
      status == 200 and got["subject"]["medium"] == "show"
      and got["subject"]["positions"] == [] and got["entries"] == [])

httpd.shutdown()
if fails:
    print("\n%d FAILED" % len(fails))
    sys.exit(1)
print("\nmedia over HTTP: a medium on creation, Story payloads by subject id, "
      "and no path leaked")
