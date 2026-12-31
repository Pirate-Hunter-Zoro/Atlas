#!/usr/bin/env python3
"""The Mac hears origin inside the board server, and the server gives way to
committed code.

What the checks are about:

  * THE SYNC THREAD (`sync.Sync`). One `git ls-remote` per pass. A pull
    only when origin's main is a commit HEAD lacks: with origin equal to HEAD
    there is none, and when it moves there is one. A HEAD ahead of origin's
    main as well is merged and pushed, unless something is staged, which is
    recorded in pull.json as `skipped: staged changes`, as is a failed
    ls-remote. The code refs are kept on the thread.
  * D16. A machinery line (`sync.wake`) wakes its open session, reopens an
    ended one, and is a home notice (`/notices.json`) where no session takes
    it. A notice starts no turn, and a non-waking line queues nothing. A
    fresh clone has no notices.
  * FRESHNESS. A server with TUTORBOARD_FRESH=1 exits 0 once committed board
    code changed and no turn runs: a commit mid-turn waits for the turn. An
    uncommitted edit triggers no exit.
  * TWO LAUNCHAGENTS (tutor-board, tutor-reachability). The plist lints,
    renders with an absolute interpreter, KeepAlive and ThrottleInterval 10;
    ship.sh kickstarts it; the old restart commands refuse and name it.
  * CODING SESSIONS. A real server on port 8779 with TUTORBOARD_SYNC=1:
    a step pushed to code/S wakes S within one tick and records session.json
    `code`; a Mac commit to a held path on main is refused; `board push` in
    S lands on code/S and the laptop's loop applies it; a deleted ref clears
    `code` and puts the held files back.

With TUTORBOARD_REHEARSE_LAUNCHD=1 it also rehearses the LaunchAgent for
real, under the label tutor-board.rehearsal on port 8779 against copies: a
committed change makes the server exit 0 and launchd start it again with the
same interpreter; then the job is booted out. The suite leaves it off.

Synthetic repositories only: a bare origin, a "Mac" clone and a "laptop"
clone.
"""
import json
import os
import plistlib
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
box = tempfile.mkdtemp(prefix="tutor-hearing-box-")
os.environ["BOARD_STATE_DIR"] = os.path.join(box, "state")
os.environ["XDG_CONFIG_HOME"] = os.path.join(box, "config")
os.environ["TUTORBOARD_TRASH"] = os.path.join(box, "trash")
os.environ["BOARD_NO_TAILNET"] = "1"
for name in ("TUTORBOARD_SESSION", "TUTORBOARD_TURN", "TUTORBOARD_PORT",
             "TUTORBOARD_SYNC", "TUTORBOARD_FRESH"):
    os.environ.pop(name, None)
from tutorboard import gitops, sessions, stamp, sync  # noqa: E402
from tutorboard.runner import service                                  # noqa: E402
from tutorboard.runner import turn as runturn                          # noqa: E402
from tutorboard.server import app                                      # noqa: E402

fails = []


def check(name, cond, detail=""):
    if cond:
        print("ok   " + name)
    else:
        fails.append(name)
        print("FAIL " + name + (("\n       " + str(detail)[:1500]) if detail else ""))


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def git(cwd, *args):
    p = subprocess.run(["git"] + list(args), cwd=cwd, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, check=False)
    return p.stdout.decode("utf-8", "replace")


def until(cond, timeout=30.0, step=0.2):
    end = time.time() + timeout
    while time.time() < end:
        got = cond()
        if got:
            return got
        time.sleep(step)
    return cond()


def lines_of(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return [json.loads(l) for l in fh if l.strip()]
    except OSError:
        return []


class FakeRunner(object):
    """Stands in for the server's runner: `sync.wake` queues through it."""

    def __init__(self, atlas):
        self.atlas = atlas
        self.woken = []

    def wake(self, sid):
        self.woken.append(sid)
        return True


base = tempfile.mkdtemp(prefix="tutor-hearing-")
try:
    origin = os.path.join(base, "origin.git")
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", origin],
                   check=True)
    mac = os.path.join(base, "mac")
    os.makedirs(mac)
    git(mac, "init", "-q", "-b", "main")
    git(mac, "config", "user.email", "t@example.com")
    git(mac, "config", "user.name", "t")
    ws = os.path.join(mac, "projects", "Proj")
    write(os.path.join(mac, ".gitignore"), "/sessions/\n")
    write(os.path.join(ws, "tutorboard.json"), json.dumps({"name": "Proj"}))
    git(mac, "add", "-A")
    git(mac, "commit", "-q", "-m", "start")
    git(mac, "remote", "add", "origin", origin)
    git(mac, "push", "-q", "-u", "origin", "main")
    laptop_top = os.path.join(base, "laptop")
    git(base, "clone", "-q", origin, laptop_top)
    git(laptop_top, "config", "user.email", "c@example.com")
    git(laptop_top, "config", "user.name", "c")
    os.environ["TUTORBOARD_COURSES"] = mac
    state = os.path.join(base, "state")
    runner = service.install(FakeRunner(mac))

    def head(where):
        return git(where, "rev-parse", "HEAD").strip()

    def origin_main():
        return git(origin, "rev-parse", "main").strip()

    def laptop_commit(rel, text, msg="the laptop moves on"):
        git(laptop_top, "pull", "-q", "--ff-only")
        write(os.path.join(laptop_top, rel), text)
        git(laptop_top, "add", "-A")
        git(laptop_top, "commit", "-q", "-m", msg)
        git(laptop_top, "push", "-q")

    def pull_state():
        try:
            with open(os.path.join(state, sync.PULL_STATE)) as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return {}

    # --- the sync thread: one ls-remote, a pull only on change ----------------
    ear = sync.Sync(mac, state_dir=state, say=lambda m: None)
    check("the ear's cadence is twenty seconds, and an ls-remote ten",
          sync.EVERY == 20 and sync.LS_TIMEOUT == 10
          and not hasattr(gitops, "hear_pass"))
    got = ear.once()
    check("with origin's main equal to HEAD there is no pull",
          got["pulled"] is False and ear.pulls == 0 and ear.main == head(mac))
    laptop_commit("notes/one.txt", "one\n")
    got = ear.once()
    check("when origin's main differs there is one pull, and HEAD is there",
          got["pulled"] is True and ear.pulls == 1
          and head(mac) == origin_main())
    check("pull.json says the pull went through",
          pull_state().get("ok") is True and pull_state().get("step") == "pull")
    got = ear.once()
    check("and the next pass pulls nothing", got["pulled"] is False
          and ear.pulls == 1)
    write(os.path.join(mac, "notes", "mac.txt"), "mine\n")
    git(mac, "add", "-A")
    git(mac, "commit", "-q", "-m", "a Mac commit not yet pushed")
    ear.once()
    check("a Mac ahead of origin is not pulled: HEAD contains origin's main",
          ear.pulls == 1)
    git(mac, "push", "-q")

    git(laptop_top, "pull", "-q", "--ff-only")
    git(laptop_top, "push", "-q", "origin", "HEAD:refs/heads/code/20261009-120000")
    ear.once()
    check("the code refs are kept on the ear",
          ear.code == {"refs/heads/code/20261009-120000": head(laptop_top)}
          and ear.pulls == 1)
    git(laptop_top, "push", "-q", "origin", ":refs/heads/code/20261009-120000")
    ear.once()
    check("and a deleted one is gone", ear.code == {})

    # A Mac both ahead and behind with something staged is not merged: the
    # skip is recorded, and the next pass with nothing staged merges and pushes.
    # The Mac's commit is the board's (`gitops.commit`), which a board push
    # may publish.
    write(os.path.join(mac, "notes", "diverge.txt"), "mac side\n")
    ok_, said_ = gitops.commit(mac, ["notes/diverge.txt"], "the Mac diverges")
    assert ok_ and said_.startswith("committed"), said_
    laptop_commit("notes/two.txt", "two\n")
    write(os.path.join(mac, "notes", "staged.txt"), "staged\n")
    git(mac, "add", "--", "notes/staged.txt")
    mine = head(mac)
    got = ear.once()
    rec = pull_state()
    check("a diverged Mac with a staged file is not merged, and pull.json says "
          "skipped: staged changes, with origin's sha",
          got["pulled"] is False and ear.pulls == 2 and rec.get("ok") is False
          and rec.get("step") == "merge"
          and rec.get("said") == "skipped: staged changes"
          and rec.get("remote") == origin_main() and head(mac) == mine, rec)
    check("and the staged file is still staged, with no merge standing",
          git(mac, "diff", "--cached", "--name-only").strip()
          == "notes/staged.txt"
          and not os.path.exists(os.path.join(mac, ".git", "MERGE_HEAD")))
    told = sync.health(mac, state_dir=state, fresh=True)
    check("and the sync health says \"not synced: skipped: staged changes\"",
          told["synced"] is False
          and "not synced: skipped: staged changes" in told["lines"]
          and told["pull"]["said"].count("not synced") == 1, told)
    git(mac, "reset", "-q", "--", "notes/staged.txt")
    got = ear.once()
    check("with nothing staged the next pass merges origin's main and pushes: "
          "one main",
          got["pulled"] is True and ear.pulls == 3
          and head(mac) == origin_main()
          and subprocess.run(["git", "-C", mac, "merge-base", "--is-ancestor",
                              mine, "HEAD"]).returncode == 0
          and os.path.isfile(os.path.join(mac, "notes", "two.txt"))
          and open(os.path.join(mac, "notes", "staged.txt")).read()
          == "staged\n", git(mac, "log", "--oneline", "-5"))
    check("and once HEAD has origin's main the record says ok again",
          pull_state().get("ok") is True and pull_state().get("step") == "merge",
          pull_state())
    check("and the health says synced again",
          sync.health(mac, state_dir=state, fresh=True)["synced"] is True)
    os.remove(os.path.join(mac, "notes", "staged.txt"))
    git(mac, "remote", "set-url", "origin", os.path.join(base, "nowhere.git"))
    got = ear.once()
    check("an ls-remote that fails pulls nothing and is recorded",
          got["pulled"] is None and pull_state().get("step") == "ls-remote"
          and pull_state().get("ok") is False and ear.pulls == 3)
    git(mac, "remote", "set-url", "origin", origin)
    ear.once()

    # --- sessions: one open, one ended -------------------------------------------
    s_open = sessions.new("open one", base=mac, now=time.time() - 60)["id"]
    sessions.bind(s_open, "projects/Proj", base=mac)
    s_ended = sessions.new("ended one", base=mac)["id"]
    sessions.bind(s_ended, "projects/Proj", base=mac)
    sessions.end(s_ended, base=mac)
    check("the fixture has an open session and an ended one",
          not sessions.get(s_open, mac)["ended"]
          and sessions.get(s_ended, mac)["ended"])

    def inbox(sid):
        return [m for m in lines_of(os.path.join(mac, "sessions", sid, "inbox",
                                                  "messages.jsonl"))
                if m.get("signal") != "bind"]

    def notices():
        return sync.notices(mac)

    # --- D16: a machinery line wakes its session, or is a notice ------------------
    line = "[code] step 1: Step 1 (abc1234) -- read `git diff abc1234~1 abc1234`"
    sync.wake(ws, s_open, line, signal="code", request="code/one")
    msgs = inbox(s_open)
    check("a line for an open session lands in its inbox, unread, under its "
          "signal, and queues a turn",
          len(msgs) == 1 and msgs[0]["signal"] == "code" and not msgs[0]["read"]
          and msgs[0]["text"] == line and msgs[0]["session"] == s_open
          and msgs[0]["request"] == "code/one"
          and runner.woken == [s_open] and notices() == [], (msgs, runner.woken))
    check("it wakes a turn under its own signal",
          runturn.turn_signal("[2026-10-03 10:00:00] " + line) == "code")
    sync.wake(ws, s_open, "[stepped] the tutor's own step", wake=False,
              signal="stepped")
    msgs = inbox(s_open)
    check("a non-waking line lands and queues nothing",
          len(msgs) == 2 and msgs[1].get("wake") is False
          and runner.woken == [s_open], (msgs, runner.woken))
    sync.wake(ws, s_ended, line, signal="code")
    msgs = inbox(s_ended)
    check("a line for an ended session reopens it, lands in its inbox and "
          "queues a turn", sessions.get(s_ended, mac)["ended"] is None
          and len(msgs) == 1 and msgs[0]["signal"] == "code"
          and runner.woken == [s_open, s_ended], (msgs, runner.woken))
    sync.wake(ws, None, "[code] a step nobody holds", signal="code",
              request="code/three")
    sync.wake(ws, "20200101-000000", "[code] a step for a gone session",
              signal="code", request="code/gone")
    got = notices()
    check("with no session, or a gone one, it is a notice", len(got) == 2
          and set(n.get("request") for n in got) == {"code/three", "code/gone"},
          got)
    check("each notice names its subject, the session it named, and an id",
          all(n["subject"] == "projects/Proj" and n.get("id") for n in got)
          and set(n["session"] for n in got) == {None, "20200101-000000"})
    check("a notice starts no turn, and no session's inbox grows",
          runner.woken == [s_open, s_ended] and len(inbox(s_open)) == 2
          and len(inbox(s_ended)) == 1)
    check("sessions/.notices.jsonl is the notices' file, and git ignores it",
          os.path.isfile(os.path.join(mac, "sessions", ".notices.jsonl"))
          and git(mac, "status", "--porcelain").strip() == "")

    httpd = app.make_server(mac, 0, start=False)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/notices.json"
                                    % httpd.server_port, timeout=30) as r:
            served = json.loads(r.read().decode())
    finally:
        httpd.shutdown()
    check("/notices.json serves them, newest first",
          served.get("ok") and sorted(n["request"] for n in served.get("notices", []))
          == ["code/gone", "code/three"]
          and served["notices"][0]["t"] >= served["notices"][-1]["t"], served)

    # --- ai-config is optional: absent is not a problem and is not cloned ------
    # A fake `git` and `gh` on PATH log every call (git delegates the rest to
    # the real one). With no configured AI_CONFIG_URL the pass must not clone
    # anything; with an ai-config checkout present it still attempts no clone.
    fakes = os.path.join(base, "fakebin")
    calls_log = os.path.join(base, "calls.log")
    write(os.path.join(fakes, "git"),
          '#!/bin/bash\necho "git $*" >> "%s"\n'
          'case "$1" in clone) exit 1 ;; esac\nexec "%s" "$@"\n'
          % (calls_log, shutil.which("git")))
    write(os.path.join(fakes, "gh"),
          '#!/bin/bash\necho "gh $*" >> "%s"\nexit 1\n' % calls_log)
    os.chmod(os.path.join(fakes, "git"), 0o755)
    os.chmod(os.path.join(fakes, "gh"), 0o755)

    def call_lines():
        try:
            with open(calls_log, encoding="utf-8") as fh:
                return [l.strip() for l in fh if l.strip()]
        except OSError:
            return []

    def clones():
        out = []
        for line in call_lines():
            words = line.split()
            if words[1:2] == ["clone"] or words[1:3] == ["repo", "clone"]:
                out.append(words)
        return out

    saved_path = os.environ["PATH"]
    saved_url = os.environ.pop("ATLAS_AI_CONFIG_URL", None)
    os.environ["PATH"] = fakes + os.pathsep + saved_path
    try:
        heard_lines = []
        ear.say = heard_lines.append
        got = ear.once()
        tried = clones()
        check("with ai-config missing and no configured URL, the pass attempts "
              "no clone, and pulls normally",
              got["pulled"] is False and tried == []
              and not os.path.exists(os.path.join(mac, "ai-config")), tried)
        check("and ai-config's absence is not reported as a problem",
              not any("ai-config" in l.lower() or "problem" in l.lower()
                      or "error" in l.lower() or "warn" in l.lower()
                      for l in heard_lines), heard_lines)
        check("and no gh call is made either",
              not any(l.startswith("gh ") for l in call_lines()), call_lines())
        os.makedirs(os.path.join(mac, "ai-config", ".git"))
        os.remove(calls_log)
        ear.once()
        check("with ai-config there, a pass records no clone attempt",
              clones() == [])
    finally:
        os.environ["PATH"] = saved_path
        if saved_url is not None:
            os.environ["ATLAS_AI_CONFIG_URL"] = saved_url
    shutil.rmtree(os.path.join(mac, "ai-config"), ignore_errors=True)

    # --- a fresh clone -----------------------------------------------------------
    fresh = os.path.join(base, "fresh")
    git(base, "clone", "-q", origin, fresh)
    check("a fresh clone has no notices and no session store",
          sync.notices(fresh) == []
          and not os.path.exists(os.path.join(fresh, "sessions")))
finally:
    service.install(None)
    os.environ.pop("TUTORBOARD_COURSES", None)
    shutil.rmtree(base, ignore_errors=True)

# ===========================================================================
# two LaunchAgents (tutor-board, tutor-reachability), and the commands they replace
# ===========================================================================
TEMPLATE = os.path.join(ROOT, "scripts", "launchd", "tutor-board.plist")
check("scripts/launchd holds tutor-board and the tutor-reachability guard, and no other",
      sorted(os.listdir(os.path.dirname(TEMPLATE)))
      == ["tutor-board.plist", "tutor-reachability.plist"]
      and not os.path.exists(os.path.join(ROOT, "scripts", "tutor-pull")))
lint = subprocess.run(["plutil", "-lint", TEMPLATE], stdout=subprocess.PIPE,
                      stderr=subprocess.STDOUT, universal_newlines=True)
check("`plutil -lint` passes on the template", lint.returncode == 0, lint.stdout)
rendered = os.path.join(box, "tutor-board.plist")
p = subprocess.run(["bash", os.path.join(ROOT, "install.sh"), "--plist"],
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
with open(rendered, "wb") as fh:
    fh.write(p.stdout)
lint = subprocess.run(["plutil", "-lint", rendered], stdout=subprocess.PIPE,
                      stderr=subprocess.STDOUT, universal_newlines=True)
check("`install.sh --plist` renders it, and `plutil -lint` passes on that too",
      p.returncode == 0 and lint.returncode == 0,
      p.stderr.decode("utf-8", "replace") + lint.stdout)
try:
    job = plistlib.loads(p.stdout)
except Exception:                                            # noqa: BLE001
    job = {}
args = job.get("ProgramArguments") or [""]
envs = job.get("EnvironmentVariables") or {}
home = os.path.expanduser("~")
check("label tutor-board, KeepAlive true, ThrottleInterval 10",
      job.get("Label") == "tutor-board" and job.get("KeepAlive") is True
      and job.get("ThrottleInterval") == 10, job)
check("an absolute interpreter that exists, running this tree's serve.py",
      os.path.isabs(args[0]) and os.access(args[0], os.X_OK)
      and args[1:] == [os.path.join(ROOT, "serve.py")], args)
check("TUTORBOARD_SYNC=1 and a PATH holding /opt/homebrew/bin",
      envs.get("TUTORBOARD_SYNC") == "1"
      and envs.get("TUTORBOARD_FRESH") == "1"
      and "/opt/homebrew/bin" in envs.get("PATH", "").split(":"), envs)
log = os.path.join(home, ".local", "state", "tutor-board", "server.log")
check("stdout and stderr go to ~/.local/state/tutor-board/server.log",
      job.get("StandardOutPath") == log and job.get("StandardErrorPath") == log)
inst = open(os.path.join(ROOT, "install.sh"), encoding="utf-8").read()
check("install.sh boots out tutor-board.tutor-watch and tutor-board.tutor-pull, "
      "and installs tutor-board and tutor-reachability",
      "tutor-board.tutor-pull tutor-board.tutor-watch" in inst
      and 'launchctl bootout "$DOMAIN/$old"' in inst
      and 'LABEL="tutor-board"' in inst and 'RLABEL="tutor-reachability"' in inst
      and "scripts/launchd/*.plist" not in inst)
ship = open(os.path.join(ROOT, "scripts", "ship.sh"), encoding="utf-8").read()
check("ship.sh restarts with launchctl kickstart -k gui/$(id -u)/tutor-board "
      "(TUTORBOARD_LABEL names a rehearsal's own)",
      'TARGET="gui/$(id -u)/${TUTORBOARD_LABEL:-tutor-board}"' in ship
      and 'launchctl kickstart -k "$TARGET"' in ship
      and "tutor restart" not in ship and "ssh" not in ship)
from tutorboard.runner import daemon  # noqa: E402
check("the old launcher, its restart, watch and pull --hear, is gone, and nothing "
      "starts a tutor daemon",
      not os.path.exists(os.path.join(ROOT, "bin", "tutor"))
      and not hasattr(daemon, "agent_start"))


# ===========================================================================
# freshness: a real server on a copy of this tree
# ===========================================================================
CTL = os.path.join(box, "ctl")
CALLS = os.path.join(box, "calls.jsonl")
FAKE = os.path.join(box, "bin", "fake-provider")
write(FAKE, r'''#!/usr/bin/env python3
import json, os, subprocess, sys, time
sid = os.path.basename(os.environ.get("TUTORBOARD_SESSION", ""))
try:
    with open(os.path.join(%(ctl)r, sid)) as fh:
        wait = float(fh.read().strip() or 0)
except (OSError, ValueError):
    wait = 0
with open(%(calls)r, "a") as fh:
    fh.write(json.dumps({"sid": sid, "t": time.time(), "kind": "start"}) + "\n")
time.sleep(wait)
p = subprocess.run(["board", "write", "lesson", "reply"], input="An answer.\n",
                   universal_newlines=True, stdout=subprocess.PIPE,
                   stderr=subprocess.STDOUT)
with open(%(calls)r, "a") as fh:
    fh.write(json.dumps({"sid": sid, "t": time.time(), "kind": "card",
                         "rc": p.returncode, "out": p.stdout}) + "\n")
''' % {"ctl": CTL, "calls": CALLS})
os.chmod(FAKE, 0o755)
write(os.path.join(os.environ["XDG_CONFIG_HOME"], "tutor-board", "config.json"),
      json.dumps({"concurrency": 2, "headless_timeout": 120,
                  "doing_timeout": 180, "handoff_timeout": 60}))
write(os.path.join(os.environ["XDG_CONFIG_HOME"], "tutor-board", "keys.env"),
      "DEEPSEEK_API_KEY=sk-test\n")
os.chmod(os.path.join(os.environ["XDG_CONFIG_HOME"], "tutor-board", "keys.env"), 0o600)
os.environ["TUTORBOARD_OPENCODE"] = FAKE


def calls(sid, kind):
    return [r for r in lines_of(CALLS) if r["sid"] == sid and r["kind"] == kind]


def copy_tool(top):
    """This tree's board/, as it is on disk, committed in a repository of
    its own at `top`. Its board directory."""
    listed = subprocess.run(
        ["git", "-C", ROOT, "ls-files", "-z", "--cached", "--others",
         "--exclude-standard", "--", "."], stdout=subprocess.PIPE,
        check=True).stdout.decode("utf-8").split("\0")
    board = os.path.join(top, "board")
    for rel in listed:
        if not rel or rel.startswith("test/"):
            continue
        src = os.path.join(ROOT, rel)
        if not os.path.isfile(src) or os.path.islink(src):
            continue
        dst = os.path.join(board, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
    git(top, "init", "-q", "-b", "main")
    write(os.path.join(top, ".gitignore"), "__pycache__/\n*.pyc\n")
    git(top, "add", "-A")
    git(top, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q",
        "-m", "the board")
    return board


def a_fixture_atlas(where):
    write(os.path.join(where, "courses", "Demo", "tutorboard.json"),
          json.dumps({"name": "Demo"}))
    write(os.path.join(where, ".gitignore"), "/sessions/\n")
    git(where, "init", "-q", "-b", "main")
    git(where, "add", "-A")
    git(where, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q",
        "-m", "fixture")
    return where


def commit_tool(top, msg):
    git(top, "add", "-A")
    git(top, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q",
        "-m", msg)


tooltop = os.path.join(box, "tool")
tool = copy_tool(tooltop)
fixture = a_fixture_atlas(os.path.join(box, "atlas"))
EDITED = os.path.join(tool, "tutorboard", "memo.py")
server = None
try:
    env = dict(os.environ, TUTORBOARD_FRESH="1")
    env.pop("TUTORBOARD_COURSES", None)
    server = subprocess.Popen(
        [sys.executable, os.path.join(tool, "serve.py"), "--port", "0",
         "--atlas", fixture], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        universal_newlines=True, start_new_session=True, env=env)
    said = []
    port = None
    for line in server.stderr:
        said.append(line)
        if "listening on http://" in line:
            port = int(line.split("http://", 1)[1].split("/")[0].split(":")[1])
            break
    threading.Thread(target=lambda: [said.append(l) for l in server.stderr],
                     daemon=True).start()
    stamp.forget()
    first = stamp.tree(tool)
    check("the server logs the code stamp it loaded at boot",
          port and ("code %s;" % first) in "".join(said)
          and "threads: fresh" in "".join(said), "".join(said))

    with open(EDITED, "a", encoding="utf-8") as fh:
        fh.write("\n# an edit in progress\n")
    time.sleep(2 * app.FRESH_EVERY + 1)
    check("an uncommitted edit under board/ triggers no exit",
          server.poll() is None, "".join(said))

    sid = sessions.new("fresh", base=fixture)["id"]
    sessions.bind(sid, "courses/Demo", base=fixture)
    write(os.path.join(CTL, sid), "8")
    req = urllib.request.Request(
        "http://127.0.0.1:%d/s/%s/say" % (port, sid),
        data=json.dumps({"text": "a long one"}).encode(), method="POST",
        headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=30).read()
    check("a turn starts", until(lambda: calls(sid, "start"), 30))
    commit_tool(tooltop, "tutorboard: a committed change, mid-turn")
    time.sleep(app.FRESH_EVERY + 2)
    check("committing board code mid-turn: the server keeps running while "
          "the turn does", server.poll() is None and not calls(sid, "card"))
    code = None
    try:
        code = server.wait(60)
    except subprocess.TimeoutExpired:
        pass
    done = calls(sid, "card")
    check("the turn finishes, with its card, then the server exits 0",
          code == 0 and done and done[0]["rc"] == 0, (code, done, "".join(said)[-1500:]))
    check("saying why, after the turn ended",
          any("committed board code moved" in l for l in said)
          and len([n for n in os.listdir(os.path.join(fixture, "sessions", sid,
                                                      "cards"))
                   if n[:4].isdigit()]) == 1, "".join(said)[-1500:])
finally:
    if server is not None and server.poll() is None:
        os.killpg(server.pid, signal.SIGTERM)
        try:
            server.wait(20)
        except subprocess.TimeoutExpired:
            os.killpg(server.pid, signal.SIGKILL)


# ===========================================================================
# coding sessions: a real server with TUTORBOARD_SYNC=1 hears code/<id>
# ===========================================================================
import socket  # noqa: E402
from tutorboard import code as coding  # noqa: E402

class Clock(object):
    """The laptop loop's clock, an hour ahead of every mtime."""

    def __init__(self):
        self.t = time.time() + 3600

    def __call__(self):
        return self.t


def free_port(want):
    """`want` when nothing listens there, else an ephemeral port."""
    probe = socket.socket()
    probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        probe.bind(("127.0.0.1", want))
        return want
    except OSError:
        return 0
    finally:
        probe.close()


cbox = tempfile.mkdtemp(prefix="tutor-coding-")
cserver = None
try:
    corigin = os.path.join(cbox, "origin.git")
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", corigin],
                   check=True)
    cmac = os.path.join(cbox, "mac")
    os.makedirs(cmac)
    git(cmac, "init", "-q", "-b", "main")
    git(cmac, "config", "user.email", "t@example.com")
    git(cmac, "config", "user.name", "t")
    write(os.path.join(cmac, ".gitignore"),
          "/sessions/\nai-config/\n")
    csubj = os.path.join(cmac, "projects", "Code")
    write(os.path.join(csubj, "tutorboard.json"),
          json.dumps({"name": "Code"}))
    write(os.path.join(csubj, "src", "a.py"), "x = 1\n")
    write(os.path.join(csubj, "notes.md"), "notes\n")
    git(cmac, "add", "-A")
    git(cmac, "commit", "-q", "-m", "start")
    git(cmac, "remote", "add", "origin", corigin)
    git(cmac, "push", "-q", "-u", "origin", "main")
    ccl = os.path.join(cbox, "laptop")
    git(cbox, "clone", "-q", corigin, ccl)
    git(ccl, "config", "user.email", "c@example.com")
    git(ccl, "config", "user.name", "c")
    held = ["projects/Code/src"]
    A = os.path.join("projects", "Code", "src", "a.py")
    S = sessions.new("coding", base=cmac)["id"]
    sessions.bind(S, "projects/Code", base=cmac)

    def cinbox():
        return lines_of(os.path.join(cmac, "sessions", S, "inbox",
                                     "messages.jsonl"))

    def ccode():
        return (sessions.get(S, cmac) or {}).get("code")

    def tip_of(ref="refs/heads/code/%s" % S):
        return git(corigin, "for-each-ref", "--format=%(objectname)", ref).strip()

    port = free_port(8779)
    env = dict(os.environ, TUTORBOARD_SYNC="1",
               BOARD_STATE_DIR=os.path.join(cbox, "macstate"))
    env.pop("TUTORBOARD_COURSES", None)
    env.pop("TUTORBOARD_FRESH", None)
    cserver = subprocess.Popen(
        [sys.executable, os.path.join(ROOT, "serve.py"), "--port", str(port),
         "--atlas", cmac], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        universal_newlines=True, start_new_session=True, env=env)
    clog = []
    cport = None
    for line in cserver.stderr:
        clog.append(line)
        if "listening on http://" in line:
            cport = int(line.split("http://", 1)[1].split("/")[0].split(":")[1])
            break
    threading.Thread(target=lambda: [clog.append(l) for l in cserver.stderr],
                     daemon=True).start()
    check("a server on port %d runs the sync thread" % (cport or 0),
          cport and (port == 0 or cport == 8779)
          and "threads: sync" in "".join(clog), "".join(clog))

    # The laptop: `board code S projects/Code/src`, an edit, one step.
    os.environ["BOARD_STATE_DIR"] = os.path.join(cbox, "laptopstate")
    reg, probs = coding.start(ccl, S, held)
    write(os.path.join(ccl, A), "x = 2  # the laptop's edit\n")
    loop = coding.Loop(ccl, reg, say=lambda m: None, clock=Clock())
    pushed = loop.tick(fetch=False)
    step1 = tip_of()
    t_push = time.time()
    check("the laptop pushes step 1 to code/S", not probs and pushed and step1,
          probs)
    got = until(lambda: [m for m in cinbox() if m.get("signal") == "code"],
                sync.EVERY + 15, 0.5)
    waited = time.time() - t_push
    print("     (heard in %.1f s; a tick is %d s)" % (waited, sync.EVERY))
    check("a pushed code/S step wakes S within one tick: one [code] step line",
          len(got) == 1 and got[0]["text"].startswith("[code] step 1: Step 1")
          and got[0].get("wake") is not False
          and waited <= sync.EVERY + 5, (got, waited))
    check("the line names the diff the tutor reads itself",
          got and ("git diff " in got[0]["text"])
          and step1[:12] in got[0]["text"])
    rec = ccode() or {}
    check("session.json records code = {ref, sha, paths, step}",
          rec.get("ref") == "refs/heads/code/%s" % S and rec.get("sha") == step1
          and rec.get("paths") == held and rec.get("step") == 1, rec)
    check("and a turn is queued for it",
          until(lambda: calls(S, "start"), 60), "".join(clog)[-1500:])
    check("the Mac's held file now holds the step",
          open(os.path.join(cmac, A)).read() == "x = 2  # the laptop's edit\n")
    from tutorboard.runner import turn as tturn  # noqa: E402
    check("the [code] signal gets the prompt that reads the diff",
          runturn.turn_signal("[2026-10-09 10:00:00] " + got[0]["text"]) == "code"
          and tturn.turn_prompt("code")
          .startswith("You are running headless") and "git diff" in
          tturn.turn_prompt("code"))

    # The Mac may not commit a held path to main.
    ok_, said_ = gitops.commit(cmac, [A], "the Mac edits a held file")
    check("a Mac commit to a held path on main is refused, naming the session",
          ok_ is False and "held by coding session %s" % S in said_
          and "a.py" in said_, said_)
    ok_, said_ = gitops.commit(cmac, ["projects/Code"], "the whole subject")
    check("and so is a commit of the whole subject while a held file changed",
          ok_ is False and "held by coding session" in said_, said_)
    write(os.path.join(csubj, "notes.md"), "notes, more\n")
    ok_, said_ = gitops.commit(cmac, ["projects/Code/notes.md"], "notes")
    check("a path it does not hold commits as ever", ok_ is True
          and "committed" in said_, said_)
    git(cmac, "push", "-q")

    # `board push` in S goes to code/S.
    write(os.path.join(cmac, A), "x = 3  # the Mac's vibe edit\n")
    main_before = tip_of("refs/heads/main")
    inbox_before = len(cinbox())
    p = subprocess.run(
        [sys.executable, os.path.join(ROOT, "bin", "board"), "push",
         "use three"], cwd=cmac, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, universal_newlines=True, timeout=120,
        env=dict(os.environ, TUTORBOARD_SESSION=os.path.join(cmac, "sessions", S),
                 BOARD_STATE_DIR=os.path.join(cbox, "macstate")))
    vibe = tip_of()
    check("`board push` in S lands on code/S, on top of the step",
          p.returncode == 0 and vibe and vibe != step1
          and git(corigin, "rev-parse", vibe + "^").strip() == step1
          and git(corigin, "show", "%s:%s" % (vibe, A.replace(os.sep, "/")))
          == "x = 3  # the Mac's vibe edit\n", p.stdout)
    check("and not on main", tip_of("refs/heads/main") == main_before)
    check("session.json follows it", (ccode() or {}).get("sha") == vibe
          and (ccode() or {}).get("seen") == vibe)
    time.sleep(sync.EVERY + 3)
    check("the session's own push wakes nothing", len(cinbox()) == inbox_before,
          cinbox()[inbox_before:])
    loop.tick(fetch=True)
    check("and the laptop's loop applies it to its working tree",
          open(os.path.join(ccl, A)).read() == "x = 3  # the Mac's vibe edit\n")

    # `board code S --end` on the laptop: one commit on main, and no ref.
    ended = coding.end(ccl, S, title="use three", say=lambda m: None, wait=5)
    check("the laptop ends it: one main commit, and the ref deleted",
          ended == 0 and not tip_of() and tip_of("refs/heads/main") != main_before)
    cleared = until(lambda: ccode() is None and sessions.get(S, cmac) is not None,
                    sync.EVERY + 15, 0.5)
    check("deleting the ref clears code", cleared, ccode())
    unheld = [m for m in cinbox() if m.get("signal") == "unheld"]
    check("with a non-waking [unheld] line",
          len(unheld) == 1 and unheld[0].get("wake") is False
          and unheld[0]["text"].startswith("[unheld]"), unheld)
    check("which names no machine: a laptop's session is released the same way",
          unheld and "laptop" not in unheld[0]["text"]
          and "ended or was abandoned" in unheld[0]["text"], unheld)
    check("the Mac's held file goes back as HEAD had it, so main's --end "
          "commit pulls cleanly in the same pass",
          until(lambda: git(cmac, "rev-parse", "HEAD").strip()
                == tip_of("refs/heads/main"), 30)
          and open(os.path.join(cmac, A)).read() == "x = 3  # the Mac's vibe edit\n"
          and git(cmac, "status", "--porcelain", "--", "projects").strip() == "",
          git(cmac, "status", "--porcelain") + "".join(clog)[-800:])
    ok_, said_ = gitops.commit(cmac, [A], "nothing held now")
    check("and a commit there is no longer refused", ok_ is True, said_)
finally:
    os.environ["BOARD_STATE_DIR"] = os.path.join(box, "state")
    if cserver is not None and cserver.poll() is None:
        os.killpg(cserver.pid, signal.SIGTERM)
        try:
            cserver.wait(20)
        except subprocess.TimeoutExpired:
            os.killpg(cserver.pid, signal.SIGKILL)
    shutil.rmtree(cbox, ignore_errors=True)


# ===========================================================================
# the rehearsal: a real LaunchAgent, under a test label (opt-in)
# ===========================================================================
LABEL = "tutor-board.rehearsal"
if os.environ.get("TUTORBOARD_REHEARSE_LAUNCHD") != "1" \
        or not shutil.which("launchctl"):
    print("ok   (skipped: the launchd rehearsal runs only with "
          "TUTORBOARD_REHEARSE_LAUNCHD=1)")
else:
    domain = "gui/%d" % os.getuid()
    rlog = os.path.join(box, "rehearsal.log")
    plist = os.path.join(box, LABEL + ".plist")
    p = subprocess.run(["bash", os.path.join(tool, "install.sh"), "--plist",
                        "--port", "8779", "--atlas", fixture],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       env=dict(os.environ, TUTORBOARD_LABEL=LABEL,
                                TUTORBOARD_LOG=rlog))
    job = plistlib.loads(p.stdout)
    job["EnvironmentVariables"].update({
        "XDG_CONFIG_HOME": os.environ["XDG_CONFIG_HOME"],
        "BOARD_STATE_DIR": os.environ["BOARD_STATE_DIR"],
        "TUTORBOARD_TRASH": os.environ["TUTORBOARD_TRASH"],
        "BOARD_NO_TAILNET": "1"})
    with open(plist, "wb") as fh:
        plistlib.dump(job, fh)

    def booted(pid_after=None):
        """The pid of the newest `listening` line, once it is not
        `pid_after`."""
        try:
            text = open(rlog, encoding="utf-8").read()
        except OSError:
            return None
        pids = [int(l.split("; pid ", 1)[1].split(";")[0]) for l in
                text.splitlines() if "listening on http://" in l and "; pid " in l]
        if pids and pids[-1] != pid_after:
            return pids[-1]
        return None

    def command(pid):
        return subprocess.run(["ps", "-o", "command=", "-p", str(pid)],
                              stdout=subprocess.PIPE,
                              universal_newlines=True).stdout.strip()

    try:
        import socket
        probe = socket.socket()
        # A listener, not a connection still in TIME_WAIT, is what is busy.
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", 8779))
            free = True
        except OSError:
            free = False
        finally:
            probe.close()
        check("port 8779 is free for the rehearsal", free)
        boot = subprocess.run(["launchctl", "bootstrap", domain, plist],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              universal_newlines=True)
        p1 = until(booted, 60)
        cmd1 = command(p1) if p1 else ""
        check("the rehearsal job boots on port 8779", boot.returncode == 0 and p1
              and ":8779/" in open(rlog).read(), boot.stdout)
        with urllib.request.urlopen("http://127.0.0.1:8779/health", timeout=30) as r:
            check("and answers", json.loads(r.read().decode()).get("ok") is True)
        with open(EDITED, "a", encoding="utf-8") as fh:
            fh.write("\n# a second change, shipped\n")
        commit_tool(tooltop, "tutorboard: a second committed change")
        p2 = until(lambda: booted(p1), 90, 1.0)
        cmd2 = command(p2) if p2 else ""
        printed = subprocess.run(["launchctl", "print", "%s/%s" % (domain, LABEL)],
                                 stdout=subprocess.PIPE,
                                 universal_newlines=True).stdout
        print("     (pid %s -> %s; %s)" % (p1, p2, cmd2))
        check("after a clean exit launchd starts it again, as a new process",
              p2 and p2 != p1 and "last exit code = 0" in printed
              and "committed board code moved" in open(rlog).read(),
              open(rlog).read()[-2000:] + printed[-1500:])
        check("with the same interpreter", cmd1 and cmd1 == cmd2, (cmd1, cmd2))
    finally:
        subprocess.run(["launchctl", "bootout", "%s/%s" % (domain, LABEL)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        gone = until(lambda: subprocess.run(
            ["launchctl", "print", "%s/%s" % (domain, LABEL)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode != 0,
            20, 0.5)
        check("then it is booted out", gone)

shutil.rmtree(box, ignore_errors=True)
print()
if fails:
    print("%d check(s) failed" % len(fails))
    sys.exit(1)
print("the server hears origin, a line wakes its session or is a notice, "
      "and committed code restarts the board LaunchAgent")
