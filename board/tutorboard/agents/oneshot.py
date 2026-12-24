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

from tutorboard.agents import recipes, usage
from tutorboard.runner import turn as runturn

# Beyond this many characters the prompt goes in a file: argv is capped, and
# opencode can read a file in its own directory.
ARGV_PROMPT = 60000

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
    except OSError as exc:
        return "", "did not run: %s" % exc
    finally:
        shutil.rmtree(box, ignore_errors=True)
    err = (("timed out after %d s" % timeout) if capped
           else ("exit %d" % rc) if rc else None)
    if err:
        return "", usage.failure_reason(said, err)
    return usage.turn_text(said), None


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
