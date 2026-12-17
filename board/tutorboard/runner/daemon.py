"""A session's agent record: `agent.json` in the session directory.

`agent_state` merges into it; the runner (`runner/service.py`) writes it
around every turn, naming this machine and the server's own pid. Nothing here
starts anything: every turn runs inside the board server.
"""

import json
import os
import subprocess
import time

# The script names a board process runs: the server and the CLI. A record
# whose host no longer matches is believed only while its pid is a live
# python process here running one of these, never a bare `kill(0)`.
ACTORS = ("serve.py", "board")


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
    """Is this pid alive here, and does it still look like what was recorded?

    Pids are recycled, so where the command line can be read the recorded
    command (`needle`) has to still be in it."""
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
    except (OSError, TypeError, ValueError):
        return False
    if not needle:
        return True
    args = _cmdline(pid)
    if args is None:
        return True          # cannot tell; the pid is alive, so believe it
    return os.path.basename(str(needle)) in args


def is_board(pid):
    """Does this pid name a live board process here -- this process or a
    python process running `serve.py`, `board` or this module? A pid alone
    proves nothing: a renamed host or a recycled number can point at a
    stranger. None when the command line cannot be read."""
    if not pid:
        return False
    try:
        pid = int(pid)
        os.kill(pid, 0)
    except (OSError, TypeError, ValueError):
        return False
    if pid == os.getpid():
        return True
    args = _cmdline(pid)
    if args is None:
        return None
    words = args.split()
    if not words:
        return False
    if "TUTORBOARD_TURN=1" in words:
        return True
    exe = os.path.basename(words[0])
    if "python" not in exe and not exe.startswith("pypy"):
        return False
    names = set(ACTORS) | {os.path.basename(__file__)}
    return any(os.path.basename(w) in names for w in words[1:])


def owned(record, pid):
    """Is this record's pid this machine's own board process? True for this
    process or a live board process whose command line is readable; where the
    line cannot be read, the recorded `cmd` still has to match. False for a
    dead pid or a stranger's."""
    try:
        pid = int(pid)
        os.kill(pid, 0)
    except (OSError, TypeError, ValueError):
        return False
    if pid == os.getpid():
        return bool(record.get("cmd")) and os.path.basename(str(record["cmd"])) ==             os.path.basename(__file__)
    return is_board(pid) is True


def attached(record, host):
    """Does this record name a live process on `host`? A record from another
    host is believed only while its pid is a live board process here, never a
    bare `kill(0)` on a stranger; a record written here stays believed across
    a hostname change while its pid is live and still a board process (or its
    recorded command still matches). A record with no pid is believed for two
    minutes after it was last written."""
    if not record:
        return False
    pid = record.get("pid")
    same_host = not record.get("host") or record["host"] == host
    if pid:
        if same_host:
            return pid_alive(pid)
        return owned(record, pid)
    if not same_host:
        return False
    try:
        return time.time() - float(record.get("last_seen") or 0) <= 120
    except (TypeError, ValueError):
        return False


def _cmdline(pid):
    try:
        out = subprocess.run(["ps", "-p", str(pid), "-o", "args="],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             timeout=5)
        return out.stdout.decode("utf-8", "replace") if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None
