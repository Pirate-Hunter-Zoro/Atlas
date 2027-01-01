#!/usr/bin/env python3
"""One resolver: which workspace and session a CLI command runs on.

1. `TUTORBOARD_SESSION`, when set, is the session directory.
2. Otherwise a command that needs a session refuses, creating nothing, and one
   that reads only the subject gets a sessionless Repo over `find_repo()`.
3. `Repo` requires a session directory: a workspace has no default `live/`.
4. `find_repo` never answers with the Atlas root: `board next` there exits
   non-zero and creates nothing.
5. `board status` with no session prints the server line alone and exits 0,
   anywhere, creating nothing.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ATLAS = os.path.dirname(ROOT)
BOARD = os.path.join(ROOT, "bin", "board")
sys.path.insert(0, ROOT)

from tutorboard.course import repo as course_repo              # noqa: E402

fails = []


def check(name, cond, detail=""):
    if cond:
        print("ok   " + name)
    else:
        fails.append(name)
        print("FAIL " + name + (("\n       " + str(detail)) if detail else ""))


def listing(top):
    """The Atlas root's own entries: where a stray live/ would appear. Not a
    deep walk, because other suites write below it while this one runs."""
    return set(os.listdir(top))


def run(args, cwd, session=None, env_extra=None):
    env = dict(os.environ)
    env.pop("TUTORBOARD_SESSION", None)
    env.setdefault("BOARD_NO_TAILNET", "1")
    if session:
        env["TUTORBOARD_SESSION"] = session
    if env_extra:
        env.update(env_extra)
    p = subprocess.run([sys.executable, BOARD] + args, cwd=cwd, env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       timeout=120)
    return p.returncode, p.stdout.decode("utf-8", "replace")


def snapshot(root, skip=()):
    """`{relative path: bytes}` of every file and directory under `root`,
    leaving out the named top-level directories."""
    out = {}
    if not os.path.isdir(root):
        return out
    for parent, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs
                         if not (parent == root and d in skip))
        for name in sorted(files):
            path = os.path.join(parent, name)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            try:
                with open(path, "rb") as fh:
                    out[rel] = fh.read()
            except OSError:
                out[rel] = b"<unreadable>"
        for name in dirs:
            rel = os.path.relpath(os.path.join(parent, name), root)
            out[rel.replace(os.sep, "/") + "/"] = b""
    return out


base = tempfile.mkdtemp(prefix="resolver-")
was = os.environ.pop("TUTORBOARD_SESSION", None)
try:
    ws = os.path.join(base, "ws")
    os.makedirs(os.path.join(ws, "notes"))
    with open(os.path.join(ws, "tutorboard.json"), "w") as fh:
        fh.write('{"name": "ws"}')

    check("with no session bound, a root has no session paths",
          course_repo.session_dir(ws) is None
          and course_repo.session_path(ws, "cards") is None)
    try:
        course_repo.Repo(ws)
        got = "made"
    except TypeError:
        got = "refused"
    check("Repo requires a session directory", got == "refused")
    try:
        course_repo.Repo(ws, "")
        got = "made"
    except ValueError:
        got = "refused"
    check("and an empty one is no session directory", got == "refused")
    check("find_repo walks up to the nearest workspace",
          course_repo.find_repo(os.path.join(ws, "notes")) == ws)

    try:
        course_repo.resolve(ws, create=False)
        got = "resolved"
    except course_repo.NoWorkspace as exc:
        got = exc.code
    check("without the variable a session command is refused",
          isinstance(got, str) and "TUTORBOARD_SESSION" in got)
    r = course_repo.resolve(ws, create=False, need_session=False)
    check("and a subject command gets a sessionless Repo over the workspace",
          r.root == ws and r.sessionless
          and os.path.basename(r.session) == course_repo.NONE)
    check("which makes nothing", not os.path.exists(r.session)
          and not os.path.exists(os.path.join(ws, "live")))
    code, out = run(["next", "probe"], ws)
    check("`board next` in a workspace with no session exits non-zero, "
          "creating nothing", code != 0 and "TUTORBOARD_SESSION" in out
          and not os.path.exists(os.path.join(ws, "live")))
    code, out = run(["status"], ws)
    check("`board status` there prints the server line alone and exits 0",
          code == 0 and out.startswith("server:  ")
          and len(out.strip().splitlines()) == 1
          and not os.path.exists(os.path.join(ws, "live")))

    sess = os.path.join(base, "sessions", "20261008-120000")
    os.environ["TUTORBOARD_SESSION"] = sess
    r = course_repo.resolve(ws)
    check("TUTORBOARD_SESSION is the session directory",
          r.session == sess and r.cards == os.path.join(sess, "cards")
          and os.path.isdir(os.path.join(sess, "cards")))
    check("and the workspace's own live/ is left alone",
          not os.path.exists(os.path.join(ws, "live")))
    check("code holding only the root reaches the same session",
          course_repo.session_path(ws, "turns.jsonl") == os.path.join(sess, "turns.jsonl"))
    os.environ.pop("TUTORBOARD_SESSION")
    course_repo._BOUND.clear()

    for where in (ATLAS, ROOT):
        try:
            course_repo.find_repo(where)
            got = "returned"
        except course_repo.NoWorkspace as exc:
            got = exc.code
        check("find_repo refuses %s" % os.path.relpath(where, ATLAS),
              isinstance(got, str) and "not a workspace" in got)

    before = listing(ATLAS)
    code, out = run(["next", "probe"], ATLAS)
    check("`board next` at the Atlas root exits non-zero",
          code != 0 and ("not a workspace" in out or "TUTORBOARD_SESSION" in out))
    check("and creates nothing", listing(ATLAS) == before)
    code, out = run(["status"], ATLAS)
    check("`board status` at the Atlas root prints the server line alone",
          code == 0 and out.startswith("server:  ")
          and len(out.strip().splitlines()) == 1)
    check("and creates nothing", listing(ATLAS) == before)

    proc = subprocess.run([sys.executable, BOARD, "write", "note", "probe"],
                          cwd=ATLAS, input=b"what the next turn needs\n",
                          env=dict(os.environ, TUTORBOARD_SESSION=sess),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          timeout=120)
    check("with TUTORBOARD_SESSION a write at the Atlas root lands in the session",
          proc.returncode == 0 and any(
              n.endswith("probe.md") for n in os.listdir(os.path.join(sess, "cards"))))
    check("and still creates nothing there", listing(ATLAS) == before)

    # `board status` with TUTORBOARD_SESSION on an open stored session in a
    # git checkout with no session branch: reads it without creating a branch,
    # worktree or any file. This mirrors the real open session's shape.
    gbase = os.path.join(base, "status-git")
    new_subject = "courses/Math-Explorations"
    os.makedirs(os.path.join(gbase, *new_subject.split("/")))
    gitcfg = os.path.join(base, "status-gitconfig")
    with open(gitcfg, "w", encoding="utf-8") as fh:
        fh.write("[init]\n\tdefaultBranch = main\n[core]\n\tautocrlf = false\n"
                 "[safe]\n\tdirectory = *\n[user]\n\tname = Atlas Test\n"
                 "\temail = atlas-test@example.invalid\n")
    genv = dict(os.environ, GIT_CONFIG_GLOBAL=gitcfg,
                GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
                "GIT_OBJECT_DIRECTORY"):
        genv.pop(key, None)

    def git(cwd, *args):
        p = subprocess.run(["git", "-C", cwd] + list(args), env=genv,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           universal_newlines=True, timeout=120)
        if p.returncode != 0:
            raise RuntimeError("git %s in %s failed:\n%s"
                               % (" ".join(args), cwd, p.stdout))
        return p.stdout.strip()

    def put(path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    put(os.path.join(gbase, ".gitignore"), "/sessions/\n")
    put(os.path.join(gbase, *new_subject.split("/"), "tutorboard.json"),
        '{"name": "Math Explorations"}')
    put(os.path.join(gbase, *new_subject.split("/"), "TUTOR.md"),
        "# Math Explorations\n\n## Now\n\nNothing yet.\n")
    git(gbase, "init", "-q", "-b", "main")
    git(gbase, "config", "user.name", "Atlas Test")
    git(gbase, "config", "user.email", "atlas-test@example.invalid")
    git(gbase, "add", "--", ".gitignore", "courses")
    git(gbase, "commit", "-q", "-m", "status fixture")
    head_before = git(gbase, "rev-parse", "HEAD")
    sid_open = "20261103-163801"
    where_open = os.path.join(gbase, "sessions", sid_open)
    os.makedirs(where_open)
    with open(os.path.join(where_open, "session.json"), "w",
              encoding="utf-8") as fh:
        fh.write(json.dumps({
            "id": sid_open, "title": None,
            "subject": "courses/Galois-Theory", "mode": "teach",
            "opened": "2026-11-03 16:38:01", "ended": None,
            "writeup": "%s/chapters/ch08-algebraic-closure-of-a-field/"
                       "homework/ch08-homework.tex" % new_subject,
            "problem": "25", "seen": 1797532370.368612,
            "code": None, "view": "board", "doc": None,
        }, indent=2))
    status_state = os.path.join(base, "status-state")
    before_status = snapshot(gbase, skip=(".git",))
    code, out = run(["status"], gbase, session=where_open,
                    env_extra=dict(genv, BOARD_STATE_DIR=status_state))
    check("`board status` with TUTORBOARD_SESSION reads an open stored "
          "session in git",
          code == 0 and "repo:    %s"
          % os.path.join(gbase, *new_subject.split("/")) in out
          and "course:  Math Explorations" in out
          and "mode:    teach" in out, (code, out))
    check("and creates no session branch, worktree or file",
          git(gbase, "branch", "--list", "session/*") == ""
          and git(gbase, "worktree", "list", "--porcelain").count(
              "worktree ") == 1
          and git(gbase, "rev-parse", "HEAD") == head_before
          and git(gbase, "status", "--porcelain") == ""
          and snapshot(gbase, skip=(".git",)) == before_status
          and not os.path.exists(status_state),
          (git(gbase, "branch", "--list", "session/*"),
           git(gbase, "status", "--porcelain"), status_state))
finally:
    os.environ.pop("TUTORBOARD_SESSION", None)
    if was is not None:
        os.environ["TUTORBOARD_SESSION"] = was
    shutil.rmtree(base, ignore_errors=True)


print("%d FAILURES" % len(fails) if fails
      else "a command runs on one session directory, and never on the Atlas root")
sys.exit(1 if fails else 0)
