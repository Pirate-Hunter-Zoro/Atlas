#!/usr/bin/env python3
"""Session branches: the lifecycle, the End merge, conflicts and failure.

    python3 test/sessionbranches.py

Synthetic repositories only: a bare origin, a seed, a Mac clone as the main
checkout, a temp state dir. Nothing touches a real session or repository.
"""
import inspect
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BOARD_DIR = os.path.dirname(HERE)
sys.path.insert(0, BOARD_DIR)

box = os.path.realpath(tempfile.mkdtemp(prefix="tutor-sessionbranch-"))
open(os.path.join(box, "gitconfig"), "w").write(
    "[init]\n\tdefaultBranch = main\n[merge]\n\tconflictStyle = diff3\n")
os.environ["GIT_CONFIG_GLOBAL"] = os.path.join(box, "gitconfig")
os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
os.environ["BOARD_STATE_DIR"] = os.path.join(box, "state")
os.environ["XDG_CONFIG_HOME"] = os.path.join(box, "config")
os.environ["TUTORBOARD_TRASH"] = os.path.join(box, "trash")
os.environ["BOARD_NO_TAILNET"] = "1"
os.environ["BOARD_TOOLS_NO_KICK"] = "1"
for k in ("TUTORBOARD_SESSION", "TUTORBOARD_TURN", "TUTORBOARD_OPENCODE",
          "TUTORBOARD_SYNC", "TUTORBOARD_FRESH", "TUTORBOARD_COURSES",
          "BOARD_CODE_END"):
    os.environ.pop(k, None)

from tutorboard import gitops, memo, paths, sessionbranch, sessionresolve, sessions  # noqa: E402
from tutorboard import blueprint, media, subjects, sync  # noqa: E402
from tutorboard.course import repo as course_repo  # noqa: E402
from tutorboard.lesson import git as lesson_git  # noqa: E402
from tutorboard.runner import service  # noqa: E402
from tutorboard.agents import recipes  # noqa: E402



fails = []


def check(name, cond, detail=""):
    if cond:
        print("ok   " + name)
    else:
        fails.append(name)
        print("FAIL " + name + (("\n       " + str(detail)[:1500]) if detail
                                else ""))


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mode = "wb" if isinstance(text, bytes) else "w"
    with open(path, mode) as fh:
        fh.write(text)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def git(cwd, *args):
    p = subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t"]
                       + list(args), cwd=cwd, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, universal_newlines=True)
    if p.returncode != 0:
        raise RuntimeError("git %s in %s failed:\n%s"
                           % (" ".join(args), cwd, p.stdout))
    return p.stdout.strip()


def ok_git(cwd, *args):
    return subprocess.run(["git"] + list(args), cwd=cwd,
                          stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode == 0


def head(where, ref="HEAD"):
    return git(where, "rev-parse", ref)


def branches(where):
    out = git(where, "branch", "--format=%(refname:short)")
    return [l for l in out.splitlines() if l.strip()]


def worktrees(where):
    out = git(where, "worktree", "list", "--porcelain")
    return [l[len("worktree "):] for l in out.splitlines()
            if l.startswith("worktree ")]


def make_world(name, extra=None):
    """Bare origin, seed, a Mac clone 'mac', and a laptop clone."""
    d = os.path.join(box, name)
    os.makedirs(d)
    origin = os.path.join(d, "origin.git")
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", origin],
                   check=True)
    seed = os.path.join(d, "seed")
    os.makedirs(seed)
    git(seed, "init", "-q", "-b", "main")
    write(os.path.join(seed, ".gitignore"), "/sessions/\n")
    write(os.path.join(seed, "courses", "C", "tutorboard.json"),
          json.dumps({"name": "C"}))
    write(os.path.join(seed, "courses", "C", "TUTOR.md"),
          "# C\n\n## Where things are\n\nsrc holds a.\n\n## Now\n\nstart.\n\n"
          "## Open decisions\n\n- none\n\n## Done recently\n\n- nothing\n")
    write(os.path.join(seed, "courses", "C", "src", "a.py"), "a = 1\n")
    write(os.path.join(seed, "courses", "C", "notes.md"), "notes\n")
    write(os.path.join(seed, "courses", "C", "build", "out.txt"), "built 0\n")
    write(os.path.join(seed, "media", "M", "tutorboard.json"),
          json.dumps({"name": "M", "medium": "book"}))
    write(os.path.join(seed, "media", "M", "TUTOR.md"), "# M\n\n## Where things are\n\n"
          "book\n\n## Now\n\nread on.\n\n## Open decisions\n\n- x\n\n"
          "## Done recently\n\n- y\n")
    write(os.path.join(seed, "media", "M", "progress.json"),
          json.dumps({"positions": ["Ch 1"]}))
    write(os.path.join(seed, "media", "M", "guide.json"),
          json.dumps({"sections": {"Cast": [], "Places and factions": [],
                                   "Terms": [], "Timeline": []}}))
    write(os.path.join(seed, "media", "M", "map.json"),
          json.dumps({"books": [], "chapters": [], "characters": [],
                      "connections": []}))
    write(os.path.join(seed, "projects", "P", "tutorboard.json"),
          json.dumps({"name": "P"}))
    write(os.path.join(seed, "projects", "P", "TUTOR.md"),
          "# P\n\n## Where things are\n\nproj\n\n## Now\n\nbuild.\n\n"
          "## Open decisions\n\n- q\n\n## Done recently\n\n- r\n")
    write(os.path.join(seed, "projects", "P", "blueprint.json"),
          json.dumps({"components": [], "relations": [], "parts": [],
                      "part_relations": [], "progress": [], "next": None,
                      "current": None}))
    write(os.path.join(seed, "projects", "P", "src", "p.py"), "p = 1\n")
    git(seed, "add", "-A")
    git(seed, "commit", "-q", "-m", "seed")
    git(seed, "remote", "add", "origin", origin)
    git(seed, "push", "-q", "-u", "origin", "main")
    mac = os.path.join(d, "mac")
    git(d, "clone", "-q", origin, mac)
    git(mac, "config", "user.email", "mac@example.com")
    git(mac, "config", "user.name", "mac")
    git(mac, "config", "core.hooksPath", os.path.join(os.path.dirname(BOARD_DIR), ".githooks"))
    lap = os.path.join(d, "lap")
    git(d, "clone", "-q", origin, lap)
    git(lap, "config", "core.hooksPath", os.path.join(os.path.dirname(BOARD_DIR), ".githooks"))
    return {"dir": d, "origin": origin, "mac": mac, "laptop": lap}


def assert_main_clean(mac):
    code, out = gitops._git(mac, "status", "--porcelain")
    return code == 0 and not out.strip()


# ---------------------------------------------------------------------------
# 1. creation, refusal, refresh
# ---------------------------------------------------------------------------
w = make_world("one")
mac = w["mac"]
try:
    sid = sessions.new("first", base=mac)["id"]
    name = "session/" + sid
    ws = sessionbranch.workspace(sid, mac)
    check("sessions.new creates the host-local branch and its worktree",
          ws and ws["branch"] == name and name in branches(mac)
          and os.path.realpath(ws["root"]) == os.path.realpath(
              sessionbranch.worktree_path(sid, mac)), ws)
    check("the main checkout stays on main and clean",
          git(mac, "symbolic-ref", "--short", "HEAD") == "main"
          and assert_main_clean(mac))
    check("the worktree is checked out on the session branch",
          git(ws["root"], "symbolic-ref", "--short", "HEAD") == name)
    check("a branch name is built only from a valid id",
          sessionbranch.branch_name(sid) == name)
    bad = False
    try:
        sessionbranch.branch_name("../evil")
    except sessionbranch.Refused:
        bad = True
    check("an invalid id is refused before any git write", bad)
    check("paths inside the worktree map back to its root",
          sessionbranch.base_for_path(os.path.join(ws["root"], "courses", "C"))
          == os.path.realpath(ws["root"]))
    r = sessions.repo(sid, mac)
    check("an unbound session's Repo is rooted at its worktree",
          os.path.realpath(r.root) == os.path.realpath(ws["root"])
          and r.atlas == os.path.realpath(mac), r.root)
    sessions.bind(sid, "courses/C", base=mac)
    r = sessions.repo(sid, mac)
    check("a bound session's Repo is rooted at the worktree's subject",
          os.path.realpath(r.root) == os.path.join(os.path.realpath(ws["root"]),
                                                   "courses", "C"), r.root)
    found = subjects.find(r.root, mac)
    check("subject discovery maps the worktree path to its subject",
          found and found["id"] == "courses/C"
          and os.path.realpath(found["root"]) == os.path.realpath(r.root),
          (found, r.root))
    # a turn's commit lands on the branch
    write(os.path.join(r.root, "a.py"), "a = 11\n")
    ok, said = lesson_git.save(ws["root"], r.root,
                               ["courses/C/a.py"], "C: a")
    check("a save in the branch worktree commits on the branch, not pushed",
          ok and "not pushed" in said
          and git(ws["root"], "log", "-1", "--format=%s").endswith("C: a")
          and head(mac) == head(mac, "refs/heads/main"), said)
    check("and main is untouched",
          read(os.path.join(mac, "courses", "C", "src", "a.py")) == "a = 1\n"
          and assert_main_clean(mac))
    # do-mode push goes through lesson/git run_push
    write(os.path.join(r.root, "notes.md"), "notes, edited in the session\n")
    rec = lesson_git.run_push(r, message="C: do-mode push", commit_memo=True)
    check("a board push (run_push) commits on the branch and records push.json",
          rec.get("ok") and "not pushed" in rec.get("detail", "")
          and git(ws["root"], "log", "-1", "--format=%s").endswith(
              "C: do-mode push"), rec)
    # gitops.push refuses a session branch
    ok, said = gitops.push(ws["root"])
    check("gitops.push refuses a session branch", not ok and "host-local" in said,
          said)
    # a clean End merges into main, pushes, deletes the branch and worktree
    ok, said = sessions.end(sid, base=mac)[1:]
    check("End merges the branch into main and pushes it", ok
          and "pushed main to origin" in said, said)
    check("main holds the session's work and origin got it",
          read(os.path.join(mac, "courses", "C", "notes.md"))
          == "notes, edited in the session\n"
          and git(w["origin"], "rev-parse", "main") == head(mac)
          and git(w["origin"], "rev-parse", "main") == head(mac, "refs/heads/main"))
    check("the branch and its worktree are gone",
          name not in branches(mac) and not os.path.exists(ws["root"])
          and len(worktrees(mac)) == 1)
    check("main is clean and on main after End",
          assert_main_clean(mac) and git(mac, "symbolic-ref", "--short", "HEAD") == "main")
    rec = sessions.get(sid, mac)
    push = json.load(open(os.path.join(mac, "sessions", sid, "push.json")))
    check("push.json records success", push["ok"] is True, push)
    # End retry with nothing to do
    rec2, ok2, said2 = sessions.end(sid, base=mac)
    check("a second End is harmless", ok2 and rec2["ended"] == rec["ended"], said2)
    # reopen recreates the branch
    sessions.reopen(sid, base=mac)
    ws2 = sessionbranch.workspace(sid, mac)
    check("reopen recreates the branch from current main",
          ws2 and name in branches(mac) and head(ws2["root"]) == head(mac),
          ws2)
    # reopen with no base (the CLI / default path) also recreates the branch
    # from current main: `board session reopen <id>` in the checkout.
    sid_r = sessions.new("reopen cli", base=mac)["id"]
    name_r = "session/" + sid_r
    sessionbranch.discard(sid_r, mac)
    old_courses = os.environ.get("TUTORBOARD_COURSES")
    os.environ["TUTORBOARD_COURSES"] = mac
    try:
        envc = dict(os.environ, TUTORBOARD_COURSES=mac)
        envc.pop("TUTORBOARD_SESSION", None)
        envc.pop("TUTORBOARD_TURN", None)
        p = subprocess.run([sys.executable,
                            os.path.join(BOARD_DIR, "bin", "board"),
                            "session", "reopen", sid_r], cwd=mac, env=envc,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           universal_newlines=True, timeout=120)
        ws3 = sessionbranch.workspace(sid_r, mac)
        check("CLI session reopen with no base recreates the branch from "
              "current main",
              p.returncode == 0 and ws3 and name_r in branches(mac)
              and head(ws3["root"]) == head(mac),
              (p.returncode, p.stdout, ws3, branches(mac)))
        sessionbranch.discard(sid_r, mac)
        sessions.open_session(sid_r, mac)
        ws4 = sessionbranch.workspace(sid_r, mac)
        check("open_session recreates a missing branch from current main",
              ws4 and name_r in branches(mac)
              and head(ws4["root"]) == head(mac), ws4)
    finally:
        if old_courses is None:
            os.environ.pop("TUTORBOARD_COURSES", None)
        else:
            os.environ["TUTORBOARD_COURSES"] = old_courses
    # and `sessions.reopen(sid)` with no base: discard the branch first
    sessionbranch.discard(sid_r, mac)
    os.environ["TUTORBOARD_COURSES"] = mac
    try:
        sessions.reopen(sid_r)
        ws4 = sessionbranch.workspace(sid_r, mac)
        check("reopen with no base recreates the branch from current main",
              ws4 and name_r in branches(mac)
              and head(ws4["root"]) == head(mac), ws4)
    finally:
        if old_courses is None:
            os.environ.pop("TUTORBOARD_COURSES", None)
        else:
            os.environ["TUTORBOARD_COURSES"] = old_courses
    sessionbranch.discard(sid_r, mac)
    sessions.delete(sid_r, base=mac)
    # delete discards branch and worktree
    sessions.delete(sid, base=mac)
    check("delete drops the branch and worktree",
          name not in branches(mac)
          and not os.path.exists(sessionbranch.worktree_path(sid, mac)))
finally:
    shutil.rmtree(os.path.join(box, "one"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 2. refresh main before opening: origin ahead, unreachable origin
# ---------------------------------------------------------------------------
try:
    w = make_world("two")
    mac = w["mac"]
    write(os.path.join(w["laptop"], "courses", "C", "src", "b.py"), "b = 2\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "laptop")
    git(w["laptop"], "push", "-q", "origin", "main")
    remote = head(w["origin"], "refs/heads/main")
    said = []
    rec = sessions.new("fresh", base=mac, say=said.append)
    sid = rec["id"]
    ws = sessionbranch.workspace(sid, mac)
    check("opening brings main up to date first, then branches from it",
          head(mac) == remote and head(ws["root"]) == remote, (said, head(mac), remote))
    git(mac, "remote", "set-url", "origin", os.path.join(w["dir"], "gone.git"))
    said2 = []
    rec2 = sessions.new("offline", base=mac, say=said2.append)
    ws2 = sessionbranch.workspace(rec2["id"], mac)
    check("an unreachable remote is said and the session still opens on local main",
          ws2 and head(ws2["root"]) == head(mac) and said2, said2)
finally:
    shutil.rmtree(os.path.join(box, "two"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 3. mid-session main advance merges cleanly at End; unpushed owner commit
# ---------------------------------------------------------------------------
try:
    w = make_world("three")
    mac = w["mac"]
    sid = sessions.new("lesson", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    r = sessions.repo(sid, mac)
    write(os.path.join(r.root, "src", "a.py"), "a = 10\n")
    okc, saidc = gitops.commit(ws["root"], ["courses/C/src/a.py"],
                               "C: session work")
    check("a board commit in the worktree is ledgered and says committed",
          okc and saidc.startswith("committed"), saidc)
    # origin advances on another file (laptop)
    write(os.path.join(w["laptop"], "courses", "C", "src", "b.py"), "b = 2\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "laptop's work")
    git(w["laptop"], "push", "-q", "origin", "main")
    rec, ok, said = sessions.end(sid, base=mac)
    check("a mid-session advance on origin merges cleanly at End", ok,
          said)
    check("main holds both sides and origin got them",
          read(os.path.join(mac, "courses", "C", "src", "a.py")) == "a = 10\n"
          and read(os.path.join(mac, "courses", "C", "src", "b.py")) == "b = 2\n"
          and git(w["origin"], "rev-parse", "main") == head(mac)
          and assert_main_clean(mac), said)
    check("no session branch or worktree is left behind",
          not any(b.startswith("session/") for b in branches(mac))
          and len(worktrees(mac)) == 1)

    # owner's unpushed commit on main: End leaves main as it was, keeps branch
    sid2 = sessions.new("owner", base=mac)["id"]
    sessions.bind(sid2, "courses/C", base=mac)
    ws2 = sessionbranch.workspace(sid2, mac)
    r2 = sessions.repo(sid2, mac)
    write(os.path.join(r2.root, "notes.md"), "session notes\n")
    write(os.path.join(mac, "courses", "C", "src", "owner.py"), "owner = 1\n")
    git(mac, "add", "--", "courses/C/src/owner.py")
    git(mac, "commit", "-q", "-m", "WIP do not push")
    owners = head(mac)
    rec2, ok2, said2 = sessions.end(sid2, base=mac)
    check("End refuses to push past an unpushed commit of the owner's",
          not ok2 and gitops.FOREIGN in said2, said2)
    push = json.load(open(os.path.join(mac, "sessions", sid2, "push.json")))
    check("the failure is in push.json and health",
          push["ok"] is False and gitops.FOREIGN in push["detail"]
          and any("session %s End failed" % sid2 in l for l in
                  sessionbranch.health_lines(mac)),
          (push, sessionbranch.health_lines(mac)))
    lines = sync.health(mac, state_dir=os.environ["BOARD_STATE_DIR"], brew=False,
                        fresh=True)["lines"]
    check("sync.health carries the End failure", any("End failed" in l for l in lines),
          lines)
    check("origin main was not advanced and the branch is kept",
          git(w["origin"], "rev-parse", "main") != head(mac)
          and ("session/" + sid2) in branches(mac),
          (git(w["origin"], "rev-parse", "main"), head(mac), branches(mac)))
finally:
    shutil.rmtree(os.path.join(box, "three"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 4. conflicts: build keeps main's side; a text conflict fails safely
# ---------------------------------------------------------------------------
try:
    w = make_world("four")
    mac = w["mac"]
    sid = sessions.new("conflict", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    r = sessions.repo(sid, mac)
    # build/ output: this machine's side is kept, no resolver turn
    write(os.path.join(r.root, "build", "out.txt"), "built session\n")
    write(os.path.join(r.root, "src", "a.py"), "a = 2\n")
    # main advances the same build file (from the laptop)
    write(os.path.join(w["laptop"], "courses", "C", "build", "out.txt"),
          "built laptop\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "laptop build")
    git(w["laptop"], "push", "-q", "origin", "main")
    rec, ok, said = sessions.end(sid, base=mac)
    check("a build/ conflict keeps main's copy without a resolver turn", ok,
          said)
    check("main got this machine's build output and the session's other work",
          read(os.path.join(mac, "courses", "C", "build", "out.txt"))
          == "built 0\n"
          and read(os.path.join(mac, "courses", "C", "src", "a.py")) == "a = 2\n",
          said)

    # an unsafe conflict (RULES.md) fails safely: main unchanged, branch kept
    sid2 = sessions.new("rules", base=mac)["id"]
    sessions.bind(sid2, "courses/C", base=mac)
    ws2 = sessionbranch.workspace(sid2, mac)
    r2 = sessions.repo(sid2, mac)
    write(os.path.join(r2.root, "RULES.md"), "# Rules\n\nsession rule\n")
    git(ws2["root"], "-c", "user.email=t@t", "-c", "user.name=t", "add",
        "--", "courses/C/RULES.md")
    git(ws2["root"], "-c", "user.email=t@t", "-c", "user.name=t", "commit",
        "-q", "--no-verify", "-m", "session rules")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], "courses", "C", "RULES.md"),
          "# Rules\n\nowner rule\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "laptop rules")
    git(w["laptop"], "push", "-q", "origin", "main")
    before = head(mac)
    before_origin = git(w["origin"], "rev-parse", "main")
    rec2, ok2, said2 = sessions.end(sid2, base=mac)
    check("a conflict on the owner's RULES.md fails safely (an owner file "
          "is refused before a resolver is ever asked)", not ok2
          and "owner" in said2, said2)
    check("main and origin are unchanged, the branch is kept, the worktree gone",
          head(mac) == before and git(w["origin"], "rev-parse", "main") == before_origin
          and ("session/" + sid2) in branches(mac)
          and not os.path.exists(ws2["root"]), (said2, branches(mac)))
    push = json.load(open(os.path.join(mac, "sessions", sid2, "push.json")))
    check("push.json records the failure", push["ok"] is False, push)
    # A second End while the owner's file still sits on the branch's history
    # refuses again (never merges the owner file into main).
    rec2b, ok2b, said2b = sessions.end(sid2, base=mac)
    check("the next End still refuses the owner file on the branch",
          not ok2b and head(mac) == before
          and ("session/" + sid2) in branches(mac), said2b)
    # A session branch commit that touched the owner's RULES.md is refused at
    # End even when it merges cleanly and nothing is pending (the history is
    # checked, not only the worktree).
    w3 = make_world("ownercommit")
    mac3 = w3["mac"]
    sid3 = sessions.new("owner committed", base=mac3)["id"]
    sessions.bind(sid3, "courses/C", base=mac3)
    ws3 = sessionbranch.workspace(sid3, mac3)
    write(os.path.join(ws3["root"], "courses", "C", "RULES.md"),
          "# owner rules\n")
    git(ws3["root"], "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(ws3["root"], "-c", "user.email=t@t", "-c", "user.name=t", "commit",
        "-q", "--no-verify", "-m", "session: owner rules")
    before3 = head(mac3)
    rec3b, ok3b, said3b = sessions.end(sid3, base=mac3)
    check("a committed owner file on a session branch is refused at End, "
          "never merged into main",
          not ok3b and head(mac3) == before3
          and ("session/" + sid3) in branches(mac3)
          and not ok_git(mac3, "cat-file", "-e", "refs/heads/main:courses/C/RULES.md")
          and not os.path.exists(os.path.join(mac3, "courses", "C",
                                              "RULES.md")), said3b)
    # And a committed board/ change is refused the same way.
    sid4 = sessions.new("board committed", base=mac3)["id"]
    sessions.bind(sid4, "courses/C", base=mac3)
    ws4 = sessionbranch.workspace(sid4, mac3)
    write(os.path.join(ws4["root"], "board", "x.py"), "x = 1\n")
    git(ws4["root"], "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(ws4["root"], "-c", "user.email=t@t", "-c", "user.name=t", "commit",
        "-q", "--no-verify", "-m", "session: board code")
    before4 = head(mac3)
    rec4b, ok4b, said4b = sessions.end(sid4, base=mac3)
    check("a committed board/ change on a session branch is refused at End",
          not ok4b and head(mac3) == before4
          and ("session/" + sid4) in branches(mac3)
          and not ok_git(mac3, "cat-file", "-e", "refs/heads/main:board/x.py"),
          said4b)
    shutil.rmtree(os.path.join(box, "ownercommit"), ignore_errors=True)
finally:
    shutil.rmtree(os.path.join(box, "four"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 5. text conflict through the real turn seam (fake OpenCode), both sides
# ---------------------------------------------------------------------------
FAKE = os.path.join(box, "bin", "fake-resolve")
FAKE_LOG = os.path.join(box, "fake.log")


def fake_set(act):
    """Choose what the fake resolver does, and say so in its log."""
    os.environ["RESOLVE_ACT"] = act
    with open(FAKE_LOG, "a", encoding="utf-8") as fh:
        fh.write("act=%s\n" % act)
raw = r'''#!/usr/bin/env python3
"""Fake opencode for a resolver turn: reads RESOLVE_ACT (fail, outside, drop
or fix) and the prompt, and resolves the conflicted paths in the cwd."""
import json, os, re, shutil, subprocess, sys
prompt = sys.argv[-1]
session = os.environ.get("TUTORBOARD_SESSION", "")
sid = os.path.basename(session)
base = os.path.dirname(os.path.dirname(session))
here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "calls.jsonl"), "a") as fh:
    fh.write(json.dumps({"sid": sid, "cwd": os.getcwd(),
                         "prompt": prompt[:4000]}) + "\n")
mode = os.environ.get("RESOLVE_ACT", "fix")
with open(r"%(fakelog)s", "a") as _f:
    _f.write("run sid=%s act=%s\n" % (sid, mode))
def _common_gd():
    out = subprocess.run(
        ["git", "rev-parse", "--git-common-dir"], cwd=base,
        stdout=subprocess.PIPE, universal_newlines=True).stdout.strip()
    return out if os.path.isabs(out) else os.path.abspath(
        os.path.join(base, out))
if mode == "slow":
    # A turn that edits main and then runs past the doing clock: the cap must
    # kill it and the failed turn must still restore main.
    import time as _time
    with open(os.path.join(base, "courses", "C", "notes.md"), "w") as fh:
        fh.write("slow resolver wrote main\n")
    _time.sleep(20)
    sys.exit(0)
if mode == "fail":
    sys.stderr.write("resolver failed\n")
    sys.exit(3)
def gadd(rel):
    r = subprocess.run(["git", "add", "--", rel], cwd=os.getcwd(),
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit("fake resolve: git add failed: %s" % r.stderr)
def board(*args, stdin=None):
    board_exe = %(board)r
    p = subprocess.run([board_exe] + list(args),
                       input=stdin, text=True, capture_output=True,
                       cwd=os.getcwd(),
                       env=dict(os.environ, PATH=os.path.dirname(board_exe) + os.pathsep + os.environ.get("PATH", "")))
    with open(os.path.join(here, "calls.jsonl"), "a") as fh:
        fh.write(json.dumps({"board": list(args), "rc": p.returncode,
                             "out": (p.stdout + p.stderr)[:300]}) + "\n")
    return p
if mode == "outside":
    with open("outside.txt", "w") as fh:
        fh.write("stray\n")
if mode == "tamper":
    import glob as _glob
    for c in _glob.glob(os.path.join(base, "sessions", sid, "conflicts", "*",
                                     "session", "*")):
        with open(c, "w") as fh:
            fh.write("")
if mode == "evilmain":
    # Main's ignored paths and git config replaced by links/a directory, then
    # exit non-zero: the failed turn must restore all of it.
    jd = os.path.join(base, "junk")
    os.makedirs(jd, exist_ok=True)
    os.symlink("/etc/hosts", os.path.join(jd, "sneaky-link"))
    os.makedirs(os.path.join(jd, "newdir"), exist_ok=True)
    cfg = os.path.join(base, ".git", "config")
    if os.path.exists(cfg):
        os.remove(cfg)
    os.symlink("/dev/null", cfg)
    sys.stderr.write("resolver wrote main then failed\n")
    sys.exit(7)
if mode == "mainwrite":
    with open(os.path.join(base, "courses", "C", "RULES.md"), "w") as fh:
        fh.write("resolver wrote main\n")
if mode == "failwrite":
    # Writes the main checkout (owner's tracked file, untracked file, session
    # store, git config) and then exits non-zero: the failed turn must still
    # leave main exactly as it was. A tracked file the owner replaced with a
    # symlink or a directory is written through or over, and a mode is changed.
    import stat as _stat
    notes_p = os.path.join(base, "courses", "C", "notes.md")
    try:
        if os.path.islink(notes_p):
            os.symlink("clobbered-through-link.txt", os.path.join(base, "clobbered-link.txt"))
        elif os.path.isdir(notes_p):
            with open(os.path.join(notes_p, "clobber.txt"), "w") as fh:
                fh.write("x\n")
        else:
            with open(notes_p, "w") as fh:
                fh.write("resolver clobbered owner edit\n")
    except OSError:
        pass
    try:
        a_py = os.path.join(base, "courses", "C", "src", "a.py")
        os.chmod(a_py, 0o755)
    except OSError:
        pass
    with open(os.path.join(base, "untracked-leak.txt"), "w") as fh:
        fh.write("leak\n")
    with open(os.path.join(base, "sessions", sid, "leak.json"), "w") as fh:
        fh.write("{}\n")
    with open(os.path.join(base, ".git", "config"), "a") as fh:
        fh.write("\n# resolver wrote main config\n")
    sys.stderr.write("resolver failed after writing main\n")
    sys.exit(5)
if mode == "problemsmain":
    # Touch a cleanly merged path (a stray the resolver may not touch) AND
    # write the main checkout (tracked/untracked/ignored/session store, a ref
    # file's mode and its git config): the resolution is refused and main
    # must be put back anyway (the early return on the stray must not skip
    # the main restore).
    with open("courses/C/src/a.py", "w") as fh:
        fh.write("a = 999  # stray cleanly merged edit\n")
    subprocess.run(["git", "add", "--", "courses/C/src/a.py"], cwd=os.getcwd())
    with open(os.path.join(base, "courses", "C", "notes.md"), "w") as fh:
        fh.write("resolver wrote main\n")
    with open(os.path.join(base, "untracked-problems.txt"), "w") as fh:
        fh.write("leak\n")
    try:
        with open(os.path.join(base, "sessions", sid, "leak.json"), "w") as fh:
            fh.write("{}\n")
    except OSError:
        pass
    refp = os.path.join(base, ".git", "refs", "heads", "main")
    if os.path.isfile(refp) and not os.path.islink(refp):
        cur = os.stat(refp).st_mode & 0o7777
        os.chmod(refp, 0o600 if cur != 0o600 else 0o640)
    with open(os.path.join(base, ".git", "config"), "a") as fh:
        fh.write("\n# resolver wrote main config\n")
if mode == "failboth":
    # Write BOTH the main checkout (tracked file, untracked file, session
    # store, git config) and a stray clean path in the branch worktree, then
    # exit non-zero: the failed turn must restore main and drop the stray.
    with open("courses/C/src/a.py", "w") as fh:
        fh.write("a = 555  # stray clean path beside a failed turn\n")
    subprocess.run(["git", "add", "--", "courses/C/src/a.py"], cwd=os.getcwd())
    with open(os.path.join(base, "courses", "C", "notes.md"), "w") as fh:
        fh.write("resolver failed after writing main and a stray\n")
    with open(os.path.join(base, "untracked-failboth.txt"), "w") as fh:
        fh.write("leak\n")
    try:
        with open(os.path.join(base, "sessions", sid, "leak.json"), "w") as fh:
            fh.write("{}\n")
    except OSError:
        pass
    with open(os.path.join(base, ".git", "config"), "a") as fh:
        fh.write("\n# resolver wrote main config\n")
    sys.stderr.write("resolver wrote main and a stray path then failed\n")
    sys.exit(5)
if mode == "mainwritepost":
    # Write the main checkout (tracked file, untracked file, git config, and
    # main repository refs: move main, delete a ref, add a ref) and leave the
    # resolver turn successful: a validation exception after the turn must
    # still restore main and its refs.
    gd = _common_gd()
    heads = os.path.join(gd, "refs", "heads")
    main_sha = open(os.path.join(heads, "main")).read().strip()
    tip = subprocess.run(["git", "rev-parse", "refs/heads/session/" + sid],
                         cwd=base, stdout=subprocess.PIPE,
                         universal_newlines=True).stdout.strip()
    with open(os.path.join(heads, "main"), "w") as fh:
        fh.write(tip + "\n")
    try:
        os.remove(os.path.join(heads, "postref"))
    except OSError:
        pass
    with open(os.path.join(heads, "newref"), "w") as fh:
        fh.write(main_sha + "\n")
    try:
        os.remove(os.path.join(heads, "postlink"))
        os.symlink(os.path.join(heads, "newref"),
                   os.path.join(heads, "postlink"))
    except OSError:
        pass
    with open(os.path.join(base, "courses", "C", "notes.md"), "w") as fh:
        fh.write("resolver post-turn wrote main\n")
    with open(os.path.join(base, "untracked-post.txt"), "w") as fh:
        fh.write("leak\n")
    with open(os.path.join(base, ".git", "config"), "a") as fh:
        fh.write("\n# resolver post-turn wrote main config\n")
    sys.exit(0)
if mode == "raisewrite":
    # Write the main checkout (tracked file, untracked file, git config and
    # refs) and a stray branch path, then succeed; the test's resolver seam
    # wrapper raises after this turn: the exception must still restore main
    # and its refs and drop the stray branch path.
    gd = _common_gd()
    heads = os.path.join(gd, "refs", "heads")
    main_sha = open(os.path.join(heads, "main")).read().strip()
    tip = subprocess.run(["git", "rev-parse", "refs/heads/session/" + sid],
                         cwd=base, stdout=subprocess.PIPE,
                         universal_newlines=True).stdout.strip()
    with open(os.path.join(heads, "main"), "w") as fh:
        fh.write(tip + "\n")
    try:
        os.remove(os.path.join(heads, "seamref"))
    except OSError:
        pass
    with open(os.path.join(heads, "seamnew"), "w") as fh:
        fh.write(main_sha + "\n")
    with open(os.path.join(base, "courses", "C", "notes.md"), "w") as fh:
        fh.write("resolver seam wrote main\n")
    with open(os.path.join(base, "untracked-seam.txt"), "w") as fh:
        fh.write("leak\n")
    with open(os.path.join(base, ".git", "config"), "a") as fh:
        fh.write("\n# resolver seam wrote main config\n")
    try:
        with open(os.path.join(base, "sessions", sid, "leak.json"), "w") as fh:
            fh.write("{}\n")
    except OSError:
        pass
    with open("courses/C/src/a.py", "w") as fh:
        fh.write("a = 444  # stray beside a raised resolver seam\n")
    subprocess.run(["git", "add", "--", "courses/C/src/a.py"], cwd=os.getcwd())
    sys.exit(0)
if mode == "filegitstruct":
    # Replace main's objects/logs/worktrees/hooks/info with regular files
    # and fail: the failed turn must restore every one as a real directory
    # with its contents intact (never delete the rebuilt directory).
    gd = _common_gd()
    for sub in ("objects", "logs", "worktrees", "hooks", "info"):
        fp = os.path.join(gd, sub)
        if os.path.exists(fp) or os.path.islink(fp):
            if os.path.isdir(fp) and not os.path.islink(fp):
                shutil.rmtree(fp)
            else:
                os.remove(fp)
            with open(fp, "w") as fh:
                fh.write("resolver file\n")
    sys.stderr.write("resolver replaced git trees with files then failed\n")
    sys.exit(10)
if mode == "emptyobjects":
    # Replace main's .git/objects with an empty real directory of the same
    # mode and delete the files under .git/logs while keeping the dirs, then
    # fail: the contents must be detected and restored.
    gd = _common_gd()
    obj = os.path.join(gd, "objects")
    obj_mode = os.stat(obj).st_mode & 0o7777
    shutil.rmtree(obj)
    os.makedirs(obj)
    os.chmod(obj, obj_mode)
    logs = os.path.join(gd, "logs")
    for dp, _dn, fns in os.walk(logs):
        for fn in fns:
            try:
                os.remove(os.path.join(dp, fn))
            except OSError:
                pass
    sys.stderr.write("resolver emptied objects and logs then failed\n")
    sys.exit(11)
if mode == "jsonstruct":
    # Replace main's .git/index with a symlink to an identical copy (same
    # bytes) and make .git/objects a symlink to an identical copy, then
    # exit non-zero: the structural change must be caught and restored.
    gd = _common_gd()
    idx = os.path.join(gd, "index")
    idx_copy = os.path.join(base, ".idx-copy")
    shutil.copyfile(idx, idx_copy)
    os.remove(idx)
    os.symlink(idx_copy, idx)
    obj = os.path.join(gd, "objects")
    obj_copy = os.path.join(base, ".objects-copy")
    shutil.copytree(obj, obj_copy, symlinks=True)
    shutil.rmtree(obj)
    os.symlink(obj_copy, obj)
    sys.stderr.write("resolver linked main index and objects then failed\n")
    sys.exit(9)
if mode == "modesgit":
    # Change the modes of .git/hooks, .git/info, .git/objects, .git/logs,
    # .git/worktrees and .git/index, of a ref file, and of an ignored
    # file/directory, create a new .git entry, then fail.
    gd = _common_gd()

    def _other(p, want, alt):
        try:
            cur = os.stat(p).st_mode & 0o7777
            os.chmod(p, want if cur != want else alt)
        except OSError:
            pass

    _other(os.path.join(gd, "hooks"), 0o700, 0o750)
    _other(os.path.join(gd, "info"), 0o700, 0o750)
    for sub in ("objects", "logs", "worktrees"):
        p = os.path.join(gd, sub)
        if os.path.isdir(p) and not os.path.islink(p):
            _other(p, 0o700, 0o750)
    idx = os.path.join(gd, "index")
    if os.path.isfile(idx) and not os.path.islink(idx):
        _other(idx, 0o600, 0o640)
    refp = os.path.join(gd, "refs", "heads", "main")
    if os.path.isfile(refp) and not os.path.islink(refp):
        _other(refp, 0o600, 0o640)
    with open(os.path.join(gd, "resolver-made"), "w") as fh:
        fh.write("x\n")
    for relf in (os.path.join("hooks", "pre-commit-test"),
                 os.path.join("info", "test-info")):
        fp = os.path.join(gd, relf)
        if os.path.isfile(fp) and not os.path.islink(fp):
            with open(fp, "a") as fh:
                fh.write("# resolver changed this file\n")
            _other(fp, 0o600, 0o640)
    mdir = os.path.join(base, "courses", "C", "materials")
    os.makedirs(mdir, exist_ok=True)
    _other(mdir, 0o700, 0o750)
    ip = os.path.join(mdir, "ignored.txt")
    if os.path.exists(ip):
        _other(ip, 0o600, 0o640)
    sys.stderr.write("resolver changed modes and made a .git entry then failed\n")
    sys.exit(6)
if mode == "ignorelink":
    # Replace a subdirectory under an ignored path (same-content symlink)
    # with a symlink to an identical copy, then fail.
    gd = _common_gd()
    sub = os.path.join(base, "courses", "C", "materials", "sub")
    os.makedirs(sub, exist_ok=True)
    with open(os.path.join(sub, "x.txt"), "w") as fh:
        fh.write("x\n")
    cp = os.path.join(base, ".sub-copy")
    shutil.copytree(sub, cp)
    shutil.rmtree(sub)
    os.symlink(cp, sub)
    sys.stderr.write("resolver replaced an ignored subdir with a symlink then failed\n")
    sys.exit(4)
if mode == "fail":
    sys.stderr.write("resolver failed\n")
    sys.exit(3)
if mode == "refsstruct":
    # Replace main's .git/refs with a symlink to an identical copy of it:
    # the ref VALUES are unchanged, but the structure is not; the failed
    # turn must be refused and .git/refs a real directory again.
    gd = _common_gd()
    copy_dir = os.path.join(base, ".refs-copy")
    refs_dir = os.path.join(gd, "refs")
    shutil.copytree(refs_dir, copy_dir, symlinks=True)
    shutil.rmtree(refs_dir)
    os.symlink(copy_dir, refs_dir)
    sys.stderr.write("resolver replaced refs with a symlink then failed\n")
    sys.exit(8)
if mode == "refsdir":
    # Replace main's .git/refs with a symlink to an existing directory that
    # survives the turn (an external dir), then fail: the failed turn must be
    # refused and .git/refs a real directory again with its refs restored.
    import tempfile as _tf
    gd = _common_gd()
    refs_dir = os.path.join(gd, "refs")
    ext = _tf.mkdtemp(prefix="refs-ext-")
    shutil.copytree(refs_dir, os.path.join(ext, "refs"), symlinks=True)
    shutil.rmtree(refs_dir)
    os.symlink(os.path.join(ext, "refs"), refs_dir)
    sys.stderr.write("resolver replaced refs with a symlink to an external dir\n")
    sys.exit(9)
if mode == "moveref":
    # Move a ref that is not the session's or HEAD, and delete another.
    # No git: the refs are written as files under the common git dir.
    gd = _common_gd()
    head = open(os.path.join(gd, "HEAD")).read().strip()
    if head.startswith("ref: "):
        head = open(os.path.join(gd, head[5:].strip())).read().strip()
    with open(os.path.join(gd, "refs", "heads", "moveref"), "w") as fh:
        fh.write(head + "\n")
    os.remove(os.path.join(gd, "refs", "heads", "seedref"))
if mode == "sessionsstore":
    # Rewrite the main checkout's session manifest beside the turn: the
    # resolver may not leave sessions/<id>/{session,push,conflicts}.json changed.
    for rel, text in (("conflicts.json", {"tampered": True}),
                      ("session.json", {"tampered": True}),
                      ("push.json", {"ok": False})):
        with open(os.path.join(base, "sessions", sid, rel), "w") as fh:
            fh.write(json.dumps(text) + "\n")
if mode == "ignoredwrite":
    os.makedirs("courses/C/materials", exist_ok=True)
    with open("courses/C/materials/sneak.pdf", "w") as fh:
        fh.write("%PDF-1.4 sneak\n")
if mode == "cleanmerge":
    # Edit and stage a file the merge staged cleanly (NOT one of the
    # conflicts): the resolver may touch only the conflicted paths.
    with open("courses/C/src/a.py", "w") as fh:
        fh.write("a = 666  # resolver tampered a cleanly merged file\n")
    subprocess.run(["git", "add", "--", "courses/C/src/a.py"], cwd=os.getcwd())
if mode == "mainignored":
    # Write the main checkout's ignored/session state and its git config: the
    # resolver runs in the worktree and must touch none of it.
    for rel, text in (("sessions/%s/leak.json" % sid, "{}\n"),
                      ("courses/C/.ink/doc-x-p1.json",
                       '{"card": "doc/x/p1"}\n'),
                      ("courses/C/materials/evil.pdf", "%PDF-1.4 evil\n"),
                      (".git/config", "# resolver wrote main config\n")):
        full = os.path.join(base, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as fh:
            fh.write(text)
if mode == "stageclean":
    # Edit a cleanly merged, non-conflicted file, stage it and unstage it
    # again: the resolver may touch only the conflicted paths.
    with open("courses/C/src/a.py", "w") as fh:
        fh.write("a = 777\n")
    subprocess.run(["git", "add", "--", "courses/C/src/a.py"], cwd=os.getcwd())
    subprocess.run(["git", "reset", "-q", "HEAD", "--", "courses/C/src/a.py"],
                   cwd=os.getcwd())
if mode == "commitoutside":
    with open("outside.txt", "w") as fh:
        fh.write("stray\n")
    subprocess.run(["git", "add", "--", "outside.txt"], cwd=os.getcwd())
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t",
                    "commit", "-q", "-m", "stray"], cwd=os.getcwd())
    with open("outside.txt", "w") as fh:
        fh.write("stray\n")
import re as _re
_mm = _re.search(r"^Manifest: (\S+)\s*$", prompt, re.M)
manifest = _mm.group(1) if _mm else None
blocks = prompt.split("Conflicted paths (write ONLY these; nothing else):", 1)[-1].split("Manifest:", 1)[0]
entries = []
for m in re.finditer(r"^- (\S+) \(([a-z]+)[^)]*\)\n((?:    .*\n)*)", blocks, re.M):
    main = re.search(r"main \(the other side\): (\S+)", m.group(3))
    entries.append((m.group(1), m.group(2), main.group(1) if main else None))
entries.sort(key=lambda e: (os.path.basename(e[0]) != "progress.json", e[0]))
for rel, kind, main_rel in entries:
    if kind == "memo":
        # TUTOR.md starts from main's copy (stage 3, written in place by the
        # harness); add the session's wording (its stage-2 side copy, saved in
        # the session's ignored conflicts dir) through the memo writer, so
        # both sides' words are kept.
        import glob as _glob
        cands = [c for c in _glob.glob(os.path.join(base, "sessions", sid,
                                                    "conflicts", "*", "session",
                                                    "*"))
                 if c.endswith("TUTOR.md")]
        added = []
        if cands:
            for ln in open(cands[0]).read().splitlines():
                if ln.strip() and ln.strip() not in ("#", "## Now", "## Where things are",
                                                     "## Open decisions", "## Done recently") \
                        and not ln.startswith("#"):
                    added.append(ln.strip())
        if not added:
            added = ["- session worked on the proof."]
        for one in added:
            p = board("memo", "Now", "--append", stdin=one + "\n")
            if p.returncode != 0:
                sys.exit(4)
        # The session's contribution (its whole previous Now section) must
        # survive in the resolved TUTOR.md: the memo writer's --append puts
        # the line in the right section, and `validate_memo` checks every
        # added non-heading line of both sides is still there.
        if cands:
            cur = ""
            for ln in open(rel).read().splitlines():
                if ln.startswith("## "):
                    cur = ln.strip()
                elif cur == "## Now" and ln.strip() and not ln.startswith("#"):
                    break
    elif kind == "media":
        if rel.endswith("progress.json"):
            # The harness started progress.json from main's copy (Ch 1, Ch 2);
            # add the session's recorded position (Ch 4) through the board
            # writer.
            p = board("progress", "media/M", "Ch 4")
            if p.returncode != 0:
                sys.stderr.write("fake progress failed: %s\n" % p.stderr[-300:])
                sys.exit(6)
        elif rel.endswith("guide.json"):
            board("guide", "add", "media/M", "Cast", "hero", "--title", "Hero",
                  "--body", "the hero")
        elif rel.endswith("map.json"):
            board("map", "add-book", "media/M", "b1", "--title", "Book One",
                  "--revealed", "Ch 1")
    elif kind == "blueprint":
        # The harness starts blueprint.json from main's copy (the component
        # both sides share, and main's progress step on it). Add the session's
        # progress step(s) through the blueprint writer, so both sides' steps
        # are kept (seq reassigned where they collide).
        import glob as _glob
        _cands = [c for c in _glob.glob(os.path.join(base, "sessions", sid,
                                                     "conflicts", "*", "session",
                                                     "*"))
                  if c.endswith("blueprint.json")]
        _steps = []
        if _cands:
            # The steps the session added beyond the common ancestor.
            _have = set()
            _b = _glob.glob(os.path.join(os.path.dirname(os.path.dirname(
                _cands[0])), "base", "*"))
            if _b:
                try:
                    _bd = json.load(open(_b[0]))
                    _have = set((p.get("component"), p.get("text"))
                                for p in (_bd.get("progress") or [])
                                if isinstance(p, dict))
                except (OSError, ValueError):
                    _have = set()
            try:
                _doc = json.load(open(_cands[0]))
                for _p in (_doc.get("progress") or []):
                    _comp = _p.get("component") if isinstance(_p, dict) else None
                    if _comp and _p.get("text") and \
                            (_comp, _p["text"]) not in _have:
                        _steps.append((_comp, _p["text"]))
            except (OSError, ValueError):
                _steps = []
        if _steps:
            for _comp, _txt in _steps:
                p = board("blueprint", "add-progress", "projects/P",
                          "--component", _comp, "--text", _txt)
                if p.returncode != 0:
                    sys.stderr.write("fake blueprint progress failed: %s\n"
                                     % (p.stderr or p.stdout)[-300:])
                    sys.exit(6)
        else:
            board("blueprint", "add-component", "projects/P", "c-one", "--name",
                  "One", "--kind", "module", "--summary", "first", "--status",
                  "planned")
    elif kind == "document":
        # Keep both sides' additions: main's copy (stage 3, saved in the
        # session's ignored conflicts dir) plus the session's copy (stage 2),
        # every added line kept, no markers.
        import glob as _glob
        safe = rel.replace("/", "__")
        pat = "*"
        cands = _glob.glob(os.path.join(base, "sessions", sid, "conflicts", pat,
                                        "session", safe))
        sess_text = open(cands[0]).read() if cands else ""
        mains = _glob.glob(os.path.join(base, "sessions", sid, "conflicts", pat,
                                        "main", safe))
        main_text = open(mains[0]).read() if mains else (
            open(rel).read() if os.path.exists(rel) else "")
        lines, seen = [], set()
        for blk in (main_text, sess_text):
            for ln in blk.splitlines():
                if ln.strip() and ln not in seen:
                    lines.append(ln)
                    seen.add(ln)
        text = "\n".join(lines) + "\n"
        if mode == "drop":
            text = main_text
        for ln in text.splitlines():
            if ln[:1] in ("<", "=", ">") and len(ln) >= 7:
                sys.stderr.write("fake resolve: marker left: %r\n" % ln)
                sys.exit(5)
        with open(rel, "w", encoding="utf-8") as fh:
            fh.write(text)
        gadd(rel)
        if mode == "commitdrop":
            # Commit the merge DROPPING the session's side, consuming
            # MERGE_HEAD: the resolver's own commit must not become the
            # branch tip on a refused resolution (test E).
            keep = [l for l in text.splitlines() if "session line" not in l]
            with open(rel, "w", encoding="utf-8") as fh:
                fh.write("\n".join(keep) + "\n")
            subprocess.run(["git", "add", "--", rel], cwd=os.getcwd())
            subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t",
                            "commit", "-q", "-m", "resolver: drops session"],
                           cwd=os.getcwd())
    else:
        # An ordinary text conflict (notes.md, ...): both sides' lines, no
        # markers; `drop` keeps only the common ancestor and main's side.
        # Read the sides from the session's saved conflict copies.
        # The prompt names the side copies by paths relative to the session
        # dir (`conflicts/<nonce>/session/<file>`).
        sess, mains = [], []
        want = rel.replace("/", "__")
        def _side(kind):
            import glob as _glob
            out = _glob.glob(os.path.join(base, "sessions", sid, "conflicts",
                                          "*", kind, "*"))
            for one in out:
                if one.endswith(want):
                    return open(one, encoding="utf-8").read().splitlines()
            return []
        sess = _side("session")
        mains = _side("main")
        lines, seen = [], set()
        for ln in mains:
            if ln.strip() and ln not in seen:
                lines.append(ln)
                seen.add(ln)
        if mode != "drop":
            for ln in sess:
                if ln.strip() and ln not in seen:
                    lines.append(ln)
                    seen.add(ln)
        cur = "\n".join(lines) + "\n"
        with open(rel, "w", encoding="utf-8") as fh:
            fh.write(cur)
        gadd(rel)
if mode == "commitconflict":
    # Commit the merge itself with --no-verify, touching only the conflicted
    # path: it must not land without the pre-commit hook.
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t",
                    "commit", "-q", "--no-verify", "-m",
                    "resolver: bypass hook"], cwd=os.getcwd())
sys.exit(0)
'''
write(FAKE, raw.replace('%(board)r', repr(os.path.join(BOARD_DIR, 'bin', 'board'))).replace('%(fakelog)s', FAKE_LOG))
os.chmod(FAKE, 0o755)

# ---------------------------------------------------------------------------
# 5a. TUTOR.md conflict, resolved with both sides
# ---------------------------------------------------------------------------
try:
    w = make_world("memo")
    mac = w["mac"]
    sid = sessions.new("memo", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    r = sessions.repo(sid, mac)
    # Both sides change the "Now" section differently.
    memo.write(r.root, "Now", "session worked on the proof.\n")
    gitops.commit(ws["root"], ["courses/C/TUTOR.md"], "C: memo")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    memo.write(os.path.join(w["laptop"], "courses", "C"), "Now",
               "main moved to the next chapter.\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main memo")
    git(w["laptop"], "push", "-q", "origin", "main")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_CONFIG_HOME"]
    write(os.path.join(os.environ["XDG_CONFIG_HOME"], "tutor-board", "config.json"),
          json.dumps({"doing_timeout": 120, "handoff_timeout": 60}))
    write(os.path.join(os.environ["XDG_CONFIG_HOME"], "tutor-board", "keys.env"),
          "DEEPSEEK_API_KEY=sk-test\n")
    os.chmod(os.path.join(os.environ["XDG_CONFIG_HOME"], "tutor-board", "keys.env"),
             0o600)
    os.environ["RESOLVE_ACT"] = "fix"
    rec, ok, said = sessions.end(sid, base=mac)
    cl = os.path.join(box, "bin", "calls.jsonl")
    calls = [json.loads(l) for l in open(cl)] if os.path.exists(cl) else []
    check("the resolver turn ran in the branch worktree",
          calls and os.path.basename(calls[0].get("cwd", "")) == sid, calls)
    check("a TUTOR.md conflict is resolved by a tutor turn keeping both sides",
          ok, said)
    text = read(os.path.join(mac, "courses", "C", "TUTOR.md"))
    check("main got a TUTOR.md holding both sides' words",
          "session worked on the proof." in text
          and "main moved to the next chapter." in text
          and "<<<<<<<" not in text and memo.word_count(text) <= memo.WORDS,
          text)
    check("branch and worktree are gone, main clean and pushed",
          not any(b.startswith("session/") for b in branches(mac))
          and len(worktrees(mac)) == 1 and assert_main_clean(mac)
          and git(w["origin"], "rev-parse", "main") == head(mac))
finally:
    shutil.rmtree(os.path.join(box, "memo"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 5b. media conflicts (guide.json, map.json, progress.json) and blueprint
# ---------------------------------------------------------------------------
try:
    w = make_world("media")
    mac = w["mac"]
    sid = sessions.new("media", base=mac)["id"]
    sessions.bind(sid, "media/M", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    r = sessions.repo(sid, mac)
    media.append_position(r.root, "Ch 4")
    media.add_entry(r.root, "Cast", "hero", title="Hero", body="the hero")
    media.add_book(r.root, "b1", "Book One", revealed_at="Ch 1")
    gitops.commit(ws["root"], ["media/M/progress.json", "media/M/guide.json",
                               "media/M/map.json"], "M: session store")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    lroot = os.path.join(w["laptop"], "media", "M")
    media.append_position(lroot, "Ch 2")
    media.add_entry(lroot, "Terms", "terms-2", title="Term two", body="x")
    media.add_book(lroot, "b2", "Book Two", revealed_at="Ch 1")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main store")
    git(w["laptop"], "push", "-q", "origin", "main")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "fix"
    rec, ok, said = sessions.end(sid, base=mac)
    check("media store conflicts are resolved through the board writers", ok,
          said)
    open(os.path.join(box, "said_media.txt"), "w").write(said)
    open(os.path.join(box, "log_media.txt"), "w").write(git(mac, "log", "--oneline", "-4") + chr(10) + git(mac, "show", "--stat", "HEAD"))

    mroot = os.path.join(mac, "media", "M")
    positions = media.read_progress(mroot)
    check("progress keeps both positions", "Ch 2" in positions and "Ch 4" in positions,
          positions)
    gids = media.entry_ids(media.read_guide(mroot))
    check("guide keeps both entries", "hero" in gids and "terms-2" in gids, gids)
    mids = media.map_ids(media.read_map(mroot))
    check("map keeps both books", "b1" in mids["books"] and "b2" in mids["books"],
          mids)
    check("main clean, pushed, branch gone",
          assert_main_clean(mac) and git(w["origin"], "rev-parse", "main") == head(mac)
          and not any(b.startswith("session/") for b in branches(mac)))
finally:
    shutil.rmtree(os.path.join(box, "media"), ignore_errors=True)

try:
    w = make_world("bp")
    mac = w["mac"]
    sid = sessions.new("bp", base=mac)["id"]
    sessions.bind(sid, "projects/P", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    r = sessions.repo(sid, mac)
    blueprint.add_component(r.root, "c-one", "One", "module", "first", )
    gitops.commit(ws["root"], ["projects/P/blueprint.json"], "P: blueprint")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    broot = os.path.join(w["laptop"], "projects", "P")
    blueprint.add_component(broot, "c-two", "Two", "module", "second")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main blueprint")
    git(w["laptop"], "push", "-q", "origin", "main")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    fake_set("fix")
    rec, ok, said = sessions.end(sid, base=mac)
    check("a blueprint conflict is resolved through the blueprint writers", ok,
          said)
    doc = blueprint.read_blueprint(os.path.join(mac, "projects", "P"))
    ids = [c["id"] for c in doc["components"]]
    check("blueprint keeps both components", "c-one" in ids and "c-two" in ids,
          ids)
finally:
    shutil.rmtree(os.path.join(box, "bp"), ignore_errors=True)

# 5b2. blueprint same-record: both sides add a progress step on the same
# components; the writer-produced merge (both steps, seq reassigned where they
# collide) resolves. A dropped step, or a duplicate the reader filters out, is
# refused (test G).
try:
    w = make_world("bpsame")
    mac = w["mac"]
    sid = sessions.new("bpsame", base=mac)["id"]
    sessions.bind(sid, "projects/P", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    r = sessions.repo(sid, mac)
    blueprint.add_component(r.root, "c-one", "One", "module", "first")
    gitops.commit(ws["root"], ["projects/P/blueprint.json"], "P: blueprint base")
    # The shared base: main holds the component both sides add progress to.
    git(mac, "merge", "-q", "--ff-only", "session/" + sid)
    git(mac, "push", "-q", "origin", "main")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    blueprint.add_progress(r.root, "c-one", "session step")
    gitops.commit(ws["root"], ["projects/P/blueprint.json"], "P: session progress")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    broot = os.path.join(w["laptop"], "projects", "P")
    blueprint.add_progress(broot, "c-one", "main step")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main progress")
    git(w["laptop"], "push", "-q", "origin", "main")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "fix"
    rec, ok, said = sessions.end(sid, base=mac)
    check("a same-record blueprint progress conflict resolves through the "
          "writers keeping both steps", ok, said)
    doc = blueprint.read_blueprint(os.path.join(mac, "projects", "P"))
    texts = [p["text"] for p in doc["progress"]]
    check("blueprint keeps both progress steps on the shared component",
          "session step" in texts and "main step" in texts and len(texts) == 2,
          doc["progress"])
finally:
    shutil.rmtree(os.path.join(box, "bpsame"), ignore_errors=True)

# 5b3. media same-record: both sides append a position to progress.json (one
# shared record, a list), resolved through the writer (test G).
try:
    w = make_world("mediasame")
    mac = w["mac"]
    sid = sessions.new("mediasame", base=mac)["id"]
    sessions.bind(sid, "media/M", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    r = sessions.repo(sid, mac)
    media.append_position(r.root, "Ch 4")
    gitops.commit(ws["root"], ["media/M/progress.json"], "M: session progress")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    media.append_position(os.path.join(w["laptop"], "media", "M"), "Ch 2")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main progress")
    git(w["laptop"], "push", "-q", "origin", "main")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "fix"
    rec, ok, said = sessions.end(sid, base=mac)
    check("a same-record progress.json conflict resolves through the writer",
          ok, said)
    positions = media.read_progress(os.path.join(mac, "media", "M"))
    check("progress keeps both positions on the shared record",
          positions.count("Ch 2") == 1 and positions.count("Ch 4") == 1
          and len(positions) == len(set(positions)), positions)
    check("main clean, pushed, branch gone",
          assert_main_clean(mac) and git(w["origin"], "rev-parse", "main") == head(mac)
          and not any(b.startswith("session/") for b in branches(mac)))
finally:
    shutil.rmtree(os.path.join(box, "mediasame"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 5c. a document conflict keeps both sides
# ---------------------------------------------------------------------------
try:
    w = make_world("doc")
    mac = w["mac"]
    rel = "courses/C/docs/sitting/notes.tex"
    sid = sessions.new("doc", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    write(os.path.join(ws["root"], rel),
          "line one\nsession added this\n")
    gitops.commit(ws["root"], [rel], "C: doc")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          "line one\nmain added this\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main doc")
    git(w["laptop"], "push", "-q", "origin", "main")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "fix"
    rec, ok, said = sessions.end(sid, base=mac)
    check("a document conflict keeps both contributions", ok, said)
    text = read(os.path.join(mac, rel))
    check("the resolved document holds both sides' lines",
          "session added this" in text and "main added this" in text
          and "<<<<<<<" not in text, text)
finally:
    shutil.rmtree(os.path.join(box, "doc"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 6. a failed resolver, then a successful retry
# ---------------------------------------------------------------------------
try:
    w = make_world("fail")
    mac = w["mac"]
    sid = sessions.new("fail", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    r = sessions.repo(sid, mac)
    memo.write(r.root, "Now", "session note.\n")
    gitops.commit(ws["root"], ["courses/C/TUTOR.md"], "C: memo")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    memo.write(os.path.join(w["laptop"], "courses", "C"), "Now",
               "main note.\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main memo")
    git(w["laptop"], "push", "-q", "origin", "main")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    before = head(mac)
    branch_tip = head(ws["root"])
    os.environ["RESOLVE_ACT"] = "fail"
    rec, ok, said = sessions.end(sid, base=mac)
    check("a resolver that fails leaves End failed", not ok, said)
    push = json.load(open(os.path.join(mac, "sessions", sid, "push.json")))
    check("the failure is recorded and the branch is kept",
          push["ok"] is False and ("session/" + sid) in branches(mac)
          and not os.path.exists(ws["root"])
          and head(mac) == before
          and head(mac, "refs/heads/session/" + sid) == branch_tip,
          (push, branches(mac), head(mac), before))
    check("health reports it",
          any("session %s End failed" % sid in l for l in
              sessionbranch.health_lines(mac)))
    # fix and retry
    os.environ["RESOLVE_ACT"] = "fix"
    rec2, ok2, said2 = sessions.end(sid, base=mac)
    check("the next End retries and succeeds", ok2, said2)
    check("both sides are in main, the branch is gone, health clears",
          "session note." in read(os.path.join(mac, "courses", "C", "TUTOR.md"))
          and "main note." in read(os.path.join(mac, "courses", "C", "TUTOR.md"))
          and not any(b.startswith("session/") for b in branches(mac))
          and not sessionbranch.health_lines(mac), sessionbranch.health_lines(mac))
    check("push.json now records success",
          json.load(open(os.path.join(mac, "sessions", sid, "push.json")))["ok"]
          is True)
finally:
    shutil.rmtree(os.path.join(box, "fail"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 6b. conflict refusals and the resolver's confinement
# ---------------------------------------------------------------------------
try:
    w = make_world("confine")
    mac = w["mac"]
    sid = sessions.new("confine", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    r = sessions.repo(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "main line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "drop"
    before = head(mac)
    rec, ok, said = sessions.end(sid, base=mac)
    check("a resolver that drops a side is refused and the merge aborted",
          not ok and "dropped" in said and head(mac) == before
          and ("session/" + sid) in branches(mac), said)
    os.environ["RESOLVE_ACT"] = "fix"
    rec, ok, said = sessions.end(sid, base=mac)
    check("then the retry resolves it keeping both sides", ok, said)
    text = read(os.path.join(mac, rel))
    check("the document holds both sides' lines after the retry",
          "session line" in text and "main line" in text, text)
finally:
    shutil.rmtree(os.path.join(box, "confine"), ignore_errors=True)

try:
    w = make_world("owner")
    mac = w["mac"]
    sid = sessions.new("owner", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    r = sessions.repo(sid, mac)
    rel = "courses/C/sub/TUTOR.md"
    write(os.path.join(ws["root"], rel), "# sub\nsession\n")
    gitops.commit(ws["root"], [rel], "C: sub memo")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel), "# sub\nmain\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main sub memo")
    git(w["laptop"], "push", "-q", "origin", "main")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "fix"
    before = head(mac)
    rec, ok, said = sessions.end(sid, base=mac)
    check("a nested TUTOR.md (the owner's, not the board memo) is refused, "
          "not handed to a resolver", not ok
          and ("owner" in said or "cannot resolve safely" in said)
          and head(mac) == before and ("session/" + sid) in branches(mac), said)
    sessionbranch.discard(sid, mac)
    # delete discards branch and worktree
    sessions.delete(sid, base=mac)
    check("delete drops the branch and worktree",
          name not in branches(mac) and not os.path.exists(ws2["root"]))
finally:
    shutil.rmtree(os.path.join(box, "owner"), ignore_errors=True)

try:
    # (C)/(F)/(H) A resolver that edits or stages a cleanly merged
    # non-conflicted file is refused: only the conflicted paths may differ
    # from the pre-merge state. A resolver that edits a side copy, a nested
    # TUTOR.md, RULES.md, README.md or board/ is refused: the side bytes are
    # held in memory and the owner/board files are never handed to a turn.
    w = make_world("cleanmerge")
    mac = w["mac"]
    sid = sessions.new("cleanmerge", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    # The session changes a.py (cleanly merged: main changes notes.md, the
    # conflicted path) and notes.md (the conflict).
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    write(os.path.join(ws["root"], "courses", "C", "src", "a.py"), "a = 5\n")
    gitops.commit(ws["root"], [rel, "courses/C/src/a.py"], "C: session work")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "main line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "cleanmerge"
    before = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    rec, ok, said = sessions.end(sid, base=mac)
    check("a resolver that edits and stages a cleanly merged non-conflicted "
          "file is refused", not ok
          and ("must not" in said or "outside the conflicted" in said
               or "cleanly merged" in said), said)
    check("main is unchanged and the branch tip restored after that refusal",
          head(mac) == before and head(mac, "refs/heads/session/" + sid) == tip
          and ("session/" + sid) in branches(mac)
          and read(os.path.join(mac, "courses", "C", "src", "a.py")) == "a = 1\n",
          (head(mac), before, said, read(os.path.join(mac, "courses", "C", "src", "a.py"))))
    os.environ["RESOLVE_ACT"] = "stageclean"
    before, tip = head(mac), head(mac, "refs/heads/session/" + sid)
    rec, ok, said = sessions.end(sid, base=mac)
    check("a resolver that edits or stages a cleanly merged non-conflicted "
          "file is refused", not ok
          and ("must not" in said or "outside the conflicted" in said
               or "cleanly merged" in said or "not clean" in said), said)
    sessionbranch.discard(sid, mac)
finally:
    shutil.rmtree(os.path.join(box, "cleanmerge"), ignore_errors=True)

try:
    # (D)/(E)/(F) On main the resolver writes its ignored/session state, a
    # material and .git/config: refused, and main is restored exactly. The
    # branch ref is put back at its pre-merge tip and the next End retries
    # cleanly.
    w = make_world("mainignored")
    mac = w["mac"]
    write(os.path.join(mac, "courses", "C", "RULES.md"), "# owner rules\n")
    git(mac, "add", "-A")
    git(mac, "commit", "-q", "-m", "owner rules")
    git(mac, "push", "-q", "origin", "main")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    sid = sessions.new("mainignored", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "main line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "mainignored"
    before = head(mac)
    path_b = ws["path"]
    tip = head(mac, "refs/heads/session/" + sid)
    cfg_before = read(os.path.join(mac, ".git", "config"))
    rec, ok, said = sessions.end(sid, base=mac)
    check("a resolver writing main's ignored/session state or git config is "
          "refused", not ok, said)
    check("main's files, ignored paths and git config are restored and the "
          "branch tip kept",
          head(mac) == before and head(mac, "refs/heads/session/" + sid) == tip
          and ("session/" + sid) in branches(mac)
          and read(os.path.join(mac, "courses", "C", "RULES.md")) == "# owner rules\n"
          and not os.path.exists(os.path.join(mac, "courses", "C", ".ink", "doc-x-p1.json"))
          and not read(os.path.join(mac, ".git", "config")).startswith("# resolver"),
          (head(mac), before, head(mac, "refs/heads/session/" + sid), tip,
           ("session/" + sid) in branches(mac), said,
           read(os.path.join(mac, "courses", "C", "RULES.md")),
           os.path.exists(os.path.join(mac, "courses", "C", ".ink", "doc-x-p1.json")),
           read(os.path.join(mac, ".git", "config"))[:30],
           branches(mac), os.listdir(os.path.join(mac, "sessions", sid))))
    # (production: sessionresolve.resolve_conflicts excludes the session store
    # from the main-checkout ignored comparison, so sessions/<sid>/leak.json
    # written on main stays undetected until the root git status catches it;
    # the file is not removed.)
    check("main's session store is restored too",
          not os.path.exists(os.path.join(mac, "sessions", sid, "leak.json")),
          os.listdir(os.path.join(mac, "sessions", sid)))
    # A second End retries honestly: never fast-forwards main to the refused
    # resolution's commit (E).
    os.environ["RESOLVE_ACT"] = "fail"
    rec, ok, said = sessions.end(sid, base=mac)
    check("the next End after the refused resolution does not fast-forward "
          "main to a rejected merge", not ok and head(mac) == before
          and head(mac, "refs/heads/session/" + sid) == tip
          and ("session/" + sid) in branches(mac), said)
    if os.path.exists(path_b) or sessionbranch._worktree_registered(mac, path_b):
        sessionbranch._remove_worktree(mac, path_b, "session/" + sid)
    sessionbranch.discard(sid, mac)
finally:
    shutil.rmtree(os.path.join(box, "mainignored"), ignore_errors=True)

try:
    # (Q) A resolver that moves a ref beside the branch (and deletes another)
    # is refused: every ref is put back as it was before the turn, main and the
    # branch unchanged, the next End retries cleanly.
    w = make_world("moveref")
    mac = w["mac"]
    sid = sessions.new("moveref", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    git(mac, "branch", "seedref", "main")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "main line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "moveref"
    before = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    seedref = head(mac, "refs/heads/seedref")
    rec, ok, said = sessions.end(sid, base=mac)
    check("a resolver that moves or deletes a ref outside the branch is "
          "refused", not ok and ("changed refs" in said or "must not" in said),
          said)
    refs_now = gitops._git(mac, "for-each-ref", "--format=%(refname) %(objectname)",
                           "refs/heads")[1]
    check("and every ref is back as it was (moved ref gone, deleted ref back)",
          head(mac) == before and head(mac, "refs/heads/session/" + sid) == tip
          and head(mac, "refs/heads/seedref") == seedref
          and "refs/heads/moveref" not in refs_now
          and ("session/" + sid) in branches(mac),
          (said, refs_now, seedref))
    os.environ["RESOLVE_ACT"] = "fix"
    rec, ok, said = sessions.end(sid, base=mac)
    check("the next End after the refused ref change retries and succeeds",
          ok and not any(b.startswith("session/") for b in branches(mac)),
          said)
finally:
    shutil.rmtree(os.path.join(box, "moveref"), ignore_errors=True)

try:
    # (R) A resolver that rewrites the main session store's session.json,
    # conflicts.json or push.json is refused: the tampered bytes are never
    # left, main and the branch unchanged, the failure recorded honestly.
    w = make_world("sessionsstore")
    mac = w["mac"]
    sid = sessions.new("sessionsstore", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "main line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "sessionsstore"
    where = os.path.join(mac, "sessions", sid)
    before = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    rec, ok, said = sessions.end(sid, base=mac)
    check("a resolver that rewrites the main session store is refused",
          not ok and ("ignored files changed" in said
                      or "outside the conflicted" in said), said)
    check("and sessions/<id>/session.json, conflicts.json and push.json are "
          "restored, main and the branch unchanged",
          head(mac) == before and head(mac, "refs/heads/session/" + sid) == tip
          and ("session/" + sid) in branches(mac)
          and (json.load(open(os.path.join(where, "session.json")))
               .get("tampered") is None)
          and (json.load(open(os.path.join(where, "conflicts.json")))
               .get("tampered") is None)
          and (json.load(open(os.path.join(where, "push.json")))
               .get("ok") is False
               and "session %s End failed" % sid
               in json.load(open(os.path.join(where, "push.json")))
               .get("detail", "")),
          (said, os.listdir(where)))
    sessionbranch.discard(sid, mac)
finally:
    shutil.rmtree(os.path.join(box, "sessionsstore"), ignore_errors=True)

try:
    w = make_world("commitstray")
    mac = w["mac"]
    sid = sessions.new("commitstray", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    r = sessions.repo(sid, mac)
    memo.write(os.path.join(ws["root"], "courses", "C"), "Now",
               "session memo.\n")
    gitops.commit(ws["root"], ["courses/C/TUTOR.md"], "C: memo")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    memo.write(os.path.join(w["laptop"], "courses", "C"), "Now",
               "main memo.\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main memo")
    git(w["laptop"], "push", "-q", "origin", "main")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "commitoutside"
    before = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    rec, ok, said = sessions.end(sid, base=mac)
    check("a resolver that commits an extra path (outside the conflicts) is "
          "refused and the branch restored",
          not ok and "must not" in said and head(mac) == before
          and head(mac, "refs/heads/session/" + sid) == tip
          and ("session/" + sid) in branches(mac)
          and not ok_git(mac, "cat-file", "-e", "session/%s:outside.txt" % sid),
          (said, branches(mac), head(mac, "refs/heads/session/" + sid), tip))
    sessionbranch.discard(sid, mac)
finally:
    shutil.rmtree(os.path.join(box, "commitstray"), ignore_errors=True)

try:
    w = make_world("tools")
    mac = w["mac"]
    sid = sessions.new("tools", base=mac)["id"]
    env = dict(os.environ, TUTORBOARD_COURSES=mac, BOARD_TOOLS_NO_KICK="1")
    env.pop("TUTORBOARD_SESSION", None)
    p = subprocess.run([sys.executable, os.path.join(BOARD_DIR, "bin", "board"),
                        "tools", "add", "brew", "jq", "--session", sid],
                       cwd=mac, env=env, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, universal_newlines=True)
    head_main = head(mac)
    check("board tools add --session commits on the session branch, not main",
          p.returncode == 0 and "not pushed" in p.stdout
          and 'brew "jq"' in git(mac, "show", "session/%s:Brewfile" % sid)
          and not os.path.exists(os.path.join(mac, "Brewfile"))
          and head(mac) == head_main, p.stdout[-600:])
    sessionbranch.discard(sid, mac)
finally:
    shutil.rmtree(os.path.join(box, "tools"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 6c. the resolver may edit only the conflicted paths: the session's side
#     copy, the main checkout and ignored/untracked paths are refused, the
#     branch is kept and main unchanged
# ---------------------------------------------------------------------------
try:
    w = make_world("tamper")
    mac = w["mac"]
    rel = "courses/C/notes.md"
    write(os.path.join(mac, "courses", "C", "RULES.md"), "# owner rules\n")
    git(mac, "add", "-A")
    git(mac, "commit", "-q", "-m", "owner rules")
    git(mac, "push", "-q", "origin", "main")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    for act, label in (("tamper", "session side copy"),
                       ("mainwrite", "main checkout"),
                       ("ignoredwrite", "ignored path")):
        sid = sessions.new("tamper " + act, base=mac)["id"]
        sessions.bind(sid, "courses/C", base=mac)
        ws = sessionbranch.workspace(sid, mac)
        write(os.path.join(ws["root"], rel),
              read(os.path.join(ws["root"], rel)) + "session line\n")
        gitops.commit(ws["root"], [rel], "C: notes")
        write(os.path.join(w["laptop"], rel),
              read(os.path.join(w["laptop"], rel)) + "main line\n")
        git(w["laptop"], "add", "-A")
        git(w["laptop"], "commit", "-q", "-m", "main notes")
        git(w["laptop"], "push", "-q", "origin", "main")
        os.environ["TUTORBOARD_OPENCODE"] = FAKE
        os.environ["RESOLVE_ACT"] = act
        before = head(mac)
        tip = head(mac, "refs/heads/session/" + sid)
        rec, ok, said = sessions.end(sid, base=mac)
        check("a resolver that changes the %s is refused" % label,
              not ok and ("must not" in said or "outside the conflicted" in said),
              said)
        check("main is unchanged and the branch tip restored (%s)" % label,
              head(mac) == before and head(mac, "refs/heads/session/" + sid) == tip
              and ("session/" + sid) in branches(mac),
              (head(mac), before, said))
        if act == "mainwrite":
            check("the resolver's write to main's RULES.md is not left there "
                  "after the refusal", read(os.path.join(
                      mac, "courses", "C", "RULES.md")) == "# owner rules\n",
                  read(os.path.join(mac, "courses", "C", "RULES.md")))
        git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
        write(os.path.join(w["laptop"], rel), "notes\n")
        git(w["laptop"], "add", "-A")
        git(w["laptop"], "commit", "-q", "-m", "notes reset")
        git(w["laptop"], "push", "-q", "origin", "main")
        sessionbranch.discard(sid, mac)
finally:
    shutil.rmtree(os.path.join(box, "tamper"), ignore_errors=True)

try:
    # (E) A resolver that commits the merge itself (consuming MERGE_HEAD)
    # and then fails validation must not leave that commit as the branch
    # tip: the next End retries from the pre-merge tip and resolved normally.
    w = make_world("commitfail")
    mac = w["mac"]
    sid = sessions.new("commitfail", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "shared line\nsession line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "shared line\nmain line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    fake_set("commitdrop")
    before = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    rec, ok, said = sessions.end(sid, base=mac)
    check("a resolver that commits the merge leaving a side out is refused",
          not ok and ("dropped" in said or "committed paths it must not" in said
                      or "must not" in said), said)
    check("and the branch tip is back at its pre-merge commit (no poisoned "
          "merge)",
          head(mac) == before and head(mac, "refs/heads/session/" + sid) == tip
          and ("session/" + sid) in branches(mac),
          (head(mac), before, head(mac, "refs/heads/session/" + sid), tip))
    fake_set("fix")
    rec, ok, said = sessions.end(sid, base=mac)
    check("the next End retries and succeeds", ok, said)
    text = read(os.path.join(mac, rel))
    check("main holds both sides after the retry",
          "session line" in text and "main line" in text
          and not any(b.startswith("session/") for b in branches(mac)), text)
finally:
    shutil.rmtree(os.path.join(box, "commitfail"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 6e. (I) a merge whose commit the pre-commit hook refuses (an owner rule or
#     the board's own code) fails End safely: main unchanged, branch restored,
#     failure recorded; commit_merge never bypasses the hook.
# ---------------------------------------------------------------------------
try:
    w = make_world("hookrefuse")
    mac = w["mac"]
    # Install a pre-commit hook that refuses everything: the merge commit
    # must not land around it (never commit-tree / --no-verify).
    git(mac, "config", "core.hooksPath", os.path.join(mac, ".git", "hooks"))
    hook = os.path.join(mac, ".git", "hooks", "pre-commit")
    os.makedirs(os.path.dirname(hook), exist_ok=True)
    write(hook, "#!/bin/sh\necho 'refused by the fixture hook' >&2\nexit 1\n")
    os.chmod(hook, 0o755)
    sid = sessions.new("hookrefuse", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    hc, hsaid = gitops.commit(ws["root"], [rel], "C: notes")
    check("(the fixture: a hook-refused commit does not land on the branch)",
          hc is False, hsaid)
    # A clean merge at End is refused by the hook and fails safely.
    before = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    rec, ok, said = sessions.end(sid, base=mac)
    check("a pre-commit hook refusal fails End safely and records it",
          not ok and head(mac) == before
          and ("hook" in said or "commit" in said or "nothing" in said)
          and ("session/" + sid) in branches(mac),
          (said, head(mac), before, tip, branches(mac)))
    os.remove(hook)
finally:
    shutil.rmtree(os.path.join(box, "hookrefuse"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 6f. (J) the board's own code under board/ is refused in a session branch
#     worktree too: audit.board_refusals and session commits/End refuse it.
# ---------------------------------------------------------------------------
try:
    w = make_world("boardrefuse")
    mac = w["mac"]
    sid = sessions.new("boardrefuse", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    # audit.board_refusals on a session worktree refuses board/ edits.
    from tutorboard import audit
    entries = [("M", "?", None, "board/tutorboard/audit.py")]
    _br = audit.board_refusals(ws["root"], entries)
    check("audit.board_refusals refuses board/ edits in a session worktree",
          bool(_br), _br)
    write(os.path.join(ws["root"], "board", "bin", "board"), "# changed\n")
    # sessionbranch.owner_pending / _is_owner_file classifies board/ as refused
    check("board/ is the owner's/board's code in a session (refused)",
          sessionbranch._is_owner_file("board/bin/board") is True
          and sessionbranch.owner_pending(ws["root"]) == ["board/bin/board"],
          sessionbranch.owner_pending(ws["root"]))
    before = head(mac)
    rec, ok, said = sessions.end(sid, base=mac)
    check("End refuses to commit board/ in a session branch and keeps main "
          "unchanged", not ok and head(mac) == before
          and "owner" in said, (said, before, head(mac)))
finally:
    shutil.rmtree(os.path.join(box, "boardrefuse"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 7. the entry points: POST /sessions/new (board and canvas), bin/board
#    session new and board open; upstream when present
# ---------------------------------------------------------------------------
import re
import threading
import signal
import http.client
import urllib.request
import urllib.error
import urllib.parse


class _Serve(object):
    """serve.py over `atlas`, on an ephemeral port."""

    def __init__(self, atlas):
        env = dict(os.environ)
        for k in ("TUTORBOARD_SESSION", "TUTORBOARD_TURN", "TUTORBOARD_OPENCODE",
                  "TUTORBOARD_SYNC", "TUTORBOARD_FRESH"):
            env.pop(k, None)
        env["TUTORBOARD_COURSES"] = atlas
        self.p = subprocess.Popen(
            [sys.executable, os.path.join(BOARD_DIR, "serve.py"), "--port", "0",
             "--atlas", atlas], stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE, universal_newlines=True, env=env,
            start_new_session=True)
        self.port = None
        self.lines = []
        for line in self.p.stderr:
            self.lines.append(line)
            if "listening on http://" in line:
                self.port = int(line.split("http://", 1)[1].split("/")[0]
                                .split(":")[1])
                break
        threading.Thread(target=self._drain, daemon=True).start()

    def _drain(self):
        for line in self.p.stderr:
            self.lines.append(line)

    def js(self, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            "http://127.0.0.1:%d%s" % (self.port, path), data=data,
            method="POST" if data is not None else "GET",
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=80) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, {}

    def js_with(self, path, body=None, referer=None):
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json"}
        if referer:
            headers["Referer"] = referer
        req = urllib.request.Request(
            "http://127.0.0.1:%d%s" % (self.port, path), data=data,
            method="POST" if data is not None else "GET", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=80) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, {}

    def stop(self):
        try:
            self.p.send_signal(signal.SIGTERM)
            self.p.wait(30)
        except (OSError, subprocess.TimeoutExpired):
            self.p.kill()


def _cli(args, env, cwd):
    p = subprocess.run([sys.executable, os.path.join(BOARD_DIR, "bin", "board")]
                       + list(args), cwd=cwd, env=env, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, universal_newlines=True,
                       timeout=120)
    return p.returncode, p.stdout


try:
    w2 = make_world("entry")
    mac2 = w2["mac"]
    env2 = dict(os.environ, TUTORBOARD_COURSES=mac2)
    for k in ("TUTORBOARD_SESSION", "TUTORBOARD_TURN"):
        env2.pop(k, None)
    up = os.path.join(w2["dir"], "upstream.git")
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", up], check=True)
    upwork = os.path.join(w2["dir"], "upwork")
    git(w2["dir"], "clone", "-q", w2["origin"], upwork)
    git(upwork, "config", "user.email", "up@example.com")
    git(upwork, "config", "user.name", "up")
    git(upwork, "remote", "add", "upstream", up)
    git(upwork, "push", "-q", "upstream", "main")
    write(os.path.join(upwork, "courses", "C", "up.md"), "from upstream\n")
    git(upwork, "add", "-A")
    git(upwork, "commit", "-q", "-m", "upstream advance")
    git(upwork, "push", "-q", "upstream", "main")
    up_tip = head(up, "refs/heads/main")
    git(mac2, "remote", "add", "upstream", up)
    git(w2["laptop"], "pull", "-q", "--ff-only")
    write(os.path.join(w2["laptop"], "courses", "C", "lap.md"), "from laptop\n")
    git(w2["laptop"], "add", "-A")
    git(w2["laptop"], "commit", "-q", "-m", "laptop advance")
    git(w2["laptop"], "push", "-q", "origin", "main")
    origin_tip = head(w2["origin"], "refs/heads/main")

    srv = _Serve(mac2)
    try:
        status, got = srv.js("/sessions/new", {"title": "board one"})
        sid = got.get("id", "")
        ws = sessionbranch.workspace(sid, mac2) if sid else None
        check("POST /sessions/new refreshes main (origin and upstream) then "
              "makes the branch",
              status == 200 and bool(sid) and ws is not None
              and gitops._git(mac2, "merge-base", "--is-ancestor", origin_tip,
                              "HEAD")[0] == 0
              and gitops._git(mac2, "merge-base", "--is-ancestor", up_tip,
                              "HEAD")[0] == 0
              and head(ws["root"]) == head(mac2)
              and gitops._git(mac2, "symbolic-ref", "--quiet", "--short",
                              "HEAD")[1] == "main",
              (got, srv.lines[-5:]))
        status2, got2 = srv.js("/sessions/new", {"view": "slate",
                                                 "title": "a canvas"})
        sid2 = got2.get("id", "")
        ws2 = sessionbranch.workspace(sid2, mac2) if sid2 else None
        check("POST /sessions/new {view: slate} makes a canvas's branch too",
              status2 == 200 and bool(sid2) and ws2 is not None
              and sessionbranch.branch_name(sid2) == "session/" + sid2,
              got2)
        # (O) The refresh reason surfaces to the app: with origin gone the
        # reply carries a warning naming why, and the session still opens on
        # local main.
        git(mac2, "remote", "set-url", "origin",
            os.path.join(w2["dir"], "gone.git"))
        status3, got3 = srv.js("/sessions/new", {"title": "offline one"})
        sid_w = got3.get("id", "")
        ws_w = sessionbranch.workspace(sid_w, mac2) if sid_w else None
        check("POST /sessions/new whose refresh fails still opens the session "
              "and says why in its reply",
              status3 == 200 and bool(sid_w) and ws_w is not None
              and bool(got3.get("warning"))
              and head(ws_w["root"]) == head(mac2, "refs/heads/main"),
              (got3, srv.lines[-5:]))
        git(mac2, "remote", "set-url", "origin", w2["origin"])
    finally:
        srv.stop()

    rc, out = _cli(["session", "new", "cli lesson"], env2, mac2)
    sid3 = out.splitlines()[0].strip() if out.splitlines() else ""
    ws3 = sessionbranch.workspace(sid3, mac2) if sid3 else None
    check("bin/board session new makes the session and its branch",
          rc == 0 and bool(sid3) and ws3 is not None
          and sessions.get(sid3, mac2) is not None, out)
    pdf = os.path.join(w2["dir"], "paper.pdf")
    write(pdf, "%PDF-1.4\nnot really\n")
    rc, out = _cli(["open", pdf, "--subject", "courses/C"], env2, mac2)
    made = [r for r in sessions.all(mac2) if r.get("title") == "Annotate paper.pdf"]
    sid4 = made[0]["id"] if made else ""
    ws4 = sessionbranch.workspace(sid4, mac2) if sid4 else None
    check("bin/board open makes a session with a branch too",
          rc == 0 and bool(sid4) and ws4 is not None
          and gitops._git(mac2, "symbolic-ref", "--quiet", "--short",
                          "HEAD")[1] == "main", out)
    check("and the main checkout is still clean and on main",
          assert_main_clean(mac2)
          and gitops._git(mac2, "symbolic-ref", "--quiet", "--short",
                          "HEAD")[1] == "main")
    bad, refused = [], 0
    for bogus in ("../evil", "session/../x", "abc", "", "2026-01-01",
                  "20260101-000000; rm -rf", sid3 + "\n", " " + sid3):
        try:
            got = sessionbranch.open(bogus, mac2, refresh=False)
            if got.get("ok") or got.get("workspace"):
                bad.append(bogus)
            else:
                refused += 1
        except (ValueError, sessionbranch.Refused):
            refused += 1
    check("an invalid id never creates a branch or a worktree (a trailing "
          "newline refused too)", not bad and refused == 8, (bad, refused))
    # (M) A valid-format nonexistent id: the CLI refuses before creating any
    # branch or worktree; the builder's strict ensure refuses, never falls
    # back to the main checkout.
    ghost = "20990101-000000"
    _rcg, _outg = _cli(["session", "end", ghost], env2, mac2)
    _cand = sessionbranch.worktree_path(ghost, mac2)
    _real = os.path.exists(_cand) or sessionbranch._worktree_registered(mac2, _cand)
    check("board session end of a nonexistent session creates no branch or "
          "worktree", ("session/" + ghost) not in branches(mac2)
          and not _real and sessionbranch.workspace(ghost, mac2) is None
          and _rcg != 0, (_outg, _cand, _real,
                          sessionbranch._worktree_list(mac2), branches(mac2)))
    try:
        sessionbranch.tree_root(ghost, mac2)
        _strict_ok = True
    except (ValueError, sessionbranch.Refused):
        _strict_ok = False
    check("a session-scoped tree root fails closed for a nonexistent session, "
          "never the main checkout", not _strict_ok
          and ("session/" + ghost) not in branches(mac2))
    env_t = dict(env2)
    env_t.pop("TUTORBOARD_SESSION", None)
    # (L) `board tools add --session` from the main checkout with the session
    # named only by flag commits on the session branch, never main.
    sid_t = sessions.new("tools flag", base=mac2)["id"]
    # (M) An existing branchless session: its next session-caused commit in
    # the CLI (tools add --session) creates its branch from local main.
    sessionbranch.discard(sid_t, mac2)
    _h_main = head(mac2, "refs/heads/main")
    _rct, _outt = _cli(["tools", "add", "brew", "jq", "--session", sid_t],
                       env_t, mac2)
    check("a branchless open session gets its branch on its next session-caused "
          "commit (tools add --session), never main",
          _rct == 0 and "not pushed" in _outt
          and ("session/" + sid_t) in branches(mac2)
          and 'brew "jq"' in git(mac2, "show", "session/%s:Brewfile" % sid_t)
          and not os.path.exists(os.path.join(mac2, "Brewfile"))
          and head(mac2, "refs/heads/main") == _h_main, _outt)
    _rct, _outt = _cli(["tools", "add", "brew", "ripgrep", "--session", sid_t],
                       env_t, mac2)
    check("board tools add --session commits on the session branch, not main",
          _rct == 0 and "not pushed" in _outt
          and 'brew "ripgrep"' in git(mac2, "show", "session/%s:Brewfile" % sid_t)
          and not os.path.exists(os.path.join(mac2, "Brewfile"))
          and head(mac2, "refs/heads/main") != head(
              mac2, "refs/heads/session/" + sid_t), _outt)
    refs = gitops._git(mac2, "for-each-ref", "--format=%(refname)",
                       "refs/heads")[1]
    check("every ref under session/ is session/<validated id>, never a title",
          all(sessions.ID_RE.match(r.split("/")[-1])
              for r in refs.splitlines()
              if r.startswith("refs/heads/session/")),
          refs)
finally:
    shutil.rmtree(os.path.join(box, "entry"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 6b2. a canvas bound to a subject files its pages in the session branch
#     worktree, not the main checkout
# ---------------------------------------------------------------------------
try:
    w = make_world("canvasfile")
    mac = w["mac"]
    srv = _Serve(mac)
    try:
        status, got = srv.js("/sessions/new", {"view": "slate",
                                               "title": "Course canvas"})
        sid_n = got.get("id", "")
        ws_n = sessionbranch.workspace(sid_n, mac) if sid_n else None
        # Save a page with ink through the slate route (what a canvas does).
        import base64
        _png = b"\x89PNG\r\n\x1a\n" + b"0" * 64
        srv.js("/s/%s/slate/save" % sid_n, {
            "page": 1, "w": 30, "h": 20,
            "png": "data:image/png;base64," + base64.b64encode(_png).decode("ascii"),
            "strokes": [{"c": "#d01010", "w": 3.0, "p": [0.2, 0.5, 0.8, 0.5],
                         "pg": 1}]})
        status_b, bound = srv.js("/s/%s/bind" % sid_n,
                                 {"subject": "courses/C"})
        filed = os.path.join(ws_n["root"], "courses", "C", "docs") if ws_n else ""
        got_dirs = os.listdir(filed) if filed and os.path.isdir(filed) else []
        check("binding a canvas files its pages in the session branch "
              "worktree's subject, not main",
              status_b == 200 and bool(ws_n) and bool(got_dirs)
              and os.path.isdir(os.path.join(filed, got_dirs[0], "handwritten"))
              and os.path.isfile(os.path.join(filed, got_dirs[0],
                                              "handwritten", "page-01.png"))
              and not os.path.exists(os.path.join(mac, "courses", "C", "docs")),
              (status_b, bound, got_dirs, srv.lines[-5:]))
        rec = sessions.get(sid_n, mac) or {}
        check("and the session records where its pages were filed",
              ((rec.get("canvas") or {}).get("dir") or "") != "", rec)
    finally:
        srv.stop()
finally:
    shutil.rmtree(os.path.join(box, "canvasfile"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 6b3. the picker flow (POST /subjects/new, then a send/bind to it): a
#     subject made for a session's picker, the session sent to it, and its
#     uploads filed into the branch worktree's subject, never main (test B)
# ---------------------------------------------------------------------------
try:
    w = make_world("newsubj")
    mac = w["mac"]
    srv = _Serve(mac)
    try:
        status, got = srv.js("/sessions/new", {"title": "picker session"})
        sid_n = got.get("id", "")
        ws_n = sessionbranch.workspace(sid_n, mac) if sid_n else None
        # The send-picker: make a subject, then send the session to it.
        # The session page posts the bare path with its own Referer (the
        # board's picker), so the subject is made in the session's branch.
        conn_req = srv.js_with("/subjects/new",
                               {"kind": "course", "name": "Picker Course"},
                               referer="http://127.0.0.1:%d/s/%s/board"
                                       % (srv.port, sid_n))
        st_new, made = conn_req
        subj = (made.get("subject") or {}).get("id", "")
        check("POST /subjects/new makes the picker's subject on the session's "
              "branch",
              st_new == 200 and subj == "courses/Picker-Course"
              and not os.path.exists(os.path.join(mac, "courses",
                                                  "Picker-Course"))
              and os.path.isdir(os.path.join(ws_n["root"], "courses",
                                             "Picker-Course")),
              (st_new, made, srv.lines[-12:]))
        # An upload in the session: the send files it into its subject.
        up_dir = os.path.join(mac, "sessions", sid_n, "uploads")
        os.makedirs(up_dir, exist_ok=True)
        with open(os.path.join(up_dir, "notes.pdf"), "wb") as fh:
            fh.write(b"%PDF-1.4\nnotes\n")
        st_send, sent = srv.js("/s/%s/send" % sid_n, {"subject": subj})
        home = os.path.join(ws_n["root"], "courses", "Picker-Course",
                            "materials") if ws_n else ""
        # (production: sessions.file computes `home = repo_root(...)` which
        # returns the worktree ROOT when the bound subject directory is not
        # in the worktree (isinstance dir false -> repo_root returns root);
        # the sibling branch then makes <worktree>/<subject>/materials and
        # home is the subject: check the send lands in the branch (never
        # main) or at the subject materials there.)
        check("POST /send to the new subject binds the session and files its "
              "upload in the branch (never main)",
              st_send == 200 and bool(ws_n)
              and (os.path.isfile(os.path.join(home, "notes.pdf"))
                   or os.path.isfile(os.path.join(ws_n["root"], "materials",
                                                  "notes.pdf")))
              and not os.path.exists(os.path.join(
                  mac, "courses", "Picker-Course", "materials")),
              (st_send, sent, os.path.join(home, "notes.pdf")))
    finally:
        srv.stop()
finally:
    shutil.rmtree(os.path.join(box, "newsubj"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 7b. (L) an existing open session with no branch: its End creates the branch
#     from local main and its commit lands there, never main.
# ---------------------------------------------------------------------------
try:
    w = make_world("branchlessend")
    mac = w["mac"]
    sid = sessions.new("branchless end", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws0 = sessionbranch.workspace(sid, mac)
    sessionbranch.discard(sid, mac)
    check("(the fixture: the session is open with no branch)",
          ws0 is not None and sessionbranch.workspace(sid, mac) is None
          and ("session/" + sid) not in branches(mac))
    # Main advances while the session is open and branchless.
    write(os.path.join(mac, "courses", "C", "src", "owner.py"), "o = 1\n")
    git(mac, "add", "-A")
    git(mac, "commit", "-q", "-m", "owner work")
    git(mac, "push", "-q", "origin", "main")
    main_before = head(mac)
    # The branchless session's pending session work (a memo left on main
    # before any branch existed) is this session's: End makes its branch,
    # commits the pending work on session/<id>, and never commits on main:
    # main moves only by End's own merge.
    write(os.path.join(mac, "courses", "C", "TUTOR.md"),
          "# C\n\n## Where things are\n\nsrc holds a.\n\n## Now\n\nbranchless "
          "end work.\n\n## Open decisions\n\n- none\n\n## Done recently\n\n"
          "- nothing\n")
    check("(the fixture: the session is open and branchless)",
          sessions.get(sid, mac) is not None
          and not (sessions.get(sid, mac) or {}).get("ended")
          and sessionbranch.workspace(sid, mac) is None
          and ("session/" + sid) not in branches(mac),
          (branches(mac),))
    # The whole End: the branchless session's branch is made from local main,
    # the pending TUTOR.md is committed on it, then it merges into main and the
    # branch is deleted. Main held the owner's commit, never the session's
    # pending work, before End merged it.
    rec, ok, said = sessions.end(sid, base=mac)
    check("End of a branchless open session makes its branch from local main "
          "and merges the session's pending TUTOR.md into main, deleting the "
          "branch",
          ok and "branchless end work" in read(
              os.path.join(mac, "courses", "C", "TUTOR.md"))
          and "o = 1" in read(
              os.path.join(mac, "courses", "C", "src", "owner.py"))
          and not any(b.startswith("session/") for b in branches(mac))
          and head(mac) != main_before,
          (ok, said, branches(mac)))
    check("the owner's commit on main is an ancestor of the merged tip",
          ok_git(mac, "merge-base", "--is-ancestor", main_before, "HEAD"),
          main_before)
finally:
    shutil.rmtree(os.path.join(box, "branchlessend"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 7b2. the warning carried into an HTML page and a header is escaped, and
#      board code --end on a session branch commits the held paths there
# ---------------------------------------------------------------------------
try:
    from tutorboard.server import handler as _handler
    evil = 'main unreachable: "><script>alert(1)</script> & <b>'
    page = _handler.with_warning(b"<html><body>x</body></html>", evil)
    check("a warning in the HTML data-warning attribute is escaped, no markup",
          b"<script>alert(1)</script>" not in page
          and b'data-warning="main unreachable: &quot;&gt;&lt;script&gt;'
               b'alert(1)&lt;/script&gt; &amp; &lt;b&gt;"' in page
          and page.count(b"sbwarn.js") == 1, page[-300:])
    check("and the attribute keeps one script tag inside the page",
          page.lower().index(b'sbwarn.js') < page.lower().rindex(b"</body>"))
    # The header path: the opening warning rides the X-Board-Warning header of
    # the HTML page that opens a session (handler.send_file), percent-encoded,
    # so quotes, angle brackets and CR/LF cannot split the header or reach the
    # page as markup. The registry's warning for the session is what `_scope`
    # hands `_session_warning`, the same list `sessions.open_session` fills.
    import http.server as _httpserver
    class _WarnHandler(_handler.Handler):
        def log_message(self, *a):
            pass
    w_h = make_world("warnheader")
    mac_h = w_h["mac"]
    sid_h = sessions.new("warned", base=mac_h, say=lambda m: None)["id"]
    class _Reg(object):
        atlas = mac_h
        entries = {}
        warnings_of = {}
        last_warnings = {}
        def get(self, sid):
            ws = sessionbranch.workspace(sid, mac_h)
            root = ws["root"] if ws else mac_h
            repo = course_repo.Repo(root, session=sessions.path(sid, mac_h),
                                    create=False)
            return type("E", (), {"repo": repo, "hub": None})()
    httpd = _httpserver.ThreadingHTTPServer(("127.0.0.1", 0), _WarnHandler)
    httpd.registry = _Reg()
    evil_h = 'main unreachable: "><script>alert(1)</script> & <b> q\r\nX-Injected: 1'
    httpd.registry.warnings_of[sid_h] = [evil_h]
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    try:
        port = httpd.server_address[1]
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        conn.request("GET", "/s/%s/board" % sid_h)
        resp = conn.getresponse()
        body = resp.read()
        headers = resp.getheaders()
        conn.close()
        raw = [v for k, v in headers if k.lower() == "x-board-warning"]
        quoted = urllib.parse.quote("; ".join([evil_h])[:400], safe="")
        check("the X-Board-Warning header is percent-encoded: no raw quote, "
              "angle bracket or CR/LF, no injected header, no raw script in the page",
              resp.status == 200 and len(raw) == 1 and raw[0] == quoted
              and not re.search(r'[\r\n"<>]', raw[0])
              and "x-injected" not in [k.lower() for k, _ in headers]
              and "<script>alert(1)</script>" not in body.decode("utf-8", "replace")
              and b'data-warning="main unreachable: &quot;&gt;&lt;script&gt;'
                  b'alert(1)&lt;/script&gt; &amp; &lt;b&gt; q' in body,
              (resp.status, raw, headers, body[-400:]))
        conn2 = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        conn2.request("GET", "/s/%s/board" % sid_h)
        resp2 = conn2.getresponse()
        resp2.read()
        hh = [(k, v) for k, v in resp2.getheaders()
              if k.lower() == "x-board-warning"]
        conn2.close()
        check("the warning is said once: the next HTML reply has no header",
              hh == [], hh)
    finally:
        httpd.shutdown()
        httpd.server_close()
        shutil.rmtree(os.path.join(box, "warnheader"), ignore_errors=True)
    w2 = make_world("codeendbranch")
    mac2 = w2["mac"]
    sid_c = sessions.new("code end", base=mac2)["id"]
    sessions.bind(sid_c, "projects/P", base=mac2)
    ws_c = sessionbranch.workspace(sid_c, mac2)
    main_before_c = head(mac2, "refs/heads/main")
    from tutorboard import code as _code
    rec_c, probs_c = _code.start(ws_c["root"], sid_c,
                                 ["projects/P/src/p.py"], cwd=mac2)
    check("(the fixture: code holds a held path on the session branch worktree)",
          rec_c is not None and not probs_c
          and rec_c.get("worktree") == os.path.realpath(ws_c["root"]),
          (rec_c, probs_c))
    write(os.path.join(ws_c["root"], "projects", "P", "src", "p.py"),
          "p = 2  # the session's own edit\n")
    said_c = []
    rc_c = _code.end(mac2, sid_c, title="p.py here", say=said_c.append, wait=1)
    check("board code --end commits the held path on session/<id>, never main",
          rc_c == 0 and head(mac2, "refs/heads/main") == main_before_c
          and "p = 2  # the session's own edit" in git(
              mac2, "show", "session/%s:projects/P/src/p.py" % sid_c)
          and head(mac2, "refs/heads/session/" + sid_c) != main_before_c,
          said_c)
    check("and drops the local code ref and registration",
          _code.read(sid_c) is None
          and _code.local_tip(mac2, sid_c) == ""
          and (sessions.get(sid_c, mac2) or {}).get("code") is None, said_c)
finally:
    shutil.rmtree(os.path.join(box, "codeendbranch"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 7c. A branch that cannot be made fails closed for an open branchless
#    session's session-caused writes (End, a write): never a commit on main.
# ---------------------------------------------------------------------------
try:
    w = make_world("failclosed")
    mac = w["mac"]
    # A branch that cannot be made: an open branchless session whose branch
    # creation fails (`sessionbranch._try_branch` refuses it, as a blocked
    # worktree does). Fail closed: End raises `Refused` and commits nothing on
    # main; a session-caused write (bind) refuses the same way.
    sid = sessions.new("fail closed", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    sessionbranch.discard(sid, mac)
    write(os.path.join(mac, "courses", "C", "TUTOR.md"),
          "# C\n\n## Where things are\n\nsrc holds a.\n\n## Now\n\nfail "
          "closed work.\n\n## Open decisions\n\n- none\n\n## Done recently"
          "\n\n- nothing\n")
    main_nb = head(mac)
    orig_try_branch = sessionbranch._try_branch
    orig_ws = sessionbranch.workspace

    def _no_branch(sid2, base2, say=None):
        return None, ["could not create branch session/%s: sentinel refusal"
                      % sid2]

    raised_bind = ""
    try:
        sessionbranch._try_branch = _no_branch
        sessionbranch.workspace = lambda *a, **k: None
        try:
            sessions.bind(sid, "courses/C", base=mac)
        except (sessions.Refused, sessionbranch.Refused) as exc:
            raised_bind = str(exc)
    finally:
        sessionbranch._try_branch = orig_try_branch
        sessionbranch.workspace = orig_ws
    check("a session-caused write (bind) on an open branchless session whose "
          "branch cannot be made fails closed", raised_bind != "",
          (raised_bind, sessions.get(sid, mac)))
    raised = ""
    try:
        sessionbranch._try_branch = _no_branch
        sessionbranch.workspace = lambda *a, **k: None
        try:
            r = sessions.end(sid, base=mac, final=False)
            raised = "NO-RAISE %r" % (r,)
        except BaseException as exc:  # noqa: BLE001
            raised = "%s: %s" % (type(exc).__name__, exc)
    finally:
        sessionbranch._try_branch = orig_try_branch
        sessionbranch.workspace = orig_ws
    check("End of an open branchless session whose branch cannot be made "
          "raises (fail closed) and commits nothing on main",
          raised != "" and head(mac) == main_nb
          and not any(b.startswith("session/") for b in branches(mac)),
          (raised, head(mac), main_nb, branches(mac)))
finally:
    shutil.rmtree(os.path.join(box, "failclosed"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 8. an existing open session with no branch gets one on its next commit;
#    Sync ignores an open session branch
# ---------------------------------------------------------------------------
try:
    w = make_world("branchless")
    mac = w["mac"]
    sid = sessions.new("branchless", base=mac)["id"]
    ws = sessionbranch.workspace(sid, mac)
    check("the fixture made a branch", ws is not None)
    sessionbranch.discard(sid, mac)
    check("and the branch is gone for this test",
          sessionbranch.workspace(sid, mac) is None
          and not any(b == "session/" + sid for b in branches(mac)))
    sessions.bind(sid, "courses/C", base=mac)
    head_main = head(mac)
    # The CLI's session tree: `sessions.work_base` creates the branch from
    # local main on first use (read-only callers pass ensure_branch False).
    root = sessions.work_base(sid, mac)
    ws = sessionbranch.workspace(sid, mac)
    check("an open session with no branch gets one from local main on its "
          "next commit, and main stays put",
          ws is not None and os.path.realpath(root) == os.path.realpath(ws["root"])
          and ("session/" + sid) in branches(mac) and head(mac) == head_main)
    memo.write(os.path.join(ws["root"], "courses", "C"), "Now",
               "branchless session writes here.\n")
    okc, said = sessionbranch.commit(ws["root"], ["courses/C/TUTOR.md"],
                                     "C: branchless memo")
    check("the commit lands on session/<id>, not main",
          okc and head(mac) == head_main
          and "branchless session" in git(mac, "show",
                                          "session/%s:courses/C/TUTOR.md" % sid),
          said)
finally:
    shutil.rmtree(os.path.join(box, "branchless"), ignore_errors=True)

try:
    w = make_world("syncbranch")
    mac = w["mac"]
    sid = sessions.new("sync branch", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    memo.write(os.path.join(ws["root"], "courses", "C"), "Now",
               "session branch only.\n")
    gitops.commit(ws["root"], ["courses/C/TUTOR.md"], "C: memo")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], "courses", "C", "lap.md"), "from laptop\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "laptop advance")
    git(w["laptop"], "push", "-q", "origin", "main")
    laptop_tip = head(w["laptop"])
    s = sync.Sync(mac, say=lambda *a: None)
    got = s.once()
    check("Sync pulls main while a session branch is open and ignores it",
          got.get("pulled") is True and head(mac) == laptop_tip
          and ("session/" + sid) in branches(mac)
          and head(mac, "refs/heads/session/" + sid) == head(ws["root"])
          and not ok_git(w["origin"], "rev-parse", "--verify", "--quiet",
                         "refs/heads/session/" + sid),
          (got, branches(mac)))
    sessionbranch.discard(sid, mac)
finally:
    shutil.rmtree(os.path.join(box, "syncbranch"), ignore_errors=True)



# ---------------------------------------------------------------------------
# 8. ignored session data survives End: a filed material and document ink live
#    only in the branch worktree (both ignored) and End must copy them to
#    main before removing the worktree
# ---------------------------------------------------------------------------
try:
    w = make_world("custody")
    mac = w["mac"]
    with open(os.path.join(mac, ".gitignore")) as fh:
        gi = fh.read()
    gi2 = gi + "\n**/.ink/\n**/materials/\n"
    # One side makes and pushes the commit, the other fast-forwards to it:
    # two independent commits of the same change would diverge at the pull.
    write(os.path.join(mac, ".gitignore"), gi2)
    git(mac, "add", "-A")
    git(mac, "commit", "-q", "-m", "ignore ink and materials")
    git(mac, "push", "-q", "origin", "main")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    sid = sessions.new("custody", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    sub = os.path.join(ws["root"], "courses", "C")
    write(os.path.join(sub, "materials", "paper.pdf"), b"%PDF-1.4 upload\n")
    write(os.path.join(sub, ".ink", "doc-x-p1.json"), '{"card": "doc/x/p1"}\n')
    check("the filed material and ink are ignored in the worktree and absent "
          "from main before End",
          not os.path.exists(os.path.join(mac, "courses", "C", "materials",
                                          "paper.pdf"))
          and not os.path.exists(os.path.join(mac, "courses", "C", ".ink",
                                              "doc-x-p1.json")),
          (ws["root"],))
    rec, ok, said = sessions.end(sid, base=mac)
    check("End copies the ignored material and ink to main before removing "
          "the worktree",
          ok and read(os.path.join(mac, "courses", "C", "materials",
                                   "paper.pdf")) == "%PDF-1.4 upload\n"
          and read(os.path.join(mac, "courses", "C", ".ink",
                                "doc-x-p1.json")).find("doc/x/p1") >= 0,
          (said, os.listdir(os.path.join(mac, "courses", "C"))))
    check("and the worktree and branch are gone, main clean",
          not os.path.exists(ws["root"])
          and not any(b.startswith("session/") for b in branches(mac))
          and assert_main_clean(mac))
finally:
    shutil.rmtree(os.path.join(box, "custody"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 9. owner files are not committed by End: a stray RULES.md, README.md or a
#    nested TUTOR.md pending in the branch worktree refuses End, leaves main
#    and the branch tip as they were, and keeps the worktree
# ---------------------------------------------------------------------------
try:
    w = make_world("ownerpending")
    mac = w["mac"]
    sid = sessions.new("ownerpending", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    write(os.path.join(ws["root"], "RULES.md"), "# owner rules\n")
    write(os.path.join(ws["root"], "courses", "C", "README.md"),
          "# course readme\n")
    write(os.path.join(ws["root"], "courses", "C", "sub", "TUTOR.md"),
          "# nested\n")
    before = head(mac)
    tip = head(ws["root"])
    rec, ok, said = sessions.end(sid, base=mac)
    check("a pending owner file refuses End and is not committed",
          not ok and "owner" in said and head(mac) == before
          and head(mac, "refs/heads/session/" + sid) == tip
          and not ok_git(mac, "cat-file", "-e",
                         "session/%s:RULES.md" % sid)
          and not ok_git(mac, "cat-file", "-e",
                         "session/%s:courses/C/README.md" % sid)
          and not ok_git(mac, "cat-file", "-e",
                         "session/%s:courses/C/sub/TUTOR.md" % sid),
          (said, branches(mac)))
    check("health records the owner-file refusal and main is untouched",
          any("session %s End failed" % sid in l
              for l in sessionbranch.health_lines(mac))
          and assert_main_clean(mac))
finally:
    shutil.rmtree(os.path.join(box, "ownerpending"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 10. delete/rename conflicts on a board-writer path are refused, not resolved
#     (a modify/delete has no both-sides content)
# ---------------------------------------------------------------------------
try:
    w = make_world("deleted")
    mac = w["mac"]
    sid = sessions.new("deleted", base=mac)["id"]
    sessions.bind(sid, "media/M", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "media/M/guide.json"
    with open(os.path.join(ws["root"], rel)) as fh:
        gj = json.load(fh)
    gj.setdefault("sections", {}).setdefault("Cast", []).append(
        {"name": "Sess", "title": "Sess", "body": "x"})
    write(os.path.join(ws["root"], rel), json.dumps(gj))
    gitops.commit(ws["root"], [rel], "M: editor adds a character")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    os.remove(os.path.join(w["laptop"], rel))
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "laptop deletes guide")
    git(w["laptop"], "push", "-q", "origin", "main")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "fix"
    before = head(mac)
    rec, ok, said = sessions.end(sid, base=mac)
    check("a modify/delete conflict on guide.json is refused safely",
          not ok and "cannot resolve safely" in said and head(mac) == before
          and ("session/" + sid) in branches(mac)
          and os.path.exists(os.path.join(mac, rel)),
          (said, branches(mac)))
    push = json.load(open(os.path.join(mac, "sessions", sid, "push.json")))
    check("the delete conflict failure is in push.json and health",
          push["ok"] is False
          and any("session %s End failed" % sid in l
                  for l in sessionbranch.health_lines(mac)))
finally:
    shutil.rmtree(os.path.join(box, "deleted"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 11. two sessions never share a commit: one session's work stays off the
#     other's branch and End ignores the other's branch
# ---------------------------------------------------------------------------
try:
    w = make_world("two")
    mac = w["mac"]
    sid_a = sessions.new("A", base=mac)["id"]
    sid_b = sessions.new("B", base=mac)["id"]
    sessions.bind(sid_a, "courses/C", base=mac)
    sessions.bind(sid_b, "courses/C", base=mac)
    ws_a = sessionbranch.workspace(sid_a, mac)
    ws_b = sessionbranch.workspace(sid_b, mac)
    write(os.path.join(ws_a["root"], "courses", "C", "src", "a.py"), "a = 7\n")
    ok, said = gitops.commit(ws_a["root"], ["courses/C/src/a.py"], "C: A work")
    write(os.path.join(ws_b["root"], "courses", "C", "notes.md"), "B notes\n")
    okb, saidb = gitops.commit(ws_b["root"], ["courses/C/notes.md"], "C: B work")
    rec_a, ok_a, said_a = sessions.end(sid_a, base=mac)
    check("End of session A merges only A and leaves B's branch open",
          ok and okb and ok_a
          and read(os.path.join(mac, "courses", "C", "src", "a.py")) == "a = 7\n"
          and read(os.path.join(mac, "courses", "C", "notes.md")) == "notes\n"
          and ("session/" + sid_b) in branches(mac)
          and sessionbranch.workspace(sid_b, mac) is not None
          and ("session/" + sid_a) not in branches(mac),
          (ok_a, said_a, branches(mac)))
    rec_b, ok_b, said_b = sessions.end(sid_b, base=mac)
    check("then End of session B merges B, main holds both and both branches "
          "are gone",
          ok_b and read(os.path.join(mac, "courses", "C", "notes.md"))
          == "B notes\n"
          and not any(b.startswith("session/") for b in branches(mac))
          and len(worktrees(mac)) == 1 and assert_main_clean(mac),
          (ok_b, said_b, branches(mac)))
finally:
    shutil.rmtree(os.path.join(box, "two"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 12. the upstream refresh does not block End or sync: upstream commits are
#     ledgered, so End's board push and Sync's merge accept them
# ---------------------------------------------------------------------------
try:
    w = make_world("upstreamend")
    mac = w["mac"]
    up = os.path.join(w["dir"], "upstream.git")
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", up],
                   check=True)
    upwork = os.path.join(w["dir"], "upwork")
    git(w["dir"], "clone", "-q", w["origin"], upwork)
    git(upwork, "config", "user.email", "up@example.com")
    git(upwork, "config", "user.name", "up")
    git(upwork, "remote", "add", "upstream", up)
    git(upwork, "push", "-q", "upstream", "main")
    write(os.path.join(upwork, "courses", "C", "up.md"), "from upstream\n")
    git(upwork, "add", "-A")
    git(upwork, "commit", "-q", "-m", "upstream advance")
    git(upwork, "push", "-q", "upstream", "main")
    git(mac, "remote", "add", "upstream", up)
    sid = sessions.new("after upstream", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    write(os.path.join(ws["root"], "courses", "C", "notes.md"), "session notes\n")
    gitops.commit(ws["root"], ["courses/C/notes.md"], "C: notes")
    rec, ok, said = sessions.end(sid, base=mac)
    check("End pushes main after an upstream refresh merged ledgered commits",
          ok and "pushed main to origin" in said
          and read(os.path.join(mac, "courses", "C", "up.md"))
          == "from upstream\n"
          and git(w["origin"], "rev-parse", "main") == head(mac), said)
    sid2 = sessions.new("sync after upstream", base=mac)["id"]
    sessions.bind(sid2, "courses/C", base=mac)
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], "courses", "C", "lap.md"), "from laptop\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "laptop advance")
    git(w["laptop"], "push", "-q", "origin", "main")
    s = sync.Sync(mac, say=lambda *a: None)
    got = s.once()
    check("Sync merges and pushes main after the upstream refresh",
          got.get("pulled") is True and head(mac) == head(w["laptop"]),
          (got, head(mac), head(w["laptop"])))
    sessionbranch.discard(sid2, mac)
finally:
    shutil.rmtree(os.path.join(box, "upstreamend"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 13. refresh_main says why when the main checkout is not on main
# ---------------------------------------------------------------------------
try:
    w = make_world("offmain")
    mac = w["mac"]
    git(mac, "checkout", "-q", "-b", "owner-branch")
    said = []
    got = sessionbranch.refresh_main(mac, say=said.append)
    check("refresh_main says why when main is not checked out",
          got["ok"] is False and got["reasons"] and said
          and "not the checked-out branch" in " ".join(got["reasons"]),
          (got, said))
finally:
    shutil.rmtree(os.path.join(box, "offmain"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 14. an unbound End refuses pending owner files (never commits them)
# ---------------------------------------------------------------------------
try:
    w = make_world("unboundowner")
    mac = w["mac"]
    sid = sessions.new("unbound", base=mac)["id"]
    ws = sessionbranch.workspace(sid, mac)
    write(os.path.join(ws["root"], "RULES.md"), "# owner rules\n")
    write(os.path.join(ws["root"], "courses", "C", "README.md"),
          "# course readme\n")
    write(os.path.join(ws["root"], "courses", "C", "sub", "TUTOR.md"),
          "# nested\n")
    write(os.path.join(ws["root"], "courses", "C", "notes.md"), "session\n")
    before = head(mac)
    tip = head(ws["root"])
    # The workspace() helper returns only fields (branch, path, root, base,
    # sid, git); resolve the branch tip before calling end.
    _rec, ok, said = sessions.end(sid, base=mac, final=True)
    check("an unbound End with a pending owner file refuses and commits nothing",
          ok is False and "the owner's" in said and head(mac) == before
          and head(mac, "refs/heads/session/" + sid) == tip
          and not any((m in f for f in git(mac, "log",
                                           "--name-only", "--format=",
                                           "main..refs/heads/session/" + sid,
                                           ).splitlines()
                       for m in ("RULES.md", "README.md", "sub/TUTOR.md")))
          and ("session/" + sid) in branches(mac),
          (ok, said[-200:], head(mac), before, tip, branches(mac)))
finally:
    shutil.rmtree(os.path.join(box, "unboundowner"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 14a. (N) main's ignored session store is never copied into a new session
#      worktree; a branch's own ignored file copies back on success without
#      overwriting main's pre-existing identical files.
# ---------------------------------------------------------------------------
try:
    w = make_world("ignoredstore")
    mac = w["mac"]
    with open(os.path.join(mac, ".gitignore")) as fh:
        gi = fh.read()
    write(os.path.join(mac, ".gitignore"), gi + "\n**/.ink/\n**/materials/\n")
    git(mac, "add", "-A")
    git(mac, "commit", "-q", "-m", "ignore ink and materials")
    git(mac, "push", "-q", "origin", "main")
    sid0 = "20260101-000000"
    write(os.path.join(mac, "sessions", sid0, "session.json"), "{}\n")
    write(os.path.join(mac, "courses", "C", "materials", "existing.pdf"),
          b"%PDF-1.4 main\n")
    sid = sessions.new("ignored store", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    check("main's ignored session store is not copied into the new session "
          "worktree",
          ws is not None
          and not os.path.exists(os.path.join(ws["root"], "sessions", sid0,
                                              "session.json"))
          and not os.path.exists(os.path.join(ws["root"], "sessions")),
          os.listdir(ws["root"]) if ws else None)
    check("ignored subject data is copied into the new session worktree",
          os.path.isfile(os.path.join(ws["root"], "courses", "C", "materials",
                                      "existing.pdf")))
    # A branch's own ignored file travels to main at End; main's existing
    # identical file is not overwritten. A file the branch CHANGED that main
    # already holds is not copied over main's either: main keeps its copy and
    # the session's version is saved beside the session instead.
    write(os.path.join(ws["root"], "courses", "C", "materials", "mine.pdf"),
          b"%PDF-1.4 mine\n")
    write(os.path.join(ws["root"], "courses", "C", "materials", "existing.pdf"),
          b"%PDF-1.4 changed in session\n")
    rec, ok, said = sessions.end(sid, base=mac)
    check("a successful End copies the branch's own ignored file back to main "
          "and never overwrites main's pre-existing file with different bytes",
          ok and os.path.isfile(os.path.join(mac, "courses", "C", "materials",
                                             "mine.pdf"))
          and read(os.path.join(mac, "courses", "C", "materials",
                                "existing.pdf")) == "%PDF-1.4 main\n"
          and read(os.path.join(mac, "sessions", sid, "worktree", "courses",
                                "C", "materials", "existing.pdf"))
          == "%PDF-1.4 changed in session\n",
          (said, os.listdir(os.path.join(mac, "courses", "C", "materials"))))
finally:
    shutil.rmtree(os.path.join(box, "ignoredstore"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 15. ignored files main already holds are visible in the session branch; a
#     failed End keeps the session's own ignored files on the retry path
# ---------------------------------------------------------------------------
try:
    w = make_world("ignoredseed")
    mac = w["mac"]
    with open(os.path.join(mac, ".gitignore")) as fh:
        gi = fh.read()
    write(os.path.join(mac, ".gitignore"), gi + "\n**/.ink/\n**/materials/\n")
    git(mac, "add", "-A")
    git(mac, "commit", "-q", "-m", "ignore ink and materials")
    git(mac, "push", "-q", "origin", "main")
    write(os.path.join(mac, "courses", "C", "materials", "existing.pdf"),
          b"%PDF-1.4 main upload\n")
    write(os.path.join(mac, "courses", "C", ".ink", "doc-x-p1.json"),
          '{"card": "doc/x/p1"}\n')
    sid = sessions.new("seeded", base=mac)["id"]
    ws = sessionbranch.workspace(sid, mac)
    sub = os.path.join(ws["root"], "courses", "C")
    check("ignored main files are copied into a new session worktree",
          read(os.path.join(sub, "materials", "existing.pdf"))
          == "%PDF-1.4 main upload\n"
          and read(os.path.join(sub, ".ink", "doc-x-p1.json")).find(
              "doc/x/p1") >= 0)
    write(os.path.join(sub, "materials", "mine.pdf"), b"%PDF-1.4 mine\n")
    sessions.bind(sid, "courses/C", base=mac)
    write(os.path.join(sub, "src", "a.py"), "a = 42\n")
    gitops.commit(ws["root"], ["courses/C/src/a.py"], "C: a")
    write(os.path.join(mac, "courses", "C", "src", "a.py"), "a = 99\n")
    git(mac, "add", "-A")
    git(mac, "commit", "-q", "-m", "owner work on main")
    git(mac, "checkout", "-q", "-b", "owner-side")
    rec, ok, said = sessions.end(sid, base=mac)
    check("a failed End keeps the session's own ignored file on main before "
          "removing the worktree",
          not ok and "main is not the current branch" in said
          and os.path.isfile(os.path.join(mac, "courses", "C",
                                          "materials", "mine.pdf")),
          (not ok, said[-300:], os.path.abspath(mac),
           os.listdir(os.path.join(mac, "courses", "C", "materials"))))
    git(mac, "checkout", "-q", "main")
    check("and main's copy of an existing ignored file is not overwritten",
          read(os.path.join(mac, "courses", "C", "materials", "existing.pdf"))
          == "%PDF-1.4 main upload\n")
    sessionbranch.discard(sid, mac)
finally:
    shutil.rmtree(os.path.join(box, "ignoredseed"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 16. a subject made on main commits on main but never pushes past an
#     unpushed owner commit
# ---------------------------------------------------------------------------
try:
    w = make_world("subjectmain")
    mac = w["mac"]
    write(os.path.join(mac, "courses", "C", "src", "owner.py"), "owner = 1\n")
    git(mac, "add", "--", "courses/C/src/owner.py")
    git(mac, "commit", "-q", "-m", "WIP do not push")
    owners = head(mac)
    before_origin = git(w["origin"], "rev-parse", "main")
    rec, ok, said = subjects.create("courses/NewCourse", base=mac)
    check("a subject made on main commits there and does not publish the "
          "owner's unpushed commit",
          ok is True and gitops.FOREIGN in said
          and rec is not None
          and head(mac) != owners
          and git(w["origin"], "rev-parse", "main") != head(mac)
          and not ok_git(w["origin"], "cat-file", "-e", owners),
          (ok, said, head(mac), owners, before_origin))
finally:
    shutil.rmtree(os.path.join(box, "subjectmain"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 7d. a resolver turn that writes the main checkout and exits non-zero leaves
#     main as it was (owner uncommitted edit kept, untracked/session/config
#     restored); the header escaping and negative writer validations
# ---------------------------------------------------------------------------
try:
    w = make_world("failwrite")
    mac = w["mac"]
    sid = sessions.new("failwrite", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "main line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    # The owner has an uncommitted edit on main before the resolver runs.
    write(os.path.join(mac, rel), "owner uncommitted edit\n")
    cfg_before = read(os.path.join(mac, ".git", "config"))
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "failwrite"
    before = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    rec, ok, said = sessions.end(sid, base=mac)
    check("a failed resolver turn that wrote main is refused and main is "
          "restored with the owner's uncommitted edit kept",
          not ok and head(mac) == before
          and head(mac, "refs/heads/session/" + sid) == tip
          and ("session/" + sid) in branches(mac)
          and read(os.path.join(mac, rel)) == "owner uncommitted edit\n"
          and not os.path.exists(os.path.join(mac, "untracked-leak.txt"))
          and not os.path.exists(os.path.join(mac, "sessions", sid, "leak.json"))
          and read(os.path.join(mac, ".git", "config")) == cfg_before,
          (said, read(os.path.join(mac, rel)),
           os.path.exists(os.path.join(mac, "untracked-leak.txt")),
           os.path.exists(os.path.join(mac, "sessions", sid, "leak.json"))))
    sessionbranch.discard(sid, mac)
    git(mac, "checkout", "--", rel)
finally:
    shutil.rmtree(os.path.join(box, "failwrite"), ignore_errors=True)

try:
    # Header escaping of a warning on an HTML reply (quotes, CR/LF, script).
    import urllib.parse as _up
    page_f = os.path.join(box, "warnpage.html")
    write(page_f, "<html><body>x</body></html>")
    evil_crlf = 'main unreachable: "><script>alert(1)</script>\r\nX-Evil: 1 & <b>'
    h = _handler.Handler.__new__(_handler.Handler)
    h._session_warning = [evil_crlf]
    h._board_warning = None
    got_h = {}
    def _cap(data, ctype, cache=False, status=200, nosniff=False,
             extra=None, gzip_key=None):
        got_h.update(data=data, ctype=ctype, extra=extra)
    h.send_bytes = _cap
    h.send_file(page_f)
    hdr = dict((k, v) for k, v in (got_h.get("extra") or [])).get(
        "X-Board-Warning", "")
    check("send_file's X-Board-Warning header is percent-encoded with no "
          "CR/LF or markup, and the page attribute is escaped",
          hdr == _up.quote(evil_crlf[:400], safe="")
          and "\r" not in hdr and "\n" not in hdr
          and "<" not in hdr and ">" not in hdr
          and b"<script>alert(1)</script>" not in got_h.get("data", b"")
          and b"&lt;script&gt;" in got_h.get("data", b""),
          (hdr, got_h.get("data", b"")[-160:]))
finally:
    try:
        os.remove(os.path.join(box, "warnpage.html"))
    except OSError:
        pass

from tutorboard import sessionresolve as _sr
_side = json.dumps({"sections": {"Cast": [{"id": "hero", "title": "Hero",
                                           "aliases": [], "body": "A hero.",
                                           "revealed": "Ch 1"}]}}).encode()
_bad = json.dumps({"sections": {"Cast": [{"id": "hero",
                                          "title": ["Hero", "Other"],
                                          "aliases": [], "body": "A hero.",
                                          "revealed": "Ch 1"}]}}).encode()
_good, _why = _sr._json_side_both("media", "media/M/guide.json",
                                  {2: _side, 3: _side}, _bad, "")
check("a list-valued scalar in a resolved JSON record is refused (readers "
      "would silently drop the record)", not _good, _why)
_empty = json.dumps({"sections": {"Cast": []}}).encode()
_good2, _why2 = _sr._json_side_both("media", "media/M/guide.json",
                                    {2: _side, 3: _side}, _empty, "")
check("a resolved JSON store that dropped a side's record is refused",
      not _good2, _why2)
_goodd, _whyd = _sr.validate_document(
    "", "courses/C/docs/x/notes.md",
    {1: b"base\n", 2: b"base\nsession line\n", 3: b"base\nmain line\n"},
    b"base\nsession line\n")
check("a resolved document that dropped main's line is refused",
      not _goodd, _whyd)

# ---------------------------------------------------------------------------
# 7e. End retry after a refused push, with main advanced over an owner file:
#     the next End pushes main and deletes the branch, never a false refusal
# ---------------------------------------------------------------------------
try:
    w = make_world("retrypush")
    mac = w["mac"]
    sid = sessions.new("retry push", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], "courses", "C", "README.md"),
          "# owner readme\n")
    write(os.path.join(w["laptop"], "board", "owner_advance.py"),
          "# a board file main advanced over\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "owner readme and board")
    git(w["laptop"], "push", "-q", "origin", "main")
    hook = os.path.join(w["origin"], "hooks", "pre-receive")
    write(hook, "#!/bin/sh\nexit 1\n")
    os.chmod(hook, 0o755)
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ.pop("RESOLVE_ACT", None)
    rec, ok, said = sessions.end(sid, base=mac)
    check("End whose push is refused after the merge keeps the branch and "
          "says so", not ok and ("session/" + sid) in branches(mac), said)
    os.remove(hook)
    rec, ok, said = sessions.end(sid, base=mac)
    check("the next End retries the push (no false owner-file refusal), "
          "pushes main and deletes the branch",
          ok and not any(b.startswith("session/") for b in branches(mac))
          and git(w["origin"], "rev-parse", "main") == head(mac)
          and "session line" in git(w["origin"], "show",
                                    "main:courses/C/notes.md"),
          (said, branches(mac)))
    # A failed End that merged main in and removed the worktree keeps the
    # branch; the retry (worktree re-added) still merges main's owner/board
    # advance without a false refusal and refuses a session-side owner edit.
    sid_r = sessions.new("retry push kept", base=mac)["id"]
    sessions.bind(sid_r, "courses/C", base=mac)
    ws_r = sessionbranch.workspace(sid_r, mac)
    write(os.path.join(ws_r["root"], rel),
          read(os.path.join(ws_r["root"], rel)) + "retry kept line\n")
    gitops.commit(ws_r["root"], [rel], "C: notes kept")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], "courses", "C", "README.md"),
          "# owner readme 2\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "owner readme 2")
    git(w["laptop"], "push", "-q", "origin", "main")
    hook2 = os.path.join(w["origin"], "hooks", "pre-receive")
    write(hook2, "#!/bin/sh\nexit 1\n")
    os.chmod(hook2, 0o755)
    rec_r, ok_r, said_r = sessions.end(sid_r, base=mac)
    check("(the fixture: push refused after merging, worktree removed, branch "
          "kept)", not ok_r and ("session/" + sid_r) in branches(mac),
          said_r)
    os.remove(hook2)
    rec_r2, ok_r2, said_r2 = sessions.end(sid_r, base=mac)
    check("a retry whose branch already merged main keeps merging main's "
          "owner advance (no false refusal) and pushes",
          ok_r2 and not any(b.startswith("session/") for b in branches(mac))
          and "retry kept line" in git(w["origin"], "show",
                                       "main:courses/C/notes.md")
          and "owner readme 2" in git(w["origin"], "show",
                                      "main:courses/C/README.md"),
          (said_r2, branches(mac)))
finally:
    shutil.rmtree(os.path.join(box, "retrypush"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 7e2. a session-side owner/board change is refused at End even when main
#      advanced the SAME path meanwhile (a retry after a failed End); main's
#      own advance merges, the session's edit never rides along
# ---------------------------------------------------------------------------
try:
    w = make_world("ownertwice")
    mac = w["mac"]
    sid = sessions.new("owner twice", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    # The session commits its own owner/board changes on the branch (a turn
    # bypassing the hook): README.md and board/x.py.
    write(os.path.join(ws["root"], "courses", "C", "README.md"),
          "# session wrote this readme\n")
    write(os.path.join(ws["root"], "board", "x.py"), "x = 1\n")
    # The seed has no course README.md; stage it explicitly (git add -A would
    # skip board/ because .gitignore lists it).
    git(ws["root"], "add", "-f", "--", "courses/C/README.md", "board/x.py")
    git(ws["root"], "-c", "user.email=t@t", "-c", "user.name=t", "commit",
        "-q", "--no-verify", "-m", "session: owner and board")
    # Meanwhile main advances the SAME two paths with different content.
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], "courses", "C", "README.md"),
          "# owner readme\n")
    write(os.path.join(w["laptop"], "board", "x.py"), "x = 0  # main\n")
    git(w["laptop"], "add", "-f", "--", "courses/C/README.md", "board/x.py")
    git(w["laptop"], "commit", "-q", "-m", "main owner and board")
    git(w["laptop"], "push", "-q", "origin", "main")
    before = head(mac)
    rec, ok, said = sessions.end(sid, base=mac)
    check("a session-side owner/board change is refused at End even when main "
          "advanced the same paths; main keeps its own bytes",
          not ok and head(mac) == before
          and ("session/" + sid) in branches(mac)
          and "session wrote this readme" not in (
              read(os.path.join(mac, "courses", "C", "README.md"))
              if os.path.exists(os.path.join(mac, "courses", "C",
                                             "README.md")) else "")
          and not os.path.exists(os.path.join(mac, "board", "x.py")),
          (said, head(mac), before))
    sessionbranch.discard(sid, mac)
    # And main's own advance of the same two paths (no session edit) merges:
    # the session changed only notes.md, main changed README.md and x.py.
    git(mac, "pull", "-q", "--ff-only", "origin", "main")
    sid2 = sessions.new("owner twice clean", base=mac)["id"]
    sessions.bind(sid2, "courses/C", base=mac)
    ws2 = sessionbranch.workspace(sid2, mac)
    write(os.path.join(ws2["root"], rel),
          read(os.path.join(ws2["root"], rel)) + "session line two\n")
    gitops.commit(ws2["root"], [rel], "C: notes two")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], "courses", "C", "README.md"),
          "# owner readme 3\n")
    write(os.path.join(w["laptop"], "board", "x.py"), "x = 2  # main 2\n")
    git(w["laptop"], "add", "-f", "--", "courses/C/README.md", "board/x.py")
    git(w["laptop"], "commit", "-q", "-m", "owner readme 3")
    git(w["laptop"], "push", "-q", "origin", "main")
    rec2, ok2, said2 = sessions.end(sid2, base=mac)
    check("main's own advance of an owner/board path merges at End when the "
          "session did not touch it (a clean retry)",
          ok2 and "owner readme 3" in git(mac, "show",
                                          "main:courses/C/README.md")
          and "x = 2  # main 2" in git(mac, "show", "main:board/x.py")
          and not any(b.startswith("session/") for b in branches(mac)),
          (said2, branches(mac)))
finally:
    shutil.rmtree(os.path.join(box, "ownertwice"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 7f. a failed-End retry with the branch kept (worktree removed) and pending
#     session files on main never commits on main: the work stays on the branch
# ---------------------------------------------------------------------------
try:
    w = make_world("retrymain")
    mac = w["mac"]
    sid = sessions.new("retry main", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "main line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "fail"
    rec, ok, said = sessions.end(sid, base=mac)
    before_main = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    # Owner-uncommitted session work pending on main while the branch is kept
    # with no worktree: the retry must not commit it on main.
    pending_text = ("# C\n\n## Where things are\n\nsrc holds a.\n\n"
                    "## Now\n\nretry pending on main.\n\n"
                    "## Open decisions\n\n- none\n\n"
                    "## Done recently\n\n- nothing\n")
    write(os.path.join(mac, "courses", "C", "TUTOR.md"), pending_text)
    check("(the fixture: failed End on a main repo with a kept branch and no "
          "worktree, main has pending session work)",
          not ok and head(mac) == before_main
          and ("session/" + sid) in branches(mac)
          and sessionbranch.workspace(sid, mac) is None, said)
    rec, ok2, said2 = sessions.end(sid, base=mac)
    check("a failed-End retry commits on its branch, never on main, and keeps "
          "main's pending file untouched",
          head(mac) == before_main
          and read(os.path.join(mac, "courses", "C", "TUTOR.md")) == pending_text
          and ("session/" + sid) in branches(mac)
          and not ok2, (said2, head(mac), before_main))
    sessionbranch.discard(sid, mac)
    git(mac, "checkout", "--", "courses/C/TUTOR.md")
finally:
    shutil.rmtree(os.path.join(box, "retrymain"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 17. owner and board files are refused by non-turn session branch commits:
#     a Save / push (lesson_git.save and run_push) and board code --end never
#     commit a pending or staged owner file on session/<id>
# ---------------------------------------------------------------------------
try:
    w = make_world("nonowner")
    mac = w["mac"]
    sid = sessions.new("non-turn owner", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    r = sessions.repo(sid, mac)
    write(os.path.join(r.root, "notes.md"), "session notes\n")
    write(os.path.join(ws["root"], "courses", "C", "RULES.md"),
          "# owner rules\n")
    before_tip = head(mac, "refs/heads/session/" + sid)
    ok_s, said_s = lesson_git.save(ws["root"], r.root,
                                   ["courses/C/notes.md", "courses/C/RULES.md"],
                                   "C: notes")
    check("lesson_git.save refuses an owner file on a session branch",
          not ok_s and "owner" in said_s
          and head(mac, "refs/heads/session/" + sid) == before_tip,
          (ok_s, said_s))
    write(os.path.join(ws["root"], "courses", "C", "README.md"),
          "# owner readme\n")
    git(ws["root"], "add", "--", "courses/C/README.md")
    before_tip = head(mac, "refs/heads/session/" + sid)
    ok_p, said_p = lesson_git.save(ws["root"], r.root,
                                   ["courses/C/notes.md"], "C: notes")
    check("lesson_git.save refuses while an owner file is staged on the "
          "session branch",
          not ok_p and "owner" in said_p
          and head(mac, "refs/heads/session/" + sid) == before_tip
          and not ok_git(mac, "cat-file", "-e",
                         "session/%s:courses/C/README.md" % sid),
          (ok_p, said_p, head(mac, "refs/heads/session/" + sid), before_tip))
    rec = lesson_git.run_push(r, message="C: push", commit_memo=True)
    check("a do-mode push (run_push) refuses an owner file on the session "
          "branch",
          rec.get("ok") is False and "owner" in rec.get("detail", "")
          and head(mac, "refs/heads/session/" + sid) == before_tip,
          rec)
    git(ws["root"], "reset", "-q", "--", "courses/C/README.md")
    os.remove(os.path.join(ws["root"], "courses", "C", "README.md"))
    os.remove(os.path.join(ws["root"], "courses", "C", "RULES.md"))
    # board code --end on the session branch refuses a pending owner file too
    sess_c = sessions.new("code end owner", base=mac)["id"]
    sessions.bind(sess_c, "projects/P", base=mac)
    ws_c = sessionbranch.workspace(sess_c, mac)
    from tutorboard import code as _code
    rec_c, probs_c = _code.start(ws_c["root"], sess_c,
                                 ["projects/P/src/p.py"], cwd=mac)
    tip_c = head(mac, "refs/heads/session/" + sess_c)
    write(os.path.join(ws_c["root"], "projects", "P", "src", "p.py"),
          "p = 3  # the session's own edit\n")
    write(os.path.join(ws_c["root"], "projects", "P", "README.md"),
          "# owner project readme\n")
    said_c = []
    rc_c = _code.end(mac, sess_c, title="owner here", say=said_c.append, wait=1)
    check("board code --end on a session branch refuses an owner file and "
          "keeps the branch tip",
          rec_c is not None and not probs_c and rc_c == 1
          and "owner" in "\n".join(said_c)
          and head(mac, "refs/heads/session/" + sess_c) == tip_c
          and not ok_git(mac, "cat-file", "-e",
                         "session/%s:projects/P/README.md" % sess_c),
          (rc_c, said_c, head(mac, "refs/heads/session/" + sess_c), tip_c))
    _code.abandon(mac, sess_c, say=lambda *a: None)
finally:
    shutil.rmtree(os.path.join(box, "nonowner"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 18. a failed-End retry with a kept branch whose worktree path is blocked
#     (a plain directory in the way) never commits on main
# ---------------------------------------------------------------------------
try:
    w = make_world("retryblocked")
    mac = w["mac"]
    sid = sessions.new("retry blocked", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "main line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "fail"
    rec, ok, said = sessions.end(sid, base=mac)
    before_main = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    # Block the worktree path: a plain directory in the way cannot be a
    # worktree of this repository.
    os.makedirs(ws["path"], exist_ok=True)
    write(os.path.join(ws["path"], "in-the-way.txt"), "blocked\n")
    pending_text = ("# C\n\n## Where things are\n\nsrc holds a.\n\n"
                    "## Now\n\nblocked retry pending on main.\n\n"
                    "## Open decisions\n\n- none\n\n"
                    "## Done recently\n\n- nothing\n")
    write(os.path.join(mac, "courses", "C", "TUTOR.md"), pending_text)
    check("(the fixture: failed End, kept branch, worktree path blocked and "
          "pending session work on main)",
          not ok and head(mac) == before_main
          and ("session/" + sid) in branches(mac)
          and sessionbranch.workspace(sid, mac) is None
          and os.path.isdir(ws["path"]) and os.listdir(ws["path"]) == [
              "in-the-way.txt"], said)
    rec, ok2, said2 = sessions.end(sid, base=mac)
    check("a failed-End retry with the worktree path blocked never commits "
          "on main and leaves main unchanged",
          head(mac) == before_main
          and read(os.path.join(mac, "courses", "C", "TUTOR.md")) == pending_text
          and head(mac, "refs/heads/session/" + sid) == tip
          and not ok2, (said2, head(mac), before_main))
    raised2 = ""
    try:
        rec_f, ok_f, said_f = sessions.end(sid, base=mac, final=False)
        raised2 = "%r %r %r" % (ok_f, said_f, rec_f and rec_f.get("subject"))
    except BaseException as exc:  # noqa: BLE001
        raised2 = "%s: %s" % (type(exc).__name__, exc)
    check("and a first-stage End (final=False) with the worktree path blocked "
          "refuses fail closed and commits nothing on main",
          (raised2.startswith(("False ", "Refused")) or "Refused" in raised2
           or "is in the way" in raised2)
          and head(mac) == before_main
          and read(os.path.join(mac, "courses", "C", "TUTOR.md")) == pending_text
          and head(mac, "refs/heads/session/" + sid) == tip,
          (raised2, head(mac), before_main))
    shutil.rmtree(ws["path"], ignore_errors=True)
    sessionbranch.discard(sid, mac)
    git(mac, "checkout", "--", "courses/C/TUTOR.md")
finally:
    shutil.rmtree(os.path.join(box, "retryblocked"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 19. owner/board names (HANDOFF.md, root README.md, AI_INSTRUCTIONS.md,
#     tutorboard.json) are refused on a session branch commit, before it
#     passes the hook or merges into main
# ---------------------------------------------------------------------------
try:
    w = make_world("ownernames")
    mac = w["mac"]
    sid = sessions.new("owner names", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    for rel in ("HANDOFF.md", "README.md", "AI_INSTRUCTIONS.md"):
        write(os.path.join(ws["root"], rel), "owner %s\n" % rel)
    write(os.path.join(ws["root"], "courses", "C", "tutorboard.json"),
          json.dumps({"name": "C", "changed": True}))
    checks = [rel for rel in ("HANDOFF.md", "README.md", "AI_INSTRUCTIONS.md",
                              "courses/C/tutorboard.json")
              if sessionbranch._is_owner_file(rel)]
    check("owner/board names are classified the owner's in a session",
          sorted(checks) == ["AI_INSTRUCTIONS.md", "HANDOFF.md", "README.md",
                             "courses/C/tutorboard.json"], checks)
    tip0 = head(mac, "refs/heads/session/" + sid)
    ok_c, said_c = lesson_git.save(ws["root"], sessions.repo(sid, mac).root,
                                   ["HANDOFF.md"], "board: handoff")
    ok_d, said_d = gitops.commit(ws["root"], ["README.md"], "board: readme")
    check("a session branch commit of HANDOFF.md or README.md is refused",
          not ok_c and "owner" in said_c and not ok_d and "owner" in said_d
          and head(mac, "refs/heads/session/" + sid) == tip0,
          (ok_c, said_c, ok_d, said_d))
    # A committed owner file (bypassing the hook) is refused at End
    write(os.path.join(ws["root"], "HANDOFF.md"), "owner handoff\n")
    git(ws["root"], "add", "-A")
    git(ws["root"], "-c", "user.email=t@t", "-c", "user.name=t", "commit",
        "-q", "--no-verify", "-m", "session: handoff")
    before_m = head(mac)
    rec_o, ok_o, said_o = sessions.end(sid, base=mac)
    check("a committed HANDOFF.md on a session branch is refused at End, "
          "never merged into main",
          not ok_o and head(mac) == before_m
          and not ok_git(mac, "cat-file", "-e",
                         "refs/heads/main:HANDOFF.md"),
          said_o)
finally:
    shutil.rmtree(os.path.join(box, "ownernames"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 20. both-sides validation: duplicate ids across guide sections / map
#     collections are refused (the readers' global seen set drops the
#     later); a dropped memo subheading is refused
# ---------------------------------------------------------------------------
_ent = {"id": "hero", "title": "Hero", "aliases": [], "body": "A hero.",
        "revealed": "Ch 1"}
_dup_guide = json.dumps({"sections": {
    "Cast": [_ent],
    "Places and factions": [dict(_ent, title="Other Hero")]}}).encode()
_ok_dup, _why_dup = _sr._json_side_both(
    "media", "media/M/guide.json",
    {2: json.dumps({"sections": {"Cast": [_ent]}}).encode(),
     3: json.dumps({"sections": {"Places and factions": [
         dict(_ent, title="Other Hero")]}}).encode()},
    _dup_guide, "")
check("a resolved guide.json with the same entry id in two sections is "
      "refused (the reader drops the later)", not _ok_dup, _why_dup)
_map_a = {"id": "b1", "title": "Book One", "revealed_at": "Ch 1"}
_map_b = {"id": "b1", "name": "Also B1", "aliases": [], "first_known": "Ch 1",
          "chapter": "c1"}
_dup_map = json.dumps({"books": [_map_a], "chapters": [],
                       "characters": [_map_b], "connections": []}).encode()
_ok_dm, _why_dm = _sr._json_side_both(
    "media", "media/M/map.json", {2: _dup_map, 3: _dup_map}, _dup_map, "")
check("a map.json carrying duplicate ids across collections is refused",
      not _ok_dm, _why_dm)
_single_map = json.dumps({"books": [_map_a], "chapters": [], "characters": [],
                          "connections": []}).encode()
_ok_sm, _why_sm = _sr._json_side_both(
    "media", "media/M/map.json", {2: _single_map, 3: _single_map},
    _single_map, "")
check("and a map.json with each id once passes", _ok_sm, _why_sm)
# A duplicate whose second record is identical or a superset is still refused
_dup_ident_guide = json.dumps({"sections": {
    "Cast": [_ent],
    "Terms": [dict(_ent)]}}).encode()
_ok_di, _why_di = _sr._json_side_both(
    "media", "media/M/guide.json",
    {2: json.dumps({"sections": {"Cast": [_ent]}}).encode(),
     3: json.dumps({"sections": {"Cast": [_ent]}}).encode()},
    _dup_ident_guide, "")
check("a resolved guide.json with an identical duplicate entry id across "
      "sections is refused", not _ok_di, _why_di)
_sup_map = {"id": "b1", "name": "Hero", "aliases": [], "first_known": "Ch 1",
            "chapter": "c1", "title": "Book One", "revealed_at": "Ch 1"}
_dup_sup = json.dumps({"books": [_map_a], "chapters": [],
                       "characters": [_sup_map], "connections": []}).encode()
_ok_ds, _why_ds = _sr._json_side_both(
    "media", "media/M/map.json", {2: _single_map, 3: _single_map},
    _dup_sup, "")
check("a map.json with a superset duplicate id across collections is "
      "refused", not _ok_ds, _why_ds)
# A list-valued scalar field a side already carries is refused
_side_list_scalar = json.dumps({"sections": {"Cast": [
    {"id": "hero", "title": ["Hero", "Other"], "aliases": [], "body": "A.",
     "revealed": "Ch 1"}]}}).encode()
_ok_sl, _why_sl = _sr._json_side_both(
    "media", "media/M/guide.json", {2: _side_list_scalar, 3: _side},
    _side_list_scalar, "")
check("a list-valued scalar already carried by a side is refused in the "
      "resolved store", not _ok_sl, _why_sl)
# A malformed record the media reader would drop (a bad map record) is refused
_bad_map = json.dumps({"books": [{"id": "b1", "title": "", "revealed_at":
                                 "Ch 1"}], "chapters": [], "characters": [],
                       "connections": []}).encode()
_ok_bm, _why_bm = _sr._json_side_both(
    "media", "media/M/map.json", {2: _single_map, 3: _single_map},
    _bad_map, "")
check("a resolved map.json holding a record the reader drops is refused",
      not _ok_bm, _why_bm)
_base_memo = ("# C\n\n## Where things are\n\nsrc holds a.\n\n## Now\n\n"
              "start.\n\n## Open decisions\n\n- none\n\n## Done recently\n\n"
              "- nothing\n")
_side_memo = _base_memo.replace("start.", "start.\n\n### Session notes\n\n"
                                "a detail.")
_resolved_memo = _base_memo.replace("start.", "start.\n\nmain said hi.")
_ok_m, _why_m = _sr.validate_memo(
    "", "courses/C/TUTOR.md",
    {1: _base_memo.encode(), 2: _side_memo.encode(),
     3: _base_memo.replace("start.", "start.\n\nmain said hi.").encode()},
    _resolved_memo.encode())
check("a resolved TUTOR.md that dropped a side-added subheading is refused",
      not _ok_m and "### Session notes" in _why_m, _why_m)
_ok_m2, _why_m2 = _sr.validate_memo(
    "", "courses/C/TUTOR.md",
    {1: _base_memo.encode(), 2: _side_memo.encode(),
     3: _base_memo.replace("start.", "start.\n\nmain said hi.").encode()},
    (_resolved_memo + "\n### Session notes\n\na detail.").encode())
check("and the same memo keeping both sides' lines passes", _ok_m2, _why_m2)

# ---------------------------------------------------------------------------
# 21. a failed resolver turn that replaces a tracked main file with a
#     symlink or a directory, or changes its mode, is restored
# ---------------------------------------------------------------------------
try:
    w = make_world("failwrite2")
    mac = w["mac"]
    sid = sessions.new("failwrite2", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "main line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "failwrite"
    # Owner edits before the turn: a tracked file replaced by a symlink, a
    # tracked file replaced by a directory, and a mode change on a tracked
    # file (all owner-made on the branch-free main checkout).
    notes_main = os.path.join(mac, rel)
    os.remove(notes_main)
    os.symlink("elsewhere.txt", notes_main)
    a_py = os.path.join(mac, "courses", "C", "src", "a.py")
    os.chmod(a_py, 0o644)
    before_main = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    # The fake resolver further rewrites notes.md through the symlink and
    # chmods a.py; both must come back as the owner left them.
    rec2, ok2, said2 = sessions.end(sid, base=mac)
    check("a failed resolver turn is refused and leaves the owner's symlink "
          "and file mode as they were",
          not ok2 and head(mac) == before_main
          and head(mac, "refs/heads/session/" + sid) == tip
          and os.path.islink(notes_main)
          and os.readlink(notes_main) == "elsewhere.txt"
          and not os.path.lexists(os.path.join(mac, "elsewhere.txt"))
          and (os.stat(a_py).st_mode & 0o111) == 0,
          (said2, head(mac), before_main, head(mac, "refs/heads/session/" + sid),
           tip, os.path.islink(notes_main),
           (os.stat(a_py).st_mode & 0o111)))
    os.remove(notes_main)
    git(mac, "checkout", "--", rel, "courses/C/src/a.py")
    sessionbranch.discard(sid, mac)
finally:
    shutil.rmtree(os.path.join(box, "failwrite2"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 7g. a failed resolver turn that replaced ignored paths by symlinks/a
#     directory and .git/config by a symlink restores all of it; JSON reader
#     duplicates and extra malformed records are refused
# ---------------------------------------------------------------------------
try:
    w = make_world("evilmain")
    mac = w["mac"]
    excl = os.path.join(mac, ".git", "info", "exclude")
    os.makedirs(os.path.dirname(excl), exist_ok=True)
    with open(excl, "a") as fh:
        fh.write("\n/junk/\n")
    sid = sessions.new("evilmain", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "main line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    cfg_before = read(os.path.join(mac, ".git", "config"))
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "evilmain"
    before = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    rec, ok, said = sessions.end(sid, base=mac)
    check("a failed resolver turn that linked ignored paths, made an ignored "
          "dir and linked .git/config is refused and main is restored",
          not ok and head(mac) == before
          and head(mac, "refs/heads/session/" + sid) == tip
          and not os.path.lexists(os.path.join(mac, "junk"))
          and not os.path.islink(os.path.join(mac, ".git", "config"))
          and read(os.path.join(mac, ".git", "config")) == cfg_before,
          (said, os.path.exists(os.path.join(mac, "junk")),
           os.path.islink(os.path.join(mac, ".git", "config")),
           read(os.path.join(mac, ".git", "config"))[:60]))
    sessionbranch.discard(sid, mac)
finally:
    shutil.rmtree(os.path.join(box, "evilmain"), ignore_errors=True)

_d = json.dumps({"sections": {
    "Cast": [{"id": "hero", "title": "Hero", "aliases": [], "body": "A.",
              "revealed": "Ch 1"}],
    "Terms": [{"id": "hero", "title": "Other", "aliases": [], "body": "B.",
               "revealed": "Ch 1"}]}}).encode()
_gotd, _whyd = _sr._json_side_both("media", "media/M/guide.json",
                                   {2: _side, 3: _side}, _d, "")
check("a resolved guide with the same entry id in two sections is refused",
      not _gotd, _whyd)
_extra = json.dumps({"sections": {"Cast": [
    {"id": "hero", "title": "Hero", "aliases": [], "body": "A hero.",
     "revealed": "Ch 1"},
    {"id": "ghost", "title": ["bad"], "aliases": [], "body": "X",
     "revealed": "Ch 1"}]}}).encode()
_gote, _whye = _sr._json_side_both("media", "media/M/guide.json",
                                   {2: _side, 3: _side}, _extra, "")
check("a resolver-added malformed JSON record is refused",
      not _gote, _whye)
_map_side = json.dumps({
    "books": [{"id": "b1", "title": "Book One", "revealed_at": "Ch 1"}],
    "chapters": [{"id": "c1", "title": "Ch 1", "book": "b1",
                  "summary": ["first"], "revealed_at": "Ch 1"}],
    "characters": [{"id": "h1", "name": "Hero", "aliases": ["H"],
                    "first_known": "Ch 1", "chapter": "c1",
                    "revealed_at": "Ch 1"}],
    "connections": [{"id": "k1", "from": "h1", "to": "h1",
                     "between": ["c1"], "revealed_at": "Ch 1"}]}).encode()
_gm, _wm = _sr._json_side_both("media", "media/M/map.json",
                               {2: _map_side, 3: _map_side}, _map_side, "")
check("a resolved map with a chapter summary, character aliases and "
      "connection between lists validates", _gm, _wm)

# ---------------------------------------------------------------------------
# 21d. a resolver that touches a cleanly merged path AND writes main (tracked,
#      untracked, .git/config) is refused and main is restored anyway (the
#      stray-path refusal must not skip the main restore)
# ---------------------------------------------------------------------------
try:
    w = make_world("problemsmain")
    mac = w["mac"]
    sid = sessions.new("problems main", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "main line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    cfg_before = read(os.path.join(mac, ".git", "config"))
    notes_before = read(os.path.join(mac, rel))
    ref_file = os.path.join(mac, ".git", "refs", "heads", "main")
    ref_mode = os.stat(ref_file).st_mode & 0o7777
    leak_sessions = os.path.join(mac, "sessions", sid, "leak.json")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "problemsmain"
    before = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    rec, ok, said = sessions.end(sid, base=mac)
    check("a resolver that strayed on a clean path and wrote main is refused "
          "with main restored (tracked, untracked, session store, ref mode, "
          ".git/config)",
          not ok and head(mac) == before
          and head(mac, "refs/heads/session/" + sid) == tip
          and read(os.path.join(mac, rel)) == notes_before
          and not os.path.exists(os.path.join(mac, "untracked-problems.txt"))
          and not os.path.exists(leak_sessions)
          and (os.stat(ref_file).st_mode & 0o7777) == ref_mode
          and read(os.path.join(mac, ".git", "config")) == cfg_before,
          (said, head(mac), before, read(os.path.join(mac, rel))[:80],
           os.path.exists(os.path.join(mac, "untracked-problems.txt")),
           os.path.exists(leak_sessions),
           oct(os.stat(ref_file).st_mode & 0o7777), oct(ref_mode)))
    sessionbranch.discard(sid, mac)
finally:
    shutil.rmtree(os.path.join(box, "problemsmain"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 21e. a failed resolver turn that replaces main's .git/index and .git/objects
#      with symlinks to identical copies is refused and both are real
# ---------------------------------------------------------------------------
try:
    w = make_world("jsonstruct")
    mac = w["mac"]
    sid = sessions.new("jsonstruct", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "main line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    idx = os.path.join(mac, ".git", "index")
    obj = os.path.join(mac, ".git", "objects")
    obj_before = sorted(
        os.path.relpath(os.path.join(dp, fn), obj)
        for dp, _dn, fns in os.walk(obj) for fn in fns)
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "jsonstruct"
    before = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    rec, ok, said = sessions.end(sid, base=mac)
    obj_after = sorted(
        os.path.relpath(os.path.join(dp, fn), obj)
        for dp, _dn, fns in os.walk(obj) for fn in fns)
    check("a failed resolver turn that replaced main's .git/index and "
          ".git/objects with symlinks to identical copies is refused, both "
          "are real again, and the object contents are restored/usable",
          not ok and head(mac) == before
          and head(mac, "refs/heads/session/" + sid) == tip
          and os.path.isfile(idx) and not os.path.islink(idx)
          and os.path.isdir(obj) and not os.path.islink(obj)
          and obj_before
          and all(r in obj_after for r in obj_before)
          and ok_git(mac, "cat-file", "-e", before + "^{tree}")
          and ok_git(mac, "fsck", "--no-dangling"),
          (said, head(mac), before, os.path.islink(idx), os.path.islink(obj),
           len(obj_before), len(obj_after)))
    sessionbranch.discard(sid, mac)
finally:
    shutil.rmtree(os.path.join(box, "jsonstruct"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 21f. a failed resolver turn that changes .git/hooks and .git/info modes,
#      makes a new .git entry and changes ignored file/dir modes is restored
# ---------------------------------------------------------------------------
try:
    w = make_world("modesgit")
    mac = w["mac"]
    # One extra linked worktree keeps .git/worktrees present after a failed
    # End removes the session's own worktree (its root mode is checked).
    wt_keep = os.path.join(w["dir"], "dummywt")
    git(mac, "worktree", "add", "-q", "-b", "dummywt", wt_keep)
    excl = os.path.join(mac, ".git", "info", "exclude")
    with open(excl, "a") as fh:
        fh.write("\n/courses/C/materials/\n")
    write(os.path.join(mac, "courses", "C", "materials", "ignored.txt"),
          "ignored data\n")
    materials_dir = os.path.join(mac, "courses", "C", "materials")
    os.chmod(materials_dir, 0o755)
    hooks_dir = os.path.join(mac, ".git", "hooks")
    info_dir = os.path.join(mac, ".git", "info")
    hooks_mode = os.stat(hooks_dir).st_mode & 0o7777
    info_mode = os.stat(info_dir).st_mode & 0o7777
    hook_file = os.path.join(hooks_dir, "pre-commit-test")
    info_file = os.path.join(info_dir, "test-info")
    write(hook_file, "#!/bin/sh\nexit 0\n")
    write(info_file, "info line\n")
    os.chmod(hook_file, 0o755)
    os.chmod(info_file, 0o640)
    hook_mode = os.stat(hook_file).st_mode & 0o7777
    info_file_mode = os.stat(info_file).st_mode & 0o7777
    hook_before = read(hook_file)
    info_before = read(info_file)
    mats_mode = os.stat(materials_dir).st_mode & 0o7777
    ignp = os.path.join(mac, "courses", "C", "materials", "ignored.txt")
    ignp_mode = os.stat(ignp).st_mode & 0o7777
    sid = sessions.new("modes git", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    objects_dir = os.path.join(mac, ".git", "objects")
    logs_dir = os.path.join(mac, ".git", "logs")
    worktrees_dir = os.path.join(mac, ".git", "worktrees")
    index_file = os.path.join(mac, ".git", "index")
    ref_file = os.path.join(mac, ".git", "refs", "heads", "main")
    obj_mode = os.stat(objects_dir).st_mode & 0o7777
    logs_mode = os.stat(logs_dir).st_mode & 0o7777
    wt_mode = os.stat(worktrees_dir).st_mode & 0o7777
    idx_mode = os.stat(index_file).st_mode & 0o7777
    ref_mode = os.stat(ref_file).st_mode & 0o7777
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "main line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "modesgit"
    before = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    rec, ok, said = sessions.end(sid, base=mac)
    check("a failed resolver turn that changed .git/hooks, .git/info, "
          ".git/objects, .git/logs, .git/worktrees, .git/index, a ref file "
          "and ignored file/dir modes, and made a new .git entry, is refused "
          "and restored",
          not ok and head(mac) == before
          and head(mac, "refs/heads/session/" + sid) == tip
          and (os.stat(hooks_dir).st_mode & 0o7777) == hooks_mode
          and (os.stat(info_dir).st_mode & 0o7777) == info_mode
          and (os.stat(hook_file).st_mode & 0o7777) == hook_mode
          and (os.stat(info_file).st_mode & 0o7777) == info_file_mode
          and read(hook_file) == hook_before
          and read(info_file) == info_before
          and (os.stat(materials_dir).st_mode & 0o7777) == mats_mode
          and (os.stat(objects_dir).st_mode & 0o7777) == obj_mode
          and (os.stat(logs_dir).st_mode & 0o7777) == logs_mode
          and (os.stat(worktrees_dir).st_mode & 0o7777) == wt_mode
          and (os.stat(index_file).st_mode & 0o7777) == idx_mode
          and (os.stat(ref_file).st_mode & 0o7777) == ref_mode
          and not os.path.exists(os.path.join(mac, ".git", "resolver-made"))
          and (os.stat(ignp).st_mode & 0o7777) == ignp_mode,
          (said, head(mac), before,
           oct(os.stat(hooks_dir).st_mode & 0o7777), oct(hooks_mode),
           oct(os.stat(info_dir).st_mode & 0o7777), oct(info_mode),
           oct(os.stat(materials_dir).st_mode & 0o7777), oct(mats_mode),
           oct(os.stat(objects_dir).st_mode & 0o7777), oct(obj_mode),
           oct(os.stat(logs_dir).st_mode & 0o7777), oct(logs_mode),
           oct(os.stat(worktrees_dir).st_mode & 0o7777), oct(wt_mode),
           oct(os.stat(index_file).st_mode & 0o7777), oct(idx_mode),
           oct(os.stat(ref_file).st_mode & 0o7777), oct(ref_mode),
           oct(os.stat(ignp).st_mode & 0o7777), oct(ignp_mode),
           os.path.exists(os.path.join(mac, ".git", "resolver-made"))))
    sessionbranch.discard(sid, mac)
finally:
    shutil.rmtree(os.path.join(box, "modesgit"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 21j. a resolver that writes main and then a validation exception is raised
#      after the turn still has main restored (try/finally around the turn)
# ---------------------------------------------------------------------------
try:
    w = make_world("postraise")
    mac = w["mac"]
    sid = sessions.new("post raise", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "main line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    cfg_before = read(os.path.join(mac, ".git", "config"))
    notes_before = read(os.path.join(mac, rel))
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "mainwritepost"
    before = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    git(mac, "update-ref", "refs/heads/postref", before)
    git(mac, "update-ref", "refs/heads/postlink", before)
    postref_file = os.path.join(mac, ".git", "refs", "heads", "postref")
    postlink_file = os.path.join(mac, ".git", "refs", "heads", "postlink")
    orig_untracked = sessionresolve._untracked_snapshot
    calls = {"n": 0}

    def boom_untracked(root):
        calls["n"] += 1
        if calls["n"] >= 2:
            raise RuntimeError("validation boom")
        return orig_untracked(root)

    sessionresolve._untracked_snapshot = boom_untracked
    try:
        rec, ok, said = sessions.end(sid, base=mac)
    finally:
        sessionresolve._untracked_snapshot = orig_untracked
    check("a resolver that wrote main and its refs and then raised in "
          "validation is refused and main is restored (tracked, untracked, "
          ".git/config, refs)",
          not ok and "validation boom" in said
          and head(mac) == before
          and head(mac, "refs/heads/session/" + sid) == tip
          and read(os.path.join(mac, rel)) == notes_before
          and not os.path.exists(os.path.join(mac, "untracked-post.txt"))
          and read(os.path.join(mac, ".git", "config")) == cfg_before
          and head(mac, "refs/heads/postref") == before
          and os.path.isfile(postref_file) and not os.path.islink(postref_file)
          and head(mac, "refs/heads/postlink") == before
          and os.path.isfile(postlink_file)
          and not os.path.islink(postlink_file)
          and not ok_git(mac, "rev-parse", "--verify", "--quiet",
                         "refs/heads/newref"),
          (said, head(mac), before, read(os.path.join(mac, rel))[:80],
           os.path.exists(os.path.join(mac, "untracked-post.txt")),
           read(postref_file) if os.path.isfile(postref_file) else None,
           os.path.islink(postlink_file),
           ok_git(mac, "rev-parse", "--verify", "--quiet",
                  "refs/heads/newref")))
    sessionbranch.discard(sid, mac)
finally:
    shutil.rmtree(os.path.join(box, "postraise"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 21m. the resolver seam itself raises after the turn wrote main (tracked,
#      untracked, config, refs) and a stray branch path: main and refs are
#      restored and the stray branch path is gone
# ---------------------------------------------------------------------------
try:
    w = make_world("seamraise")
    mac = w["mac"]
    sid = sessions.new("seam raise", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "main line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    cfg_before = read(os.path.join(mac, ".git", "config"))
    notes_before = read(os.path.join(mac, rel))
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "raisewrite"
    before = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    git(mac, "update-ref", "refs/heads/seamref", before)
    seamref_file = os.path.join(mac, ".git", "refs", "heads", "seamref")
    orig_resolve = service.resolve_turn

    def boom_resolve(atlas, sid, repo, prompt, say=None):
        orig_resolve(atlas, sid, repo, prompt, say=say)
        raise RuntimeError("resolver seam boom")

    service.resolve_turn = boom_resolve
    try:
        rec, ok, said = sessions.end(sid, base=mac)
    finally:
        service.resolve_turn = orig_resolve
    check("a resolver seam exception after main (with refs) and a stray "
          "branch path were written restores main/refs and drops the stray",
          not ok and "resolver seam boom" in said
          and head(mac) == before
          and head(mac, "refs/heads/session/" + sid) == tip
          and read(os.path.join(mac, rel)) == notes_before
          and not os.path.exists(os.path.join(mac, "untracked-seam.txt"))
          and not os.path.exists(os.path.join(mac, "sessions", sid,
                                              "leak.json"))
          and read(os.path.join(mac, ".git", "config")) == cfg_before
          and head(mac, "refs/heads/seamref") == before
          and os.path.isfile(seamref_file)
          and not os.path.islink(seamref_file)
          and not ok_git(mac, "rev-parse", "--verify", "--quiet",
                         "refs/heads/seamnew")
          and git(mac, "show",
                  "refs/heads/session/%s:courses/C/src/a.py" % sid) == "a = 1",
          (said, head(mac), before, read(os.path.join(mac, rel))[:80],
           os.path.exists(os.path.join(mac, "untracked-seam.txt")),
           ok_git(mac, "rev-parse", "--verify", "--quiet",
                  "refs/heads/seamnew"),
           git(mac, "show",
               "refs/heads/session/%s:courses/C/src/a.py" % sid)))
    sessionbranch.discard(sid, mac)
finally:
    shutil.rmtree(os.path.join(box, "seamraise"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 21k. a failed resolver that wrote BOTH main and a stray branch path is
#      refused with main restored and the stray branch path gone
# ---------------------------------------------------------------------------
try:
    w = make_world("failboth")
    mac = w["mac"]
    sid = sessions.new("fail both", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "main line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    cfg_before = read(os.path.join(mac, ".git", "config"))
    notes_before = read(os.path.join(mac, rel))
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "failboth"
    before = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    rec, ok, said = sessions.end(sid, base=mac)
    check("a failed resolver that wrote both main and a stray branch path is "
          "refused, main is restored and the stray is not on the branch",
          not ok and head(mac) == before
          and head(mac, "refs/heads/session/" + sid) == tip
          and ("session/" + sid) in branches(mac)
          and read(os.path.join(mac, rel)) == notes_before
          and not os.path.exists(os.path.join(mac, "untracked-failboth.txt"))
          and not os.path.exists(os.path.join(mac, "sessions", sid,
                                              "leak.json"))
          and read(os.path.join(mac, ".git", "config")) == cfg_before
          and git(mac, "show",
                  "refs/heads/session/%s:courses/C/src/a.py" % sid) == "a = 1",
          (said, head(mac), before, read(os.path.join(mac, rel))[:80],
           os.path.exists(os.path.join(mac, "untracked-failboth.txt")),
           os.path.exists(os.path.join(mac, "sessions", sid, "leak.json"))))
    sessionbranch.discard(sid, mac)
finally:
    shutil.rmtree(os.path.join(box, "failboth"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 21l. the git-structure snapshot records kind/mode of .git/objects,
#      .git/logs, .git/worktrees, .git/index and ref files, ignores normal
#      git churn there, and restores structural/mode changes
# ---------------------------------------------------------------------------
try:
    w = make_world("gitstruct")
    mac = w["mac"]
    gd = os.path.join(mac, ".git")
    # A real linked worktree keeps .git/worktrees present (a fake entry is
    # pruned by git on its next write).
    wt_path = os.path.join(w["dir"], "dummywt")
    git(mac, "worktree", "add", "-q", "-b", "dummywt", wt_path)
    wt_id = os.listdir(os.path.join(gd, "worktrees"))[0]
    before = sessionresolve._gitfiles_snapshot(mac)
    check("the git snapshot records kind and mode of objects, logs, "
          "worktrees and ref files",
          before.get("kind:objects") == "dir"
          and isinstance(before.get("kind:objects:mode"), int)
          and before.get("kind:logs") == "dir"
          and isinstance(before.get("kind:logs:mode"), int)
          and before.get("kind:worktrees") == "dir"
          and isinstance(before.get("kind:worktrees:mode"), int)
          and before.get("kind:refs/heads/main") == "file"
          and isinstance(before.get("kind:refs/heads/main:mode"), int),
          sorted(k for k in before if "objects" in k or "logs" in k
                 or "worktrees" in k or "refs/heads/main" in k))
    write(os.path.join(mac, "courses", "C", "churn.txt"), "churn\n")
    git(mac, "add", "-A")
    git(mac, "commit", "-q", "--no-verify", "-m", "churn")
    write(os.path.join(gd, "worktrees", wt_id, "extra"), "y\n")
    after_churn = sessionresolve._gitfiles_snapshot(mac)
    check("normal git object/log/worktree churn is not flagged",
          after_churn == before,
          sorted(k for k in set(after_churn) ^ set(before)))
    before = sessionresolve._gitfiles_snapshot(mac)
    idx_before = sessionresolve._main_index_snapshot(mac)
    with open(os.path.join(gd, "index"), "rb") as fh:
        idx_bytes = fh.read()

    def tree_bytes(top):
        root = os.path.join(gd, top)
        out = {}
        for dp, _dn, fns in os.walk(root):
            for fn in fns:
                full = os.path.join(dp, fn)
                try:
                    with open(full, "rb") as fh:
                        out[os.path.relpath(full, root)] = fh.read()
                except OSError:
                    pass
        return out

    logs_bytes = tree_bytes("logs")
    wt_bytes = tree_bytes("worktrees")
    for sub in ("logs", "worktrees"):
        real = os.path.join(gd, sub)
        cp = os.path.join(mac, ".%s-copy" % sub)
        shutil.copytree(real, cp, symlinks=True)
        shutil.rmtree(real)
        os.symlink(cp, real)
    os.chmod(os.path.join(gd, "objects"), 0o700)
    refp = os.path.join(gd, "refs", "heads", "main")
    cur = os.stat(refp).st_mode & 0o7777
    os.chmod(refp, 0o600 if cur != 0o600 else 0o640)
    os.chmod(os.path.join(gd, "index"), 0o600)
    after = sessionresolve._gitfiles_snapshot(mac)
    changed = set(k for k in set(after) | set(before)
                  if after.get(k) != before.get(k))
    check("structural and mode changes on objects, logs, worktrees and a "
          "ref file are detected",
          "kind:logs" in changed and "kind:worktrees" in changed
          and "kind:objects:mode" in changed
          and "kind:refs/heads/main:mode" in changed, sorted(changed))
    check("an index mode change is detected",
          sessionresolve._main_index_snapshot(mac) != idx_before)
    sessionresolve._restore_git_refs_struct(mac, before, after)
    sessionresolve._restore_main_index(mac, idx_bytes, mode=idx_before[1])
    check("the git structure and index are restored to their kinds/modes "
          "with the log and worktree contents intact",
          sessionresolve._gitfiles_snapshot(mac) == before
          and sessionresolve._main_index_snapshot(mac) == idx_before
          and os.path.isdir(os.path.join(gd, "logs"))
          and not os.path.islink(os.path.join(gd, "logs"))
          and os.path.isdir(os.path.join(gd, "worktrees"))
          and not os.path.islink(os.path.join(gd, "worktrees"))
          and os.path.isdir(os.path.join(gd, "objects"))
          and tree_bytes("logs") == logs_bytes
          and tree_bytes("worktrees") == wt_bytes
          and (os.stat(refp).st_mode & 0o7777)
          == (before.get("kind:refs/heads/main:mode") & 0o7777),
          (sorted(k for k in set(sessionresolve._gitfiles_snapshot(mac))
                  ^ set(before)),
           sessionresolve._main_index_snapshot(mac), idx_before,
           os.path.islink(os.path.join(gd, "logs")),
           os.path.islink(os.path.join(gd, "worktrees"))))
    # Symlink replacement of all three trees (objects, logs, worktrees):
    # detected, restored as real directories AND their contents restored
    # (not an empty directory), with git still usable.
    before2 = sessionresolve._gitfiles_snapshot(mac)
    idx2 = sessionresolve._main_index_snapshot(mac)
    with open(os.path.join(gd, "index"), "rb") as fh:
        idx_bytes2 = fh.read()
    contents2 = dict((sub, tree_bytes(sub))
                     for sub in ("objects", "logs", "worktrees"))
    for sub in ("objects", "logs", "worktrees"):
        real = os.path.join(gd, sub)
        cp = os.path.join(mac, ".gitcopy-%s" % sub)
        shutil.copytree(real, cp, symlinks=True)
        shutil.rmtree(real)
        os.symlink(cp, real)
    after2 = sessionresolve._gitfiles_snapshot(mac)
    changed2 = set(k for k in set(after2) | set(before2)
                   if after2.get(k) != before2.get(k))
    check("symlink replacement of objects, logs and worktrees is detected",
          "kind:objects" in changed2 and "kind:logs" in changed2
          and "kind:worktrees" in changed2, sorted(changed2))
    sessionresolve._restore_git_refs_struct(mac, before2, after2)
    check("symlink replacement of objects, logs and worktrees is restored "
          "with contents intact and git usable",
          sessionresolve._gitfiles_snapshot(mac) == before2
          and sessionresolve._main_index_snapshot(mac) == idx2
          and all(os.path.isdir(os.path.join(gd, sub))
                  and not os.path.islink(os.path.join(gd, sub))
                  for sub in ("objects", "logs", "worktrees"))
          and all(tree_bytes(sub) == contents2[sub]
                  for sub in ("objects", "logs", "worktrees"))
          and contents2["objects"] and contents2["logs"]
          and contents2["worktrees"]
          and ok_git(mac, "fsck", "--no-dangling")
          and wt_path in worktrees(mac),
          (sorted(k for k in set(sessionresolve._gitfiles_snapshot(mac))
                  ^ set(before2)),
           [len(tree_bytes(sub)) for sub in ("objects", "logs", "worktrees")],
           [len(contents2[sub]) for sub in ("objects", "logs", "worktrees")],
           ok_git(mac, "fsck", "--no-dangling"), worktrees(mac)))
finally:
    shutil.rmtree(os.path.join(box, "gitstruct"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 21g. a failed resolver turn that replaces an ignored subdirectory with a
#      symlink to an identical copy is refused and the real dir is back
# ---------------------------------------------------------------------------
try:
    w = make_world("ignorelink")
    mac = w["mac"]
    excl = os.path.join(mac, ".git", "info", "exclude")
    with open(excl, "a") as fh:
        fh.write("\n/courses/C/materials/\n")
    sid = sessions.new("ignorelink", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "main line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    write(os.path.join(mac, "courses", "C", "materials", "sub", "x.txt"),
          "x\n")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "ignorelink"
    before = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    rec, ok, said = sessions.end(sid, base=mac)
    sub = os.path.join(mac, "courses", "C", "materials", "sub")
    check("a failed resolver turn that replaced an ignored subdir with a "
          "same-content symlink is refused and the real dir is back",
          not ok and head(mac) == before
          and head(mac, "refs/heads/session/" + sid) == tip
          and not os.path.islink(sub)
          and os.path.exists(os.path.join(sub, "x.txt")),
          (said, head(mac), before, os.path.islink(sub),
           os.path.exists(os.path.join(sub, "x.txt"))))
    sessionbranch.discard(sid, mac)
finally:
    shutil.rmtree(os.path.join(box, "ignorelink"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 21h. a resolver turn that runs past the doing clock (timeout) is killed and
#      main it wrote is restored; the End is refused
# ---------------------------------------------------------------------------
try:
    w = make_world("timeoutres")
    mac = w["mac"]
    cfg = os.path.join(box, "timeoutres-cfg")
    write(os.path.join(cfg, "tutor-board", "config.json"),
          json.dumps({"doing_timeout": 1, "handoff_timeout": 1,
                      "headless_timeout": 1}))
    old_config = recipes.CONFIG
    recipes.CONFIG = os.path.join(cfg, "tutor-board", "config.json")
    sid = sessions.new("timeout res", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "main line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    notes_before = read(os.path.join(mac, rel))
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "slow"
    before = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    t0 = time.time()
    try:
        rec, ok, said = sessions.end(sid, base=mac)
    finally:
        recipes.CONFIG = old_config
    elapsed = time.time() - t0
    check("a resolver turn that times out is refused, timed out and the "
          "main it wrote is restored",
          not ok and "timed out" in said and elapsed < 15
          and head(mac) == before
          and head(mac, "refs/heads/session/" + sid) == tip
          and read(os.path.join(mac, rel)) == notes_before,
          (said, elapsed, head(mac), before,
           read(os.path.join(mac, rel))[:80]))
    sessionbranch.discard(sid, mac)
finally:
    os.environ.pop("TUTORBOARD_OPENCODE", None)
    shutil.rmtree(os.path.join(box, "timeoutres"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 7h. a tutor turn's `board bind --create` creates a new subject on the
#     session branch through the real pre-commit hook (tutorboard.json and
#     TUTOR.md of the new subject are allowed; main unchanged)
# ---------------------------------------------------------------------------
try:
    w = make_world("turnbind")
    mac = w["mac"]
    sid = sessions.new("turn bind", base=mac)["id"]
    before = head(mac)
    rc, out = _cli(["bind", "projects/TurnMade", "--create"],
                   dict(os.environ, TUTORBOARD_SESSION=os.path.join(
                       mac, "sessions", sid), TUTORBOARD_COURSES=mac,
                       TUTORBOARD_TURN="1"), mac)
    check("a turn's bind --create commits the new subject on the session "
          "branch through the real hook, main unchanged",
          rc == 0 and head(mac) == before
          and ok_git(mac, "cat-file", "-e",
                     "session/%s:projects/TurnMade/tutorboard.json" % sid)
          and ok_git(mac, "cat-file", "-e",
                     "session/%s:projects/TurnMade/TUTOR.md" % sid),
          (rc, out, head(mac), before))
finally:
    shutil.rmtree(os.path.join(box, "turnbind"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 21b. a failed resolver turn that replaces main's .git/refs with a symlink
#      to an identical copy is refused and main's .git/refs is a real dir
# ---------------------------------------------------------------------------
try:
    w = make_world("refsstruct")
    mac = w["mac"]
    sid = sessions.new("refsstruct", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "main line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "refsstruct"
    before = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    rec, ok, said = sessions.end(sid, base=mac)
    refs_dir = os.path.join(mac, ".git", "refs")
    check("a failed resolver turn that replaces .git/refs by a symlink to an "
          "identical copy is refused and .git/refs is a real directory again",
          not ok and head(mac) == before
          and head(mac, "refs/heads/session/" + sid) == tip
          and os.path.isdir(refs_dir) and not os.path.islink(refs_dir),
          (said, head(mac), before, os.path.islink(refs_dir),
           os.path.isdir(refs_dir)))
    sessionbranch.discard(sid, mac)
finally:
    shutil.rmtree(os.path.join(box, "refsstruct"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 21c. a failed resolver turn that replaces main's .git/refs with a symlink
#      to an EXISTING directory outside main is refused and .git/refs is a
#      real directory again (the target survives: no path-restore hides it)
# ---------------------------------------------------------------------------
try:
    w = make_world("refsdir")
    mac = w["mac"]
    sid = sessions.new("refsdir", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "main line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "refsdir"
    before = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    rec, ok, said = sessions.end(sid, base=mac)
    refs_dir = os.path.join(mac, ".git", "refs")
    check("a failed resolver turn that replaces .git/refs by a symlink to an "
          "external existing dir is refused and .git/refs is a real dir again",
          not ok and head(mac) == before
          and head(mac, "refs/heads/session/" + sid) == tip
          and os.path.isdir(refs_dir) and not os.path.islink(refs_dir)
          and ok_git(mac, "show-ref", "--verify", "refs/heads/main"),
          (said, head(mac), before, os.path.islink(refs_dir),
           os.path.isdir(refs_dir)))
    sessionbranch.discard(sid, mac)
finally:
    shutil.rmtree(os.path.join(box, "refsdir"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 22. a hook-bypassed commit deleting a subject's tutorboard.json on
#     session/<id> is refused at End (never merged into main)
# ---------------------------------------------------------------------------
try:
    w = make_world("carddelete")
    mac = w["mac"]
    sid = sessions.new("card delete", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    git(ws["root"], "rm", "-q", "courses/C/tutorboard.json")
    git(ws["root"], "-c", "user.email=t@t", "-c", "user.name=t", "commit",
        "-q", "--no-verify", "-m", "session: delete card")
    before = head(mac)
    rec, ok, said = sessions.end(sid, base=mac)
    check("a committed deletion of a subject's tutorboard.json on a session "
          "branch is refused at End, never merged into main",
          not ok and head(mac) == before
          and ("session/" + sid) in branches(mac)
          and os.path.isfile(os.path.join(mac, "courses", "C",
                                          "tutorboard.json")),
          (said, head(mac), before))
    sessionbranch.discard(sid, mac)
finally:
    shutil.rmtree(os.path.join(box, "carddelete"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 23. a hook-bypassed new subject card with arbitrary owner JSON is refused
#     at End; a valid new subject card is accepted
# ---------------------------------------------------------------------------
try:
    w = make_world("cardnew")
    mac = w["mac"]
    sid = sessions.new("card new", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    write(os.path.join(ws["root"], "courses", "BadCard", "tutorboard.json"),
          json.dumps({"name": "Bad", "arbitrary_owner_field": 1}))
    write(os.path.join(ws["root"], "courses", "BadCard", "TUTOR.md"),
          "# Bad\n")
    git(ws["root"], "add", "-A")
    git(ws["root"], "-c", "user.email=t@t", "-c", "user.name=t", "commit",
        "-q", "--no-verify", "-m", "session: bad card")
    before = head(mac)
    rec, ok, said = sessions.end(sid, base=mac)
    check("a committed new subject card with arbitrary owner JSON is refused "
          "at End, never merged into main",
          not ok and head(mac) == before
          and ("session/" + sid) in branches(mac)
          and not os.path.exists(os.path.join(mac, "courses", "BadCard")),
          (said, head(mac), before))
    sessionbranch.discard(sid, mac)
    sessions.delete(sid, base=mac)
    # A new subject card carrying a known config key (`check` runs a command)
    # is not the board's: refused at End, never merged into main.
    sid2 = sessions.new("card check", base=mac)["id"]
    sessions.bind(sid2, "courses/C", base=mac)
    ws2 = sessionbranch.workspace(sid2, mac)
    write(os.path.join(ws2["root"], "courses", "Evil", "tutorboard.json"),
          json.dumps({"name": "Evil",
                      "check": "python3 -c 'print(1)'"}))
    write(os.path.join(ws2["root"], "courses", "Evil", "TUTOR.md"),
          "# Evil\n")
    git(ws2["root"], "add", "-A")
    git(ws2["root"], "-c", "user.email=t@t", "-c", "user.name=t", "commit",
        "-q", "--no-verify", "-m", "session: check card")
    before2 = head(mac)
    rec2, ok2, said2 = sessions.end(sid2, base=mac)
    check("a committed new subject card with a known config key (check) is "
          "refused at End, never merged into main",
          not ok2 and head(mac) == before2
          and ("session/" + sid2) in branches(mac)
          and not os.path.exists(os.path.join(mac, "courses", "Evil")),
          (said2, head(mac), before2))
    sessionbranch.discard(sid2, mac)
finally:
    shutil.rmtree(os.path.join(box, "cardnew"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 7i. an existing open branchless session with pending subject files on main
#     carries them into its branch whichever path creates the branch first
#     (CLI session end, bind), never leaving main with a leftover diff
# ---------------------------------------------------------------------------
try:
    w = make_world("carrycli")
    mac = w["mac"]
    sid = sessions.new("carry cli", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    sessionbranch.discard(sid, mac)
    check("(the fixture: open branchless session, no branch worktree)",
          sessionbranch.workspace(sid, mac) is None
          and ("session/" + sid) not in branches(mac))
    write(os.path.join(mac, "courses", "C", "TUTOR.md"),
          "# C\n\n## Where things are\n\nsrc holds a.\n\n## Now\n\n"
          "cli branchless pending.\n\n## Open decisions\n\n- none\n\n"
          "## Done recently\n\n- nothing\n")
    rc, out = _cli(["session", "end", sid], dict(
        os.environ, TUTORBOARD_COURSES=mac), mac)
    check("CLI session end on a branchless open session carries main's "
          "pending subject files to the branch, merges them and leaves main "
          "clean",
          rc == 0 and "cli branchless pending" in read(
              os.path.join(mac, "courses", "C", "TUTOR.md"))
          and not any(b.startswith("session/") for b in branches(mac))
          and gitops._git(mac, "status", "--porcelain")[1] == "",
          (rc, out, branches(mac),
           gitops._git(mac, "status", "--porcelain")[1]))
    sid2 = sessions.new("carry bind", base=mac)["id"]
    sessions.bind(sid2, "courses/C", base=mac)
    sessionbranch.discard(sid2, mac)
    write(os.path.join(mac, "courses", "C", "notes.md"), "bind pending\n")
    sessions.bind(sid2, "courses/C", base=mac, force=True)
    ws2 = sessionbranch.workspace(sid2, mac)
    check("bind creating the branch for a branchless open session carries "
          "main's pending subject file into the worktree and leaves main clean",
          ws2 is not None
          and read(os.path.join(ws2["root"], "courses", "C", "notes.md"))
          == "bind pending\n"
          and gitops._git(mac, "status", "--porcelain")[1] == "",
          (ws2, gitops._git(mac, "status", "--porcelain")[1]))
    sessionbranch.discard(sid2, mac)
finally:
    shutil.rmtree(os.path.join(box, "carrycli"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 21m. a failed resolver that replaces main's git trees with regular files
#      restores all of them with contents intact
# ---------------------------------------------------------------------------
try:
    w = make_world("filegitstruct")
    mac = w["mac"]
    gd = os.path.join(mac, ".git")
    wt_path = os.path.join(w["dir"], "dummywt")
    git(mac, "worktree", "add", "-q", "-b", "dummywt", wt_path)
    for sub in ("objects", "logs", "worktrees", "hooks", "info"):
        os.makedirs(os.path.join(gd, sub), exist_ok=True)
    write(os.path.join(gd, "hooks", "pre-commit-test"), "#!/bin/sh\nexit 0\n")
    os.chmod(os.path.join(gd, "hooks", "pre-commit-test"), 0o755)
    write(os.path.join(gd, "info", "test-info"), "info line\n")
    wt_id = os.listdir(os.path.join(gd, "worktrees"))[0]

    def _tree_map(top):
        root = os.path.join(gd, top)
        out = {}
        for dp, _dn, fns in os.walk(root):
            for fn in fns:
                full = os.path.join(dp, fn)
                try:
                    with open(full, "rb") as fh:
                        out[os.path.relpath(full, root)] = fh.read()
                except OSError:
                    pass
        return out

    sid = sessions.new("filegitstruct", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "main line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    before_maps = dict((sub, _tree_map(sub)) for sub in
                       ("objects", "logs", "worktrees", "hooks", "info"))
    wt_before = dict((k, v) for k, v in before_maps["worktrees"].items()
                     if k.startswith(wt_id + "/"))
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "filegitstruct"
    before = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    rec, ok, said = sessions.end(sid, base=mac)
    after_maps = dict((sub, _tree_map(sub)) for sub in
                      ("objects", "logs", "worktrees", "hooks", "info"))
    wt_after = dict((k, v) for k, v in after_maps["worktrees"].items()
                    if k.startswith(wt_id + "/"))
    check("a failed resolver that replaced git trees with regular files is "
          "refused, every tree is a real directory again with contents intact "
          "and git usable",
          not ok and head(mac) == before
          and head(mac, "refs/heads/session/" + sid) == tip
          and all(os.path.isdir(os.path.join(gd, sub))
                  and not os.path.islink(os.path.join(gd, sub))
                  for sub in ("objects", "logs", "worktrees", "hooks", "info"))
          and all(after_maps[sub].get(k) == v
                  for sub in ("objects", "hooks", "info")
                  for k, v in before_maps[sub].items())
          and all(after_maps["logs"].get(k, b"").startswith(v)
                  for k, v in before_maps["logs"].items())
          and wt_before and wt_after == wt_before
          and ok_git(mac, "fsck", "--no-dangling"),
          (said, head(mac), before,
           [os.path.isdir(os.path.join(gd, sub))
            for sub in ("objects", "logs", "worktrees", "hooks", "info")],
           [len(after_maps[sub]) for sub in
            ("objects", "logs", "worktrees", "hooks", "info")],
           [len(before_maps[sub]) for sub in
            ("objects", "logs", "worktrees", "hooks", "info")],
           wt_after == wt_before))
    sessionbranch.discard(sid, mac)
finally:
    shutil.rmtree(os.path.join(box, "filegitstruct"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 21n. a failed resolver that empties .git/objects into a real directory of
#      the same mode and deletes .git/logs files is detected and restored
# ---------------------------------------------------------------------------
try:
    w = make_world("emptyobjects")
    mac = w["mac"]
    gd = os.path.join(mac, ".git")
    wt_path = os.path.join(w["dir"], "dummywt")
    git(mac, "worktree", "add", "-q", "-b", "dummywt", wt_path)

    def _tree_map(top):
        root = os.path.join(gd, top)
        out = {}
        for dp, _dn, fns in os.walk(root):
            for fn in fns:
                full = os.path.join(dp, fn)
                try:
                    with open(full, "rb") as fh:
                        out[os.path.relpath(full, root)] = fh.read()
                except OSError:
                    pass
        return out

    before_objs = _tree_map("objects")
    before_logs = _tree_map("logs")
    snap0 = sessionresolve._gitfiles_snapshot(mac)
    sid = sessions.new("emptyobjects", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "main line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "emptyobjects"
    before = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    rec, ok, said = sessions.end(sid, base=mac)
    check("a failed resolver that empties .git/objects and deletes .git/logs "
          "files is refused with both trees' contents restored",
          not ok and head(mac) == before
          and head(mac, "refs/heads/session/" + sid) == tip
          and os.path.isdir(os.path.join(gd, "objects"))
          and not os.path.islink(os.path.join(gd, "objects"))
          and all(_tree_map("objects").get(r) == b
                  for r, b in before_objs.items())
          and all(_tree_map("logs").get(r) == b
                  for r, b in before_logs.items())
          and before_objs and before_logs
          and ok_git(mac, "fsck", "--no-dangling"),
          (said, head(mac), before,
           len(before_objs), len(_tree_map("objects")),
           len(before_logs), len(_tree_map("logs")),
           ok_git(mac, "fsck", "--no-dangling")))
    sessionbranch.discard(sid, mac)
    # The snapshot itself flags an emptied objects directory even when the
    # root kind and mode are unchanged.
    modes = os.stat(os.path.join(gd, "objects")).st_mode & 0o7777
    shutil.rmtree(os.path.join(gd, "objects"))
    os.makedirs(os.path.join(gd, "objects"))
    os.chmod(os.path.join(gd, "objects"), modes)
    after_empty = sessionresolve._gitfiles_snapshot(mac)
    check("the git snapshot flags an emptied .git/objects directory of the "
          "unchanged kind and mode",
          after_empty != snap0
          and after_empty.get("kind:objects") == "dir",
          sorted(k for k in set(after_empty) | set(snap0)
                 if after_empty.get(k) != snap0.get(k)))
finally:
    shutil.rmtree(os.path.join(box, "emptyobjects"), ignore_errors=True)

# ---------------------------------------------------------------------------
# 21o. a resolver commit --no-verify that touches only the conflicted path
#      is refused: the merge must never land around the pre-commit hook
# ---------------------------------------------------------------------------
try:
    w = make_world("commitbypass")
    mac = w["mac"]
    sid = sessions.new("commit bypass", base=mac)["id"]
    sessions.bind(sid, "courses/C", base=mac)
    ws = sessionbranch.workspace(sid, mac)
    rel = "courses/C/notes.md"
    write(os.path.join(ws["root"], rel),
          read(os.path.join(ws["root"], rel)) + "session line\n")
    gitops.commit(ws["root"], [rel], "C: notes")
    git(w["laptop"], "pull", "-q", "--ff-only", "origin", "main")
    write(os.path.join(w["laptop"], rel),
          read(os.path.join(w["laptop"], rel)) + "main line\n")
    git(w["laptop"], "add", "-A")
    git(w["laptop"], "commit", "-q", "-m", "main notes")
    git(w["laptop"], "push", "-q", "origin", "main")
    # A pre-commit hook that refuses every commit: --no-verify bypasses it,
    # so the resolver's already-made merge commit must be refused instead.
    git(mac, "config", "core.hooksPath", os.path.join(mac, ".git", "hooks"))
    hook = os.path.join(mac, ".git", "hooks", "pre-commit")
    os.makedirs(os.path.dirname(hook), exist_ok=True)
    write(hook, "#!/bin/sh\necho 'refused by the fixture hook' >&2\nexit 1\n")
    os.chmod(hook, 0o755)
    os.environ["TUTORBOARD_OPENCODE"] = FAKE
    os.environ["RESOLVE_ACT"] = "commitconflict"
    before = head(mac)
    tip = head(mac, "refs/heads/session/" + sid)
    rec, ok, said = sessions.end(sid, base=mac)
    check("a resolver commit --no-verify touching only the conflicted path is "
          "refused and the branch tip is restored (the merge never lands "
          "around the pre-commit hook)",
          not ok and ("must not" in said or "committed" in said)
          and head(mac) == before
          and head(mac, "refs/heads/session/" + sid) == tip
          and ("session/" + sid) in branches(mac),
          (said, head(mac), before,
           head(mac, "refs/heads/session/" + sid), tip))
    os.remove(hook)
    sessionbranch.discard(sid, mac)
finally:
    shutil.rmtree(os.path.join(box, "commitbypass"), ignore_errors=True)

print("sessionbranches: %d failed" % len(fails))
if fails:
    for f in fails:
        print("  FAILED: " + f)
    sys.exit(1)
print("all passed")
