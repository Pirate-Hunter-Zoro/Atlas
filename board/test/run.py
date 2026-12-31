#!/usr/bin/env python3
"""Run every suite in board/test/.

    python3 board/test/run.py              every suite, four at a time
    python3 board/test/run.py -j 1         one at a time
    python3 board/test/run.py --guards     the public-repository guards only
    python3 board/test/run.py core         the portable core suites (Windows too)
    python3 board/test/run.py sync code    only the suites named

A suite is any `*.py` or `*.js` file in this directory except those in
HELPERS. Discovery, not a list: a suite added here runs without anyone
registering it. The full set also discovers subjects' tests/board/*.py entry points and runs
`tools/sync-macros.py --check` and ai-config's `scripts/test.sh`, which
also runs with --guards. Where ai-config is absent the run says it is not
present, optional. On Windows the default run is the portable core suites and
the Mac/POSIX-only suites are excluded.

Each suite runs with board/ as its working directory and this process's
environment less git's repository-local variables (GIT_DIR and the rest), plus
a page cache, a speech cache and an upkeep state of its own (TUTORBOARD_PAGES,
TUTORBOARD_SPEECH, UPKEEP_STATE_DIR). Suites in SERIAL never run beside each other.

Stdlib only.
"""

import argparse
import glob
import os
import shutil
import subprocess
import tempfile
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BOARD = os.path.dirname(HERE)
ROOT = os.path.dirname(BOARD)
AI_CONFIG_TESTS = os.path.join(ROOT, "ai-config", "scripts", "test.sh")

# Files in this directory that are not suites. A helper other than this file
# is a shared case some suite requires; the run names the suites it runs in,
# and fails when none does.
HELPERS = ["run.py", "inkzoom.js", "sessionpage.js"]

# Suites that must not run beside one another: each binds a fixed port or
# writes shared state under ~/.config. Found by comparing a -j 1 run with a
# -j 4 run. Empty: every suite binds port 0 and keeps its config in a temp
# dir, and a -j 4 run fails nothing a -j 1 run passes.
SERIAL = []

# The guards: what keeps keys, recordings and other people's work out of git.
GUARDS = ["tracked.py", "precommit.py", "code.py"]

# Started first, because they are the longest; the rest follow by name.
FIRST = ["link.js", "plane.js", "seam.js", "hearing.py"]

# The portable core: Python suites that run on Windows, Linux and macOS.
# `run.py core` runs exactly these, and on Windows the default run is these.
CORE = ["commands.py", "doctor.py", "friendhosts.py", "health.py",
        "independence.py", "keys.py", "node.py", "resolver.py",
        "serving.py", "sync.py"]


class Suite(object):
    def __init__(self, name, argv, cwd, kind):
        self.name = name
        self.argv = argv
        self.cwd = cwd
        self.kind = kind  # "py", "js", "subject", "macros" or "aiconfig"


def find_exe(name):
    """Absolute path of `name` on PATH, trying Windows script extensions."""
    cands = ((name + ".cmd", name + ".exe", name)
             if sys.platform == "win32" else (name,))
    for cand in cands:
        found = shutil.which(cand)
        if found:
            return found
    return None


def node_exe():
    return find_exe("node")


def npm_exe():
    return find_exe("npm")


def tool_argv(argv):
    """argv, with a .cmd/.bat first word run through cmd.exe on Windows."""
    argv = list(argv)
    if sys.platform == "win32" and argv \
            and str(argv[0]).lower().endswith((".cmd", ".bat")):
        return [os.environ.get("ComSpec") or "cmd.exe", "/c"] + argv
    return argv


def discover():
    suites = []
    for fn in sorted(os.listdir(HERE)):
        stem, ext = os.path.splitext(fn)
        if fn in HELPERS or ext not in (".py", ".js"):
            continue
        path = os.path.join(HERE, fn)
        if ext == ".py":
            suites.append(Suite(fn, [sys.executable, path], BOARD, "py"))
        else:
            suites.append(Suite(fn, [node_exe() or "node", path], BOARD, "js"))
    return suites


def helper_users(suites):
    """{helper: [suites that load it]} for every helper but this file."""
    users = {}
    for helper in HELPERS:
        if helper == os.path.basename(__file__):
            continue
        stem = os.path.splitext(helper)[0]
        marks = ("'./%s'" % stem, '"./%s"' % stem, "./%s.js" % stem,
                 "import %s" % stem, "from %s import" % stem)
        users[helper] = []
        for s in suites:
            with open(s.argv[-1], encoding="utf-8", errors="replace") as fh:
                text = fh.read()
            if any(m in text for m in marks):
                users[helper].append(s.name)
    return users


def ai_config():
    """ai-config's own tests, as a list of zero or one suite."""
    if not os.path.isfile(AI_CONFIG_TESTS) or not shutil.which("bash"):
        return []
    return [Suite("ai-config", ["bash", AI_CONFIG_TESTS],
                  os.path.dirname(os.path.dirname(AI_CONFIG_TESTS)), "aiconfig")]


def skipped_ai_config():
    print("ai-config: not present (optional; its own tests are not run)")


def subject_suites(root):
    """Discover each subject's self-contained tests/board/*.py entry points."""
    out = []
    for parent in ("courses", "projects", "media"):
        pattern = os.path.join(root, parent, "*", "tests", "board", "*.py")
        for path in sorted(glob.glob(pattern)):
            subject = os.path.dirname(os.path.dirname(os.path.dirname(path)))
            if os.path.basename(subject).startswith(".") or os.path.basename(path).startswith("_"):
                continue
            name = os.path.relpath(path, root).replace(os.sep, "/")
            out.append(Suite(name, [sys.executable, path], subject, "subject"))
    return out


def extras():
    out = [Suite("macros/tex",
                 [sys.executable, os.path.join(BOARD, "tools", "sync-macros.py"),
                  "--check"], BOARD, "macros")]
    out.extend(ai_config())
    out.extend(subject_suites(ROOT))
    return out


# jsdom 31 changed focus(), which keyguard.js and chain.js exercise. Keep the
# version the suite passes with, and replace a newer one a previous run left.
JSDOM = "26.1.0"


def ensure_jsdom():
    """jsdom is development-only. Fetch the pinned version on first run, or
    when an older run installed another; carry on without it."""
    node = node_exe()
    if not node:
        print("node is not installed; the test suite needs it (the board itself does not)")
        sys.exit(1)
    have = subprocess.run(
        tool_argv([node, "-e",
                   "try{process.exit(require('jsdom/package.json').version==='%s'?0:1)}"
                   "catch(e){process.exit(1)}" % JSDOM]),
        cwd=BOARD, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if os.path.isdir(os.path.join(BOARD, "node_modules")) and have.returncode == 0:
        return
    npm = npm_exe()
    if not npm:
        print("no npm; the real-DOM suites will skip\n")
        return
    print("installing jsdom %s (development only, not needed to run the board)..."
          % JSDOM)
    proc = subprocess.run(tool_argv([npm, "install", "--no-save", "--silent",
                                     "jsdom@" + JSDOM]),
                          cwd=BOARD, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL)
    print("  installed\n" if proc.returncode == 0
          else "  could not install -- the real-DOM suites will skip\n")


def failure_lines(out):
    """The FAIL/ERROR lines and their indented detail; else the tail."""
    lines = out.rstrip("\n").split("\n")
    picked = []
    keep = False
    for line in lines:
        if line.startswith(("FAIL", "ERROR")):
            picked.append(line)
            keep = True
        elif keep and line.startswith((" ", "\t")) and len(picked) < 60:
            picked.append(line)
        else:
            keep = False
    return picked or lines[-15:]


def run_one(suite):
    """Run one suite. Returns (status, seconds, summary, detail lines)."""
    start = time.time()
    # A page cache of its own: the real one is shared and pruned, and a suite
    # pruning another's page set mid-read is a failure neither caused.
    pages = tempfile.mkdtemp(prefix="suite-pages-")
    speech = tempfile.mkdtemp(prefix="suite-speech-")
    # And an empty upkeep state: the machine's real problems are not a suite's.
    upkeep = tempfile.mkdtemp(prefix="suite-upkeep-")
    # And a state dir of its own: a suite's session worktrees and state never
    # land in the live board's state directory.
    state = tempfile.mkdtemp(prefix="suite-state-")
    # The portable core suites (and every suite on Windows) get a home and a
    # git configuration of their own, so no test can touch the real config.
    home = tempfile.mkdtemp(prefix="suite-home-")
    tmp = tempfile.mkdtemp(prefix="suite-tmp-")
    env = dict(os.environ, TUTORBOARD_PAGES=pages, TUTORBOARD_SPEECH=speech,
               UPKEEP_STATE_DIR=upkeep, BOARD_STATE_DIR=state)
    isolated = (suite.name in CORE or os.path.basename(suite.name) in CORE
                or sys.platform == "win32")
    if isolated:
        gitconfig = os.path.join(home, ".gitconfig")
        with open(gitconfig, "w", encoding="utf-8") as fh:
            fh.write("[core]\n\tautocrlf = false\n"
                     "[safe]\n\tdirectory = *\n"
                     "[user]\n\tname = Atlas Test\n"
                     "\temail = atlas-test@example.invalid\n")
        env.update(HOME=home, USERPROFILE=home, TEMP=tmp, TMP=tmp, TMPDIR=tmp,
                   XDG_CONFIG_HOME=os.path.join(home, ".config"),
                   XDG_CACHE_HOME=os.path.join(home, ".cache"),
                   XDG_STATE_HOME=os.path.join(home, ".local", "state"),
                   GIT_CONFIG_GLOBAL=gitconfig, GIT_CONFIG_NOSYSTEM="1")
        for name in ("DEEPSEEK_API_KEY", "ATLAS_AI_CONFIG_URL",
                     "TUTORBOARD_SESSION", "TUTORBOARD_TURN",
                     "TUTORBOARD_COURSES", "GIT_ASKPASS", "GIT_DIR",
                     "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
                     "GIT_OBJECT_DIRECTORY"):
            env.pop(name, None)
    try:
        proc = subprocess.run(tool_argv(suite.argv), cwd=suite.cwd,
                              stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              universal_newlines=True, errors="replace",
                              env=env)
    finally:
        for d in (pages, speech, upkeep, state, home, tmp):
            shutil.rmtree(d, ignore_errors=True)
    secs = time.time() - start
    out = proc.stdout or ""
    lines = [l for l in out.split("\n") if l.strip()]
    last = lines[-1] if lines else ""

    if suite.kind == "js" and any(l.startswith("skip") for l in lines):
        first = next(l for l in lines if l.startswith("skip"))
        return "skip", secs, "skipped (%s)" % first[4:].strip(), []
    if suite.kind == "aiconfig":
        if proc.returncode == 0:
            return "pass", secs, last, []
        return "fail", secs, "FAILED (exit %d)" % proc.returncode, lines[-15:]
    if suite.kind == "macros":
        if proc.returncode == 0:
            return "pass", secs, "TeX and KaTeX know the same commands", []
        return "fail", secs, "FAILED -- run: python3 board/tools/sync-macros.py", lines[-15:]
    if proc.returncode != 0:
        return "fail", secs, "FAILED (exit %d)" % proc.returncode, failure_lines(out)
    return "pass", secs, last, []


def run_all(suites, workers):
    """Run suites `workers` at a time; never two SERIAL suites at once."""
    pending = list(suites)
    results = {}
    cond = threading.Condition()
    state = {"serial": False}
    width = max(len(s.name) for s in suites) + 1

    def take():
        with cond:
            while True:
                if not pending:
                    return None
                for i, s in enumerate(pending):
                    if s.name in SERIAL and state["serial"]:
                        continue
                    pending.pop(i)
                    if s.name in SERIAL:
                        state["serial"] = True
                    return s
                cond.wait()

    def worker():
        while True:
            s = take()
            if s is None:
                return
            try:
                res = run_one(s)
            except OSError as e:
                res = ("fail", 0.0, "FAILED (could not start: %s)" % e, [])
            with cond:
                if s.name in SERIAL:
                    state["serial"] = False
                results[s.name] = res
                status, secs, summary, detail = res
                print("%-*s %6.1fs  %s" % (width, s.name, secs, summary))
                for line in detail:
                    print(" " * (width + 10) + line)
                sys.stdout.flush()
                cond.notify_all()

    threads = [threading.Thread(target=worker) for _ in range(max(1, workers))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def order(suites):
    rank = {n: i for i, n in enumerate(FIRST)}
    return sorted(suites, key=lambda s: (rank.get(s.name, len(rank)),
                                         s.name not in SERIAL, s.name))


def scrub_git_env():
    """Drop the repository-local GIT_* variables a hook or `rebase --exec`
    sets. A suite's git in a temp sandbox would otherwise act on this
    repository, and push to its origin."""
    names = subprocess.run(["git", "rev-parse", "--local-env-vars"],
                           capture_output=True, text=True).stdout.split()
    for name in names or ["GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
                          "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY"]:
        os.environ.pop(name, None)


def main(argv):
    scrub_git_env()
    # keys.py reads this before any file, and no suite means the owner's key.
    os.environ.pop("DEEPSEEK_API_KEY", None)
    ap = argparse.ArgumentParser(description="Run board/test's suites.")
    ap.add_argument("-j", type=int, default=4, metavar="N",
                    help="suites run at once (default 4)")
    ap.add_argument("--guards", action="store_true",
                    help="only " + ", ".join(GUARDS))
    ap.add_argument("names", nargs="*", help="run only these suites")
    args = ap.parse_args(argv)

    found = discover()
    everything = found + extras()
    unused = []
    if args.guards:
        chosen = [s for s in found if s.name in GUARDS] + ai_config()
        if not ai_config():
            skipped_ai_config()
    elif args.names:
        missing = []
        chosen = []
        for n in args.names:
            if n.lower() in ("core", "core.py"):
                for c in CORE:
                    hit = [s for s in everything
                           if s.name == c or os.path.basename(s.name) == c]
                    if hit:
                        chosen.extend(s for s in hit if s not in chosen)
                    else:
                        missing.append(c)
                continue
            base = os.path.basename(n)
            hit = [s for s in everything
                   if s.name in (n, base) or os.path.splitext(os.path.basename(s.name))[0] == base]
            if hit:
                chosen.extend(s for s in hit if s not in chosen)
            else:
                missing.append(n)
        if missing:
            print("no such suite: " + ", ".join(missing))
            return 2
        if args.names == ["core"]:
            # Keep the output short and neutral; suites outside core are host-only.
            chosen = [s for s in chosen if s.name in CORE]
    elif sys.platform == "win32":
        chosen = [s for s in everything if s.kind == "py" and s.name in CORE]
        print("windows: running the portable core suites; Mac/POSIX-only suites are excluded")
        if not os.path.isfile(AI_CONFIG_TESTS):
            print("ai-config: not present (optional)")
    else:
        chosen = everything
        if not ai_config():
            skipped_ai_config()
        width = max(len(s.name) for s in chosen) + 1
        for helper, users in sorted(helper_users(found).items()):
            if users:
                print("%-*s %7s  helper, runs inside %s"
                      % (width, helper, "", ", ".join(users)))
            else:
                unused.append(helper)
                print("%-*s %7s  FAILED: a helper no suite loads never runs"
                      % (width, helper, ""))

    if any(s.kind == "js" for s in chosen):
        ensure_jsdom()

    start = time.time()
    results = run_all(order(chosen), args.j)
    total = time.time() - start

    fails = sorted(n for n, r in results.items() if r[0] == "fail") + unused
    skips = sum(1 for r in results.values() if r[0] == "skip")
    print()
    if fails:
        print("failed: " + ", ".join(fails))
    passed = len(results) - skips
    verdict = ("%d suite(s) failed" % len(fails) if fails
               else "all %d suite%s passed" % (passed, "" if passed == 1 else "s"))
    if skips:
        verdict += " (%d skipped)" % skips
    print("total %.1fs, -j %d: %s" % (total, args.j, verdict))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
