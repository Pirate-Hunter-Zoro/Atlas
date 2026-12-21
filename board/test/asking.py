#!/usr/bin/env python3
"""No sitting is about a box: the map and its boxes are gone.

  * NO SITTING IS ABOUT A BOX: no sitting is asked which part of the repository
    it is about, and none is told a boundary.
"""

import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tutorboard import sense
from tutorboard.course import repo as course_repo

fails = []


def check(name, cond):
    if cond:
        print("ok   " + name)
    else:
        fails.append(name)
        print("FAIL " + name)


fake = tempfile.mkdtemp(prefix="tutor-asking-tree-")


def sitting(where, **kw):
    os.makedirs(os.path.join(where, "live"), exist_ok=True)
    with open(os.path.join(where, "live", "state.json"), "w", encoding="utf-8") as fh:
        json.dump(kw, fh)


# ---------------------------------------------------------------------------
# A MISSION REPLACES THE SITTING; NO SITTING IS ABOUT A BOX
# ---------------------------------------------------------------------------
# The map and its boxes are gone (T50): no sitting is asked which part of the
# repository it is about, and none is told a boundary.
made = os.path.join(fake, "projects", "Parts")
os.makedirs(os.path.join(made, "live"), exist_ok=True)
with open(os.path.join(made, "tutorboard.json"), "w", encoding="utf-8") as fh:
    json.dump({"name": "Parts"}, fh)
PAD = "\n".join("# %d" % i for i in range(60)) + "\n"
for where, text in (
        (("typist", "run.py"), '"""Turns the waveform into words."""\n'),
        (("grader", "score.py"), '"""Scores a transcript against the reference."""\n'),
        (("grid", "sweep.py"), '"""Runs the parameter sweep."""\n')):
    os.makedirs(os.path.join(made, where[0]), exist_ok=True)
    with open(os.path.join(made, *where), "w", encoding="utf-8") as fh:
        fh.write(text + PAD)

sitting(made, session="lecture")
said = sense.session_sense(course_repo.Repo(made, os.path.join(made, "live")))
check("a sitting in a project made of parts is told nothing about boxes",
      "PART OF THE MAP" not in said and "COMPONENT BOUNDARY" not in said
      and "#/w/" not in said)
sitting(made, session="lecture", node="typist", chapter="typist")
check("and a legacy state naming a box changes nothing",
      "COMPONENT BOUNDARY" not in sense.session_sense(course_repo.Repo(made, os.path.join(made, "live"))))
sitting(made, session="lecture")

print()
if fails:
    print("%d FAILURES" % len(fails))
    sys.exit(1)
print("no sitting is about a box")
