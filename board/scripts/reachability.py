#!/usr/bin/env python3
"""reachability.py -- periodic guard keeping the board reachable on the tailnet.

    python3 board/scripts/reachability.py [--once] [--port N] [--timeout N]

One check, up to three small repairs, then exit 0. Run every 60 seconds by the
`tutor-reachability` LaunchAgent (board/install.sh); setup-mac.sh checks the
same conditions inline. It is safe to run by hand.

What it does, in order:

  1. Tailscale daemon/backend down: start the Tailscale GUI app if it is
     installed (`open -a Tailscale`). Never `tailscale up`, never a login.
  2. Tailscale up but `tailscale serve` missing or not exposing the board's
     port: re-assert `tailscale serve --bg --https=443 http://127.0.0.1:<port>`
     (the same command scripts/setup-mac.sh uses).
  3. Local board /health down: `launchctl kickstart -k gui/<uid>/tutor-board`
     on macOS only.

Every meaningful line goes to ~/.local/state/tutor-board/reachability.log
(and stdout/stderr, which launchd sends to the same file). No secrets, no
user- or model-controlled strings: the port is validated as an int, commands
come from a fixed list or the resolved Tailscale CLI.

`BOARD_NO_TAILNET=1` in the environment turns this into a no-op that logs one
line, so tests and CI never touch the live tailnet.
"""

import argparse
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))
BOARD = os.path.dirname(HERE)
if BOARD not in sys.path:
    sys.path.insert(0, BOARD)

from tutorboard import paths, platforms         # noqa: E402
from tutorboard.net import tailscale            # noqa: E402

TS_APP = getattr(tailscale, "TAILSCALE_APP", "/Applications/Tailscale.app")
STATE_DIR = platforms.safe_abs_path(os.environ.get("BOARD_STATE_DIR")) or paths.STATE_DIR
LOG = os.path.join(STATE_DIR, "reachability.log")


def log(msg):
    line = "[%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line, flush=True)
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def _run(argv, timeout=20):
    """Run a fixed argv; True on exit 0. Never raises."""
    try:
        p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           stdin=subprocess.DEVNULL, timeout=timeout)
        return p.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _valid_port(port):
    try:
        port = int(port)
    except (TypeError, ValueError):
        return paths.port()
    return port if 0 < port < 65536 else paths.port()


def _start_tailscale_app():
    """Start Tailscale.app if it is there. Never `tailscale up`.

    `REACH_TEST_OPEN` (a test-only shim path) stands in for `open`, so a test
    never launches the real desktop app."""
    if not platforms.is_mac():
        return False
    shim = os.environ.get("REACH_TEST_OPEN") or ""
    if shim and os.path.isfile(shim) and os.access(shim, os.X_OK):
        return _run([shim, "-a", "Tailscale", "-g"], timeout=10)
    if not (os.path.isdir(TS_APP) and os.path.realpath(TS_APP) == TS_APP):
        return False
    if _run(["/usr/bin/open", "-a", "Tailscale", "-g"], timeout=10):
        return True
    return _run(["open", "-a", "Tailscale", "-g"], timeout=10)


def _assert_serve(port):
    """Re-publish the board's HTTP port over HTTPS, the same command
    scripts/setup-mac.sh runs."""
    prefix, _ = tailscale.tailscale_cli()
    if not prefix:
        return False
    return _run(prefix + ["serve", "--bg", "--https=443",
                          "http://127.0.0.1:%d" % port], timeout=25)


def _kickstart_board():
    """Restart the board's LaunchAgent, on macOS with a user session only."""
    if not platforms.is_mac():
        return False
    uid = os.getuid()
    return _run(["launchctl", "kickstart", "-k", "gui/%d/tutor-board" % uid], timeout=15)


def once(port, timeout=8):
    """Check once, repair what is safe, log. Always returns 0."""
    port = _valid_port(port)
    if os.environ.get("BOARD_NO_TAILNET"):
        log("skipped: BOARD_NO_TAILNET is set")
        return 0
    if not platforms.is_mac():
        log("skipped: the tailnet reachability guard is a macOS convenience")
        return 0
    info = tailscale.reachable(port=port, timeout=timeout)
    if info.get("ok"):
        log("ok: reachable (tailscale %s, serve on %d, board healthy)"
            % (info.get("backend_state") or "Running", port))
        return 0
    log("unreachable: %s" % tailscale.short_reason(info))
    ts_state = info.get("tailscale")
    # 1. daemon or backend down: start Tailscale.app, never login. A CLI with
    # no JSON at all is "unknown": not proof of down, so do not start anything
    # for it (and test shims that answer exit 0 with nothing do not flap).
    if ts_state in ("daemon-down", "not-running"):
        if _start_tailscale_app():
            log("repair: started Tailscale.app")
        else:
            log("cannot repair: Tailscale.app not found at %s" % TS_APP)
        # Give the daemon a bounded moment before deciding about serve.
        for _ in range(10):
            time.sleep(1)
            info = tailscale.reachable(port=port, timeout=timeout)
            if info.get("ok") or info.get("tailscale") == "ok":
                break
        if info.get("ok"):
            log("recovered: reachable after starting Tailscale")
            return 0
        if info.get("tailscale") in ("not-logged-in",):
            log("needs a person: tailscale needs login; run `tailscale up` by hand")
            return 0
    if info.get("tailscale") == "not-logged-in":
        log("needs a person: tailscale is not logged in; run `tailscale up` by hand")
        return 0
    if info.get("tailscale") == "not-installed":
        log("cannot repair: tailscale is not installed")
        return 0
    # 2. tailscale up, serve missing or wrong
    if info.get("tailscale") == "ok" and not info.get("serve_ok"):
        if _assert_serve(port):
            log("repair: re-asserted tailscale serve http://127.0.0.1:%d" % port)
        else:
            log("repair failed: tailscale serve http://127.0.0.1:%d" % port)
    # 3. local board down
    if info.get("tailscale") == "ok" and not info.get("board_ok"):
        if _kickstart_board():
            log("repair: kickstarted gui/%d/tutor-board" % os.getuid())
        else:
            log("repair failed: launchctl kickstart gui/%d/tutor-board" % os.getuid())
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="keep the board reachable on the tailnet")
    ap.add_argument("--port", default=None)
    ap.add_argument("--timeout", type=int, default=8)
    ap.add_argument("--once", action="store_true", help="run one check (the default; launchd repeats it)")
    ap.add_argument("--loop", action="store_true", help="run every 60s until interrupted")
    args = ap.parse_args(argv)
    port = _valid_port(args.port if args.port is not None else paths.port())
    if args.loop and not args.once:
        # Optional foreground loop for a manual run: check every 60 seconds.
        while True:
            once(port, timeout=max(1, min(args.timeout, 15)))
            time.sleep(60)
    return once(port, timeout=max(1, min(args.timeout, 15)))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:                                   # noqa: BLE001
        log("error: %s" % exc)
        sys.exit(0)
