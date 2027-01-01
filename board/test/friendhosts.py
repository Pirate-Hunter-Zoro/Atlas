#!/usr/bin/env python3
"""A friend hosts their own board on Windows, Linux or macOS.

    python3 board/test/friendhosts.py

What the checks cover, on synthetic homes and repositories only:

  * SETUP TWICE on a fresh synthetic home with no ai-config and no Tailscale
    login, for TUTORBOARD_PLATFORM=darwin, linux and win32: both runs exit 0,
    the first reports no problems, the second changes nothing in the home
    (a content/mtime snapshot) and says it is up to date; ai-config,
    Tailscale, launchd, brew, Azure and Homebrew are never problems.
  * DOCTOR --dry and STATUS pass on the same fresh synthetic home for each
    platform, with a minimal PATH holding only python/git (and, on darwin,
    the TeX and speech tools the Mac product requires).
  * A FORK WITH UPSTREAM advances main: origin is the friend's fork, upstream
    the owner's repository; gitops.pull and `board pull` bring main to
    upstream's tip, push it to the fork as a fast-forward, make a same-tip
    fork a silent no-op, and never push a session branch.
  * WINDOWS-LIKE RUNTIME SANITY under TUTORBOARD_PLATFORM=win32: home_dir,
    git_env (no /bin/false), file locking, machine node name, keys mode
    acceptance, and every platform helper.
  * STATIC checks: .github/workflows/windows.yml exists and runs setup,
    doctor, status and core tests on windows-latest; no script or product
    code presents the owner's URL as the only clone; setup treats ai-config
    as optional and writes board.cmd on Windows.
"""

import hashlib
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ATLAS = os.path.dirname(ROOT)
BOARD = os.path.join(ROOT, "bin", "board")
sys.path.insert(0, ROOT)

from tutorboard import gitops, keys, machine, paths, platforms, setupcmd  # noqa: E402
from tutorboard import sync                                         # noqa: E402
from tutorboard.agents import recipes                            # noqa: E402
from tutorboard.runner import turn as runturn                    # noqa: E402

fails = []


def check(name, cond, detail=""):
    if cond:
        print("ok   " + name)
    else:
        fails.append(name)
        print("FAIL " + name + (("\n       " + str(detail)[:2000]) if detail else ""))


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


base = tempfile.mkdtemp(prefix="friendhosts-")
gitconfig = os.path.join(base, "gitconfig")
write(gitconfig, "[init]\n\tdefaultBranch = main\n[core]\n\tautocrlf = false\n"
                 "[safe]\n\tdirectory = *\n")
os.environ["GIT_CONFIG_GLOBAL"] = gitconfig
os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
os.environ["GIT_TERMINAL_PROMPT"] = "0"
os.environ.pop("GIT_ASKPASS", None)

BAD = re.compile(r"\b(problems?|warn(?:ing)?|errors?|fail(?:ed|ure)?)\b", re.I)


def bad_lines(text):
    return [l for l in text.splitlines()
            if BAD.search(l) or l.lstrip().startswith(("FAIL", "ERROR"))]


def git(cwd, *args, must=True):
    p = subprocess.run(["git", "-C", cwd] + list(args),
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       universal_newlines=True, timeout=120)
    if must and p.returncode != 0:
        raise RuntimeError("git %s in %s failed:\n%s"
                           % (" ".join(args), cwd, p.stdout))
    return p.stdout.strip()


def git_ident(root):
    git(root, "config", "user.email", "friend@example.invalid")
    git(root, "config", "user.name", "Friend")


def make_atlas_copy(top):
    """A small copy of this checkout's board/, with .githooks, so setup can
    run on a real git repository without touching the real repository's
    config."""
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo")
    shutil.copytree(os.path.join(ROOT, "tutorboard"),
                    os.path.join(top, "board", "tutorboard"), ignore=ignore)
    os.makedirs(os.path.join(top, "board", "bin"), exist_ok=True)
    shutil.copy2(os.path.join(ROOT, "bin", "board"),
                 os.path.join(top, "board", "bin", "board"))
    shutil.copytree(os.path.join(ATLAS, ".githooks"),
                    os.path.join(top, ".githooks"), ignore=ignore)
    return top


def minimal_path(work, plat, mac_tools=True):
    """A PATH with python and git only (plus Mac TeX/speech tools when
    `mac_tools`); never brew, tailscale, launchd or az."""
    if sys.platform == "win32":
        dirs = []
        if plat == "darwin" and mac_tools:
            # macOS requires TeX; on a host without a Mac TeX install the
            # synthetic Mac gets the three commands doctor checks for.
            shim = os.path.join(work, "texbin")
            os.makedirs(shim, exist_ok=True)
            for exe in ("dvisvgm", "latex", "pdflatex"):
                p = os.path.join(shim, exe + ".cmd")
                if not os.path.exists(p):
                    with open(p, "w", encoding="utf-8", newline="\r\n") as fh:
                        fh.write("@echo off\r\nexit /b 0\r\n")
            dirs.append(shim)
        git = shutil.which("git")
        for exe in (sys.executable, git):
            if not exe:
                continue
            d = os.path.dirname(os.path.abspath(exe))
            if d and d not in dirs:
                dirs.append(d)
        if git:
            gdir = os.path.dirname(os.path.abspath(git))
            sibling = os.path.join(os.path.dirname(gdir), "bin")
            if os.path.isdir(sibling) and sibling not in dirs:
                dirs.append(sibling)
        root = os.environ.get("SystemRoot") or os.environ.get("WINDIR")
        if root:
            sys32 = os.path.join(root, "System32")
            if os.path.isdir(sys32) and sys32 not in dirs:
                dirs.append(sys32)
        return os.pathsep.join(dirs)
    bindir = os.path.join(work, "bin")
    os.makedirs(bindir, exist_ok=True)
    targets = [sys.executable, shutil.which("git")]
    if plat == "darwin" and mac_tools:
        # macOS requires TeX and reports its local speech tools; provide
        # only the binaries that exist on this host, never brew/tailscale.
        for exe in ("dvisvgm", "latex", "pdflatex", "say", "afconvert",
                    "espeak-ng", "whisper-cli", "ffmpeg"):
            found = shutil.which(exe)
            if found:
                targets.append(found)
    for target in targets:
        if not target:
            continue
        link = os.path.join(bindir, os.path.basename(os.path.abspath(target)))
        if not os.path.exists(link):
            os.symlink(os.path.abspath(target), link)
    py3 = os.path.join(bindir, "python3")
    if not os.path.exists(py3):
        try:
            os.symlink(os.path.abspath(sys.executable), py3)
        except OSError:
            pass
    if plat == "darwin" and mac_tools:
        for exe in ("dvisvgm", "latex", "pdflatex"):
            link = os.path.join(bindir, exe)
            if not os.path.exists(link):
                write(link, "#!/bin/sh\nexit 0\n")
                os.chmod(link, 0o755)
    return bindir


DROP_NAMES = {
    "HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "TEMP", "TMP", "TMPDIR",
    "PATH", "PWD", "DEEPSEEK_API_KEY", "AZURE_SPEECH_KEY", "GIT_ASKPASS",
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM",
    "GIT_CONFIG_NOSYSTEM", "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP",
    "VIRTUAL_ENV", "CONDA_PREFIX",
    "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME",
}


def synthetic_env(plat, home, tmpdir, path, gitconfig):
    env = {}
    for k, v in os.environ.items():
        if k.startswith(("TUTORBOARD_", "BOARD_", "ATLAS_")) or k in DROP_NAMES:
            continue
        env[k] = v
    env.update({
        "HOME": home, "USERPROFILE": home,
        "TEMP": tmpdir, "TMP": tmpdir, "TMPDIR": tmpdir,
        "PATH": path, "TUTORBOARD_PLATFORM": plat,
        "BOARD_NO_TAILNET": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_GLOBAL": gitconfig, "GIT_CONFIG_NOSYSTEM": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    })
    return env


def run_board(env, *args, board=None, cwd=None):
    exe = board or os.path.join(atlas_copy, "board", "bin", "board")
    p = subprocess.run([sys.executable, exe] + list(args),
                       cwd=cwd or atlas_copy, env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       universal_newlines=True, timeout=240)
    return p.returncode, p.stdout


def tree_snapshot(root):
    """Paths, modes, file mtimes and content hashes under `root`.

    Directory mtimes are left out: Windows updates a directory's write time
    when a transient temp entry is created and removed inside it, which is
    not a change setup made to the tree."""
    rows = []

    def one(path, rel):
        st = os.lstat(path)
        mode = stat.S_IMODE(st.st_mode) if os.name != "nt" else 0
        if os.path.islink(path):
            rows.append(("l", rel, mode, os.readlink(path), st.st_mtime_ns))
        elif os.path.isdir(path):
            rows.append(("d", rel, mode))
        else:
            h = hashlib.sha256()
            try:
                with open(path, "rb") as fh:
                    for chunk in iter(lambda: fh.read(65536), b""):
                        h.update(chunk)
                digest = h.hexdigest()
            except OSError as exc:
                digest = "unreadable:%s" % exc
            rows.append(("f", rel, mode, digest, st.st_mtime_ns))

    one(root, ".")
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        filenames.sort()
        for name in dirnames + filenames:
            p = os.path.join(dirpath, name)
            one(p, os.path.relpath(p, root))
    return rows


atlas_copy = make_atlas_copy(os.path.join(base, "atlas-copy"))
try:
    git(atlas_copy, "init", "-q")
    git(atlas_copy, "remote", "add", "origin",
        "https://example.invalid/friend/Atlas.git")
    git(atlas_copy, "remote", "add", "upstream",
        "https://example.invalid/owner/Atlas.git")

    # =====================================================================
    # 1. Fresh synthetic home: setup twice, doctor --dry, status, per platform
    # =====================================================================
    for plat in ("darwin", "linux", "win32"):
        work = os.path.join(base, "host-" + plat)
        home = os.path.join(work, "home")
        tmpdir = os.path.join(work, "tmp")
        os.makedirs(home)
        os.makedirs(tmpdir)
        path = minimal_path(work, plat)
        env = synthetic_env(plat, home, tmpdir, path, gitconfig)
        for banned in ("brew", "tailscale", "launchctl", "az"):
            check("%s synthetic PATH has no %s" % (plat, banned),
                  shutil.which(banned, path=path) is None,
                  shutil.which(banned, path=path))

        code1, out1 = run_board(env, "setup")
        check("%s setup (first run) exits 0" % plat, code1 == 0, out1)
        check("%s setup (first run) reports no problems" % plat,
              not bad_lines(out1), bad_lines(out1))
        check("%s setup (first run) reports changes and optional ai-config" % plat,
              "result:" in out1 and "ai-config: not present (optional)" in out1,
              out1)
        check("%s setup never clones ai-config" % plat,
              not os.path.exists(os.path.join(atlas_copy, "ai-config")))
        launcher = os.path.join(home, ".local", "bin",
                                "board.cmd" if plat == "win32" else "board")
        check("%s setup wrote the %s launcher" % (
            plat, "board.cmd" if plat == "win32" else "board"),
              os.path.isfile(launcher), launcher)
        cfg_file = os.path.join(home, ".config", "tutor-board", "config.json")
        try:
            cfg_said = json.loads(read(cfg_file))
        except (OSError, ValueError):
            cfg_said = None
        check("%s setup wrote the minimal config.json under the home" % plat,
              isinstance(cfg_said, dict)
              and os.path.realpath(cfg_said.get("courses_dir") or "")
              == os.path.realpath(atlas_copy), cfg_said)

        before = tree_snapshot(home)
        code2, out2 = run_board(env, "setup")
        after = tree_snapshot(home)
        check("%s setup (second run) exits 0" % plat, code2 == 0, out2)
        check("%s setup (second run) reports no problems" % plat,
              not bad_lines(out2), bad_lines(out2))
        if not (os.name == "nt" and plat != "win32"):
            check("%s setup (second run) says up to date / unchanged" % plat,
                  "up to date" in out2.lower() or "no changes" in out2.lower(),
                  out2)
        check("%s setup (second run) changes nothing in the synthetic home" % plat,
              before == after,
              [x for x in after if x not in before][:8]
              or [x for x in before if x not in after][:8])

        code, out = run_board(env, "doctor", "--dry")
        check("%s board doctor --dry exits 0" % plat, code == 0, out)
        check("%s board doctor --dry reports no problem/fail lines" % plat,
              not bad_lines(out), bad_lines(out))
        if plat in ("linux", "win32"):
            check("%s board doctor --dry requires no brew, Homebrew or launchd" % plat,
                  "brew" not in out.lower() and "launchd" not in out.lower(), out)

        code, out = run_board(env, "status")
        check("%s board status exits 0" % plat, code == 0, out)
        check("%s board status prints the server line and no problems" % plat,
              out.startswith("server:  ") and not bad_lines(out), out)

    # Terminal-only hosts: setup twice, doctor --dry and status exit 0 with
    # no problem/warn/error/fail/MISSING lines when ai-config, Tailscale,
    # Azure, TeX and speech tools are absent, on simulated darwin/linux/win32.
    # On darwin TUTORBOARD_NO_TAILSCALE makes the host behave as if Tailscale
    # were not installed; BOARD_NO_TAILNET is unset so this is the real path.
    STRICT_BAD = re.compile(
        r"\b(problems?|warn(?:ing)?|errors?|fail(?:ed|ure)?|missing)\b",
        re.I)

    def strict_bad_lines(text):
        return [l for l in text.splitlines()
                if STRICT_BAD.search(l)
                or l.lstrip().startswith(("FAIL", "ERROR"))]

    for plat in ("darwin", "linux", "win32"):
        work = os.path.join(base, "terminal-host-" + plat)
        home = os.path.join(work, "home")
        tmpdir = os.path.join(work, "tmp")
        os.makedirs(home)
        os.makedirs(tmpdir)
        path = minimal_path(work, plat, mac_tools=False)
        env = synthetic_env(plat, home, tmpdir, path, gitconfig)
        env.pop("BOARD_NO_TAILNET", None)
        env.pop("AZURE_SPEECH_KEY", None)
        env.pop("AZURE_SPEECH_REGION", None)
        env["TUTORBOARD_NO_TAILSCALE"] = "1"
        for banned in ("tailscale", "launchctl", "az", "brew", "latex",
                       "pdflatex", "dvisvgm", "say", "whisper-cli"):
            check("%s terminal-only PATH has no %s" % (plat, banned),
                  shutil.which(banned, path=path) is None,
                  shutil.which(banned, path=path))
        check("%s terminal-only fixture has no ai-config and no Azure env" % plat,
              not os.path.exists(os.path.join(atlas_copy, "ai-config"))
              and "AZURE_SPEECH_KEY" not in env
              and "AZURE_SPEECH_REGION" not in env)
        code1, out1 = run_board(env, "setup")
        check("%s terminal-only setup (first run) exits 0 with no "
              "problem/warn/error/fail/MISSING lines" % plat,
              code1 == 0 and not strict_bad_lines(out1), out1)
        check("%s terminal-only setup (first run) reports changes and "
              "optional ai-config" % plat,
              "result:" in out1
              and "ai-config: not present (optional)" in out1, out1)
        before = tree_snapshot(home)
        code2, out2 = run_board(env, "setup")
        after = tree_snapshot(home)
        check("%s terminal-only setup (second run) exits 0 with no "
              "problem/warn/error/fail/MISSING lines" % plat,
              code2 == 0 and not strict_bad_lines(out2), out2)
        if not (os.name == "nt" and plat != "win32"):
            check("%s terminal-only setup (second run) says up to date / "
                  "unchanged" % plat,
                  "up to date" in out2.lower() or "no changes" in out2.lower(),
                  out2)
        check("%s terminal-only setup (second run) changes nothing in the "
              "synthetic home" % plat, before == after,
              [x for x in after if x not in before][:8]
              or [x for x in before if x not in after][:8])
        code, out = run_board(env, "doctor", "--dry")
        check("%s terminal-only doctor --dry exits 0 with no "
              "problem/warn/error/fail/MISSING lines" % plat,
              code == 0 and not strict_bad_lines(out), out)
        if plat == "darwin":
            check("darwin terminal-only doctor marks TeX and speech tools "
                  "optional and the tailnet unconfigured",
                  "optional (not needed for terminal coaching" in out
                  and "(optional)" in out
                  and "not configured as a serving host" in out
                  and "tailnet not up" not in out, out)
        code, out = run_board(env, "status")
        check("%s terminal-only board status exits 0 with no "
              "problem/warn/error/fail/MISSING lines" % plat,
              code == 0 and out.startswith("server:  ")
              and not strict_bad_lines(out), out)
        if plat == "darwin":
            first = out.splitlines()[0] if out.splitlines() else ""
            check("darwin terminal-only status reports an up server or not "
                  "serving, and says the tailnet is optional",
                  (("not serving" in first
                    and "terminal coaching works here" in first)
                   or "up on 127.0.0.1:" in first)
                  and "reachable: not checked (tailnet optional;" in out, out)

    # The real no-login path off a Mac: with BOARD_NO_TAILNET unset, doctor
    # --dry and status still exit 0 on a synthetic Windows/Linux host with no
    # Tailscale and report the tailnet as optional.
    for plat in ("linux", "win32"):
        work = os.path.join(base, "host-notailnet-" + plat)
        home = os.path.join(work, "home")
        tmpdir = os.path.join(work, "tmp")
        os.makedirs(home)
        os.makedirs(tmpdir)
        env = synthetic_env(plat, home, tmpdir,
                            minimal_path(work, plat), gitconfig)
        env.pop("BOARD_NO_TAILNET", None)
        code, out = run_board(env, "doctor", "--dry")
        check("%s doctor --dry without BOARD_NO_TAILNET exits 0" % plat,
              code == 0 and not bad_lines(out), out)
        check("%s doctor --dry says the tailnet is optional off a Mac" % plat,
              ("tailnet:  optional on %s" % plat) in out
              and ("tailnet is optional on %s" % plat) in out, out)
        code, out = run_board(env, "status")
        check("%s status without BOARD_NO_TAILNET exits 0" % plat,
              code == 0 and out.startswith("server:  ")
              and not bad_lines(out), out)
        check("%s status says the tailnet is optional off a Mac" % plat,
              ("reachable: not checked (tailnet is optional on %s)" % plat)
              in out, out)

    # A relative or unsafe environment directory in setup is refused and
    # nothing is created relative to the working directory.
    work = os.path.join(base, "host-envpath")
    home = os.path.join(work, "home")
    tmpdir = os.path.join(work, "tmp")
    os.makedirs(home)
    os.makedirs(tmpdir)
    env_bad = synthetic_env("linux", home, tmpdir,
                            minimal_path(work, "linux"), gitconfig)
    env_bad["XDG_CONFIG_HOME"] = "relative-xdg"
    code, out = run_board(env_bad, "setup", cwd=base)
    check("setup refuses a relative XDG_CONFIG_HOME without creating it",
          code != 0 and not os.path.exists(os.path.join(base, "relative-xdg"))
          and "absolute" in out, out)
    env_bad2 = dict(env_bad)
    env_bad2.pop("XDG_CONFIG_HOME")
    env_bad2["BOARD_STATE_DIR"] = "relative-state"
    code, out = run_board(env_bad2, "setup", cwd=base)
    check("setup refuses a relative BOARD_STATE_DIR without creating it",
          code != 0 and not os.path.exists(os.path.join(base, "relative-state"))
          and "absolute" in out, out)

    # An environment directory with a control character, or a traversal
    # segment, is refused the same way and nothing is created from it.
    ctrl = "\x01"
    for name, badval, token in (
            ("XDG_CONFIG_HOME", os.path.join(work, "bad" + ctrl + "xdg"), "bad"),
            ("XDG_CONFIG_HOME", os.path.join(work, "..", "escape-xdg"), "escape"),
            ("BOARD_STATE_DIR", os.path.join(work, "bad" + ctrl + "state"), "bad"),
            ("BOARD_STATE_DIR", os.path.join(work, "..", "escape-state"), "escape")):
        e = dict(env_bad)
        e.pop("XDG_CONFIG_HOME", None)
        e.pop("BOARD_STATE_DIR", None)
        e[name] = badval
        code, out = run_board(e, "setup", cwd=work)
        landed = os.path.exists(os.path.join(work, "..", "escape-" + token))
        check("setup refuses an unsafe %s (%r)" % (name, badval),
              code != 0 and "error" in out and not landed, out)

    # =====================================================================
    # 2. Windows-like runtime sanity under TUTORBOARD_PLATFORM=win32
    # =====================================================================
    saved = dict(os.environ)
    syn_home = os.path.join(base, "win-home")
    syn_profile = os.path.join(base, "win-profile")
    os.makedirs(syn_home)
    os.makedirs(syn_profile)
    try:
        os.environ["TUTORBOARD_PLATFORM"] = "win32"
        os.environ["HOME"] = syn_home
        os.environ["USERPROFILE"] = syn_profile
        check("platform_name honours TUTORBOARD_PLATFORM=win32",
              platforms.platform_name() == "win32"
              and platforms.is_windows() and not platforms.is_mac()
              and not platforms.is_posix())
        check("win32 home_dir honours HOME first",
              platforms.home_dir() == syn_home
              and platforms.expanduser("~/x") == os.path.join(syn_home, "x"))
        os.environ.pop("HOME", None)
        check("win32 home_dir falls back to USERPROFILE",
              platforms.home_dir() == syn_profile)
        os.environ["HOME"] = syn_home

        genv = platforms.git_env()
        check("win32 git_env has GIT_TERMINAL_PROMPT=0 and no /bin/false",
              genv.get("GIT_TERMINAL_PROMPT") == "0"
              and "GIT_ASKPASS" not in genv
              and all("/bin/false" not in str(v) for v in genv.values()), genv)
        full = platforms.git_env({"GIT_ASKPASS": "/bin/false", "KEEP": "1"})
        check("win32 git_env(base) drops an inherited GIT_ASKPASS and keeps the rest",
              "GIT_ASKPASS" not in full and full.get("KEEP") == "1"
              and full.get("GIT_TERMINAL_PROMPT") == "0", full)

        from tutorboard import code as _code_mod, gitops as _gitops_mod
        from tutorboard import sessionbranch as _sb_mod
        from tutorboard import sessionresolve as _sr_mod
        import subprocess as _subproc

        def wrapper_envs():
            captured = {}

            class P(object):
                returncode = 0
                stdout = b""
                stderr = b""

            def fake_run(argv, **kw):
                captured["env"] = kw.get("env") or {}
                return P()

            saved_run = _subproc.run
            _subproc.run = fake_run
            try:
                for label, fn in (("code", _code_mod._git),
                                  ("sessionbranch", _sb_mod._git),
                                  ("sessionresolve", _sr_mod._git),
                                  ("gitops", _gitops_mod._git)):
                    fn(base, "status")
                    captured[label] = dict(captured["env"])
                captured["gitops_env"] = dict(_gitops_mod._git_env())
            finally:
                _subproc.run = saved_run
            return captured

        wrapper_keys = ("code", "sessionbranch", "sessionresolve",
                        "gitops", "gitops_env")
        old_askpass = os.environ.get("GIT_ASKPASS")
        os.environ["GIT_ASKPASS"] = os.path.join(base, "inherited-askpass")
        try:
            wrapper_envs_win = wrapper_envs()
        finally:
            if old_askpass is None:
                os.environ.pop("GIT_ASKPASS", None)
            else:
                os.environ["GIT_ASKPASS"] = old_askpass
        check("win32 inherited GIT_ASKPASS is dropped by every git env wrapper",
              all("GIT_ASKPASS" not in wrapper_envs_win[k]
                  for k in wrapper_keys)
              and all(wrapper_envs_win[k].get("GIT_TERMINAL_PROMPT") == "0"
                      for k in wrapper_keys),
              wrapper_envs_win)

        lock = os.path.join(base, "win.lock")
        clash = False
        with platforms.file_lock(lock) as fh:
            fh.seek(0)
            fh.write(b"x")
            fh.flush()
            try:
                other = platforms.acquire_lock(lock, blocking=False)
            except OSError:
                clash = True
            else:
                other.close()
        check("win32 file_lock is exclusive", clash)
        with platforms.file_lock(lock) as fh:
            fh.seek(0)
            check("win32 file_lock unlocks on exit", fh.read(1) == b"x")

        os.environ.pop("BOARD_NODE_NAME", None)
        node = machine.node_name()
        check("win32 machine node name works and is normalized",
              isinstance(node, str) and bool(node)
              and node == node.split(".")[0].lower(), node)
        os.environ["BOARD_NODE_NAME"] = "Win-Host.Example"
        check("win32 machine node name honours BOARD_NODE_NAME",
              machine.node_name() == "win-host")
        os.environ.pop("BOARD_NODE_NAME", None)

        old_keys, old_shared = paths.KEYS, paths.DEEPSEEK_KEY
        win_keys = os.path.join(base, "win-keys")
        paths.KEYS = win_keys
        paths.DEEPSEEK_KEY = os.path.join(base, "win-shared-key")
        os.environ.pop("DEEPSEEK_API_KEY", None)
        with open(win_keys, "w", encoding="utf-8") as fh:
            fh.write("DEEPSEEK_API_KEY=sk-win-test\n")
        os.chmod(win_keys, 0o644)
        keys.forget()
        check("win32 keys accepts a normal Windows-synthetic key file",
              keys.have("DEEPSEEK_API_KEY")
              and keys.get("DEEPSEEK_API_KEY") == "sk-win-test",
              keys.why_not())
        keys.forget()
        paths.KEYS, paths.DEEPSEEK_KEY = old_keys, old_shared

        try:
            errors = []
            for name, fn in (
                    ("platform_name", platforms.platform_name),
                    ("is_windows", platforms.is_windows),
                    ("is_mac", platforms.is_mac),
                    ("is_posix", platforms.is_posix),
                    ("home_dir", platforms.home_dir),
                    ("git_env", platforms.git_env),
                    ("popen_kwargs", platforms.popen_kwargs),
                    ("pid_alive", lambda: platforms.pid_alive(0)),
                    ("kill_group", lambda: platforms.kill_group(None)),
                    ("shell_command", lambda: platforms.shell_command("echo hi")),
                    ("expanduser", lambda: platforms.expanduser("~/x"))):
                try:
                    fn()
                except Exception as exc:                     # noqa: BLE001
                    errors.append("%s: %r" % (name, exc))
            check("win32 platform helpers raise no AttributeError", not errors,
                  errors)
            check("win32 popen_kwargs asks for CREATE_NEW_PROCESS_GROUP",
                  "creationflags" in platforms.popen_kwargs()
                  and "start_new_session" not in platforms.popen_kwargs(),
                  platforms.popen_kwargs())
            check("win32 shell_command uses cmd /c",
                  platforms.shell_command("echo hi")
                  == ["cmd", "/c", "echo hi"])
            check("win32 pid_alive(self) and pid_alive(0)",
                  platforms.pid_alive(os.getpid()) is True
                  and platforms.pid_alive(0) is False
                  and platforms.pid_alive("not-a-pid") is False)
            check("win32 kill_group refuses no pid",
                  platforms.kill_group(None) is False
                  and platforms.kill_group(0) is False)

            # A Windows batch shim is launched through cmd.exe, so a prompt
            # must not reach its command line and an unsafe shim path is
            # refused.
            check("win32 knows a batch shim and refuses a shell-metachar path",
                  platforms.is_batch("opencode.CMD")
                  and platforms.is_batch("x.bat")
                  and not platforms.is_batch("opencode.exe")
                  and platforms.batch_path_safe(r"C:\Tools\opencode.cmd")
                  and not platforms.batch_path_safe(r"C:\A&B\opencode.cmd")
                  and not platforms.batch_path_safe(r"C:\%OS%\opencode.cmd"))
            check("win32 cmd_arg_safe refuses metacharacters and expansion",
                  platforms.cmd_arg_safe("plain --prompt text, ok.")
                  and not platforms.cmd_arg_safe("x & calc")
                  and not platforms.cmd_arg_safe("x %PATH%")
                  and not platforms.cmd_arg_safe('x " calc')
                  and not platforms.cmd_arg_safe("line1\nline2"))

            binp = os.path.join(base, "win-opencode")
            os.makedirs(binp, exist_ok=True)
            for nm in ("opencode.exe", "opencode.cmd"):
                fp = os.path.join(binp, nm)
                write(fp, "x")
                os.chmod(fp, 0o755)
            old_path = os.environ.get("PATH", "")
            old_oc = os.environ.pop("TUTORBOARD_OPENCODE", None)
            try:
                os.environ["PATH"] = binp + os.pathsep + old_path
                exe = recipes.opencode_exe()
                check("win32 opencode_exe prefers native opencode.exe over the "
                      "npm .cmd shim",
                      exe.lower().endswith("opencode.exe"), exe)
                badpath = os.path.join(base, "a&b")
                os.makedirs(badpath, exist_ok=True)
                badcmd = os.path.join(badpath, "opencode.cmd")
                write(badcmd, "x")
                try:
                    runturn._batch_argv([badcmd, "hi"], base)
                    refused_bad = False
                except OSError:
                    refused_bad = True
                check("a batch shim path with shell metacharacters is refused",
                      refused_bad, badcmd)
                good = os.path.join(binp, "opencode.cmd")
                pdir = os.path.join(base, "prompt-cwd")
                os.makedirs(pdir, exist_ok=True)
                unsafe = "teach this & %PATH% \"now\"\nnext line"
                got_cmd, spill = runturn._batch_argv(
                    [good, "--pure", "run", unsafe], pdir)
                try:
                    expected_prompt = runturn.PROMPT_FILE % (
                        os.path.basename(spill) if spill else "")
                    check("an unsafe prompt for a .cmd shim is moved to a file",
                          spill is not None and os.path.isfile(spill)
                          and read(spill) == unsafe
                          and isinstance(got_cmd, str)
                          and unsafe not in got_cmd
                          and "&" not in got_cmd
                          and "%PATH%" not in got_cmd
                          and got_cmd.endswith(
                              '%s /d /v:off /s /c %s' % (
                                  '"%s"' % (
                                      os.environ.get("COMSPEC")
                                      or "cmd.exe"),
                                  '"%s"' % " ".join([
                                      '"%s"' % good, '"--pure"',
                                      '"run"', '"%s"' % expected_prompt]))),
                          (got_cmd, spill))
                finally:
                    if spill and os.path.exists(spill):
                        os.remove(spill)
            finally:
                os.environ["PATH"] = old_path
                if old_oc is not None:
                    os.environ["TUTORBOARD_OPENCODE"] = old_oc
                else:
                    os.environ.pop("TUTORBOARD_OPENCODE", None)
        finally:
            pass
    finally:
        os.environ.clear()
        os.environ.update(saved)

    saved_plat2 = os.environ.get("TUTORBOARD_PLATFORM")
    saved_askpass = os.environ.get("GIT_ASKPASS")
    try:
        os.environ["TUTORBOARD_PLATFORM"] = "linux"
        os.environ["GIT_ASKPASS"] = os.path.join(base, "inherited-askpass")
        wrapper_envs_posix = wrapper_envs()
    finally:
        if saved_plat2 is None:
            os.environ.pop("TUTORBOARD_PLATFORM", None)
        else:
            os.environ["TUTORBOARD_PLATFORM"] = saved_plat2
        if saved_askpass is None:
            os.environ.pop("GIT_ASKPASS", None)
        else:
            os.environ["GIT_ASKPASS"] = saved_askpass
    check("POSIX inherited GIT_ASKPASS is replaced by /bin/false in every git "
          "env wrapper",
          all(wrapper_envs_posix[k].get("GIT_ASKPASS") == "/bin/false"
              for k in wrapper_keys)
          and all(wrapper_envs_posix[k].get("GIT_TERMINAL_PROMPT") == "0"
                  for k in wrapper_keys),
          wrapper_envs_posix)

    # =====================================================================
    # 2a. _safe_url redaction, fixed remotes, secret-free setup/doctor/status
    # =====================================================================
    check("_safe_url strips user, password, query and fragment and keeps scp "
          "and local paths",
          setupcmd._safe_url(
              "https://friend:pass@example.invalid/path?token=abc#frag")
          == "https://example.invalid/path"
          and setupcmd._safe_url("ssh://git@example.invalid/repo.git")
          == "ssh://example.invalid/repo.git"
          and setupcmd._safe_url("user:pass@host.example:repo.git")
          == "host.example:repo.git"
          and setupcmd._safe_url("/local/path") == "/local/path"
          and setupcmd._safe_url("") == "")

    saved_git = setupcmd._git
    calls = []

    def fake_git(root, *args, timeout=20):
        calls.append(tuple(args))
        if args[:3] == ("remote", "get-url", "--") and len(args) >= 4:
            if args[3] in ("origin", "upstream"):
                return (0, "https://user:SECRET-%s@example.invalid/%s.git"
                        % (args[3], args[3]))
            return 2, "error: No such remote '%s'" % args[3]
        if args == ("remote",):
            return 0, "origin\nupstream\nother\n"
        return 0, ""

    try:
        setupcmd._git = fake_git
        names, urls = setupcmd._remotes(os.path.join(base, "remotes-stub"))
    finally:
        setupcmd._git = saved_git
    geturl = [a for a in calls if "get-url" in a]
    check("setupcmd._remotes only asks fixed origin/upstream with -- and no "
          "arbitrary remote names",
          set(names) == {"origin", "upstream"} and bool(geturl)
          and all("--" in a and a[a.index("--") + 1] in ("origin", "upstream")
                  and a.index("--") < len(a) - 1 for a in geturl)
          and not any("other" in a for a in calls)
          and all("SECRET" not in v for v in urls.values()),
          (calls, names, urls))

    secret_copy = make_atlas_copy(os.path.join(base, "secret-atlas-copy"))
    git(secret_copy, "init", "-q")
    git(secret_copy, "remote", "add", "origin",
        "https://friend:SECRET_ORIGIN_TOKEN@example.invalid/friend/Atlas.git")
    git(secret_copy, "remote", "add", "upstream",
        "https://owner:SECRET_UPSTREAM_TOKEN@example.invalid/owner/Atlas.git")
    git(secret_copy, "remote", "add", "other",
        "https://someone:SECRET_EVIL_TOKEN@example.invalid/other/Atlas.git")
    swork = os.path.join(base, "secret-host")
    shome = os.path.join(swork, "home")
    stmp = os.path.join(swork, "tmp")
    os.makedirs(shome)
    os.makedirs(stmp)
    senv = synthetic_env("linux", shome, stmp,
                         minimal_path(swork, "linux"), gitconfig)
    senv["DEEPSEEK_API_KEY"] = "sk-SECRET_ENV_KEY"
    senv["ATLAS_AI_CONFIG_URL"] = (
        "https://u:SECRET_AI_TOKEN@example.invalid/ai-config.git")
    key_file = os.path.join(shome, ".config", "tutor-board",
                            "keys" + "." + "env")
    write(key_file, "DEEPSEEK_API_KEY=sk-SECRET_FILE_KEY\n")
    if os.name == "posix":
        os.chmod(key_file, 0o600)
    sboard = os.path.join(secret_copy, "board", "bin", "board")
    secrets = ("SECRET_ORIGIN_TOKEN", "SECRET_UPSTREAM_TOKEN",
               "SECRET_EVIL_TOKEN", "SECRET_AI_TOKEN",
               "sk-SECRET_ENV_KEY", "sk-SECRET_FILE_KEY")
    code, out = run_board(senv, "setup", board=sboard)
    check("setup succeeds with credential-bearing remotes and a key in env",
          code == 0 and not bad_lines(out), out)
    check("setup never prints credentials, tokens or key values",
          all(x not in out for x in secrets), out)
    check("setup prints the redacted origin/upstream host and no arbitrary "
          "remote",
          "example.invalid/friend/Atlas.git" in out
          and "example.invalid/owner/Atlas.git" in out
          and "other/Atlas.git" not in out, out)
    code, out = run_board(senv, "doctor", "--dry", board=sboard)
    check("doctor --dry prints no secret values",
          code == 0 and all(x not in out for x in secrets), out)
    code, out = run_board(senv, "status", board=sboard)
    check("status prints no secret values",
          code == 0 and all(x not in out for x in secrets), out)

    # =====================================================================
    # 2c. Invalid HOME/USERPROFILE/XDG/BOARD_STATE_DIR and check paths
    # =====================================================================
    def run_probe(script, env):
        p = subprocess.run([sys.executable, "-c", script, ROOT],
                           cwd=base, env=env, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, universal_newlines=True,
                           timeout=120)
        return p.returncode, p.stdout

    def safe_abs_path(value, token=""):
        if not isinstance(value, str) or not value:
            return False
        if any(ord(c) < 32 or ord(c) == 127 for c in value):
            return False
        if ".." in re.split(r"[\\/]+", value):
            return False
        if not os.path.isabs(value):
            return False
        return not (token and token in value)

    def refused_or_safe(out, key, token=""):
        if out.get(key + "_error"):
            return True
        return safe_abs_path(out.get(key), token)

    PATHS_PROBE = (
        "import json, os, sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "from tutorboard import paths\n"
        "fields = ['HOME', 'CONFIG_DIR', 'CONFIG', 'KEYS', 'DEEPSEEK_KEY',\n"
        "          'STATE_DIR', 'TRASH', 'PAGES', 'SPEECH', 'MODELS', 'ARTIFACTS']\n"
        "print(json.dumps(dict((k, getattr(paths, k)) for k in fields)))\n")
    STATE_PROBE = (
        "import json, sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "from tutorboard import code, sessionbranch\n"
        "print(json.dumps({'reg_dir': code.reg_dir(),\n"
        "                  'state_dir': sessionbranch.state_dir()}))\n")
    SETUP_PROBE = (
        "import json, sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "from tutorboard import setupcmd\n"
        "out = {}\n"
        "try: out['home'] = str(setupcmd._home())\n"
        "except ValueError as exc: out['home_error'] = str(exc)\n"
        "home = out.get('home')\n"
        "if home:\n"
        "    import pathlib\n"
        "    for key, fn in (('xdg', setupcmd._config_dir),\n"
        "                    ('state', setupcmd._state_dir)):\n"
        "        try: out[key] = str(fn(pathlib.Path(home)))\n"
        "        except ValueError as exc: out[key + '_error'] = str(exc)\n"
        "print(json.dumps(out))\n")

    probe_work = os.path.join(base, "probe-env")
    probe_home = os.path.join(probe_work, "valid-home")
    probe_tmp = os.path.join(probe_work, "tmp")
    os.makedirs(probe_home)
    os.makedirs(probe_tmp)
    probe_path = minimal_path(probe_work, "linux")

    def probe_env(changes):
        env = synthetic_env("linux", probe_home, probe_tmp, probe_path,
                            gitconfig)
        env.update(changes)
        return env

    for label, changes in (
            ("relative", {
                "HOME": "badenvtoken-home",
                "USERPROFILE": "badenvtoken-home",
                "XDG_CONFIG_HOME": "badenvtoken-xdg",
                "BOARD_STATE_DIR": "badenvtoken-state"}),
            ("control", {
                "HOME": os.path.join(probe_work, "badenvtoken-home\x01"),
                "USERPROFILE": os.path.join(probe_work, "badenvtoken-home\x01"),
                "XDG_CONFIG_HOME": os.path.join(probe_work, "badenvtoken-xdg\n"),
                "BOARD_STATE_DIR": os.path.join(probe_work, "badenvtoken-state\x7f")}),
            ("traversal", {
                "HOME": "../badenvtoken-home",
                "USERPROFILE": "../badenvtoken-home",
                "XDG_CONFIG_HOME": os.path.join(probe_work, "..", "badenvtoken-xdg"),
                "BOARD_STATE_DIR": os.path.join(probe_work, "..", "badenvtoken-state")})):
        env = probe_env(changes)
        code, out = run_probe(PATHS_PROBE, env)
        try:
            said = json.loads(out.strip().splitlines()[-1])
        except (ValueError, IndexError):
            said = None
        check("paths import falls back safely for %s env paths" % label,
              code == 0 and isinstance(said, dict)
              and all(safe_abs_path(v, "badenvtoken") for v in said.values()),
              (code, out, said))
        code, out = run_probe(STATE_PROBE, env)
        try:
            said = json.loads(out.strip().splitlines()[-1])
        except (ValueError, IndexError):
            said = None
        check("code/sessionbranch state dirs fall back safely for %s env paths"
              % label,
              code == 0 and isinstance(said, dict)
              and all(safe_abs_path(v, "badenvtoken") for v in said.values()),
              (code, out, said))

    vhome = os.path.join(probe_work, "v-home")
    vxdg = os.path.join(probe_work, "v-xdg")
    vcache = os.path.join(probe_work, "v-cache")
    vstate = os.path.join(probe_work, "v-state")
    vtrash = os.path.join(probe_work, "v-trash")
    vpages = os.path.join(probe_work, "v-pages")
    vspeech = os.path.join(probe_work, "v-speech")
    vmodels = os.path.join(probe_work, "v-models")
    vartifacts = os.path.join(probe_work, "v-artifacts")
    valid_env = probe_env({
        "HOME": vhome, "USERPROFILE": vhome,
        "XDG_CONFIG_HOME": vxdg, "XDG_CACHE_HOME": vcache,
        "BOARD_STATE_DIR": vstate,
        "TUTORBOARD_TRASH": vtrash, "TUTORBOARD_PAGES": vpages,
        "TUTORBOARD_SPEECH": vspeech, "TUTORBOARD_MODELS": vmodels,
        "TUTORBOARD_ARTIFACTS": vartifacts})
    code, out = run_probe(PATHS_PROBE, valid_env)
    try:
        said = json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        said = {}
    check("paths honours valid absolute HOME/XDG/BOARD_STATE_DIR overrides",
          code == 0 and said.get("HOME") == vhome
          and said.get("CONFIG_DIR") == os.path.join(vxdg, "tutor-board")
          and said.get("KEYS") == os.path.join(vxdg, "tutor-board",
                                               "keys" + "." + "env")
          and said.get("STATE_DIR") == vstate
          and said.get("TRASH") == vtrash
          and said.get("PAGES") == vpages
          and said.get("SPEECH") == vspeech
          and said.get("MODELS") == vmodels
          and said.get("ARTIFACTS") == vartifacts, (code, out, said))
    cache_env = probe_env({"XDG_CACHE_HOME": vcache})
    code, out = run_probe(PATHS_PROBE, cache_env)
    try:
        said = json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        said = {}
    check("paths derives PAGES/SPEECH from a valid absolute XDG_CACHE_HOME",
          code == 0
          and said.get("PAGES") == os.path.join(vcache, "tutor-board", "pages")
          and said.get("SPEECH") == os.path.join(vcache, "tutor-board", "speech"),
          (code, out))
    ENV_PROBE = (
        "import importlib.util, json, os, sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "from tutorboard import platforms, toolplan\n"
        "from tutorboard.net import tailscale\n"
        "out = {'home_dir': platforms.home_dir(),\n"
        "       'toolplan_state': toolplan.state_dir(),\n"
        "       'toolplan_setup': toolplan.setup_dir(),\n"
        "       'ts_dir': tailscale.TS_DIR}\n"
        "spec = importlib.util.spec_from_file_location(\n"
        "    'reachability', os.path.join(sys.argv[1], 'scripts',\n"
        "                                  'reachability.py'))\n"
        "mod = importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(mod)\n"
        "out['reach_state'] = mod.STATE_DIR\n"
        "print(json.dumps(out))\n")
    for label, changes in (
            ("relative", {
                "HOME": "badenvtoken-home",
                "USERPROFILE": "badenvtoken-home",
                "XDG_STATE_HOME": "badenvtoken-xdgstate",
                "BOARD_STATE_DIR": "badenvtoken-state"}),
            ("control", {
                "HOME": os.path.join(probe_work, "badenvtoken-home\x01"),
                "USERPROFILE": os.path.join(probe_work, "badenvtoken-home\x01"),
                "XDG_STATE_HOME": os.path.join(probe_work,
                                               "badenvtoken-xdgstate\n"),
                "BOARD_STATE_DIR": os.path.join(probe_work,
                                                "badenvtoken-state\x7f")}),
            ("traversal", {
                "HOME": "../badenvtoken-home",
                "USERPROFILE": "../badenvtoken-home",
                "XDG_STATE_HOME": os.path.join(probe_work, "..",
                                               "badenvtoken-xdgstate"),
                "BOARD_STATE_DIR": os.path.join(probe_work, "..",
                                                "badenvtoken-state")})):
        env = probe_env(changes)
        code, out = run_probe(ENV_PROBE, env)
        try:
            said = json.loads(out.strip().splitlines()[-1])
        except (ValueError, IndexError):
            said = None
        check("platforms/toolplan/tailscale/reachability paths fall back "
              "safely for %s env paths" % label,
              code == 0 and isinstance(said, dict)
              and all(safe_abs_path(v, "badenvtoken") for v in said.values()),
              (code, out, said))

    code, out = run_probe(STATE_PROBE, valid_env)
    try:
        said = json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        said = {}
    check("code/sessionbranch use the validated BOARD_STATE_DIR",
          code == 0 and said.get("reg_dir") == os.path.join(vstate, "code")
          and said.get("state_dir") == vstate, (code, out, said))

    ROOT_ENV_PROBE = (
        "import importlib.util, json, os, sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "from tutorboard import brewcare, subjects\n"
        "out = {'root': subjects.root(), 'upkeep': brewcare.upkeep_dir()}\n"
        "atlas = os.path.dirname(sys.argv[1])\n"
        "for name in ('brew-upgrade', 'cloudflare-access'):\n"
        "    spec = importlib.util.spec_from_file_location(\n"
        "        name.replace('-', '_'),\n"
        "        os.path.join(atlas, 'scripts', name + '.py'))\n"
        "    mod = importlib.util.module_from_spec(spec)\n"
        "    spec.loader.exec_module(mod)\n"
        "    out[name + '_state'] = mod.STATE_DIR\n"
        "spec = importlib.util.spec_from_file_location(\n"
        "    'cloudflare_email_login',\n"
        "    os.path.join(atlas, 'scripts', 'cloudflare-email-login.py'))\n"
        "mod = importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(mod)\n"
        "out['email_header'] = mod.HEADER_FILE\n"
        "out['email_setup'] = mod.SETUP_DIR\n"
        "out['email_log'] = mod.LOG\n"
        "print(json.dumps(out))\n")
    for label, change in (
            ("relative", "badenvtoken-atlas"),
            ("control", os.path.join(probe_work, "badenvtoken-atlas\x01")),
            ("traversal", os.path.join(probe_work, "..", "badenvtoken-atlas"))):
        env = probe_env({"TUTORBOARD_COURSES": change})
        code, out = run_probe(ROOT_ENV_PROBE, env)
        try:
            said = json.loads(out.strip().splitlines()[-1])
        except (ValueError, IndexError):
            said = None
        check("subjects.root falls back to the checkout for %s "
              "TUTORBOARD_COURSES" % label,
              code == 0 and isinstance(said, dict)
              and said.get("root") == os.path.realpath(ATLAS)
              and "badenvtoken" not in (said.get("root") or ""),
              (code, out, said))
    grown = os.path.join(probe_work, "valid-atlas")
    os.makedirs(grown, exist_ok=True)
    env = probe_env({"TUTORBOARD_COURSES": grown})
    code, out = run_probe(ROOT_ENV_PROBE, env)
    try:
        said = json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        said = None
    check("subjects.root honours a valid absolute TUTORBOARD_COURSES",
          code == 0 and isinstance(said, dict)
          and said.get("root") == os.path.realpath(grown), (code, out, said))
    for label, changes in (
            ("relative", {
                "UPKEEP_STATE_DIR": "badenvtoken-upkeep",
                "BOARD_STATE_DIR": "badenvtoken-state",
                "XDG_STATE_HOME": "badenvtoken-xdgstate",
                "XDG_CONFIG_HOME": "badenvtoken-xdgconfig",
                "HOME": "badenvtoken-home",
                "USERPROFILE": "badenvtoken-home"}),
            ("control", {
                "UPKEEP_STATE_DIR": os.path.join(probe_work,
                                                 "badenvtoken-upkeep\x01"),
                "BOARD_STATE_DIR": os.path.join(probe_work,
                                                "badenvtoken-state\x01"),
                "XDG_STATE_HOME": os.path.join(probe_work,
                                               "badenvtoken-xdgstate\n"),
                "XDG_CONFIG_HOME": os.path.join(probe_work,
                                                "badenvtoken-xdgconfig\x7f"),
                "HOME": os.path.join(probe_work, "badenvtoken-home\x01"),
                "USERPROFILE": os.path.join(probe_work,
                                            "badenvtoken-home\x01")}),
            ("traversal", {
                "UPKEEP_STATE_DIR": os.path.join(probe_work, "..",
                                                 "badenvtoken-upkeep"),
                "BOARD_STATE_DIR": os.path.join(probe_work, "..",
                                                "badenvtoken-state"),
                "XDG_STATE_HOME": os.path.join(probe_work, "..",
                                               "badenvtoken-xdgstate"),
                "XDG_CONFIG_HOME": os.path.join(probe_work, "..",
                                                "badenvtoken-xdgconfig"),
                "HOME": "../badenvtoken-home",
                "USERPROFILE": "../badenvtoken-home"})):
        env = probe_env(changes)
        code, out = run_probe(ROOT_ENV_PROBE, env)
        try:
            said = json.loads(out.strip().splitlines()[-1])
        except (ValueError, IndexError):
            said = None
        check("brewcare and upkeep scripts fall back safely for %s env paths"
              % label,
              code == 0 and isinstance(said, dict)
              and all(safe_abs_path(said.get(k), "badenvtoken")
                      for k in ("upkeep", "brew-upgrade_state",
                                "cloudflare-access_state",
                                "email_header", "email_setup", "email_log")),
              (code, out, said))
    email_env = probe_env({"HOME": vhome, "XDG_STATE_HOME": vstate})
    code, out = run_probe(ROOT_ENV_PROBE, email_env)
    try:
        said = json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        said = {}
    check("cloudflare-email-login honours valid absolute HOME/XDG_STATE_HOME",
          code == 0
          and said.get("email_header") == os.path.join(
              vhome, ".config", "atlas", "git-extraheader")
          and said.get("email_setup") == os.path.join(vstate, "atlas-setup")
          and said.get("email_log") == os.path.join(
              vstate, "atlas-setup", "cloudflare-email-login.log"),
          (code, out, said))

    # Shell helper scripts validate HOME/XDG_STATE_HOME before writing logs.
    for script in ("setup.sh", "setup-mac.sh", "tools.sh"):
        text = read(os.path.join(ATLAS, "scripts", script))
        check("%s validates HOME and XDG_STATE_HOME before writing logs"
              % script,
              "safe_abs" in text and "SAFE_HOME" in text
              and "SAFE_STATE" in text
              and 'LOGS="${XDG_STATE_HOME:-$HOME/.local/state}/atlas-setup"'
              not in text, script)
    bash = shutil.which("bash")
    if bash and os.name == "posix":
        shwork = os.path.join(base, "shell-env")
        shbin = os.path.join(shwork, "bin")
        shhome = os.path.join(shwork, "account-home")
        shcwd = os.path.join(shwork, "cwd")
        os.makedirs(shbin)
        os.makedirs(shcwd)
        getent = os.path.join(shbin, "getent")
        write(getent, "#!/bin/sh\nprintf '%%s\\n' 'u:x:1:1::%s:/bin/sh'\n"
              % shhome)
        os.chmod(getent, 0o755)
        sh_env = dict(os.environ)
        for key in ("XDG_STATE_HOME", "TUTORBOARD_COURSES", "BOARD_STATE_DIR"):
            sh_env.pop(key, None)
        sh_env["PATH"] = shbin + os.pathsep + os.environ.get("PATH", "")
        sh_env["HOME"] = "badenvtoken-home"
        sh_env["XDG_STATE_HOME"] = "badenvtoken-xdgstate"
        sh_env["TMPDIR"] = shwork
        tools_sh = os.path.join(ATLAS, "scripts", "tools.sh")
        p = subprocess.run([bash, tools_sh], cwd=shcwd, env=sh_env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           universal_newlines=True, timeout=60)
        landed = os.path.join(shhome, ".local", "state", "atlas-setup")
        check("tools.sh refuses relative HOME/XDG_STATE_HOME and writes no "
              "relative log dir",
              p.returncode == 2 and os.path.isdir(landed)
              and not os.path.exists(os.path.join(shcwd, "atlas-setup"))
              and not os.path.exists(os.path.join(shcwd, "badenvtoken-home"))
              and not os.path.exists(os.path.join(shcwd, "badenvtoken-xdgstate")),
              (p.returncode, p.stdout, os.listdir(shcwd)))
        ctrl_home = os.path.join(shwork, "valid-home")
        os.makedirs(ctrl_home)
        sh_env2 = dict(sh_env)
        sh_env2["HOME"] = ctrl_home
        sh_env2["XDG_STATE_HOME"] = os.path.join(shwork, "control\x01-state")
        p = subprocess.run([bash, tools_sh], cwd=shcwd, env=sh_env2,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           universal_newlines=True, timeout=60)
        check("tools.sh refuses a control-bearing XDG_STATE_HOME and falls "
              "back under HOME",
              p.returncode == 2
              and os.path.isdir(os.path.join(ctrl_home, ".local", "state",
                                             "atlas-setup"))
              and not os.path.exists(os.path.join(shwork, "control\x01-state")),
              (p.returncode, p.stdout))

        # install.sh, bootstrap.sh and speech-model.sh validate their own
        # HOME/XDG/TUTORBOARD_MODELS before writing or reading a path.
        envwork = os.path.join(base, "shell-paths")
        envbin = os.path.join(envwork, "bin")
        envhome = os.path.join(envwork, "account-home")
        envcwd = os.path.join(envwork, "cwd")
        os.makedirs(envbin)
        os.makedirs(envhome)
        os.makedirs(envcwd)
        getent = os.path.join(envbin, "getent")
        write(getent, "#!/bin/sh\nprintf '%%s\\n' 'u:x:1:1::%s:/bin/sh'\n"
              % envhome)
        os.chmod(getent, 0o755)
        base_env = dict(os.environ)
        for key in ("XDG_BIN_HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME",
                    "TUTORBOARD_MODELS", "ATLAS_AI_CONFIG_URL",
                    "TUTORBOARD_COURSES", "BOARD_STATE_DIR",
                    "TUTORBOARD_LOG"):
            base_env.pop(key, None)
        base_env["PATH"] = envbin + os.pathsep + os.environ.get("PATH", "")
        base_env["TMPDIR"] = envwork

        def bad_env(changes):
            e = dict(base_env)
            e.update(changes)
            return e

        install_sh = os.path.join(ATLAS, "board", "install.sh")
        for label, changes in (
                ("relative", {"HOME": "badenvtoken-home",
                              "XDG_BIN_HOME": "badenvtoken-bin"}),
                ("control",
                 {"HOME": os.path.join(envwork, "badenvtoken-home\x01"),
                  "XDG_BIN_HOME": os.path.join(envwork, "badenvtoken-bin\x01")}),
                ("traversal",
                 {"HOME": os.path.join(envwork, "..", "badenvtoken-home"),
                  "XDG_BIN_HOME": os.path.join(envwork, "..", "badenvtoken-bin")})):
            p = subprocess.run([bash, install_sh], cwd=envcwd,
                               env=bad_env(changes),
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               universal_newlines=True, timeout=60)
            leaked = [n for n in os.listdir(envcwd) if "badenvtoken" in n]
            check("install.sh ignores %s HOME/XDG_BIN_HOME" % label,
                  p.returncode == 0
                  and os.path.islink(os.path.join(envhome, ".local", "bin",
                                                  "board"))
                  and not leaked, (p.returncode, p.stdout, leaked))
        p = subprocess.run([bash, install_sh, "--plist"], cwd=envcwd,
                           env=bad_env({"HOME": "badenvtoken-home",
                                        "XDG_BIN_HOME": "badenvtoken-bin",
                                        "TUTORBOARD_LOG": "badenvtoken-log"}),
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           universal_newlines=True, timeout=60)
        check("install.sh --plist uses the safe home, not raw env text",
              p.returncode == 0 and envhome in p.stdout
              and "badenvtoken" not in p.stdout, (p.returncode, p.stdout))
        if os.name == "posix":
            injected = os.path.join(envwork, "injected")
            hostile_root = os.path.join(
                envwork,
                'repo"); import os; os.system("touch ' + injected + '"); ("')
            os.makedirs(os.path.join(hostile_root, "bin"), exist_ok=True)
            shutil.copyfile(install_sh,
                            os.path.join(hostile_root, "install.sh"))
            mini = os.path.join(envwork, "mini-bin")
            os.makedirs(mini, exist_ok=True)
            for exe in ("python3", "id", "dirname", "chmod", "mkdir", "ln"):
                found = shutil.which(exe)
                if found:
                    try:
                        os.symlink(os.path.realpath(found),
                                   os.path.join(mini, exe))
                    except OSError:
                        pass
            write(os.path.join(mini, "getent"),
                  "#!/bin/sh\nprintf '%%s\\n' 'u:x:1:1::%s:/bin/sh'\n"
                  % envhome)
            os.chmod(os.path.join(mini, "getent"), 0o755)
            p = subprocess.run([bash, os.path.join(hostile_root, "install.sh")],
                               cwd=envcwd,
                               env={"HOME": envhome, "PATH": mini,
                                    "TMPDIR": envwork},
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               universal_newlines=True, timeout=60)
            check("install.sh passes a hostile repo root through the "
                  "environment, never Python source",
                  p.returncode == 0 and not os.path.exists(injected),
                  (p.returncode, p.stdout))

        brepo = os.path.join(envwork, "bootstrap-repo")
        write(os.path.join(brepo, "board", "bootstrap.sh"),
              read(os.path.join(ATLAS, "board", "bootstrap.sh")))
        bscript = os.path.join(brepo, "board", "bootstrap.sh")
        write(os.path.join(envcwd, "badenvtoken-xdg", "tutor-board",
                           "config.json"),
              '{"ai_config_url": "http://u@host:8080/x"}')
        p = subprocess.run([bash, bscript, "--private-only"], cwd=envcwd,
                           env=bad_env({"HOME": "badenvtoken-home",
                                        "XDG_CONFIG_HOME": "badenvtoken-xdg"}),
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           universal_newlines=True, timeout=60)
        check("bootstrap.sh ignores a relative HOME/XDG_CONFIG_HOME",
              p.returncode == 0 and "must use https" not in p.stdout,
              (p.returncode, p.stdout))
        shutil.rmtree(os.path.join(envcwd, "badenvtoken-xdg"),
                      ignore_errors=True)
        cfg_home = os.path.join(envhome, ".config", "tutor-board",
                                "config.json")
        write(cfg_home, '{"ai_config_url": "http://u@host:8080/x"}')
        p = subprocess.run([bash, bscript, "--private-only"], cwd=envcwd,
                           env=bad_env({
                               "HOME": os.path.join(envwork,
                                                    "badenvtoken-home\x01"),
                               "XDG_CONFIG_HOME": os.path.join(
                                   envwork, "badenvtoken-xdg\x01")}),
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           universal_newlines=True, timeout=60)
        check("bootstrap.sh falls back to the safe home config and refuses "
              "the bad scheme",
              p.returncode == 2 and "must use https" in p.stdout
              and not os.path.exists(os.path.join(envwork,
                                                  "badenvtoken-xdg\x01")),
              (p.returncode, p.stdout))
        os.remove(cfg_home)

        speech_sh = os.path.join(ATLAS, "scripts", "speech-model.sh")
        fetch = os.path.join(envbin, "model-fetch")
        write(fetch, '#!/bin/sh\nprintf "model bytes" >"$2"\n')
        os.chmod(fetch, 0o755)
        sha = hashlib.sha256(b"model bytes").hexdigest()
        model_dest = os.path.join(envhome, ".local", "share", "tutor-board",
                                  "models", "ggml-small-q5_1.bin")
        for label, changes in (
                ("relative", {"HOME": "badenvtoken-home",
                              "TUTORBOARD_MODELS": "badenvtoken-models"}),
                ("control",
                 {"HOME": os.path.join(envwork, "badenvtoken-home\x01"),
                  "TUTORBOARD_MODELS": os.path.join(
                      envwork, "badenvtoken-models\x01")}),
                ("traversal",
                 {"HOME": os.path.join(envwork, "..", "badenvtoken-home"),
                  "TUTORBOARD_MODELS": os.path.join(
                      envwork, "..", "badenvtoken-models")})):
            if os.path.exists(model_dest):
                os.remove(model_dest)
            e = bad_env(changes)
            e.update(SPEECH_MODEL_FETCH=fetch, SPEECH_MODEL_SHA256=sha)
            p = subprocess.run([bash, speech_sh], cwd=envcwd, env=e,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               universal_newlines=True, timeout=60)
            leaked = [n for n in os.listdir(envcwd) if "badenvtoken" in n]
            check("speech-model.sh ignores %s HOME/TUTORBOARD_MODELS" % label,
                  p.returncode == 0 and os.path.exists(model_dest)
                  and not leaked, (p.returncode, p.stdout, leaked))

    setup_cases = [
        ("relative HOME", {"HOME": "badsetuptoken-home",
                           "USERPROFILE": "badsetuptoken-home"},
         ("home",), "badsetuptoken"),
        ("control HOME", {"HOME": os.path.join(probe_work, "badsetuptoken-home\x01"),
                          "USERPROFILE": os.path.join(probe_work, "badsetuptoken-home\x01")},
         ("home",), "badsetuptoken"),
        ("relative XDG_CONFIG_HOME", {"XDG_CONFIG_HOME": "badsetuptoken-xdg"},
         ("xdg",), "badsetuptoken"),
        ("control XDG_CONFIG_HOME",
         {"XDG_CONFIG_HOME": os.path.join(probe_work, "badsetuptoken-xdg\x01")},
         ("xdg",), "badsetuptoken"),
        ("traversal XDG_CONFIG_HOME",
         {"XDG_CONFIG_HOME": os.path.join(probe_work, "..", "badsetuptoken-xdg")},
         ("xdg",), "badsetuptoken"),
        ("relative BOARD_STATE_DIR", {"BOARD_STATE_DIR": "badsetuptoken-state"},
         ("state",), "badsetuptoken"),
        ("control BOARD_STATE_DIR",
         {"BOARD_STATE_DIR": os.path.join(probe_work, "badsetuptoken-state\x01")},
         ("state",), "badsetuptoken"),
        ("traversal BOARD_STATE_DIR",
         {"BOARD_STATE_DIR": os.path.join(probe_work, "..", "badsetuptoken-state")},
         ("state",), "badsetuptoken"),
    ]
    for label, changes, keys_, token in setup_cases:
        env = probe_env(changes)
        code, out = run_probe(SETUP_PROBE, env)
        try:
            said = json.loads(out.strip().splitlines()[-1])
        except (ValueError, IndexError):
            said = None
        check("setup %s path is refused or ignored safely" % label,
              code == 0 and isinstance(said, dict)
              and all(refused_or_safe(said, k, token) for k in keys_),
              (code, out, said))
    win_env = probe_env({"TUTORBOARD_PLATFORM": "win32",
                         "USERPROFILE": "badsetuptoken-profile"})
    win_env.pop("HOME", None)
    code, out = run_probe(SETUP_PROBE, win_env)
    try:
        said = json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        said = None
    check("setup relative USERPROFILE on a Windows-like host is refused or "
          "ignored safely",
          code == 0 and isinstance(said, dict)
          and refused_or_safe(said, "home", "badsetuptoken"),
          (code, out, said))
    win_env = probe_env({"TUTORBOARD_PLATFORM": "win32",
                         "USERPROFILE": os.path.join(probe_work,
                                                     "badsetuptoken-p\x01")})
    win_env.pop("HOME", None)
    code, out = run_probe(SETUP_PROBE, win_env)
    try:
        said = json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        said = None
    check("setup control USERPROFILE on a Windows-like host is refused or "
          "ignored safely",
          code == 0 and isinstance(said, dict)
          and refused_or_safe(said, "home", "badsetuptoken"),
          (code, out, said))

    # Windows-spelled absolute env paths under a win32 override on a POSIX
    # host must not become relative host paths: setup refuses them and nothing
    # is created under the working directory; paths falls back safely. On a
    # real Windows host those paths are ordinary absolute paths and are
    # accepted, so the check belongs to POSIX hosts with a win32 override.
    if sys.platform != "win32":
        winspell_work = os.path.join(base, "winspell-env")
        winspell_home = os.path.join(winspell_work, "home")
        winspell_tmp = os.path.join(winspell_work, "tmp")
        os.makedirs(winspell_home)
        os.makedirs(winspell_tmp)
        winspell_env = synthetic_env(
            "win32", winspell_home, winspell_tmp,
            minimal_path(winspell_work, "win32"), gitconfig)
        for label, changes in (
                ("HOME/USERPROFILE", {
                    "HOME": r"C:\Users\friend",
                    "USERPROFILE": r"C:\Users\friend"}),
                ("XDG_CONFIG_HOME", {
                    "XDG_CONFIG_HOME": r"C:\Users\friend\xdg"}),
                ("BOARD_STATE_DIR", {
                    "BOARD_STATE_DIR": r"C:\Users\friend\state"})):
            e = dict(winspell_env)
            e.update(changes)
            code, out = run_board(e, "setup", cwd=winspell_work)
            leaked = [n for n in os.listdir(winspell_work)
                      if n.lower().startswith("c:")]
            check("win32-override setup refuses Windows-spelled %s without "
                  "creating a relative dir" % label,
                  code != 0 and "absolute" in out and not leaked, (out, leaked))
        for label, changes in (
                ("HOME", {"HOME": r"C:\Users\winspell",
                          "USERPROFILE": r"C:\Users\winspell"}),
                ("XDG", {"XDG_CONFIG_HOME": r"C:\Users\winspell\xdg"}),
                ("state", {"BOARD_STATE_DIR": r"C:\Users\winspell\state"})):
            env = probe_env({"TUTORBOARD_PLATFORM": "win32"})
            env.update(changes)
            code, out = run_probe(SETUP_PROBE, env)
            try:
                said = json.loads(out.strip().splitlines()[-1])
            except (ValueError, IndexError):
                said = None
            keys_ = ("home",) if label == "HOME" else (
                ("xdg",) if label == "XDG" else ("state",))
            check("setup refuses Windows-spelled %s under win32 override" % label,
                  code == 0 and isinstance(said, dict)
                  and all(refused_or_safe(said, k, "winspell") for k in keys_),
                  (code, out, said))
        winspell_paths = probe_env({
            "TUTORBOARD_PLATFORM": "win32",
            "HOME": r"C:\Users\winspell",
            "USERPROFILE": r"C:\Users\winspell",
            "XDG_CONFIG_HOME": r"C:\Users\winspell\xdg",
            "BOARD_STATE_DIR": r"C:\Users\winspell\state"})
        code, out = run_probe(PATHS_PROBE, winspell_paths)
        try:
            said = json.loads(out.strip().splitlines()[-1])
        except (ValueError, IndexError):
            said = None
        check("paths falls back safely for Windows-spelled env paths under a "
              "win32 override",
              code == 0 and isinstance(said, dict)
              and all(safe_abs_path(v, "winspell") for v in said.values()),
              (code, out, said))

    # =====================================================================
    # 2d. Windows-like coding checks and the textbook bash guard
    # =====================================================================
    from tutorboard import code as coding
    from tutorboard.course import book as course_book, config as course_config

    saved_plat = os.environ.get("TUTORBOARD_PLATFORM")
    try:
        os.environ["TUTORBOARD_PLATFORM"] = "win32"
        check("CHECK_PROGRAMS carries the Windows launchers",
              all(x in course_config.CHECK_PROGRAMS
                  for x in ("cmd", "python", "py", "python3", "bash")),
              course_config.CHECK_PROGRAMS)
        check("cmd, python and py are accepted check programs",
              all(course_config.check_program(x)
                  for x in ("cmd", "python", "py")))
        for argv in (["python", "x.py"], ["cmd", "x.bat"],
                     ["py", "-3", "x.py"]):
            chk, probs = course_config.clean_check({"all": argv})
            check("clean_check accepts %r on Windows" % argv,
                  chk is not None and not probs and chk.get("all") == argv,
                  (chk, probs))
        check("check_program rejects drive-relative and drive-qualified "
              "paths",
              not course_config.check_program("D:evil.cmd")
              and not course_config.check_program("C:evil.py")
              and not course_config.check_program("C:\\Users\\x\\evil.cmd"))
        for bad in ("%USERPROFILE%\\x.py", "%TEMP%/a", "$HOME/x", "~/x",
                    "../x", "/abs/x", "C:\\Users\\x",
                    "D:evil.py", "D:evil.cmd", "c:evil.py"):
            chk, probs = course_config.clean_check({"all": ["python", bad]})
            check("clean_check rejects workspace escape %r" % bad,
                  chk is None and probs
                  and any("outside the workspace" in p for p in probs),
                  (chk, probs))
        for bad in ("x\x01.py", "x\x7f.py", "x\n.py"):
            chk, probs = course_config.clean_check({"all": ["python", bad]})
            check("clean_check rejects control character in %r" % bad,
                  chk is None and probs
                  and any("outside the workspace" in p for p in probs),
                  (chk, probs))
        chk, probs = course_config.clean_check("python x\x01.py")
        check("clean_check rejects a control character in a string check",
              chk is None and probs
              and any("outside the workspace" in p for p in probs),
              (chk, probs))
        chk, probs = course_config.clean_check("python %USERPROFILE%\\x.py")
        check("clean_check rejects % expansion in a string check",
              chk is None and probs
              and any("outside the workspace" in p for p in probs),
              (chk, probs))
        for badline in ("python ..\\x.py", "python \\abs\\x.py",
                        'python "..\\x.py"', "python ..\\dir\\x.py",
                        "python sub\\..\\x.py", "python ^..\\x.py",
                        "python ^\\abs\\x.py", "python C^:Users\\x.py",
                        "python ^%USERPROFILE^%\\x.py"):
            chk, probs = course_config.clean_check(badline)
            check("clean_check rejects backslash escape in string check %r"
                  % badline,
                  chk is None and probs
                  and any("outside the workspace" in p for p in probs),
                  (chk, probs))
        chk, probs = course_config.clean_check("python sub\\x.py")
        check("clean_check accepts a workspace-relative backslash string check",
              chk is not None and not probs, (chk, probs))
        chk, probs = course_config.clean_check("echo hi")
        check("clean_check runs a string command through cmd on Windows",
              chk is not None and not probs
              and chk.get("all", [""])[0] == "cmd"
              and "/c" in chk.get("all", []) and "bash" not in chk.get("all", []),
              (chk, probs))

        chk_root = os.path.join(base, "win-check-root")
        os.makedirs(chk_root, exist_ok=True)
        argv, _env = coding._argv_env(chk_root, {"argv": ["python", "x.py"]})
        check("a .py check runs through sys.executable on Windows",
              argv and os.path.normcase(argv[0]) == os.path.normcase(sys.executable)
              and argv[1:] == ["x.py"], argv)
        argv, _env = coding._argv_env(chk_root, {"argv": ["py", "x.py"]})
        check("a py-launcher check resolves to sys.executable",
              argv and os.path.normcase(argv[0]) == os.path.normcase(sys.executable),
              argv)
        argv, _env = coding._argv_env(chk_root, {"argv": ["cmd", "x.bat"]})
        check("a cmd check keeps argv[0] as cmd, not <root>/cmd",
              argv == ["cmd", "x.bat"], argv)
        argv, _env = coding._argv_env(chk_root,
                                      {"argv": ["tools/check.py", "arg"]})
        check("a workspace .py script is run through sys.executable",
              argv and os.path.normcase(argv[0]) == os.path.normcase(sys.executable)
              and argv[1:] == [os.path.join(chk_root, "tools/check.py"), "arg"],
              argv)
        cargv = coding.check_argv(chk_root, "tools/check.py")
        check("check_argv gives a .py script through sys.executable",
              cargv[0] == sys.executable
              and cargv[1] == os.path.join(chk_root, "tools/check.py"), cargv)
        cargv = coding.check_argv(chk_root, "tools/check.cmd")
        check("check_argv runs a .cmd script as itself on Windows",
              cargv == [os.path.join(chk_root, "tools/check.cmd")], cargv)
        for badword in ("a&calc", "x %PATH%", 'q"x', "line1\nline2"):
            refused = None
            try:
                coding._argv_env(chk_root, {"argv": ["tools/check.cmd",
                                                     badword]})
            except ValueError as exc:
                refused = str(exc)
            check("a .cmd check refuses cmd.exe metacharacter %r" % badword,
                  refused is not None, refused)
        cargv, _env = coding._argv_env(chk_root,
                                       {"argv": ["tools/check.cmd", "plain"]})
        check("a .cmd check accepts plain literal arguments",
              cargv == [os.path.join(chk_root, "tools/check.cmd"), "plain"],
              cargv)
        got = coding.run_check(chk_root, {"script": "tools/check.rb"})
        check("a script type Windows cannot run gets a clean error",
              got.get("exit") == 127
              and any("Windows" in l for l in got.get("output") or []), got)

        # book.ingest on Windows refuses the bash split/scaffold step cleanly
        # and never calls subprocess.
        book_root = os.path.join(base, "win-book")
        os.makedirs(os.path.join(book_root, "textbook"), exist_ok=True)
        write(os.path.join(book_root, "textbook", "Book.pdf"), "%PDF\n")
        saved_book = {}
        ran = []

        def fake_run(*a, **kw):
            ran.append((a, kw))
            raise AssertionError("subprocess.run called on Windows ingest")

        def fake_index(pdf, items, pages, ocr, failed, sha):
            return {"pdf": "Book.pdf", "pages": 1,
                    "chapters": [{"num": "01", "first": 1, "last": 1,
                                  "title": "One"}],
                    "sections": [], "exercises": [], "labels": [], "doubts": []}

        patches = {
            "sha256": lambda p: "abc",
            "npages": lambda p: 1,
            "outline": lambda p: [],
            "extract": lambda pdf, text, total, sha, note=None: (["text"], [], []),
            "build_index": fake_index,
            "subprocess": type("S", (), {"run": staticmethod(fake_run)})(),
        }
        try:
            for name, val in patches.items():
                saved_book[name] = getattr(course_book, name)
                setattr(course_book, name, val)
            refused = None
            try:
                course_book.ingest(book_root, say=lambda l: None)
            except course_book.Refused as exc:
                refused = str(exc)
            except Exception as exc:                         # noqa: BLE001
                refused = "WRONG: %r" % (exc,)
            check("book.ingest on Windows refuses bash split/scaffold with a "
                  "clean error and runs no subprocess",
                  refused is not None and not refused.startswith("WRONG:")
                  and "Windows" in refused and "bash" in refused.lower()
                  and not ran, (refused, ran))
        finally:
            for name, val in saved_book.items():
                setattr(course_book, name, val)
    finally:
        if saved_plat is None:
            os.environ.pop("TUTORBOARD_PLATFORM", None)
        else:
            os.environ["TUTORBOARD_PLATFORM"] = saved_plat

    # =====================================================================
    # 2b. TUTORBOARD_PLATFORM is an exact whitelist; launchers escape hostile
    # =====================================================================
    saved_plat = os.environ.get("TUTORBOARD_PLATFORM")
    try:
        detected = platforms._normalize(sys.platform)
        for good in ("darwin", "linux", "win32"):
            os.environ["TUTORBOARD_PLATFORM"] = good
            check("TUTORBOARD_PLATFORM=%s is honoured exactly" % good,
                  platforms.platform_name() == good
                  and platforms.is_windows() == (good == "win32")
                  and platforms.is_mac() == (good == "darwin")
                  and platforms.is_posix() == (good != "win32"))
        for bad in ("WIN32", "Win32", "darwin ", " linux", "win64",
                    "win32;id", "win32\n", "../win32", "darwin\r", "",
                    "mac", "linux2"):
            os.environ["TUTORBOARD_PLATFORM"] = bad
            got = platforms.platform_name()
            check("TUTORBOARD_PLATFORM=%r is not accepted" % bad,
                  got == detected, (got, detected))
    finally:
        if saved_plat is None:
            os.environ.pop("TUTORBOARD_PLATFORM", None)
        else:
            os.environ["TUTORBOARD_PLATFORM"] = saved_plat

    saved_plat = os.environ.get("TUTORBOARD_PLATFORM")
    try:
        os.environ["TUTORBOARD_PLATFORM"] = "win32"
        hdir = os.path.join(base, "host dir & 100% ^caret")
        bpath = os.path.join(hdir, "board.cmd")
        ppath = os.path.join(hdir, "py & 50% ^x.exe")
        text = setupcmd._launcher_text(bpath, ppath)
        want_py = ppath.replace("%", "%%")
        want_bd = bpath.replace("%", "%%")
        check("win32 launcher quotes hostile paths, doubles % and disables "
              "delayed expansion",
              text.startswith("@echo off\r\nsetlocal DisableDelayedExpansion\r\n")
              and ('"%s" "%s" %%*' % (want_py, want_bd)) in text
              and "&" in text and "^" in text, text)
        check("_cmd_arg leaves & ^ | < > literal inside quotes and doubles %",
              setupcmd._cmd_arg(r"C:\A & 100% ^x|y<z>q", "p")
              == r"C:\A & 100%% ^x|y<z>q")
        sq_board = os.path.join(hdir, "board 'q' !x.cmd")
        sq_py = os.path.join(hdir, "py 'q' !x & 50% ^y.exe")
        sq_text = setupcmd._launcher_text(sq_board, sq_py)
        check("win32 launcher keeps single quotes and ! literal and doubles %",
              "DisableDelayedExpansion" in sq_text
              and "'q' !x" in sq_text
              and ('"%s"' % sq_py.replace("%", "%%")) in sq_text
              and ('"%s"' % sq_board.replace("%", "%%")) in sq_text, sq_text)
        for badarg in ('C:\\bad"quote\\x', "line\nbreak", "ctl\x01x", ""):
            raised = False
            try:
                setupcmd._cmd_arg(badarg, "p")
            except ValueError:
                raised = True
            check("_cmd_arg refuses %r" % badarg, raised)
        for badpath in ('C:\\bad"quote\\board', "line\nbreak/board",
                        "ctl\x01/board"):
            raised = False
            try:
                setupcmd._launcher_text(badpath, ppath)
            except ValueError:
                raised = True
            check("win32 launcher refuses unsafe path %r" % badpath, raised)

        os.environ["TUTORBOARD_PLATFORM"] = "linux"
        board_arg = os.path.join(hdir, "board script.py")
        py_arg = os.path.join(hdir, "py 'q' $x")
        ltext = setupcmd._launcher_text(board_arg, py_arg)
        check("POSIX launcher shlex-quotes hostile repo and python paths",
              ltext == "#!/bin/sh\nexec %s %s \"$@\"\n" % (
                  shlex.quote(py_arg), shlex.quote(board_arg)), ltext)
        for badpath in ("relative/board", "ctl\x01/board", "line\nbreak/board"):
            raised = False
            try:
                setupcmd._check_path(badpath, "p")
            except ValueError:
                raised = True
            check("_check_path refuses %r" % badpath, raised)
        for badabs in (os.path.join(base, "a", "..", "b"), "../escape"):
            raised = False
            try:
                setupcmd._check_path(badabs, "p")
            except ValueError:
                raised = True
            check("_check_path refuses traversal %r" % badabs, raised)

        if os.name == "posix":
            xdir = os.path.join(base, "exec dir & 100% ^ 'q' $x;z")
            os.makedirs(xdir, exist_ok=True)
            fake_py = os.path.join(xdir, "py 'x' & y")
            os.symlink(os.path.abspath(sys.executable), fake_py)
            script = os.path.join(xdir, "board arg.py")
            write(script, "import json, sys\nprint(json.dumps(sys.argv[1:]))\n")
            launcher = os.path.join(base, "launcher-hostile.sh")
            write(launcher, setupcmd._launcher_text(script, fake_py))
            os.chmod(launcher, 0o755)
            args = ["arg one", "amp&and", "semi;colon", "$HOME",
                    "'quoted'", "100%"]
            p = subprocess.run([launcher] + args, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, universal_newlines=True,
                               timeout=60)
            try:
                got = json.loads(p.stdout.strip().splitlines()[-1])
            except (ValueError, IndexError):
                got = None
            check("the POSIX launcher executes with hostile paths and args intact",
                  p.returncode == 0 and got == args, (p.returncode, p.stdout))
        elif sys.platform == "win32":
            os.environ["TUTORBOARD_PLATFORM"] = "win32"
            wdir = os.path.join(base, "win dir & ^caret")
            os.makedirs(wdir, exist_ok=True)
            wscript = os.path.join(wdir, "board arg.py")
            write(wscript, "import json, sys\nprint(json.dumps(sys.argv[1:]))\n")
            wcmd = os.path.join(wdir, "board.cmd")
            with open(wcmd, "w", encoding="utf-8", newline="") as fh:
                fh.write(setupcmd._launcher_text(wscript, sys.executable))
            args = ["arg one", "two"]
            # CreateProcess runs a .cmd through implicit cmd /c, which strips
            # the first and last quote when several quoted pairs are present;
            # launch the way the board does, with the quarantined line.
            p = subprocess.run(platforms.batch_command_line(wcmd, args),
                               stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, universal_newlines=True,
                               timeout=60)
            try:
                got = json.loads(p.stdout.strip().splitlines()[-1])
            except (ValueError, IndexError):
                got = None
            check("the Windows board.cmd launcher executes with a hostile dir "
                  "and args intact",
                  p.returncode == 0 and got == args, (p.returncode, p.stdout))
    finally:
        if saved_plat is None:
            os.environ.pop("TUTORBOARD_PLATFORM", None)
        else:
            os.environ["TUTORBOARD_PLATFORM"] = saved_plat

    # =====================================================================
    # 3. A fork with an upstream advances main, and leaves session branches
    # =====================================================================
    def make_fork_world(name):
        d = os.path.join(base, name)
        os.makedirs(d)
        upstream = os.path.join(d, "upstream.git")
        origin = os.path.join(d, "origin.git")
        for p in (upstream, origin):
            subprocess.run(["git", "init", "-q", "--bare", "-b", "main", p],
                           check=True, timeout=120)
        seed = os.path.join(d, "seed")
        os.makedirs(seed)
        git(seed, "init", "-q", "-b", "main")
        git_ident(seed)
        write(os.path.join(seed, "README.md"), "seed\n")
        git(seed, "add", "-A")
        git(seed, "commit", "-qm", "seed")
        git(seed, "remote", "add", "upstream", upstream)
        git(seed, "push", "-q", "upstream", "main")
        git(seed, "remote", "add", "fork", origin)
        git(seed, "push", "-q", "fork", "main")

        fork = os.path.join(d, "fork")
        subprocess.run(["git", "clone", "-q", origin, fork], check=True,
                       timeout=120)
        git_ident(fork)
        git(fork, "remote", "add", "upstream", upstream)
        sid = "20261008-120000"
        git(fork, "checkout", "-q", "-b", "session/" + sid)
        write(os.path.join(fork, "session.txt"), "host-local session work\n")
        git(fork, "add", "-A")
        git(fork, "commit", "-qm", "session work")
        git(fork, "checkout", "-q", "main")

        owner = os.path.join(d, "owner")
        subprocess.run(["git", "clone", "-q", upstream, owner], check=True,
                       timeout=120)
        git_ident(owner)
        return {"dir": d, "upstream": upstream, "origin": origin,
                "fork": fork, "owner": owner, "sid": sid}

    def advance_upstream(w):
        write(os.path.join(w["owner"], "owner.txt"), "upstream moves on\n")
        git(w["owner"], "add", "-A")
        git(w["owner"], "commit", "-qm", "owner moves")
        git(w["owner"], "push", "-q", "origin", "main")
        return git(w["upstream"], "rev-parse", "main")

    def session_not_pushed(w):
        origin_refs = git(w["origin"], "for-each-ref", "--format=%(refname)")
        upstream_refs = git(w["upstream"], "for-each-ref", "--format=%(refname)")
        return ("session/" not in origin_refs and "session/" not in upstream_refs
                and bool(git(w["fork"], "branch", "--list",
                             "session/" + w["sid"])))

    w = make_fork_world("fork-gitops")
    said = []
    got = gitops.pull(w["fork"], quiet=True, say=said.append)
    check("a same-tip fork pull is a silent no-op",
          got is True and said == []
          and git(w["fork"], "rev-parse", "HEAD")
          == git(w["upstream"], "rev-parse", "main")
          and git(w["origin"], "rev-parse", "main")
          == git(w["upstream"], "rev-parse", "main"), (got, said))
    check("and a same-tip fork pull pushes no session branch",
          session_not_pushed(w))

    tip = advance_upstream(w)
    old_origin = git(w["fork"], "rev-parse", "HEAD")
    check("the fixture: origin is behind upstream's new tip",
          git(w["origin"], "rev-parse", "main") == old_origin
          and tip != old_origin)
    said = []
    got = gitops.pull(w["fork"], quiet=True, say=said.append)
    check("gitops.pull advances the fork's main to upstream's tip",
          got is True
          and git(w["fork"], "rev-parse", "HEAD") == tip
          and read(os.path.join(w["fork"], "owner.txt")) == "upstream moves on\n",
          (got, said))
    check("gitops.pull fast-forwards origin (the fork) to the same tip",
          git(w["origin"], "rev-parse", "main") == tip)
    check("gitops.pull reports no error lines",
          not any("not synced" in l or "not pushed" in l or "failed" in l.lower()
                  or "error" in l.lower() for l in said), said)
    check("gitops.pull keeps the session branch local and unpublished",
          session_not_pushed(w))

    w2 = make_fork_world("fork-board-pull")
    tip2 = advance_upstream(w2)
    home2 = os.path.join(w2["dir"], "home")
    tmp2 = os.path.join(w2["dir"], "tmp")
    os.makedirs(home2)
    os.makedirs(tmp2)
    env2 = synthetic_env("win32", home2, tmp2,
                         minimal_path(w2["dir"], "win32"), gitconfig)
    p = subprocess.run([sys.executable, BOARD, "pull", "--atlas", w2["fork"]],
                       cwd=w2["fork"], env=env2, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, universal_newlines=True,
                       timeout=240)
    check("`board pull --atlas <fork>` exits 0 and advances main to upstream",
          p.returncode == 0
          and git(w2["fork"], "rev-parse", "HEAD") == tip2
          and os.path.isfile(os.path.join(w2["fork"], "owner.txt")), p.stdout)
    check("`board pull` pushes main to the fork and no session branch",
          git(w2["origin"], "rev-parse", "main") == tip2
          and session_not_pushed(w2), p.stdout)
    check("`board pull` reports no problems",
          not bad_lines(p.stdout), bad_lines(p.stdout))

    # Sync.once advances a fork's main from upstream alone, with origin
    # unchanged, and pushes no session branch.
    ws = make_fork_world("fork-sync-once")
    tip_s = advance_upstream(ws)
    sstate = os.path.join(ws["dir"], "state")
    saved_ai = os.environ.get("ATLAS_AI_CONFIG_URL")
    os.environ["ATLAS_AI_CONFIG_URL"] = ""
    try:
        said = []
        got = sync.Sync(ws["fork"], state_dir=sstate,
                        say=said.append).once()
    finally:
        if saved_ai is None:
            os.environ.pop("ATLAS_AI_CONFIG_URL", None)
        else:
            os.environ["ATLAS_AI_CONFIG_URL"] = saved_ai
    check("Sync.once advances main to upstream's tip when only upstream moved",
          got.get("pulled") is True
          and git(ws["fork"], "rev-parse", "HEAD") == tip_s
          and read(os.path.join(ws["fork"], "owner.txt")) == "upstream moves on\n"
          and git(ws["origin"], "rev-parse", "main") == tip_s,
          (got, said, git(ws["fork"], "log", "--oneline", "-3")))
    check("Sync.once keeps the session branch local and reports no failure",
          session_not_pushed(ws)
          and not any(x in l.lower() for l in said
                      for x in ("failed", "error", "not synced")), said)
    saved_ai = os.environ.get("ATLAS_AI_CONFIG_URL")
    os.environ["ATLAS_AI_CONFIG_URL"] = ""
    try:
        got2 = sync.Sync(ws["fork"], state_dir=sstate,
                         say=lambda m: None).once()
    finally:
        if saved_ai is None:
            os.environ.pop("ATLAS_AI_CONFIG_URL", None)
        else:
            os.environ["ATLAS_AI_CONFIG_URL"] = saved_ai
    check("a second Sync.once with nothing new reports pulled False",
          got2.get("pulled") is False, got2)

    saved_git = gitops._git
    upstream_calls = []

    def fake_upstream_git(root, *args, **kw):
        upstream_calls.append(tuple(args))
        if args[:4] == ("remote", "get-url", "--", "upstream"):
            return 0, "https://example.invalid/owner/Atlas.git"
        if args[:3] == ("ls-remote", "--", "upstream"):
            return 0, "abc123\trefs/heads/main"
        return 1, ""

    try:
        gitops._git = fake_upstream_git
        got = sync.Sync(os.path.join(base, "upstream-stub")).upstream_main()
    finally:
        gitops._git = saved_git
    check("Sync.upstream_main asks fixed upstream with -- separators",
          got == "abc123"
          and all("--" in c for c in upstream_calls)
          and any(c[:4] == ("remote", "get-url", "--", "upstream")
                  for c in upstream_calls)
          and any(c[:3] == ("ls-remote", "--", "upstream")
                  for c in upstream_calls)
          and all(c[-1] != "--" for c in upstream_calls)
          and not any("other" in c for c in upstream_calls),
          (got, upstream_calls))

    # =====================================================================
    # 4. Static checks: CI workflow, clone URLs, optional services
    # =====================================================================
    wf = os.path.join(ATLAS, ".github", "workflows", "windows.yml")
    check(".github/workflows/windows.yml exists", os.path.isfile(wf), wf)
    if os.path.isfile(wf):
        wf_text = read(wf)
        for token in ("windows-latest", "actions/checkout",
                      "actions/setup-python", "python board/bin/board setup",
                      "doctor --dry", "board status",
                      "board/test/run.py core"):
            check("windows.yml contains %r" % token, token in wf_text)
        check("windows.yml runs setup twice",
              wf_text.count("python board/bin/board setup") >= 2)
        check("windows.yml has no tabs", "\t" not in wf_text)
        uses = re.findall(r"^\s*-?\s*uses:\s*(\S+)", wf_text, re.M)
        check("windows.yml pins every action by commit SHA",
              bool(uses) and all(
                  re.match(r"^[^@\s]+@[0-9a-f]{40}$", u) for u in uses), uses)
        check("windows.yml checks out the repository and sets up Python",
              any(u.startswith("actions/checkout@") for u in uses)
              and any(u.startswith("actions/setup-python@") for u in uses),
              uses)
        check("windows.yml runs on windows-latest with setup twice, doctor, "
              "status and core tests",
              "runs-on: windows-latest" in wf_text
              and wf_text.count("python board/bin/board setup") >= 2
              and "board doctor --dry" in wf_text
              and "board status" in wf_text
              and "board/test/run.py core" in wf_text)
        run_text = []
        in_run, run_indent = False, 0
        for line in wf_text.splitlines():
            if in_run:
                indent = len(line) - len(line.lstrip(" "))
                if line.strip() and indent <= run_indent:
                    in_run = False
                else:
                    run_text.append(line)
                    continue
            m = re.match(r"^(\s*)run:\s*(.*)$", line)
            if m and not m.group(2).strip():
                in_run, run_indent = True, len(m.group(1))
            elif m:
                run_text.append(m.group(2))
        joined = "\n".join(run_text)
        check("windows.yml run steps interpolate no expressions or [object "
              "Object]",
              "${{" not in joined and "[object Object]" not in wf_text,
              joined[:600])
        ignored = subprocess.run(
            ["git", "check-ignore", "-q", "--",
             ".github/workflows/windows.yml"], cwd=ATLAS,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
        check("windows.yml is not gitignored", ignored != 0)

    readme = read(os.path.join(ATLAS, "README.md"))
    check("README offers a friend's own clone URL or fork placeholder",
          bool(re.search(r"git clone <[^>\n]+>", readme)))
    check("README documents the cross-platform board setup and optional "
          "ai-config",
          bool(re.search(r"python3? board/bin/board setup", readme))
          and "`ai-config` is optional" in readme
          and "only when" in readme and "This MacBook Air is the only brain"
          not in readme)
    board_readme = read(os.path.join(ATLAS, "board", "README.md"))
    check("board README says absent ai-config is optional, not a problem",
          "ai-config: not present (optional)" in board_readme)
    handoff = read(os.path.join(ATLAS, "HANDOFF.md"))
    check("HANDOFF has the on-the-glass lines for a second tailnet",
          "second tailnet" in handoff
          and "Two boards on one tailnet use distinct" in handoff
          and "--name" in handoff)
    stale_phrases = {
        "board/tutorboard/audit.py": (
            "sessions/ is the Mac's own", "stays on the Mac"),
        "board/tutorboard/sessions.py": ("A session is Mac-only",),
        "board/tutorboard/sync.py": ("sync.py -- the Mac's git sync",),
        "board/tutorboard/gitops.py": ("The Mac's timed pull",),
        "board/tutorboard/course/walk.py": ("Mac-only sessions",),
        "board/tutorboard/runner/prompts/code.md": (
            "on this Mac", "Where the student codes on this Mac"),
        "board/tutorboard/code.py": (
            "coaches from the Mac", 'VIBE = "from the Mac"'),
        "board/bin/board": ("copy a PDF on this Mac",),
        "board/tutorboard/speech/witness.py": (
            "local Mac speech", "this Mac"),
        "board/tutorboard/agents/speech.py": ("this Mac",),
        "board/tutorboard/server/hub.py": ("The Mac's sync",),
        "board/tutorboard/server/routes/machines.py": ("The Mac's sync",),
        "board/tutorboard/server/routes/writing.py": ("the Mac's own disk",),
        "board/test/run.py": ("outside core are Mac-only",),
        "board/install.sh": (
            "A Mac runs the board; nothing else does",
            "the board runs on the Mac, so nothing is scheduled here"),
        "HANDOFF.md": ("whoever runs a board on their own Mac",),
    }
    leftovers = []
    for rel, phrases in stale_phrases.items():
        try:
            src = read(os.path.join(ATLAS, rel))
        except OSError:
            src = ""
        for phrase in phrases:
            if phrase in src:
                leftovers.append("%s: %s" % (rel, phrase))
    check("product messages and docs carry no stale one-Mac wording",
          not leftovers, leftovers)

    owner_url = "Pirate-Hunter-Zoro/Atlas"
    offenders = []
    scan = [os.path.join(ATLAS, "scripts"),
            os.path.join(ATLAS, "board", "tutorboard")]
    for top in scan:
        for dirpath, _dirs, files in os.walk(top):
            for fn in files:
                if not fn.endswith((".py", ".sh", ".md", ".json", ".yml")):
                    continue
                path = os.path.join(dirpath, fn)
                try:
                    if owner_url in read(path):
                        offenders.append(os.path.relpath(path, ATLAS))
                except OSError:
                    pass
    if owner_url in read(BOARD):
        offenders.append("board/bin/board")
    check("no script or product code hardcodes the owner's clone URL as the only one",
          not offenders, offenders)

    saved_url = os.environ.pop("ATLAS_AI_CONFIG_URL", None)
    good_ai = "https://example.invalid/friend/ai-config.git"
    try:
        for bad in ("-u", "--upload-pack=x", "http://example.invalid/x",
                    "ftp://example.invalid/x", "ext::sh -c x",
                    "ext::/bin/sh", "ext::sh", "file::/etc/passwd",
                    "git::foo", "https://-host/x",
                    "ssh://-oProxyCommand=id/x", "user@-host:path",
                    "user@host:-path", "user@host:ext::/bin/sh",
                    "https://example.invalid/a b",
                    "https://example.invalid/a\nb",
                    "https://example.invalid/a\x01b", "/tmp/a\x1fb",
                    " https://example.invalid/x",
                    "https://example.invalid/x ",
                    "\nhttps://example.invalid/x",
                    "https://example.invalid/x\n",
                    "\thttps://example.invalid/x",
                    " https://example.invalid/x\n",
                    "C:relative-not-a-drive-path"):
            os.environ["ATLAS_AI_CONFIG_URL"] = bad
            check("ai_config_url refuses %r" % bad,
                  gitops.ai_config_url() is None, gitops.ai_config_url())
        for good in (good_ai,
                     "ssh://git@example.invalid/friend/ai-config.git",
                     "file:///tmp/ai-config",
                     "git://example.invalid/friend/ai-config.git",
                     "git@example.invalid:friend/ai-config.git",
                     "/tmp/ai-config-local", "./ai-config-local",
                     "~/ai-config-local",
                     r"C:\Users\friend\ai-config"):
            os.environ["ATLAS_AI_CONFIG_URL"] = good
            check("ai_config_url accepts %r" % good,
                  gitops.ai_config_url() == good, gitops.ai_config_url())
        old_cfg = paths.CONFIG
        cfg_file = os.path.join(base, "ai-config-cfg.json")
        paths.CONFIG = cfg_file
        try:
            os.environ.pop("ATLAS_AI_CONFIG_URL", None)
            write(cfg_file, json.dumps({"ai_config_url": "ext::/bin/sh"}))
            check("config.json ext:: ai_config_url is refused",
                  gitops.ai_config_url() is None, gitops.ai_config_url())
            write(cfg_file, json.dumps({"ai_config_url": good_ai}))
            check("config.json a good ai_config_url is accepted",
                  gitops.ai_config_url() == good_ai, gitops.ai_config_url())
        finally:
            paths.CONFIG = old_cfg
    finally:
        if saved_url is None:
            os.environ.pop("ATLAS_AI_CONFIG_URL", None)
        else:
            os.environ["ATLAS_AI_CONFIG_URL"] = saved_url

    # adopt_private uses a list argv git clone with -- and never shells.
    class _Done(object):
        returncode = 0
        stdout = ""
        stderr = ""

    adopt_base = os.path.join(base, "adopt-private-base")
    os.makedirs(adopt_base)
    saved_url = os.environ.get("ATLAS_AI_CONFIG_URL")
    clones = []

    def fake_clone_run(argv, **kw):
        clones.append((list(argv), kw))
        return _Done()

    try:
        os.environ["ATLAS_AI_CONFIG_URL"] = good_ai
        tried = gitops.adopt_private(adopt_base, quiet=True, run=fake_clone_run)
        dest = os.path.join(adopt_base, gitops.AI_CONFIG)
        check("adopt_private clones with list argv, -- before URL and dest, "
              "and no shell",
              tried is True and len(clones) == 1
              and clones[0][0][0] == "git" and "clone" in clones[0][0]
              and "--" in clones[0][0]
              and clones[0][0].index("--") < clones[0][0].index(good_ai)
              and clones[0][0][-2:] == [good_ai, dest]
              and not clones[0][1].get("shell"), clones)
        none_base = os.path.join(base, "adopt-private-none")
        os.makedirs(none_base)
        clones[:] = []
        os.environ["ATLAS_AI_CONFIG_URL"] = ""
        check("adopt_private with no configured URL does nothing",
              gitops.adopt_private(none_base, run=fake_clone_run) is False
              and not clones, clones)
        bad_base = os.path.join(base, "adopt-private-bad")
        os.makedirs(bad_base)
        clones[:] = []
        os.environ["ATLAS_AI_CONFIG_URL"] = "ext::/bin/sh"
        check("adopt_private refuses an ext:: URL without running git",
              gitops.adopt_private(bad_base, run=fake_clone_run) is False
              and not clones, clones)
        filled = os.path.join(base, "adopt-private-filled")
        os.makedirs(os.path.join(filled, gitops.AI_CONFIG))
        write(os.path.join(filled, gitops.AI_CONFIG, "file.txt"), "x\n")
        clones[:] = []
        os.environ["ATLAS_AI_CONFIG_URL"] = good_ai
        check("adopt_private never clones into a non-empty directory",
              gitops.adopt_private(filled, run=fake_clone_run) is False
              and not clones, clones)
    finally:
        if saved_url is None:
            os.environ.pop("ATLAS_AI_CONFIG_URL", None)
        else:
            os.environ["ATLAS_AI_CONFIG_URL"] = saved_url

    # bootstrap.sh validates its URL and --name before doing anything.
    bootstrap_path = os.path.join(ATLAS, "board", "bootstrap.sh")
    bootstrap_src = read(bootstrap_path)
    check("bootstrap.sh has URL and --name validation",
          "ATLAS_AI_CONFIG_URL" in bootstrap_src
          and "--name must be" in bootstrap_src)
    bash_bin = shutil.which("bash")
    if os.name == "posix" and bash_bin:
        bwork = os.path.join(base, "bootstrap-check")
        bhome = os.path.join(bwork, "home")
        os.makedirs(bhome)
        benv = {}
        for k, v in os.environ.items():
            if k.startswith(("ATLAS_", "TUTORBOARD_", "BOARD_")):
                continue
            benv[k] = v
        benv.update(HOME=bhome, USERPROFILE=bhome, GIT_TERMINAL_PROMPT="0")
        for bad in ("ext::/bin/sh", "ext::sh -c x",
                    "http://example.invalid/x", "ftp://example.invalid/x",
                    "http://u@host:8080/x", "ftp://u@host:21/x",
                    "http://u@host/x", "file2://u@host:1/x",
                    "-u", "--upload-pack=x",
                    "https://example.invalid/a b",
                    "https://example.invalid/a\nb",
                    "https://-host/x", "user@-host:path",
                    "user@host:-path", "user@host:ext::/bin/sh",
                    " https://example.invalid/x",
                    "https://example.invalid/x ",
                    "\nhttps://example.invalid/x"):
            e = dict(benv)
            e["ATLAS_AI_CONFIG_URL"] = bad
            p = subprocess.run([bash_bin, bootstrap_path, "--no-clone"],
                               cwd=ATLAS, env=e, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT,
                               universal_newlines=True, timeout=60)
            check("bootstrap.sh refuses URL %r" % bad,
                  p.returncode == 2 and "ATLAS_AI_CONFIG_URL" in p.stdout,
                  (p.returncode, p.stdout))
        for badname in ("a b", "a/b", "a\\b", "a\nb", "a\tb"):
            e = dict(benv)
            e["ATLAS_AI_CONFIG_URL"] = ""
            p = subprocess.run([bash_bin, bootstrap_path, "--no-clone",
                                "--name", badname], cwd=ATLAS, env=e,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               universal_newlines=True, timeout=60)
            check("bootstrap.sh refuses --name %r" % badname,
                  p.returncode == 2 and "--name" in p.stdout,
                  (p.returncode, p.stdout))
    else:
        print("ok   (bootstrap.sh POSIX validation is exercised on POSIX only)")

    setup_src = read(os.path.join(ROOT, "tutorboard", "setupcmd.py"))
    board_src = read(BOARD)
    check("setupcmd writes board.cmd on Windows and treats ai-config as optional",
          "board.cmd" in setup_src and "not present (optional)" in setup_src)
    check("doctor/status make Mac-only services optional off a Mac",
          "tailnet is optional on %s" in board_src
          and "optional (macOS upkeep is not required on %s)" in board_src)
finally:
    if "saved" in globals():
        os.environ.clear()
        os.environ.update(saved)
    shutil.rmtree(base, ignore_errors=True)

print()
if fails:
    print("%d check(s) failed" % len(fails))
    sys.exit(1)
print("a friend hosts their own board on macOS, Linux and Windows, with no "
      "ai-config, Tailscale, brew, launchd or Azure required")
