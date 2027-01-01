#!/usr/bin/env python3
"""Project subjects' blueprint store, its CLI, the brief block and End.

Everything runs in a temp Atlas (`TUTORBOARD_COURSES`), never the real tree.
The blueprint is a project subject's tracked `blueprint.json`: components,
relations, parts, part_relations, append-only progress, next and current.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
REPO = os.path.dirname(ROOT)
BOARD = os.path.join(ROOT, "bin", "board")
sys.path.insert(0, ROOT)

base = os.path.realpath(tempfile.mkdtemp(prefix="tutor-blueprint-"))
trash = os.path.realpath(tempfile.mkdtemp(prefix="tutor-blueprint-trash-"))
xdg = os.path.realpath(tempfile.mkdtemp(prefix="tutor-blueprint-xdg-"))
bad_base = os.path.realpath(tempfile.mkdtemp(prefix="tutor-blueprint-bad-"))
os.environ["TUTORBOARD_COURSES"] = base
os.environ["TUTORBOARD_TRASH"] = trash
os.environ["XDG_CONFIG_HOME"] = xdg
os.environ["BOARD_STATE_DIR"] = os.path.join(xdg, "state")
os.environ.pop("TUTORBOARD_SESSION", None)
os.environ.pop("TUTORBOARD_TURN", None)
for k, v in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@t"),
             ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@t")):
    os.environ[k] = v

from tutorboard import blueprint, brief, sessions, subjects          # noqa: E402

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


def bp_path(root):
    return os.path.join(root, "blueprint.json")


def bp_raw(root):
    if not os.path.isfile(bp_path(root)):
        return None
    return read(bp_path(root))


def bp_doc(root):
    if not os.path.isfile(bp_path(root)):
        return None
    return json.load(open(bp_path(root), encoding="utf-8"))


def refused(fn):
    try:
        fn()
    except ValueError as exc:
        return str(exc)
    return ""


EMPTY = {"components": [], "relations": [], "parts": [], "part_relations": [],
         "progress": [], "next": None, "current": None, "overview": None}
TOP_KEYS = list(EMPTY)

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
    rec, ok, said = subjects.create("media/Story-Manga", base=base, medium="manga")
    check("the fixture media subject is made", ok, said)
    course_root = os.path.join(base, "courses", "Topology")
    media_root = os.path.join(base, "media", "Story-Manga")
    project_sid = sessions.new("App work", base=base)["id"]
    sessions.bind(project_sid, "projects/App", base=base)
    project_sess = sessions.path(project_sid, base)
    from tutorboard import sessionbranch
    project_root = os.path.join(
        sessionbranch.workspace(project_sid, base)["root"], "projects", "App")

    # -----------------------------------------------------------------------
    # direct store API on its own project
    # -----------------------------------------------------------------------
    rec, ok, said = subjects.create("projects/Direct", base=base)
    check("the direct fixture project is made", ok, said)
    direct_root = os.path.join(base, "projects", "Direct")

    check("identify returns the real project root",
          blueprint.identify(direct_root) == os.path.realpath(direct_root))
    check("identify refuses a course",
          "not a project subject" in refused(lambda: blueprint.identify(course_root)))
    check("identify refuses a media subject",
          "not a project subject" in refused(lambda: blueprint.identify(media_root)))
    check("identify refuses a missing directory",
          "not a directory" in refused(
              lambda: blueprint.identify(os.path.join(base, "projects", "Nope"))))

    # malformed/missing tutorboard.json fixtures in their own tree
    for slug, card in (
            ("Broken", "{not json"),
            ("NoName", '{"name": "  "}'),
            ("NotObj", "[1, 2]")):
        write(os.path.join(bad_base, "projects", slug, "tutorboard.json"), card)
        write(os.path.join(bad_base, "projects", slug, "TUTOR.md"), "# Tutor\n")
    os.makedirs(os.path.join(bad_base, "projects", "NoCfg"), exist_ok=True)
    for slug, needle in (("Broken", "not valid JSON"),
                         ("NoName", "names no subject"),
                         ("NotObj", "must be a JSON object"),
                         ("NoCfg", "no tutorboard.json")):
        err = refused(lambda slug=slug: blueprint.identify(
            os.path.join(bad_base, "projects", slug)))
        check("identify refuses a %s tutorboard.json" % slug, needle in err, err)

    check("read_blueprint on an empty project returns all eight keys empty",
          blueprint.read_blueprint(direct_root) == EMPTY
          and list(blueprint.read_blueprint(direct_root)) == TOP_KEYS)
    check("read_blueprint refuses a course",
          "not a project subject" in refused(
              lambda: blueprint.read_blueprint(course_root)))
    check("read_blueprint refuses a media subject",
          "not a project subject" in refused(
              lambda: blueprint.read_blueprint(media_root)))

    doc = blueprint.add_component(direct_root, "one", "One", "kind", "Summary.")
    check("add_component returns the new stored dict",
          doc["components"] == [{"id": "one", "name": "One", "kind": "kind",
                                 "summary": "Summary.", "status": "planned"}]
          and list(doc["components"][0]) == ["id", "name", "kind", "summary",
                                             "status"]
          and bp_doc(direct_root) == doc)
    check("add_component refuses a duplicate id directly",
          "already exists" in refused(lambda: blueprint.add_component(
              direct_root, "one", "Two", "k", "s")))
    check("add_component refuses a bad id directly",
          "must match" in refused(lambda: blueprint.add_component(
              direct_root, "Bad_ID", "N", "k", "s")))
    check("add_component refuses a newline in a single-line field directly",
          "one line" in refused(lambda: blueprint.add_component(
              direct_root, "x", "Bad\nname", "k", "s")))
    check("add_component refuses an over-cap field directly",
          "at most 40" in refused(lambda: blueprint.add_component(
              direct_root, "x", "N", "k" * 41, "s")))
    check("add_component refuses a bad status directly",
          "not one of" in refused(lambda: blueprint.add_component(
              direct_root, "x", "N", "k", "s", status="finished")))
    blueprint.add_component(direct_root, "two", "Two", "k", "S.", status="done")

    doc = blueprint.update_component(direct_root, "one", name="Uno")
    check("update_component changes only the passed field",
          doc["components"][0]["name"] == "Uno"
          and doc["components"][0]["status"] == "planned"
          and doc["components"][0]["kind"] == "kind")
    check("update_component refuses no fields directly",
          "name at least one" in refused(
              lambda: blueprint.update_component(direct_root, "one")))
    check("update_component refuses an unknown id directly",
          "no component" in refused(
              lambda: blueprint.update_component(direct_root, "ghost",
                                                 name="X")))

    check("add_relation refuses a self-link directly",
          "cannot link a component to itself" in refused(
              lambda: blueprint.add_relation(direct_root, "r", "one", "one",
                                             "L", "E")))
    check("add_relation refuses an unknown endpoint directly",
          "names no component" in refused(
              lambda: blueprint.add_relation(direct_root, "r", "one", "ghost",
                                             "L", "E")))
    doc = blueprint.add_relation(direct_root, "r", "one", "two", "L", "E.")
    check("add_relation stores from/to/label/explanation",
          doc["relations"] == [{"id": "r", "from": "one", "to": "two",
                                "label": "L", "explanation": "E."}])
    check("update_relation re-validates against a self-link",
          "cannot link a component to itself" in refused(
              lambda: blueprint.update_relation(direct_root, "r", to="one")))
    check("update_relation refuses an unknown relation",
          "no relation" in refused(
              lambda: blueprint.update_relation(direct_root, "nope",
                                                label="X")))

    doc = blueprint.add_part(direct_root, "p", "one", "P", "m", "Part.")
    blueprint.add_part(direct_root, "q", "one", "Q", "m", "Part.")
    blueprint.add_part(direct_root, "z", "two", "Z", "m", "Part.")
    check("add_part stores its component and defaults to planned",
          doc["parts"][0] == {"id": "p", "component": "one", "name": "P",
                              "kind": "m", "summary": "Part.",
                              "status": "planned"})
    check("add_part refuses an unknown component directly",
          "names no component" in refused(
              lambda: blueprint.add_part(direct_root, "n", "ghost", "N", "m",
                                         "s")))
    check("add_part refuses a duplicate id directly",
          "already exists" in refused(
              lambda: blueprint.add_part(direct_root, "p", "one", "N", "m",
                                         "s")))
    check("add_part_relation refuses a cross-component relation directly",
          "same component" in refused(lambda: blueprint.add_part_relation(
              direct_root, "pr", "p", "z", "L", "E")))
    check("add_part_relation refuses a self-link directly",
          "cannot link a part to itself" in refused(
              lambda: blueprint.add_part_relation(direct_root, "pr", "p", "p",
                                                  "L", "E")))
    doc = blueprint.add_part_relation(direct_root, "pr", "p", "q", "L", "E.")
    check("add_part_relation stores the relation",
          doc["part_relations"] == [{"id": "pr", "from": "p", "to": "q",
                                     "label": "L", "explanation": "E."}])

    doc = blueprint.add_progress(direct_root, "one", "First.")
    doc = blueprint.add_progress(direct_root, "two", "Second.")
    check("add_progress assigns strictly ascending seq from 1",
          doc["progress"] == [{"seq": 1, "component": "one", "text": "First."},
                              {"seq": 2, "component": "two", "text": "Second."}])
    check("add_progress refuses an unknown component directly",
          "names no component" in refused(
              lambda: blueprint.add_progress(direct_root, "ghost", "x")))
    blueprint.update_component(direct_root, "one", status="done")
    check("update_component preserves every progress entry",
          blueprint.read_blueprint(direct_root)["progress"]
          == [{"seq": 1, "component": "one", "text": "First."},
              {"seq": 2, "component": "two", "text": "Second."}])
    check("there is no function that edits or drops progress",
          not any(hasattr(blueprint, n) for n in (
              "edit_progress", "drop_progress", "remove_progress",
              "update_progress", "delete_progress")))

    doc = blueprint.set_next(direct_root, "one", "Do next.")
    check("set_next sets the master recommendation",
          doc["next"] == {"component": "one", "text": "Do next."})
    check("set_next refuses an unknown component directly",
          "names no component" in refused(
              lambda: blueprint.set_next(direct_root, "ghost", "x")))
    check("clear_next clears next",
          blueprint.clear_next(direct_root)["next"] is None
          and blueprint.read_blueprint(direct_root)["next"] is None)
    doc = blueprint.enter(direct_root, "one")
    check("enter sets current", doc["current"] == "one")
    check("enter refuses an unknown component directly",
          "names no component" in refused(
              lambda: blueprint.enter(direct_root, "ghost")))
    check("leave clears current", blueprint.leave(direct_root)["current"] is None)
    check("leave refuses when current is already unset",
          "already unset" in refused(lambda: blueprint.leave(direct_root)))
    check("no store result carries a filesystem path",
          base not in json.dumps(blueprint.read_blueprint(direct_root))
          and direct_root not in json.dumps(
              blueprint.read_blueprint(direct_root)))
    raw_direct = bp_doc(direct_root)
    check("the stored file has the fixed top-level key order",
          list(raw_direct) == TOP_KEYS
          and read(bp_path(direct_root)).endswith("\n"))

    # -----------------------------------------------------------------------
    # CLI: list on an empty store, usage and subject refusals
    # -----------------------------------------------------------------------
    code, out = board(["blueprint", "list", "projects/App", "--json"],
                      session=project_sess)
    check("board blueprint list --json on an empty project prints the empty store",
          code == 0 and json.loads(out) == EMPTY, out)
    check("and carries no filesystem path", base not in out and project_root not in out)
    code, out = board(["blueprint", "list", "projects/App"], session=project_sess)
    check("board blueprint list prints a readable empty summary",
          code == 0 and "projects/App: project blueprint" in out
          and "current: none" in out and "next: none" in out, out)

    for label, args, why, code_want in [
        ("list refuses an unknown subject",
         ["blueprint", "list", "projects/NoSuch"], "no subject", 1),
        ("list refuses a course",
         ["blueprint", "list", "courses/Topology"], "not a project subject", 1),
        ("list refuses a media subject",
         ["blueprint", "list", "media/Story-Manga"], "not a project subject", 1),
        ("list refuses an unknown option",
         ["blueprint", "list", "projects/App", "--bogus"], "unknown option", 2),
        ("list refuses an extra positional",
         ["blueprint", "list", "projects/App", "extra"], "usage", 2),
        ("list refuses a missing subject",
         ["blueprint", "list"], "usage", 2),
        ("blueprint refuses a missing subcommand",
         ["blueprint"], "usage", 2),
        ("blueprint refuses an unknown subcommand",
         ["blueprint", "add", "projects/App"], "usage", 2),
    ]:
        code, out = board(args, session=project_sess)
        check(label, code == code_want and why in out
              and out.startswith("board blueprint:"), out)

    code, out = board(["blueprint", "--help"])
    check("board blueprint --help prints its docstring",
          code == 0 and "board blueprint" in out
          and "add-progress" in out and "set-next" in out, out)

    # -----------------------------------------------------------------------
    # CLI: add components and update components
    # -----------------------------------------------------------------------
    code, out = board(["blueprint", "add-component", "projects/App", "core",
                       "--name", "Core", "--kind", "service",
                       "--summary", "The core."], session=project_sess)
    check("board blueprint add-component adds a planned component",
          code == 0 and "added component core" in out, out)
    code, out = board(["blueprint", "add-component", "projects/App", "api",
                       "--name", "API", "--kind", "interface",
                       "--summary", "Public surface.\nSecond line.",
                       "--status", "active"], session=project_sess)
    check("add-component accepts a multi-line summary and --status active",
          code == 0, out)
    code, out = board(["blueprint", "add-component", "projects/App", "db",
                       "--name", "Store", "--kind", "database",
                       "--summary", "Keeps state.", "--status", "done"],
                      session=project_sess)
    check("add-component accepts --status done", code == 0, out)
    doc = bp_doc(project_root)
    check("the stored components are normalized in fixed key order",
          doc["components"] == [
              {"id": "core", "name": "Core", "kind": "service",
               "summary": "The core.", "status": "planned"},
              {"id": "api", "name": "API", "kind": "interface",
               "summary": "Public surface.\nSecond line.", "status": "active"},
              {"id": "db", "name": "Store", "kind": "database",
               "summary": "Keeps state.", "status": "done"}]
          and list(doc["components"][0]) == ["id", "name", "kind", "summary",
                                             "status"]
          and list(doc) == TOP_KEYS, doc)

    before = bp_raw(project_root)
    for label, args, why, code_want in [
        ("add-component refuses a duplicate id",
         ["blueprint", "add-component", "projects/App", "core", "--name", "Dup",
          "--kind", "k", "--summary", "s"], "already exists", 1),
        ("add-component refuses a malformed id",
         ["blueprint", "add-component", "projects/App", "Bad_ID", "--name", "N",
          "--kind", "k", "--summary", "s"], "must match", 1),
        ("add-component refuses an id longer than 64 characters",
         ["blueprint", "add-component", "projects/App", "a" * 65, "--name", "N",
          "--kind", "k", "--summary", "s"], "must match", 1),
        ("add-component refuses a missing required flag",
         ["blueprint", "add-component", "projects/App", "n1", "--name", "N",
          "--summary", "s"], "--kind is required", 2),
        ("add-component refuses a missing value at the end",
         ["blueprint", "add-component", "projects/App", "n2", "--name", "N",
          "--kind", "k", "--summary"], "needs a value", 2),
        ("add-component refuses an option-shaped value",
         ["blueprint", "add-component", "projects/App", "n3", "--name", "N",
          "--kind", "k", "--summary", "s", "--status", "--done"],
         "needs a value", 2),
        ("add-component refuses an unknown option",
         ["blueprint", "add-component", "projects/App", "n4", "--name", "N",
          "--kind", "k", "--summary", "s", "--bogus", "x"],
         "unknown option", 2),
        ("add-component refuses --json (list only)",
         ["blueprint", "add-component", "projects/App", "n5", "--name", "N",
          "--kind", "k", "--summary", "s", "--json"], "unknown option", 2),
        ("add-component refuses a bad status",
         ["blueprint", "add-component", "projects/App", "n6", "--name", "N",
          "--kind", "k", "--summary", "s", "--status", "finished"],
         "not one of", 1),
        ("add-component refuses an over-cap name",
         ["blueprint", "add-component", "projects/App", "n7", "--name", "N" * 81,
          "--kind", "k", "--summary", "s"], "at most 80", 1),
        ("add-component refuses an over-cap kind",
         ["blueprint", "add-component", "projects/App", "n8", "--name", "N",
          "--kind", "k" * 41, "--summary", "s"], "at most 40", 1),
        ("add-component refuses an over-cap summary",
         ["blueprint", "add-component", "projects/App", "n9", "--name", "N",
          "--kind", "k", "--summary", "s" * 401], "at most 400", 1),
        ("add-component refuses a newline in a name",
         ["blueprint", "add-component", "projects/App", "n10", "--name",
          "Bad\nname", "--kind", "k", "--summary", "s"], "one line", 1),
        ("add-component refuses a newline in a kind",
         ["blueprint", "add-component", "projects/App", "n11", "--name", "N",
          "--kind", "bad\nkind", "--summary", "s"], "one line", 1),
        ("add-component refuses an empty name",
         ["blueprint", "add-component", "projects/App", "n12", "--name", "  ",
          "--kind", "k", "--summary", "s"], "cannot be empty", 1),
        ("add-component refuses extra positionals",
         ["blueprint", "add-component", "projects/App", "n13", "extra",
          "--name", "N", "--kind", "k", "--summary", "s"], "expected 2", 2),
        ("add-component refuses a course subject",
         ["blueprint", "add-component", "courses/Topology", "c1", "--name",
          "N", "--kind", "k", "--summary", "s"], "not a project subject", 1),
        ("add-component refuses a media subject",
         ["blueprint", "add-component", "media/Story-Manga", "c1", "--name",
          "N", "--kind", "k", "--summary", "s"], "not a project subject", 1),
        ("add-component refuses an unknown subject",
         ["blueprint", "add-component", "projects/NoSuch", "c1", "--name",
          "N", "--kind", "k", "--summary", "s"], "no subject", 1),
    ]:
        code, out = board(args, session=project_sess)
        check(label, code == code_want and why in out
              and out.startswith("board blueprint:"), out)
    check("none of the add-component refusals changed blueprint.json",
          bp_raw(project_root) == before)

    # -----------------------------------------------------------------------
    # CLI: append-only progress
    # -----------------------------------------------------------------------
    code, out = board(["blueprint", "add-progress", "projects/App",
                       "--component", "core", "--text", "Core in place."],
                      session=project_sess)
    check("add-progress records #1", code == 0
          and "recorded progress #1 for core" in out, out)
    code, out = board(["blueprint", "add-progress", "projects/App",
                       "--component", "api", "--text",
                       "Line one.\nLine two."], session=project_sess)
    check("add-progress appends #2 and preserves #1", code == 0
          and "recorded progress #2 for api" in out, out)
    doc = bp_doc(project_root)
    check("progress entries carry ascending seq and trimmed multi-line text",
          doc["progress"] == [
              {"seq": 1, "component": "core", "text": "Core in place."},
              {"seq": 2, "component": "api",
               "text": "Line one.\nLine two."}], doc["progress"])
    before = bp_raw(project_root)
    for label, args, why, code_want in [
        ("add-progress refuses an unknown component",
         ["blueprint", "add-progress", "projects/App", "--component", "ghost",
          "--text", "x"], "names no component", 1),
        ("add-progress refuses a malformed component id",
         ["blueprint", "add-progress", "projects/App", "--component", "Bad_ID",
          "--text", "x"], "must match", 1),
        ("add-progress refuses empty text",
         ["blueprint", "add-progress", "projects/App", "--component", "core",
          "--text", "   "], "cannot be empty", 1),
        ("add-progress refuses over-cap text",
         ["blueprint", "add-progress", "projects/App", "--component", "core",
          "--text", "x" * 401], "at most 400", 1),
        ("add-progress refuses a missing --component",
         ["blueprint", "add-progress", "projects/App", "--text", "x"],
         "--component is required", 2),
        ("add-progress refuses a missing --text",
         ["blueprint", "add-progress", "projects/App", "--component", "core"],
         "--text is required", 2),
        ("add-progress refuses an option-shaped value",
         ["blueprint", "add-progress", "projects/App", "--component", "core",
          "--text", "--nope"], "needs a value", 2),
        ("add-progress refuses an edit flag",
         ["blueprint", "add-progress", "projects/App", "--component", "core",
          "--text", "x", "--edit"], "unknown option", 2),
        ("add-progress refuses a drop flag",
         ["blueprint", "add-progress", "projects/App", "--component", "core",
          "--text", "x", "--drop"], "unknown option", 2),
        ("add-progress refuses extra positionals",
         ["blueprint", "add-progress", "projects/App", "extra", "--component",
          "core", "--text", "x"], "expected 1", 2),
        ("add-progress refuses a course subject",
         ["blueprint", "add-progress", "courses/Topology", "--component", "c",
          "--text", "x"], "not a project subject", 1),
        ("edit-progress is not a command",
         ["blueprint", "edit-progress", "projects/App", "--component", "core",
          "--text", "x"], "usage", 2),
        ("drop-progress is not a command",
         ["blueprint", "drop-progress", "projects/App", "--component", "core"],
         "usage", 2),
        ("remove-progress is not a command",
         ["blueprint", "remove-progress", "projects/App", "--component", "core"],
         "usage", 2),
        ("update-progress is not a command",
         ["blueprint", "update-progress", "projects/App", "--component", "core",
          "--text", "x"], "usage", 2),
    ]:
        code, out = board(args, session=project_sess)
        check(label, code == code_want and why in out
              and out.startswith("board blueprint:"), out)
    check("none of the progress refusals changed blueprint.json",
          bp_raw(project_root) == before)

    # -----------------------------------------------------------------------
    # CLI: update components (progress and other fields preserved)
    # -----------------------------------------------------------------------
    code, out = board(["blueprint", "update-component", "projects/App", "core",
                       "--name", "Core kernel", "--status", "active"],
                      session=project_sess)
    check("update-component changes only the passed fields", code == 0, out)
    doc = bp_doc(project_root)
    check("the updated component keeps its kind and summary and keeps progress",
          doc["components"][0] == {
              "id": "core", "name": "Core kernel", "kind": "service",
              "summary": "The core.", "status": "active"}
          and doc["progress"] == [
              {"seq": 1, "component": "core", "text": "Core in place."},
              {"seq": 2, "component": "api",
               "text": "Line one.\nLine two."}], (doc["components"][0],
                                                 doc["progress"]))
    before = bp_raw(project_root)
    for label, args, why, code_want in [
        ("update-component refuses no field flags",
         ["blueprint", "update-component", "projects/App", "core"],
         "name a field", 2),
        ("update-component refuses an unknown id",
         ["blueprint", "update-component", "projects/App", "ghost",
          "--name", "X"], "no component", 1),
        ("update-component refuses a malformed id",
         ["blueprint", "update-component", "projects/App", "Bad_ID",
          "--name", "X"], "must match", 1),
        ("update-component refuses a bad status",
         ["blueprint", "update-component", "projects/App", "core",
          "--status", "finished"], "not one of", 1),
        ("update-component refuses a newline in a name",
         ["blueprint", "update-component", "projects/App", "core",
          "--name", "Bad\nname"], "one line", 1),
        ("update-component refuses an over-cap summary",
         ["blueprint", "update-component", "projects/App", "core",
          "--summary", "x" * 401], "at most 400", 1),
        ("update-component refuses an unknown option",
         ["blueprint", "update-component", "projects/App", "core",
          "--bogus", "x"], "unknown option", 2),
        ("update-component refuses a missing value",
         ["blueprint", "update-component", "projects/App", "core", "--name"],
         "needs a value", 2),
        ("update-component refuses a course subject",
         ["blueprint", "update-component", "courses/Topology", "core",
          "--name", "X"], "not a project subject", 1),
    ]:
        code, out = board(args, session=project_sess)
        check(label, code == code_want and why in out
              and out.startswith("board blueprint:"), out)
    check("none of the update-component refusals changed blueprint.json",
          bp_raw(project_root) == before)

    # -----------------------------------------------------------------------
    # CLI: relations
    # -----------------------------------------------------------------------
    code, out = board(["blueprint", "add-relation", "projects/App", "link1",
                       "--from", "core", "--to", "api", "--label", "calls",
                       "--explanation", "Core calls the API."],
                      session=project_sess)
    check("add-relation adds a relation between two components",
          code == 0 and "added relation link1" in out, out)
    code, out = board(["blueprint", "add-relation", "projects/App", "link2",
                       "--from", "api", "--to", "db", "--label", "writes",
                       "--explanation", "API writes to the store."],
                      session=project_sess)
    check("add-relation adds a second relation", code == 0, out)
    doc = bp_doc(project_root)
    check("relations are stored in fixed key order",
          doc["relations"] == [
              {"id": "link1", "from": "core", "to": "api", "label": "calls",
               "explanation": "Core calls the API."},
              {"id": "link2", "from": "api", "to": "db", "label": "writes",
               "explanation": "API writes to the store."}]
          and list(doc["relations"][0]) == ["id", "from", "to", "label",
                                            "explanation"])
    before = bp_raw(project_root)
    for label, args, why, code_want in [
        ("add-relation refuses a duplicate id",
         ["blueprint", "add-relation", "projects/App", "link1", "--from",
          "core", "--to", "api", "--label", "L", "--explanation", "E"],
         "already exists", 1),
        ("add-relation refuses a self-link",
         ["blueprint", "add-relation", "projects/App", "link3", "--from",
          "core", "--to", "core", "--label", "L", "--explanation", "E"],
         "cannot link a component to itself", 1),
        ("add-relation refuses an unknown from",
         ["blueprint", "add-relation", "projects/App", "link3", "--from",
          "ghost", "--to", "api", "--label", "L", "--explanation", "E"],
         "names no component", 1),
        ("add-relation refuses an unknown to",
         ["blueprint", "add-relation", "projects/App", "link3", "--from",
          "core", "--to", "ghost", "--label", "L", "--explanation", "E"],
         "names no component", 1),
        ("add-relation refuses a malformed relation id",
         ["blueprint", "add-relation", "projects/App", "Bad_ID", "--from",
          "core", "--to", "api", "--label", "L", "--explanation", "E"],
         "must match", 1),
        ("add-relation refuses a malformed endpoint id",
         ["blueprint", "add-relation", "projects/App", "link3", "--from",
          "Bad_ID", "--to", "api", "--label", "L", "--explanation", "E"],
         "must match", 1),
        ("add-relation refuses an over-cap label",
         ["blueprint", "add-relation", "projects/App", "link3", "--from",
          "core", "--to", "api", "--label", "L" * 81, "--explanation", "E"],
         "at most 80", 1),
        ("add-relation refuses an over-cap explanation",
         ["blueprint", "add-relation", "projects/App", "link3", "--from",
          "core", "--to", "api", "--label", "L", "--explanation", "E" * 801],
         "at most 800", 1),
        ("add-relation refuses a newline in a label",
         ["blueprint", "add-relation", "projects/App", "link3", "--from",
          "core", "--to", "api", "--label", "a\nb", "--explanation", "E"],
         "one line", 1),
        ("add-relation refuses an empty explanation",
         ["blueprint", "add-relation", "projects/App", "link3", "--from",
          "core", "--to", "api", "--label", "L", "--explanation", "  "],
         "cannot be empty", 1),
        ("add-relation refuses a missing required flag",
         ["blueprint", "add-relation", "projects/App", "link3", "--to", "api",
          "--label", "L", "--explanation", "E"], "--from is required", 2),
        ("add-relation refuses an unknown option",
         ["blueprint", "add-relation", "projects/App", "link3", "--from",
          "core", "--to", "api", "--label", "L", "--explanation", "E",
          "--bogus", "x"], "unknown option", 2),
        ("add-relation refuses extra positionals",
         ["blueprint", "add-relation", "projects/App", "link3", "extra",
          "--from", "core", "--to", "api", "--label", "L", "--explanation",
          "E"], "expected 2", 2),
        ("add-relation refuses a course subject",
         ["blueprint", "add-relation", "courses/Topology", "r", "--from",
          "a", "--to", "b", "--label", "L", "--explanation", "E"],
         "not a project subject", 1),
    ]:
        code, out = board(args, session=project_sess)
        check(label, code == code_want and why in out
              and out.startswith("board blueprint:"), out)
    check("none of the add-relation refusals changed blueprint.json",
          bp_raw(project_root) == before)

    code, out = board(["blueprint", "update-relation", "projects/App", "link1",
                       "--label", "calls out", "--explanation",
                       "Core calls the API.\nSecond line."],
                      session=project_sess)
    check("update-relation changes only passed label/explanation",
          code == 0, out)
    doc = bp_doc(project_root)
    check("link1 keeps its endpoints and takes multi-line explanation",
          doc["relations"][0] == {
              "id": "link1", "from": "core", "to": "api", "label": "calls out",
              "explanation": "Core calls the API.\nSecond line."},
          doc["relations"][0])
    code, out = board(["blueprint", "update-relation", "projects/App", "link2",
                       "--from", "core"], session=project_sess)
    check("update-relation accepts a new endpoint", code == 0
          and bp_doc(project_root)["relations"][1]["from"] == "core"
          and bp_doc(project_root)["relations"][1]["to"] == "db", out)
    before = bp_raw(project_root)
    for label, args, why, code_want in [
        ("update-relation refuses no field flags",
         ["blueprint", "update-relation", "projects/App", "link1"],
         "name a field", 2),
        ("update-relation refuses an unknown relation",
         ["blueprint", "update-relation", "projects/App", "nope",
          "--label", "X"], "no relation", 1),
        ("update-relation refuses a self-link when endpoints collide",
         ["blueprint", "update-relation", "projects/App", "link2",
          "--to", "core"], "cannot link a component to itself", 1),
        ("update-relation refuses an unknown endpoint",
         ["blueprint", "update-relation", "projects/App", "link1",
          "--to", "ghost"], "names no component", 1),
        ("update-relation refuses a newline in a label",
         ["blueprint", "update-relation", "projects/App", "link1",
          "--label", "a\nb"], "one line", 1),
        ("update-relation refuses an over-cap label",
         ["blueprint", "update-relation", "projects/App", "link1",
          "--label", "L" * 81], "at most 80", 1),
        ("update-relation refuses an unknown option",
         ["blueprint", "update-relation", "projects/App", "link1",
          "--bogus", "x"], "unknown option", 2),
        ("update-relation refuses a missing value",
         ["blueprint", "update-relation", "projects/App", "link1",
          "--label"], "needs a value", 2),
        ("update-relation refuses a course subject",
         ["blueprint", "update-relation", "courses/Topology", "link1",
          "--label", "X"], "not a project subject", 1),
    ]:
        code, out = board(args, session=project_sess)
        check(label, code == code_want and why in out
              and out.startswith("board blueprint:"), out)
    check("none of the update-relation refusals changed blueprint.json",
          bp_raw(project_root) == before)
    check("relation updates preserved progress",
          bp_doc(project_root)["progress"] == [
              {"seq": 1, "component": "core", "text": "Core in place."},
              {"seq": 2, "component": "api",
               "text": "Line one.\nLine two."}])

    # -----------------------------------------------------------------------
    # CLI: parts and update-part
    # -----------------------------------------------------------------------
    code, out = board(["blueprint", "add-part", "projects/App", "parser",
                       "--component", "core", "--name", "Parser",
                       "--kind", "module", "--summary", "Parses input."],
                      session=project_sess)
    check("add-part adds a planned part under a component", code == 0, out)
    code, out = board(["blueprint", "add-part", "projects/App", "lexer",
                       "--component", "core", "--name", "Lexer",
                       "--kind", "module", "--summary", "Splits tokens.",
                       "--status", "active"], session=project_sess)
    check("add-part accepts --status active", code == 0, out)
    code, out = board(["blueprint", "add-part", "projects/App", "store",
                       "--component", "api", "--name", "Store",
                       "--kind", "class", "--summary", "Holds state.",
                       "--status", "done"], session=project_sess)
    check("add-part accepts a part in another component", code == 0, out)
    doc = bp_doc(project_root)
    check("parts are stored in fixed key order",
          doc["parts"] == [
              {"id": "parser", "component": "core", "name": "Parser",
               "kind": "module", "summary": "Parses input.",
               "status": "planned"},
              {"id": "lexer", "component": "core", "name": "Lexer",
               "kind": "module", "summary": "Splits tokens.",
               "status": "active"},
              {"id": "store", "component": "api", "name": "Store",
               "kind": "class", "summary": "Holds state.", "status": "done"}]
          and list(doc["parts"][0]) == ["id", "component", "name", "kind",
                                        "summary", "status"], doc["parts"])
    before = bp_raw(project_root)
    for label, args, why, code_want in [
        ("add-part refuses a duplicate id",
         ["blueprint", "add-part", "projects/App", "parser", "--component",
          "core", "--name", "N", "--kind", "k", "--summary", "s"],
         "already exists", 1),
        ("add-part refuses an unknown component",
         ["blueprint", "add-part", "projects/App", "p2", "--component", "ghost",
          "--name", "N", "--kind", "k", "--summary", "s"],
         "names no component", 1),
        ("add-part refuses a malformed id",
         ["blueprint", "add-part", "projects/App", "Bad_ID", "--component",
          "core", "--name", "N", "--kind", "k", "--summary", "s"],
         "must match", 1),
        ("add-part refuses a bad status",
         ["blueprint", "add-part", "projects/App", "p2", "--component", "core",
          "--name", "N", "--kind", "k", "--summary", "s", "--status", "bad"],
         "not one of", 1),
        ("add-part refuses an over-cap name",
         ["blueprint", "add-part", "projects/App", "p2", "--component", "core",
          "--name", "N" * 81, "--kind", "k", "--summary", "s"],
         "at most 80", 1),
        ("add-part refuses an over-cap kind",
         ["blueprint", "add-part", "projects/App", "p2", "--component", "core",
          "--name", "N", "--kind", "k" * 41, "--summary", "s"],
         "at most 40", 1),
        ("add-part refuses an over-cap summary",
         ["blueprint", "add-part", "projects/App", "p2", "--component", "core",
          "--name", "N", "--kind", "k", "--summary", "s" * 401],
         "at most 400", 1),
        ("add-part refuses a newline in a name",
         ["blueprint", "add-part", "projects/App", "p2", "--component", "core",
          "--name", "a\nb", "--kind", "k", "--summary", "s"], "one line", 1),
        ("add-part refuses a newline in a kind",
         ["blueprint", "add-part", "projects/App", "p2", "--component", "core",
          "--name", "N", "--kind", "a\nb", "--summary", "s"], "one line", 1),
        ("add-part refuses a missing required flag",
         ["blueprint", "add-part", "projects/App", "p2", "--name", "N",
          "--kind", "k", "--summary", "s"], "--component is required", 2),
        ("add-part refuses an unknown option",
         ["blueprint", "add-part", "projects/App", "p2", "--component", "core",
          "--name", "N", "--kind", "k", "--summary", "s", "--bogus", "x"],
         "unknown option", 2),
        ("add-part refuses extra positionals",
         ["blueprint", "add-part", "projects/App", "p2", "extra",
          "--component", "core", "--name", "N", "--kind", "k", "--summary",
          "s"], "expected 2", 2),
        ("add-part refuses a course subject",
         ["blueprint", "add-part", "courses/Topology", "p2", "--component",
          "c", "--name", "N", "--kind", "k", "--summary", "s"],
         "not a project subject", 1),
    ]:
        code, out = board(args, session=project_sess)
        check(label, code == code_want and why in out
              and out.startswith("board blueprint:"), out)
    check("none of the add-part refusals changed blueprint.json",
          bp_raw(project_root) == before)

    code, out = board(["blueprint", "update-part", "projects/App", "lexer",
                       "--summary", "Splits input into tokens.\nSecond line.",
                       "--status", "done"], session=project_sess)
    check("update-part changes only the passed fields", code == 0, out)
    doc = bp_doc(project_root)
    check("lexer keeps its component and name and takes the new summary/status",
          doc["parts"][1] == {
              "id": "lexer", "component": "core", "name": "Lexer",
              "kind": "module",
              "summary": "Splits input into tokens.\nSecond line.",
              "status": "done"}
          and doc["parts"][0]["status"] == "planned", doc["parts"])
    before = bp_raw(project_root)
    for label, args, why, code_want in [
        ("update-part refuses no field flags",
         ["blueprint", "update-part", "projects/App", "lexer"],
         "name a field", 2),
        ("update-part refuses an unknown part",
         ["blueprint", "update-part", "projects/App", "ghost", "--name", "X"],
         "no part", 1),
        ("update-part refuses a malformed id",
         ["blueprint", "update-part", "projects/App", "Bad_ID", "--name", "X"],
         "must match", 1),
        ("update-part refuses a bad status",
         ["blueprint", "update-part", "projects/App", "lexer",
          "--status", "bad"], "not one of", 1),
        ("update-part refuses a newline in a name",
         ["blueprint", "update-part", "projects/App", "lexer",
          "--name", "a\nb"], "one line", 1),
        ("update-part refuses an over-cap summary",
         ["blueprint", "update-part", "projects/App", "lexer",
          "--summary", "x" * 401], "at most 400", 1),
        ("update-part refuses an unknown option",
         ["blueprint", "update-part", "projects/App", "lexer",
          "--bogus", "x"], "unknown option", 2),
        ("update-part refuses a course subject",
         ["blueprint", "update-part", "courses/Topology", "lexer",
          "--name", "X"], "not a project subject", 1),
    ]:
        code, out = board(args, session=project_sess)
        check(label, code == code_want and why in out
              and out.startswith("board blueprint:"), out)
    check("none of the update-part refusals changed blueprint.json",
          bp_raw(project_root) == before)
    check("part updates preserved progress",
          bp_doc(project_root)["progress"] == [
              {"seq": 1, "component": "core", "text": "Core in place."},
              {"seq": 2, "component": "api",
               "text": "Line one.\nLine two."}])

    # -----------------------------------------------------------------------
    # CLI: part relations
    # -----------------------------------------------------------------------
    code, out = board(["blueprint", "add-part-relation", "projects/App",
                       "pflow", "--from", "parser", "--to", "lexer",
                       "--label", "feeds", "--explanation",
                       "Parser feeds the lexer."], session=project_sess)
    check("add-part-relation adds a relation within one component",
          code == 0 and "added part relation pflow" in out, out)
    doc = bp_doc(project_root)
    check("part_relations are stored in fixed key order",
          doc["part_relations"] == [
              {"id": "pflow", "from": "parser", "to": "lexer",
               "label": "feeds", "explanation": "Parser feeds the lexer."}]
          and list(doc["part_relations"][0]) == ["id", "from", "to", "label",
                                                 "explanation"])
    before = bp_raw(project_root)
    for label, args, why, code_want in [
        ("add-part-relation refuses a duplicate id",
         ["blueprint", "add-part-relation", "projects/App", "pflow", "--from",
          "parser", "--to", "lexer", "--label", "L", "--explanation", "E"],
         "already exists", 1),
        ("add-part-relation refuses a self-link",
         ["blueprint", "add-part-relation", "projects/App", "pr2", "--from",
          "parser", "--to", "parser", "--label", "L", "--explanation", "E"],
         "cannot link a part to itself", 1),
        ("add-part-relation refuses a cross-component relation",
         ["blueprint", "add-part-relation", "projects/App", "pr2", "--from",
          "parser", "--to", "store", "--label", "L", "--explanation", "E"],
         "same component", 1),
        ("add-part-relation refuses an unknown from",
         ["blueprint", "add-part-relation", "projects/App", "pr2", "--from",
          "ghost", "--to", "lexer", "--label", "L", "--explanation", "E"],
         "names no part", 1),
        ("add-part-relation refuses an unknown to",
         ["blueprint", "add-part-relation", "projects/App", "pr2", "--from",
          "parser", "--to", "ghost", "--label", "L", "--explanation", "E"],
         "names no part", 1),
        ("add-part-relation refuses a malformed relation id",
         ["blueprint", "add-part-relation", "projects/App", "Bad_ID", "--from",
          "parser", "--to", "lexer", "--label", "L", "--explanation", "E"],
         "must match", 1),
        ("add-part-relation refuses a malformed part id",
         ["blueprint", "add-part-relation", "projects/App", "pr2", "--from",
          "Bad_ID", "--to", "lexer", "--label", "L", "--explanation", "E"],
         "must match", 1),
        ("add-part-relation refuses an over-cap label",
         ["blueprint", "add-part-relation", "projects/App", "pr2", "--from",
          "parser", "--to", "lexer", "--label", "L" * 81, "--explanation",
          "E"], "at most 80", 1),
        ("add-part-relation refuses an over-cap explanation",
         ["blueprint", "add-part-relation", "projects/App", "pr2", "--from",
          "parser", "--to", "lexer", "--label", "L", "--explanation",
          "E" * 801], "at most 800", 1),
        ("add-part-relation refuses a newline in a label",
         ["blueprint", "add-part-relation", "projects/App", "pr2", "--from",
          "parser", "--to", "lexer", "--label", "a\nb", "--explanation", "E"],
         "one line", 1),
        ("add-part-relation refuses an empty explanation",
         ["blueprint", "add-part-relation", "projects/App", "pr2", "--from",
          "parser", "--to", "lexer", "--label", "L", "--explanation", "  "],
         "cannot be empty", 1),
        ("add-part-relation refuses a missing required flag",
         ["blueprint", "add-part-relation", "projects/App", "pr2", "--to",
          "lexer", "--label", "L", "--explanation", "E"],
         "--from is required", 2),
        ("add-part-relation refuses an unknown option",
         ["blueprint", "add-part-relation", "projects/App", "pr2", "--from",
          "parser", "--to", "lexer", "--label", "L", "--explanation", "E",
          "--bogus", "x"], "unknown option", 2),
        ("add-part-relation refuses extra positionals",
         ["blueprint", "add-part-relation", "projects/App", "pr2", "extra",
          "--from", "parser", "--to", "lexer", "--label", "L",
          "--explanation", "E"], "expected 2", 2),
        ("add-part-relation refuses a course subject",
         ["blueprint", "add-part-relation", "courses/Topology", "r",
          "--from", "a", "--to", "b", "--label", "L", "--explanation", "E"],
         "not a project subject", 1),
        ("update-part-relation is not a command",
         ["blueprint", "update-part-relation", "projects/App", "pflow",
          "--label", "X"], "usage", 2),
    ]:
        code, out = board(args, session=project_sess)
        check(label, code == code_want and why in out
              and out.startswith("board blueprint:"), out)
    check("none of the part-relation refusals changed blueprint.json",
          bp_raw(project_root) == before)
    check("part-relation additions preserved progress",
          bp_doc(project_root)["progress"] == [
              {"seq": 1, "component": "core", "text": "Core in place."},
              {"seq": 2, "component": "api",
               "text": "Line one.\nLine two."}])

    # -----------------------------------------------------------------------
    # CLI: next and current
    # -----------------------------------------------------------------------
    code, out = board(["blueprint", "set-next", "projects/App", "--component",
                       "api", "--text", "Wire the API."], session=project_sess)
    check("set-next sets the recommendation", code == 0
          and bp_doc(project_root)["next"] == {
              "component": "api", "text": "Wire the API."}, out)
    before = bp_raw(project_root)
    for label, args, why, code_want in [
        ("set-next refuses an unknown component",
         ["blueprint", "set-next", "projects/App", "--component", "ghost",
          "--text", "x"], "names no component", 1),
        ("set-next refuses a malformed component id",
         ["blueprint", "set-next", "projects/App", "--component", "Bad_ID",
          "--text", "x"], "must match", 1),
        ("set-next refuses empty text",
         ["blueprint", "set-next", "projects/App", "--component", "api",
          "--text", "  "], "cannot be empty", 1),
        ("set-next refuses a newline in text",
         ["blueprint", "set-next", "projects/App", "--component", "api",
          "--text", "a\nb"], "one line", 1),
        ("set-next refuses over-cap text",
         ["blueprint", "set-next", "projects/App", "--component", "api",
          "--text", "x" * 201], "at most 200", 1),
        ("set-next refuses a missing --component",
         ["blueprint", "set-next", "projects/App", "--text", "x"],
         "--component is required", 2),
        ("set-next refuses a missing --text",
         ["blueprint", "set-next", "projects/App", "--component", "api"],
         "--text is required", 2),
        ("set-next --clear refuses extra fields",
         ["blueprint", "set-next", "projects/App", "--clear", "--component",
          "api", "--text", "x"], "takes no", 2),
        ("set-next refuses an unknown option",
         ["blueprint", "set-next", "projects/App", "--component", "api",
          "--text", "x", "--bogus", "1"], "unknown option", 2),
        ("set-next refuses a course subject",
         ["blueprint", "set-next", "courses/Topology", "--component", "c",
          "--text", "x"], "not a project subject", 1),
    ]:
        code, out = board(args, session=project_sess)
        check(label, code == code_want and why in out
              and out.startswith("board blueprint:"), out)
    check("none of the set-next refusals changed blueprint.json",
          bp_raw(project_root) == before)

    code, out = board(["blueprint", "enter", "projects/App", "core"],
                      session=project_sess)
    check("enter sets current", code == 0
          and bp_doc(project_root)["current"] == "core", out)
    before = bp_raw(project_root)
    for label, args, why, code_want in [
        ("enter refuses an unknown component",
         ["blueprint", "enter", "projects/App", "ghost"],
         "names no component", 1),
        ("enter refuses a malformed component id",
         ["blueprint", "enter", "projects/App", "Bad_ID"], "must match", 1),
        ("enter refuses a missing component",
         ["blueprint", "enter", "projects/App"], "expected 2", 2),
        ("enter refuses an unknown option",
         ["blueprint", "enter", "projects/App", "core", "--bogus", "x"],
         "unknown option", 2),
        ("enter refuses a course subject",
         ["blueprint", "enter", "courses/Topology", "core"],
         "not a project subject", 1),
    ]:
        code, out = board(args, session=project_sess)
        check(label, code == code_want and why in out
              and out.startswith("board blueprint:"), out)
    check("none of the enter refusals changed blueprint.json",
          bp_raw(project_root) == before)

    # -----------------------------------------------------------------------
    # the brief: project block names blueprint.json and the read command
    # -----------------------------------------------------------------------
    code, out = board(["brief"], session=project_sess)
    check("board brief runs for a project sitting", code == 0, out)
    check("the project brief carries the compact blueprint block",
          "--- the project blueprint: kind project ---" in out
          and "kind: project" in out, out[-900:])
    check("the project brief names blueprint.json, its live state and the "
          "read command",
          "blueprint: projects/App/blueprint.json (current: core; next: api -- "
          "Wire the API.; read live from the working tree)" in out
          and "read the blueprint before answering: `board blueprint list "
              "projects/App`" in out, out[-900:])
    check("the project brief does not dump the whole blueprint store",
          "The core." not in out and "Core calls the API." not in out
          and "Parser feeds the lexer." not in out, out[-900:])
    check("the project brief keeps TEACHING.md and carries no writeup rule",
          "board/TEACHING.md" in out and "board/COMPANION.md" not in out
          and "writeup:" not in out and "kind: media" not in out, out[-900:])
    check("the project brief stays inside the character budget (%d <= %d)"
          % (len(out), brief.BUDGET), len(out) <= brief.BUDGET)

    project_repo = sessions.repo(project_sid, base)
    project_st = sessions.get(project_sid, base)
    block = brief.project_sense(project_repo, project_st)
    check("brief.project_sense names the path, state and read command",
          "--- the project blueprint: kind project ---" in block
          and "kind: project" in block
          and "blueprint: projects/App/blueprint.json (current: core; next: "
              "api -- Wire the API.; read live from the working tree)" in block
          and "read the blueprint before answering: `board blueprint list "
              "projects/App`" in block, block)

    code, out = board(["blueprint", "set-next", "projects/App", "--clear"],
                      session=project_sess)
    check("set-next --clear clears next", code == 0
          and bp_doc(project_root)["next"] is None, out)
    block = brief.project_sense(project_repo, project_st)
    check("with only current, the brief state names current alone",
          "(current: core; read live from the working tree)" in block
          and "next:" not in block, block)

    code, out = board(["blueprint", "leave", "projects/App"],
                      session=project_sess)
    check("leave clears current", code == 0
          and bp_doc(project_root)["current"] is None, out)
    block = brief.project_sense(project_repo, project_st)
    check("with neither current nor next the brief says nothing recorded yet",
          "nothing recorded yet" in block, block)
    before = bp_raw(project_root)
    code, out = board(["blueprint", "leave", "projects/App"],
                      session=project_sess)
    check("leave refuses when current is already empty",
          code == 1 and "already unset" in out
          and bp_raw(project_root) == before, out)
    code, out = board(["blueprint", "leave", "courses/Topology"],
                      session=project_sess)
    check("leave refuses a course subject",
          code == 1 and "not a project subject" in out, out)

    # restore current/next for the list checks
    board(["blueprint", "enter", "projects/App", "core"],
          session=project_sess)
    board(["blueprint", "set-next", "projects/App", "--component", "api",
           "--text", "Wire the API."], session=project_sess)

    # -----------------------------------------------------------------------
    # CLI list: full store with --json and the readable summary
    # -----------------------------------------------------------------------
    expected = blueprint.read_blueprint(project_root)
    check("the populated store has all eight keys in order",
          list(expected) == TOP_KEYS
          and [c["id"] for c in expected["components"]]
              == ["core", "api", "db"]
          and [r["id"] for r in expected["relations"]] == ["link1", "link2"]
          and [p["id"] for p in expected["parts"]]
              == ["parser", "lexer", "store"]
          and [r["id"] for r in expected["part_relations"]] == ["pflow"]
          and [p["seq"] for p in expected["progress"]] == [1, 2]
          and expected["next"] == {"component": "api", "text": "Wire the API."}
          and expected["current"] == "core", expected)
    code, out = board(["blueprint", "list", "projects/App", "--json"],
                      session=project_sess)
    check("list --json prints the filtered store whole",
          code == 0 and json.loads(out) == expected
          and base not in out and project_root not in out, out)
    code, out = board(["blueprint", "list", "projects/App"],
                      session=project_sess)
    check("plain list prints current, next and every section readably",
          code == 0
          and "projects/App: project blueprint" in out
          and "current: core" in out
          and "next: api -- Wire the API." in out
          and "[active] core — Core kernel (service)" in out
          and "[active] api — API (interface)" in out
          and "[done] db — Store (database)" in out
          and "link1: core -> api — calls out" in out
          and "Core calls the API." in out
          and "link2: core -> db — writes" in out
          and "API writes to the store." in out
          and "[planned] parser — Parser in core (module)" in out
          and "[done] lexer — Lexer in core (module)" in out
          and "Splits input into tokens." in out
          and "pflow: parser -> lexer — feeds" in out
          and "Parser feeds the lexer." in out
          and "#1 core: Core in place." in out
          and "#2 api: Line one." in out
          and base not in out and project_root not in out, out)

    # -----------------------------------------------------------------------
    # defensive read filtering of a hand-edited malformed blueprint.json
    # -----------------------------------------------------------------------
    rec, ok, said = subjects.create("projects/Filter", base=base)
    check("the filtering fixture project is made", ok, said)
    filter_sid = sessions.new("Filter work", base=base)["id"]
    sessions.bind(filter_sid, "projects/Filter", base=base)
    filter_root = os.path.join(sessionbranch.workspace(filter_sid, base)["root"], "projects", "Filter")
    filter_sess = sessions.path(filter_sid, base)
    malformed = {
        "components": [
            {"id": "c1", "name": "One", "kind": "svc", "summary": "First.",
             "status": "planned"},
            {"id": "c2", "name": "Two", "kind": "svc", "summary": "Second.",
             "status": "done"},
            "junk",
            {"name": "No id", "kind": "k", "summary": "s",
             "status": "planned"},
            {"id": "Bad_ID", "name": "Bad", "kind": "k", "summary": "s",
             "status": "planned"},
            {"id": "c1", "name": "Dup", "kind": "k", "summary": "s",
             "status": "planned"},
            {"id": "c3", "name": "N" * 81, "kind": "k", "summary": "s",
             "status": "planned"},
            {"id": "c4", "name": "Li\nne", "kind": "k", "summary": "s",
             "status": "planned"},
            {"id": "c5", "name": "Bad", "kind": "k", "summary": "s",
             "status": "finished"},
            {"id": "c6", "name": "Bad", "kind": 5, "summary": "s",
             "status": "planned"},
            {"id": "c7", "name": "Bad", "kind": "k", "summary": "   ",
             "status": "planned"},
            {"id": "c8", "name": "Bad", "kind": "k", "summary": "s" * 401,
             "status": "planned"},
        ],
        "relations": [
            {"id": "r1", "from": "c1", "to": "c2", "label": "uses",
             "explanation": "One uses Two."},
            "junk",
            {"id": "r2", "from": "c1", "to": "c1", "label": "self",
             "explanation": "x"},
            {"id": "r3", "from": "c1", "to": "ghost", "label": "x",
             "explanation": "x"},
            {"id": "r1", "from": "c2", "to": "c1", "label": "dup",
             "explanation": "x"},
            {"id": "Bad_ID", "from": "c1", "to": "c2", "label": "x",
             "explanation": "x"},
            {"id": "r4", "from": "c1", "to": "c2", "label": "L" * 81,
             "explanation": "x"},
            {"id": "r5", "from": "c1", "to": "c2", "label": "x",
             "explanation": "x" * 801},
            {"id": "r6", "from": "c1", "to": "c2", "label": "x\ny",
             "explanation": "x"},
            {"id": "r7", "from": "c1", "to": "c2", "label": "x"},
        ],
        "parts": [
            {"id": "p1", "component": "c1", "name": "P1", "kind": "m",
             "summary": "Part one.", "status": "planned"},
            {"id": "p2", "component": "c1", "name": "P2", "kind": "m",
             "summary": "Part two.", "status": "active"},
            {"id": "p3", "component": "c2", "name": "P3", "kind": "m",
             "summary": "Part three.", "status": "done"},
            {"id": "p4", "component": "ghost", "name": "x", "kind": "k",
             "summary": "s", "status": "planned"},
            {"id": "p1", "component": "c1", "name": "Dup", "kind": "k",
             "summary": "s", "status": "planned"},
            {"id": "p5", "component": "c1", "name": "x", "kind": "k",
             "summary": "s", "status": "bad"},
            {"id": "p6", "component": "c1", "name": "x", "kind": "k",
             "summary": 5, "status": "planned"},
            {"id": "Bad_ID", "component": "c1", "name": "x", "kind": "k",
             "summary": "s", "status": "planned"},
            "junk",
        ],
        "part_relations": [
            {"id": "pr1", "from": "p1", "to": "p2", "label": "joins",
             "explanation": "P1 joins P2."},
            {"id": "pr2", "from": "p1", "to": "p1", "label": "self",
             "explanation": "x"},
            {"id": "pr3", "from": "p1", "to": "p3", "label": "cross",
             "explanation": "x"},
            {"id": "pr4", "from": "p1", "to": "ghost", "label": "x",
             "explanation": "x"},
            {"id": "pr1", "from": "p2", "to": "p1", "label": "dup",
             "explanation": "x"},
            {"id": "pr5", "from": "p1", "to": "p2", "label": "x",
             "explanation": "x" * 801},
            "junk",
        ],
        "progress": [
            {"seq": 1, "component": "c1", "text": "First."},
            {"seq": 2, "component": "c2", "text": "Second."},
            {"seq": 2, "component": "c1", "text": "dup seq"},
            {"seq": 0, "component": "c1", "text": "zero"},
            {"seq": "3", "component": "c1", "text": "string"},
            {"seq": True, "component": "c1", "text": "bool"},
            {"seq": 1, "component": "c1", "text": "lower"},
            {"seq": 4, "component": "ghost", "text": "unknown"},
            {"seq": 5, "component": "c1", "text": "   "},
            {"seq": 6, "component": "c1", "text": "Sixth."},
            {"seq": 6, "component": "c1", "text": "dup six"},
            {"seq": 7, "component": "c1"},
            "junk",
        ],
        "next": {"component": "ghost", "text": "Do it."},
        "current": "ghost",
    }
    put_json(bp_path(filter_root), malformed)
    expected_filtered = {
        "components": [
            {"id": "c1", "name": "One", "kind": "svc", "summary": "First.",
             "status": "planned"},
            {"id": "c2", "name": "Two", "kind": "svc", "summary": "Second.",
             "status": "done"}],
        "relations": [
            {"id": "r1", "from": "c1", "to": "c2", "label": "uses",
             "explanation": "One uses Two."}],
        "parts": [
            {"id": "p1", "component": "c1", "name": "P1", "kind": "m",
             "summary": "Part one.", "status": "planned"},
            {"id": "p2", "component": "c1", "name": "P2", "kind": "m",
             "summary": "Part two.", "status": "active"},
            {"id": "p3", "component": "c2", "name": "P3", "kind": "m",
             "summary": "Part three.", "status": "done"}],
        "part_relations": [
            {"id": "pr1", "from": "p1", "to": "p2", "label": "joins",
             "explanation": "P1 joins P2."}],
        "progress": [
            {"seq": 1, "component": "c1", "text": "First."},
            {"seq": 2, "component": "c2", "text": "Second."},
            {"seq": 6, "component": "c1", "text": "Sixth."}],
        "next": None,
        "current": None,
        "overview": None,
    }
    got_filtered = blueprint.read_blueprint(filter_root)
    check("read_blueprint drops every malformed row without raising",
          got_filtered == expected_filtered
          and list(got_filtered) == TOP_KEYS, got_filtered)
    code, out = board(["blueprint", "list", "projects/Filter", "--json"],
                      session=filter_sess)
    check("CLI list --json reads the filtered store of a hand-edited file",
          code == 0 and json.loads(out) == expected_filtered
          and base not in out, out)
    code, out = board(["blueprint", "list", "projects/Filter"],
                      session=filter_sess)
    check("CLI plain list never shows a dropped row",
          code == 0 and "One" in out and "Dup" not in out
          and "Bad_ID" not in out and "ghost" not in out, out)

    put_json(bp_path(filter_root), {
        "components": "nope", "relations": {}, "parts": None,
        "part_relations": 5, "progress": "x", "next": [], "current": 7})
    check("a hand-edited store with wrong-typed top-level fields reads as empty",
          blueprint.read_blueprint(filter_root) == EMPTY)

    write(bp_path(filter_root), "{not json")
    err = refused(lambda: blueprint.read_blueprint(filter_root))
    check("malformed top-level JSON is refused on read",
          "not valid JSON" in err, err)
    code, out = board(["blueprint", "list", "projects/Filter", "--json"],
                      session=filter_sess)
    check("CLI list reports malformed top-level JSON as exit 1 with a clear "
          "message",
          code == 1 and "board blueprint:" in out and "not valid JSON" in out
          and base not in out, out)
    filter_repo = sessions.repo(filter_sid, base)
    filter_st = sessions.get(filter_sid, base)
    block = brief.project_sense(filter_repo, filter_st)
    bp_line = next((l for l in block.splitlines()
                    if l.startswith("blueprint: ")), "")
    check("a malformed blueprint becomes a one-line unreadable note in the brief",
          "unreadable:" in bp_line
          and bp_line.startswith("blueprint: projects/Filter/blueprint.json (")
          and "(unreadable:" in bp_line, block)
    write(bp_path(filter_root), "[1, 2]")
    err = refused(lambda: blueprint.read_blueprint(filter_root))
    check("non-object top-level JSON is refused on read",
          "must be a JSON object" in err, err)
    code, out = board(["blueprint", "list", "projects/Filter"],
                      session=filter_sess)
    check("CLI list reports non-object JSON as exit 1",
          code == 1 and "must be a JSON object" in out, out)

    # -----------------------------------------------------------------------
    # overview: schema, caps, preservation, CLI and malformed reads
    # -----------------------------------------------------------------------
    rec, ok, said = subjects.create("projects/Overview", base=base)
    check("the overview fixture project is made", ok, said)
    ov_root = os.path.join(base, "projects", "Overview")
    check("an empty blueprint reads overview None",
          blueprint.read_blueprint(ov_root).get("overview") is None)
    want_ov = {"what": "A tiny overview.", "use": "Run it.",
               "flow": "It runs.", "output": "A report."}
    doc = blueprint.set_overview(ov_root, what=want_ov["what"],
                                 use=want_ov["use"], flow=want_ov["flow"],
                                 output=want_ov["output"])
    check("set_overview stores the four fields and read_blueprint returns them",
          doc.get("overview") == want_ov
          and blueprint.read_blueprint(ov_root).get("overview") == want_ov
          and bp_doc(ov_root).get("overview") == want_ov
          and list(doc)[-1] == "overview", doc.get("overview"))
    write(bp_path(ov_root),
          json.dumps({"overview": {"what": "Only what."}}) + "\n")
    check("overview missing fields default to empty strings",
          blueprint.read_blueprint(ov_root).get("overview")
          == {"what": "Only what.", "use": "", "flow": "", "output": ""})
    put_json(bp_path(ov_root), {
        "components": [{"id": "keep", "name": "Keep", "kind": "module",
                        "summary": "Kept.", "status": "planned"}],
        "relations": [], "parts": [], "part_relations": [], "progress": [],
        "next": None, "current": None,
        "overview": {"what": 5, "use": "ok"}})
    badread = blueprint.read_blueprint(ov_root)
    check("a malformed overview is dropped safely while the rest reads",
          badread.get("overview") is None
          and [c["id"] for c in badread["components"]] == ["keep"], badread)
    bad_overviews = [
        {"what": "x" * 801},
        {"what": "bad\u0000text"},
        {"what": "bad\u000btext"},
        {"what": [], "use": "x"},
        "nope",
        ["x"],
        {"what": "x", "use": 7},
    ]
    for i, bad_ov in enumerate(bad_overviews):
        put_json(bp_path(ov_root), {
            "components": [], "relations": [], "parts": [],
            "part_relations": [], "progress": [], "next": None,
            "current": None, "overview": bad_ov})
        check("malformed/over-cap/control overview case %d reads as None" % i,
              blueprint.read_blueprint(ov_root).get("overview") is None)
    put_json(bp_path(ov_root), {
        "components": [], "relations": [], "parts": [],
        "part_relations": [], "progress": [], "next": None,
        "current": None,
        "overview": {"what": "", "use": "", "flow": "", "output": ""}})
    check("an all-empty overview object reads as None",
          blueprint.read_blueprint(ov_root).get("overview") is None)
    blueprint.set_overview(ov_root, what="w" * 800)
    check("overview accepts exactly 800 characters",
          len(blueprint.read_blueprint(ov_root)["overview"]["what"]) == 800)
    err = refused(lambda: blueprint.set_overview(ov_root, use="u" * 801))
    check("overview refuses an over-cap field",
          "at most 800" in err, err)
    err = refused(lambda: blueprint.set_overview(ov_root, flow="bad\x00"))
    check("overview refuses a control character",
          "control" in err, err)
    blueprint.set_overview(ov_root)
    check("set_overview with all fields empty clears it to None",
          blueprint.read_blueprint(ov_root)["overview"] is None
          and bp_doc(ov_root).get("overview") is None)

    blueprint.set_overview(ov_root, what=want_ov["what"],
                           use=want_ov["use"], flow=want_ov["flow"],
                           output=want_ov["output"])
    steps = []
    blueprint.add_component(ov_root, "c1", "Comp One", "service",
                            "Comp one summary.")
    steps.append("add_component")
    blueprint.update_component(ov_root, "c1", status="active")
    steps.append("update_component")
    blueprint.add_component(ov_root, "c2", "Comp Two", "service",
                            "Comp two summary.")
    blueprint.add_relation(ov_root, "r1", "c1", "c2", "calls",
                           "Comp one calls comp two.")
    steps.append("add_relation")
    blueprint.update_relation(ov_root, "r1", label="calls out")
    steps.append("update_relation")
    blueprint.add_part(ov_root, "p1", "c1", "Part One", "module",
                       "Part one summary.", status="active")
    steps.append("add_part")
    blueprint.add_part(ov_root, "p2", "c1", "Part Two", "module",
                       "Part two summary.")
    blueprint.update_part(ov_root, "p2", status="active")
    steps.append("update_part")
    blueprint.add_part_relation(ov_root, "pr1", "p1", "p2", "feeds",
                                "Part one feeds part two.")
    steps.append("add_part_relation")
    blueprint.update_part_relation(ov_root, "pr1", explanation="Feeds.")
    steps.append("update_part_relation")
    blueprint.add_progress(ov_root, "c1", "First progress.")
    steps.append("add_progress")
    blueprint.set_next(ov_root, "c2", "Finish the second.")
    steps.append("set_next")
    blueprint.enter(ov_root, "c1")
    steps.append("enter")
    blueprint.leave(ov_root)
    steps.append("leave")
    blueprint.clear_next(ov_root)
    steps.append("clear_next")
    check("every blueprint writer preserves the overview (%s)"
          % ", ".join(steps),
          blueprint.read_blueprint(ov_root).get("overview") == want_ov,
          blueprint.read_blueprint(ov_root).get("overview"))
    error = refused(lambda: blueprint.set_overview(ov_root, what="x" * 801))
    check("a refused set_overview leaves the overview intact",
          "at most 800" in error
          and blueprint.read_blueprint(ov_root).get("overview") == want_ov)

    cli_ov = {"what": "CLI what", "use": "CLI use", "flow": "CLI flow",
              "output": "CLI output"}
    code, out = board(["blueprint", "set-overview", "projects/Overview",
                       "--what", "CLI what", "--use", "CLI use",
                       "--flow", "CLI flow", "--output", "CLI output"],
                      atlas=base, cwd=base)
    check("CLI set-overview writes the overview",
          code == 0 and bp_doc(ov_root).get("overview") == cli_ov, out)
    code, out = board(["blueprint", "list", "projects/Overview", "--json"],
                      atlas=base, cwd=base)
    check("CLI list --json includes the overview",
          code == 0 and json.loads(out).get("overview") == cli_ov, out)
    code, out = board(["blueprint", "list", "projects/Overview"],
                      atlas=base, cwd=base)
    check("CLI plain list prints the overview fields",
          code == 0 and "overview:" in out
          and "what: CLI what" in out and "use: CLI use" in out
          and "flow: CLI flow" in out and "output: CLI output" in out, out)
    for label, args, why, code_want in [
        ("set-overview refuses no fields",
         ["blueprint", "set-overview", "projects/Overview"],
         "name at least one", 2),
        ("set-overview refuses an over-cap field",
         ["blueprint", "set-overview", "projects/Overview", "--what",
          "w" * 801], "at most 800", 1),
        ("set-overview refuses an unknown option",
         ["blueprint", "set-overview", "projects/Overview", "--bogus", "x"],
         "unknown option", 2),
        ("set-overview refuses a course subject",
         ["blueprint", "set-overview", "courses/Topology", "--what", "x"],
         "not a project subject", 1),
        ("set-overview refuses a missing subject",
         ["blueprint", "set-overview"], "expected 1", 2),
    ]:
        code, out = board(args, atlas=base, cwd=base)
        check(label, code == code_want and why in out
              and out.startswith("board blueprint:"), out)
    check("the refused CLI set-overview calls kept the overview",
          bp_doc(ov_root).get("overview") == cli_ov)

    # -----------------------------------------------------------------------
    # project_sense: overview, status, progress, focus component and cap
    # -----------------------------------------------------------------------
    blueprint.update_component(ov_root, "c2", status="done")
    ov_sid = sessions.new("Overview work", base=base)["id"]
    sessions.bind(ov_sid, "projects/Overview", base=base)
    sessions.set_focus(ov_sid, "c1", base=base)
    ok_focus = sessions.get_focus(ov_sid, base=base)
    check("sessions.set_focus stores a validated component id and get_focus reads it",
          ok_focus == "c1" and sessions.get(ov_sid, base=base).get("focus") == "c1")
    err = refused(lambda: sessions.set_focus(ov_sid, "Bad_ID", base=base))
    check("sessions.set_focus refuses a malformed id",
          "must match" in err and sessions.get_focus(ov_sid, base=base) == "c1",
          err)
    sessions.bind(ov_sid, "projects/Overview", base=base)
    check("focus is preserved through session writes",
          sessions.get(ov_sid, base=base).get("focus") == "c1")
    blueprint.clear_next(ov_root)
    for i in range(1, 11):
        blueprint.add_progress(ov_root, "c1", "Step-%d." % i)
    ov_repo = sessions.repo(ov_sid, base)
    ov_st = sessions.get(ov_sid, base)
    block = brief.project_sense(ov_repo, ov_st)
    check("project_sense carries overview, status, focus parts and relations",
          "--- the project blueprint: kind project ---" in block
          and "read the blueprint before answering: `board blueprint list "
              "projects/Overview`" in block
          and "overview what: CLI what" in block
          and "overview use: CLI use" in block
          and "overview flow: CLI flow" in block
          and "overview output: CLI output" in block
          and "1 done component (Comp Two)" in block
          and "1 active component (Comp One)" in block
          and "focus component: Comp One [c1, service, active]" in block
          and "summary: Comp one summary." in block
          and "- Part One [module, active]: Part one summary." in block
          and "- Part Two [module, active]: Part two summary." in block
          and "- Part One -> Part Two: feeds -- Feeds." in block, block)
    check("project_sense shows the last eight progress rows in seq order",
          "Step-10." in block and "Step-3." in block
          and "Step-2." not in block and "First progress." not in block
          and block.count("\n  ") >= 9, block)
    check("project_sense stays within the project section cap (%d <= %d)"
          % (len(block), brief.PROJECT_CHARS), len(block) <= brief.PROJECT_CHARS)
    sessions.set_focus(ov_sid, "ghost", base=base)
    ghost_block = brief.project_sense(ov_repo, sessions.get(ov_sid, base))
    check("an unknown focus component is ignored safely",
          "focus component:" not in ghost_block
          and "overview what: CLI what" in ghost_block, ghost_block)
    sessions.set_focus(ov_sid, None, base=base)
    check("set_focus None clears focus", sessions.get_focus(ov_sid, base=base) is None
          and "focus" not in sessions.get(ov_sid, base=base))
    sessions.set_focus(ov_sid, "c1", base=base)

    code, out = board(["blueprint", "add-progress", "projects/Overview",
                       "--component", "c2", "--text", "Propagated progress."],
                      atlas=base, cwd=base)
    check("CLI add-progress succeeds for the propagation check", code == 0, out)
    code, out = board(["blueprint", "update-component", "projects/Overview",
                       "c2", "--name", "Comp Two Renamed", "--status", "done"],
                      atlas=base, cwd=base)
    check("CLI update-component succeeds for the propagation check",
          code == 0, out)
    block = brief.project_sense(sessions.repo(ov_sid, base),
                                sessions.get(ov_sid, base))
    check("an add-progress/update-component write shows up in the bound "
          "project session's brief",
          "Propagated progress." in block
          and "Comp Two Renamed" in block
          and "1 done component (Comp Two Renamed)" in block, block)
    ov_sid2 = sessions.new("Overview work 2", base=base)["id"]
    sessions.bind(ov_sid2, "projects/Overview", base=base)
    sessions.set_focus(ov_sid2, "c2", base=base)
    block2 = brief.project_sense(sessions.repo(ov_sid2, base),
                                 sessions.get(ov_sid2, base))
    check("a new session bound to the project with another focus sees the "
          "same live overview, progress and status",
          "overview what: CLI what" in block2
          and "Propagated progress." in block2
          and "focus component: Comp Two Renamed [c2, service, done]" in block2,
          block2)

    # -----------------------------------------------------------------------
    # seeded real projects: overview and a complete inner map per component
    # -----------------------------------------------------------------------
    for name in ("Go-Algorithms", "Zig-GameBoy", "Mini-CI"):
        real_root = os.path.join(REPO, "projects", name)
        real = blueprint.read_blueprint(real_root)
        ov = real.get("overview")
        check("seeded real project %s overview has all four plain-text fields"
              % name,
              isinstance(ov, dict)
              and all(isinstance(ov.get(k), str) and ov[k].strip()
                      and len(ov[k]) <= blueprint.OVERVIEW_MAX
                      for k in blueprint.OVERVIEW_FIELDS), ov)
        by_comp = {c["id"]: [] for c in real["components"]}
        for part in real["parts"]:
            by_comp.setdefault(part["component"], []).append(part)
        part_ids_by_comp = {
            cid: {p["id"] for p in ps} for cid, ps in by_comp.items()}
        rels_by_comp = {cid: 0 for cid in by_comp}
        for rel in real["part_relations"]:
            for cid, pids in part_ids_by_comp.items():
                if rel["from"] in pids and rel["to"] in pids:
                    rels_by_comp[cid] += 1
                    break
        check("seeded real project %s has a complete inner map for every "
              "component" % name,
              bool(real["components"])
              and all(len(by_comp[cid]) >= 2 for cid in by_comp)
              and all(p["summary"].strip() and len(p["summary"]) <=
                      blueprint.SUMMARY_MAX
                      and p["status"] in blueprint.STATUSES
                      for p in real["parts"])
              and all(rels_by_comp[cid] >= 1 for cid in by_comp),
              {cid: (len(ps), rels_by_comp[cid])
               for cid, ps in by_comp.items()})
        if name == "Mini-CI":
            check("seeded real project Mini-CI keeps current null",
                  real.get("current") is None, real.get("current"))

    # -----------------------------------------------------------------------
    # End commits blueprint.json with TUTOR.md, and pushes
    # -----------------------------------------------------------------------
    end_work = os.path.realpath(tempfile.mkdtemp(prefix="tutor-blueprint-end-"))
    end_origin = os.path.join(end_work, "origin.git")
    end_root = os.path.join(end_work, "Atlas")
    try:
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main",
                        end_origin], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", end_root],
                       check=True)
        for args in (("config", "user.email", "t@t"),
                     ("config", "user.name", "t")):
            subprocess.run(["git", "-C", end_root] + list(args), check=True)
        write(os.path.join(end_root, ".gitignore"),
              "/sessions/\nmaterials/\n.ink/\n")
        git("add", ".gitignore", cwd=end_root)
        git("-c", "commit.gpgsign=false", "commit", "-q", "-m", "seed",
            cwd=end_root)
        git("remote", "add", "origin", end_origin, cwd=end_root)
        git("push", "-q", "-u", "origin", "main", cwd=end_root)
        code, out = board(["session", "new", "End blueprint"],
                          atlas=end_root, cwd=end_root)
        end_sid = out.splitlines()[0].strip() if out.splitlines() else ""
        end_sess = os.path.join(end_root, "sessions", end_sid)
        check("a fixture session is made for End", code == 0 and bool(end_sid),
              out)
        # The session's branch exists (session new made it): the bind sets
        # the subject on its branch worktree and `--create` makes it there;
        # main receives nothing until End.
        code, out = board(["bind", "projects/End-Project", "--create"],
                          session=end_sess, atlas=end_root, cwd=end_root)
        check("a project subject is made for End", code == 0, out)
        code, out = board(["blueprint", "add-component", "projects/End-Project",
                           "core", "--name", "Core", "--kind", "service",
                           "--summary", "The core."],
                          session=end_sess, atlas=end_root, cwd=end_root)
        check("a blueprint component is added for End", code == 0, out)
        code, out = board(["blueprint", "add-progress", "projects/End-Project",
                           "--component", "core", "--text", "Started."],
                          session=end_sess, atlas=end_root, cwd=end_root)
        check("blueprint progress is recorded for End", code == 0, out)
        code, out = board(["memo", "Now"], session=end_sess, atlas=end_root,
                          cwd=end_root, stdin="Working on the blueprint.\n")
        check("TUTOR.md is written for End", code == 0, out)
        before_end_head = git("rev-parse", "HEAD", cwd=end_root)[1]
        before_origin = git("rev-parse", "main", cwd=end_origin)[1]
        end_branch = git("rev-parse", "refs/heads/session/%s" % end_sid,
                         cwd=end_root)[1]
        code, out = board(["session", "end", end_sid], atlas=end_root,
                          cwd=end_root)
        check("board session end ends it and commits",
              code == 0 and "ended" in out, out)
        files = sorted(git("show", "--name-only", "--format=", "HEAD",
                           cwd=end_root)[1].split())
        check("End commits TUTOR.md and blueprint.json, and nothing else",
              files == ["projects/End-Project/TUTOR.md",
                        "projects/End-Project/blueprint.json"], (files, out))
        # The session's writes sat on its branch; End merges the branch into
        # main and pushes main. The session's commits are on main beyond the
        # seed: the binding subject's creation and the session's own writes.
        check("the session's commits are on main and pushed to origin/main",
              end_branch != before_end_head
              and int(git("rev-list", "--count",
                          "%s..HEAD" % before_end_head, cwd=end_root)[1])
              == int(git("rev-list", "--count", "%s..%s" % (
                  before_end_head, end_branch), cwd=end_root)[1]) + 1
              and git("rev-parse", "HEAD~1", cwd=end_root)[1] == end_branch
              and git("log", "-1", "--format=%s", cwd=end_root)[1]
              == "projects/End-Project: session %s ended" % end_sid
              and git("rev-parse", "HEAD", cwd=end_root)[1]
              == git("rev-parse", "main", cwd=end_origin)[1]
              and git("rev-parse", "main", cwd=end_origin)[1] != before_origin
              and "pushed" in out, out)
        check("origin carries the blueprint and TUTOR.md End committed",
              json.loads(git("show",
                             "main:projects/End-Project/blueprint.json",
                             cwd=end_origin)[1])["components"][0]["id"] == "core"
              and json.loads(git("show",
                                 "main:projects/End-Project/blueprint.json",
                                 cwd=end_origin)[1])["progress"][0]["text"]
                  == "Started."
              and "Working on the blueprint." in git(
                  "show", "main:projects/End-Project/TUTOR.md",
                  cwd=end_origin)[1])
    finally:
        shutil.rmtree(end_work, ignore_errors=True)
finally:
    for d in (base, trash, xdg, bad_base):
        shutil.rmtree(d, ignore_errors=True)

print()
if fails:
    print("%d FAILURES" % len(fails))
    sys.exit(1)
print("project blueprints: store, CLI, brief and End")
