#!/usr/bin/env python3
"""Reachability: tailscale up, serve exposing the board, local /health 200.

    python3 test/reachability.py

No live tailnet is touched. The helper (`tailscale.reachable`) is called with
mocked status/serve/health; `board status` and `board doctor --dry` run with
shim `tailscale` and a stub board server (or a dead port) and with
BOARD_NO_TAILNET set; the guard (`scripts/reachability.py`) runs with shim
`tailscale`, `open`, `launchctl` and `curl` that only log their argv; the
LaunchAgent plist and `install.sh` assertions are read, not loaded.

  - reachable() returns structured facts, ok only when all three legs pass,
    and handles missing binary, stopped daemon, NeedsLogin, timeout cleanly.
  - `board status` prints a present-tense `reachable:` line, and
    `board doctor --dry` prints it and exits 1 when unreachable.
  - `scripts/reachability.py` starts Tailscale.app, re-asserts serve, and
    kickstarts tutor-board, never `tailscale up` or a login, and logs.
  - `install.sh` renders tutor-reachability.plist; `brew-upgrade.py` detects
    a down daemon and a missing serve.
"""

import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import plistlib
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ATLAS = os.path.dirname(ROOT)
sys.path.insert(0, ROOT)

box = tempfile.mkdtemp(prefix="tutor-reach-")
os.environ["BOARD_STATE_DIR"] = os.path.join(box, "state")
os.environ.setdefault("BOARD_NO_TAILNET", "1")
from tutorboard import paths                                     # noqa: E402
from tutorboard.net import tailscale                             # noqa: E402

fails = []


def check(name, cond, detail=""):
    if cond:
        print("ok   " + name)
    else:
        fails.append(name)
        print("FAIL " + name + (("\n       " + str(detail)[:1500]) if detail else ""))


EXE = stat.S_IRWXU


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    if mode:
        os.chmod(path, mode)


def read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


# ---------------------------------------------------------------------------
# 1. reachable() with mocked CLI and health
# ---------------------------------------------------------------------------
class _Health(BaseHTTPRequestHandler):
    def do_GET(self):
        code = 200 if self.path == "/health" else 404
        self.send_response(code)
        self.end_headers()

    def log_message(self, *a):
        pass


srv = HTTPServer(("127.0.0.1", 0), _Health)
threading.Thread(target=srv.serve_forever, daemon=True).start()
PORT = srv.server_port

SHIMS = os.path.join(box, "shims")
BIN = os.path.join(box, "bin")
CALLS = os.path.join(box, "calls.log")
STATE = os.path.join(box, "state")
TS_MODE = os.path.join(box, "ts-mode")
OPEN_MARK = os.path.join(box, "tailscale-app-started")
LOG = 'echo "$(basename "$0") $*" >>"$REACH_CALLS"\n'

SHIM_TS = r"""#!/bin/bash
echo "tailscale $*" >>"$REACH_CALLS"
mode=ok
if [ -f "$REACH_TS_MODE" ]; then mode=$(head -n 1 "$REACH_TS_MODE" 2>/dev/null); fi
[ -z "$mode" ] && mode=ok
# open -a Tailscale (the only way the guard starts the desktop app in a test)
# makes the shim report a running backend, as the real app would.
if [ -f "$REACH_OPEN_MARK" ]; then mode=ok; fi
if [ "$mode" = noserve ] && [ -n "$REACH_PORT" ] && [ "${REACH_PORT}" != "${REACH_WANT:-$REACH_PORT}" ]; then mode=noserve; fi
case "$1 $2" in
  "status --json")
    case "$mode" in
      ok|noserve) echo '{"BackendState":"Running","Self":{"TailscaleIPs":["100.64.0.1"],"DNSName":"board.tail.net"}}' ;;
      stopped) echo '{"BackendState":"Stopped"}' ;;
      login) echo '{"BackendState":"NeedsLogin"}' ;;
      refused) echo "failed to connect to local tailscaled" >&2; exit 1 ;;
      hang) sleep 30 ;;
      *) exit 1 ;;
    esac ;;
  "serve status")
    case "$mode" in
      noserve) echo "No serve config" ;;
      *) echo "|-- / proxy http://127.0.0.1:${REACH_PORT:-8778}" ;;
    esac ;;
  "serve --bg") echo "serve asserted" ;;
esac
exit 0
"""
open(os.path.join(box, "shim-tailscale"), "w").write(SHIM_TS)
write(os.path.join(SHIMS, "tailscale"), SHIM_TS, EXE)
write(os.path.join(BIN, "tailscale"), SHIM_TS, EXE)
# open -a Tailscale marks the app as started; it logs and touches the mark.
write(os.path.join(SHIMS, "open"), "#!/bin/bash\n" + LOG
      + 'touch "$REACH_OPEN_MARK"\nexit 0\n', EXE)
write(os.path.join(SHIMS, "launchctl"), "#!/bin/bash\n" + LOG + "exit 0\n", EXE)
write(os.path.join(SHIMS, "curl"), "#!/bin/bash\n" + LOG + "printf 200\n", EXE)

SAVED_PATH = os.environ.get("PATH", "")
os.environ["PATH"] = SHIMS + os.pathsep + SAVED_PATH
os.environ["REACH_CALLS"] = CALLS
os.environ["REACH_OPEN_MARK"] = OPEN_MARK
os.environ["REACH_TS_MODE"] = TS_MODE
os.environ["REACH_PORT"] = str(PORT)


def ts_mode(m):
    write(TS_MODE, m)


def calls(tool=None):
    out = [l for l in read(CALLS).splitlines() if l.strip()]
    return [l for l in out if tool is None or l.split(" ", 1)[0] == tool]


def reset():
    open(CALLS, "w").close()
    if os.path.exists(OPEN_MARK):
        os.remove(OPEN_MARK)


# Force the helper to use our shim tailscale as a "system" install: no
# userspace socket, and _ours() false because SHIMS is outside HOME's real
# prefix only if HOME differs. Point system_tailscale at the shim via PATH.
tailscale.TS_SOCK = os.path.join(box, "no-sock")
_saved_system = tailscale.system_tailscale
tailscale.system_tailscale = lambda: os.path.join(SHIMS, "tailscale")

# ok: Running, linked, serve exposes PORT, /health 200
ts_mode("ok")
r = tailscale.reachable(port=PORT, timeout=3)
check("reachable(): ok when Running, linked, serve exposes the port and /health is 200",
      r["ok"] is True and r["tailscale"] == "ok" and r["backend_state"] == "Running"
      and r["self_present"] is True and r["serve_ok"] is True
      and r["board_ok"] is True and r["reason"] is None, r)

# serve missing
ts_mode("noserve")
r = tailscale.reachable(port=PORT, timeout=3)
check("reachable(): serve missing names the reason and the serve fix hint",
      r["ok"] is False and r["tailscale"] == "ok" and r["serve_ok"] is False
      and r["board_ok"] is True and "serve" in (r["reason"] or "")
      and "tailscale serve --bg --https=443 http://127.0.0.1:%d" % PORT in (r["fix"] or ""),
      r)

# local board down: dead port, serve naming it
dead_port = 1
os.environ["PATH"] = os.path.join(BIN, os.pathsep) + SAVED_PATH
write(os.path.join(BIN, "tailscale"), "#!/bin/bash\n" + LOG + """\
echo "tailscale $*" >>"$REACH_CALLS"
case "$1 $2" in
  "status --json") echo '{"BackendState":"Running","Self":{"TailscaleIPs":["100.64.0.1"]}}' ;;
  "serve status") echo "|-- / proxy http://127.0.0.1:%d" ;;
esac
exit 0
""" % dead_port, EXE)
r = tailscale.reachable(port=dead_port, timeout=3)
check("reachable(): tailnet up but local board down names /health and kickstart hint",
      r["ok"] is False and r["tailscale"] == "ok" and r["serve_ok"] is True
      and r["board_ok"] is False and r["board_reason"]
      and "launchctl kickstart -k gui/%d/tutor-board" % os.getuid() in (r["fix"] or ""),
      r)
os.environ["PATH"] = SHIMS + os.pathsep + SAVED_PATH

# stopped backend
ts_mode("stopped")
r = tailscale.reachable(port=PORT, timeout=3)
check("reachable(): BackendState Stopped is not ok and is named",
      r["ok"] is False and r["tailscale"] == "not-running"
      and r["backend_state"] == "Stopped" and "Stopped" in (r["reason"] or ""), r)

# NeedsLogin
ts_mode("login")
r = tailscale.reachable(port=PORT, timeout=3)
check("reachable(): NeedsLogin says so with a manual tailscale up hint",
      r["ok"] is False and r["tailscale"] == "not-logged-in"
      and "tailscale up" in (r["fix"] or ""), r)

# daemon refused
ts_mode("refused")
r = tailscale.reachable(port=PORT, timeout=3)
check("reachable(): a refused daemon is daemon-down, with a start hint",
      r["ok"] is False and r["tailscale"] == "daemon-down"
      and "Tailscale" in (r["fix"] or ""), r)

# timeout is bounded and clean
ts_mode("hang")
t0 = time.time()
r = tailscale.reachable(port=PORT, timeout=1)
check("reachable(): a hanging status is cut at the timeout without raising",
      r["ok"] is False and time.time() - t0 < 8, (r, time.time() - t0))
ts_mode("ok")

# missing binary never raises
_shim_path = os.environ["PATH"]
os.environ["PATH"] = os.path.join(box, "empty-path")
tailscale.system_tailscale = lambda: None
r = tailscale.reachable(port=PORT, timeout=3)
os.environ["PATH"] = _shim_path
tailscale.system_tailscale = lambda: os.path.join(SHIMS, "tailscale")
check("reachable(): a missing tailscale client is not-installed, never raises",
      r["ok"] is False and r["tailscale"] == "not-installed"
      and r["reason"] == "tailscale client not found", r)

# ---------------------------------------------------------------------------
# 2. board status / doctor --dry reachable line and doctor exit 1
# ---------------------------------------------------------------------------
loader = importlib.machinery.SourceFileLoader("boardcli_reach",
                                              os.path.join(ROOT, "bin", "board"))
spec = importlib.util.spec_from_loader("boardcli_reach", loader)
board = importlib.util.module_from_spec(spec)
loader.exec_module(board)

ts_mode("noserve")
os.environ.pop("BOARD_NO_TAILNET", None)
out = io.StringIO()
with contextlib.redirect_stdout(out):
    board.cmd_status(None, [])
text = out.getvalue()
check("`board status` keeps the server line and adds reachable: with reason and hint",
      "server:" in text and "reachable: NO" in text and "serve" in text
      and "tailscale serve --bg --https=443" in text, text)
_rc_out = io.StringIO()
with contextlib.redirect_stdout(_rc_out):
    try:
        _rc = board.cmd_status(None, [])
    except SystemExit as _exc:
        _rc = _exc.code
check("`board status` exits nonzero when the board is unreachable",
      _rc not in (0, None), _rc)

base = {k: v for k, v in os.environ.items()}
env = dict(base, XDG_CONFIG_HOME=os.path.join(box, "xdg"), BOARD_STATE_DIR=STATE,
           PATH=SHIMS + os.pathsep + SAVED_PATH, REACH_CALLS=CALLS,
           REACH_TS_MODE=TS_MODE, REACH_PORT=str(PORT), REACH_OPEN_MARK=OPEN_MARK)
env.pop("BOARD_NO_TAILNET", None)
env.pop("TUTORBOARD_TURN", None)
write(os.path.join(box, "xdg", "tutor-board", "config.json"),
      json.dumps({"port": PORT}) + "\n")
# Save a doctor run: doctor --dry needs the full machine; run machine_check
# through a subprocess with the config's port = PORT and a running tailnet.
ts_mode("ok")
p = subprocess.run([sys.executable, os.path.join(ROOT, "bin", "board"),
                    "status"], env=env, stdout=subprocess.PIPE,
                   stderr=subprocess.STDOUT, universal_newlines=True, timeout=60)
check("`board status` subprocess on a reachable tailnet prints reachable: yes and exits 0",
      "reachable: yes" in p.stdout and p.returncode == 0, (p.returncode, p.stdout))

ts_mode("noserve")
p = subprocess.run([sys.executable, os.path.join(ROOT, "bin", "board"),
                    "status"], env=env, stdout=subprocess.PIPE,
                   stderr=subprocess.STDOUT, universal_newlines=True, timeout=60)
check("`board status` subprocess on a broken serve prints reachable: NO, the fix, and exits 1",
      "reachable: NO" in p.stdout and "tailscale serve --bg --https=443" in p.stdout
      and p.returncode == 1,
      (p.returncode, p.stdout))

# doctor --dry exit 1 when unreachable: exercise machine_check directly with
# the tailnet mocked to noserve, and call cmd_doctor's machine_check gate via
# a subprocess (`board doctor --dry` returns nonzero when machine_check is bool False).
ts_mode("noserve")
p = subprocess.run([sys.executable, os.path.join(ROOT, "bin", "board"),
                    "doctor", "--dry"], env=env, stdout=subprocess.PIPE,
                   stderr=subprocess.STDOUT, universal_newlines=True, timeout=180)
check("`board doctor --dry` prints a reachable: line and exits 1 when unreachable",
      "reachable: NO" in p.stdout and p.returncode == 1,
      (p.returncode, p.stdout[-700:]))

# BOARD_NO_TAILNET set: status never touches tailscale (shim call log stays empty)
env2 = dict(env, BOARD_NO_TAILNET="1")
reset()
p = subprocess.run([sys.executable, os.path.join(ROOT, "bin", "board"),
                    "status"], env=env2, stdout=subprocess.PIPE,
                   stderr=subprocess.STDOUT, universal_newlines=True, timeout=60)
check("BOARD_NO_TAILNET keeps status off the live tailnet (server line alone, no tailscale calls), "
      "exiting 0 only when the local server answers",
      p.stdout.startswith("server:  ") and len(p.stdout.strip().splitlines()) == 1
      and not calls("tailscale")
      and p.returncode == (0 if "server:  up" in p.stdout else 1),
      (p.returncode, p.stdout, calls()))

# ---------------------------------------------------------------------------
# 3. guard script: shims log, never tailscale up
# ---------------------------------------------------------------------------
GUARD = os.path.join(ROOT, "scripts", "reachability.py")
g_state = os.path.join(box, "guard-state")
g_log = os.path.join(g_state, "reachability.log")


def guard(mode, port=PORT):
    ts_mode(mode)
    reset()
    if os.path.exists(g_log):
        os.remove(g_log)
    e = dict(env, BOARD_STATE_DIR=g_state, REACH_OPEN_MARK=OPEN_MARK,
             REACH_TEST_OPEN=os.path.join(SHIMS, "open"),
             PATH=SHIMS + os.pathsep + SAVED_PATH)
    e.pop("BOARD_NO_TAILNET", None)
    p = subprocess.run([sys.executable, GUARD, "--once", "--port", str(port),
                        "--timeout", "2"], env=e, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, universal_newlines=True,
                       timeout=120)
    return p.returncode, p.stdout, calls()


# ok: nothing done, logs ok
code, out, c = guard("ok")
check("guard: when reachable, logs ok, runs no open/serve/kickstart, exits 0",
      code == 0 and "ok: reachable" in read(g_log) and not calls("open")
      and not calls("launchctl") and not calls("tailscale serve --bg"), (code, out, c))

# backend stopped: opens Tailscale.app, never tailscale up
os.remove(g_log) if os.path.exists(g_log) else None
code, out, c = guard("stopped")
check("guard: a stopped backend starts Tailscale.app, never tailscale up, logs, exits 0",
      code == 0 and calls("open") and "open -a Tailscale -g" in calls("open")[0]
      and not any(" up" in l for l in calls("tailscale"))
      and "repair: started Tailscale.app" in read(g_log), (code, c, read(g_log)))

# daemon refused: same start, never login
code, out, c = guard("refused")
check("guard: a refused daemon starts Tailscale.app and never logs in",
      code == 0 and calls("open") and not any(" up" in l for l in calls("tailscale")),
      (code, c))

# NeedsLogin: no automatic login, logs needs a person
code, out, c = guard("login")
check("guard: NeedsLogin never runs tailscale up, logs that a person must sign in",
      code == 0 and not any(" up" in l for l in calls("tailscale"))
      and "tailscale up` by hand" in read(g_log), (code, c, read(g_log)))

# serve missing: re-asserts serve --bg, no board kickstart (board is up)
open(CALLS, "w").close()
code, out, c = guard("noserve")
check("guard: missing serve re-asserts `tailscale serve --bg --https=443 http://127.0.0.1:<port>`",
      code == 0 and any(l.startswith("tailscale serve --bg --https=443 http://127.0.0.1:%d" % PORT)
                        for l in calls("tailscale"))
      and "repair: re-asserted tailscale serve" in read(g_log), (code, c))

# board down (dead port, serve matches dead port): kickstarts tutor-board
write(os.path.join(SHIMS, "tailscale"), "#!/bin/bash\n" + LOG + """\
case "$1 $2" in
  "status --json") echo '{"BackendState":"Running","Self":{"TailscaleIPs":["100.64.0.1"]}}' ;;
  "serve status") echo "|-- / proxy http://127.0.0.1:1" ;;
esac
exit 0
""", EXE)
open(CALLS, "w").close()
e = dict(env, BOARD_STATE_DIR=g_state, REACH_OPEN_MARK=OPEN_MARK,
         REACH_TEST_OPEN=os.path.join(SHIMS, "open"),
         PATH=SHIMS + os.pathsep + SAVED_PATH)
e.pop("BOARD_NO_TAILNET", None)
p = subprocess.run([sys.executable, GUARD, "--once", "--port", "1", "--timeout", "2"],
                   env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                   universal_newlines=True, timeout=120)
check("guard: local board down kickstarts gui/<uid>/tutor-board on macOS and logs",
      p.returncode == 0
      and ("launchctl kickstart -k gui/%d/tutor-board" % os.getuid() in calls("launchctl")
           if sys.platform == "darwin" else not calls("launchctl"))
      and "kickstarted gui/%d/tutor-board" % os.getuid() in read(g_log),
      (p.returncode, calls(), read(g_log)))
# restore general shim
write(os.path.join(SHIMS, "tailscale"), "#!/bin/bash\n" + LOG + """\
mode="$(cat "$REACH_TS_MODE" 2>/dev/null || echo ok)"
case "$1 $2" in
  "status --json")
    case "$mode" in
      ok) echo '{"BackendState":"Running","Self":{"TailscaleIPs":["100.64.0.1"],"DNSName":"board.tail.net"}}' ;;
      stopped) echo '{"BackendState":"Stopped"}' ;;
      login) echo '{"BackendState":"NeedsLogin"}' ;;
      refused) echo "failed to connect to local tailscaled" >&2; exit 1 ;;
      *) exit 1 ;;
    esac ;;
  "serve status") echo "|-- / proxy http://127.0.0.1:${REACH_PORT:-8778}" ;;
esac
exit 0
""", EXE)

# missing binary: the guard is clean, exits 0, and runs no tailscale up
_reset_path = os.environ.get("PATH", "")
_nobin = os.path.join(box, "no-tailscale-bin")
os.makedirs(_nobin, exist_ok=True)
for _tool in ("open", "launchctl", "sleep", "basename", "head", "ps", "mkdir",
              "dirname", "uname", "sed", "grep", "cat"):
    _real = shutil.which(_tool, path=_reset_path)
    if _real:
        try:
            os.symlink(_real, os.path.join(_nobin, _tool))
        except FileExistsError:
            pass
write(os.path.join(_nobin, "tailscale"),
      "#!/bin/bash\necho \"tailscale $*\" >>\"$REACH_CALLS\"\n"
      "exit 127\n", EXE)
reset()
_probe = subprocess.run(
    [sys.executable, "-c",
     "import sys; sys.path.insert(0, %r); from tutorboard.net import tailscale; "
     "print(tailscale.tailscale_cli())" % ROOT],
    env=dict(env, PATH=_nobin + os.pathsep + "/usr/bin:/bin"), stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT, universal_newlines=True, timeout=60)
_e = dict(env, PATH=_nobin + os.pathsep + "/usr/bin:/bin",
          BOARD_STATE_DIR=g_state, REACH_CALLS=CALLS,
          XDG_CONFIG_HOME=os.path.join(box, "xdg-empty"))
_e.pop("BOARD_NO_TAILNET", None)
if os.path.exists(g_log):
    os.remove(g_log)
p = subprocess.run([sys.executable, GUARD, "--once", "--port", str(PORT),
                    "--timeout", "2"], env=_e, stdout=subprocess.PIPE,
                   stderr=subprocess.STDOUT, universal_newlines=True, timeout=60)
check("guard: a missing tailscale binary logs and exits 0 without raising",
      p.returncode == 0 and "unreachable:" in read(g_log)
      and "Traceback" not in p.stdout and "Traceback" not in read(g_log)
      and not any(" up" in l for l in calls("tailscale")),
      (p.returncode, p.stdout[-400:], _probe.stdout))

# hanging status: the guard's timeout cuts it and exits 0
code, out, c = guard("hang", port=PORT)
check("guard: a hanging tailscale status is cut at the timeout and exits 0",
      code == 0 and "unreachable" in read(g_log), (code, out[-300:]))

# BOARD_NO_TAILNET: guard is a no-op
reset()
e = dict(env, BOARD_STATE_DIR=g_state, BOARD_NO_TAILNET="1")
p = subprocess.run([sys.executable, GUARD, "--once", "--port", str(PORT)], env=e,
                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                   universal_newlines=True, timeout=60)
check("guard: BOARD_NO_TAILNET is a logged no-op with no tailscale/open/launchctl calls",
      p.returncode == 0 and "skipped: BOARD_NO_TAILNET" in p.stdout
      and not calls(), (p.stdout, calls()))

# port is validated: a garbage --port falls back to paths.port, never injected
code, out, c = guard("ok", port="1; rm -rf /")
check("guard: a non-integer port is rejected and falls back, no command injection",
      code == 0 and not any("rm" in l for l in c), c)

# ---------------------------------------------------------------------------
# 4. plist / install assertions
# ---------------------------------------------------------------------------
TPL = os.path.join(ROOT, "scripts", "launchd", "tutor-reachability.plist")
lint = subprocess.run(["plutil", "-lint", TPL], stdout=subprocess.PIPE,
                      stderr=subprocess.STDOUT, universal_newlines=True)
check("tutor-reachability.plist passes plutil -lint", lint.returncode == 0, lint.stdout)
p = subprocess.run(["bash", os.path.join(ROOT, "install.sh"), "--plist-reachability"],
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
try:
    job = plistlib.loads(p.stdout)
except Exception:                                            # noqa: BLE001
    job = {}
args = job.get("ProgramArguments") or [""]
envs = job.get("EnvironmentVariables") or {}
home = os.path.expanduser("~")
check("rendered guard plist: Label tutor-reachability, RunAtLoad, StartInterval 60, "
      "KeepAlive false",
      job.get("Label") == "tutor-reachability" and job.get("RunAtLoad") is True
      and isinstance(job.get("StartInterval"), int) and job.get("StartInterval") == 60
      and job.get("KeepAlive") in (False, None), job)
check("its argv is an absolute python and this tree's reachability.py",
      os.path.isabs(args[0]) and os.access(args[0], os.X_OK)
      and args[1:] == [os.path.join(ROOT, "scripts", "reachability.py")], args)
tlog = os.path.join(home, ".local", "state", "tutor-board", "reachability.log")
check("its logs live under ~/.local/state/tutor-board",
      job.get("StandardOutPath") == tlog and job.get("StandardErrorPath") == tlog, job)
check("its PATH matches the tutor-board plist's PATH (same AGENT_PATH)",
      envs.get("PATH", "").split(":")[:4]
      == ["%s/.local/bin" % home, "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"]
      and "/opt/homebrew/bin" in envs.get("PATH", "").split(":"), envs)
inst = read(os.path.join(ROOT, "install.sh"))
check("install.sh renders and loads tutor-reachability alongside tutor-board",
      "tutor-reachability.plist" in inst and 'RLABEL="tutor-reachability"' in inst
      and "render_reachability_plist" in inst)
_guard_src = read(GUARD)
_guard_calls = [l for l in _guard_src.splitlines()
                if "_run(" in l or "subprocess" in l]
check("the guard never calls tailscale up or login",
      '"up"' not in _guard_src and "'up'" not in _guard_src
      and '"login"' not in _guard_src and "'login'" not in _guard_src
      and "tailscale up" not in "\n".join(_guard_calls)
      and "_assert_serve" in _guard_src and '"--bg"' in _guard_src,
      _guard_calls)

# ---------------------------------------------------------------------------
# 5. brew-upgrade probe: daemon down / not Running / serve missing
# ---------------------------------------------------------------------------
bu = os.path.join(ATLAS, "scripts", "brew-upgrade.py")
if os.path.exists(bu):
    bdir = os.path.join(box, "brobe")
    os.makedirs(bdir, exist_ok=True)
    probe_ts = os.path.join(bdir, "tailscale")
    write(probe_ts, "#!/bin/bash\n" + LOG + """\
mode="$(cat "$REACH_TS_MODE" 2>/dev/null || echo ok)"
case "$1 $2" in
  "status --json")
    case "$mode" in
      ok) echo '{"BackendState":"Running","Self":{"TailscaleIPs":["100.64.0.1"]}}' ;;
      stopped) echo '{"BackendState":"Stopped"}' ;;
      refused) echo "failed to connect to local tailscaled" >&2; exit 1 ;;
    esac ;;
  "serve status") echo "|-- / proxy http://127.0.0.1:${REACH_PORT}" ;;
esac
exit 0
""", EXE)
    os.makedirs(os.path.join(bdir, "xbin"), exist_ok=True)
    os.symlink(probe_ts, os.path.join(bdir, "xbin", "tailscale"))
    e = dict(env, PATH=os.path.join(bdir, "xbin") + os.pathsep + SAVED_PATH,
             XDG_CONFIG_HOME=os.path.join(bdir, "xdg"),
             BOARD_STATE_DIR=os.path.join(bdir, "state"),
             HOOK_CALLS=CALLS, REACH_CALLS=CALLS)
    write(os.path.join(bdir, "xdg", "tutor-board", "config.json"),
          json.dumps({"port": PORT}) + "\n")
    # probe board_serve via brew-upgrade's `repair --dry-run` (status reports)
    ts_mode("refused")
    reset()
    p = subprocess.run(["/usr/bin/python3", bu, "repair", "--dry-run"], env=e,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       universal_newlines=True, timeout=120, cwd=ATLAS)
    check("brew-upgrade probe detects a down tailscale daemon as a problem",
          "tailscale" in p.stdout and "daemon" in p.stdout, p.stdout)
    ts_mode("stopped")
    reset()
    p = subprocess.run(["/usr/bin/python3", bu, "repair", "--dry-run"], env=e,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       universal_newlines=True, timeout=120, cwd=ATLAS)
    check("brew-upgrade probe detects tailscale not Running as a problem",
          "not Running" in p.stdout or "Stopped" in p.stdout, p.stdout)
    ts_mode("ok")
    write(probe_ts, "#!/bin/bash\n" + LOG + """\
mode="$(cat "$REACH_TS_MODE" 2>/dev/null || echo ok)"
case "$1 $2" in
  "status --json") echo '{"BackendState":"Running","Self":{"TailscaleIPs":["100.64.0.1"]}}' ;;
  "serve status") echo "No serve config" ;;
esac
exit 0
""", EXE)
    reset()
    p = subprocess.run(["/usr/bin/python3", bu, "repair", "--dry-run"], env=e,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       universal_newlines=True, timeout=120, cwd=ATLAS)
    check("brew-upgrade probe detects missing tailscale serve as a problem",
          "does not serve the board" in p.stdout, p.stdout)
else:
    print("SKIP brew-upgrade.py not found beside board/")

srv.shutdown()
shutil.rmtree(box, ignore_errors=True)
if fails:
    print("%d FAILURES" % len(fails))
    sys.exit(1)
print("the board is reachable over the tailnet, or says exactly why not, and nothing strands it")
