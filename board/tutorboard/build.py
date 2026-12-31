"""`board build <file>`: the one builder for a course's LaTeX.

    .tex   pdflatex, beside the source. Twice, and a third time when the log
           says "Rerun".

Output lands beside the source. Nothing else in board/ runs a compiler.

Only a course homework write-up and a chapter's own `.tex` are built here;
project documentation is Markdown, and Markdown is never built. A media
subject holds no LaTeX and no PDF either: its guide is its own Story page.
"""

import os
import re
import shutil
import subprocess
import time

from . import paths, subjects, tex

# ---------------------------------------------------------------------------
# Where a document lives
# ---------------------------------------------------------------------------


def subject_of(path):
    """The subject a file belongs to: a directory directly under `courses/`,
    `projects/`, ... Falling back to the nearest directory holding
    `tutorboard.json`, then to the file's own directory."""
    here = os.path.dirname(os.path.abspath(path))
    d = here
    while True:
        parent = os.path.dirname(d)
        if parent == d:
            break
        # A subject is a directory directly under one of `subjects.DIRS`.
        if os.path.basename(parent) in dict(subjects.DIRS):
            return d
        d = parent
    d = here
    while True:
        if os.path.isfile(os.path.join(d, "tutorboard.json")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return here
        d = parent


# ---------------------------------------------------------------------------
# LaTeX
# ---------------------------------------------------------------------------

TEX_TIMEOUT = 180

# What pdflatex writes beside a document, removed after a good build. `.bbl`
# is not here: it can be a hand-supplied file, and nothing here runs bibtex.
SCRATCH = (".aux", ".log", ".out", ".toc", ".nav", ".snm", ".vrb", ".lof",
           ".lot", ".fls", ".fdb_latexmk", ".synctex.gz")

NO_TEX = ("No LaTeX on this machine: %s is in none of the places a TeX "
          "gets installed (`board doctor` lists them). Nothing is wrong with "
          "the document -- the source is written and safe, and it will "
          "typeset on a machine that has one.")

# What a source's preamble says about how to compile it. A write-up's
# accessible copy needs fontspec and OpenDyslexic, so it asks for xelatex.
_XELATEX_MARK = "% board-engine: xelatex"
_ACCESSIBLE_RE = re.compile(r"\\usepackage\s*(?:\[[^\]]*\]\s*)?\{\s*accessible\s*\}")
_HEAD_LINES = 40

# A beamer source is a deck, never a document: refusing it here keeps the
# removed paper/deck machinery from creeping back through `board build`.
_CLASS_LINES = 200
_COMMENT_RE = re.compile(r"(?<!\\)%.*")
_BEAMER_RE = re.compile(
    r"\\documentclass\s*(?:\[[^\]]*\]\s*)?\{\s*beamer\s*\}")


def document_class(path):
    """The class a `.tex` declares, or "": comments are stripped first, so a
    commented-out `\\documentclass{beamer}` is not the class."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            head = "".join(fh.readline() for _ in range(_CLASS_LINES))
    except OSError:
        return ""
    head = "\n".join(_COMMENT_RE.sub("", line) for line in head.splitlines())
    if _BEAMER_RE.search(head):
        return "beamer"
    m = re.search(r"\\documentclass\s*(?:\[[^\]]*\]\s*)?\{\s*([^}]+?)\s*\}",
                  head)
    return m.group(1).strip() if m else ""


def subject_kind(path):
    """`course`, `project` or `media` for the subject `path` sits in, else ""."""
    subject = subject_of(path)
    return subjects.kind_of(subject, base=os.path.dirname(os.path.dirname(subject)))


def engine_for(path):
    """The TeX engine a `.tex` needs: `xelatex` when its first 40 lines say
    `% board-engine: xelatex` or load the `accessible` package, else
    `pdflatex`."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            head = "".join(fh.readline() for _ in range(_HEAD_LINES))
    except OSError:
        return "pdflatex"
    if _XELATEX_MARK in head or _ACCESSIBLE_RE.search(head):
        return "xelatex"
    return "pdflatex"


def tex_env_for(source):
    """TeX on PATH, and TEXINPUTS holding the subject's `latex/` (where
    `coursemacros.sty` lives) and the board's `tex/`, the subject first. A
    subject compiled from a session's branch worktree also sees the main
    checkout's `latex/`: the owner's shared macros live there, beside the
    subject they start from."""
    folders = [os.path.join(subject_of(source), "latex")]
    try:
        from . import sessionbranch                        # local: light here
        inner = sessionbranch.base_for_path(subject_of(source))
        if inner:
            main_root = sessionbranch.main_root(inner)
            if main_root and main_root != inner:
                rel = os.path.relpath(os.path.realpath(subject_of(source)),
                                      os.path.realpath(inner))
                if not rel.startswith(".."):
                    folders.append(os.path.join(main_root, rel, "latex"))
    except (OSError, ValueError):
        pass
    folders.append(os.path.join(paths.TOOL, "tex"))
    seen, extra = set(), []
    for d in folders:
        real = os.path.realpath(d)
        if real not in seen and os.path.isdir(d):
            seen.add(real)
            extra.append(d)
    return tex.tex_env(extra)


def _tex_errors(log_text):
    """The error lines of a LaTeX log, each with the lines up to its `l.NN`."""
    lines = log_text.splitlines()
    out = []
    for i, ln in enumerate(lines):
        if not ln.startswith("!"):
            continue
        out.append(ln)
        for nxt in lines[i + 1:i + 8]:
            out.append(nxt)
            if re.match(r"^l\.\d+", nxt):
                break
    return "\n".join(out)


def _read(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def build_tex(source, keep_aux=False, engine=None, texinputs=()):
    """Compile one .tex beside itself. Returns the result dict of `build`.
    `engine` overrides the one the source asks for (`engine_for`);
    `texinputs` names further directories ahead of the usual ones."""
    src = os.path.abspath(source)
    here, name = os.path.split(src)
    stem = os.path.splitext(src)[0]
    pdf = stem + ".pdf"
    env = tex_env_for(src)
    if texinputs:
        env["TEXINPUTS"] = os.pathsep.join(
            list(texinputs) + [env.get("TEXINPUTS", "")])
    engine = engine or engine_for(src)
    exe = shutil.which(engine, path=env.get("PATH", ""))
    if not exe:
        return _result(False, [], NO_TEX % engine, "article")

    started = time.time()
    runs, code, printed = 0, 0, ""
    while True:
        runs += 1
        try:
            p = subprocess.run(
                [exe, "-interaction=nonstopmode", "-halt-on-error", name],
                cwd=here, env=env, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                timeout=TEX_TIMEOUT)
        except subprocess.TimeoutExpired:
            return _result(False, [], "%s ran past %d s on %s"
                           % (engine, TEX_TIMEOUT, name), "article")
        code = p.returncode
        printed = p.stdout.decode("utf-8", "replace")
        if code != 0 or runs >= 3:
            break
        if runs == 2 and "Rerun" not in _read(stem + ".log"):
            break

    if code != 0 or not os.path.isfile(pdf) or os.path.getmtime(pdf) < started - 1:
        detail = _tex_errors(_read(stem + ".log")) or printed.strip()[-1200:]
        return _result(False, [], "FAILED to compile %s\n%s" % (name, detail),
                       "article")

    keep = (".aux",) if keep_aux else ()
    for ext in SCRATCH:
        f = stem + ext
        if ext not in keep and os.path.isfile(f) and os.path.getmtime(f) >= started - 1:
            os.remove(f)
    said = ("built %s (%s, %d %s run%s)"
            % (os.path.basename(pdf), "article", runs, engine,
               "" if runs == 1 else "s"))
    return _result(True, [pdf], said, "article")


# ---------------------------------------------------------------------------
# The one entry
# ---------------------------------------------------------------------------

def _result(ok, built, detail, kind):
    return {"ok": bool(ok), "built": list(built), "detail": detail, "kind": kind}


def build(source, keep_aux=False, engine=None, texinputs=()):
    """Build one `.tex` beside itself.

    Returns {"ok", "built": [paths], "detail": what to show, "kind": 'article'}:
    `keep_aux` keeps a `.tex` build's `.aux`; `engine` overrides the one a
    `.tex` asks for (`engine_for`); `texinputs` names further directories ahead
    of the usual ones, for a `.tex` compiled outside its subject (a course
    write-up's formal copy at fixture time).
    """
    if not os.path.isfile(source):
        return _result(False, [], "no such file: %s" % source, None)
    ext = os.path.splitext(source)[1].lower()
    if ext == ".tex":
        kind = subject_kind(source)
        if kind == "project":
            return _result(False, [], "a project holds no LaTeX; its "
                           "documentation is Markdown: %s" % source, None)
        if kind == "media":
            return _result(False, [], "a media subject holds no LaTeX; its "
                           "guide is its own Story page: %s" % source, None)
        if document_class(source) == "beamer":
            return _result(False, [], "board build does not build slides: %s "
                           "is a beamer deck" % os.path.basename(source), None)
        return build_tex(source, keep_aux=keep_aux, engine=engine,
                         texinputs=texinputs)
    return _result(False, [], "board build takes a .tex, not %s" % source, None)
