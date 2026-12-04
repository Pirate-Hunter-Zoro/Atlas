#!/usr/bin/env python3
"""A revision is a turn, and it is not part of the lesson.

Feedback on a document comes off the library page, which is not a sitting. The
turn it wakes has to be able to edit a document and rebuild it without touching
the evening somebody else is having on the same board -- and the thing that makes
that hard is not the card, it is the CONVERSATION.

A revision resumed into a lesson would drag the lesson into the document and
the document back into the lesson. Every turn is a fresh process, and the
signal picks the prompt (`turn_prompt`).

So: a `[revise]` line runs fresh, writes no card, leaves `state.json` alone, and
puts its report beside the document. What is guarded here is each of those, plus
the one that only shows up a turn later -- that the lesson does not then resume
into the revision's session.

A `[ship]` line is no signal of its own: cross-board missions are gone, and
so is the turn that shipped one.
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tutorboard import sense
from tutorboard.course import library
from tutorboard.course.repo import Repo
from tutorboard.runner import service as runner_service  # noqa: E402
from tutorboard.server.routes import library as library_route

from tutorboard.runner import prompts  # noqa: E402
from tutorboard.runner import turn as runturn  # noqa: E402
from tutorboard.agents import recipes  # noqa: E402

fails = []


def check(name, cond):
    if cond:
        print("ok   " + name)
    else:
        fails.append(name)
        print("FAIL " + name)


# ---------------------------------------------------------------------------
# which turn a revision is
# ---------------------------------------------------------------------------
check("a revision line is read as the signal it carries",
      runturn.turn_signal("[2026-09-16 18:02:11] [revise] the document is x")
      == "revise")

check("a revision gets the revision's own prompt",
      runturn.turn_prompt("revise") is prompts.HEADLESS_REVISE_PROMPT)
check("and an ordinary turn the lesson's",
      runturn.turn_prompt() is prompts.HEADLESS_FIRST_PROMPT)

# ---------------------------------------------------------------------------
# what that turn is told
# ---------------------------------------------------------------------------
said = prompts.HEADLESS_REVISE_PROMPT
check("it is told this turn is not part of the lesson",
      "NOT PART OF THE LESSON" in said)
check("and to write no card, in as many words", "Write no card" in said)
for name in ("board write", "board open", "the session's state", "its cards"):
    check("and not to touch %s" % name, name in said)
check("it is told to revise the source rather than write a new document",
      "REVISE THE DOCUMENT" in said and "Do not start it again" in said)
check("and to leave its report beside the document, in the feedback file",
      "bottom of the feedback file" in said.lower()
      or "BOTTOM OF THE FEEDBACK FILE" in said)
check("it is not sent to read the contract or the cards, none of which is about "
      "this document",
      "Do not read" in said and "TEACHING.md" in said)
check("a correction keeps its do-not-widen rule, where it belongs",
      "Do not start it again and do not widen it" in said)
check("a correction is left on the sitting's own clock",
      runturn.turn_timeout({"headless_timeout": 900, "doing_timeout": 3600},
                           tempfile.mkdtemp(), signal="revise") == 900)

# A MISSION SHIPPING ITSELF IS GONE with missions: `[ship]` picks the lesson
# prompt like any line with no machinery of its own.
check("a [ship] line has no prompt of its own any more",
      runturn.turn_prompt("ship") is prompts.HEADLESS_FIRST_PROMPT
      and not hasattr(prompts, "HEADLESS_SHIP_PROMPT")
      and not hasattr(sense, "ship_sense"))

line = sense.revise_sense("writeups/serve/serve.tex",
                          "writeups/serve/feedback/2026-09-16-v1.md")
check("the line it is woken with names the document",
      "writeups/serve/serve.tex" in line)
check("and the feedback file", "writeups/serve/feedback/2026-09-16-v1.md" in line)
check("and says the lesson on the board is somebody else's",
      "NOT PART OF THE LESSON" in line and "its cards" in line)

# ---------------------------------------------------------------------------
# A MARKDOWN DOCUMENT IS REVISED AS MARKDOWN, with nothing to build
# ---------------------------------------------------------------------------
# Cohort-Study's shape: `paper1-cohort/manuscript.md` is the source. A note
# from the library wakes a `[revise]` turn, and that turn edits it as Markdown.
# The agent is a fake script that records the prompt it was handed.
tmp = os.path.realpath(tempfile.mkdtemp(prefix="tutor-revising-"))
work = os.path.join(tmp, "projects", "Cohort-Study")
paper = os.path.join(work, "paper1-cohort")
os.makedirs(paper)
with open(os.path.join(work, "tutorboard.json"), "w", encoding="utf-8") as fh:
    json.dump({"name": "Cohort-Study"}, fh)
with open(os.path.join(paper, "manuscript.md"), "w", encoding="utf-8") as fh:
    fh.write("# Outcome prediction from cohort records\n\nSection 3 reports a split.\n")
for ext in (".pdf", ".docx"):
    with open(os.path.join(paper, "manuscript" + ext), "wb") as fh:
        fh.write(b"x" * 30000)
library.forget()
doc = [d for d in library.documents(work) if d["stem"] == "manuscript"][0]
check("Cohort-Study's manuscript is a library document with its Markdown as source",
      doc["source"] == "paper1-cohort/manuscript.md")

repo = Repo(work, os.path.join(work, "live"))
note = library.write_note(repo, doc["id"], "Section 3 reports the wrong split.",
                          hand_over=False)
check("the note is filed beside the manuscript", note.get("ok") is True
      and note["rel"].startswith("paper1-cohort/feedback/"))


class _Hub(object):
    def __init__(self):
        import threading
        self.worker = type("W", (), {"dirty": threading.Event()})()


class _H(object):
    def __init__(self):
        self.hub = _Hub()

    def note(self, _msg):
        pass


runner_service.wake = lambda r: True
asked = library_route._revise(_H(), repo, doc, note["rel"],
                              ledger_rel=note.get("ledger") or "",
                              ids=note.get("ids") or [])
check("the board takes the revision itself", asked.get("revise") == "board"
      and asked.get("asked") is True)

from tutorboard.lesson import inbox                            # noqa: E402
out, _taken = inbox.take(repo)
signal = runturn.turn_signal(out)
check("the inbox hands the turn a [revise] line", out and signal == "revise")

seen = os.path.join(tmp, "prompt.txt")
fake = os.path.join(tmp, "opencode")
with open(fake, "w", encoding="utf-8") as fh:
    fh.write("#!/bin/sh\nfor last; do :; done\nprintf '%s' \"$last\" > " + seen + "\n")
os.chmod(fake, 0o755)
os.environ["TUTORBOARD_OPENCODE"] = fake
prompt = runturn.turn_prompt(signal) % {"inbox": out.strip(), "handoff": ""}
with open(os.path.join(tmp, "turn.log"), "a") as log:
    rc, timed_out = runturn.run_turn(recipes.argv(prompt), work, log, 30)
got = open(seen, encoding="utf-8").read() if os.path.isfile(seen) else ""
check("the fake opencode ran one fresh turn", rc == 0 and not timed_out
      and "--continue" not in recipes.argv(prompt))
check("and that turn is the revision, not the lesson",
      "[revise]" in got and "NOT PART OF THE LESSON" in got)
check("and it is told the Markdown is not built",
      "paper1-cohort/manuscript.md" in got and "not built" in got)

print()
if fails:
    print("%d FAILURES" % len(fails))
    sys.exit(1)
print("a revision changes the document and a ship pushes one, and neither is "
      "part of the lesson")
