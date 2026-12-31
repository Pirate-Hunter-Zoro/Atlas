#!/usr/bin/env python3
"""Media subjects: creation and binding, progress, the guide store, the brief
and its method, medium separation, and the subject behaving like a course.

Everything runs in a temp Atlas (`TUTORBOARD_COURSES`), never the real tree.
The media companion's method is `board/COMPANION.md`; courses and projects
keep `board/TEACHING.md`.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BOARD = os.path.join(ROOT, "bin", "board")
sys.path.insert(0, ROOT)

base = os.path.realpath(tempfile.mkdtemp(prefix="tutor-media-"))
trash = os.path.realpath(tempfile.mkdtemp(prefix="tutor-media-trash-"))
xdg = os.path.realpath(tempfile.mkdtemp(prefix="tutor-media-xdg-"))
os.environ["TUTORBOARD_COURSES"] = base
os.environ["TUTORBOARD_TRASH"] = trash
os.environ["XDG_CONFIG_HOME"] = xdg
os.environ["BOARD_STATE_DIR"] = os.path.join(xdg, "state")
os.environ.pop("TUTORBOARD_SESSION", None)
os.environ.pop("TUTORBOARD_TURN", None)
for k, v in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@t"),
             ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@t")):
    os.environ[k] = v

from tutorboard import brief, build, media, mode, sense, sessionbranch, sessions, subjects  # noqa: E402
from tutorboard.course import homework, library                         # noqa: E402

fails = []


def check(name, cond, detail=""):
    if cond:
        print("ok   " + name)
    else:
        fails.append(name)
        print("FAIL " + name + (("\n       " + str(detail)[:700]) if detail else ""))


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def put_json(path, obj):
    write(path, json.dumps(obj, indent=2) + "\n")


def read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def git(*args, cwd=None):
    p = subprocess.run(["git", "-C", cwd or base] + list(args),
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       universal_newlines=True, timeout=60)
    return p.returncode, p.stdout.strip()


def board(args, session=None, stdin="", cwd=None, atlas=None):
    env = dict(os.environ)
    env.pop("TUTORBOARD_SESSION", None)
    env.pop("TUTORBOARD_TURN", None)
    if atlas:
        env["TUTORBOARD_COURSES"] = atlas
    if session:
        env["TUTORBOARD_SESSION"] = session
    p = subprocess.run([sys.executable, BOARD] + list(args), cwd=cwd or base,
                       env=env, input=stdin, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, universal_newlines=True,
                       timeout=120)
    return p.returncode, p.stdout


def wt(sid):
    """The session's branch worktree root: a session writes tracked files
    there, and main receives nothing from it until End."""
    ws = sessionbranch.workspace(sid, base)
    if not ws:
        raise RuntimeError("no branch worktree for session %s" % sid)
    return ws["root"]


def at(sid, rel):
    return os.path.join(wt(sid), rel)


def guide_doc(root):
    p = os.path.join(root, "guide.json")
    return json.load(open(p, encoding="utf-8")) if os.path.isfile(p) else None


def progress_doc(root):
    p = os.path.join(root, "progress.json")
    return json.load(open(p, encoding="utf-8")) if os.path.isfile(p) else None


def map_doc(root):
    p = os.path.join(root, "map.json")
    return json.load(open(p, encoding="utf-8")) if os.path.isfile(p) else None


def has_any(text, needles):
    return any(n in text for n in needles)


try:
    # ---- the fixture Atlas -------------------------------------------------
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    write(os.path.join(base, ".gitignore"), "/sessions/\nmaterials/\n.ink/\n")
    git("add", ".gitignore")
    git("-c", "commit.gpgsign=false", "commit", "-q", "-m", "seed")
    rec, ok, said = subjects.create("courses/Topology", base=base)
    check("the fixture course is made", ok, said)
    rec, ok, said = subjects.create("projects/App", base=base)
    check("the fixture project is made", ok, said)
    course_sid = sessions.new("Topology lecture", base=base)["id"]
    sessions.bind(course_sid, "courses/Topology", base=base)
    project_sid = sessions.new("App work", base=base)["id"]
    sessions.bind(project_sid, "projects/App", base=base)
    course_sess = sessions.path(course_sid, base)
    project_sess = sessions.path(project_sid, base)

    # -----------------------------------------------------------------------
    # media creation and binding
    # -----------------------------------------------------------------------
    manga_sid = sessions.new("Manga reading", base=base)["id"]
    manga_sess = sessions.path(manga_sid, base)
    before = int(git("rev-list", "--count", "HEAD")[1])

    for label, args, why in [
        ("a media subject with no --medium is refused",
         ["bind", "media/NoMedium", "--create"], "needs --medium"),
        ("a media subject with an invalid medium is refused",
         ["bind", "media/Novel", "--create", "--medium", "novel"], "needs a medium"),
        ("a medium is matched exactly (case matters)",
         ["bind", "media/Case", "--create", "--medium", "Manga"], "needs a medium"),
        ("a course may not take a medium",
         ["bind", "courses/WithMedium", "--create", "--medium", "manga"],
         "belongs to a media subject"),
        ("binding an unknown media subject without --create is refused",
         ["bind", "media/Nowhere"], "no subject"),
    ]:
        code, out = board(args, session=manga_sess)
        check(label, code != 0 and why in out, out)
    check("and none of those refusals made a directory or a commit",
          not any(os.path.exists(os.path.join(base, p, n)) for p, n in (
              ("media", "NoMedium"), ("media", "Novel"), ("media", "Case"),
              ("courses", "WithMedium")))
          and int(git("rev-list", "--count", "HEAD")[1]) == before)

    code, out = board(["bind", "media/Story-Manga", "--create", "--medium", "manga"],
                      session=manga_sess)
    manga_root = at(manga_sid, "media/Story-Manga")
    check("board bind media/Story-Manga --create --medium manga makes and binds it",
          code == 0 and "made media/Story-Manga" in out
          and ("bound %s to media/Story-Manga" % manga_sid) in out, out)
    check("its tutorboard.json holds {name, medium}, with TUTOR.md beside it",
          json.load(open(os.path.join(manga_root, "tutorboard.json")))
          == {"name": "Story-Manga", "medium": "manga"}
          and os.path.isfile(os.path.join(manga_root, "TUTOR.md")))
    check("the creation is one commit on the session's branch, not on main",
          int(git("rev-list", "--count", "HEAD")[1]) == before
          and sorted(git("show", "--name-only", "--format=",
                         "session/%s" % manga_sid)[1].split())
          == ["media/Story-Manga/TUTOR.md", "media/Story-Manga/tutorboard.json"]
          and not os.path.exists(os.path.join(base, "media", "Story-Manga")))
    check("session.json says media/Story-Manga and the inbox got a non-waking bind line",
          sessions.get(manga_sid, base)["subject"] == "media/Story-Manga")
    bind_lines = [json.loads(l) for l in read(os.path.join(
        manga_sess, "inbox", "messages.jsonl")).splitlines() if l.strip()]
    check("the bind line is non-waking, as a course's is",
          any(x.get("signal") == "bind" and x.get("wake") is False
              and "media/Story-Manga" in x.get("text", "") for x in bind_lines))
    check("the subject is discovered as media with its medium",
          (subjects.find(manga_root, base) or {}).get("kind") == "media"
          and (subjects.find(manga_root, base) or {}).get("medium") == "manga")

    # A subject made with no session stands alone.
    code, out = board(["bind", "media/Standalone", "--create", "--medium", "film"])
    check("board bind media/Standalone --create --medium film makes it with no session",
          code == 0 and "made media/Standalone" in out
          and "no session to bind" in out
          and os.path.isdir(os.path.join(base, "media", "Standalone")))
    subjects.delete("media/Standalone", "Standalone", base=base, now=1.7e9)
    shutil.rmtree(os.path.join(trash, "2023-11-14"), ignore_errors=True)

    # ---- TUTOR.md / memory like a course's --------------------------------
    code, out = board(["memo", "Now"], session=manga_sess,
                      stdin="Reading the manga; the owner is on ch 2.\n")
    check("board memo writes a media subject's TUTOR.md like a course's",
          code == 0 and "Reading the manga; the owner is on ch 2."
          in read(os.path.join(manga_root, "TUTOR.md")), out)
    # The owner's RULES.md is the owner's file: written in the main checkout
    # and committed there, which End's clean merge brings into the branch.
    write(os.path.join(base, "media", "Story-Manga", "RULES.md"),
          "# Rules\n\n- Never mention the anime in this manga sitting.\n")
    git("add", "media/Story-Manga/RULES.md")
    git("-c", "commit.gpgsign=false", "commit", "-q", "-m",
        "media/Story-Manga: owner rules")

    # -----------------------------------------------------------------------
    # progress: append-only, current is the last
    # -----------------------------------------------------------------------
    code, out = board(["progress", "media/Story-Manga", "ch 1"], session=manga_sess)
    check("board progress records ch 1", code == 0 and "recorded ch 1" in out, out)
    code, out = board(["progress", "Story-Manga", "ch 2"], session=manga_sess)
    check("board progress appends ch 2 by slug, and the last is current",
          code == 0 and "recorded ch 2" in out and "(current: ch 2)" in out, out)
    check("progress.json holds both positions in order",
          progress_doc(manga_root) == {"positions": ["ch 1", "ch 2"]}
          and media.read_progress(manga_root) == ["ch 1", "ch 2"]
          and media.current_position(manga_root) == "ch 2")

    for label, args, why, code_want in [
        ("progress refuses an edit or drop flag (--drop)",
         ["progress", "Story-Manga", "ch 3", "--drop"], "append-only", 2),
        ("progress refuses an edit flag (--edit)",
         ["progress", "Story-Manga", "ch 3", "--edit"], "append-only", 2),
        ("progress refuses a bare new position with no subject",
         ["progress", "Story-Manga"], "usage: board progress", 2),
        ("progress refuses an empty position",
         ["progress", "Story-Manga", ""], "cannot be empty", 1),
        ("progress refuses a multi-line position",
         ["progress", "Story-Manga", "ch 3\nch 4"], "one line", 1),
    ]:
        code, out = board(args, session=manga_sess)
        check(label, code == code_want and why in out, out)
    check("none of the refusals changed progress",
          progress_doc(manga_root) == {"positions": ["ch 1", "ch 2"]})
    try:
        media.append_position(manga_root, "  ")
        err = ""
    except ValueError as exc:
        err = str(exc)
    check("media.append_position refuses an empty string directly",
          "cannot be empty" in err
          and progress_doc(manga_root) == {"positions": ["ch 1", "ch 2"]})

    for label, args, why in [
        ("progress refuses a course",
         ["progress", "courses/Topology", "ch 1"], "not a media subject"),
        ("progress refuses a project",
         ["progress", "projects/App", "ch 1"], "not a media subject"),
        ("progress refuses an unknown subject",
         ["progress", "media/NoSuch", "ch 1"], "no subject"),
    ]:
        code, out = board(args, session=manga_sess)
        check(label, code != 0 and why in out, out)
    check("a refused progress wrote nothing into a course or project",
          not os.path.exists(os.path.join(base, "courses", "Topology", "progress.json"))
          and not os.path.exists(os.path.join(base, "projects", "App", "progress.json")))

    # -----------------------------------------------------------------------
    # the brief: method selection, live working tree, guide path and command
    # -----------------------------------------------------------------------
    code, out = board(["brief"], session=manga_sess)
    check("board brief runs for a media sitting", code == 0, out)
    check("the media brief names kind media, its medium, the ordered positions "
          "and the current one",
          "kind: media" in out and "medium: manga" in out
          and "positions: ch 1 -> ch 2" in out and "current: ch 2" in out, out)
    check("the media brief names the guide path, the read command and the "
          "companion method",
          "guide: media/Story-Manga/guide.json" in out
          and "read live from the working tree" in out
          and "board guide list media/Story-Manga" in out
          and "method: board/COMPANION.md" in out
          and "The method in full is board/COMPANION.md" in out, out)
    check("the media brief names the map path, book count and read command",
          "map: media/Story-Manga/map.json" in out
          and "0 books" in out
          and "board map list media/Story-Manga" in out, out)
    check("the media brief never carries TEACHING.md or a write-up requirement",
          "board/TEACHING.md" not in out and "writeup:" not in out
          and "board writeup" not in out, out)
    # TUTOR.md is the session's own (on its branch worktree); the owner's
    # RULES.md is the owner's file in the main checkout, read from there
    # and carried verbatim.
    check("the media brief carries the subject's TUTOR.md and RULES.md",
          "Reading the manga; the owner is on ch 2." in out
          and "Never mention the anime in this manga sitting." in out, out)
    check("the media brief reads progress live from the working tree, not HEAD",
          git("show", "HEAD:media/Story-Manga/progress.json")[0] != 0
          and os.path.isfile(os.path.join(manga_root, "progress.json"))
          and "positions: ch 1 -> ch 2" in out, out)
    check("the media brief stays inside the character budget (%d <= %d)"
          % (len(out), brief.BUDGET), len(out) <= brief.BUDGET)

    code, course_brief = board(["brief"], session=course_sess)
    code2, project_brief = board(["brief"], session=project_sess)
    check("courses and projects keep TEACHING.md as their method, never COMPANION.md",
          code == 0 and code2 == 0
          and "board/TEACHING.md" in course_brief
          and "board/COMPANION.md" not in course_brief
          and "board/TEACHING.md" in project_brief
          and "board/COMPANION.md" not in project_brief
          and "kind: media" not in course_brief and "kind: media" not in project_brief,
          (course_brief[-500:], project_brief[-500:]))
    media_repo = sessions.repo(manga_sid, base)
    course_repo = sessions.repo(course_sid, base)
    project_repo = sessions.repo(project_sid, base)
    check("sense selects the companion by subject kind",
          sense.is_media(media_repo) is True and sense.is_media(course_repo) is False
          and sense.is_media(project_repo) is False
          and sense.is_project(media_repo) is False
          and sense.is_project(project_repo) is True)
    mode.set_mode(media_repo, "do", "test")
    mode.set_mode(media_repo, "teach", "test")
    media_mode_lines = [json.loads(x) for x in read(
        os.path.join(manga_sess, "inbox", "messages.jsonl")).splitlines() if x.strip()]
    media_teach_line = media_mode_lines[-1].get("text", "")
    check("a media session's teach mode notice names COMPANION.md and no write-up",
          "board/COMPANION.md" in media_teach_line
          and "TEACHING.md" not in media_teach_line
          and "no write-up" in media_teach_line, media_teach_line)
    companion = read(os.path.join(ROOT, "COMPANION.md"))
    teaching = read(os.path.join(ROOT, "TEACHING.md"))
    check("COMPANION.md states the spoiler boundary and refusal shape",
          "spoiler boundary is the current position" in companion.lower()
          and "not revealed yet" in companion and "RAFO" in companion)
    check("COMPANION.md allows web search only inside the boundary and bans cross-medium knowledge",
          "Search the web only inside the boundary" in companion
          and "never imports a spoiler" in companion
          and "another medium of the story" in companion)
    check("COMPANION.md covers the guide, progress, advances, uncertainty and no write-up",
          "board guide" in companion and "board progress" in companion
          and "advance" in companion.lower() and "unsure of a fact" in companion.lower()
          and "correction" in companion.lower() and "No write-up, no LaTeX, no PDF" in companion)
    check("TEACHING.md points media sessions at COMPANION.md",
          "[COMPANION.md](COMPANION.md)" in teaching)

    # -----------------------------------------------------------------------
    # the guide store: every refusal, then valid add/update/list
    # -----------------------------------------------------------------------
    empty_sid = sessions.new("Empty guide", base=base)["id"]
    empty_sess = sessions.path(empty_sid, base)
    code, out = board(["bind", "media/Empty-Guide", "--create", "--medium", "game"],
                      session=empty_sess)
    empty_root = at(empty_sid, "media/Empty-Guide")
    check("a second media subject is made for the empty-guide case",
          code == 0 and os.path.isdir(empty_root), out)
    code, out = board(["guide", "add", "media/Empty-Guide", "Cast", "x",
                       "--title", "X"], session=empty_sess)
    check("a guide add with no position recorded is refused",
          code != 0 and "no position is recorded yet" in out
          and not os.path.exists(os.path.join(empty_root, "guide.json")), out)

    # No guide file yet: refused adds must not create one.
    for label, args, why in [
        ("an unknown section is refused",
         ["guide", "add", "media/Story-Manga", "Foes", "smith", "--title", "Smith"],
         "not one of"),
        ("a bad id (uppercase) is refused",
         ["guide", "add", "media/Story-Manga", "Cast", "Bad_ID", "--title", "Bad",
          "--revealed", "ch 1"], "must match"),
        ("a bad id (leading dash) is refused",
         ["guide", "add", "media/Story-Manga", "Cast", "-bad", "--title", "Bad",
          "--revealed", "ch 1"], "must match"),
        ("an empty title is refused",
         ["guide", "add", "media/Story-Manga", "Cast", "empty", "--title", "   ",
          "--revealed", "ch 1"], "cannot be empty"),
        ("revealed_at after the current position is refused",
         ["guide", "add", "media/Story-Manga", "Terms", "late", "--title", "Late",
          "--revealed", "ch 3"], "not a recorded position"),
        ("revealed_at not recorded is refused, naming the recorded positions",
         ["guide", "add", "media/Story-Manga", "Terms", "prologue", "--title", "Prologue",
          "--revealed", "prologue"], "ch 1 -> ch 2"),
        ("an unresolved link is refused",
         ["guide", "add", "media/Story-Manga", "Terms", "smoke", "--title", "Smoke",
          "--revealed", "ch 1", "--links", "ghost"], "names no entry"),
        ("a self-link is refused",
         ["guide", "add", "media/Story-Manga", "Cast", "selfy", "--title", "Selfy",
          "--revealed", "ch 1", "--links", "selfy"], "link to itself"),
        ("a guide add for a course is refused",
         ["guide", "add", "courses/Topology", "Cast", "x", "--title", "X"],
         "not a media subject"),
        ("a guide add for an unknown subject is refused",
         ["guide", "add", "media/NoSuch", "Cast", "x", "--title", "X"], "no subject"),
        ("a guide add with an unknown flag is refused",
         ["guide", "add", "media/Story-Manga", "Cast", "x", "--title", "X",
          "--bogus", "y"], "unknown option"),
        ("a guide add with no --title is refused",
         ["guide", "add", "media/Story-Manga", "Cast", "x", "--revealed", "ch 1"],
         "--title is required"),
    ]:
        code, out = board(args, session=manga_sess)
        check(label, code != 0 and why in out
              and guide_doc(manga_root) is None, out)

    code, out = board(["guide", "add", "media/Story-Manga", "Terms", "too-late",
                       "--title", "Too late", "--revealed", "ch 3"],
                      session=manga_sess)
    check("an unrecorded later revealing position is refused as after current, "
          "naming the current position",
          code != 0 and "after the current position 'ch 2'" in out
          and "not a recorded position" in out and guide_doc(manga_root) is None, out)

    # Valid adds: one revealed at an earlier position, one at the current one
    # (omitted --revealed means current).
    code, out = board(["guide", "add", "media/Story-Manga", "Cast", "caiman",
                       "--title", "Caiman", "--aliases", "Lizard head,Caïman",
                       "--body", "A lizard-headed man.", "--revealed", "ch 1"],
                      session=manga_sess)
    check("a valid add at an earlier position lands with aliases and body",
          code == 0 and "added caiman under Cast (revealed at ch 1)" in out, out)
    code, out = board(["guide", "add", "Story-Manga", "Places and factions", "hole",
                       "--title", "The Hole", "--aliases", "Hole",
                       "--body", "The city of the sorcerers.",
                       "--links", "caiman"], session=manga_sess)
    check("a valid add omitting --revealed lands at the current position with a link",
          code == 0 and "added hole under Places and factions (revealed at ch 2)" in out, out)
    code, out = board(["guide", "add", "media/Story-Manga", "Terms", "smoke",
                       "--title", "Smoke", "--aliases", "Black smoke",
                       "--body", "What a sorcerer expels.", "--revealed", "ch 1"],
                      session=manga_sess)
    check("a second earlier-position entry lands too",
          code == 0 and "added smoke under Terms (revealed at ch 1)" in out, out)
    doc = guide_doc(manga_root)
    cast = doc["sections"]["Cast"]
    check("guide.json holds the six sections in order and the entry's fields",
          list(doc["sections"].keys()) == list(media.SECTIONS)
          and len(cast) == 1 and cast[0] == {
              "id": "caiman", "title": "Caiman",
              "aliases": ["Lizard head", "Caïman"],
              "body": "A lizard-headed man.", "revealed_at": "ch 1",
              "links": []}, doc)
    check("the current-position entry records ch 2 and its link",
          doc["sections"]["Places and factions"][0]["revealed_at"] == "ch 2"
          and doc["sections"]["Places and factions"][0]["links"] == ["caiman"])
    check("only entries up to the current position exist on disk",
          all(e["revealed_at"] in ("ch 1", "ch 2")
              for s in media.SECTIONS for e in doc["sections"][s]))

    # Duplicate id across the whole guide.
    code, out = board(["guide", "add", "media/Story-Manga", "Terms", "caiman",
                       "--title", "Again", "--revealed", "ch 2"], session=manga_sess)
    check("a duplicate id across sections is refused",
          code != 0 and "already exists" in out
          and guide_doc(manga_root) == doc, out)

    # update: valid changes, then every refusal.
    code, out = board(["guide", "update", "media/Story-Manga", "Cast", "caiman",
                       "--aliases", "Lizard,Head", "--body", "Lives in the Hole.",
                       "--links", "smoke"], session=manga_sess)
    got = [e for e in media.list_guide(manga_root) if e["id"] == "caiman"][0]
    check("a valid update changes only the fields passed, keeping title and position",
          code == 0 and got["title"] == "Caiman"
          and got["aliases"] == ["Lizard", "Head"]
          and got["body"] == "Lives in the Hole."
          and got["revealed_at"] == "ch 1" and got["links"] == ["smoke"], (out, got))
    before_doc = guide_doc(manga_root)
    for label, args, why, code_want in [
        ("update of an unknown entry is refused",
         ["guide", "update", "media/Story-Manga", "Cast", "nobody", "--title", "Nope"],
         "no entry", 1),
        ("update under the wrong section is refused, naming the real one",
         ["guide", "update", "media/Story-Manga", "Terms", "caiman", "--title", "X"],
         "is in section 'Cast'", 1),
        ("update under an unknown section is refused",
         ["guide", "update", "media/Story-Manga", "Foes", "caiman", "--title", "X"],
         "not one of", 1),
        ("update with no field flags is refused",
         ["guide", "update", "media/Story-Manga", "Cast", "caiman"], "name a field", 2),
        ("update with an empty title is refused",
         ["guide", "update", "media/Story-Manga", "Cast", "caiman", "--title", "  "],
         "cannot be empty", 1),
        ("update with an unresolved link is refused",
         ["guide", "update", "media/Story-Manga", "Cast", "caiman", "--links", "ghost"],
         "names no entry", 1),
        ("update with a self-link is refused",
         ["guide", "update", "media/Story-Manga", "Cast", "caiman", "--links", "caiman"],
         "link to itself", 1),
        ("update with a revealing position after current is refused",
         ["guide", "update", "media/Story-Manga", "Cast", "caiman",
          "--revealed", "ch 3"], "not a recorded position", 1),
        ("update with an unrecorded revealing position is refused",
         ["guide", "update", "media/Story-Manga", "Cast", "caiman",
          "--revealed", "epilogue"], "not a recorded position", 1),
        ("update with a bad id is refused",
         ["guide", "update", "media/Story-Manga", "Cast", "Bad_ID", "--title", "X"],
         "must match", 1),
        ("update with an unknown flag is refused",
         ["guide", "update", "media/Story-Manga", "Cast", "caiman", "--bogus", "x"],
         "unknown option", 2),
        ("update of a course is refused",
         ["guide", "update", "courses/Topology", "Cast", "caiman", "--title", "X"],
         "not a media subject", 1),
    ]:
        code, out = board(args, session=manga_sess)
        check(label, code == code_want and why in out
              and guide_doc(manga_root) == before_doc, out)

    # list: only up to current, and the --json form matches read_guide.
    code, out = board(["guide", "list", "media/Story-Manga"], session=manga_sess)
    check("board guide list prints each entry's section, position, aliases, "
          "links and body",
          code == 0
          and "[Cast] caiman — Caiman" in out
          and "revealed at: ch 1" in out
          and "aliases: Lizard, Head" in out
          and "links: smoke" in out
          and "Lives in the Hole." in out
          and "[Places and factions] hole — The Hole" in out
          and "[Terms] smoke — Smoke" in out, out)
    code, out = board(["guide", "list", "media/Story-Manga", "--json"],
                      session=manga_sess)
    check("board guide list --json prints the guide store",
          code == 0 and json.loads(out) == media.read_guide(manga_root), out)

    # Filtering: an entry on disk ahead of current exists but is never listed.
    filt_sid = sessions.new("Filtering", base=base)["id"]
    filt_sess = sessions.path(filt_sid, base)
    code, out = board(["bind", "media/Filter-Story", "--create", "--medium", "show"],
                      session=filt_sess)
    filt_root = at(filt_sid, "media/Filter-Story")
    board(["progress", "media/Filter-Story", "s1e1"], session=filt_sess)
    board(["progress", "media/Filter-Story", "s1e2"], session=filt_sess)
    board(["progress", "media/Filter-Story", "s1e3"], session=filt_sess)
    code, out = board(["guide", "add", "media/Filter-Story", "Cast", "past",
                       "--title", "Past", "--revealed", "s1e1"], session=filt_sess)
    code2, out2 = board(["guide", "add", "media/Filter-Story", "Timeline", "future",
                         "--title", "Future", "--revealed", "s1e3"], session=filt_sess)
    check("entries at an earlier and the current position land",
          code == 0 and code2 == 0, (out, out2))
    # Move current back to s1e2 on disk: the s1e3 entry is now ahead of current.
    put_json(os.path.join(filt_root, "progress.json"),
             {"positions": ["s1e1", "s1e2"]})
    code, out = board(["guide", "list", "media/Filter-Story"], session=filt_sess)
    check("list shows only entries up to current, hiding an ahead-of-current entry",
          code == 0 and "[Cast] past — Past" in out and "future" not in out
          and "Future" not in out, out)
    check("read_guide and list_guide filter the same ahead entry too",
          [e["id"] for e in media.list_guide(filt_root)] == ["past"]
          and media.read_guide(filt_root)["sections"]["Timeline"] == [])

    # -----------------------------------------------------------------------
    # the Story map: multi-book fixture via CLI, views, boundaries, refusals
    # -----------------------------------------------------------------------
    map_sid = sessions.new("Map reading", base=base)["id"]
    map_sess = sessions.path(map_sid, base)
    code, out = board(["bind", "media/Map-Story", "--create", "--medium", "book"],
                      session=map_sess)
    map_root = at(map_sid, "media/Map-Story")
    check("a media subject is made for the Story map",
          code == 0 and os.path.isdir(map_root), out)
    for pos in ("b1c1", "b1c1-mid", "b1c2", "b1-end", "b2c1", "b2c1-mid"):
        code, out = board(["progress", "media/Map-Story", pos], session=map_sess)
        check("progress %s is recorded for the map fixture" % pos,
              code == 0 and "recorded %s" % pos in out, out)

    for label, args in [
        ("a first reached book is added",
         ["map", "add-book", "media/Map-Story", "book1", "--title", "Book One",
          "--revealed", "b1c1"]),
        ("its first chapter is added",
         ["map", "add-chapter", "media/Map-Story", "b1ch1", "--book", "book1",
          "--title", "First Chapter", "--revealed", "b1c1"]),
        ("a second chapter at a later recorded point is added",
         ["map", "add-chapter", "media/Map-Story", "b1ch2", "--book", "book1",
          "--title", "Second Chapter", "--revealed", "b1c2"]),
        ("a second reached book is added",
         ["map", "add-book", "media/Map-Story", "book2", "--title", "Book Two",
          "--revealed", "b2c1"]),
        ("its chapter is added",
         ["map", "add-chapter", "media/Map-Story", "b2ch1", "--book", "book2",
          "--title", "Two First", "--revealed", "b2c1"]),
        ("a future placeholder book is added",
         ["map", "add-book", "media/Map-Story", "book3", "--title", "Book Three",
          "--future"]),
        ("a bullet at the chapter start is added",
         ["map", "add-bullet", "media/Map-Story", "b1ch1",
          "--text", "Hero arrives.", "--revealed", "b1c1"]),
        ("a bullet partway into the chapter is added",
         ["map", "add-bullet", "media/Map-Story", "b1ch1",
          "--text", "Ally appears.", "--revealed", "b1c1-mid"]),
        ("a bullet in the second chapter is added",
         ["map", "add-bullet", "media/Map-Story", "b1ch2",
          "--text", "Twist happens.", "--revealed", "b1c2"]),
        ("a later bullet in the second chapter is added",
         ["map", "add-bullet", "media/Map-Story", "b1ch2",
          "--text", "Book one ends.", "--revealed", "b1-end"]),
        ("a bullet in the current book's chapter is added",
         ["map", "add-bullet", "media/Map-Story", "b2ch1",
          "--text", "Book two starts.", "--revealed", "b2c1"]),
        ("a partway bullet in the current chapter is added",
         ["map", "add-bullet", "media/Map-Story", "b2ch1",
          "--text", "Partway event.", "--revealed", "b2c1-mid"]),
        ("a character at the first chapter start is added",
         ["map", "add-character", "media/Map-Story", "hero", "--name", "Hero",
          "--chapter", "b1ch1", "--aliases", "H,The Hero,H",
          "--revealed", "b1c1"]),
        ("a second character partway in is added",
         ["map", "add-character", "media/Map-Story", "ally", "--name", "Ally",
          "--chapter", "b1ch1", "--aliases", "A", "--revealed", "b1c1-mid"]),
        ("a later character in the second chapter is added",
         ["map", "add-character", "media/Map-Story", "villain",
          "--name", "Villain", "--chapter", "b1ch2", "--revealed", "b1c2"]),
        ("a character in the current book is added",
         ["map", "add-character", "media/Map-Story", "sidekick",
          "--name", "Sidekick", "--chapter", "b2ch1",
          "--revealed", "b2c1-mid"]),
        ("a first connection version is added",
         ["map", "add-connection", "media/Map-Story", "link-a",
          "--between", "hero,ally", "--explanation", "Met at start.",
          "--chapter", "b1ch1", "--revealed", "b1c1-mid"]),
        ("a second connection version for the same pair is added",
         ["map", "add-connection", "media/Map-Story", "link-b",
          "--between", "hero,ally", "--explanation", "Became friends.",
          "--chapter", "b1ch1", "--revealed", "b1c1-mid"]),
        ("a later-only pair connection is added",
         ["map", "add-connection", "media/Map-Story", "link-v",
          "--between", "hero,villain", "--explanation", "Rivals.",
          "--chapter", "b1ch2", "--revealed", "b1c2"]),
        ("a third version anchored in the later chapter is added",
         ["map", "add-connection", "media/Map-Story", "link-c",
          "--between", "hero,ally", "--explanation", "Fell out later.",
          "--chapter", "b1ch2", "--revealed", "b1c2"]),
    ]:
        code, out = board(args, session=map_sess)
        check(label, code == 0, out)

    code, out = board(["map", "list", "media/Map-Story", "--json"],
                      session=map_sess)
    doc = media.read_map(map_root)
    raw_doc = map_doc(map_root)
    check("board map list --json prints the map store",
          code == 0 and json.loads(out) == doc, out)
    check("map.json holds books, chapters, characters and connections with "
          "normalized entries",
          set(raw_doc.keys()) == {"books", "chapters", "characters",
                                  "connections"}
          and [b["id"] for b in raw_doc["books"]]
          == ["book1", "book2", "book3"]
          and raw_doc["books"][2] == {"id": "book3", "title": "Book Three",
                                      "revealed_at": None}
          and [c["id"] for c in raw_doc["chapters"]]
          == ["b1ch1", "b1ch2", "b2ch1"]
          and raw_doc["characters"][0]["aliases"] == ["H", "The Hero"]
          and [c["id"] for c in raw_doc["connections"]]
          == ["link-a", "link-b", "link-v", "link-c"], raw_doc)

    code, out = board(["map", "list", "Map-Story"], session=map_sess)
    check("board map list names books with state and chapter count, then "
          "character and connection counts",
          code == 0 and "book1 — Book One (finished, 2 chapters)" in out
          and "book2 — Book Two (current, 1 chapter)" in out
          and "book3 — Book Three (future, 0 chapters)" in out
          and "characters: 4, connections: 4" in out
          and "revealed at b1c1" in out, out)
    check("board map list prints chapter titles, summary bullets, character "
          "names and aliases, and connection explanations",
          "First Chapter" in out and "Second Chapter" in out
          and "Hero arrives." in out and "Ally appears." in out
          and "Book two starts." in out and "Partway event." in out
          and "Hero" in out and "aliases: H, The Hero" in out
          and "Became friends." in out and "Fell out later." in out
          and "Rivals." in out and "hero (Hero)" in out, out)

    view = media.map_view(map_root)
    states = {b["id"]: b["state"] for b in view["books"]}
    check("map_view states book1 finished, book2 current, book3 future",
          states == {"book1": "finished", "book2": "current",
                     "book3": "future"}, states)
    future = view["books"][2]
    check("a future book has no chapters and no inner detail",
          future["chapters"] == [] and future["revealed_at"] is None
          and set(future.keys()) == {"id", "title", "state", "revealed_at",
                                     "chapters"}, future)
    b1ch1_view = view["books"][0]["chapters"][0]
    check("the early chapter graph excludes the later character and later-only "
          "connection, and picks the newest version as of that chapter",
          [c["id"] for c in b1ch1_view["graph"]["characters"]]
          == ["hero", "ally"]
          and len(b1ch1_view["graph"]["connections"]) == 1
          and b1ch1_view["graph"]["connections"][0]["id"] == "link-b"
          and b1ch1_view["graph"]["connections"][0]["explanation"]
          == "Became friends."
          and "link-c" not in json.dumps(b1ch1_view)
          and "villain" not in json.dumps(b1ch1_view), b1ch1_view)
    b1ch2_view = view["books"][0]["chapters"][1]
    pairs = {tuple(c["between"]): c
             for c in b1ch2_view["graph"]["connections"]}
    check("the later chapter graph shows the newer explanation and the later "
          "connection",
          [c["id"] for c in b1ch2_view["graph"]["characters"]]
          == ["hero", "ally", "villain"]
          and len(b1ch2_view["graph"]["connections"]) == 2
          and pairs[("hero", "ally")]["id"] == "link-c"
          and pairs[("hero", "ally")]["explanation"] == "Fell out later."
          and pairs[("hero", "villain")]["explanation"] == "Rivals.",
          b1ch2_view)

    ch1 = media.chapter_view(map_root, "b1ch1")
    check("chapter_view returns book, chapter, as-of graph, summary and "
          "boundary",
          ch1["book"] == {"id": "book1", "title": "Book One"}
          and ch1["chapter"] == {"id": "b1ch1", "title": "First Chapter",
                                 "revealed_at": "b1c1"}
          and [s["text"] for s in ch1["summary"]]
          == ["Hero arrives.", "Ally appears."]
          and ch1["graph"] == b1ch1_view["graph"]
          and ch1["boundary"] == {"index": 1, "point": "b1c1-mid"}, ch1)
    ch2 = media.chapter_view(map_root, "b1ch2")
    check("chapter_view boundary is the next reached book's start minus one",
          ch2["boundary"] == {"index": 3, "point": "b1-end"}, ch2)
    b2ch1_view = media.chapter_view(map_root, "b2ch1")
    check("chapter_view boundary at the current position is the last recorded "
          "point",
          b2ch1_view["boundary"] == {"index": 5, "point": "b2c1-mid"}
          and [s["text"] for s in b2ch1_view["summary"]]
          == ["Book two starts.", "Partway event."], b2ch1_view)
    check("chapter_upper_bound matches the chapter boundaries",
          media.chapter_upper_bound(map_root, "b1ch1") == 1
          and media.chapter_upper_bound(map_root, "b1ch2") == 3
          and media.chapter_upper_bound(map_root, "b2ch1") == 5)
    for cid in ("nope", "Bad_ID"):
        try:
            media.chapter_view(map_root, cid)
            refused = ""
        except media.Refused as exc:
            refused = str(exc)
        check("chapter_view refuses unknown chapter %r" % cid,
              "no chapter" in refused or "must match" in refused, refused)

    # Partway through a chapter: truncate progress by hand to just before the
    # last recorded point; the later bullet and character disappear from
    # reads, and a writer refuses that now-unrecorded point.
    prog_path = os.path.join(map_root, "progress.json")
    full_progress_text = read(prog_path)
    put_json(prog_path, {"positions": ["b1c1", "b1c1-mid", "b1c2", "b1-end",
                                       "b2c1"]})
    part = media.chapter_view(map_root, "b2ch1")
    part_map = media.read_map(map_root)
    check("partway through a chapter, only bullets and entries up to the "
          "recorded point show",
          [s["text"] for s in part["summary"]] == ["Book two starts."]
          and [c["id"] for c in part_map["characters"]]
          == ["hero", "ally", "villain"]
          and len(part_map["chapters"][2]["summary"]) == 1, (part, part_map))
    code, out = board(["map", "add-bullet", "media/Map-Story", "b2ch1",
                       "--text", "Ahead.", "--revealed", "b2c1-mid"],
                      session=map_sess)
    check("a point no longer recorded (ahead of a truncated boundary) is "
          "refused", code == 1 and "not a recorded position" in out, out)
    write(prog_path, full_progress_text)

    # Every refusal, each leaving the map untouched.
    code, out = board(["map", "add-book", "media/Map-Story", "book4",
                       "--title", "Book Four", "--future"], session=map_sess)
    check("a second future placeholder is added", code == 0, out)
    before_map = map_doc(map_root)
    for label, args, why, code_want in [
        ("a bad book id is refused",
         ["map", "add-book", "media/Map-Story", "Bad_ID", "--title", "Bad"],
         "must match", 1),
        ("a duplicate book id is refused",
         ["map", "add-book", "media/Map-Story", "book1", "--title", "Again",
          "--revealed", "b1c1"], "already exists", 1),
        ("an empty book title is refused",
         ["map", "add-book", "media/Map-Story", "bookx", "--title", "   ",
          "--revealed", "b1c1"], "cannot be empty", 1),
        ("a book at an unrecorded point is refused",
         ["map", "add-book", "media/Map-Story", "bookx", "--title", "X",
          "--revealed", "way-ahead"], "not a recorded position", 1),
        ("a reached book after an earlier future book is refused",
         ["map", "add-book", "media/Map-Story", "bookx", "--title", "X",
          "--revealed", "b1c1"], "future placeholder", 1),
        ("a future book with a revealed point is refused",
         ["map", "add-book", "media/Map-Story", "booky", "--title", "Y",
          "--revealed", "b1c1", "--future"], "future book takes no revealed_at",
         1),
        ("update-book of an unknown book is refused",
         ["map", "update-book", "media/Map-Story", "nope", "--title", "X"],
         "no book", 1),
        ("update-book with an empty title is refused",
         ["map", "update-book", "media/Map-Story", "book1", "--title", "  "],
         "cannot be empty", 1),
        ("update-book moving revealed earlier is refused",
         ["map", "update-book", "media/Map-Story", "book2",
          "--revealed", "b1c1"], "earlier than the book", 1),
        ("update-book at an unrecorded point is refused",
         ["map", "update-book", "media/Map-Story", "book2",
          "--revealed", "way-ahead"], "not a recorded position", 1),
        ("update-book past a later reached book's point is refused",
         ["map", "update-book", "media/Map-Story", "book1",
          "--revealed", "b2c1-mid"], "later book", 1),
        ("update-book past its own chapter is refused",
         ["map", "update-book", "media/Map-Story", "book1",
          "--revealed", "b1c1-mid"], "after chapter", 1),
        ("update-book marking reached with an earlier future book is refused",
         ["map", "update-book", "media/Map-Story", "book4",
          "--revealed", "b2c1"], "still future", 1),
        ("add-chapter to an unknown book is refused",
         ["map", "add-chapter", "media/Map-Story", "chx", "--book", "nope",
          "--title", "X", "--revealed", "b1c1"], "no book", 1),
        ("add-chapter to a future book is refused",
         ["map", "add-chapter", "media/Map-Story", "chx", "--book", "book3",
          "--title", "X", "--revealed", "b1c1"], "future placeholder", 1),
        ("a duplicate chapter id is refused",
         ["map", "add-chapter", "media/Map-Story", "b1ch1", "--book", "book1",
          "--title", "Again", "--revealed", "b1c1"], "already exists", 1),
        ("an empty chapter title is refused",
         ["map", "add-chapter", "media/Map-Story", "chx", "--book", "book1",
          "--title", " ", "--revealed", "b1c1"], "cannot be empty", 1),
        ("a bad chapter id is refused",
         ["map", "add-chapter", "media/Map-Story", "Bad_ID", "--book", "book1",
          "--title", "X", "--revealed", "b1c1"], "must match", 1),
        ("a chapter at an unrecorded point is refused",
         ["map", "add-chapter", "media/Map-Story", "chx", "--book", "book1",
          "--title", "X", "--revealed", "way-ahead"],
         "not a recorded position", 1),
        ("a chapter before its book start is refused",
         ["map", "add-chapter", "media/Map-Story", "chx", "--book", "book2",
          "--title", "X", "--revealed", "b1c1"], "before the book's start", 1),
        ("a chapter before the previous chapter in its book is refused",
         ["map", "add-chapter", "media/Map-Story", "chx", "--book", "book1",
          "--title", "X", "--revealed", "b1c1"],
         "before the previous chapter", 1),
        ("a chapter after the next reached book starts is refused",
         ["map", "add-chapter", "media/Map-Story", "chx", "--book", "book1",
          "--title", "X", "--revealed", "b2c1-mid"],
         "after the next reached book", 1),

        ("update-chapter of an unknown chapter is refused",
         ["map", "update-chapter", "media/Map-Story", "nope",
          "--title", "X"], "no chapter", 1),
        ("update-chapter with an empty title is refused",
         ["map", "update-chapter", "media/Map-Story", "b1ch1",
          "--title", " "], "cannot be empty", 1),
        ("update-chapter moving revealed earlier is refused",
         ["map", "update-chapter", "media/Map-Story", "b1ch2",
          "--revealed", "b1c1"], "earlier than the chapter", 1),
        ("update-chapter after the next chapter is refused",
         ["map", "update-chapter", "media/Map-Story", "b1ch1",
          "--revealed", "b1-end"], "after the next chapter", 1),
        ("update-chapter at the next chapter's point is refused because its "
         "own bullet would fall before the start",
         ["map", "update-chapter", "media/Map-Story", "b1ch1",
          "--revealed", "b1c2"], "after an existing bullet", 1),
        ("update-chapter after its own bullet is refused",
         ["map", "update-chapter", "media/Map-Story", "b1ch1",
          "--revealed", "b1c1-mid"], "after an existing bullet", 1),
        ("update-chapter after the next reached book starts is refused",
         ["map", "update-chapter", "media/Map-Story", "b1ch2",
          "--revealed", "b2c1-mid"], "after the next reached book", 1),
        ("update-chapter at an unrecorded point is refused",
         ["map", "update-chapter", "media/Map-Story", "b1ch1",
          "--revealed", "way-ahead"], "not a recorded position", 1),
        ("add-bullet to an unknown chapter is refused",
         ["map", "add-bullet", "media/Map-Story", "nope", "--text", "X",
          "--revealed", "b1c1"], "no chapter", 1),
        ("add-bullet with empty text is refused",
         ["map", "add-bullet", "media/Map-Story", "b1ch1", "--text", " ",
          "--revealed", "b1c1"], "cannot be empty", 1),
        ("add-bullet at an unrecorded point is refused",
         ["map", "add-bullet", "media/Map-Story", "b1ch1", "--text", "X",
          "--revealed", "way-ahead"], "not a recorded position", 1),
        ("add-bullet before its chapter start is refused",
         ["map", "add-bullet", "media/Map-Story", "b1ch2", "--text", "X",
          "--revealed", "b1c1"], "before the chapter start", 1),
        ("add-bullet before the last bullet is refused",
         ["map", "add-bullet", "media/Map-Story", "b1ch1", "--text", "X",
          "--revealed", "b1c1"], "before the last bullet", 1),
        ("add-bullet beyond the chapter upper bound is refused",
         ["map", "add-bullet", "media/Map-Story", "b1ch1", "--text", "X",
          "--revealed", "b1-end"], "beyond the chapter's upper bound", 1),
        ("add-bullet at the next chapter start is refused",
         ["map", "add-bullet", "media/Map-Story", "b1ch1", "--text", "X",
          "--revealed", "b1c2"], "beyond the chapter's upper bound", 1),
        ("add-character to an unknown chapter is refused",
         ["map", "add-character", "media/Map-Story", "charx", "--name", "X",
          "--chapter", "nope", "--revealed", "b1c1"], "no chapter", 1),
        ("a duplicate character id is refused",
         ["map", "add-character", "media/Map-Story", "hero", "--name", "Again",
          "--chapter", "b1ch1", "--revealed", "b1c1"], "already exists", 1),
        ("a bad character id is refused",
         ["map", "add-character", "media/Map-Story", "Bad_ID", "--name", "X",
          "--chapter", "b1ch1", "--revealed", "b1c1"], "must match", 1),
        ("an empty character name is refused",
         ["map", "add-character", "media/Map-Story", "charx", "--name", " ",
          "--chapter", "b1ch1", "--revealed", "b1c1"], "cannot be empty", 1),
        ("add-character at an unrecorded point is refused",
         ["map", "add-character", "media/Map-Story", "charx", "--name", "X",
          "--chapter", "b1ch1", "--revealed", "way-ahead"],
         "not a recorded position", 1),
        ("add-character before its chapter start is refused",
         ["map", "add-character", "media/Map-Story", "charx", "--name", "X",
          "--chapter", "b1ch2", "--revealed", "b1c1"],
         "before the chapter start", 1),
        ("add-character beyond the chapter upper bound is refused",
         ["map", "add-character", "media/Map-Story", "charx", "--name", "X",
          "--chapter", "b1ch1", "--revealed", "b1-end"],
         "beyond the chapter's upper bound", 1),
        ("add-character at the next chapter start is refused",
         ["map", "add-character", "media/Map-Story", "charx", "--name", "X",
          "--chapter", "b1ch1", "--revealed", "b1c2"],
         "beyond the chapter's upper bound", 1),
        ("update-character of an unknown character is refused",
         ["map", "update-character", "media/Map-Story", "nope",
          "--name", "X"], "no character", 1),
        ("update-character with an empty name is refused",
         ["map", "update-character", "media/Map-Story", "hero",
          "--name", " "], "cannot be empty", 1),
        ("update-character moving revealed earlier is refused",
         ["map", "update-character", "media/Map-Story", "ally",
          "--revealed", "b1c1"], "earlier than the character", 1),
        ("update-character beyond the chapter upper bound is refused",
         ["map", "update-character", "media/Map-Story", "hero",
          "--revealed", "b1-end"], "beyond the chapter's upper bound", 1),
        ("update-character at the next chapter start is refused",
         ["map", "update-character", "media/Map-Story", "hero",
          "--revealed", "b1c2"], "beyond the chapter's upper bound", 1),
        ("update-character at an unrecorded point is refused",
         ["map", "update-character", "media/Map-Story", "hero",
          "--revealed", "way-ahead"], "not a recorded position", 1),
        ("a duplicate connection id is refused",
         ["map", "add-connection", "media/Map-Story", "link-a",
          "--between", "hero,ally", "--explanation", "E",
          "--chapter", "b1ch1", "--revealed", "b1c2"], "already exists", 1),
        ("a bad connection id is refused",
         ["map", "add-connection", "media/Map-Story", "Bad_ID",
          "--between", "hero,ally", "--explanation", "E",
          "--chapter", "b1ch1", "--revealed", "b1c2"], "must match", 1),
        ("a self connection is refused",
         ["map", "add-connection", "media/Map-Story", "link-x",
          "--between", "hero,hero", "--explanation", "E",
          "--chapter", "b1ch1", "--revealed", "b1c2"], "distinct", 1),
        ("a three-way connection is refused",
         ["map", "add-connection", "media/Map-Story", "link-x",
          "--between", "hero,ally,villain", "--explanation", "E",
          "--chapter", "b1ch1", "--revealed", "b1c2"],
         "exactly two", 1),
        ("a one-character connection is refused",
         ["map", "add-connection", "media/Map-Story", "link-x",
          "--between", "hero", "--explanation", "E",
          "--chapter", "b1ch1", "--revealed", "b1c2"],
         "exactly two", 1),
        ("a connection to an unknown character is refused",
         ["map", "add-connection", "media/Map-Story", "link-x",
          "--between", "hero,ghost", "--explanation", "E",
          "--chapter", "b1ch1", "--revealed", "b1c2"], "no character", 1),
        ("a connection to an unknown chapter is refused",
         ["map", "add-connection", "media/Map-Story", "link-x",
          "--between", "hero,ally", "--explanation", "E",
          "--chapter", "nope", "--revealed", "b1c2"], "no chapter", 1),
        ("a connection with an empty explanation is refused",
         ["map", "add-connection", "media/Map-Story", "link-x",
          "--between", "hero,ally", "--explanation", " ",
          "--chapter", "b1ch1", "--revealed", "b1c2"], "cannot be empty", 1),
        ("a connection at an unrecorded point is refused",
         ["map", "add-connection", "media/Map-Story", "link-x",
          "--between", "hero,ally", "--explanation", "E",
          "--chapter", "b1ch1", "--revealed", "way-ahead"],
         "not a recorded position", 1),
        ("a connection before its characters are known is refused",
         ["map", "add-connection", "media/Map-Story", "link-x",
          "--between", "hero,ally", "--explanation", "E",
          "--chapter", "b1ch1", "--revealed", "b1c1"],
         "before its chapter or one of its characters", 1),
        ("a connection beyond the chapter upper bound is refused",
         ["map", "add-connection", "media/Map-Story", "link-x",
          "--between", "hero,ally", "--explanation", "E",
          "--chapter", "b1ch1", "--revealed", "b1-end"],
         "beyond the chapter's upper bound", 1),
        ("a connection at the next chapter start is refused",
         ["map", "add-connection", "media/Map-Story", "link-x",
          "--between", "hero,ally", "--explanation", "E",
          "--chapter", "b1ch1", "--revealed", "b1c2"],
         "beyond the chapter's upper bound", 1),
        ("map list on a course is refused",
         ["map", "list", "courses/Topology"], "not a media subject", 1),
        ("map list on an unknown subject is refused",
         ["map", "list", "media/NoSuch"], "no subject", 1),
    ]:
        code, out = board(args, session=map_sess)
        check(label, code == code_want and why in out
              and map_doc(map_root) == before_map, out)

    # Unknown subcommand and flags, and missing required fields, exit 2.
    for label, args in [
        ("board map with no subcommand is a usage error", ["map"]),
        ("an unknown map subcommand is a usage error",
         ["map", "bogus", "media/Map-Story"]),
        ("map list with no subject is a usage error", ["map", "list"]),
        ("an unknown map flag is a usage error",
         ["map", "list", "media/Map-Story", "--bogus"]),
        ("a switch not allowed on list is a usage error",
         ["map", "list", "media/Map-Story", "--future"]),
        ("add-book without --title is a usage error",
         ["map", "add-book", "media/Map-Story", "x"]),
        ("add-book without an id is a usage error",
         ["map", "add-book", "media/Map-Story", "--title", "T"]),
        ("add-chapter without --book is a usage error",
         ["map", "add-chapter", "media/Map-Story", "x", "--title", "T"]),
        ("update-book with no field flags is a usage error",
         ["map", "update-book", "media/Map-Story", "book1"]),
        ("update-chapter with no field flags is a usage error",
         ["map", "update-chapter", "media/Map-Story", "b1ch1"]),
        ("add-bullet without --text is a usage error",
         ["map", "add-bullet", "media/Map-Story", "b1ch1"]),
        ("add-character without --chapter is a usage error",
         ["map", "add-character", "media/Map-Story", "x", "--name", "N"]),
        ("update-character with no field flags is a usage error",
         ["map", "update-character", "media/Map-Story", "hero"]),
        ("add-connection without --chapter is a usage error",
         ["map", "add-connection", "media/Map-Story", "x",
          "--between", "hero,ally", "--explanation", "E"]),
    ]:
        code, out = board(args, session=map_sess)
        check(label, code == 2 and any(
            x in out.lower() for x in ("usage", "required", "name a field",
                                       "unknown option")), out)

    # Valid updates (after the view assertions above).
    code, out = board(["map", "update-book", "media/Map-Story", "book4",
                       "--title", "Book Four Revised"], session=map_sess)
    check("update-book changes a title without moving its point",
          code == 0 and media.read_map(map_root)["books"][3]["title"]
          == "Book Four Revised"
          and media.read_map(map_root)["books"][3]["revealed_at"] is None, out)
    code, out = board(["map", "update-chapter", "media/Map-Story", "b1ch1",
                       "--title", "First Chapter Revised"], session=map_sess)
    check("update-chapter changes a title without moving its point",
          code == 0 and media.read_map(map_root)["chapters"][0]["title"]
          == "First Chapter Revised"
          and media.read_map(map_root)["chapters"][0]["revealed_at"]
          == "b1c1", out)
    code, out = board(["map", "update-character", "media/Map-Story", "sidekick",
                       "--name", "Sidekick Two", "--aliases", "S,S2"],
                      session=map_sess)
    sk = [c for c in media.read_map(map_root)["characters"]
          if c["id"] == "sidekick"][0]
    check("update-character changes name and aliases",
          code == 0 and sk["name"] == "Sidekick Two"
          and sk["aliases"] == ["S", "S2"], (out, sk))
    code, out = board(["progress", "media/Map-Story", "b3c1"],
                      session=map_sess)
    check("a new point is appended before a later book is marked reached",
          code == 0 and "recorded b3c1" in out, out)
    code, out = board(["map", "update-book", "media/Map-Story", "book3",
                       "--revealed", "b3c1"], session=map_sess)
    check("update-book marks a future book reached",
          code == 0 and media.read_map(map_root)["books"][2]["revealed_at"]
          == "b3c1", out)
    try:
        media.update_book(map_root, "book3", revealed_at=None)
        null_refused = ""
    except media.Refused as exc:
        null_refused = str(exc)
    check("update_book cannot set revealed_at back to null",
          "null" in null_refused, null_refused)

    code, map_brief = board(["brief"], session=map_sess)
    check("the media brief names the map path, its book count and the read "
          "command, within budget",
          code == 0 and "map: media/Map-Story/map.json" in map_brief
          and "4 books" in map_brief
          and "board map list media/Map-Story" in map_brief
          and len(map_brief) <= brief.BUDGET, map_brief[-500:])

    # Defensive read of a hand-edited map.json: filters bad points, refs,
    # duplicate ids, future books before reached ones and malformed entries.
    code, out = board(["bind", "media/Dirty-Map", "--create", "--medium", "book"])
    dirty_root = os.path.join(base, "media", "Dirty-Map")
    check("a media subject is made for the dirty-map read", code == 0, out)
    for pos in ("p1", "p2", "p3"):
        board(["progress", "media/Dirty-Map", pos])
    put_json(os.path.join(dirty_root, "map.json"), {
        "books": [
            {"id": "early-future", "title": "Early Future", "revealed_at": None},
            {"id": "b1", "title": "Book 1", "revealed_at": "p1"},
            {"id": "b2", "title": "Book 2", "revealed_at": "p2"},
            {"id": "dup-id", "title": "Dup Book", "revealed_at": "p2"},
            {"id": "ahead-book", "title": "Ahead", "revealed_at": "p9"},
        ],
        "chapters": [
            {"id": "c1", "book": "b1", "title": "C1", "revealed_at": "p1",
             "summary": [
                 {"text": "kept bullet", "revealed_at": "p1"},
                 {"text": "ahead bullet", "revealed_at": "p9"},
                 {"text": "", "revealed_at": "p1"},
                 "bad bullet",
                 {"text": "unrecorded bullet", "revealed_at": "p7"},
                 {"text": "later recorded bullet", "revealed_at": "p3"},
             ]},
            {"id": "c-future", "book": "early-future", "title": "CF",
             "revealed_at": "p1", "summary": []},
            {"id": "dup-id", "book": "b1", "title": "Dup Chapter",
             "revealed_at": "p1", "summary": []},
            {"id": "c-badbook", "book": "nope", "title": "CB",
             "revealed_at": "p1", "summary": []},
            {"id": "c2", "book": "b2", "title": "C2", "revealed_at": "p2",
             "summary": []},
            {"id": "c3", "book": "ahead-book", "title": "C3",
             "revealed_at": "p1", "summary": []},
        ],
        "characters": [
            {"id": "hero", "name": "Hero", "aliases": ["H", "H", " The Hero "],
             "first_known": "p1", "chapter": "c1"},
            {"id": "hero2", "name": "Hero Two", "aliases": [],
             "first_known": "p2", "chapter": "c2"},
            {"id": "ahead-char", "name": "Ahead", "aliases": [],
             "first_known": "p9", "chapter": "c1"},
            {"id": "late-char", "name": "Late", "aliases": [],
             "first_known": "p3", "chapter": "c1"},
            {"id": "badref-char", "name": "BadRef", "aliases": [],
             "first_known": "p1", "chapter": "c-future"},
            {"id": "hero", "name": "Duplicate Hero", "aliases": [],
             "first_known": "p2", "chapter": "c2"},
            {"id": "badexisting", "name": "", "aliases": [],
             "first_known": "p1", "chapter": "c1"},
        ],
        "connections": [
            {"id": "conn-ok", "between": ["hero", "hero2"],
             "explanation": "Works.", "first_known": "p2", "chapter": "c2"},
            {"id": "conn-self", "between": ["hero", "hero"],
             "explanation": "Self.", "first_known": "p1", "chapter": "c1"},
            {"id": "conn-unknown", "between": ["hero", "ahead-char"],
             "explanation": "Dropped endpoint.", "first_known": "p1",
             "chapter": "c1"},
            {"id": "conn-ahead", "between": ["hero", "hero2"],
             "explanation": "Ahead.", "first_known": "p9", "chapter": "c2"},
            {"id": "conn-late", "between": ["hero", "late-char"],
             "explanation": "Late recorded.", "first_known": "p3",
             "chapter": "c1"},
            {"id": "conn-ok", "between": ["hero", "hero2"],
             "explanation": "Duplicate id.", "first_known": "p2",
             "chapter": "c2"},
            {"id": "hero", "between": ["hero", "hero2"],
             "explanation": "ID collides.", "first_known": "p2",
             "chapter": "c2"},
        ],
    })
    got = media.read_map(dirty_root)
    check("a hand-edited map is filtered defensively without raising",
          [b["id"] for b in got["books"]] == ["b1", "b2", "dup-id"]
          and [c["id"] for c in got["chapters"]] == ["c1", "c2"]
          and got["chapters"][0]["summary"]
          == [{"text": "kept bullet", "revealed_at": "p1"}]
          and [c["id"] for c in got["characters"]] == ["hero", "hero2"]
          and got["characters"][0]["aliases"] == ["H", "The Hero"]
          and [c["id"] for c in got["connections"]] == ["conn-ok"]
          and got["connections"][0]["explanation"] == "Works.", got)
    check("a future book before a reached book is dropped",
          "early-future" not in [b["id"] for b in got["books"]]
          and all(b["revealed_at"] is not None for b in got["books"])
          and got["books"][2]["id"] == "dup-id")
    dirty_view = media.map_view(dirty_root)
    check("map_view filters the same bad data",
          [b["id"] for b in dirty_view["books"]] == ["b1", "b2", "dup-id"]
          and [s["text"] for s in
               dirty_view["books"][0]["chapters"][0]["summary"]]
          == ["kept bullet"]
          and [c["id"] for c in
               dirty_view["books"][0]["chapters"][0]["graph"]["characters"]]
          == ["hero"], dirty_view)
    try:
        media.chapter_view(dirty_root, "c3")
        dropped_refused = ""
    except media.Refused as exc:
        dropped_refused = str(exc)
    check("defensive read drops later-recorded facts from an earlier chapter",
          "late-char" not in [c["id"] for c in got["characters"]]
          and "conn-late" not in [c["id"] for c in got["connections"]]
          and all("later recorded bullet" not in b["text"]
                  for b in got["chapters"][0]["summary"]), got)
    dch1 = media.chapter_view(dirty_root, "c1")
    check("chapter_view scopes summary and graph to the chapter boundary",
          dch1["boundary"] == {"index": 0, "point": "p1"}
          and [s["text"] for s in dch1["summary"]] == ["kept bullet"]
          and [c["id"] for c in dch1["graph"]["characters"]] == ["hero"]
          and dch1["graph"]["connections"] == [], dch1)
    check("chapter_view refuses a chapter dropped with its book",
          "no chapter" in dropped_refused, dropped_refused)
    write(os.path.join(dirty_root, "map.json"), "[]\n")
    try:
        media.read_map(dirty_root)
        top_refused = ""
    except media.Refused as exc:
        top_refused = str(exc)
    check("read_map refuses malformed top-level JSON like read_guide",
          "must be a JSON object" in top_refused, top_refused)
    try:
        media.read_map(os.path.join(base, "courses", "Topology"))
        nonmedia_refused = ""
    except media.Refused as exc:
        nonmedia_refused = str(exc)
    check("read_map refuses a non-media subject",
          "not a media subject" in nonmedia_refused, nonmedia_refused)

    # A hand-edited map whose reached books go backwards in progression must
    # not make the out-of-order later book current or expose its detail.
    code, out = board(["bind", "media/Backward-Map", "--create", "--medium",
                       "book"])
    backward_root = os.path.join(base, "media", "Backward-Map")
    check("a media subject is made for the out-of-order book read", code == 0,
          out)
    for pos in ("p1", "p2"):
        board(["progress", "media/Backward-Map", pos])
    put_json(os.path.join(backward_root, "map.json"), {
        "books": [
            {"id": "b1", "title": "Book 1", "revealed_at": "p1"},
            {"id": "b2", "title": "Book 2", "revealed_at": "p2"},
            {"id": "b3", "title": "Book 3", "revealed_at": "p1"},
        ],
        "chapters": [
            {"id": "c1", "book": "b1", "title": "C1", "revealed_at": "p1",
             "summary": [{"text": "first-book detail", "revealed_at": "p1"}]},
            {"id": "c2", "book": "b2", "title": "C2", "revealed_at": "p2",
             "summary": [{"text": "current-book detail", "revealed_at": "p2"}]},
            {"id": "c3", "book": "b3", "title": "C3", "revealed_at": "p1",
             "summary": [{"text": "later-book detail", "revealed_at": "p1"}]},
        ],
        "characters": [], "connections": []})
    backward_map = media.read_map(backward_root)
    check("a reached book out of progression order is dropped on read",
          [b["id"] for b in backward_map["books"]] == ["b1", "b2"]
          and [c["id"] for c in backward_map["chapters"]] == ["c1", "c2"],
          backward_map)
    backward_view = media.map_view(backward_root)
    check("the out-of-order book cannot become current or expose its chapter",
          [b["id"] for b in backward_view["books"]] == ["b1", "b2"]
          and backward_view["books"][1]["state"] == "current"
          and [c["id"] for c in backward_view["books"][1]["chapters"]]
          == ["c2"]
          and [s["text"] for s in
               backward_view["books"][1]["chapters"][0]["summary"]]
          == ["current-book detail"]
          and all("c3" not in [c["id"] for c in b["chapters"]]
                  for b in backward_view["books"]), backward_view)
    try:
        media.chapter_view(backward_root, "c3")
        backward_refused = ""
    except media.Refused as exc:
        backward_refused = str(exc)
    check("chapter_view refuses a chapter in an out-of-order dropped book",
          "no chapter" in backward_refused, backward_refused)

    # -----------------------------------------------------------------------
    # chapter boundaries: reached book with no chapters, later first chapter,
    # equal-point chapters, and update ordering invariants
    # -----------------------------------------------------------------------
    code, out = board(["bind", "media/Boundary-Map", "--create", "--medium",
                       "book"])
    boundary_root = os.path.join(base, "media", "Boundary-Map")
    check("a media subject is made for the boundary cases", code == 0, out)
    for pos in ("p1", "p2", "p3", "p4", "p5"):
        board(["progress", "media/Boundary-Map", pos])
    for args in (
            ["map", "add-book", "media/Boundary-Map", "b1", "--title", "B1",
             "--revealed", "p1"],
            ["map", "add-chapter", "media/Boundary-Map", "c1", "--book", "b1",
             "--title", "C1", "--revealed", "p1"],
            ["map", "add-book", "media/Boundary-Map", "b2", "--title", "B2",
             "--revealed", "p3"]):
        code, out = board(args)
        check("boundary fixture: %s %s" % (args[1], args[3]), code == 0, out)
    bch1 = media.chapter_view(boundary_root, "c1")
    check("a reached next book with no chapters clamps the boundary before its "
          "start",
          bch1["boundary"] == {"index": 1, "point": "p2"}
          and media.chapter_upper_bound(boundary_root, "c1") == 1, bch1)
    code, out = board(["map", "add-chapter", "media/Boundary-Map", "c2",
                       "--book", "b2", "--title", "C2", "--revealed", "p4"])
    check("a first chapter later than its book start is added", code == 0, out)
    bch1b = media.chapter_view(boundary_root, "c1")
    check("the next book's start, not its first chapter's start, clamps the "
          "earlier chapter boundary",
          bch1b["boundary"] == {"index": 1, "point": "p2"}
          and media.chapter_upper_bound(boundary_root, "c1") == 1, bch1b)
    code, out = board(["map", "add-chapter", "media/Boundary-Map", "c2x",
                       "--book", "b2", "--title", "C2X", "--revealed", "p4"])
    check("a chapter sharing the previous chapter's point is allowed",
          code == 0, out)
    c2_view = media.chapter_view(boundary_root, "c2")
    c2x_view = media.chapter_view(boundary_root, "c2x")
    check("equal-point chapters bound the earlier at that point and the later "
          "at current",
          c2_view["boundary"] == {"index": 3, "point": "p4"}
          and c2x_view["boundary"] == {"index": 4, "point": "p5"},
          (c2_view, c2x_view))
    code, out = board(["map", "add-chapter", "media/Boundary-Map", "c-eq",
                       "--book", "b1", "--title", "CEQ", "--revealed", "p3"])
    check("a chapter at the next reached book's start is allowed",
          code == 0, out)
    ceq_view = media.chapter_view(boundary_root, "c-eq")
    check("a chapter at the next reached book's start bounds at that point",
          ceq_view["boundary"] == {"index": 2, "point": "p3"}
          and media.chapter_view(boundary_root, "c1")["boundary"]
          == {"index": 1, "point": "p2"}, ceq_view)

    code, out = board(["bind", "media/Equal-Map", "--create", "--medium",
                       "book"])
    equal_root = os.path.join(base, "media", "Equal-Map")
    for pos in ("q1", "q2", "q3"):
        board(["progress", "media/Equal-Map", pos])
    put_json(os.path.join(equal_root, "map.json"), {
        "books": [{"id": "b1", "title": "B1", "revealed_at": "q1"}],
        "chapters": [
            {"id": "c1", "book": "b1", "title": "C1", "revealed_at": "q1",
             "summary": [{"text": "first", "revealed_at": "q1"},
                         {"text": "later", "revealed_at": "q3"}]},
            {"id": "c2", "book": "b1", "title": "C2", "revealed_at": "q1",
             "summary": [{"text": "second", "revealed_at": "q1"}],
             "extra": "ignored"},
        ],
        "characters": [], "connections": []})
    ec1 = media.chapter_view(equal_root, "c1")
    check("equal-point chapters do not let the earlier boundary run to current",
          ec1["boundary"] == {"index": 0, "point": "q1"}
          and [s["text"] for s in ec1["summary"]] == ["first"]
          and media.chapter_upper_bound(equal_root, "c1") == 0, ec1)

    code, out = board(["bind", "media/Order-Map", "--create", "--medium",
                       "book"])
    order_root = os.path.join(base, "media", "Order-Map")
    for pos in ("o1", "o2", "o3"):
        board(["progress", "media/Order-Map", pos])
    for args in (
            ["map", "add-book", "media/Order-Map", "ob", "--title", "OB",
             "--revealed", "o1"],
            ["map", "add-chapter", "media/Order-Map", "oc1", "--book", "ob",
             "--title", "OC1", "--revealed", "o1"],
            ["map", "add-bullet", "media/Order-Map", "oc1", "--text", "Start",
             "--revealed", "o1"],
            ["map", "add-character", "media/Order-Map", "ox", "--name", "OX",
             "--chapter", "oc1", "--revealed", "o1"],
            ["map", "add-character", "media/Order-Map", "oy", "--name", "OY",
             "--chapter", "oc1", "--revealed", "o1"],
            ["map", "add-connection", "media/Order-Map", "ocon",
             "--between", "ox,oy", "--explanation", "Met.",
             "--chapter", "oc1", "--revealed", "o1"]):
        code, out = board(args)
        check("ordering fixture: %s %s" % (args[1], args[3]), code == 0, out)
    before_order = map_doc(order_root)
    for label, args, why in [
        ("update-character past an existing connection is refused",
         ["map", "update-character", "media/Order-Map", "ox",
          "--revealed", "o2"], "after connection"),
        ("update-book past its chapter is refused",
         ["map", "update-book", "media/Order-Map", "ob",
          "--revealed", "o2"], "after chapter"),
        ("update-chapter past its bullet is refused",
         ["map", "update-chapter", "media/Order-Map", "oc1",
          "--revealed", "o2"], "after an existing bullet"),
    ]:
        code, out = board(args)
        check(label, code == 1 and why in out
              and map_doc(order_root) == before_order, out)
    code, out = board(["bind", "media/Own-Facts-Map", "--create", "--medium",
                       "book"])
    own_root = os.path.join(base, "media", "Own-Facts-Map")
    check("a media subject is made for update-chapter own-facts refusals",
          code == 0, out)
    for pos in ("f1", "f2", "f3"):
        board(["progress", "media/Own-Facts-Map", pos])
    for args in (
            ["map", "add-book", "media/Own-Facts-Map", "fb1", "--title", "FB1",
             "--revealed", "f1"],
            ["map", "add-chapter", "media/Own-Facts-Map", "fc1", "--book",
             "fb1", "--title", "FC1", "--revealed", "f1"],
            ["map", "add-character", "media/Own-Facts-Map", "fcx", "--name",
             "FCX", "--chapter", "fc1", "--revealed", "f1"],
            ["map", "add-character", "media/Own-Facts-Map", "fcy", "--name",
             "FCY", "--chapter", "fc1", "--revealed", "f1"],
            ["map", "add-book", "media/Own-Facts-Map", "fb2", "--title", "FB2",
             "--revealed", "f2"],
            ["map", "add-chapter", "media/Own-Facts-Map", "fc2", "--book",
             "fb2", "--title", "FC2", "--revealed", "f2"],
            ["map", "add-connection", "media/Own-Facts-Map", "fconn",
             "--between", "fcx,fcy", "--explanation", "Met.", "--chapter",
             "fc2", "--revealed", "f2"]):
        code, out = board(args)
        check("own-facts fixture: %s %s" % (args[1], args[3]), code == 0, out)
    before_own = map_doc(own_root)
    for label, args, why in [
        ("update-chapter past its own character is refused",
         ["map", "update-chapter", "media/Own-Facts-Map", "fc1",
          "--revealed", "f2"], "after character"),
        ("update-chapter past its own connection is refused",
         ["map", "update-chapter", "media/Own-Facts-Map", "fc2",
          "--revealed", "f3"], "after connection"),
    ]:
        code, out = board(args)
        check(label, code == 1 and why in out
              and map_doc(own_root) == before_own, out)

    # -----------------------------------------------------------------------
    # chapter as-of bounds: next chapter start, next book start, inclusive
    # -----------------------------------------------------------------------
    code, out = board(["bind", "media/Bounds-Map", "--create", "--medium",
                       "book"])
    bounds_root = os.path.join(base, "media", "Bounds-Map")
    check("a media subject is made for the chapter-as-of fact bounds",
          code == 0, out)
    for pos in ("p1", "p2", "p3", "p4", "p5", "p6"):
        board(["progress", "media/Bounds-Map", pos])
    for args in (
            ["map", "add-book", "media/Bounds-Map", "bb1", "--title", "BB1",
             "--revealed", "p1"],
            ["map", "add-chapter", "media/Bounds-Map", "bc1", "--book", "bb1",
             "--title", "BC1", "--revealed", "p1"],
            ["map", "add-chapter", "media/Bounds-Map", "bc2", "--book", "bb1",
             "--title", "BC2", "--revealed", "p3"],
            ["map", "add-book", "media/Bounds-Map", "bb2", "--title", "BB2",
             "--revealed", "p5"],
            ["map", "add-character", "media/Bounds-Map", "bx", "--name", "BX",
             "--chapter", "bc1", "--revealed", "p1"],
            ["map", "add-character", "media/Bounds-Map", "by", "--name", "BY",
             "--chapter", "bc1", "--revealed", "p1"]):
        code, out = board(args)
        check("bounds fixture: %s %s" % (args[1], args[3]), code == 0, out)
    before_bounds = map_doc(bounds_root)
    for label, args, why in [
        ("a bullet at the next chapter start is refused",
         ["map", "add-bullet", "media/Bounds-Map", "bc1", "--text", "X",
          "--revealed", "p3"], "beyond the chapter's upper bound"),
        ("a character at the next chapter start is refused",
         ["map", "add-character", "media/Bounds-Map", "bcx", "--name", "X",
          "--chapter", "bc1", "--revealed", "p3"],
         "beyond the chapter's upper bound"),
        ("a connection at the next chapter start is refused",
         ["map", "add-connection", "media/Bounds-Map", "bcl",
          "--between", "bx,by", "--explanation", "X", "--chapter", "bc1",
          "--revealed", "p3"], "beyond the chapter's upper bound"),
        ("a bullet at the next book start is refused",
         ["map", "add-bullet", "media/Bounds-Map", "bc2", "--text", "X",
          "--revealed", "p5"], "beyond the chapter's upper bound"),
        ("a character at the next book start is refused",
         ["map", "add-character", "media/Bounds-Map", "bcy", "--name", "X",
          "--chapter", "bc2", "--revealed", "p5"],
         "beyond the chapter's upper bound"),
        ("a connection at the next book start is refused",
         ["map", "add-connection", "media/Bounds-Map", "bcl2",
          "--between", "bx,by", "--explanation", "X", "--chapter", "bc2",
          "--revealed", "p5"], "beyond the chapter's upper bound"),
    ]:
        code, out = board(args)
        check(label, code == 1 and why in out
              and map_doc(bounds_root) == before_bounds, out)
    for label, args in [
        ("a bullet at the first chapter's upper bound is accepted",
         ["map", "add-bullet", "media/Bounds-Map", "bc1", "--text",
          "At p2.", "--revealed", "p2"]),
        ("a character at the first chapter's upper bound is accepted",
         ["map", "add-character", "media/Bounds-Map", "bz", "--name", "BZ",
          "--chapter", "bc1", "--revealed", "p2"]),
        ("a connection at the first chapter's upper bound is accepted",
         ["map", "add-connection", "media/Bounds-Map", "bcl",
          "--between", "bx,by", "--explanation", "Met.", "--chapter", "bc1",
          "--revealed", "p2"]),
        ("a bullet within the second chapter's bound is accepted",
         ["map", "add-bullet", "media/Bounds-Map", "bc2", "--text",
          "At p4.", "--revealed", "p4"]),
        ("a character within the second chapter's bound is accepted",
         ["map", "add-character", "media/Bounds-Map", "bw", "--name", "BW",
          "--chapter", "bc2", "--revealed", "p4"]),
        ("the next book's chapter is added at its start",
         ["map", "add-chapter", "media/Bounds-Map", "bc3", "--book", "bb2",
          "--title", "BC3", "--revealed", "p5"]),
        ("a partway addition at the current point is accepted",
         ["map", "add-bullet", "media/Bounds-Map", "bc3", "--text",
          "At current p6.", "--revealed", "p6"]),
    ]:
        code, out = board(args)
        check("bounds fixture: %s" % label, code == 0, out)
    bch1 = media.chapter_view(bounds_root, "bc1")
    bch2 = media.chapter_view(bounds_root, "bc2")
    bch3 = media.chapter_view(bounds_root, "bc3")
    check("the shared bound puts facts at each bound and nothing past it",
          bch1["boundary"] == {"index": 1, "point": "p2"}
          and bch2["boundary"] == {"index": 3, "point": "p4"}
          and bch3["boundary"] == {"index": 5, "point": "p6"}
          and [s["text"] for s in bch1["summary"]] == ["At p2."]
          and [s["text"] for s in bch2["summary"]] == ["At p4."]
          and [s["text"] for s in bch3["summary"]] == ["At current p6."]
          and [c["id"] for c in bch1["graph"]["characters"]]
          == ["bx", "by", "bz"]
          and [c["id"] for c in bch2["graph"]["characters"]]
          == ["bx", "by", "bz", "bw"]
          and bch1["graph"]["connections"][0]["id"] == "bcl",
          (bch1, bch2, bch3))

    # -----------------------------------------------------------------------
    # equal-point reached books and chapters; story order scopes facts
    # -----------------------------------------------------------------------
    code, out = board(["bind", "media/Same-Point-Map", "--create", "--medium",
                       "book"])
    same_root = os.path.join(base, "media", "Same-Point-Map")
    check("a media subject is made for equal-point books", code == 0, out)
    board(["progress", "media/Same-Point-Map", "s1"])
    for label, args in [
        ("first reached book at the single position",
         ["map", "add-book", "media/Same-Point-Map", "sb1", "--title", "SB1",
          "--revealed", "s1"]),
        ("its chapter at the same position",
         ["map", "add-chapter", "media/Same-Point-Map", "sc1", "--book", "sb1",
          "--title", "SC1", "--revealed", "s1"]),
        ("second reached book at the same position",
         ["map", "add-book", "media/Same-Point-Map", "sb2", "--title", "SB2",
          "--revealed", "s1"]),
        ("its chapter at the same position",
         ["map", "add-chapter", "media/Same-Point-Map", "sc2", "--book", "sb2",
          "--title", "SC2", "--revealed", "s1"]),
        ("a character in the first book",
         ["map", "add-character", "media/Same-Point-Map", "sh1", "--name",
          "SH1", "--chapter", "sc1", "--revealed", "s1"]),
        ("a bullet in the first book",
         ["map", "add-bullet", "media/Same-Point-Map", "sc1", "--text",
          "First book fact.", "--revealed", "s1"]),
        ("a character in the later chapter",
         ["map", "add-character", "media/Same-Point-Map", "sh2", "--name",
          "SH2", "--chapter", "sc2", "--revealed", "s1"]),
        ("a bullet in the later chapter",
         ["map", "add-bullet", "media/Same-Point-Map", "sc2", "--text",
          "Second book fact.", "--revealed", "s1"]),
    ]:
        code, out = board(args)
        check("equal-point fixture: %s" % label, code == 0, out)
    same_view = media.map_view(same_root)
    check("equal-point reached books are earlier finished, last current",
          [(b["id"], b["state"]) for b in same_view["books"]]
          == [("sb1", "finished"), ("sb2", "current")], same_view)
    sc1 = media.chapter_view(same_root, "sc1")
    sc2 = media.chapter_view(same_root, "sc2")
    check("equal-point chapters at a single position share that boundary",
          sc1["boundary"] == {"index": 0, "point": "s1"}
          and sc2["boundary"] == {"index": 0, "point": "s1"}
          and [s["text"] for s in sc1["summary"]]
          == ["First book fact."]
          and [s["text"] for s in sc2["summary"]]
          == ["Second book fact."], (sc1, sc2))
    check("facts at the same point in the later chapter stay out of the "
          "earlier chapter view",
          [c["id"] for c in sc1["graph"]["characters"]] == ["sh1"]
          and "Second book fact." not in json.dumps(sc1)
          and [c["id"] for c in sc2["graph"]["characters"]] == ["sh1", "sh2"],
          (sc1, sc2))
    code, out = board(["map", "add-connection", "media/Same-Point-Map",
                       "sconn-bad", "--between", "sh1,sh2",
                       "--explanation", "Anchored too early.", "--chapter",
                       "sc1", "--revealed", "s1"])
    check("a connection anchored before its endpoint's chapter is refused",
          code == 1 and "before one of its characters' chapters" in out, out)
    code, out = board(["map", "add-connection", "media/Same-Point-Map",
                       "sconn", "--between", "sh1,sh2", "--explanation",
                       "Anchored in the later chapter.", "--chapter", "sc2",
                       "--revealed", "s1"])
    check("a connection anchored in the later equal-point chapter is allowed",
          code == 0, out)
    sc1_after = media.chapter_view(same_root, "sc1")
    sc2_after = media.chapter_view(same_root, "sc2")
    check("the later equal-point chapter's connection stays out of the "
          "earlier chapter view",
          sc1_after["graph"]["connections"] == []
          and [c["id"] for c in sc2_after["graph"]["connections"]]
          == ["sconn"], (sc1_after, sc2_after))
    code, out = board(["progress", "media/Same-Point-Map", "s2"])
    check("a new position is appended for the equal-point fixture",
          code == 0 and "recorded s2" in out, out)
    code, out = board(["map", "add-bullet", "media/Same-Point-Map", "sc2",
                       "--text", "Later current fact.", "--revealed", "s2"])
    check("a later current fact is accepted in the current chapter", code == 0,
          out)
    sc1_later = media.chapter_view(same_root, "sc1")
    sc2_later = media.chapter_view(same_root, "sc2")
    check("the earlier equal-point chapter still bounds at the shared point",
          sc1_later["boundary"] == {"index": 0, "point": "s1"}
          and sc2_later["boundary"] == {"index": 1, "point": "s2"}
          and [s["text"] for s in sc2_later["summary"]]
          == ["Second book fact.", "Later current fact."],
          (sc1_later, sc2_later))

    # -----------------------------------------------------------------------
    # defensive read of chapter/book ordering, facts and connection refs
    # -----------------------------------------------------------------------
    code, out = board(["bind", "media/Dirty-Bounds-Map", "--create",
                       "--medium", "book"])
    dirty_bounds_root = os.path.join(base, "media", "Dirty-Bounds-Map")
    check("a media subject is made for the defensive bounds read", code == 0,
          out)
    for pos in ("p1", "p2", "p3", "p4", "p5"):
        board(["progress", "media/Dirty-Bounds-Map", pos])
    put_json(os.path.join(dirty_bounds_root, "map.json"), {
        "books": [
            {"id": "db1", "title": "DB1", "revealed_at": "p1"},
            {"id": "db2", "title": "DB2", "revealed_at": "p2"},
            {"id": "db3", "title": "DB3", "revealed_at": "p3"},
            {"id": "db4", "title": "DB4", "revealed_at": None},
        ],
        "chapters": [
            {"id": "c-b1", "book": "db1", "title": "B1", "revealed_at": "p1",
             "summary": [
                 {"text": "b1 p1 kept", "revealed_at": "p1"},
                 {"text": "b1 p2 beyond bound", "revealed_at": "p2"}]},
            {"id": "c-past", "book": "db1", "title": "Past", "revealed_at":
             "p3", "summary": []},
            {"id": "c-before", "book": "db2", "title": "Before",
             "revealed_at": "p1", "summary": []},
            {"id": "c-b2a", "book": "db2", "title": "B2A",
             "revealed_at": "p3", "summary": [
                 {"text": "b2 before start", "revealed_at": "p2"},
                 {"text": "b2a at p3", "revealed_at": "p3"},
                 {"text": "b2a past bound", "revealed_at": "p4"}]},
            {"id": "c-b2b", "book": "db2", "title": "B2B",
             "revealed_at": "p3", "summary": [
                 {"text": "b2b at p3", "revealed_at": "p3"}]},
            {"id": "c-b2low", "book": "db2", "title": "B2Low",
             "revealed_at": "p2", "summary": []},
            {"id": "c-after-past", "book": "db2", "title": "AfterPast",
             "revealed_at": "p4", "summary": []},
            {"id": "c-b3", "book": "db3", "title": "B3", "revealed_at": "p3",
             "summary": [{"text": "b3 at p4", "revealed_at": "p4"}]},
            {"id": "c-unknown", "book": "nope", "title": "Unknown",
             "revealed_at": "p1", "summary": []},
            {"id": "c-future", "book": "db4", "title": "Future",
             "revealed_at": "p1", "summary": []},
            {"id": "c-b1", "book": "db2", "title": "Dup", "revealed_at": "p3",
             "summary": []},
        ],
        "characters": [
            {"id": "ch1", "name": "H1", "aliases": [],
             "first_known": "p1", "chapter": "c-b1"},
            {"id": "ch2", "name": "H2", "aliases": [],
             "first_known": "p3", "chapter": "c-b2a"},
            {"id": "ch-before", "name": "HBefore", "aliases": [],
             "first_known": "p2", "chapter": "c-b2a"},
            {"id": "ch-ahead", "name": "HAhead", "aliases": [],
             "first_known": "p4", "chapter": "c-b2a"},
            {"id": "ch-unknown-chapter", "name": "HUnknown", "aliases": [],
             "first_known": "p1", "chapter": "c-unknown"},
            {"id": "ch-unrecorded", "name": "HUnrecorded", "aliases": [],
             "first_known": "p9", "chapter": "c-b1"},
            {"id": "ch-bad-name", "name": " ", "aliases": [],
             "first_known": "p1", "chapter": "c-b1"},
            {"id": "ch3", "name": "H3", "aliases": [],
             "first_known": "p4", "chapter": "c-b3"},
            {"id": "ch4", "name": "H4", "aliases": [],
             "first_known": "p3", "chapter": "c-b2b"},
        ],
        "connections": [
            {"id": "conn-ok", "between": ["ch1", "ch2"],
             "explanation": "Works as of p3.", "first_known": "p3",
             "chapter": "c-b2a"},
            {"id": "conn-point-before-char", "between": ["ch1", "ch3"],
             "explanation": "Before char.", "first_known": "p3",
             "chapter": "c-b3"},
            {"id": "conn-story-order", "between": ["ch2", "ch4"],
             "explanation": "Anchored early.", "first_known": "p3",
             "chapter": "c-b2a"},
            {"id": "conn-unknown", "between": ["ch1", "ghost"],
             "explanation": "Unknown char.", "first_known": "p3",
             "chapter": "c-b2a"},
            {"id": "conn-unknown-chapter", "between": ["ch1", "ch2"],
             "explanation": "Unknown chapter.", "first_known": "p3",
             "chapter": "nope"},
            {"id": "conn-ahead", "between": ["ch1", "ch2"],
             "explanation": "Ahead.", "first_known": "p4",
             "chapter": "c-b2a"},
            {"id": "conn-before-start", "between": ["ch1", "ch2"],
             "explanation": "Before start.", "first_known": "p2",
             "chapter": "c-b2a"},
            {"id": "conn-self", "between": ["ch1", "ch1"],
             "explanation": "Self.", "first_known": "p3", "chapter": "c-b2a"},
            {"id": "conn-ok", "between": ["ch1", "ch2"],
             "explanation": "Duplicate.", "first_known": "p3",
             "chapter": "c-b2a"},
        ],
    })
    db = media.read_map(dirty_bounds_root)
    check("defensive read drops bad chapter ordering, book refs and bounds",
          [b["id"] for b in db["books"]] == ["db1", "db2", "db3", "db4"]
          and [c["id"] for c in db["chapters"]]
          == ["c-b1", "c-b2a", "c-b2b", "c-b3"]
          and [s["text"] for s in db["chapters"][0]["summary"]]
          == ["b1 p1 kept"]
          and [s["text"] for s in db["chapters"][1]["summary"]]
          == ["b2a at p3"]
          and [s["text"] for s in db["chapters"][2]["summary"]]
          == ["b2b at p3"]
          and [s["text"] for s in db["chapters"][3]["summary"]]
          == ["b3 at p4"], db)
    check("defensive read drops facts outside chapter bounds, bad refs and "
          "bad connections",
          [c["id"] for c in db["characters"]] == ["ch1", "ch2", "ch3", "ch4"]
          and [c["id"] for c in db["connections"]] == ["conn-ok"], db)
    db_view = media.map_view(dirty_bounds_root)
    check("map_view states and chapter content use the same normalized map",
          [(b["id"], b["state"]) for b in db_view["books"]]
          == [("db1", "finished"), ("db2", "finished"), ("db3", "current"),
              ("db4", "future")]
          and [s["text"] for s in
               db_view["books"][0]["chapters"][0]["summary"]]
          == ["b1 p1 kept"]
          and [c["id"] for c in
               db_view["books"][1]["chapters"][0]["graph"]["connections"]]
          == ["conn-ok"]
          and [c["id"] for c in
               db_view["books"][1]["chapters"][0]["graph"]["characters"]]
          == ["ch1", "ch2"]
          and [c["id"] for c in
               db_view["books"][0]["chapters"][0]["graph"]["characters"]]
          == ["ch1"], db_view)
    db_c1 = media.chapter_view(dirty_bounds_root, "c-b1")
    db_c2a = media.chapter_view(dirty_bounds_root, "c-b2a")
    db_c3 = media.chapter_view(dirty_bounds_root, "c-b3")
    check("chapter_view boundaries follow the normalized chapter bounds",
          db_c1["boundary"] == {"index": 0, "point": "p1"}
          and db_c2a["boundary"] == {"index": 2, "point": "p3"}
          and db_c3["boundary"] == {"index": 4, "point": "p5"}
          and "conn-story-order" not in json.dumps(db_c2a)
          and "conn-point-before-char" not in json.dumps(db_c3),
          (db_c1, db_c2a, db_c3))

    # -----------------------------------------------------------------------
    # append-only map edits: a new boundary that would drop earlier content
    # is refused instead of shrinking an earlier chapter's range
    # -----------------------------------------------------------------------
    code, out = board(["bind", "media/Drop-Map", "--create", "--medium",
                       "book"])
    drop_root = os.path.join(base, "media", "Drop-Map")
    check("a media subject is made for the append-only refusal cases",
          code == 0, out)
    for pos in ("p1", "p2", "p3", "p4"):
        board(["progress", "media/Drop-Map", pos])
    for args in (
            ["map", "add-book", "media/Drop-Map", "b1", "--title", "B1",
             "--revealed", "p1"],
            ["map", "add-chapter", "media/Drop-Map", "c1", "--book", "b1",
             "--title", "C1", "--revealed", "p1"],
            ["map", "add-bullet", "media/Drop-Map", "c1", "--text",
             "At p3.", "--revealed", "p3"],
            ["map", "add-character", "media/Drop-Map", "a", "--name", "A",
             "--chapter", "c1", "--revealed", "p2"],
            ["map", "add-character", "media/Drop-Map", "b", "--name", "B",
             "--chapter", "c1", "--revealed", "p3"],
            ["map", "add-connection", "media/Drop-Map", "ab",
             "--between", "a,b", "--explanation", "Met.", "--chapter", "c1",
             "--revealed", "p3"]):
        code, out = board(args)
        check("drop fixture: %s %s" % (args[1], args[3]), code == 0, out)
    before_drop = map_doc(drop_root)
    for label, args in [
        ("adding a reached book at an earlier point that would drop a bullet, "
         "characters and a connection is refused",
         ["map", "add-book", "media/Drop-Map", "b2", "--title", "B2",
          "--revealed", "p2"]),
        ("adding a chapter at an earlier point that would drop the previous "
         "chapter's content is refused",
         ["map", "add-chapter", "media/Drop-Map", "c2", "--book", "b1",
          "--title", "C2", "--revealed", "p2"]),
    ]:
        code, out = board(args)
        check(label, code == 1 and "drop earlier progress" in out
              and map_doc(drop_root) == before_drop, out)
    code, out = board(["map", "add-book", "media/Drop-Map", "b2",
                       "--title", "B2", "--future"])
    check("a future second book is added before the reached-book refusal",
          code == 0, out)
    before_drop_update = map_doc(drop_root)
    code, out = board(["map", "update-book", "media/Drop-Map", "b2",
                       "--revealed", "p2"])
    check("marking a future book reached at an earlier point that would drop "
          "earlier content is refused",
          code == 1 and "drop earlier progress" in out
          and map_doc(drop_root) == before_drop_update, out)
    code, out = board(["bind", "media/Chapter-Drop-Map", "--create",
                       "--medium", "book"])
    chapter_drop_root = os.path.join(base, "media", "Chapter-Drop-Map")
    check("a second media subject is made for the chapter-drop case",
          code == 0, out)
    for pos in ("d1", "d2", "d3"):
        board(["progress", "media/Chapter-Drop-Map", pos])
    for args in (
            ["map", "add-book", "media/Chapter-Drop-Map", "db1", "--title",
             "DB1", "--revealed", "d1"],
            ["map", "add-chapter", "media/Chapter-Drop-Map", "dc1",
             "--book", "db1", "--title", "DC1", "--revealed", "d2"],
            ["map", "add-bullet", "media/Chapter-Drop-Map", "dc1", "--text",
             "Second.", "--revealed", "d2"],
            ["map", "add-book", "media/Chapter-Drop-Map", "db2", "--title",
             "DB2", "--future"]):
        code, out = board(args)
        check("chapter-drop fixture: %s %s" % (args[1], args[3]), code == 0,
              out)
    before_chapter_drop = map_doc(chapter_drop_root)
    code, out = board(["map", "update-book", "media/Chapter-Drop-Map", "db2",
                       "--revealed", "d1"])
    check("marking a future book reached before an earlier book's chapter is "
          "refused",
          code == 1 and "drop earlier progress" in out
          and map_doc(chapter_drop_root) == before_chapter_drop, out)

    # -----------------------------------------------------------------------
    # hostile text in every map field round-trips as data, never markup
    # -----------------------------------------------------------------------
    code, out = board(["bind", "media/Hostile-Map", "--create", "--medium",
                       "book"])
    hostile_root = os.path.join(base, "media", "Hostile-Map")
    board(["progress", "media/Hostile-Map", "h1"])
    hostile_book = '<script>alert("book")</script> & "q" \\'
    hostile_chap = '<img src=x onerror=alert(1)> "chap"'
    hostile_bullet = '</script><script>alert("b")</script>\nline2 "q" \\'
    hostile_name = '<b onmouseover=alert(1)>Hero</b>'
    hostile_alias = '<svg/onload=alert(1)>'
    hostile_conn = "<iframe src=javascript:alert(1)> & ' \""
    hostile_args = [
        ["map", "add-book", "media/Hostile-Map", "hb", "--title",
         hostile_book, "--revealed", "h1"],
        ["map", "add-chapter", "media/Hostile-Map", "hc", "--book", "hb",
         "--title", hostile_chap, "--revealed", "h1"],
        ["map", "add-bullet", "media/Hostile-Map", "hc", "--text",
         hostile_bullet, "--revealed", "h1"],
        ["map", "add-character", "media/Hostile-Map", "hx", "--name",
         hostile_name, "--chapter", "hc", "--aliases", hostile_alias,
         "--revealed", "h1"],
        ["map", "add-character", "media/Hostile-Map", "hy", "--name",
         "Y", "--chapter", "hc", "--revealed", "h1"],
        ["map", "add-connection", "media/Hostile-Map", "hconn",
         "--between", "hx,hy", "--explanation", hostile_conn,
         "--chapter", "hc", "--revealed", "h1"],
    ]
    hostile_ok = []
    for args in hostile_args:
        code, out = board(args)
        hostile_ok.append(code == 0)
    check("hostile map strings land in every field", all(hostile_ok),
          hostile_ok)
    hmap = media.read_map(hostile_root)
    hview = media.map_view(hostile_root)
    hchap = media.chapter_view(hostile_root, "hc")
    hraw = map_doc(hostile_root)
    check("hostile map strings round-trip unchanged as JSON data",
          hraw["books"][0]["title"] == hostile_book
          and hraw["chapters"][0]["title"] == hostile_chap
          and hraw["chapters"][0]["summary"][0]["text"] == hostile_bullet
          and hraw["characters"][0]["name"] == hostile_name
          and hraw["characters"][0]["aliases"] == [hostile_alias]
          and hraw["connections"][0]["explanation"] == hostile_conn
          and hview["books"][0]["title"] == hostile_book
          and hchap["summary"][0]["text"] == hostile_bullet
          and hchap["graph"]["characters"][0]["name"] == hostile_name
          and hchap["graph"]["connections"][0]["explanation"] == hostile_conn
          and hmap["connections"][0]["explanation"] == hostile_conn, hraw)
    hostile_ids_ok = True
    for args in (
            ["map", "add-book", "media/Hostile-Map", "__proto__",
             "--title", "X", "--future"],
            ["map", "add-chapter", "media/Hostile-Map", "__proto__",
             "--book", "hb", "--title", "X", "--revealed", "h1"],
            ["map", "add-character", "media/Hostile-Map", "__proto__",
             "--name", "X", "--chapter", "hc", "--revealed", "h1"],
            ["map", "add-connection", "media/Hostile-Map", "__proto__",
             "--between", "hx,hy", "--explanation", "X",
             "--chapter", "hc", "--revealed", "h1"]):
        code, out = board(args)
        hostile_ids_ok = hostile_ids_ok and code == 1 and "must match" in out
    check("prototype-like and markup ids are refused in every map type",
          hostile_ids_ok)
    hostile_pos = ('hp "q" \\ <script>alert(1)</script> '
                   '<img src=x onerror=alert(1)> café — 雪')
    code, out = board(["progress", "media/Hostile-Map", hostile_pos])
    check("a hostile position string is recorded", code == 0
          and "recorded" in out, out)
    hbook2 = 'Book2 <script>alert("b2")</script> \\ "q" 雪'
    hchap2 = 'Chap2 <img src=x onerror=alert(2)> café'
    hbullet2 = 'Bullet2 </script> "q" \\ 雪'
    hname2 = 'Hero2 <svg/onload=alert(1)> 雪'
    halias2 = '<b>alias</b> "x"'
    hconn2 = 'Conn2 <iframe src=javascript:alert(1)> \\ 雪'
    hok2 = []
    for args in (
            ["map", "add-book", "media/Hostile-Map", "hb2", "--title", hbook2,
             "--revealed", hostile_pos],
            ["map", "add-chapter", "media/Hostile-Map", "hc2", "--book", "hb2",
             "--title", hchap2, "--revealed", hostile_pos],
            ["map", "add-bullet", "media/Hostile-Map", "hc2", "--text",
             hbullet2, "--revealed", hostile_pos],
            ["map", "add-character", "media/Hostile-Map", "hx2", "--name",
             hname2, "--chapter", "hc2", "--aliases", halias2, "--revealed",
             hostile_pos],
            ["map", "add-character", "media/Hostile-Map", "hy2", "--name",
             "HY2", "--chapter", "hc2", "--revealed", hostile_pos],
            ["map", "add-connection", "media/Hostile-Map", "hconn2",
             "--between", "hx2,hy2", "--explanation", hconn2, "--chapter",
             "hc2", "--revealed", hostile_pos]):
        code, out = board(args)
        hok2.append(code == 0)
    check("a hostile recorded position carries every map field", all(hok2),
          hok2)
    hraw2 = map_doc(hostile_root)
    hmap2 = media.read_map(hostile_root)
    hview2 = media.map_view(hostile_root)
    hchap2_view = media.chapter_view(hostile_root, "hc2")
    check("hostile positions and unicode round-trip as valid JSON data",
          hraw2["books"][1]["revealed_at"] == hostile_pos
          and hraw2["chapters"][1]["revealed_at"] == hostile_pos
          and hraw2["chapters"][1]["title"] == hchap2
          and hchap2_view["chapter"]["title"] == hchap2
          and hraw2["chapters"][1]["summary"][0]["revealed_at"] == hostile_pos
          and hraw2["characters"][2]["first_known"] == hostile_pos
          and hraw2["connections"][1]["first_known"] == hostile_pos
          and hmap2["books"][1]["revealed_at"] == hostile_pos
          and hview2["books"][1]["chapters"][0]["revealed_at"] == hostile_pos
          and hchap2_view["boundary"] == {"index": 1, "point": hostile_pos}
          and hchap2_view["summary"][0]["text"] == hbullet2
          and hview2["books"][1]["title"] == hbook2
          and hmap2["characters"][2]["name"] == hname2
          and hmap2["characters"][2]["aliases"] == [halias2]
          and hmap2["connections"][1]["explanation"] == hconn2, hraw2)
    hostile_sid = sessions.new("Hostile map brief", base=base)["id"]
    hostile_sess = sessions.path(hostile_sid, base)
    code, out = board(["bind", "media/Hostile-Map"], session=hostile_sess)
    check("a session binds to the hostile map for its brief", code == 0, out)
    code, hbrief = board(["brief"], session=hostile_sess)
    check("the brief carries the hostile position and names board map list",
          code == 0 and hostile_pos in hbrief
          and "board map list media/Hostile-Map" in hbrief, hbrief)

    # -----------------------------------------------------------------------
    # a media subject refuses a write-up, builds no LaTeX or PDF
    # -----------------------------------------------------------------------
    code, out = board(["writeup", "add", "1"], session=manga_sess, stdin="Q\n---\nA\n")
    check("board writeup add is refused for a media subject, saying why",
          code != 0 and "writeups are for courses only; a media subject holds no "
          "writeup" in out, out)
    code, out = board(["writeup", "new", "Notes"], session=manga_sess)
    check("board writeup new is refused too",
          code != 0 and "writeups are for courses only" in out, out)
    check("and no docs/ write-up was made",
          not os.path.isdir(os.path.join(manga_root, "docs")))
    try:
        homework.start(manga_root, {"subject": "media/Story-Manga"})
        refused = ""
    except ValueError as exc:
        refused = str(exc)
    check("homework.start refuses a media subject directly",
          "writeups are for courses only" in refused, refused)
    code, pdf, why = homework.build(manga_root, manga_sess, {"rel": "", "name": ""})
    check("homework.build refuses a media subject too",
          code != 0 and pdf is None and "writeups are for courses only" in why, why)

    tex = os.path.join(manga_root, "notes.tex")
    write(tex, "\\documentclass{article}\n\\begin{document}x\\end{document}\n")
    code, out = board(["build", "media/Story-Manga/notes.tex"], session=manga_sess)
    check("board build refuses a media subject's .tex, naming the Story page",
          code != 0 and "media subject holds no LaTeX" in out
          and not os.path.exists(os.path.join(manga_root, "notes.pdf")), out)
    recb = build.build(tex)
    check("build.build refuses it directly and labels the kind media",
          not recb["ok"] and "Story page" in recb["detail"]
          and os.path.exists(tex), recb)

    # Library: no write-up, docs/ never listed; materials still work.
    write(os.path.join(manga_root, "docs", "secret", "secret.md"), "# Hidden\n")
    put_json(os.path.join(manga_root, "docs", "secret", "doc.json"),
             {"title": "Hidden write-up", "source": "secret.md",
              "sessions": [], "asked_at": None})
    library.forget()
    rels = [d["rel"] for d in library.documents(manga_root)]
    check("a media subject's library lists nothing under docs/",
          not any(r.startswith("docs/") or "/docs/" in r for r in rels), rels)
    st = library.status(sessions.repo(manga_sid, base))
    check("and it carries no current write-up", st.get("current") is None, st)

    write(os.path.join(manga_sess, "uploads", "map.pdf"), "%PDF-1.4 map\n")
    code, out = board(["file", "map.pdf"], session=manga_sess)
    material = os.path.join(manga_root, "materials", "map.pdf")
    check("board file files an upload into a media subject's materials/",
          code == 0 and os.path.isfile(material), out)
    check("subjects.materials lists it",
          [m["name"] for m in subjects.materials(manga_root)] == ["map.pdf"])
    dest, said = subjects.delete_material(manga_root, "map.pdf", now=1.7e9)
    check("subjects.delete_material moves it to the trash like a course's",
          not os.path.exists(material) and os.path.isfile(dest), said)
    shutil.rmtree(os.path.dirname(dest), ignore_errors=True)

    # -----------------------------------------------------------------------
    # rename via git mv, with a LEGACY-compatible forward map
    # -----------------------------------------------------------------------
    old_sid = sessions.new("Old story", base=base)["id"]
    old_sess = sessions.path(old_sid, base)
    code, out = board(["bind", "media/Old-Story", "--create", "--medium", "book"],
                      session=old_sess)
    old_root = os.path.join(base, "media", "Old-Story")
    new_root = os.path.join(base, "media", "New-Story")
    subjects.LEGACY["media/Old-Story"] = "media/New-Story"
    board(["progress", "media/Old-Story", "Book 1"], session=old_sess)
    board(["guide", "add", "media/Old-Story", "Cast", "hero", "--title", "Hero"],
          session=old_sess)
    # The session's branch worktree holds the subject; End brings it to main,
    # where the owner then renames it.
    _rec, _ok, _said = sessions.end(old_sid, base=base)
    code, out = git("mv", "media/Old-Story", "media/New-Story")
    check("a media subject's tracked files move by git mv",
          code == 0 and not os.path.exists(os.path.join(old_root, "tutorboard.json"))
          and os.path.isfile(os.path.join(new_root, "tutorboard.json"))
          and os.path.isfile(os.path.join(new_root, "progress.json"))
          and os.path.isfile(os.path.join(new_root, "guide.json")), out)
    # Ignored residue left at the old name is not a subject (no tutorboard.json).
    write(os.path.join(old_root, "materials", "left.pdf"), "%PDF-1.4 residue\n")
    ids = [s["id"] for s in subjects.all(base)]
    check("the old name, holding only residue, is not a subject",
          "media/Old-Story" not in ids and "media/New-Story" in ids, ids)
    try:
        found = subjects.find("media/Old-Story", base)
        check("a LEGACY entry maps a pre-rename media id forward",
              found and found["id"] == "media/New-Story" and found["root"] == new_root)
        repo_old = sessions.repo(old_sid, base)
        check("a session bound to the old media id resolves the renamed subject",
              os.path.realpath(repo_old.root) == os.path.realpath(new_root)
              and repo_old.root == new_root, repo_old.root)
        check("the renamed subject keeps its medium, progress and guide",
              found.get("medium") == "book"
              and media.read_progress(new_root) == ["Book 1"]
              and [e["id"] for e in media.list_guide(new_root)] == ["hero"])
        renamed_brief = brief.media_sense(repo_old, sessions.get(old_sid, base))
        check("a renamed media subject's brief names its canonical new id",
              "guide: media/New-Story/guide.json" in renamed_brief
              and "board guide list media/New-Story" in renamed_brief
              and "map: media/New-Story/map.json" in renamed_brief
              and "board map list media/New-Story" in renamed_brief
              and "media/Old-Story" not in renamed_brief, renamed_brief)
    finally:
        subjects.LEGACY.pop("media/Old-Story", None)

    # -----------------------------------------------------------------------
    # delete: open sessions block it; a clear media subject goes to the trash
    # -----------------------------------------------------------------------
    try:
        subjects.delete("media/Story-Manga", "Story-Manga", base=base)
        blocked = ""
    except subjects.Refused as exc:
        blocked = str(exc)
    check("deleting a media subject with an open session is refused",
          "open" in blocked and os.path.isdir(manga_root), blocked)
    code, out = board(["bind", "media/To-Delete", "--create", "--medium", "game"])
    del_root = os.path.join(base, "media", "To-Delete")
    write(os.path.join(del_root, "materials", "gone.pdf"), "%PDF-1.4\n")
    head = git("rev-parse", "HEAD")[1]
    dest, said = subjects.delete("media/To-Delete", "To-Delete", base=base)
    check("a clear media subject is deleted to the trash, in one commit",
          not os.path.exists(del_root) and os.path.isfile(os.path.join(dest, "TUTOR.md"))
          and os.path.isfile(os.path.join(dest, "materials", "gone.pdf"))
          and git("ls-files", "media/To-Delete")[1] == ""
          and "deleted from the iPad" in said and git("rev-parse", "HEAD")[1] != head,
          (dest, said))
    check("and it is off the subject list",
          "media/To-Delete" not in [s["id"] for s in subjects.all(base)])

    # -----------------------------------------------------------------------
    # medium separation: two media of one story share nothing
    # -----------------------------------------------------------------------
    anime_sid = sessions.new("Anime watching", base=base)["id"]
    anime_sess = sessions.path(anime_sid, base)
    code, out = board(["bind", "media/Story-Anime", "--create", "--medium", "anime"],
                      session=anime_sess)
    anime_root = at(anime_sid, "media/Story-Anime")
    check("a second medium of the same story is its own subject",
          code == 0 and os.path.isdir(anime_root), out)
    board(["progress", "media/Story-Anime", "s2e1"], session=anime_sess)
    board(["guide", "add", "media/Story-Anime", "Cast", "caiman",
           "--title", "Caiman (anime)", "--body", "The anime's Caiman.",
           "--revealed", "s2e1"], session=anime_sess)
    check("progress and guide are separate per medium",
          media.read_progress(manga_root) == ["ch 1", "ch 2"]
          and media.read_progress(anime_root) == ["s2e1"]
          and [e["title"] for e in media.list_guide(manga_root)]
          and "Caiman (anime)" not in [e["title"] for e in media.list_guide(manga_root)]
          and [e["title"] for e in media.list_guide(anime_root)] == ["Caiman (anime)"]
          and [e["id"] for e in media.list_guide(anime_root)] == ["caiman"])
    write(os.path.join(manga_sess, "answers", "t0001-r1.png"), "MANGA-ANSWER")
    with open(os.path.join(manga_sess, "turns.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"id": "t0001", "kind": "ink", "text": "MANGA-TURN"}) + "\n")
    write(os.path.join(anime_sess, "answers", "t0001-r1.png"), "ANIME-ANSWER")
    with open(os.path.join(anime_sess, "turns.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"id": "t0001", "kind": "ink", "text": "ANIME-TURN"}) + "\n")
    check("turns and answers live in their own sessions, nothing shared",
          read(os.path.join(manga_sess, "answers", "t0001-r1.png")) == "MANGA-ANSWER"
          and read(os.path.join(anime_sess, "answers", "t0001-r1.png")) == "ANIME-ANSWER"
          and "MANGA-TURN" in read(os.path.join(manga_sess, "turns.jsonl"))
          and "ANIME-TURN" not in read(os.path.join(manga_sess, "turns.jsonl"))
          and "ANIME-TURN" in read(os.path.join(anime_sess, "turns.jsonl"))
          and "MANGA-TURN" not in read(os.path.join(anime_sess, "turns.jsonl"))
          and sessions.get(manga_sid, base)["subject"] == "media/Story-Manga"
          and sessions.get(anime_sid, base)["subject"] == "media/Story-Anime")
    _, manga_brief = board(["brief"], session=manga_sess)
    _, anime_brief = board(["brief"], session=anime_sess)
    check("each medium's brief carries its own medium and positions alone",
          "medium: manga" in manga_brief and "positions: ch 1 -> ch 2" in manga_brief
          and "s2e1" not in manga_brief and "medium: anime" not in manga_brief
          and "medium: anime" in anime_brief and "positions: s2e1" in anime_brief
          and "ch 1" not in anime_brief and "ch 2" not in anime_brief
          and "medium: manga" not in anime_brief,
          (manga_brief[-400:], anime_brief[-400:]))
    check("guide contents never cross media either",
          "Caiman (anime)" not in json.dumps(media.read_guide(manga_root))
          and "Lizard" not in json.dumps(media.read_guide(anime_root))
          and "The Hole" not in json.dumps(media.read_guide(anime_root)))

    # -----------------------------------------------------------------------
    # End commits progress and the guide with TUTOR.md, and pushes
    # -----------------------------------------------------------------------
    end_work = os.path.realpath(tempfile.mkdtemp(prefix="tutor-media-end-"))
    end_origin = os.path.join(end_work, "origin.git")
    end_root = os.path.join(end_work, "Atlas")
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", end_origin],
                   check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", end_root], check=True)
    for args in (("config", "user.email", "t@t"), ("config", "user.name", "t")):
        subprocess.run(["git", "-C", end_root] + list(args), check=True)
    write(os.path.join(end_root, ".gitignore"), "/sessions/\nmaterials/\n.ink/\n")
    git("add", ".gitignore", cwd=end_root)
    git("-c", "commit.gpgsign=false", "commit", "-q", "-m", "seed", cwd=end_root)
    git("remote", "add", "origin", end_origin, cwd=end_root)
    git("push", "-q", "-u", "origin", "main", cwd=end_root)
    code, out = board(["session", "new", "End story"], atlas=end_root, cwd=end_root)
    end_sid = out.splitlines()[0].strip() if out.splitlines() else ""
    end_sess = os.path.join(end_root, "sessions", end_sid)
    check("a fixture session is made for End", code == 0 and bool(end_sid), out)
    code, out = board(["bind", "media/End-Story", "--create", "--medium", "book"],
                      session=end_sess, atlas=end_root, cwd=end_root)
    check("a media subject is made for End", code == 0, out)
    code, out = board(["progress", "media/End-Story", "Book 1"],
                      session=end_sess, atlas=end_root, cwd=end_root)
    check("progress with a space in the position is recorded", code == 0
          and "recorded Book 1" in out, out)
    code, out = board(["guide", "add", "media/End-Story", "Cast", "hero",
                       "--title", "Hero", "--aliases", "The hero",
                       "--body", "A hero.", "--revealed", "Book 1"],
                      session=end_sess, atlas=end_root, cwd=end_root)
    check("a guide entry is added for End", code == 0, out)
    code, out = board(["memo", "Now"], session=end_sess, atlas=end_root,
                      cwd=end_root, stdin="Reading Book 1.\n")
    check("TUTOR.md is written for End", code == 0, out)
    before_end_head = git("rev-parse", "HEAD", cwd=end_root)[1]
    before_origin = git("rev-parse", "main", cwd=end_origin)[1]
    end_branch = git("rev-parse", "refs/heads/session/%s" % end_sid,
                     cwd=end_root)[1]
    code, out = board(["session", "end", end_sid], atlas=end_root, cwd=end_root)
    check("board session end ends it and commits", code == 0 and "ended" in out, out)
    files = sorted(git("show", "--name-only", "--format=", "HEAD",
                       cwd=end_root)[1].split())
    check("End commits TUTOR.md, guide.json and progress.json, and nothing else",
          files == ["media/End-Story/TUTOR.md", "media/End-Story/guide.json",
                    "media/End-Story/progress.json"], (files, out))
    # The session's writes sat on its branch; End merges the branch into
    # main and pushes main. The session's commits are on main beyond the
    # seed (the bound subject's creation, the session's End commit).
    check("the session's commits are on main and pushed to origin/main",
          end_branch != before_end_head
          and int(git("rev-list", "--count", "%s..HEAD" % before_end_head,
                      cwd=end_root)[1])
          == int(git("rev-list", "--count", "%s..%s" % (
              before_end_head, end_branch), cwd=end_root)[1]) + 1
          and git("rev-parse", "HEAD~1", cwd=end_root)[1] == end_branch
          and git("log", "-1", "--format=%s", cwd=end_root)[1]
            == "media/End-Story: session %s ended" % end_sid
          and git("rev-parse", "HEAD", cwd=end_root)[1]
            == git("rev-parse", "main", cwd=end_origin)[1]
          and git("rev-parse", "main", cwd=end_origin)[1] != before_origin
          and "pushed" in out, out)
    check("origin carries the guide, progress and TUTOR.md End committed",
          json.loads(git("show", "main:media/End-Story/progress.json",
                         cwd=end_origin)[1]) == {"positions": ["Book 1"]}
          and "hero" in git("show", "main:media/End-Story/guide.json",
                            cwd=end_origin)[1]
          and "Reading Book 1." in git("show", "main:media/End-Story/TUTOR.md",
                                       cwd=end_origin)[1])
    shutil.rmtree(end_work, ignore_errors=True)

    # End commits map.json alongside TUTOR.md, guide.json and progress.json.
    end2_work = os.path.realpath(tempfile.mkdtemp(prefix="tutor-map-end-"))
    end2_origin = os.path.join(end2_work, "origin.git")
    end2_root = os.path.join(end2_work, "Atlas")
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", end2_origin],
                   check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", end2_root], check=True)
    for args in (("config", "user.email", "t@t"), ("config", "user.name", "t")):
        subprocess.run(["git", "-C", end2_root] + list(args), check=True)
    write(os.path.join(end2_root, ".gitignore"), "/sessions/\nmaterials/\n.ink/\n")
    git("add", ".gitignore", cwd=end2_root)
    git("-c", "commit.gpgsign=false", "commit", "-q", "-m", "seed",
        cwd=end2_root)
    git("remote", "add", "origin", end2_origin, cwd=end2_root)
    git("push", "-q", "-u", "origin", "main", cwd=end2_root)
    code, out = board(["session", "new", "Map end story"], atlas=end2_root,
                      cwd=end2_root)
    end2_sid = out.splitlines()[0].strip() if out.splitlines() else ""
    end2_sess = os.path.join(end2_root, "sessions", end2_sid)
    check("a second fixture session is made for End with a map",
          code == 0 and bool(end2_sid), out)
    code, out = board(["bind", "media/Map-End", "--create", "--medium", "book"],
                      session=end2_sess, atlas=end2_root, cwd=end2_root)
    check("a media subject is made for End with a map", code == 0, out)
    code, out = board(["progress", "media/Map-End", "Book 1"],
                      session=end2_sess, atlas=end2_root, cwd=end2_root)
    check("progress is recorded for End with a map", code == 0, out)
    code, out = board(["guide", "add", "media/Map-End", "Cast", "hero",
                       "--title", "Hero"], session=end2_sess, atlas=end2_root,
                      cwd=end2_root)
    check("a guide entry is added for End with a map", code == 0, out)
    code, out = board(["map", "add-book", "media/Map-End", "mb1",
                       "--title", "Book 1"], session=end2_sess, atlas=end2_root,
                      cwd=end2_root)
    check("a map book is added for End", code == 0, out)
    code, out = board(["map", "add-chapter", "media/Map-End", "mc1",
                       "--book", "mb1", "--title", "Chapter 1"],
                      session=end2_sess, atlas=end2_root, cwd=end2_root)
    check("a map chapter is added for End", code == 0, out)
    code, out = board(["map", "add-bullet", "media/Map-End", "mc1",
                       "--text", "Start."], session=end2_sess, atlas=end2_root,
                      cwd=end2_root)
    check("a map bullet is added for End", code == 0, out)
    code, out = board(["memo", "Now"], session=end2_sess, atlas=end2_root,
                      cwd=end2_root, stdin="Reading Book 1.\n")
    check("TUTOR.md is written for End with a map", code == 0, out)
    code, out = board(["session", "end", end2_sid], atlas=end2_root,
                      cwd=end2_root)
    check("board session end ends it and commits the map",
          code == 0 and "ended" in out, out)
    end2_files = sorted(git("show", "--name-only", "--format=", "HEAD",
                            cwd=end2_root)[1].split())
    check("End commits TUTOR.md, guide.json, progress.json and map.json",
          end2_files == ["media/Map-End/TUTOR.md", "media/Map-End/guide.json",
                         "media/Map-End/map.json",
                         "media/Map-End/progress.json"], (end2_files, out))
    check("origin carries the map End committed",
          "Start." in git("show", "main:media/Map-End/map.json",
                          cwd=end2_origin)[1], out)
    shutil.rmtree(end2_work, ignore_errors=True)
finally:
    for d in (base, trash, xdg):
        shutil.rmtree(d, ignore_errors=True)

print()
if fails:
    print("%d FAILURES" % len(fails))
    sys.exit(1)
print("media subjects: progress, guide, companion method, separation and End")
