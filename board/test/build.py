#!/usr/bin/env python3
"""`board build <file>`: one builder for a `.tex`, output beside the source.

An article through pdflatex with the subject's own `latex/coursemacros.sty`.
A LaTeX error fails and names the error and its line; a missing file and a
file that is not `.tex` are refused. Markdown is never built.
"""

import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tutorboard import build, tex  # noqa: E402

BOARD = os.path.join(ROOT, "bin", "board")
fails = []


def check(name, cond, detail=""):
    if cond:
        print("ok   " + name)
    else:
        fails.append(name)
        print("FAIL " + name + (("\n     " + detail.replace("\n", "\n     "))
                                if detail else ""))


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def cli(*args, **kw):
    env = dict(os.environ)
    env.update(kw.get("env") or {})
    p = subprocess.run([sys.executable, BOARD, "build"] + list(args),
                       cwd=kw.get("cwd"), env=env, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, timeout=600)
    return p.returncode, p.stdout.decode("utf-8", "replace")


HAVE_TEX = tex.have_tex()

ARTICLE = r"""%% \documentclass{beamer} in a comment is not the class
\documentclass{article}
\usepackage{coursemacros}
\begin{document}
\section{One}\label{s:one}
The space $\Topo$ is compact; see Section~\ref{s:one}.
\end{document}
"""

MACROS = r"""\ProvidesPackage{coursemacros}
\newcommand{\Topo}{\mathcal{T}}
"""

tmp = tempfile.mkdtemp(prefix="tutor-build-")
try:
    atlas = os.path.join(tmp, "Atlas")
    os.makedirs(os.path.join(atlas, ".git"))      # the repository top

    # ---- detection and the environment, with no compiler ------------------
    subj = os.path.join(atlas, "courses", "Topology")
    art = os.path.join(subj, "chapters", "ch01", "homework", "ch01-homework.tex")
    write(art, ARTICLE)
    write(os.path.join(subj, "latex", "coursemacros.sty"), MACROS)
    check("the subject is the directory under courses/",
          build.subject_of(art) == subj)
    inputs = build.tex_env_for(art)["TEXINPUTS"].split(os.pathsep)
    check("TEXINPUTS holds the subject's latex/ and then the board's tex/",
          inputs[:2] == [os.path.join(subj, "latex"), os.path.join(ROOT, "tex")],
          repr(inputs))

    # ---- a project holds no LaTeX, and a deck is not a document -----------
    proj = os.path.join(atlas, "projects", "App")
    proj_art = os.path.join(proj, "notes.tex")
    write(proj_art, ARTICLE)
    rec = build.build(proj_art)
    check("a project's .tex is refused, since a project is Markdown only",
          not rec["ok"] and "project holds no LaTeX" in rec["detail"], rec)
    code, out = cli(os.path.relpath(proj_art, atlas), cwd=atlas)
    check("and `board build` on it refuses it too",
          code == 1 and "project holds no LaTeX" in out, out)

    deck = os.path.join(subj, "chapters", "ch01", "homework", "deck.tex")
    write(deck, "\\documentclass[aspectratio=169]{beamer}\n"
               "\\begin{document}\nA slide.\n\\end{document}\n")
    rec = build.build(deck)
    check("a beamer deck is refused, since decks are gone",
          not rec["ok"] and "beamer" in rec["detail"], rec)
    code, out = cli(os.path.relpath(deck, subj), cwd=subj)
    check("and `board build` on it refuses it too",
          code == 1 and "beamer" in out, out)

    # ---- .tex ---------------------------------------------------------------
    if not HAVE_TEX:
        print("skip the .tex build: no LaTeX on this machine")
        rec = build.build(art)
        check("with no LaTeX the failure says so by name",
              not rec["ok"] and "pdflatex" in rec["detail"])
    else:
        rec = build.build(art)
        stem = os.path.splitext(art)[0]
        check("an article using the subject's coursemacros builds",
              rec["ok"] and os.path.isfile(stem + ".pdf")
              and rec["kind"] == "article", rec["detail"])
        check("twice at least, so references settle", "2 pdflatex runs" in rec["detail"]
              or "3 pdflatex runs" in rec["detail"], rec["detail"])

        rec = build.build(art, keep_aux=True)
        check("--keep-aux keeps the .aux and nothing else",
              rec["ok"] and os.path.isfile(stem + ".aux")
              and not os.path.exists(stem + ".log"))

        write(art, ARTICLE.replace(r"\end{document}", "\\nosuchmacro\n\\end{document}"))
        rec = build.build(art)
        check("a LaTeX error fails and names the error and its line",
              not rec["ok"] and "Undefined control sequence" in rec["detail"]
              and "l." in rec["detail"], rec["detail"])
        check("and the log stays to read", os.path.isfile(stem + ".log"))

        write(art, ARTICLE)
        code, out = cli(os.path.relpath(art, subj), cwd=subj)
        check("`board build` takes a path relative to where it is run",
              code == 0 and out.strip().endswith("ch01-homework.pdf"), out)

        write(art, ARTICLE.replace(r"\end{document}",
                                   "\\noindent\\rule{30cm}{1pt}\n\\end{document}"))
        rec = build.build(art)
        check("an article's Overfull box does not fail it",
              rec["ok"] and "Overfull" not in rec["detail"], rec["detail"])

    write(os.path.join(tmp, "notes.md"), "# Notes\n")
    code, out = cli(os.path.join(tmp, "notes.md"))
    check("Markdown is refused, since it is never built",
          code == 1 and "takes a .tex" in out, out)
    code, out = cli(os.path.join(tmp, "missing.tex"))
    check("a file that is not there is refused", code == 1, out)
    code, out = cli()
    check("no file is a usage error", code == 2, out)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("%d FAILURES" % len(fails) if fails
      else "one builder, and what it builds is beside what it was built from")
sys.exit(1 if fails else 0)
