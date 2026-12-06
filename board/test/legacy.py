#!/usr/bin/env python3
"""A session stored before a subject was renamed still resolves to it.

    python3 test/legacy.py

`courses/Galois-Theory` became `courses/Math-Explorations`. A session in
`sessions/` keeps the subject id and the write-up path it was bound to, so
the board maps those forward through `subjects.LEGACY`. This is a
compatibility shim, not a second name: `find` returns the renamed subject,
`stored_root` its directory, and the old `writeup` path resolves inside it.
"""

import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

base = os.path.realpath(tempfile.mkdtemp(prefix="tutor-legacy-"))
os.environ["TUTORBOARD_COURSES"] = base
os.environ.pop("TUTORBOARD_SESSION", None)

from tutorboard import sessions, subjects                    # noqa: E402
from tutorboard.course import homework                        # noqa: E402
from tutorboard.course import repo as course_repo             # noqa: E402

OLD = "courses/Galois-Theory"
NEW = "courses/Math-Explorations"
HW = "chapters/ch07-splitting-fields/homework/ch07-homework.tex"
OLD_HW = "%s/%s" % (OLD, HW)

fails = []


def check(name, cond, detail=""):
    if cond:
        print("ok   " + name)
    else:
        fails.append(name)
        print("FAIL " + name + (("\n       " + str(detail)) if detail else ""))


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


try:
    course = os.path.join(base, NEW)
    write(os.path.join(course, "tutorboard.json"),
          json.dumps({"name": "Math Explorations"}))
    write(os.path.join(course, HW),
          "\\begin{problem}{7.1}\nShow it.\n\\end{problem}\n"
          "% ===== SOLUTION 7.1 =====\n% ===== END SOLUTION 7.1 =====\n")

    # A merge moves the tracked files and leaves ignored ones (a textbook,
    # readings, built PDFs) under the old name. That husk has no
    # tutorboard.json, so it is not a subject and must not stop the map.
    write(os.path.join(base, OLD, "textbook", "index.json"), "{}\n")
    check("a residue-only old directory is not a subject",
          OLD not in [one["id"] for one in subjects.all(base)])
    check("and it does not keep the pre-rename id from mapping",
          subjects.canonical(OLD, base) == NEW
          and subjects.canonical_path(OLD_HW, base)
          == "%s/%s" % (NEW, HW))

    # A directory that still holds a real subject (a fixture, or a tree
    # mid-rename) keeps its own id.
    other = os.path.realpath(tempfile.mkdtemp(prefix="tutor-legacy-real-"))
    try:
        write(os.path.join(other, OLD, "tutorboard.json"),
              json.dumps({"name": "Galois Theory"}))
        check("a real pre-rename subject is still listed and not redirected",
              subjects.canonical(OLD, other) == OLD
              and any(one["id"] == OLD for one in subjects.all(other)))
    finally:
        shutil.rmtree(other, ignore_errors=True)

    found = subjects.find(OLD, base)
    check("subjects.find maps a pre-rename id to the renamed subject",
          found and found["id"] == NEW and found["root"] == course, found)
    check("the canonical path rewrites only the subject prefix",
          subjects.canonical_path(OLD_HW) == "%s/%s" % (NEW, HW)
          and subjects.canonical_path("courses/Probability/x.tex")
          == "courses/Probability/x.tex")
    check("subject_dir accepts the pre-rename id",
          (sessions.subject_dir(OLD, base) or {}).get("id") == NEW)

    rec = sessions.new("Ch 7", base=base)
    sid = rec["id"]
    where = sessions.path(sid, base)
    rec.update({"subject": OLD, "writeup": OLD_HW})
    with open(os.path.join(where, "session.json"), "w", encoding="utf-8") as fh:
        json.dump(rec, fh)

    repo = sessions.repo(sid, base)
    check("a pre-rename session works in the renamed subject's root",
          repo.root == course and repo.session == where, repo.root)
    state = repo.state()
    check("its old write-up path is rewritten to the new subject",
          state.get("writeup") == "%s/%s" % (NEW, HW), state.get("writeup"))
    check("and it resolves to the same homework set",
          state.get("hw") == HW, state.get("hw"))
    check("homework.find sees the set through the new root",
          (homework.find(repo.root, state) or {}).get("name") == "ch07")

    pdf = os.path.join(course, os.path.splitext(HW)[0] + ".pdf")
    write(pdf, "%PDF-1.4 fake\n")
    from tutorboard.course import library                    # noqa: E402
    current = library._current_writeup(repo, OLD)
    check("the library resolves its write-up through the new prefix",
          current and current["rel"] == os.path.splitext(HW)[0] + ".pdf",
          current)

    again, changed = sessions.bind(sid, OLD, base=base)
    check("binding to its pre-rename id is the same subject, not a move",
          not changed and again.get("subject") == OLD)
finally:
    shutil.rmtree(base, ignore_errors=True)

print()
if fails:
    print("%d FAILURES" % len(fails))
    sys.exit(1)
print("a pre-rename session resolves to the renamed subject")
