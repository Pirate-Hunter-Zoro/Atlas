"""What operating system this is, and the few process and file operations that
differ between POSIX and Windows.

Every platform branch in the board goes through this module so the rest of the
runtime can be written once. `TUTORBOARD_PLATFORM` (darwin, linux or win32)
overrides the detected platform, which is how a test can exercise a
Windows-like or Linux-like host on any machine.
"""

import contextlib
import os
import re
import subprocess
import sys

_VALID = ("darwin", "linux", "win32")


def _normalize(raw):
    raw = str(raw or "").strip().lower()
    if raw == "win32" or raw.startswith("win"):
        return "win32"
    if raw == "darwin":
        return "darwin"
    return "linux"


def platform_name():
    """`TUTORBOARD_PLATFORM` when it names one of darwin, linux or win32;
    otherwise this interpreter's platform, normalized."""
    override = os.environ.get("TUTORBOARD_PLATFORM")
    if override in _VALID:
        return override
    return _normalize(sys.platform)


def is_windows():
    return platform_name() == "win32"


def is_mac():
    return platform_name() == "darwin"


def is_posix():
    return not is_windows()


def safe_abs_path(value):
    """An absolute path string for this host, free of control characters and
    `..` traversal segments, or None. Every environment-derived directory
    goes through this so a bad HOME/XDG/state value falls back."""
    if not isinstance(value, str) or not value:
        return None
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        return None
    if ".." in re.split(r"[\\/]+", value):
        return None
    if not os.path.isabs(value):
        return None
    return value


def home_dir():
    """This account's home directory. HOME wins when set and non-empty, even
    on Windows, so a test can move the home directory on every platform. Only
    a safe absolute value is used; anything else falls back."""
    for env in [os.environ.get("HOME")]:
        got = safe_abs_path(env)
        if got:
            return got
    if is_windows():
        got = safe_abs_path(os.environ.get("USERPROFILE"))
        if got:
            return got
        drive = os.environ.get("HOMEDRIVE") or ""
        path = os.environ.get("HOMEPATH") or ""
        got = safe_abs_path(drive + path)
        if got:
            return got
    try:
        import pwd
        got = safe_abs_path(pwd.getpwuid(os.getuid()).pw_dir)
        if got:
            return got
    except (ImportError, KeyError, OSError, AttributeError):
        pass
    try:
        got = safe_abs_path(os.path.expanduser("~"))
        if got:
            return got
    except (OSError, RuntimeError):
        pass
    return os.path.abspath(os.sep)


def expanduser(path):
    """`~` expanded against `home_dir`, so a synthetic HOME works everywhere."""
    text = str(path)
    if text == "~" or text.startswith("~/") or text.startswith("~\\"):
        rest = text[1:].lstrip("/\\")
        return os.path.join(home_dir(), rest) if rest else home_dir()
    return os.path.expanduser(text)


# ---------------------------------------------------------------------------
# File locks: fcntl.flock on POSIX, msvcrt.locking on Windows.
# ---------------------------------------------------------------------------
def _windows_locking():
    try:
        import msvcrt
        return msvcrt
    except ImportError:
        return None


def _open_locked(path, blocking):
    if is_windows():
        msvcrt = _windows_locking()
        if msvcrt is not None:
            fd = os.open(path, os.O_RDWR | os.O_CREAT
                         | getattr(os, "O_BINARY", 0), 0o644)
            fh = os.fdopen(fd, "r+b")
            try:
                fh.seek(0, os.SEEK_END)
                if fh.tell() == 0:
                    fh.write(b"\0")
                    fh.flush()
                fh.seek(0)
                mode = msvcrt.LK_LOCK if blocking else msvcrt.LK_NBLCK
                msvcrt.locking(fh.fileno(), mode, 1)
            except BaseException:
                fh.close()
                raise
            return "win", fh, msvcrt
    import fcntl
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    fh = os.fdopen(fd, "r+b")
    try:
        flags = fcntl.LOCK_EX if blocking else fcntl.LOCK_EX | fcntl.LOCK_NB
        fcntl.flock(fh.fileno(), flags)
    except BaseException:
        fh.close()
        raise
    return "posix", fh, fcntl


class _HeldLock(object):
    def __init__(self, path, blocking=True):
        self._kind, self._fh, self._mod = _open_locked(path, blocking)
        self._released = False

    def close(self):
        if self._released:
            return
        self._released = True
        fh = self._fh
        try:
            if self._kind == "win":
                try:
                    fh.seek(0)
                    self._mod.locking(fh.fileno(), self._mod.LK_UNLCK, 1)
                except OSError:
                    pass
            else:
                try:
                    self._mod.flock(fh.fileno(), self._mod.LOCK_UN)
                except OSError:
                    pass
        finally:
            try:
                fh.close()
            except OSError:
                pass

    def __enter__(self):
        return self._fh

    def __exit__(self, *exc):
        self.close()
        return False


def acquire_lock(path, blocking=True):
    """Hold an exclusive lock on `path`; returns an object whose `close()`
    releases it. Raises OSError when non-blocking and already held."""
    return _HeldLock(path, blocking=blocking)


@contextlib.contextmanager
def file_lock(path, blocking=True):
    """An exclusive file lock for the file at `path`, as a context manager."""
    held = _HeldLock(path, blocking=blocking)
    try:
        yield held._fh
    finally:
        held.close()


# ---------------------------------------------------------------------------
# Processes and pids.
# ---------------------------------------------------------------------------
def kill_group(pid, sig=None):
    """Kill the process group (or, on Windows, the process tree) led by `pid`.
    POSIX sends `sig` (SIGKILL by default) to the group; Windows runs
    `taskkill /PID <pid> /T /F`. Returns True when a signal or kill was sent."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 1:
        return False
    if is_windows():
        try:
            got = subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                                 stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, timeout=30)
            return got.returncode == 0
        except (OSError, subprocess.SubprocessError):
            if sys.platform == "win32":
                return False
    try:
        if sig is None:
            import signal
            sig = signal.SIGKILL
        os.killpg(os.getpgid(pid), sig)
        return True
    except OSError:
        return False


def popen_kwargs():
    """The keyword arguments `subprocess.Popen` needs to put a turn in its
    own process group on this platform."""
    if is_windows():
        return {"creationflags": getattr(subprocess,
                                         "CREATE_NEW_PROCESS_GROUP", 0)}
    return {"start_new_session": True}


def pid_alive(pid):
    """Is this process id alive on this machine?"""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if is_windows():
        try:
            import ctypes
            from ctypes import wintypes
            windll = getattr(ctypes, "windll", None)
            if windll is not None:
                kernel32 = windll.kernel32
                PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
                PROCESS_QUERY_INFORMATION = 0x0400
                STILL_ACTIVE = 259
                # Handles are pointer-sized: give ctypes the real signatures
                # so the handle is not truncated to 32 bits on 64-bit Windows.
                kernel32.OpenProcess.restype = wintypes.HANDLE
                kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL,
                                                 wintypes.DWORD)
                kernel32.GetExitCodeProcess.restype = wintypes.BOOL
                kernel32.GetExitCodeProcess.argtypes = (wintypes.HANDLE,
                                                        ctypes.POINTER(
                                                            wintypes.DWORD))
                kernel32.CloseHandle.restype = wintypes.BOOL
                kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
                handle = kernel32.OpenProcess(
                    PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
                if not handle:
                    handle = kernel32.OpenProcess(
                        PROCESS_QUERY_INFORMATION, False, pid)
                if not handle:
                    return False
                try:
                    code = wintypes.DWORD()
                    if not kernel32.GetExitCodeProcess(handle,
                                                       ctypes.byref(code)):
                        return False
                    return code.value == STILL_ACTIVE
                finally:
                    kernel32.CloseHandle(handle)
        except (ImportError, AttributeError):
            pass
        if sys.platform == "win32":
            return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


# ---------------------------------------------------------------------------
# Git, and commands that used to assume a POSIX shell.
# ---------------------------------------------------------------------------
def git_env(base=None):
    """The environment every unattended git command runs with: no terminal
    prompt, and no askpass helper where one exists. With no `base`, returns
    only the overlay to merge. With `base`, returns a copy of it with the
    settings applied and, on Windows, any inherited `GIT_ASKPASS` removed
    (there is no `/bin/false` there)."""
    env = {} if base is None else dict(base)
    env["GIT_TERMINAL_PROMPT"] = "0"
    if is_windows():
        if base is not None:
            env.pop("GIT_ASKPASS", None)
    else:
        env["GIT_ASKPASS"] = "/bin/false"
    return env


def shell_command(line):
    """One shell command line as an argv, for this platform."""
    if is_windows():
        return ["cmd", "/c", line]
    return ["bash", "-c", line]


# ---------------------------------------------------------------------------
# Batch files on Windows (.cmd/.bat): Windows starts them through cmd.exe,
# which evaluates metacharacters, so never put untrusted text on their command
# line. These helpers let a caller detect one and check what is safe.
# ---------------------------------------------------------------------------
_BATCH_EXT = (".cmd", ".bat")
_BATCH_PATH_BAD = frozenset('&|<>^%!"()\r\n\t\x00,;')
_CMD_SAFE_CHARS = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "0123456789 _.,:;@+=~-\\/'`#[]{}")


def is_batch(path):
    """Is this path a Windows batch file (.cmd or .bat)?"""
    return str(path).lower().endswith(_BATCH_EXT)


def batch_path_safe(path):
    """Can a batch file at this path be launched without cmd.exe parsing
    metacharacters in the path itself? A normal path (letters, spaces, drive
    and slashes) is fine; quotes, percent, bang, parentheses and redirection
    or command separators are refused."""
    text = str(path)
    if not text or any(ord(c) < 32 or ord(c) == 127 for c in text):
        return False
    return not any(c in _BATCH_PATH_BAD for c in text)


def cmd_arg_safe(text):
    """Is this a safe literal argument for a batch file on Windows: no cmd.exe
    metacharacters, quotes, percent expansion or newlines. Anything else must
    not be put on a batch command line."""
    said = str(text)
    return bool(said) and all(c in _CMD_SAFE_CHARS for c in said)


def batch_command_line(path, args=()):
    """A single Windows command-line string that runs the batch file at
    `path` with `args`. CreateProcess starts a .cmd through cmd.exe, and
    cmd.exe's /c rule strips the first and last quote whenever the line holds
    more than one quoted pair, cutting a path with spaces at its first space.
    The extra outer pair of quotes makes /s strip those and leave the quoted
    path and arguments intact. Quotes, percent signs and control characters
    are refused; the path and arguments are quoted, so metacharacters inside
    them are literal, and delayed expansion is off."""
    def quoted(text):
        text = str(text)
        if '"' in text or "%" in text \
                or any(ord(c) < 32 or ord(c) == 127 for c in text):
            raise ValueError("not safe in a Windows batch command line: %r"
                             % text)
        return '"' + text + '"'
    comspec = os.environ.get("COMSPEC") or "cmd.exe"
    inner = " ".join([quoted(path)] + [quoted(a) for a in args])
    return '%s /d /v:off /s /c "%s"' % (quoted(comspec), inner)
