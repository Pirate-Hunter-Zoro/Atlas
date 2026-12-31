"""One turn: its environment, its plan, its clock, and the process that runs it.

A turn runs in its own process group, so the cap kills everything it started.
"""

import os
import re
import shutil
import subprocess
import tempfile

from tutorboard import keys, platforms
from tutorboard.course import config
from tutorboard.runner import prompts
from tutorboard.course import repo as course_repo

def turn_environment(spec, base=None):
    """What one turn runs with: this process's environment, plus the recipe's.

    The recipe's `env` carries keys, which must not reach argv: argv is readable
    in `ps` (`ai-config/policy/credentials.txt`).
    `{NAME}` values come from `keys.fill`; a value naming a missing key is
    dropped rather than passed with its braces. Every turn carries
    `TUTORBOARD_TURN=1`, which `.githooks/pre-commit` reads to refuse RULES.md
    and a deleted tutorboard.json.
    """
    extra = (spec or {}).get("env") or {}
    env = dict(base if base is not None else os.environ)
    for name, value in extra.items():
        filled = keys.fill(value)
        if filled is not None:
            env[str(name)] = filled
    env["TUTORBOARD_TURN"] = "1"
    return env

def as_repo(where):
    """`where` as a Repo: a Repo is itself; a root is the session a CLI
    process bound for it, else sessionless."""
    if hasattr(where, "state"):
        return where
    bound = course_repo.session_dir(where)
    if bound:
        return course_repo.Repo(where, bound, create=False)
    return course_repo.sessionless(where)


def state_of(where):
    said = as_repo(where).state()
    return said if isinstance(said, dict) else {}


def doing_now(where, signal=""):
    """Is this turn's product a change rather than a card? True in do mode,
    and for an unfinished turn whatever the mode, because that needs the doing
    clock."""
    if signal == "unfinished":
        return True
    try:
        return config.mode_of(state_of(where)) == "do"
    except Exception:
        return False


def turn_timeout(cfg, where, signal=""):
    """How long this turn gets, by its kind."""
    plain = int(cfg.get("headless_timeout", 900) or 900)
    if doing_now(where, signal):
        plain = max(plain, int(cfg.get("doing_timeout", 3600) or 3600))
    return plain

def at_root(root, env=None):
    """A turn's environment with `PWD` naming where it runs, because OpenCode
    takes its directory from `PWD`, not the process cwd."""
    env = dict(env if env is not None else os.environ)
    env["PWD"] = os.path.abspath(root)
    return env


# On Windows a .cmd/.bat shim runs through cmd.exe, which evaluates
# metacharacters and percent expansion. The prompt is model/user text, so it
# is never put on a batch command line: it goes in a file beside the turn and
# the agent is told to read that file, as `agents.oneshot` already does for a
# prompt too long for argv. Only cmd-safe literal arguments stay in argv.
PROMPT_FILE = ("Your full instructions are in the file %s, in this directory. "
               "Read all of it, then do exactly what it says.")


def _batch_argv(cmd, cwd):
    """`(cmd, spill_path)` for a Windows batch command: refuse a batch path
    with shell metacharacters, move an unsafe last (prompt) argument to a
    file in `cwd`, and return one quoted command-line string for cmd.exe so a
    path with spaces survives /c. On every other command, returns
    `(cmd, None)` unchanged."""
    cmd = list(cmd)
    spill = None
    if not cmd or not platforms.is_windows():
        return cmd, spill
    exe = str(cmd[0])
    found = exe if os.path.isabs(exe) else (shutil.which(exe) or exe)
    if not platforms.is_batch(found):
        return cmd, spill
    if not platforms.batch_path_safe(found):
        raise OSError("refusing to run a Windows batch file whose path has "
                      "shell metacharacters: %s" % found)
    cmd[0] = found
    if len(cmd) > 1 and isinstance(cmd[-1], str) \
            and (len(cmd[-1]) > 4000 or not platforms.cmd_arg_safe(cmd[-1])):
        fd, spill = tempfile.mkstemp(prefix=".atlas-prompt-", suffix=".md",
                                     dir=cwd)
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(cmd[-1])
        cmd[-1] = PROMPT_FILE % os.path.basename(spill)
    return platforms.batch_command_line(found, cmd[1:]), spill


def run_turn(cmd, cwd, log, timeout, env=None, on_start=None):
    """Run one turn to completion or to its cap. `(returncode, timed_out)`.

    The turn is its own process group, so the cap kills all of it: SIGTERM,
    15 s, SIGKILL. `on_start(process)` runs before the turn does anything.
    Stdin is closed, so nothing waits on a terminal that is not there. On
    Windows a batch shim gets a safe prompt file rather than untrusted text on
    the cmd.exe command line.
    """
    cmd, spill = _batch_argv(cmd, cwd)
    try:
        p = subprocess.Popen(cmd, cwd=cwd, stdout=log, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL,
                             env=at_root(cwd, env), **platforms.popen_kwargs())
        if on_start:
            try:
                on_start(p)
            except Exception:                                # noqa: BLE001
                pass
        try:
            return p.wait(timeout), False
        except subprocess.TimeoutExpired:
            pass
        if platforms.is_windows():
            platforms.kill_group(p.pid)
            try:
                p.wait(15)
            except subprocess.TimeoutExpired:
                try:
                    p.kill()
                    p.wait(5)
                except (OSError, subprocess.TimeoutExpired):
                    pass
            return p.returncode, True
        import signal
        for sig, grace in ((signal.SIGTERM, 15), (signal.SIGKILL, None)):
            platforms.kill_group(p.pid, sig)
            try:
                p.wait(grace)
                break
            except subprocess.TimeoutExpired:
                continue
        return p.returncode, True
    finally:
        if spill:
            try:
                os.unlink(spill)
            except OSError:
                pass


def turn_prompt(signal=""):
    """The prompt template for a turn woken for `signal`. Every turn is a
    fresh process with a fresh conversation, because every session shares the
    Atlas root as its cwd and `--continue` would pick up another session's."""
    return {
        "unfinished": prompts.HEADLESS_UNFINISHED_PROMPT,
        "code": prompts.HEADLESS_CODE_PROMPT,
    }.get(signal, prompts.HEADLESS_FIRST_PROMPT)


def context_plan(signal=""):
    """`(brief, recap)`: what a turn woken for `signal` is handed above its
    prompt. `[unfinished]` gets the recap only, not the brief."""
    if signal == "unfinished":
        return False, True
    return True, True


# The second bracket of `[<iso>] [<signal>] <text>`, so the board can say what
# a turn is doing. Anchored at the start: "[help]" mid-sentence is not a signal.
_SIGNAL_TAG = re.compile(r"^\[[^\]\n]*\]\s*\[([a-z]+)\]")


# Non-waking lines that ride in front of the one that woke the turn.
QUIET_SIGNALS = ("bind", "mode", "uploaded", "filed", "unheld", "stepped")


def turn_signal(out):
    """The signal the inbox message carries, or "": the first line's tag,
    passing over the quiet lines in front of it. Never raises."""
    for line in (out or "").splitlines():
        line = line.strip()
        if not line:
            continue
        m = _SIGNAL_TAG.match(line)
        if m and m.group(1) in QUIET_SIGNALS:
            continue
        return m.group(1) if m else ""
    return ""
