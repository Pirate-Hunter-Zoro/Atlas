#!/usr/bin/env python3
"""The teaching method ships with the board, and the board does what it says.

`board/TEACHING.md` is read in place by every turn from the Atlas root. This
suite guards behaviour, not wording:

- the document's shape: its length, that every link inside it lands on a
  heading, that every `board` command it names exists, and that every section
  code names is a heading;
- what a turn is actually handed: which of the `tutorboard.sense` blocks each
  kind of turn gets, and how often;
- the commands those blocks name: `board write --over`, `--help`.

A rule's wording is checked only where a real session turned on it. This file
and test/tokens.py hold at most 30 such literal phrases between them, the
retired-feature list included; count before adding one.
"""

import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

loader = importlib.machinery.SourceFileLoader("boardcli", os.path.join(ROOT, "bin", "board"))
spec = importlib.util.spec_from_loader("boardcli", loader)
boardcli = importlib.util.module_from_spec(spec)
loader.exec_module(boardcli)
from tutorboard import brief as brief_mod                     # noqa: E402
from tutorboard import sense                                  # noqa: E402
from tutorboard.course.repo import Repo                       # noqa: E402
from tutorboard.runner import prompts                         # noqa: E402
from tutorboard.agents import recipes                         # noqa: E402
from tutorboard.runner import turn as runturn                 # noqa: E402

fails = []


def check(name, cond):
    if cond:
        print("ok   " + name)
    else:
        fails.append(name)
        print("FAIL " + name)


def flat(said):
    """Whitespace folded and case dropped: what must agree is the rule, not how
    a paragraph happened to be filled."""
    return " ".join(str(said or "").lower().split())


METHOD = os.path.join(ROOT, "TEACHING.md")
COMPANION = os.path.join(ROOT, "COMPANION.md")
check("the method ships with the board", os.path.isfile(METHOD))
text = open(METHOD, encoding="utf-8").read() if os.path.isfile(METHOD) else ""
FLAT = flat(text)
check("the brief names it where it is, from the Atlas root a turn runs in",
      brief_mod.METHOD == "board/TEACHING.md")
check("the media companion method ships beside it, and the brief names it",
      os.path.isfile(COMPANION)
      and brief_mod.COMPANION_METHOD == "board/COMPANION.md")
COMPANION_TEXT = open(COMPANION, encoding="utf-8").read() if os.path.isfile(COMPANION) else ""
check("TEACHING.md points media sessions at COMPANION.md",
      "[COMPANION.md](COMPANION.md)" in text)
COMPANION_NAMED = sorted(set(re.findall(r"`board ([a-z][a-z-]*)", COMPANION_TEXT)))
check("every `board` command COMPANION.md names is one, and it names progress and guide%s"
      % (": " + ", ".join(c for c in COMPANION_NAMED
                          if c not in boardcli.COMMANDS)
         if [c for c in COMPANION_NAMED if c not in boardcli.COMMANDS] else ""),
      "progress" in COMPANION_NAMED and "guide" in COMPANION_NAMED
      and all(c in boardcli.COMMANDS for c in COMPANION_NAMED))
check("COMPANION.md stays short enough to read in one sitting (%d lines)"
      % COMPANION_TEXT.count("\n"), 0 < COMPANION_TEXT.count("\n") <= 600)
HELP = boardcli.__doc__ or ""
check("board help lists progress, guide and bind --medium",
      "board progress" in HELP and "board guide" in HELP
      and "--medium" in HELP and "progress" in boardcli.COMMANDS
      and "guide" in boardcli.COMMANDS)
check("board help lists the Story map command and its sense names it",
      "board map" in HELP and "map" in boardcli.COMMANDS
      and "board map" in sense.MAP_SENSE)
check("board help lists blueprint, and TEACHING.md tells a project turn to read it",
      "board blueprint" in HELP and "blueprint" in boardcli.COMMANDS
      and "`board blueprint list" in text)
_bp_cli = open(os.path.join(ROOT, "bin", "board"), encoding="utf-8").read()
_bp_flags = _bp_cli[_bp_cli.index("\n_BLUEPRINT_FLAGS = {"):]
_bp_flags = _bp_flags[:_bp_flags.index("\n}\n")]
_BP_SUBS = set(re.findall(r'"([a-z][a-z-]+)":', _bp_flags)) | {"list"}
_bp_named = sorted(set(re.findall(r"board blueprint ([a-z][a-z-]+)", text)))
_missing_bp = [s for s in _bp_named if s not in _BP_SUBS]
check("every `board blueprint` subcommand TEACHING.md names exists (%s)%s"
      % (", ".join(_bp_named),
         ": " + ", ".join(_missing_bp) if _missing_bp else ""),
      bool(_bp_named) and not _missing_bp)

# ---------------------------------------------------------------------------
# THE DOCUMENT'S SHAPE
# ---------------------------------------------------------------------------
LINES = text.count("\n")
check("it is at most 600 lines (%d)" % LINES, 0 < LINES <= 600)

HEADINGS = [re.sub(r"^#+\s*", "", line).strip()
            for line in text.splitlines() if line.startswith("#")]


def slug(heading):
    """The anchor a Markdown renderer gives a heading."""
    return re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")


def is_heading(name):
    name = flat(name)
    return any(flat(h) == name or flat(h).startswith(name) for h in HEADINGS)


ANCHORS = {slug(h) for h in HEADINGS}
links = re.findall(r"\]\(#([^)]+)\)", text)
check("it links inside itself (%d links)" % len(links), len(links) >= 5)
broken = [a for a in links if a not in ANCHORS]
check("and every such link lands on a heading%s"
      % (": " + ", ".join(broken) if broken else ""), not broken)

named = sorted(set(re.findall(r"`board ([a-z][a-z-]*)", text)))
missing = [c for c in named if c not in boardcli.COMMANDS]
check("every `board` command it names is one (%d named)%s"
      % (len(named), ": " + ", ".join(missing) if missing else ""),
      len(named) >= 10 and not missing)

# EVERY SECTION CODE NAMES IS A HEADING. A turn handed "TEACHING.md says the
# same under `X`" goes looking for X, so X has to be there. Read off every
# string a turn can be handed: the sense blocks, the brief's and the prompts.
handed = [v for m in (sense, brief_mod, prompts) for v in vars(m).values()
          if isinstance(v, str)]
handed += list(sense.SIGNAL_SENSE.values())
_prompts = os.path.join(ROOT, "tutorboard", "runner", "prompts")
handed += [open(os.path.join(_prompts, f), encoding="utf-8").read()
           for f in sorted(os.listdir(_prompts))]
quoted = sorted(set(q for h in handed for q in re.findall(
    r"TEACHING\.md[^`]{0,60}?(?:under|section) `([^`]+)`",
    " ".join(h.split()))))
check("code names sections of it (%s)" % "; ".join(quoted), bool(quoted))
for q in quoted:
    check("and %r is a heading" % q, is_heading(q))
# The methods a teach turn picks from, each a section of its own.
for q in ("Homework", "A test review", "A walkthrough", "Coaching",
          "A coding session", "A canvas"):
    check("the method %r is a heading" % q, is_heading(q))

# Retired features stay out of it.
for word in (r"\bthreads?\b", r"famil", r"DIRECTION\.md",
             r"\baim", r"stance", r"NEXT[.]md", r"board\s+note", r"board\s+hold"):
    check("it never mentions %s" % word,
          not re.search(word, text, re.IGNORECASE))

# ---------------------------------------------------------------------------
# THE RULES A REAL SESSION TURNED ON
# ---------------------------------------------------------------------------
for phrase, why in [
    # A model handed a chapter and told to teach writes a lecture.
    ("exercises, all the way down", "a lesson is exercises and nothing else"),
    # "I've got a board to write on and have to scroll up to see the question."
    ("End on the ask", "a posing card closes on the question, written whole"),
    # A skipped homework problem is deferred, not dropped.
    ("not now", "a skipped assigned problem is still owed"),
    ("ladder comes after the break", "a review asks cold and ladders from a break"),
    # "the tutor embellished my work a lot with its own prose"
    ("Nothing goes in that they did not write",
     "the write-up carries their argument and nothing added to it"),
    # "Two words to add when you write it up."
    ("never tells them to write anything up",
     "no card hands the write-up back to the student"),
    # A solution six levels deep in prose nobody rereads.
    ("a short numbered sequence of steps",
     "a solution is short numbered steps, not a prose wall"),
    ("a short title for the contents",
     "every problem is reachable from the set's contents list"),
    ("no comment on the transcription",
     "a solution says nothing about the transcription"),
    # "I'm not sure any coding happened."
    ("Never hand back a plan", "a plan handed back is not the work"),
]:
    check("the method states: " + why, flat(phrase) in FLAT)

# Two places, one rule: the document a tutor opens, and the block a woken turn
# is handed. A rule fixed in one and left in the other is the failure here.
for phrase, blocks, why in [
    ("mathematics in a card is tex, not ascii", [sense.PLAIN_SENSE],
     "every card's mathematics is TeX"),
    ("the rest of a card is markdown", [sense.PLAIN_SENSE],
     "a card's prose is Markdown, never \\textbf"),
    ("fix the module that produces it and run it again", [sense.RULE_SENSE],
     "fix the rule, never its output"),
    # hw04 5: "the multiplication is the exercise", in teach mode.
    ("computation is not the exercise", [sense.METHOD_SENSE],
     "a computation they ask for is done, in teach mode too"),
    # hw04 5, in do mode: the product asked for, then SOLUTION 5 and a commit.
    ("do what was asked", [sense.DO_SENSE, sense.DOING_SENSE],
     "a do-mode turn in a lesson does what was asked and stops"),
]:
    check("TEACHING.md and the turn agree: " + why,
          phrase in FLAT and all(phrase in flat(b) for b in blocks))

# The shape the write-up takes: the document states it and the block a woken
# turn reads carries it too.
for phrase, why in [
    ("a short numbered sequence of steps", "a solution is steps, not a prose wall"),
    ("no comment on the transcription", "the page is not itself transcribed"),
    ("belongs to a course, never a project", "a project is refused a write-up"),
    ("no strategy section", "a hand-in has no strategy section"),
    ("deepseek", "generated LaTeX is attributed to DeepSeek"),
    ("mathematica", "a plotted graph carries its Mathematica source"),
    ("never revisit an erratum", "past errata are not revisited"),
    ("14pt opendyslexic", "the reading copy is accessible"),
    ("11pt plain", "the turn-in copy is formal"),
]:
    check("and the block a turn reads states it: " + why,
          phrase in FLAT and phrase in flat(sense.WRITEUP_SENSE))

# ---------------------------------------------------------------------------
# WHAT A TURN IS HANDED
# ---------------------------------------------------------------------------
_prompt_text = "".join(handed)
check("the prompts point at the method where it is",
      brief_mod.METHOD in _prompt_text)

# A doing turn gets a longer clock: one ran 56 minutes, the next was killed at 15.
_cfg = recipes.load_config()
_clock = tempfile.mkdtemp(prefix="tutor-clock-")
try:
    os.makedirs(os.path.join(_clock, "live"))

    def _sitting(**kw):
        with open(os.path.join(_clock, "live", "state.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(kw, fh)

    _clock_repo = Repo(_clock, os.path.join(_clock, "live"), create=False)
    _sitting(session="lecture")
    teach_for = runturn.turn_timeout(_cfg, _clock_repo)
    _sitting(session="lecture", mode="do")
    build_for = runturn.turn_timeout(_cfg, _clock_repo)
    check("a do-mode turn gets longer than a teaching turn, at least 40 minutes",
          build_for > teach_for and build_for >= 2400)
    _sitting(session="make", makes="paper", aim="build", stance="do")
    check("a legacy session that says make, build or do is taught",
          runturn.turn_timeout(_cfg, _clock_repo) == teach_for == 900)
finally:
    shutil.rmtree(_clock, ignore_errors=True)

# A project is not a course, and gets no write-up: the block a turn reads
# refuses one, and the brief a project sitting is handed replaces the write-up
# rule instead of carrying it.
check("the write-up block refuses a project",
      "project gets no write-up" in sense.PROJECT_SENSE
      and "never a project" in flat(sense.WRITEUP_SENSE))
_proj = tempfile.mkdtemp(prefix="tutor-project-")
try:
    os.makedirs(os.path.join(_proj, "live"))
    with open(os.path.join(_proj, "tutorboard.json"), "w", encoding="utf-8") as fh:
        fh.write('{"name": "Parts"}')
    _prepo = Repo(_proj, os.path.join(_proj, "live"))
    _prepo.set_state(subject="projects/Parts", session="lecture")
    _said = sense.session_sense(_prepo)
    check("a project sitting is told a write-up is a course's, and taught by "
          "a card that is the example first with no preamble",
          sense.PROJECT_SENSE in _said and sense.WRITEUP_SENSE not in _said
          and sense.PROJECT_EXAMPLE_SENSE in _said
          and sense.PROJECT_CARD_SENSE in _said)
    _prepo.set_state(subject="courses/Parts")
    _said = sense.session_sense(_prepo)
    check("and a course sitting still gets the write-up rule, no project "
          "example or example-first card",
          sense.PROJECT_SENSE not in _said and sense.WRITEUP_SENSE in _said
          and sense.PROJECT_EXAMPLE_SENSE not in _said
          and sense.PROJECT_CARD_SENSE not in _said)
finally:
    shutil.rmtree(_proj, ignore_errors=True)

home = tempfile.mkdtemp(prefix="tutor-doing-")
try:
    root = os.path.join(home, "Course")
    os.makedirs(root)
    with open(os.path.join(root, "tutorboard.json"), "w", encoding="utf-8") as fh:
        fh.write('{"name": "Course"}')
    repo = Repo(root, os.path.join(root, "live"))

    def state(**kw):
        st = {"course": "Course", "subject": "courses/Course",
              "session": "lecture"}
        st.update(kw)
        with open(repo.state_path, "w", encoding="utf-8") as fh:
            json.dump(st, fh)

    RULE, MEASURE = sense.RULE_SENSE, sense.MEASURE_SENSE

    state(mode="do")
    _do = sense.session_sense(repo)
    check("a do-mode turn is handed the doing order, the rule and the measure, "
          "once each", sense.DOING_SENSE in _do and sense.DO_SENSE in _do
          and _do.count(RULE) == 1 and _do.count(MEASURE) == 1)
    check("and no write-up rule, since it poses no questions",
          sense.WRITEUP_SENSE not in _do)
    for kw, why in ((dict(mode="teach"), "teach mode"),
                    (dict(aim="build"), "a legacy aim of build"),
                    (dict(stance="do"), "a legacy stance of do"),
                    (dict(session="make", makes="paper"), "a legacy make")):
        state(**kw)
        said = sense.session_sense(repo)
        check("a turn in %s is taught: the method, the write-up and how to "
              "write, and no doing order" % why,
              sense.METHOD_SENSE in said and sense.WRITEUP_SENSE in said
              and sense.TEACH_SENSE in said and sense.PLAIN_SENSE in said
              and sense.DOING_SENSE not in said and RULE not in said
              and said.count(MEASURE) == 1)

    # The turns that never run `board brief`: their inbox line is the whole of
    # what they read, so a do-mode one carries the doing order, the rule and
    # the measure, once each.
    state(mode="do")
    line = sense.session_sense(repo)
    check("a do-mode inbox line carries the rule and the measure, once each",
          sense.DOING_SENSE in line and line.count(RULE) == 1
          and line.count(MEASURE) == 1)

    # A teaching session is briefed as a lesson, and a leftover mission
    # record from before the overhaul changes nothing: missions are gone.
    state(session="lecture")

    def _brief():
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            boardcli.cmd_brief(boardcli.course_repo.Repo(root, os.path.join(root, "live")), [])
        return out.getvalue()

    missions = os.path.join(root, "live", "missions")
    os.makedirs(missions, exist_ok=True)
    with open(os.path.join(missions, "0007.json"), "w", encoding="utf-8") as fh:
        json.dump({"id": "0007", "task": "repair the transcript",
                   "agent": "kestrel", "at": time.time(), "ended": ""}, fh)
    _cold = _brief()
    check("a teaching subject is briefed as a lesson, a leftover mission "
          "record or not", sense.METHOD_SENSE in _cold and RULE not in _cold
          and sense.DOING_SENSE not in _cold)
    check("and `board step` is gone with missions",
          "step" not in boardcli.COMMANDS
          and not hasattr(sense, "MISSION_SENSE"))
    shutil.rmtree(missions, ignore_errors=True)
    state(session="lecture")

    # ONE CARD, OPENED WITH A SENTENCE AND FINISHED WITH THE REPORT.
    def write(args, body):
        out = io.StringIO()
        old_stdin, sys.stdin = sys.stdin, io.StringIO(body)
        try:
            with contextlib.redirect_stdout(out):
                code = boardcli.cmd_write(boardcli.course_repo.Repo(root, os.path.join(root, "live")), args)
        finally:
            sys.stdin = old_stdin
        return code, out.getvalue().strip()

    code, flagged = write(["lesson", "--title", "Opening: verify the call path"],
                          "one sentence.")
    check("a --title is read as the title rather than written into it",
          code == 0 and "title: Opening: verify the call path"
          in open(flagged, encoding="utf-8").read()
          and os.path.basename(flagged) == "0001-opening-verify-the-call-path.md")
    code, odd = write(["lesson", "--nonsense", "real name"], "x")
    check("an option nobody implemented is dropped, not printed on the board",
          code == 0 and "--nonsense" not in open(odd, encoding="utf-8").read())
    for name in os.listdir(repo.cards):
        os.remove(os.path.join(repo.cards, name))

    # A model sometimes pastes its own front matter in front of the body. The
    # writer adds one, so the card must end with exactly one block.
    code, pasted = write(["lesson", "pasted block"],
                         "---\nkind: lesson\ntitle: 23b-ii-order-of-alpha\n---\n\n"
                         "**Problem 23(b)(ii).** Begin here.")
    _written = open(pasted, encoding="utf-8").read()
    _head = "---\nkind: lesson\ntitle: pasted block\n---\n"
    check("a body that opens with front matter yields one block, not two",
          code == 0 and _written.startswith(_head)
          and _written.count("---") == 2
          and "23b-ii-order-of-alpha" not in _written
          and _written.rstrip().endswith("**Problem 23(b)(ii).** Begin here."))
    code, _pasted_over = write(["--over", os.path.basename(pasted), "lesson",
                                "pasted block"],
                               "---\nkind: lesson\ntitle: mine\n---\n\nDone.")
    _rewritten = open(_pasted_over, encoding="utf-8").read()
    check("and --over strips it the same way",
          code == 0 and _rewritten.startswith("---\nkind: lesson\n")
          and "title: mine" not in _rewritten and _rewritten.rstrip().endswith("Done."))
    for name in os.listdir(repo.cards):
        os.remove(os.path.join(repo.cards, name))

    code, first = write(["lesson", "starting"], "I am about to split it in two.")
    check("a doing turn puts one sentence up at once",
          code == 0 and os.path.basename(first).startswith("0001-"))
    code, again = write(["--over", os.path.basename(first), "lesson", "the seam is cut"],
                        "Done. Split it into two functions and ran the tests.")
    check("and writes the report over it: one card, its place kept, renamed",
          code == 0 and "Split it into two functions"
          in open(again, encoding="utf-8").read()
          and len([n for n in os.listdir(repo.cards) if n.endswith(".md")]) == 1
          and os.path.basename(again).startswith("0001-")
          and "the-seam-is-cut" in os.path.basename(again))
    code, _said = write(["--over", "../../../etc/passwd", "lesson", "no"], "x")
    check("a card outside this board is refused rather than written over",
          code == 1)

    # Asking what a command does must not do it.
    before = sorted(os.listdir(repo.cards))
    out = io.StringIO()
    old_stdin, sys.stdin = sys.stdin, io.StringIO("")
    try:
        with contextlib.redirect_stdout(out):
            code = boardcli.main(["write", "--help", "--repo", root])
    finally:
        sys.stdin = old_stdin
    check("`board write --help` prints its help and writes no card",
          code == 0 and "--over" in out.getvalue()
          and sorted(os.listdir(repo.cards)) == before)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = boardcli.main(["memo", "--help", "--repo", root])
    check("and every command answers --help the same way",
          code == 0 and "board memo" in out.getvalue())
finally:
    shutil.rmtree(home, ignore_errors=True)

print()
print("%d FAILURES" % len(fails) if fails else "the method ships with the board")
sys.exit(1 if fails else 0)
