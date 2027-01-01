"""One prompt to DeepSeek through OpenCode: AI use outside the board.

A tool that is not a board turn (a script, a daemon) calls `run` instead of
running opencode itself, so it gets the board's recipe, key and readiness
check (`recipes.ready`).

The attempt is the recipe's `headless_first`, run the way `board doctor` runs
one: its own environment (`turn.turn_environment`), nothing on stdin, a time
cap. A prompt too long for argv is written to a file under `cwd`, and the
agent is told to read it.
"""

import os
import shutil
import tempfile

from tutorboard import paths
from tutorboard.agents import recipes, usage
from tutorboard.runner import turn as runturn

# Beyond this many characters the prompt goes in a file: argv is capped, and
# opencode can read a file in its own directory.
ARGV_PROMPT = 60000
EVIDENCE_TAIL = 200000
EVIDENCE_KEEP = 20

FROM_FILE = ("Your full instructions are in the file %s, in this directory. "
             "Read all of it, then do exactly what it says.")


def _isolated_env(spec, box):
    """A one-shot environment whose HOME and XDG directories live inside
    `box`, so OpenCode's session store, logs and caches vanish with the box."""
    env = runturn.turn_environment(spec)
    for name, sub in (
            ("HOME", "home"),
            ("XDG_DATA_HOME", "data"),
            ("XDG_STATE_HOME", "state"),
            ("XDG_CACHE_HOME", "cache"),
            ("XDG_CONFIG_HOME", "config"),
            ("TMPDIR", "tmp")):
        path = os.path.join(box, sub)
        os.makedirs(path, exist_ok=True)
        env[name] = path
    return env


def _prune_evidence(evdir):
    try:
        names = [os.path.join(evdir, n) for n in os.listdir(evdir)
                 if n.startswith("oneshot-") and n.endswith(".log")]
        names.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        for old in names[EVIDENCE_KEEP:]:
            try:
                os.remove(old)
            except OSError:
                pass
    except OSError:
        pass


def _keep_evidence(logpath, why):
    """Copy the tail of the turn log into the state directory; never fails."""
    try:
        tail = b""
        try:
            with open(logpath, "rb") as fh:
                fh.seek(0, os.SEEK_END)
                fh.seek(max(0, fh.tell() - EVIDENCE_TAIL))
                tail = fh.read()
        except OSError:
            tail = b""
        evdir = os.path.join(paths.STATE_DIR, "oneshot-logs")
        os.makedirs(evdir, mode=0o700, exist_ok=True)
        try:
            os.chmod(evdir, 0o700)
        except OSError:
            pass
        fd, dest = tempfile.mkstemp(prefix="oneshot-", suffix=".log",
                                    dir=evdir)
        with os.fdopen(fd, "wb") as fh:
            fh.write(tail)
        os.chmod(dest, 0o600)
        _prune_evidence(evdir)
        return "%s (log: %s)" % (why, os.path.basename(dest))
    except OSError:
        return why


def _no_text_why(said):
    err = usage.opencode_error(said)
    if err:
        return "exit 0 with no text (error: %s)" % " ".join(err.split())[:160]
    kinds = []
    for d in usage.opencode_events(said):
        t = str(d.get("type") or "")
        if t and t not in kinds:
            kinds.append(t)
    if kinds:
        return "exit 0 with no text (events: %s)" % ", ".join(kinds)
    return "exit 0 with no text (empty output)"


def _attempt(prompt, cwd, timeout, readonly=False):
    """`(text, why)`: the agent's final text, or why it gave none."""
    spec = recipes.spec(readonly=readonly)
    box = tempfile.mkdtemp(prefix="atlas-oneshot-")
    logpath = os.path.join(box, "turn.log")
    try:
        env = _isolated_env(spec, box)
        with open(logpath, "w") as log:
            rc, capped = runturn.run_turn(
                recipes.argv(prompt, spec), cwd, log, timeout,
                env=runturn.at_root(cwd, env))
        said = usage.turn_output(logpath, 0)
        err = (("timed out after %d s" % timeout) if capped
               else ("exit %d" % rc) if rc else None)
        if err:
            why = usage.failure_reason(said, err)
        else:
            text = usage.turn_text(said)
            if text.strip() or (readonly and text):
                return text, None
            why = _no_text_why(said)
        return "", _keep_evidence(logpath, why)
    except OSError as exc:
        return "", "did not run: %s" % exc
    finally:
        shutil.rmtree(box, ignore_errors=True)


def run(prompt, cwd, timeout=1200, done=None, readonly=False):
    """Send `prompt` to DeepSeek from `cwd`.

    `done()` judges an answer beyond a clean exit (did the artifact land?).
    `readonly=True` runs with every file-changing tool denied; a helper call
    uses it. Returns `{ok, text, why}`, `why` None when it worked.
    """
    why = recipes.ready()
    if why:
        return {"ok": False, "text": "", "why": why}
    spill = None
    if len(prompt) > ARGV_PROMPT:
        fd, spill = tempfile.mkstemp(prefix=".atlas-prompt-", suffix=".md",
                                     dir=cwd)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(prompt)
        prompt = FROM_FILE % os.path.basename(spill)
    try:
        text, why = _attempt(prompt, cwd, timeout, readonly=readonly)
        if why is None and done is not None and not done():
            why = "it exited cleanly but did not do the work"
        return {"ok": why is None, "text": text if why is None else "",
                "why": why}
    finally:
        if spill:
            try:
                os.remove(spill)
            except OSError:
                pass
