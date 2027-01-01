"""Tailscale: who is up, what this machine is called on the tailnet, and how a
board makes itself reachable from the other machine.

Binding the tailnet address directly is the obvious way and it fails when a
host's tailnet comes and goes, so `publish_board` uses `tailscale serve --tcp`,
which works in userspace mode too.
"""

import json
import os
import shutil
import subprocess
import time

from .. import paths, platforms


# ---------------------------------------------------------------------------
# Tailscale
# ---------------------------------------------------------------------------
# Overridable so a test never writes this machine's real tailnet state.
TS_DIR = (platforms.safe_abs_path(os.environ.get("BOARD_STATE_DIR"))
          or os.path.join(paths.HOME, ".local", "state", "tailscale"))
TS_SOCK = os.path.join(TS_DIR, "tailscaled.sock")

# Where a system Tailscale keeps its CLI off PATH: Homebrew's or the app's,
# since launchd's PATH has neither.
SYSTEM_TS = [
    "/usr/local/bin/tailscale",
    "/usr/bin/tailscale",
    "/opt/homebrew/bin/tailscale",
    "/Applications/Tailscale.app/Contents/MacOS/Tailscale",
]


def _ours(path):
    """Is this binary one we unpacked under this home directory?"""
    home = os.path.realpath(paths.HOME) + os.sep
    return os.path.realpath(path).startswith(home)


def _disabled():
    """A narrow test-only override: TUTORBOARD_NO_TAILSCALE makes this host
    behave as if Tailscale were not installed or logged in, without touching
    the real daemon or weakening real detection when it is unset."""
    return bool(os.environ.get("TUTORBOARD_NO_TAILSCALE"))


def system_tailscale():
    """The path of a Tailscale this tool did not install (Homebrew, the app),
    or None."""
    if _disabled():
        return None
    for p in [shutil.which("tailscale")] + SYSTEM_TS:
        if p and os.path.isfile(p) and not _ours(p):
            return p
    return None


TS_NAME_FILE = os.path.join(TS_DIR, "hostname")


def tailnet_hostname():
    """What this machine calls itself on the tailnet: `board` by default, so
    the address survives a move; a second machine up at once needs its own."""
    env = os.environ.get("BOARD_TAILNET_NAME")
    if env:
        return env
    try:
        with open(TS_NAME_FILE, "r", encoding="utf-8") as fh:
            name = fh.read().strip()
            if name:
                return name
    except OSError:
        pass
    return "board"


def set_tailnet_hostname(name):
    os.makedirs(TS_DIR, exist_ok=True)
    with open(TS_NAME_FILE, "w", encoding="utf-8") as fh:
        fh.write(name.strip() + "\n")



_TS_CACHE = [0.0, None]
TS_CACHE_TTL = 3.0


def _ts_status(timeout=20, cache=True):
    """`tailscale status --json`, cached a few seconds."""
    if _disabled():
        return {}
    now = time.time()
    if cache and _TS_CACHE[1] is not None and now - _TS_CACHE[0] < TS_CACHE_TTL:
        return _TS_CACHE[1]
    prefix, _ = tailscale_cli()
    if not prefix:
        return {}
    import subprocess
    try:
        p = subprocess.run(prefix + ["status", "--json"], stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=timeout)
        st = json.loads(p.stdout.decode("utf-8", "replace")) or {}
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}
    if not isinstance(st, dict):
        return {}
    if cache:
        _TS_CACHE[0], _TS_CACHE[1] = now, st
    return st


def tailnet_addresses():
    """This machine's own tailscale addresses, if it is on a tailnet."""
    prefix, _ = tailscale_cli()
    if not prefix:
        return []
    import subprocess
    try:
        p = subprocess.run(prefix + ["ip"], stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=10)
        out = p.stdout.decode("utf-8", "replace").split()
    except (OSError, subprocess.SubprocessError):
        return []
    # IPv4 only: a failing v6 bind is noise.
    return [a for a in out if a.count(".") == 3]


def tailnet_self(status=None):
    """This machine's tailnet name, which is not its hostname."""
    st = status if status is not None else _ts_status()
    name = ((st.get("Self") or {}).get("DNSName") or "").rstrip(".")
    return name


def publish_board(port, timeout=20):
    """Let the other machines on this tailnet reach this board, with
    `tailscale serve --tcp` on the board's own port: binding the tailnet
    address directly fails under userspace tailscaled.
    """
    prefix, _ = tailscale_cli()
    if not prefix:
        return False
    import subprocess
    try:
        p = subprocess.run(prefix + ["serve", "--bg", "--tcp", str(port),
                                     "tcp://127.0.0.1:%d" % port],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=timeout)
        return p.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def unpublish_board(port, timeout=20):
    """Take it off the tailnet again, so a stopped board leaves nothing behind."""
    prefix, _ = tailscale_cli()
    if not prefix:
        return False
    import subprocess
    try:
        p = subprocess.run(prefix + ["serve", "--tcp=%d" % port, "off"],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=timeout)
        return p.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def daemon_running():
    """Is our tailscaled up on this machine? A system install is asked for its
    `BackendState` (on macOS the daemon is a network extension); ours is found by
    exact process name, since `pgrep -f` matches anything mentioning it.
    """
    if _disabled():
        return False
    if tailscale_cli()[1] == "system":
        return (_ts_status() or {}).get("BackendState") == "Running"
    if platforms.is_windows():
        return False
    try:
        p = subprocess.run(["pgrep", "-x", "tailscaled"], stdout=subprocess.PIPE)
        return p.returncode == 0
    except OSError:
        return False


def tailscale_cli():
    """(argv_prefix, kind) for whichever tailscale this machine has: our own
    userspace `tailscaled` over a home-directory socket, or a system install
    already running, which must not be fought. TUTORBOARD_NO_TAILSCALE
    reports none, as a test-only stand-in for a host without Tailscale."""
    if _disabled():
        return (None, "missing")
    if os.path.exists(TS_SOCK):
        return (["tailscale", "--socket", TS_SOCK], "userspace")
    # A `tailscaled` under this home directory is ours to start, even before
    # its socket exists. One in a system directory belongs to a root daemon
    # already running for the same node key.
    daemon = shutil.which("tailscaled")
    if daemon and _ours(daemon):
        return (["tailscale", "--socket", TS_SOCK], "userspace")
    found = shutil.which("tailscale") or system_tailscale()
    if found:
        return ([found], "system")
    return (None, "missing")


def tailscale_download_hint():
    """The right static build to fetch. Every machine here needs its own."""
    return ("mkdir -p ~/.local/opt/tailscale\n"
            "curl -L https://pkgs.tailscale.com/stable/tailscale_%s_%s.tgz \\\n"
            "  | tar xz --strip-components=1 -C ~/.local/opt/tailscale\n"
            "ln -s ~/.local/opt/tailscale/tailscale{,d} ~/.local/bin/"
            % (latest_version(timeout=6) or FALLBACK_VERSION, _arch()))


# ---------------------------------------------------------------------------
# Which build the hint names
# ---------------------------------------------------------------------------
PKGS_INDEX = "https://pkgs.tailscale.com/stable/?mode=json"

# The fallback version when the index is unreachable; the one field that
# goes stale.
FALLBACK_VERSION = "1.102.3"


def _arch():
    import platform
    machine = platform.machine().lower()
    return {"x86_64": "amd64", "amd64": "amd64",
            "aarch64": "arm64", "arm64": "arm64"}.get(machine, "amd64")


def _is_version(v):
    """A version string, checked because it goes into a URL and a filename."""
    parts = (v or "").split(".")
    return (1 < len(parts) < 6 and len(v) < 32
            and all(p.isdigit() for p in parts))


def latest_version(timeout=15):
    """The version pkgs.tailscale.com serves today, or None when unreachable
    (not an error)."""
    import urllib.request
    try:
        with urllib.request.urlopen(PKGS_INDEX, timeout=timeout) as fh:
            got = json.loads(fh.read(1 << 20).decode("utf-8", "replace")) or {}
    except (OSError, ValueError):
        return None
    v = str((got or {}).get("TarballsVersion") or "").strip()
    return v if _is_version(v) else None


# ---------------------------------------------------------------------------
# Reachability: is the board actually reachable from the tailnet?
# ---------------------------------------------------------------------------
# A read-only check: it never starts tailscaled, never runs `tailscale up` and
# never re-publishes serve. `scripts/reachability.py` and `scripts/brew-upgrade.py`
# are the ones that repair.
TAILSCALE_APP = "/Applications/Tailscale.app"


def _probe_status(timeout):
    """`tailscale status --json` as (data, error), uncached and bounded."""
    prefix, _ = tailscale_cli()
    if not prefix:
        return None, "tailscale client not found"
    import subprocess
    try:
        p = subprocess.run(prefix + ["status", "--json"], stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, "tailscale status timed out"
    except OSError as exc:
        return None, "tailscale status failed: %s" % exc
    raw = p.stdout.decode("utf-8", "replace")
    start = raw.find("{")
    if start == -1:
        err = p.stderr.decode("utf-8", "replace").strip()
        if p.returncode == 0 and not err:
            # Exit 0 and no JSON: cannot tell (a stub or proxy). Not proof of
            # a stopped daemon, so do not claim one.
            return None, "tailscale status returned no JSON"
        return None, "tailscale status said: %s" % (err or "no JSON (exit %d)" % p.returncode)
    try:
        data = json.loads(raw[start:])
    except ValueError:
        return None, "tailscale status returned unreadable JSON"
    if not isinstance(data, dict):
        return None, "tailscale status returned no object"
    return data, None


def reachable(port=None, timeout=8):
    """Is this machine's board reachable over the tailnet right now?

    Returns a dict of facts, never raises:
        ok               True only when the tailnet is up, serve exposes the
                         board's port and the local board answers /health 200
        tailscale        "ok", "not-installed", "daemon-down", "not-running",
                         "not-logged-in", or "unknown"
        backend_state    tailscaled's BackendState, or None
        self_present     did `tailscale status --json` name this node
        serve_ok         does `tailscale serve status` expose 127.0.0.1:<port>
        serve_reason     why not ("not published", "serve status timed out", ...)
        board_ok         does http://127.0.0.1:<port>/health answer 200
        board_reason     why not ("connection refused", "timed out", "HTTP 502")
        port             the port checked
        reason           the first concrete failure reason, or None
        fix              the matching hint, or None
    """
    try:
        port = int(port if port is not None else paths.port())
    except (TypeError, ValueError):
        port = paths.port()
    r = {"ok": False, "port": port, "tailscale": "unknown", "backend_state": None,
         "self_present": False, "serve_ok": False, "serve_reason": None,
         "board_ok": False, "board_reason": None, "reason": None, "fix": None}
    prefix, kind = tailscale_cli()
    if not prefix:
        r["tailscale"] = "not-installed"
        r["reason"] = "tailscale client not found"
        r["fix"] = ("install Tailscale.app or `brew install tailscale`"
                    if platforms.is_mac() else
                    "install Tailscale from https://tailscale.com/download")
        r["board_reason"] = "not checked: tailscale is not installed"
        return r
    data, err = _probe_status(timeout)
    if data is None:
        low = (err or "").lower()
        r["tailscale"] = ("daemon-down" if "refused" in low
                          or "not respond" in low or "tailscaled" in low else "unknown")
        r["reason"] = err or "tailscale status failed"
        r["fix"] = ("start Tailscale.app (or launchd's tailscaled)"
                    if platforms.is_mac() else
                    "start the Tailscale service (tailscaled)")
        r["board_reason"] = "not checked: tailscale is not up"
        return r
    state = data.get("BackendState")
    r["backend_state"] = state
    r["self_present"] = bool(
        (data.get("Self") or {}).get("TailscaleIPs")
        or (data.get("Self") or {}).get("DNSName"))
    if state != "Running":
        r["tailscale"] = "not-logged-in" if state == "NeedsLogin" else "not-running"
        r["reason"] = ("tailscale is %s" % (state or "not Running"))
        r["fix"] = ("run `tailscale up` and sign in by hand" if state == "NeedsLogin"
                    else ("start Tailscale.app (or launchd's tailscaled)"
                          if platforms.is_mac() else
                          "start the Tailscale service (tailscaled)"))
        r["board_reason"] = "not checked: tailscale is not up"
        return r
    if not r["self_present"]:
        r["tailscale"] = "not-logged-in"
        r["reason"] = "tailscale is Running but this node is not on the tailnet"
        r["fix"] = "run `tailscale up` and sign in by hand"
        r["board_reason"] = "not checked: this node is not on the tailnet"
        return r
    r["tailscale"] = "ok"
    # serve
    import subprocess
    try:
        p = subprocess.run(prefix + ["serve", "status"], stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=min(timeout, 10))
        served = p.stdout.decode("utf-8", "replace")
        r["serve_ok"] = ("127.0.0.1:%d" % port) in served
        if not r["serve_ok"]:
            r["serve_reason"] = "tailscale serve does not expose 127.0.0.1:%d" % port
    except subprocess.TimeoutExpired:
        r["serve_reason"] = "tailscale serve status timed out"
    except OSError as exc:
        r["serve_reason"] = "tailscale serve status failed: %s" % exc
    # board /health
    import urllib.error
    import urllib.request
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/health" % port,
                                    timeout=min(timeout, 5)) as resp:
            r["board_ok"] = resp.status == 200
            if not r["board_ok"]:
                r["board_reason"] = "board /health answered HTTP %s" % resp.status
    except urllib.error.HTTPError as exc:
        r["board_reason"] = "board /health answered HTTP %s" % exc.code
    except OSError as exc:
        r["board_reason"] = "board %s" % (getattr(exc, "reason", None) or exc)
    if not r["serve_ok"]:
        r["reason"] = r["serve_reason"]
        r["fix"] = ("tailscale serve --bg --https=443 http://127.0.0.1:%d" % port)
    elif not r["board_ok"]:
        r["reason"] = r["board_reason"]
        if platforms.is_mac():
            r["fix"] = "launchctl kickstart -k gui/%d/tutor-board" % os.getuid()
        else:
            r["fix"] = "start the board server on this machine"
    r["ok"] = bool(r["tailscale"] == "ok" and r["serve_ok"] and r["board_ok"])
    return r


def short_reason(info):
    """One plain-English line for `reachable`'s failure, or None when ok."""
    if not info or info.get("ok"):
        return None
    bits = []
    if info.get("reason"):
        bits.append(info["reason"])
    if info.get("serve_ok") and info.get("board_ok") is False and info.get("board_reason") \
            and info.get("reason") != info.get("board_reason"):
        bits.append(info["board_reason"])
    if info.get("fix"):
        bits.append("fix: " + info["fix"])
    return "; ".join(bits) or "unreachable"
