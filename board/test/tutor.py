#!/usr/bin/env python3
"""`board tutor`: a terminal lesson end to end, with a fake opencode.

    python3 board/test/tutor.py

A temp git fixture (a bare origin and an Atlas clone carrying `.githooks`),
a temp HOME/config/state, a temporary `sk-test` keys.env (mode 600), and a
fake opencode (`TUTORBOARD_OPENCODE`). The real `board tutor <subject>` CLI
is driven with piped stdin, non-TTY: the opening turn prints its card, the
student types an answer, the fake grades it, writes a card with `board write`,
runs `board writeup add --no-build` and `board memo`, and `/end` runs the
wrap-up before End commits the branch, merges it into main, pushes origin and
deletes the branch and worktree. Then `--session <id>` resumes it and `/mode`
changes the stored mode. Nothing reaches a network, DeepSeek, the real
sessions store, a real subject or a real key.

Also checks the CLI's refusals: a non-ID `--session` and a path-shaped subject
never create a session or a branch, and model card text is stripped of
terminal control characters before printing.

Stdlib only.
"""

import contextlib
import glob
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BOARD_DIR = os.path.dirname(HERE)
ATLAS = os.path.dirname(BOARD_DIR)
BOARD = os.path.join(BOARD_DIR, "bin", "board")
sys.path.insert(0, BOARD_DIR)

from tutorboard import terminal as terminal_mod                     # noqa: E402

fails = []


def check(name, cond, detail=""):
    if cond:
        print("ok   " + name)
    else:
        fails.append(name)
        print("FAIL " + name + (("\n       " + str(detail)[:3000])
                               if detail else ""))


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    if mode is not None and os.name == "posix":
        os.chmod(path, mode)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def read_json(path):
    try:
        return json.loads(read(path))
    except (OSError, ValueError):
        return None


def json_lines(path):
    out = []
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


BASE = tempfile.mkdtemp(prefix="tutor-terminal-")

try:
    GITCONFIG = os.path.join(BASE, "gitconfig")
    write(GITCONFIG,
          "[init]\n\tdefaultBranch = main\n[core]\n\tautocrlf = false\n"
          "[safe]\n\tdirectory = *\n"
          "[user]\n\tname = Atlas Test\n\temail = atlas-test@example.invalid\n")
    GIT_ENV = dict(os.environ, GIT_CONFIG_GLOBAL=GITCONFIG,
                   GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0",
                   PYTHONDONTWRITEBYTECODE="1")
    for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
              "GIT_OBJECT_DIRECTORY", "DEEPSEEK_API_KEY"):
        GIT_ENV.pop(k, None)

    def git(cwd, *args, must=True):
        p = subprocess.run(["git", "-C", cwd] + list(args), env=GIT_ENV,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           universal_newlines=True, timeout=120)
        if must and p.returncode != 0:
            raise RuntimeError("git %s in %s failed:\n%s"
                               % (" ".join(args), cwd, p.stdout))
        return p.stdout.strip()

    def parse_worktrees(atlas):
        out = git(atlas, "worktree", "list", "--porcelain")
        rows, cur = [], {}
        for line in out.splitlines():
            if not line.strip():
                if cur:
                    rows.append(cur)
                    cur = {}
                continue
            key, _, val = line.partition(" ")
            cur[key] = val
        if cur:
            rows.append(cur)
        return rows

    def session_worktree(atlas, sid):
        ref = "refs/heads/session/" + sid
        for row in parse_worktrees(atlas):
            if row.get("branch") == ref:
                return row.get("worktree")
        return None

    # -----------------------------------------------------------------
    # the fixture: bare origin + Atlas clone, .githooks, synthetic course
    # -----------------------------------------------------------------
    ORIGIN = os.path.join(BASE, "origin.git")
    os.makedirs(ORIGIN)
    subprocess.run(["git", "init", "-q", "--bare", ORIGIN],
                   env=GIT_ENV, check=True, timeout=120)
    subprocess.run(["git", "-C", ORIGIN, "symbolic-ref", "HEAD",
                    "refs/heads/main"], env=GIT_ENV, check=True, timeout=60)
    ATLAS_COPY = os.path.join(BASE, "atlas")
    os.makedirs(ATLAS_COPY)
    subprocess.run(["git", "init", "-q", "-b", "main", ATLAS_COPY],
                   env=GIT_ENV, check=True, timeout=120)
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo")
    shutil.copytree(os.path.join(ATLAS, ".githooks"),
                    os.path.join(ATLAS_COPY, ".githooks"), ignore=ignore)
    shutil.copytree(os.path.join(BOARD_DIR, "tutorboard"),
                    os.path.join(ATLAS_COPY, "board", "tutorboard"),
                    ignore=ignore)
    os.makedirs(os.path.join(ATLAS_COPY, "board", "bin"), exist_ok=True)
    shutil.copy2(BOARD, os.path.join(ATLAS_COPY, "board", "bin", "board"))
    POST_COMMIT = (
        "#!/usr/bin/env bash\n"
        "set -u\n"
        'LOG="${TUTOR_FIXTURE_HOOK_LOG:-}"\n'
        '[ -n "$LOG" ] || exit 0\n'
        'MAIN="${TUTOR_FIXTURE_MAIN:-}"\n'
        '[ -n "$MAIN" ] || exit 0\n'
        'BRANCH="$(git rev-parse --abbrev-ref HEAD)"\n'
        'python3 - "$MAIN" "$LOG" "$BRANCH" <<\'PY\'\n'
        "import json, os, sys\n"
        "main, log, branch = sys.argv[1:4]\n"
        "out = {'branch': branch, 'sessions': {}}\n"
        "store = os.path.join(main, 'sessions')\n"
        "try:\n"
        "    names = sorted(os.listdir(store))\n"
        "except OSError:\n"
        "    names = []\n"
        "for sid in names:\n"
        "    try:\n"
        "        with open(os.path.join(store, sid, 'agent.json'),\n"
        "                  encoding='utf-8') as fh:\n"
        "            agent = json.load(fh)\n"
        "    except (OSError, ValueError):\n"
        "        continue\n"
        "    out['sessions'][sid] = {'turn_pid': agent.get('turn_pid'),\n"
        "                            'state': agent.get('state')}\n"
        "with open(log, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(json.dumps(out) + '\\n')\n"
        "PY\n"
        "exit 0\n")
    write(os.path.join(ATLAS_COPY, ".githooks", "post-commit"),
          POST_COMMIT, 0o755)
    write(os.path.join(ATLAS_COPY, ".gitignore"),
          "/sessions/\n.ink/\nlive/\n__pycache__/\n*.pyc\n*.pdf\n*.aux\n*.log\n")
    COURSE = os.path.join(ATLAS_COPY, "courses", "Terminal-Fixture")
    write(os.path.join(COURSE, "tutorboard.json"),
          json.dumps({"name": "Terminal Fixture"}))
    write(os.path.join(COURSE, "RULES.md"),
          "# Terminal Fixture\n\nOne exercise at a time, in plain terminal text.\n")
    ORIGINAL_TUTOR = (
        "# Terminal Fixture\n\n"
        "## Where things are\n\nNothing recorded yet.\n\n"
        "## Now\n\nNo lesson has started.\n\n"
        "## Open decisions\n\nNone.\n\n"
        "## Done recently\n\nNone.\n")
    write(os.path.join(COURSE, "TUTOR.md"), ORIGINAL_TUTOR)
    git(ATLAS_COPY, "config", "user.name", "Atlas Test")
    git(ATLAS_COPY, "config", "user.email", "atlas-test@example.invalid")
    git(ATLAS_COPY, "config", "core.hooksPath", ".githooks")
    git(ATLAS_COPY, "remote", "add", "origin", ORIGIN)
    git(ATLAS_COPY, "add", "--", ".gitignore", ".githooks", "board", "courses")
    git(ATLAS_COPY, "commit", "-q", "-m", "fixture")
    git(ATLAS_COPY, "push", "-q", "-u", "origin", "main")
    MAIN_TIP = git(ATLAS_COPY, "rev-parse", "HEAD")

    # temp home/config/state, sk-test keys.env mode 600, fake opencode
    WORK = os.path.join(BASE, "work")
    HOME = os.path.join(WORK, "home")
    TMP = os.path.join(WORK, "tmp")
    STATE = os.path.join(WORK, "state")
    CONFIG = os.path.join(HOME, ".config")
    CACHE = os.path.join(HOME, ".cache")
    XDG_STATE = os.path.join(HOME, ".local", "state")
    for d in (HOME, TMP, STATE, CONFIG, CACHE, XDG_STATE):
        os.makedirs(d, exist_ok=True)
    KEYS = os.path.join(CONFIG, "tutor-board", "keys.env")
    write(KEYS, "DEEPSEEK_API_KEY=sk-test-tutor\n", 0o600)
    check("fixture keys.env is mode 600",
          os.name != "posix" or (os.stat(KEYS).st_mode & 0o777) == 0o600)

    PROMPT_LOG = os.path.join(WORK, "opencode-prompts.jsonl")
    HOOK_LOG = os.path.join(WORK, "commit-agent.jsonl")
    SHIM_MARKER = os.path.join(WORK, "forbidden-tool-used")
    FAKE = os.path.join(WORK, "fake-opencode")
    write(FAKE, r'''#!/usr/bin/env python3
import json, os, subprocess, sys
PROMPT = sys.argv[-1]
SESSION = os.environ.get("TUTORBOARD_SESSION", "")
SID = os.path.basename(SESSION)
LOG = %r
def log(kind):
    rec = {
        "kind": kind, "sid": SID, "cwd": os.getcwd(),
        "pwd": os.environ.get("PWD"),
        "prompt": PROMPT, "argv": sys.argv[1:],
        "surface": os.environ.get("TUTORBOARD_SURFACE"),
        "turn": os.environ.get("TUTORBOARD_TURN"),
        "key_env": bool(os.environ.get("DEEPSEEK_API_KEY")),
        "key_in_argv": any("sk-test-tutor" in str(a) for a in sys.argv),
    }
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec) + "\n")
def board(args, stdin=""):
    p = subprocess.run(["board"] + args, input=stdin,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       universal_newlines=True)
    if p.returncode != 0:
        sys.stderr.write(p.stdout)
        raise SystemExit(p.returncode)
    return p.stdout
if "This session is ending now" in PROMPT:
    log("wrapup")
    board(["memo", "Now"],
          "The student answered 2 + 2 = 4; next is 3 + 3.\n")
elif "This terminal coaching lesson has started" in PROMPT:
    log("opening")
    board(["write", "question", "first-question"],
          "Exercise 1: what is 2 + 2?\n\nType the number.\n")
else:
    log("answer")
    board(["write", "correct", "graded-answer"],
          "Correct: 4.\n\nNext question: what is 3 + 3?\n")
    board(["writeup", "add", "1", "--no-build"],
          "What is 2 + 2?\n---\n2 + 2 = 4.\n")
    board(["memo", "Where things are"],
          "Exercise 1 done: the student answered 2 + 2 = 4.\n")
print(json.dumps({"type": "step_finish", "sessionID": "fx", "part": {
    "cost": 0.01, "tokens": {"input": 100, "output": 20, "reasoning": 0,
                             "cache": {"read": 300, "write": 0}}}}))
''' % PROMPT_LOG, 0o755)

    FAIL_FAKE = os.path.join(WORK, "fake-opencode-fail")
    write(FAIL_FAKE, r'''#!/usr/bin/env python3
import sys
sys.stderr.write("!! Error: bad \x1b[31mred\x9b31m\x9d0;title\x07\x7f\n")
sys.exit(1)
''', 0o755)

    # Leaves a `pending` do-mode placeholder up on the opening turn, then
    # writes the report over it when the `[unfinished]` wake reaches it.
    PENDING_PATH = os.path.join(WORK, "pending-card-path")
    UNFINISHED_FAKE = os.path.join(WORK, "fake-opencode-unfinished")
    write(UNFINISHED_FAKE, r'''#!/usr/bin/env python3
import json, os, subprocess, sys
PROMPT = sys.argv[-1]
SESSION = os.environ.get("TUTORBOARD_SESSION", "")
SID = os.path.basename(SESSION)
LOG = %r
PENDING = %r
def log(kind):
    rec = {"kind": kind, "sid": SID, "cwd": os.getcwd(),
           "prompt": PROMPT, "surface": os.environ.get("TUTORBOARD_SURFACE")}
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec) + "\n")
def board(args, stdin=""):
    p = subprocess.run(["board"] + args, input=stdin,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       universal_newlines=True)
    if p.returncode != 0:
        sys.stderr.write(p.stdout)
        raise SystemExit(p.returncode)
    return p.stdout
if "This session is ending now" in PROMPT:
    log("wrapup")
    board(["memo", "Now"], "The pending turn was woken and reported.\n")
elif "[unfinished]" in PROMPT:
    log("unfinished")
    try:
        with open(PENDING, encoding="utf-8") as fh:
            card = fh.read().strip()
    except OSError:
        card = ""
    if card:
        board(["write", "--over", card],
              "Report: the work is done and verified.\n")
elif "This terminal coaching lesson has started" in PROMPT:
    log("opening")
    out = board(["write", "pending", "doing-placeholder"],
                "One sentence: I will do the thing.\n")
    with open(PENDING, "w", encoding="utf-8") as fh:
        fh.write(out.strip().splitlines()[-1].strip())
else:
    log("other")
print(json.dumps({"type": "step_finish", "sessionID": "fx", "part": {
    "cost": 0.01, "tokens": {"input": 100, "output": 20, "reasoning": 0,
                             "cache": {"read": 300, "write": 0}}}}))
''' % (PROMPT_LOG, PENDING_PATH), 0o755)

    # forbidden-service shims: anything that reaches a server, browser,
    # Tailscale, launchd, Azure or Homebrew leaves a marker.
    SHIMS = os.path.join(WORK, "shims")
    os.makedirs(SHIMS, exist_ok=True)
    for name in ("tailscale", "launchctl", "az", "brew", "open",
                 "xdg-open", "sensible-browser"):
        shim = os.path.join(SHIMS, name)
        write(shim, "#!/bin/sh\nprintf '%%s\\n' \"$0\" >> %s\nexit 127\n"
              % shlex.quote(SHIM_MARKER), 0o755)

    def fixture_env():
        env = {}
        for k, v in os.environ.items():
            if k.startswith(("TUTORBOARD_", "BOARD_", "ATLAS_")) or k in (
                    "DEEPSEEK_API_KEY", "AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION",
                    "GIT_ASKPASS", "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
                    "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "PWD"):
                continue
            env[k] = v
        env.update({
            "HOME": HOME, "USERPROFILE": HOME,
            "TEMP": TMP, "TMP": TMP, "TMPDIR": TMP,
            "XDG_CONFIG_HOME": CONFIG, "XDG_CACHE_HOME": CACHE,
            "XDG_STATE_HOME": XDG_STATE,
            "BOARD_STATE_DIR": STATE,
            "TUTORBOARD_COURSES": ATLAS_COPY,
            "TUTORBOARD_OPENCODE": FAKE,
            "TUTORBOARD_PAGES": os.path.join(WORK, "pages"),
            "TUTORBOARD_SPEECH": os.path.join(WORK, "speech"),
            "TUTORBOARD_TRASH": os.path.join(WORK, "trash"),
            "BOARD_NO_TAILNET": "1",
            "TUTORBOARD_NO_TAILSCALE": "1",
            "GIT_CONFIG_GLOBAL": GITCONFIG,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "TUTOR_FIXTURE_HOOK_LOG": HOOK_LOG,
            "TUTOR_FIXTURE_MAIN": ATLAS_COPY,
            "PYTHONDONTWRITEBYTECODE": "1",
            "PATH": SHIMS + os.pathsep + os.environ.get("PATH", ""),
        })
        return env

    def run_tutor(args, stdin_text="", timeout=240, env_extra=None):
        env = fixture_env()
        if env_extra:
            env.update(env_extra)
        return subprocess.run(
            [sys.executable, BOARD, "tutor"] + list(args),
            cwd=ATLAS_COPY, env=env, input=stdin_text,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            universal_newlines=True, timeout=timeout)

    # -----------------------------------------------------------------
    # refusals before anything is created
    # -----------------------------------------------------------------
    before_sessions = sorted(os.listdir(os.path.join(ATLAS_COPY, "sessions"))) \
        if os.path.isdir(os.path.join(ATLAS_COPY, "sessions")) else []
    p = run_tutor(["--session", "../../escape"], "/end\n")
    check("a traversal --session id is refused with exit 2 and creates nothing",
          p.returncode == 2 and "not a session id" in p.stdout
          and not os.path.exists(os.path.join(ATLAS_COPY, "sessions"))
          and git(ATLAS_COPY, "branch", "--list", "session/*") == "",
          (p.returncode, p.stdout))
    p = run_tutor(["../../escape"], "/end\n")
    check("a path-shaped subject is refused and creates no session",
          p.returncode == 1
          and not os.path.exists(os.path.join(ATLAS_COPY, "sessions"))
          and git(ATLAS_COPY, "branch", "--list", "session/*") == "",
          (p.returncode, p.stdout))
    p = run_tutor(["courses/!!!"], "/end\n")
    check("a new subject with no letter or digit is refused and creates nothing",
          p.returncode == 1
          and not os.path.exists(os.path.join(ATLAS_COPY, "sessions"))
          and git(ATLAS_COPY, "branch", "--list", "session/*") == "",
          (p.returncode, p.stdout))
    p = run_tutor(["courses/terminal-fixture"], "/end\n")
    check("a new subject whose slug collides with an existing one is refused "
          "and creates nothing",
          p.returncode == 1
          and not os.path.exists(os.path.join(ATLAS_COPY, "sessions"))
          and git(ATLAS_COPY, "branch", "--list", "session/*") == "",
          (p.returncode, p.stdout))
    check("terminal card text drops control characters before printing",
          terminal_mod._terminal_text("ok\x1b[31mred\x07\x7f")
          == "ok[31mred")
    check("terminal card text drops C1 control characters too",
          terminal_mod._terminal_text("ok\x9b31mred\x9d0;t")
          == "ok31mred0;t")

    # -----------------------------------------------------------------
    # one exercise, one answer, write-up, memo, End
    # -----------------------------------------------------------------
    OUT = os.path.join(WORK, "tutor-out.txt")
    out_fh = open(OUT, "w+", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, BOARD, "tutor", "courses/Terminal-Fixture"],
        cwd=ATLAS_COPY, env=fixture_env(), stdin=subprocess.PIPE,
        stdout=out_fh, stderr=subprocess.STDOUT, universal_newlines=True)

    def wait_for(marker, timeout=180):
        end = time.time() + timeout
        while time.time() < end:
            try:
                with open(OUT, encoding="utf-8") as fh:
                    said = fh.read()
            except OSError:
                said = ""
            if marker in said:
                return said, True
            if proc.poll() is not None:
                return said, False
            time.sleep(0.1)
        return said, False

    try:
        opening_out, seen = wait_for("Exercise 1: what is 2 + 2?")
        check("the opening turn prints its card to the terminal", seen,
              opening_out)
        check("the session header names the subject, mode and branch",
              "subject: courses/Terminal-Fixture" in opening_out
              and "mode: teach" in opening_out
              and re.search(r"branch: session/\d{8}-\d{6}(?:-\d+)?",
                            opening_out), opening_out)

        proc.stdin.write("2 + 2 = 4\n")
        proc.stdin.flush()
        graded_out, seen = wait_for("Next question: what is 3 + 3?")
        check("the answer turn grades it and prints the new card", seen
              and "Correct: 4." in graded_out, graded_out)

        store = os.path.join(ATLAS_COPY, "sessions")
        sids = [n for n in sorted(os.listdir(store))
                if re.match(r"^\d{8}-\d{6}(?:-\d+)?$", n)] \
            if os.path.isdir(store) else []
        sid = sids[0] if len(sids) == 1 else ""
        check("one stored session was created under sessions/<id>",
              len(sids) == 1 and bool(sid), sids)
        session_dir = os.path.join(store, sid) if sid else ""
        rec = read_json(os.path.join(session_dir, "session.json")) or {}
        check("session.json is bound to the subject, in teach mode, still open",
              rec.get("id") == sid
              and rec.get("subject") == "courses/Terminal-Fixture"
              and rec.get("mode") == "teach"
              and not rec.get("ended"), rec)

        wt = session_worktree(ATLAS_COPY, sid) if sid else None
        check("the session branch session/<id> and its worktree exist",
              bool(wt) and os.path.isdir(wt)
              and bool(git(ATLAS_COPY, "branch", "--list",
                           "session/" + sid)), wt)
        check("main is untouched before End: same tip, clean tree, no docs",
              git(ATLAS_COPY, "rev-parse", "HEAD") == MAIN_TIP
              and git(ATLAS_COPY, "status", "--porcelain") == ""
              and read(os.path.join(COURSE, "TUTOR.md")) == ORIGINAL_TUTOR
              and not os.path.exists(os.path.join(COURSE, "docs")),
              (git(ATLAS_COPY, "rev-parse", "HEAD"), MAIN_TIP,
               git(ATLAS_COPY, "status", "--porcelain")))

        prompts = json_lines(PROMPT_LOG)
        kinds = [p.get("kind") for p in prompts]
        check("the fake opencode saw the opening and answer turns, in order",
              kinds == ["opening", "answer"], kinds)
        check("the opening prompt carries the terminal coaching sense and "
              "the answer prompt carries the student's text",
              bool(prompts)
              and "THIS IS A TERMINAL COACHING SESSION" in prompts[0].get("prompt", "")
              and any("2 + 2 = 4" in p.get("prompt", "") for p in prompts),
              [p.get("prompt", "")[:300] for p in prompts])
        check("turns ran in the session branch worktree, in terminal surface, "
              "with the key only in env",
              bool(wt) and all(
                  os.path.realpath(p.get("cwd", "")) == os.path.realpath(wt)
                  and p.get("surface") == "terminal"
                  and p.get("turn") == "1"
                  and p.get("key_env") is True
                  and p.get("key_in_argv") is False
                  for p in prompts),
              [(p.get("cwd"), p.get("surface"), p.get("key_env"),
                p.get("key_in_argv")) for p in prompts])
        check("no key value reached the terminal output",
              "sk-test-tutor" not in graded_out, graded_out)

        turns = json_lines(os.path.join(session_dir, "turns.jsonl"))
        inbox = json_lines(os.path.join(session_dir, "inbox", "messages.jsonl"))
        check("the student answer is in turns.jsonl and in the inbox, read",
              any(t.get("text") == "2 + 2 = 4" and t.get("from") == "student"
                  for t in turns)
              and any(m.get("text") == "2 + 2 = 4" for m in inbox)
              and all(m.get("read") is True for m in inbox if
                      m.get("text") != ""),
              (turns, inbox))

        docs = glob.glob(os.path.join(wt or "", "courses", "Terminal-Fixture",
                                      "docs", "*", "writeup.tex"))
        check("the write-up was created on the session branch",
              len(docs) == 1, docs)
        if len(docs) == 1:
            wdir = os.path.dirname(docs[0])
            doc = read_json(os.path.join(wdir, "doc.json")) or {}
            rel_writeup = "courses/Terminal-Fixture/docs/%s/writeup.tex" \
                % os.path.basename(wdir)
            check("writeup.tex has the statement and agreed answer, and "
                  "doc.json lists the session",
                  "2 + 2 = 4." in read(docs[0])
                  and doc.get("source") == "writeup.tex"
                  and doc.get("sessions") == [sid], (doc, read(docs[0])[:400]))
            check("session.json's writeup points at that source",
                  rec.get("writeup") == rel_writeup,
                  (rec.get("writeup"), rel_writeup))
        else:
            rel_writeup = None
        branch_tutor = read(os.path.join(wt or "", "courses",
                                         "Terminal-Fixture", "TUTOR.md")) \
            if wt else ""
        check("board memo updated TUTOR.md in the branch worktree only",
              "Exercise 1 done: the student answered 2 + 2 = 4."
              in branch_tutor
              and read(os.path.join(COURSE, "TUTOR.md")) == ORIGINAL_TUTOR
              and "answered 2 + 2 = 4; next is 3 + 3." not in branch_tutor,
              branch_tutor)
        agent_now = read_json(os.path.join(session_dir, "agent.json")) or {}
        check("the turn left agent.json idle with no turn_pid",
              not agent_now.get("turn_pid")
              and agent_now.get("state") == "listening", agent_now)

        proc.stdin.write("/end\n")
        proc.stdin.flush()
        proc.stdin.close()
        rest = proc.stdout.read() if proc.stdout else ""
        rc = proc.wait(timeout=240)
    finally:
        out_fh.close()
    final_out = read(OUT)

    check("End exits 0 and prints its summary",
          rc == 0 and "End:" in final_out
          and ("merged and pushed" in final_out
               or "session %s ended" % sid in final_out),
          (rc, final_out[-1500:]))
    prompts2 = json_lines(PROMPT_LOG)
    check("the wrap-up turn ran at End before the merge",
          [p.get("kind") for p in prompts2]
          == ["opening", "answer", "wrapup"],
          [p.get("kind") for p in prompts2])
    check("the wrap-up prompt is the End wrap-up",
          bool(prompts2)
          and "This session is ending now" in prompts2[-1].get("prompt", ""),
          prompts2[-1].get("prompt", "")[:300] if prompts2 else "")
    hook_rows = json_lines(HOOK_LOG)
    session_commits = [r for r in hook_rows
                       if r.get("branch") == "session/" + sid]
    check("agent.json had no turn_pid when the End commit landed on the "
          "branch, before the merge",
          bool(session_commits) and all(
              not (r.get("sessions") or {}).get(sid, {}).get("turn_pid")
              for r in session_commits),
          session_commits)
    rec_after = read_json(os.path.join(session_dir, "session.json")) or {}
    check("session.json is ended and wrapped after End",
          bool(rec_after.get("ended")) and rec_after.get("wrapped") is True,
          rec_after)
    push = read_json(os.path.join(session_dir, "push.json")) or {}
    check("push.json records a successful End",
          push.get("ok") is True
          and ("merged" in str(push.get("detail"))
               or "pushed" in str(push.get("detail"))), push)
    log_text = read(os.path.join(session_dir, "agent.log"))
    check("agent.log shows the wrap-up ran and wrote TUTOR.md",
          "=== " in log_text and "wrap-up ===" in log_text
          and "TUTOR.md written" in log_text, log_text[-1200:])
    main_after = git(ATLAS_COPY, "rev-parse", "HEAD")
    check("End merged the branch into main, advanced from the fixture tip, "
          "and pushed origin/main",
          main_after != MAIN_TIP
          and git(ORIGIN, "rev-parse", "main") == main_after
          and git(ATLAS_COPY, "rev-parse", "refs/remotes/origin/main")
          == main_after,
          (main_after, MAIN_TIP, git(ORIGIN, "rev-parse", "main")))
    main_docs = glob.glob(os.path.join(COURSE, "docs", "*", "writeup.tex"))
    check("the write-up and doc.json are now on main and list the session",
          len(main_docs) == 1
          and "2 + 2 = 4." in read(main_docs[0])
          and ((read_json(os.path.join(os.path.dirname(main_docs[0]),
                                       "doc.json")) or {})
               .get("sessions") == [sid]), main_docs)
    main_tutor = read(os.path.join(COURSE, "TUTOR.md"))
    check("main's TUTOR.md has both the answer-turn memo and the wrap-up memo",
          "Exercise 1 done: the student answered 2 + 2 = 4." in main_tutor
          and "answered 2 + 2 = 4; next is 3 + 3." in main_tutor,
          main_tutor)
    check("the session branch and worktree were deleted",
          git(ATLAS_COPY, "branch", "--list", "session/" + sid) == ""
          and session_worktree(ATLAS_COPY, sid) is None
          and not os.path.exists(wt or os.path.join(BASE, "never")),
          (git(ATLAS_COPY, "branch", "--list", "session/" + sid),
           session_worktree(ATLAS_COPY, sid), wt))
    final_agent = read_json(os.path.join(session_dir, "agent.json")) or {}
    check("agent.json ends with turn_pid null/absent",
          not final_agent.get("turn_pid"), final_agent)
    check("main's tree is clean after End",
          git(ATLAS_COPY, "status", "--porcelain") == "",
          git(ATLAS_COPY, "status", "--porcelain"))
    check("no server, Tailscale, LaunchAgent, browser, Azure, Homebrew or "
          "ai-config was needed",
          not os.path.exists(SHIM_MARKER)
          and not os.path.exists(os.path.join(ATLAS_COPY, "ai-config")),
          read(SHIM_MARKER) if os.path.exists(SHIM_MARKER) else "")

    # -----------------------------------------------------------------
    # --session resume and /mode teach|do
    # -----------------------------------------------------------------
    p = run_tutor(["--session", sid], "/mode do\n/end\n")
    resumed = read_json(os.path.join(session_dir, "session.json")) or {}
    check("--session resumes an ended session and /mode do stores do mode",
          p.returncode == 0 and "mode: do (changed)" in p.stdout
          and resumed.get("mode") == "do"
          and bool(resumed.get("ended")),
          (p.returncode, p.stdout, resumed))
    p = run_tutor(["--session", sid], "/mode teach\n/end\n")
    resumed2 = read_json(os.path.join(session_dir, "session.json")) or {}
    check("--session again resumes it and /mode teach stores teach mode",
          p.returncode == 0 and "mode: teach (changed)" in p.stdout
          and resumed2.get("mode") == "teach"
          and bool(resumed2.get("ended")),
          (p.returncode, p.stdout, resumed2))
    # A resumed ended session that teaches new work must run the End wrap-up.
    prompts_before = len(json_lines(PROMPT_LOG))
    p = run_tutor(["--session", sid], "2 + 2 = 4\n/end\n")
    resumed3 = read_json(os.path.join(session_dir, "session.json")) or {}
    new_prompts = json_lines(PROMPT_LOG)[prompts_before:]
    check("a resumed session teaching new work runs the End wrap-up and "
          "updates TUTOR.md",
          p.returncode == 0
          and any(r.get("kind") == "answer" for r in new_prompts)
          and any(r.get("kind") == "wrapup" for r in new_prompts)
          and "The student answered 2 + 2 = 4; next is 3 + 3."
          in read(os.path.join(COURSE, "TUTOR.md"))
          and bool(resumed3.get("wrapped"))
          and git(ATLAS_COPY, "branch", "--list", "session/" + sid) == "",
          (p.returncode, p.stdout, new_prompts))
    check("resume and End left no session branch behind",
          git(ATLAS_COPY, "branch", "--list", "session/" + sid) == "",
          git(ATLAS_COPY, "branch", "--list", "session/*"))

    # A failed fresh opening is retried on the next run.
    controls = ("\x1b", "\x9b", "\x9d", "\x07", "\x7f")
    p = run_tutor(["courses/Terminal-Fixture"], "/end\n",
                  env_extra={"TUTORBOARD_OPENCODE": FAIL_FAKE})
    check("a failed fresh opening turn reports the failure without ending "
          "the session",
          p.returncode == 0 and "turn failed: exit 1" in p.stdout,
          (p.returncode, p.stdout))
    sids2 = [n for n in sorted(os.listdir(os.path.join(ATLAS_COPY, "sessions")))
             if re.match(r"^\d{8}-\d{6}(?:-\d+)?$", n)]
    sid2 = [n for n in sids2 if n != sid]
    sid2 = sid2[0] if len(sid2) == 1 else ""
    p2 = run_tutor(["--session", sid2], "/end\n") if sid2 else None
    check("a failed fresh opening is retried on the next run",
          p2 is not None and p2.returncode == 0
          and "Exercise 1: what is 2 + 2?" in p2.stdout,
          (sid2, p2.returncode if p2 else None,
           p2.stdout if p2 else ""))

    # A failed wrap-up's error text is sanitized too, and the branch is kept
    # for a retry instead of being merged and pushed.
    p = run_tutor(["--session", sid], "/end\n",
                  env_extra={"TUTORBOARD_OPENCODE": FAIL_FAKE})
    kept_wrap = git(ATLAS_COPY, "branch", "--list", "session/" + sid)
    rec_failed = read_json(os.path.join(session_dir, "session.json")) or {}
    check("a failed wrap-up's error text is sanitized and keeps the branch "
          "for a retry",
          p.returncode == 1
          and "wrap-up: Error: bad [31mred31m0;title (exit 1)" in p.stdout
          and "branch session/%s kept" % sid in p.stdout
          and not any(c in p.stdout for c in controls)
          and bool(kept_wrap) and not rec_failed.get("wrapped")
          and not rec_failed.get("ended"),
          (p.returncode, p.stdout, kept_wrap, rec_failed))

    # A failed End commit (sessions.end final=False) also keeps the branch
    # and never calls finish.
    orig_wrap = terminal_mod._run_wrap_up
    orig_end = terminal_mod.sessions.end
    orig_finish = terminal_mod.sessions.finish
    finish_called = []

    def _spy_finish(*a, **k):
        finish_called.append(True)
        return {}, True, "merged and pushed"

    terminal_mod._run_wrap_up = lambda base, sid_, repo: (True, None)
    terminal_mod.sessions.end = lambda *a, **k: (
        None, False, "commit \x1b[31mboom")
    terminal_mod.sessions.finish = _spy_finish
    cap_out, cap_err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(cap_out), \
                contextlib.redirect_stderr(cap_err):
            rc_end = terminal_mod._end(ATLAS_COPY, sid)
    finally:
        terminal_mod._run_wrap_up = orig_wrap
        terminal_mod.sessions.end = orig_end
        terminal_mod.sessions.finish = orig_finish
    check("a failed End commit keeps the branch and never finishes",
          rc_end == 1 and not finish_called
          and "session commit: commit [31mboom" in cap_err.getvalue()
          and "branch session/%s kept" % sid in cap_out.getvalue()
          and bool(git(ATLAS_COPY, "branch", "--list", "session/" + sid)),
          (rc_end, cap_out.getvalue(), cap_err.getvalue(), finish_called))

    # A failed End merge or push (origin unreachable) keeps the branch and
    # exits non-zero; fixing origin and retrying finishes it.
    git(ATLAS_COPY, "remote", "set-url", "origin",
        os.path.join(BASE, "missing-origin.git"))
    p = run_tutor(["--session", sid], "/end\n")
    kept_end = git(ATLAS_COPY, "branch", "--list", "session/" + sid)
    push_bad = read_json(os.path.join(session_dir, "push.json")) or {}
    check("a failed End merge or push keeps the branch and exits 1",
          p.returncode == 1 and "End failed" in p.stdout
          and "branch session/%s kept" % sid in p.stdout
          and bool(kept_end) and push_bad.get("ok") is False,
          (p.returncode, p.stdout, kept_end, push_bad))
    git(ATLAS_COPY, "remote", "set-url", "origin", ORIGIN)
    p = run_tutor(["--session", sid], "/end\n")
    check("the retried End merges, pushes and deletes the kept branch",
          p.returncode == 0 and "End:" in p.stdout
          and git(ATLAS_COPY, "branch", "--list", "session/" + sid) == ""
          and session_worktree(ATLAS_COPY, sid) is None,
          (p.returncode, p.stdout,
           git(ATLAS_COPY, "branch", "--list", "session/*")))

    # A startup failure keeps the answer owed before the inbox line is read.
    repo_owed = terminal_mod.sessions.repo(sid, ATLAS_COPY, create=True)
    orig_build = terminal_mod.service.build_ctx

    def _boom(*a, **k):
        raise RuntimeError("startup \x1b[31mred\x9b31m\x9d0;title\x07\x7f")

    terminal_mod.service.build_ctx = _boom
    captured = io.StringIO()
    try:
        with contextlib.redirect_stderr(captured):
            terminal_mod._answer_turn(ATLAS_COPY, sid, "keep this answer owed")
    finally:
        terminal_mod.service.build_ctx = orig_build
    owed = terminal_mod.daemon.owed_message(repo_owed.live) or ""
    err_text = captured.getvalue()
    check("a startup failure keeps the answer owed",
          "keep this answer owed" in owed
          and not terminal_mod.inbox.waiting(repo_owed),
          (owed, terminal_mod.inbox.waiting(repo_owed)))
    check("a failed turn's error text is sanitized before printing",
          "turn failed: startup [31mred31m0;title" in err_text
          and not any(c in err_text for c in controls),
          repr(err_text))

    # The owed answer is not dropped by the next input: the next turn's
    # message carries it ahead of the new answer.
    prompts_before = len(json_lines(PROMPT_LOG))
    p = run_tutor(["--session", sid], "follow up\n/end\n")
    new_prompts = json_lines(PROMPT_LOG)[prompts_before:]
    check("an owed answer is answered with the next input, never dropped",
          p.returncode == 0
          and any(r.get("kind") == "answer"
                  and "keep this answer owed" in r.get("prompt", "")
                  and "follow up" in r.get("prompt", "")
                  for r in new_prompts)
          and terminal_mod.daemon.owed_message(repo_owed.live) is None
          and git(ATLAS_COPY, "branch", "--list", "session/" + sid) == "",
          (p.returncode, p.stdout,
           [r.get("prompt", "")[:200] for r in new_prompts]))

    # An owed answer is not dropped by End either: End answers it before the
    # wrap-up turn.
    terminal_mod.service.build_ctx = _boom
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            terminal_mod._answer_turn(ATLAS_COPY, sid, "answer owed at End")
    finally:
        terminal_mod.service.build_ctx = orig_build
    prompts_before = len(json_lines(PROMPT_LOG))
    p = run_tutor(["--session", sid], "/end\n")
    new_prompts = json_lines(PROMPT_LOG)[prompts_before:]
    check("End answers an owed turn before the wrap-up",
          p.returncode == 0
          and any(r.get("kind") == "answer"
                  and "answer owed at End" in r.get("prompt", "")
                  for r in new_prompts)
          and any(r.get("kind") == "wrapup" for r in new_prompts)
          and terminal_mod.daemon.owed_message(repo_owed.live) is None,
          (p.returncode, p.stdout,
           [r.get("kind") for r in new_prompts]))

    # A do-mode pending placeholder is woken at once with the `[unfinished]`
    # line, and its report replaces the placeholder.
    sids_before = set(
        n for n in os.listdir(os.path.join(ATLAS_COPY, "sessions"))
        if re.match(r"^\d{8}-\d{6}(?:-\d+)?$", n)) \
        if os.path.isdir(os.path.join(ATLAS_COPY, "sessions")) else set()
    prompts_before = len(json_lines(PROMPT_LOG))
    p = run_tutor(["courses/Terminal-Fixture"], "/end\n",
                  env_extra={"TUTORBOARD_OPENCODE": UNFINISHED_FAKE})
    new_prompts = json_lines(PROMPT_LOG)[prompts_before:]
    sids_after = set(
        n for n in os.listdir(os.path.join(ATLAS_COPY, "sessions"))
        if re.match(r"^\d{8}-\d{6}(?:-\d+)?$", n))
    new_sids = sorted(sids_after - sids_before)
    sid_u = new_sids[0] if len(new_sids) == 1 else ""
    check("a pending placeholder is woken once as [unfinished] and its report "
          "replaces it",
          p.returncode == 0
          and [r.get("kind") for r in new_prompts]
          == ["opening", "unfinished", "wrapup"]
          and "Report: the work is done and verified." in p.stdout
          and bool(sid_u)
          and git(ATLAS_COPY, "branch", "--list", "session/" + sid_u) == "",
          (p.returncode, p.stdout,
           [r.get("kind") for r in new_prompts], new_sids))
finally:
    shutil.rmtree(BASE, ignore_errors=True)

print("%d FAILURES" % len(fails) if fails
      else "board tutor teaches in the terminal, writes up, memos and merges "
           "at End")
sys.exit(1 if fails else 0)
