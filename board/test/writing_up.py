#!/usr/bin/env python3
"""`board writeup`: every agreed answer in any teach session, typeset and built.

    python3 test/writing_up.py

Everything runs in a temp Atlas (`TUTORBOARD_COURSES`) with its own git
repository and a temp trash. Nothing touches the real `sessions/`.

  * An unbound session refuses; a project refuses every write-up verb, and
    makes no docs/ directory. A course session's two answers make
    `docs/<session-slug>/writeup.tex` from the one template and a writeup.pdf
    holding both, plus a formal 11pt `writeup-formal.pdf` from the generated
    sibling: the accessible source is 14pt with the accessible package like its
    template, the formal source 11pt. The doc.json lists the session, the sent
    page is filed into handwritten/, and a fenced code block is set verbatim.
  * A chapter-course fixture whose session names chapter 7 writes into
    `chapters/ch07-.../homework/ch07-homework.tex` in place, region by region,
    with doc.json written beside it; `board writeup status` reports it,
    and End commits the set.
  * A build failure is in the payload the board's banner paints, LaTeX error
    and all.
  * An Arena-Lab teach brief names no write-up, since a project gets none; a
    do brief carries no write-up rule either.
  * The old scaffold is gone: one template, no course templates.
"""

import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BOARD_DIR = os.path.dirname(HERE)
ATLAS = os.path.dirname(BOARD_DIR)
BOARD = os.path.join(BOARD_DIR, "bin", "board")
sys.path.insert(0, BOARD_DIR)

fails = []


def check(name, cond, detail=""):
    if cond:
        print("ok   " + name)
    else:
        fails.append(name)
        print("FAIL " + name + (("\n       " + str(detail)) if detail else ""))


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb" if isinstance(text, bytes) else "w") as fh:
        fh.write(text)


def read(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


base = os.path.realpath(tempfile.mkdtemp(prefix="tutor-writeup-"))
trash = os.path.realpath(tempfile.mkdtemp(prefix="tutor-writeup-trash-"))
os.environ["TUTORBOARD_COURSES"] = base
os.environ["TUTORBOARD_TRASH"] = trash
os.environ.pop("TUTORBOARD_SESSION", None)
os.environ.pop("TUTORBOARD_TURN", None)
ENV = dict(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
           GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
os.environ.update(ENV)

from tutorboard import artifacts, brief, sense, sessions, tex     # noqa: E402
from tutorboard.course import homework                            # noqa: E402
from tutorboard.course import paper as paper_mod                  # noqa: E402

HAVE_TEX = tex.have_tex()
HAVE_TEXT = bool(shutil.which("pdftotext"))
# The accessible copy needs xelatex and its two faces; without them the
# write-up builds are skipped, its files still checked.
HAVE_ACCESSIBLE = bool(shutil.which("xelatex", path=tex.tex_env().get("PATH", "")))


def git(*args):
    return subprocess.run(["git"] + list(args), cwd=base, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, universal_newlines=True).stdout.strip()


def board(args, session=None, stdin=""):
    env = dict(os.environ)
    env.pop("TUTORBOARD_SESSION", None)
    if session:
        env["TUTORBOARD_SESSION"] = session
    p = subprocess.run([sys.executable, BOARD] + list(args), cwd=base, env=env,
                       input=stdin, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       universal_newlines=True, timeout=300)
    return p.returncode, p.stdout


def pdf_text(pdf):
    if not HAVE_TEXT:
        return ""
    return subprocess.run(["pdftotext", pdf, "-"], stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, universal_newlines=True).stdout


def sent_page(session_dir, tid, data=b"\x89PNG\r\n\x1a\nfake"):
    """A page the student sent: answers/<tid>-r1.png and its turn."""
    write(os.path.join(session_dir, "answers", tid + "-r1.png"), data)
    with open(os.path.join(session_dir, "turns.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"id": tid, "rev": 1, "kind": "ink", "t": 1.0,
                             "png": "/answers/%s-r1.png" % tid}) + "\n")


try:
    git("init", "-q", "-b", "main")
    write(os.path.join(base, ".gitignore"),
          "/sessions/\n.ink/\nlive/\n*.pdf\n*.aux\n*.log\n")

    # Synthetic subjects cover a plain project and chapter-shaped homework.
    llm = os.path.join(base, "projects", "Research-Lab")
    write(os.path.join(llm, "tutorboard.json"),
          json.dumps({"name": "Research Lab"}))
    gal = os.path.join(base, "courses", "Algebra-Lab")
    write(os.path.join(gal, "tutorboard.json"),
          json.dumps({"name": "Algebra Lab"}))
    ch07_rel = "chapters/ch07-fixture"
    hw_tex = os.path.join(gal, ch07_rel, "homework", "ch07-homework.tex")
    sheet = r"""\documentclass{article}
\newenvironment{problem}[1]{\par Problem #1.}{\par}
\begin{document}
\begin{problem}{14}
A fixed statement.
\end{problem}
% ===== SOLUTION 14 =====
% TODO: the owner's answer.
% ===== END SOLUTION 14 =====
\end{document}
"""
    write(hw_tex, sheet)
    write(os.path.join(gal, "chapters", "ch05-tests", "homework", "ch05-homework.tex"),
          sheet)

    algo_parent = "projects"
    algo = os.path.join(base, algo_parent, "Arena-Lab")
    write(os.path.join(algo, "tutorboard.json"),
          '{"name": "Arena Lab"}')
    git("add", "-A")
    git("commit", "-q", "-m", "fixture")

    # --- one template, and nothing else ---------------------------------------
    check("board/tex/writeup.tex.in is the one template",
          os.path.isfile(homework.TEMPLATE)
          and not hasattr(homework, "SCAFFOLD") and not hasattr(homework, "PLAIN_PREAMBLE")
          and not hasattr(homework, "scaffold"))
    check("no course keeps templates of its own",
          not glob.glob(os.path.join(ATLAS, "courses", "*", "latex", "templates")))
    body = homework.render("A & B_1", "Me")
    check("render fills the title and author, escaped",
          "\\title{A \\& B\\_1}" in body and "\\author{Me}" in body and "@@" not in body)
    check("and loads the accessible style, which requires coursemacros",
          "\\usepackage{accessible}" in body and "\\documentclass[14pt]{extarticle}" in body)

    # --- an unbound session refuses ------------------------------------------
    s1 = sessions.new("Kestrel warmth", base=base)
    d1 = sessions.path(s1["id"], base)
    code, out = board(["writeup", "add", "1"], d1, "Q\n---\nA\n")
    check("an unbound session refuses, and says to bind first",
          code != 0 and "board bind" in out and not os.path.isdir(os.path.join(llm, "docs")),
          out)

    # --- a project holds no write-up ---------------------------------------
    sessions.bind(s1["id"], "projects/Research-Lab", base=base)
    code, out = board(["writeup", "add", "1"], d1, "Q\n---\nA\n")
    check("a project write-up is refused, and says why",
          code != 0 and "writeups are for courses only; a project holds no writeup"
          in out and not os.path.isdir(os.path.join(llm, "docs")), out)
    code, out = board(["writeup", "new", "Kestrel"], d1)
    check("so is `writeup new` on a project",
          code != 0 and not os.path.isdir(os.path.join(llm, "docs")), out)
    try:
        homework.start(llm, {"subject": "projects/Research-Lab"})
        refused = ""
    except ValueError as exc:
        refused = str(exc)
    check("and homework.start refuses a project directly",
          "writeups are for courses only" in refused, refused)
    code, pdf, why = homework.build(llm, d1, {"rel": "", "name": ""})
    check("and homework.build refuses one too",
          code != 0 and pdf is None and "writeups are for courses only" in why, why)

    # --- a course's own write-up: both PDFs from one source -----------------
    sessions.bind(s1["id"], "courses/Algebra-Lab", base=base)
    sent_page(d1, "t0001")
    code, out = board(["writeup", "add", "warm-pool", "--no-build"], d1,
                      "Why is the warm pool two jobs?\n---\n"
                      "Because two generations \\emph{overlap}: $n = 2$.\n"
                      "```python\ndef warm(n):\n\treturn [spawn(i) for i in range(n)]  # 100% & $x_1\n```\n")
    # The session's writes sit on its branch worktree; main receives them at
    # End. `gal` is the main checkout's subject, so take the branch's copy.
    from tutorboard import sessionbranch
    bgal = os.path.join(sessionbranch.workspace(s1["id"], base)["root"],
                        "courses", "Algebra-Lab")
    s1dir = os.path.join(bgal, "docs", "kestrel-warmth")
    wdir = s1dir
    wtex = os.path.join(wdir, "writeup.tex")
    fpdf = os.path.join(wdir, "writeup-formal.pdf")
    check("the first add makes docs/<session-slug>/writeup.tex",
          os.path.isfile(wtex) and "started docs/kestrel-warmth/writeup.tex" in out, out)
    doc = artifacts.read(wdir) or {}
    check("its doc.json names writeup.tex and lists the session",
          doc.get("source") == "writeup.tex" and doc.get("sessions") == [s1["id"]], doc)
    rec = sessions.get(s1["id"], base)
    check("session.json's writeup is that source",
          rec["writeup"] == "courses/Algebra-Lab/docs/kestrel-warmth/writeup.tex", rec)
    check("the sent page is filed into handwritten/",
          os.path.isfile(os.path.join(wdir, "handwritten", "kestrel-warmth-warm-pool.png")))
    text = read(wtex)
    check("the code block is set verbatim, its tab expanded, nothing escaped",
          "\\begin{verbatim}\ndef warm(n):\n    return [spawn(i) for i in range(n)]"
          "  # 100% & $x_1\n\\end{verbatim}" in text, text)
    check("and no shell-escape package is anywhere", "minted" not in text)
    check("the accessible source is 14pt, extarticle, with the accessible package",
          "\\documentclass[14pt]{extarticle}" in text
          and "\\usepackage{accessible}" in text
          and text.startswith("% board-engine: xelatex\n"), text[:200])
    # The accessible copy needs xelatex, its faces and the course's macros;
    # the fixture course starts with none of them. Every fixture needs the
    # macros (the formal copy requires them), so they go in for all three.
    write(os.path.join(gal, "latex", "coursemacros.sty"),
          "\\RequirePackage{amsmath}\n\\RequirePackage{amsfonts}\n"
          "\\newenvironment{problem}[2][]{}{}\n"
          "\\newenvironment{solution}{}{}\n"
          "\\newcommand{\\problemnav}{}\n"
          "\\newcommand{\\boardplan}[1]{}\n")
    write(os.path.join(llm, "latex", "coursemacros.sty"),
          "\\RequirePackage{amsmath}\n\\RequirePackage{amsfonts}\n"
          "\\newenvironment{problem}[2][]{}{}\n"
          "\\newenvironment{solution}{}{}\n"
          "\\newcommand{\\problemnav}{}\n"
          "\\newcommand{\\boardplan}[1]{}\n")
    write(os.path.join(algo, "latex", "coursemacros.sty"),
          "\\RequirePackage{amsmath}\n\\RequirePackage{amsfonts}\n"
          "\\newenvironment{problem}[2][]{}{}\n"
          "\\newenvironment{solution}{}{}\n"
          "\\newcommand{\\problemnav}{}\n"
          "\\newcommand{\\boardplan}[1]{}\n")
    can_build = HAVE_ACCESSIBLE or HAVE_TEX

    code, out = board(["writeup", "add", "fit"], d1,
                      "Which tier fits the H100?\n---\nTier one, by $80 > 70$ GB.\n")
    pdf = os.path.join(wdir, "writeup.pdf")
    words = pdf_text(pdf)
    check("two answers produce a writeup.pdf with both",
          not can_build or (code == 0 and os.path.isfile(pdf)
                           and (not HAVE_TEXT or ("warm pool two jobs" in words
                                                  and "Which tier fits" in words
                                                  and "def warm(n)" in words))),
          out + words[:400])
    ftex = os.path.join(wdir, "writeup-formal.tex")
    fwords = pdf_text(fpdf)
    check("a formal 11pt copy is generated beside it and built",
          not can_build or (os.path.isfile(fpdf)
                           and (not HAVE_TEXT or ("Problem warm-pool" in fwords
                                                  and "Problem fit" in fwords))),
          out + fwords[:400])
    check("the formal source is 11pt article with the formal package, its "
          "title and author taken from the accessible source",
          read(ftex).startswith("% board-engine: pdflatex")
          and "\\documentclass[11pt]{article}" in read(ftex)
          and "\\usepackage{formal}" in read(ftex)
          and "\\title{Kestrel warmth}" in read(ftex)
          and read(ftex).count("\\begin{document}") == 1
          and "Which tier fits the H100?" in read(ftex), read(ftex)[:300])
    check("the build record names both PDFs",
          not can_build or (homework.last_build(d1) or {}).get("pdf")
          == "docs/kestrel-warmth/writeup.pdf"
          and (homework.last_build(d1) or {}).get("formal_pdf")
          == "docs/kestrel-warmth/writeup-formal.pdf", homework.last_build(d1))
    check("the formal PDF is built output of the write-up: End commits it",
          not can_build or fpdf in artifacts.built(wtex)
          and fpdf in artifacts.outputs(wtex), artifacts.built(wtex))
    check("and the formal copy is not listed as a document of its own",
          not any(d.get("stem") == "writeup-formal" for d in artifacts.list(gal)),
          [d.get("stem") for d in artifacts.list(gal)])
    check("the write-up reads done once built",
          not can_build or artifacts.status(wdir) == "done", artifacts.status(wdir))
    code, out = board(["writeup", "add", "fit"], d1, "---\nTier one: $80 > 70$.\n")
    check("a second add on one label rewrites its region, nothing appended",
          "rewrote fit" in out and read(wtex).count("% ===== SOLUTION fit =====") == 1
          and "80 > 70$." in read(wtex), out)
    code, out = board(["writeup", "status"], d1)
    check("board writeup status names the write-up and what is written",
          code == 0 and "kestrel-warmth" in out and "2 of 2 written up" in out, out)
    code, out = board(["writeup", "add", "../x"], d1, "---\nA\n")
    check("a label that is not a label is refused", code != 0 and "label" in out, out)

    # --- a build failure reaches the board's banner --------------------------
    code, out = board(["writeup", "add", "broken"], d1,
                      "A broken one\n---\n\\undefinedmacrohere\n")
    check("a failed build exits non-zero and prints the LaTeX error",
          not can_build or (code != 0 and "BUILD FAILED" in out
                            and "Undefined control sequence" in out), out)
    from tutorboard.server import hub, tikz                        # noqa: E402
    repo = sessions.repo(s1["id"], base)
    data = hub.Hub(repo, tikz.TikzWorker(repo)).build()
    banner = (data.get("hw") or {}).get("build") or {}
    check("the payload carries the failure the banner paints, with its reason",
          not can_build or (data.get("hw", {}).get("name") == "kestrel-warmth"
                            and banner.get("ok") is False
                            and "Undefined control sequence"
                            in banner.get("detail", "")),
          banner)
    code, out = board(["writeup", "add", "broken"], d1, "---\nFixed.\n")
    data = hub.Hub(repo, tikz.TikzWorker(repo)).build()
    check("and fixing it clears it",
          not can_build or ((data.get("hw") or {}).get("build") or {}).get("ok") is True,
          out)
    # BOTH PDFs ARE ON THE PAYLOAD AND RESOLVE. The formal turn-in copy is
    # built beside the reading one; a file nobody can open is not a write-up
    # you can hand in.
    offered = paper_mod.describe(repo)
    check("both PDFs of the write-up are exposed to the board, not only built",
          not can_build or ("homework" in offered and "homework-formal" in offered),
          offered)
    check("and the turn-in copy resolves to the formal PDF beside the source",
          not can_build or (paper_mod.resolve(repo, "homework-formal")[0] == fpdf
                            and "turn-in" in paper_mod.resolve(
                                repo, "homework-formal")[1]),
          paper_mod.resolve(repo, "homework-formal"))

    # --- the chapter course's own set, in place -------------------------------
    s2 = sessions.new("Ch 7 homework", base=base)
    d2 = sessions.path(s2["id"], base)
    sessions.bind(s2["id"], "courses/Algebra-Lab", base=base)
    sent_page(d2, "t0001")
    bgal2 = os.path.join(sessionbranch.workspace(s2["id"], base)["root"],
                         "courses", "Algebra-Lab")
    hw_tex2 = os.path.join(bgal2, os.path.relpath(hw_tex, gal))
    before = read(hw_tex2)
    # Without a TeX install (Windows CI, a fresh Linux host) the add still
    # writes the source; only the build step is skipped.
    add_args = ["writeup", "add", "14"]
    if not can_build:
        add_args.append("--no-build")
    code, out = board(add_args, d2,
                      "A statement the sheet already has.\n---\n"
                      "Since $3^2 = 2$ and $3^3 = 6$ modulo $7$, $3$ is a primitive root.\n")
    after = read(hw_tex2)
    region = after[after.index("% ===== SOLUTION 14 ====="):
                   after.index("% ===== END SOLUTION 14 =====")]
    check("a chapter-course fixture still writes into chapters/ch07-.../homework/ch07-homework.tex",
          code == 0 and "3$ is a primitive root" in region
          and "wrote 14 in %s/homework/ch07-homework.tex" % ch07_rel in out, out)
    check("in place: the statement the sheet has is kept, and nothing is appended",
          after.count("\\begin{problem}{14}") == 1 and "already has" not in after
          and len(after.splitlines()) == len(before.splitlines()))
    rooms_dir = os.path.join(bgal2, "docs")
    other_rooms = ([d for d in os.listdir(rooms_dir) if d != "kestrel-warmth"]
                   if os.path.isdir(rooms_dir) else [])
    check("no second docs/ write-up was made for a session on a set",
          os.path.isdir(s1dir) and not other_rooms, other_rooms)
    hw_dir = os.path.dirname(hw_tex2)
    placed = artifacts.read(hw_dir) or {}
    check("doc.json is written in place, listing the session",
          placed.get("source") == "ch07-homework.tex"
          and placed.get("sessions") == [s2["id"]], placed)
    listed = [a for a in artifacts.list(bgal2) if a["dir"] == hw_dir]
    check("and it is listed as an in-place artifact",
          len(listed) == 1 and not listed[0]["own"], listed)
    check("the page is filed beside the set",
          os.path.isfile(os.path.join(hw_dir, "handwritten", "ch07-14.png")))
    code, out = board(["writeup", "status"], d2)
    check("board writeup status reports the set",
          code == 0 and "ch07" in out and "14     written up" in out, out)
    rec, ok, said = sessions.end(s2["id"], base=base)
    shown = git("show", "--stat", "--format=%s", "HEAD")
    # (End wrote into main's file after merging the branch.)
    check("End commits the set the session wrote into",
          ok and "ch07-homework.tex" in shown and "doc.json" in shown, said + shown)
    named = git("show", "--name-only", "--format=", "HEAD").split()
    check("and the page filed beside it, while the chapter's other files stay out",
          any(f.endswith("/homework/handwritten/ch07-14.png") for f in named)
          and all("/homework/" in f for f in named if "ch07" in f), named)

    # --- the brief -------------------------------------------------------------
    s3 = sessions.new("Two pointers", base=base)
    sessions.bind(s3["id"], "%s/Arena-Lab" % (algo_parent or "projects"), base=base)
    taught = brief.briefing(sessions.repo(s3["id"], base), sense)
    check("an Arena-Lab teach brief names no writeup, since a project gets none",
          "board writeup add <label>" not in taught and "writeup:" not in taught)
    from tutorboard import mode as session_mode                    # noqa: E402
    session_mode.set_mode(sessions.repo(s3["id"], base), "do", "test")
    done = brief.briefing(sessions.repo(s3["id"], base), sense)
    check("a do brief carries no write-up rule",
          "mode: do" in done and sense.WRITEUP_SENSE not in done)
    walk = brief.briefing(sessions.repo(s1["id"], base), sense)
    check("and a teach session with a write-up has its debt on the brief",
          "writeup: kestrel-warmth (docs/kestrel-warmth/writeup.tex) -- 3 of 3 written up"
          in walk, [l for l in walk.splitlines() if l.startswith("writeup")])
finally:
    shutil.rmtree(base, ignore_errors=True)
    shutil.rmtree(trash, ignore_errors=True)

print()
if fails:
    print("%d FAILURES" % len(fails))
    sys.exit(1)
print("an agreed answer in any session is written up and built")
