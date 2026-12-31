"""Finding a TeX installation, wherever this machine happens to have put it.
"""

import glob
import os
import shutil

from . import paths, platforms


def tex_bin_dirs():
    """Every plausible TeX binary directory on this machine, in preference order.

    TinyTeX puts its binaries under an architecture-named directory whose name
    nobody should have to know: `x86_64-linux`, `aarch64-linux`, and so on. Glob
    for it rather than guessing. A TeX under `$HOME` comes first and a system
    one is a bonus. TeX is required on the owner's Mac and optional on Windows
    and Linux, where a TeX already on PATH is used as it is.
    """
    home = platforms.home_dir()
    candidates = []
    for root in (os.path.join(home, ".TinyTeX"),
                 os.path.join(home, ".local", "TinyTeX")):
        candidates.extend(sorted(glob.glob(os.path.join(root, "bin", "*"))))
    if platforms.is_windows():
        local = platforms.safe_abs_path(os.environ.get("LOCALAPPDATA")) \
            or os.path.join(home, "AppData", "Local")
        for pattern in (
                os.path.join(local, "Programs", "MiKTeX", "miktex", "bin", "*"),
                os.path.join(local, "Programs", "TeXLive", "*", "bin", "win32")):
            candidates.extend(sorted(glob.glob(pattern)))
    else:
        # Homebrew's `texlive` formula is the Mac's whole TeX Live owned by the
        # user rather than root. Come before `/usr/local/texlive`, where a
        # BasicTeX left by the `basictex` cask has no latexmk and a `tlmgr`
        # that needs sudo.
        if platforms.is_mac():
            for prefix in ("/opt/homebrew", "/usr/local"):
                candidates.append(os.path.join(prefix, "opt", "texlive", "bin"))
        candidates.extend(sorted(glob.glob("/usr/local/texlive/*/bin/*")))
    return [d for d in candidates if os.path.isdir(d)]


def tex_env(extra_inputs=(), env=None):
    """A copy of the environment with TeX on PATH and TEXINPUTS set."""
    env = dict(env or os.environ)
    dirs = tex_bin_dirs()
    if dirs:
        env["PATH"] = os.pathsep.join(dirs + [env.get("PATH", "")])
    inputs = [p for p in extra_inputs if p]
    if inputs:
        env["TEXINPUTS"] = os.pathsep.join(inputs + [env.get("TEXINPUTS", "")])
    return env


def have_tex(env=None):
    env = env or tex_env()
    path = env.get("PATH", "")
    return all(shutil.which(x, path=path) for x in ("latex", "pdflatex", "dvisvgm"))
