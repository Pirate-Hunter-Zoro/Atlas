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

from tutorboard import brief, build, media, mode, sense, sessions, subjects  # noqa: E402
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


def guide_doc(root):
    p = os.path.join(root, "guide.json")
    return json.load(open(p, encoding="utf-8")) if os.path.isfile(p) else None


def progress_doc(root):
    p = os.path.join(root, "progress.json")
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
    manga_root = os.path.join(base, "media", "Story-Manga")
    check("board bind media/Story-Manga --create --medium manga makes and binds it",
          code == 0 and "made media/Story-Manga" in out
          and ("bound %s to media/Story-Manga" % manga_sid) in out, out)
    check("its tutorboard.json holds {name, medium}, with TUTOR.md beside it",
          json.load(open(os.path.join(manga_root, "tutorboard.json")))
          == {"name": "Story-Manga", "medium": "manga"}
          and os.path.isfile(os.path.join(manga_root, "TUTOR.md")))
    check("the creation is one commit of tutorboard.json and TUTOR.md",
          int(git("rev-list", "--count", "HEAD")[1]) == before + 1
          and sorted(git("show", "--name-only", "--format=", "HEAD")[1].split())
          == ["media/Story-Manga/TUTOR.md", "media/Story-Manga/tutorboard.json"])
    check("session.json says media/Story-Manga and the inbox got a non-waking bind line",
          sessions.get(manga_sid, base)["subject"] == "media/Story-Manga")
    bind_lines = [json.loads(l) for l in read(os.path.join(
        manga_sess, "inbox", "messages.jsonl")).splitlines() if l.strip()]
    check("the bind line is non-waking, as a course's is",
          any(x.get("signal") == "bind" and x.get("wake") is False
              and "media/Story-Manga" in x.get("text", "") for x in bind_lines))
    check("the subject is discovered as media with its medium",
          (subjects.find("media/Story-Manga", base) or {}).get("kind") == "media"
          and (subjects.find("media/Story-Manga", base) or {}).get("medium") == "manga")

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
    write(os.path.join(manga_root, "RULES.md"),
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
    check("the media brief never carries TEACHING.md or a write-up requirement",
          "board/TEACHING.md" not in out and "writeup:" not in out
          and "board writeup" not in out, out)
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
    empty_root = os.path.join(base, "media", "Empty-Guide")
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
    filt_root = os.path.join(base, "media", "Filter-Story")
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
    code, out = board(["build", "media/Story-Manga/notes.tex"])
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
    git("add", "media/Old-Story")
    git("-c", "commit.gpgsign=false", "commit", "-q", "-m",
        "media/Old-Story: fixture")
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
    anime_root = os.path.join(base, "media", "Story-Anime")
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
    code, out = board(["session", "end", end_sid], atlas=end_root, cwd=end_root)
    check("board session end ends it and commits", code == 0 and "ended" in out, out)
    files = sorted(git("show", "--name-only", "--format=", "HEAD",
                       cwd=end_root)[1].split())
    check("End commits TUTOR.md, guide.json and progress.json, and nothing else",
          files == ["media/End-Story/TUTOR.md", "media/End-Story/guide.json",
                    "media/End-Story/progress.json"], (files, out))
    check("the commit is one, and it is pushed to origin/main",
          git("rev-list", "--count", "%s..HEAD" % before_end_head, cwd=end_root)[1] == "1"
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
finally:
    for d in (base, trash, xdg):
        shutil.rmtree(d, ignore_errors=True)

print()
if fails:
    print("%d FAILURES" % len(fails))
    sys.exit(1)
print("media subjects: progress, guide, companion method, separation and End")
