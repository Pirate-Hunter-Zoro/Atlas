"""A session's agent record: `agent.json` in the session directory.

`agent_state` merges into it; the runner (`runner/service.py`) writes it
around every turn, naming this machine and the server's own pid. Nothing here
starts anything: every turn runs inside the board server.
"""

import json
import os
import re
import subprocess
import time

from .. import machine, platforms

# The script names a board process runs: the server and the CLI.
ACTORS = ("serve.py", "board")


def _is_python(word):
    """Is this argv[0] a python interpreter (macOS names the framework
    binary `Python`)?"""
    exe = os.path.basename(str(word)).lower()
    return "python" in exe or exe.startswith("pypy")


def _is_board_argv(args):
    """Does a readable command line name a board process (a python running
    `serve.py`, `board`, `daemon.py`, or an owed turn)?"""
    words = (args or "").split()
    if not words:
        return False
    if "TUTORBOARD_TURN=1" in words:
        return True
    if not _is_python(words[0]):
        return False
    names = {"serve.py", "board", os.path.basename(__file__)}
    return any(os.path.basename(w) in names for w in words[1:])


def _hosts_related(a, b):
    """Are two host labels names for the same machine? `machine._normal_node`
    already keeps the first label lowercased and drops the domain, so a
    trailing numeric suffix on that label (`mikeys-macbook-air-9`) is the only
    remaining difference. A dissimilar label is another machine."""
    na, nb = machine._normal_node(a), machine._normal_node(b)
    if na == nb:
        return True
    la = re.sub(r"-\d+$", "", na)
    lb = re.sub(r"-\d+$", "", nb)
    return bool(la) and la == lb


def agent_state(live, **kw):
    path = os.path.join(live, "agent.json")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            st = json.load(fh)
    except (OSError, ValueError):
        st = {}
    st.update(kw)
    st["last_seen"] = time.time()
    if st.get("pid") == os.getpid():
        st["cmd"] = os.path.basename(__file__)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(st, fh, indent=2)
    os.replace(tmp, path)
    return st


def agent_record_at(live):
    """`<live>/agent.json` as a dict, or None."""
    try:
        with open(os.path.join(live, "agent.json"), "r", encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return None
    return got if isinstance(got, dict) else None


def owed_message(live):
    """A message a turn took and never answered, or None: the other half of
    `loop.owe`. The runner answers it before anything new in the inbox, since
    the lines it came from are already marked read."""
    try:
        with open(os.path.join(live, "agent.json"), "r", encoding="utf-8") as fh:
            got = (json.load(fh) or {}).get("owed")
    except (OSError, ValueError):
        return None
    return got if isinstance(got, str) and got.strip() else None


def pid_alive(pid, needle=None):
    """Is this pid alive here, and does its command line still carry the
    recorded command?

    Pids are recycled, so where the command line can be read the recorded
    command (`needle`) has to still be in it."""
    if not pid:
        return False
    if not platforms.pid_alive(pid):
        return False
    if not needle:
        return True
    args = _cmdline(pid)
    if args is None:
        return True          # cannot tell; the pid is alive, so believe it
    return os.path.basename(str(needle)) in args


def is_board(pid):
    """Is this pid a live board process here -- this process, or a python
    process running `serve.py`, `board`, `daemon.py` or an owed turn? A pid
    alone proves nothing: a renamed host or a recycled number can point at a
    stranger. None when the command line cannot be read."""
    if not pid:
        return False
    try:
        pid = int(pid)
    except (OSError, TypeError, ValueError):
        return False
    if not platforms.pid_alive(pid):
        return False
    if pid == os.getpid():
        return True
    args = _cmdline(pid)
    if args is None:
        return None
    return _is_board_argv(args)


def owned(record, pid=None, host=None):
    """Is this record this machine's own live board record? A host given
    that is unrelated to the record's host refuses it; otherwise this follows
    `attached`."""
    if not record:
        return False
    rec_host = record.get("host")
    if host is not None and rec_host and not _hosts_related(rec_host, host):
        return False
    return attached(record, host if host is not None else rec_host)


def attached(record, host):
    """Does this record name a live process on `host`? A record whose host
    is unrelated to `host` is stale before any pid check. A record whose pid
    is this process's is believed only when this process is itself a board
    process (so a test or CLI process is not the board server). Another pid
    must be alive and, where its command line can be read, a board process;
    where it cannot be read, the live pid stands. A record with no pid is
    believed for two minutes after its `last_seen`."""
    if not record:
        return False
    rec_host = record.get("host")
    if rec_host and not _hosts_related(rec_host, host):
        return False
    pid = record.get("pid")
    if pid:
        try:
            pid = int(pid)
        except (TypeError, ValueError):
            return False
        if pid == os.getpid():
            args = _cmdline(os.getpid())
            return args is None or _is_board_argv(args)
        if not pid_alive(pid):
            return False
        args = _cmdline(pid)
        if args is None:
            return True
        return _is_board_argv(args)
    try:
        return time.time() - float(record.get("last_seen") or 0) <= 120
    except (TypeError, ValueError):
        return False


def _cmdline(pid):
    if platforms.is_windows():
        return None
    try:
        out = subprocess.run(["ps", "-p", str(pid), "-o", "args="],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             timeout=5)
        return out.stdout.decode("utf-8", "replace") if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None
