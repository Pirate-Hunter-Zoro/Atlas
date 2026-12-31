"""Where this machine keeps what it knows about itself.

Everything reads its state through these names, so a test can move the lot by
assigning to them; state a test can reach is state a test will corrupt.
"""

import os
import re

from . import platforms


def _safe_abs(value):
    """An absolute path string with no control characters and no `..`
    traversal segment, or None. Used for every environment-derived directory
    so a bad HOME/XDG/state value falls back instead of escaping or
    corrupting a path."""
    if not isinstance(value, str) or not value:
        return None
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        return None
    if ".." in re.split(r"[\\/]+", value):
        return None
    if not os.path.isabs(value):
        return None
    return value


def _env_abs(name):
    return _safe_abs(os.environ.get(name))


def _safe_home():
    """The home directory from validated environment values, else the account
    database or a safe absolute fallback. Never a relative or control-bearing
    path."""
    for name in ("HOME", "USERPROFILE"):
        got = _env_abs(name)
        if got:
            return got
    got = _safe_abs((os.environ.get("HOMEDRIVE") or "")
                    + (os.environ.get("HOMEPATH") or ""))
    if got:
        return got
    try:
        import pwd
        got = _safe_abs(pwd.getpwuid(os.getuid()).pw_dir)
        if got:
            return got
    except (ImportError, KeyError, OSError, AttributeError):
        pass
    try:
        import tempfile
        got = _safe_abs(tempfile.gettempdir())
        if got:
            return got
    except OSError:
        pass
    return os.path.abspath(os.sep)


HOME = _safe_home()
_XDG_CONFIG = _env_abs("XDG_CONFIG_HOME") or os.path.join(HOME, ".config")
_XDG_CACHE = _env_abs("XDG_CACHE_HOME") or os.path.join(HOME, ".cache")

# The tool itself, derived from this file so either spelling of the home
# directory works.
TOOL = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
WEB = os.path.join(TOOL, "web")
# The Atlas checkout this code sits in.
ATLAS = os.path.dirname(TOOL)


def main_checkout(top=ATLAS):
    """The main checkout of the repository at `top`: `top` itself, or, for a
    linked worktree, whose `.git` is a file naming
    `<main>/.git/worktrees/<name>`, that `<main>`. Read from the file, so no
    git runs at import."""
    try:
        with open(os.path.join(top, ".git"), "r", encoding="utf-8") as fh:
            said = fh.read().strip()
    except OSError:                       # a directory: this is the main one
        return top
    if not said.startswith("gitdir:"):
        return top
    gitdir = said[len("gitdir:"):].strip()
    gitdir = os.path.normpath(os.path.join(top, gitdir))
    mark = os.sep + os.path.join(".git", "worktrees") + os.sep
    return gitdir.split(mark)[0] if mark in gitdir else top


# Where a change to the board's own code is made: git worktrees in
# `<main checkout>-wt/`, beside the main checkout, which serves the iPad live.
WORKTREES = main_checkout().rstrip(os.sep) + "-wt" + os.sep

CONFIG_DIR = os.path.join(_XDG_CONFIG, "tutor-board")
CONFIG = os.path.join(CONFIG_DIR, "config.json")
# Credentials, outside the public tree; only `keys.py` opens them. The
# DeepSeek key is read from `KEYS`, else from `DEEPSEEK_KEY`, the file the
# other repositories on this host share.
KEYS = os.path.join(CONFIG_DIR, "keys.env")
DEEPSEEK_KEY = os.path.join(_XDG_CONFIG, "api-keys", "deepseek_key")

# The one port the board listens on, unless config.json says `port`.
PORT = 8778


def config():
    """config.json as a dict; {} when it is missing or unreadable."""
    try:
        import json
        with open(CONFIG, "r", encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def port():
    """config.json's `port`, else PORT."""
    try:
        said = int(config().get("port") or PORT)
    except (TypeError, ValueError):
        return PORT
    return said if 0 < said < 65536 else PORT


# Deleted things, one `<stamp>/` per delete, kept 30 days.
# `TUTORBOARD_TRASH` moves it for tests.
TRASH = (_env_abs("TUTORBOARD_TRASH")
         or os.path.join(HOME, ".local", "share", "tutor-board", "trash"))

# The shared PDF page cache (`course/paper.py`), outside the tree so a cached
# page can never be committed. `TUTORBOARD_PAGES` moves it.
PAGES = (_env_abs("TUTORBOARD_PAGES")
         or os.path.join(_XDG_CACHE, "tutor-board", "pages"))

# Synthesised speech, one `<sha>.m4a` a phrase (`speech/synth.py`), outside the
# tree so audio can never be committed. `TUTORBOARD_SPEECH` moves it.
SPEECH = (_env_abs("TUTORBOARD_SPEECH")
          or os.path.join(_XDG_CACHE, "tutor-board", "speech"))

# The local speech-to-text model (`scripts/speech-model.sh` fetches it).
# `TUTORBOARD_MODELS` moves it.
MODELS = (_env_abs("TUTORBOARD_MODELS")
          or os.path.join(HOME, ".local", "share", "tutor-board", "models"))

# What the hub stats each second in a session directory. A directory counts
# its entries too, since rewriting a file in place leaves its mtime alone.
SESSION_WATCHED = ("cards", "turns.jsonl", "inbox/messages.jsonl", "state.json",
                   "session.json", "agent.json", "annotations", "slate", "push.json",
                   "hw.json")


def same_dir(a, b):
    """Are these two paths the same directory, however spelled? A home
    directory can be reachable by two mount paths."""
    if not a or not b:
        return False
    try:
        return os.path.realpath(a) == os.path.realpath(b)
    except OSError:
        return os.path.abspath(a) == os.path.abspath(b)


# What this machine has worked out about itself (pinned name, known-good exit
# node, usage limits): nobody's to edit. `BOARD_STATE_DIR` moves it for tests.
STATE_DIR = _env_abs("BOARD_STATE_DIR") or \
    os.path.join(HOME, ".local", "state", "tutor-board")


# ---------------------------------------------------------------------------
# What lives OUTSIDE the repository, on purpose
# ---------------------------------------------------------------------------
# A directory outside the tree on purpose, because it cannot go in a public
# repository: ARTIFACTS (large job output). Never symlinked in. Named here so
# "which directories may a path from a file reach" has one answer.
ARTIFACTS = _env_abs("TUTORBOARD_ARTIFACTS") or os.path.join(HOME, "artifacts")


def outside_tree():
    """The directories a path out of a file may reach that are not the repository."""
    return (os.path.realpath(ARTIFACTS),)


def within(target, *roots):
    """Is `target` inside one of `roots`? By realpath; a root counts as
    itself. The one containment test every path-from-a-file check uses."""
    try:
        target = os.path.realpath(target)
    except OSError:
        target = os.path.abspath(target)
    for r in roots:
        if not r:
            continue
        try:
            r = os.path.realpath(r)
        except OSError:
            r = os.path.abspath(r)
        if target == r or target.startswith(r + os.sep):
            return True
    return False

