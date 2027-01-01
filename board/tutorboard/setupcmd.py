"""Cross-platform setup for a friend's own copy of Atlas.

    python3 board/bin/board setup

Works on Windows, Linux and macOS with the Python standard library alone.
Creates the config, state and launcher directories under the home directory,
merges a minimal config.json, writes the `board` launcher (`~/.local/bin/board`
on POSIX, `board.cmd` on Windows), turns on `.githooks/` when this is a git
checkout, and reports git, Python and the remotes (including a fork's
`upstream`). It installs nothing system-wide and needs no bash, Homebrew,
launchd, Tailscale, Azure, board server or ai-config. A second run changes
nothing.
"""

import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from . import platforms

AI_CONFIG = "ai-config"
HOOKS_PATH = ".githooks"
MIN_CONFIG = ("courses_dir",)


def _root():
    """This checkout's root, relative to this file: board/tutorboard/setupcmd.py.
    Made absolute without following a symlinked tutorboard (a fixture Atlas may
    link the package in while keeping its own root)."""
    root = Path(os.path.abspath(__file__)).parent.parent.parent
    return Path(_check_path(str(root), "root path"))


def _home():
    # Validate the home-related environment variables even when another one
    # wins: a relative or control-character HOME/USERPROFILE is refused rather
    # than used to build a launcher or config path.
    for name in ("HOME", "USERPROFILE"):
        said = os.environ.get(name)
        if said:
            _check_path(said, "%s path" % name)
    said = platforms.home_dir() or os.path.expanduser("~")
    return Path(_check_path(said, "home path"))


def _env_dir(name, fallback, what):
    """An environment-named directory when set, refused unless absolute and
    free of control characters; `fallback` when unset or empty."""
    said = os.environ.get(name)
    if not said:
        return fallback
    return Path(_check_path(said, what))


def _config_dir(home):
    base = _env_dir("XDG_CONFIG_HOME", home / ".config", "XDG_CONFIG_HOME path")
    return base / "tutor-board"


def _state_dir(home):
    return _env_dir("BOARD_STATE_DIR",
                    home / ".local" / "state" / "tutor-board",
                    "BOARD_STATE_DIR path")


def _bin_dir(home):
    return home / ".local" / "bin"


def _check_text(value, what):
    """Refuse a path string that would corrupt a launcher file."""
    text = str(value)
    if not text or any(ord(c) < 32 or ord(c) == 127 for c in text):
        raise ValueError("%s is not a safe path" % what)
    return text


def _check_path(value, what):
    """A path string that is safe to embed and names an absolute location,
    with no `..` traversal segment."""
    text = _check_text(value, what)
    if not _is_abs(text):
        raise ValueError("%s is not an absolute path" % what)
    if ".." in re.split(r"[\\/]+", text):
        raise ValueError("%s must not contain '..'" % what)
    return text


def _is_abs(text):
    return os.path.isabs(text)


def _abs_path(value, what):
    """Absolute path in this host's actual filesystem spelling. A Windows
    drive path on a POSIX host is not absolute to the host's Path, so it is
    refused rather than turned into a path relative to the working directory."""
    text = _check_text(value, what)
    if ".." in re.split(r"[\\/]+", text):
        raise ValueError("%s must not contain '..'" % what)
    if os.path.isabs(text):
        return _check_path(os.path.normpath(text), what)
    return _check_path(os.path.abspath(text), what)


def _safe_url(url):
    """A remote URL safe to print: no user, password or token in it."""
    said = str(url or "").strip()
    if not said:
        return ""
    if "://" in said:
        try:
            parts = urlsplit(said)
        except ValueError:
            return "<remote>"
        netloc = parts.netloc
        if "@" in netloc:
            netloc = netloc.rsplit("@", 1)[1]
        return urlunsplit((parts.scheme, netloc, parts.path, "", ""))
    m = re.match(r"\A[^@/\s]+@([^:/\s]+:.+)\Z", said)
    return m.group(1) if m else said


def _git(root, *args, timeout=20):
    """`(code, output)` for one git command, list argv, no shell."""
    env = dict(os.environ)
    env.update(platforms.git_env())
    if platforms.is_windows():
        env.pop("GIT_ASKPASS", None)
    else:
        env["GIT_ASKPASS"] = "/bin/false"
    try:
        p = subprocess.run(["git"] + list(args), cwd=str(root), env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, str(exc)
    return p.returncode, p.stdout.decode("utf-8", "replace").strip()


def _ensure_dir(path):
    if path.is_dir():
        return False
    path.mkdir(parents=True, exist_ok=True)
    return True


def _can_chmod():
    """Whether this filesystem carries POSIX permission bits. Decided by this
    OS, not by the platform override: a simulated POSIX host on Windows still
    has no useful chmod, and a simulated Windows host on Unix still does."""
    return os.name == "posix" and hasattr(os, "chmod")


def _write_if_changed(path, text, mode=None):
    """Write `text` only when the file differs; True when anything changed."""
    data = text.encode("utf-8")
    changed = False
    try:
        old = path.read_bytes()
    except OSError:
        old = None
    if old != data:
        tmp = path.with_name(path.name + ".%d.tmp" % os.getpid())
        tmp.write_bytes(data)
        tmp.replace(path)
        changed = True
    if mode is not None and _can_chmod():
        try:
            now = stat.S_IMODE(path.stat().st_mode)
        except OSError:
            now = None
        if now != mode:
            path.chmod(mode)
            changed = True
    return changed


def _launcher_name():
    return "board.cmd" if platforms.is_windows() else "board"


def _cmd_arg(value, what):
    """One path as a quoted cmd.exe argument in a batch file. Inside double
    quotes cmd.exe treats spaces and & | < > ( ) ^ as literal; percent is
    expanded even inside quotes, so it is doubled, and the launcher disables
    delayed exclamation expansion. A double quote has no escape inside a
    quoted string, so it is refused."""
    text = _check_text(value, what)
    if '"' in text:
        raise ValueError("%s contains a double quote, which is not safe in "
                         "board.cmd" % what)
    return text.replace("%", "%%")


def _launcher_text(board_path, python_path):
    board = _abs_path(board_path, "board path")
    py = _abs_path(python_path, "python path")
    if platforms.is_windows():
        # Quotes make spaces and & | < > ( ) ^ literal to cmd.exe; percent is
        # doubled because it expands even inside quotes; delayed expansion is
        # off so ! stays literal. A double quote cannot appear in a quoted
        # cmd path and is refused by `_cmd_arg`.
        return ('@echo off\r\n'
                'setlocal DisableDelayedExpansion\r\n'
                '"%s" "%s" %%*\r\n'
                % (_cmd_arg(py, "python path"),
                   _cmd_arg(board, "board path")))
    return (
        "#!/bin/sh\n"
        "exec %s %s \"$@\"\n"
        % (shlex.quote(py), shlex.quote(board)))


def _merge_config(path, root):
    """Create or merge the minimal config.json, keeping existing keys.
    Returns "wrote", "unchanged" or "kept" (unreadable, left alone)."""
    wanted = {"courses_dir": str(root)}
    if not path.exists():
        path.write_text(json.dumps(wanted, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8")
        return "wrote"
    try:
        got = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "kept"
    if not isinstance(got, dict):
        return "kept"
    changed = False
    for key in MIN_CONFIG:
        if key not in got:
            got[key] = wanted[key]
            changed = True
    if not changed:
        return "unchanged"
    path.write_text(json.dumps(got, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")
    return "wrote"


def _hooks(root):
    """`(state, said)` for core.hooksPath, setting it only when it differs."""
    if not (root / HOOKS_PATH).is_dir():
        return "skipped", "no .githooks directory"
    code, out = _git(root, "rev-parse", "--is-inside-work-tree")
    if code != 0 or out.strip() != "true":
        return "skipped", "not a git work tree"
    code, now = _git(root, "config", "--get", "core.hooksPath")
    if code == 0 and now.strip() == HOOKS_PATH:
        return "unchanged", HOOKS_PATH
    code, out = _git(root, "config", "core.hooksPath", HOOKS_PATH)
    if code == 0:
        return "wrote", HOOKS_PATH
    return "kept", "git declined to set core.hooksPath"


def _remotes(root):
    """`(names, {name: url})` for the fixed `origin` and `upstream` remotes
    only. Arbitrary remote names are never enumerated or fetched, and every
    URL is redacted before it can be printed."""
    urls = {}
    for name in ("origin", "upstream"):
        code, url = _git(root, "remote", "get-url", "--", name)
        if code == 0 and url.strip():
            urls[name] = _safe_url(url)
    names = [name for name in ("origin", "upstream") if name in urls]
    return names, urls


def run(argv=None):
    try:
        root = _root()
        home = _home()
        config_dir = _config_dir(home)
        state_dir = _state_dir(home)
    except ValueError as exc:
        print("board setup")
        print("  error: %s" % exc)
        return 1
    board_path = root / "board" / "bin" / "board"
    name = platforms.platform_name()
    print("board setup")
    print("  root:     %s" % root)
    print("  platform: %s" % name)
    print("  python:   %s (%s)" % (".".join(str(x) for x in
                                            sys.version_info[:3]),
                                   sys.executable))
    print("  home:     %s" % home)

    git_bin = shutil.which("git")
    if git_bin:
        code, said = _git(root, "--version")
        print("  git:      %s" % (said.splitlines()[0] if code == 0 and said
                                  else git_bin))
        names, urls = _remotes(root)
        print("  origin:   %s" % (urls.get("origin") or "not set"))
        if "upstream" in names:
            print("  upstream: %s" % (urls.get("upstream") or "set"))
        else:
            print("  upstream: not set (optional; add one for a fork)")
    else:
        print("  git:      not found on PATH")
        print("  origin:   not set")
        print("  upstream: not set (optional; add one for a fork)")

    present = (root / AI_CONFIG / ".git").exists()
    print("  ai-config: %s" % ("present" if present
                               else "not present (optional)"))

    bin_dir = _bin_dir(home)
    # Always create the standard config/state directories under the home
    # directory, and the env-overridden ones too when they point elsewhere.
    dirs = []
    for d in (config_dir, home / ".config" / "tutor-board",
              state_dir, home / ".local" / "state" / "tutor-board", bin_dir):
        if d not in dirs:
            dirs.append(d)
    changes = []
    try:
        made = [d for d in dirs if _ensure_dir(d)]
    except OSError as exc:
        print("  error:    could not create the setup directories: %s" % exc)
        return 1
    if made:
        changes.append("dirs")
        print("  dirs:     created %s" % ", ".join(str(d) for d in made))
    else:
        print("  dirs:     ok")

    config_path = config_dir / "config.json"
    try:
        cfg_state = _merge_config(config_path, root)
    except OSError:
        cfg_state = "kept"
    # The home directory's standard config is always the minimal one too, even
    # when a valid XDG_CONFIG_HOME override places the live one elsewhere.
    home_config = home / ".config" / "tutor-board" / "config.json"
    home_state = cfg_state
    if home_config != config_path:
        try:
            home_state = _merge_config(home_config, root)
        except OSError:
            home_state = "kept"
    if "wrote" in (cfg_state, home_state):
        changes.append("config")
    print("  config:   %s (%s)" % ({"wrote": "wrote", "unchanged": "unchanged",
                                   "kept": "kept as it is"}.get(cfg_state, cfg_state),
                                  config_path))

    launcher = bin_dir / _launcher_name()
    try:
        text = _launcher_text(board_path, sys.executable)
        wrote = _write_if_changed(launcher, text,
                                  mode=0o755 if _can_chmod() else None)
    except (OSError, ValueError) as exc:
        print("  error:    could not write the launcher %s: %s"
              % (launcher, exc))
        return 1
    else:
        launcher_line = ("%s (%s)" % ("wrote" if wrote else "unchanged", launcher))
        if wrote:
            changes.append("launcher")
    print("  launcher: %s" % launcher_line)

    if git_bin:
        hook_state, hook_said = _hooks(root)
    else:
        hook_state, hook_said = "skipped", "git not found"
    if hook_state == "wrote":
        changes.append("hooks")
    print("  hooks:    %s%s" % (hook_said,
                               "" if hook_state in ("wrote", "unchanged", "kept")
                               else " (%s)" % hook_state))

    keys_path = config_dir / "keys.env"
    print("  key:      set DEEPSEEK_API_KEY in %s (mode 600 on POSIX) or "
          "export it" % keys_path)
    print("  next:     set your git user.name and user.email; run "
          "`board doctor --dry`, then `board tutor` to start teaching")
    if changes:
        print("  result:   ok (%d change(s): %s)" % (len(changes),
                                                     ", ".join(changes)))
    else:
        print("  result:   up to date (no changes)")
    return 0
