"""Everything a cold turn has to know: the brief and the recap.

Every turn is a cold turn, so the brief is what a turn costs before it teaches.
It carries the method as `tutorboard.sense` states it, the subject's RULES.md
as committed at HEAD (flagging a working-tree edit), the subject's TUTOR.md,
a mise pin behind in the subject (to propose its bump), and what the owner
did away from the board. It points at board/TEACHING.md for a rule's detail. A subject's README.md is the
owner's and never enters the brief.

`recap` is the lesson so far: one line per card, the newest in full, the
student's turns. The runner renders both in-process and hands them to every
lesson turn (`turn_context`); `board brief` and `board recap` print the same
text for manual use.

`test/tokens.py` holds a fixture brief to `BUDGET` characters.
"""

import json
import os
import re

from . import memo, reasoning, subjects
from .course import config
from .course import homework
from .lesson import git as lesson_git
from .lesson import inbox


# The method in full, for the one section a rule needs. Turns run from the
# Atlas root, so the relative name is the one to open. Courses and projects
# read TEACHING.md; a media subject reads the companion method instead.
METHOD = "board/TEACHING.md"
COMPANION_METHOD = "board/COMPANION.md"

# What a fixture brief may cost, in characters (`test/tokens.py`).
BUDGET = 14000

# Cards the recap names as lines: bounded, since every turn reads it.
LINES = 40

# Past this many characters the recap is compact: the newest card whole and
# one line per earlier card.
RECAP_LIMIT = 12000

# The most the book's chapter list may cost the brief, in characters.
BOOK_CHARS = 1500

# The most a project's blueprint notes (overview, status, focus component,
# recent progress) may cost the brief, in characters.
PROJECT_CHARS = 2600

# The subjects an unbound session's brief names, so a bind matches one rather
# than making a near-duplicate.
SUBJECTS = 60

# The other open sessions on the same subject a brief names.
SIBLINGS = 5

# The mechanics of a turn; only a turn reads the brief.
TURN_SENSE = (
    "This turn is its own session; nothing you hold survives it but the lesson "
    "on disk (its recap), RULES.md and TUTOR.md. When this turn changes "
    "where things are, what is happening now, an open decision or what got "
    "done, rewrite that section with `board memo <section>` (its whole new text "
    "on stdin; TUTOR.md is capped at %d words). Never write RULES.md. Do not "
    "wait: the next message starts a fresh turn." % memo.WORDS
)


def rules_sense(root):
    """The RULES.md section of the brief, or "" where the subject has none."""
    text, drift = memo.rules(root)
    if not text and not drift:
        return ""
    out = ["\n--- RULES.md: the owner's rules, as committed at HEAD ---"]
    out.append(text or "(none committed)")
    if drift == "edited":
        out.append("[RULES.md in the working tree differs from HEAD. The rules "
                   "above are HEAD's; the edit binds nobody until the owner "
                   "commits it.]")
    elif drift == "uncommitted":
        out.append("[RULES.md exists in the working tree but was never "
                   "committed; it binds nobody until the owner commits it.]")
    elif drift == "deleted":
        out.append("[RULES.md is deleted in the working tree but not at HEAD; "
                   "the rules above still bind.]")
    return "\n".join(out)


def tutor_sense(repo):
    """The TUTOR.md section of the brief."""
    if _unbound(repo):
        return ("\n--- TUTOR.md ---\nThis session is bound to no subject, so "
                "there is no TUTOR.md. Once the owner names the course, "
                "project or media subject, `board bind courses/<Name>`, "
                "`board bind projects/<Name>` or `board bind media/<Name> "
                "--medium <medium>` (`--create` for a new one) binds it.")
    text = memo.tutor(repo.root)
    if not text:
        return ("\n--- TUTOR.md ---\nNone yet. Start it with `board memo "
                "<section>`; the sections are %s."
                % ", ".join('"%s"' % s for s in memo.SECTIONS))
    n = memo.word_count(text)
    return ("\n--- TUTOR.md: your own notes on this subject (%d of %d words) ---\n%s"
            % (n, memo.WORDS, text))


def canvas_sense(repo, st):
    """The brief's line for a canvas (`view: slate`): what it is, its inked
    pages in order, and `board slate --all`; else ""."""
    if not getattr(repo, "stored", False) or st.get("view") != "slate":
        return ""
    from . import sessions                                   # local: a cycle
    try:
        pages = sessions.slate_pages(os.path.basename(os.path.normpath(repo.live)),
                                     getattr(repo, "atlas", None))
    except Exception:                                        # noqa: BLE001
        pages = []
    head = ("canvas: this session is a canvas the owner wrote on with no tutor, "
            "and handed to you whole. Its pages are its lesson: read every one "
            "before you answer (`board slate --all` prints them all)")
    if not pages:
        return head + "; none has ink yet."
    return head + ". %d page%s, in order:\n%s" % (
        len(pages), "" if len(pages) == 1 else "s",
        "\n".join("  page %d: %s" % (i, p) for i, p in enumerate(pages, start=1)))


def _unbound(repo):
    """A stored session bound to no subject: its root is the Atlas root."""
    atlas = getattr(repo, "atlas", None)
    if not getattr(repo, "stored", False) or not atlas:
        return False
    return os.path.realpath(repo.root) == os.path.realpath(atlas)


def pins_sense(root, state_dir=None):
    """The subject's mise pins behind, as brew-upgrade.py last found them
    (tools.json `pins`, `toolplan`), with the bump to propose; or "". A pin
    is this subject's when its directory is `root` or one level down."""
    from . import paths, toolplan
    try:
        pins = toolplan.read(state_dir or paths.STATE_DIR).get("pins") or []
        here = os.path.realpath(root)
    except Exception:                                        # noqa: BLE001
        return ""
    mine = []
    for p in pins:
        if not isinstance(p, dict) or not p.get("dir"):
            continue
        d = os.path.realpath(str(p["dir"]))
        if d == here or os.path.dirname(d) == here:
            rel = os.path.relpath(d, here)
            mine.append("  %s %s -> %s%s" % (p.get("tool"), p.get("pinned"),
                                            p.get("latest"),
                                            "" if rel == "." else " (in %s/)" % rel))
    if not mine:
        return ""
    return "\n".join(
        ["\n--- toolchain pins behind (mise.toml) ---"] + mine +
        ["Propose the bump to the owner once, at a pause, and make it only on "
         "their yes: `mise upgrade --bump <tool>` in that directory rewrites "
         "mise.toml and mise.lock; then `board check`, and one commit of both "
         "files. Nothing else moves a pin."])


def _kind(repo, st=None):
    """The bound subject's kind: from state.subject's parent, else the
    subject directory's own family, else discovery. "" when unbound."""
    st = st if isinstance(st, dict) else (getattr(repo, "state", lambda: {})() or {})
    subject = str(st.get("subject") or "").replace("\\", "/").strip("/")
    for parent, kind in subjects.DIRS:
        if subject.startswith(parent + "/"):
            return kind
    root = getattr(repo, "root", None)
    base = getattr(repo, "atlas", None)
    if root:
        kind = subjects.kind_of(root, base) if base else subjects.kind_of(root)
        if kind:
            return kind
        derived = os.path.dirname(os.path.dirname(os.path.realpath(root)))
        kind = subjects.kind_of(root, derived)
        if kind:
            return kind
        found = subjects.find(root, base) if base else subjects.find(root)
        if found:
            return found.get("kind") or ""
    return ""


def media_sense(repo, st):
    """A media subject's brief: kind, medium, the ordered positions and the
    current one, and the guide's and map's paths and read commands. Every
    value is read live from the working tree (never from git), so an advance
    just recorded shows at once."""
    from . import media                                       # local: light
    root = repo.root
    base = getattr(repo, "atlas", None)
    subject = str((st or {}).get("subject") or "").strip().strip("/")
    if subject:
        subject = subjects.canonical(subject, base)
    else:
        found = subjects.find(root, base)
        subject = (found or {}).get("id") or subjects.identify(root)
    # A session's branch worktree has its own copy of the subject: the brief
    # names the subject as the Atlas root does (id and saved positions), and
    # reads its stores live from the branch's copy while it holds them.
    main_root = root
    if base and subject:
        cand = os.path.join(base, *subject.split("/"))
        if os.path.isdir(cand):
            main_root = cand
    if os.path.isdir(main_root) and not os.path.isdir(root):
        root = main_root
    # A session's branch worktree starts from main: a store the session has
    # not touched on its branch yet (guide.json, map.json, progress.json) is
    # main's copy; one it wrote on the branch is the branch's.
    cfg = config.read_config(root)
    medium = cfg.get("medium") or "INVALID OR MISSING (%s)" % (
        "; ".join(cfg.get("medium_problems") or []) or "no medium")
    progress_note = ""
    prog_root = _store_root(root, main_root, "progress.json")
    try:
        positions = media.read_progress(prog_root)
    except Exception as exc:                                 # noqa: BLE001
        positions = []
        progress_note = str(exc)
    guide_note = ""
    guide_root = _store_root(root, main_root, "guide.json")
    try:
        count = len(media.list_guide(guide_root))
    except Exception as exc:                                 # noqa: BLE001
        count = 0
        guide_note = "unreadable: %s" % exc
    if not guide_note:
        guide_note = "%d entr%s" % (count, "y" if count == 1 else "ies")
    map_root = _store_root(root, main_root, "map.json")
    try:
        book_count = len(media.read_map(map_root)["books"])
    except Exception:                                        # noqa: BLE001
        book_count = 0
    out = ["", "--- the media companion: kind media ---", "kind: media",
           "medium: %s" % medium,
           "positions: %s" % (" -> ".join(positions) if positions
                               else "none recorded yet"),
           "current: %s" % (positions[-1] if positions else "none")]
    if progress_note:
        out.append("progress problem: %s" % progress_note)
    out.append("guide: %s/guide.json (%s; read live from the working tree)"
               % (subject, guide_note))
    out.append("read the guide before answering: `board guide list %s`"
               % subject)
    out.append("map: %s/map.json (%d book%s; read live from the working tree) "
               "-- read it with `board map list %s`"
               % (subject, book_count, "" if book_count == 1 else "s",
                  subject))
    out.append("method: %s -- the companion method for media"
               % COMPANION_METHOD)
    return "\n".join(out)


def _store_root(root, main_root, name):
    """Where the brief reads a subject store `name` (guide.json, map.json,
    progress.json): on the session's branch worktree `root` when the session
    has written that file there, else on `main_root` (the copy it starts
    from). A store the session has not touched is main's."""
    if os.path.isfile(os.path.join(root, name)):
        return root
    return main_root


def _project_state(doc):
    """A compact one-line state for the project blueprint: the current
    component and the next recommendation when either is recorded."""
    bits = []
    current = doc.get("current")
    if current:
        bits.append("current: %s" % current)
    nxt = doc.get("next")
    if (isinstance(nxt, dict) and nxt.get("component")
            and nxt.get("text")):
        bits.append("next: %s -- %s" % (nxt["component"], nxt["text"]))
    return "; ".join(bits) if bits else "nothing recorded yet"


_PROJECT_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
_PROJECT_SENTINEL_RE = re.compile(r"(?i)===\s*(end\s+data|data)\b")


def _project_text(value, cap):
    """Blueprint text as one safe brief line: controls stripped, whitespace
    collapsed, DATA sentinels neutralized, and capped."""
    if not isinstance(value, str):
        value = "" if value is None else str(value)
    said = _PROJECT_CONTROL_RE.sub("", value)
    said = " ".join(said.split())
    said = _PROJECT_SENTINEL_RE.sub(
        lambda m: "===[%s" % re.sub(r"\s+", "_", m.group(1)).upper(), said)
    if len(said) > cap:
        said = said[:max(0, cap - 1)].rstrip() + "…"
    return said


def _project_names(names, cap=140):
    """A bounded comma list of component names."""
    shown, size = [], 0
    for i, name in enumerate(names):
        one = _project_text(name, 60)
        if not one:
            continue
        if size + len(one) + 2 > cap:
            shown.append("and %d more" % (len(names) - i))
            break
        shown.append(one)
        size += len(one) + 2
    return ", ".join(shown)


def _project_status_summary(doc):
    """Component status counts, with the names of done and active ones."""
    groups = {"done": [], "active": [], "planned": []}
    for comp in doc.get("components") or ():
        status = comp.get("status")
        if status in groups:
            groups[status].append(comp.get("name") or comp.get("id") or "")
    bits = []
    for status in ("done", "active", "planned"):
        names = groups[status]
        word = "component" if len(names) == 1 else "components"
        said = "%d %s %s" % (len(names), status, word)
        if status in ("done", "active") and names:
            listed = _project_names(names)
            if listed:
                said += " (%s)" % listed
        bits.append(said)
    return "components: " + "; ".join(bits)


def _project_focus_lines(doc, focus_id):
    """The focused component's own block: name, id, kind, status, summary,
    its parts and the part relations joining them."""
    comp = None
    for one in doc.get("components") or ():
        if one.get("id") == focus_id:
            comp = one
            break
    if not comp:
        return []
    out = ["focus component: %s [%s, %s, %s]"
           % (_project_text(comp.get("name"), 80),
              _project_text(comp.get("id"), 64),
              _project_text(comp.get("kind"), 40),
              _project_text(comp.get("status"), 20))]
    summary = _project_text(comp.get("summary"), 260)
    if summary:
        out.append("  summary: %s" % summary)
    parts = [p for p in doc.get("parts") or ()
             if p.get("component") == focus_id]
    names = {p.get("id"): p.get("name") or p.get("id") for p in parts}
    if parts:
        out.append("  parts:")
        for part in parts:
            out.append("    - %s [%s, %s]: %s" % (
                _project_text(part.get("name"), 80),
                _project_text(part.get("kind"), 40),
                _project_text(part.get("status"), 20),
                _project_text(part.get("summary"), 180)))
    prels = [r for r in doc.get("part_relations") or ()
             if r.get("from") in names and r.get("to") in names]
    if prels:
        out.append("  part relations:")
        for rel in prels:
            out.append("    - %s -> %s: %s -- %s" % (
                _project_text(names.get(rel.get("from")), 80),
                _project_text(names.get(rel.get("to")), 80),
                _project_text(rel.get("label"), 80),
                _project_text(rel.get("explanation"), 180)))
    return out


def _project_progress_lines(doc):
    """The last up to eight progress entries, newest last, each capped."""
    entries = list(doc.get("progress") or ())[-8:]
    if not entries:
        return []
    names = {c.get("id"): c.get("name") or c.get("id")
             for c in doc.get("components") or ()}
    out = ["progress:"]
    for entry in entries:
        out.append("  %s. %s: %s" % (
            entry.get("seq"),
            _project_text(names.get(entry.get("component"),
                                    entry.get("component")), 80),
            _project_text(entry.get("text"), 160)))
    return out


def _project_cap(lines, cap=PROJECT_CHARS):
    """The project block, trimmed to the project budget with a clear mark."""
    text = "\n".join(lines)
    if len(text) <= cap:
        return text
    tail = "\n… (project blueprint notes truncated)"
    return text[:max(0, cap - len(tail))].rstrip() + tail


def project_sense(repo, st):
    """A project subject's brief: kind, the blueprint's path, read command and
    live current/next state, then the project overview, component status,
    focused component and recent progress, all capped. Every value is read
    live from the working tree (never from git); a bad file becomes a one-line
    problem note instead of an error."""
    from . import blueprint                                   # local: light
    root = repo.root
    base = getattr(repo, "atlas", None)
    subject = str((st or {}).get("subject") or "").strip().strip("/")
    try:
        if subject:
            subject = subjects.canonical(subject, base)
        else:
            found = subjects.find(root, base)
            subject = (found or {}).get("id") or subjects.identify(root)
    except Exception:                                        # noqa: BLE001
        subject = subject or "unknown"
    doc = None
    try:
        # A session's branch worktree holds its own copy of the blueprint
        # when it has touched it; one it never had there is main's. When both
        # copies exist the newer file is the live one, so progress written on
        # either side shows on the next brief.
        doc_root = root
        if base and subject and root != os.path.join(base, *subject.split("/")):
            cand = os.path.join(base, *subject.split("/"))
            here_bp = os.path.join(root, "blueprint.json")
            main_bp = os.path.join(cand, "blueprint.json")
            if not os.path.isfile(here_bp) and os.path.isfile(main_bp):
                doc_root = cand
            elif os.path.isfile(here_bp) and os.path.isfile(main_bp):
                try:
                    if os.stat(main_bp).st_mtime_ns > os.stat(here_bp).st_mtime_ns:
                        doc_root = cand
                except OSError:
                    pass
        doc = blueprint.read_blueprint(doc_root)
        state = _project_state(doc)
    except Exception as exc:                                 # noqa: BLE001
        state = "unreadable: %s" % " ".join(str(exc).split())
    out = ["", "--- the project blueprint: kind project ---", "kind: project",
           "blueprint: %s/blueprint.json (%s; read live from the working tree)"
           % (subject, state),
           "read the blueprint before answering: `board blueprint list %s`"
           % subject]
    if not isinstance(doc, dict):
        return "\n".join(out)
    notes = []
    overview = doc.get("overview")
    if isinstance(overview, dict):
        for key in ("what", "use", "flow", "output"):
            said = _project_text(overview.get(key), 220)
            if said:
                notes.append("overview %s: %s" % (key, said))
    if doc.get("components"):
        notes.append(_project_status_summary(doc))
    focus_id = None
    raw_focus = (st or {}).get("focus") if isinstance(st, dict) else None
    if isinstance(raw_focus, str) and blueprint.ID_RE.match(raw_focus):
        focus_id = raw_focus
    if focus_id:
        notes.extend(_project_focus_lines(doc, focus_id))
    notes.extend(_project_progress_lines(doc))
    if notes:
        head = "\n".join(out) + "\n"
        room = max(0, PROJECT_CHARS - len(head))
        out.append(_project_cap(notes, room))
    return "\n".join(out)


def subjects_sense(repo):
    """The existing subjects, as one line of `id (name)`, at most SUBJECTS
    of them, or ""."""
    try:
        every = subjects.all(getattr(repo, "atlas", None))
    except Exception:                                        # noqa: BLE001
        return ""
    if not every:
        return ""
    def _label(s):
        if s.get("kind") == "media":
            return "%s (%s — %s)" % (s["id"], s["name"],
                                     s.get("medium") or "unknown medium")
        return ("%s (%s)" % (s["id"], s["name"]) if s["name"] != s["slug"]
                else s["id"])
    said = [_label(s) for s in every[:SUBJECTS]]
    if len(every) > SUBJECTS:
        said.append("and %d more" % (len(every) - SUBJECTS))
    return "subjects there are: " + ", ".join(said)


def siblings_sense(repo, subject):
    """The other open sessions bound to `subject`, each with its write-up and
    newest card's title, so a new lecture knows where its sibling is; ""
    when there are none."""
    from . import sessions                     # local: it imports the course package
    base = getattr(repo, "atlas", None)
    here = os.path.basename(os.path.normpath(getattr(repo, "live", "") or ""))
    try:
        every = sessions.all(base)
    except Exception:                                        # noqa: BLE001
        return ""
    open_ = [r for r in every if r.get("subject") == subject
             and not r.get("ended") and r.get("id") != here]
    if not open_:
        return ""
    out = ["other open sessions on %s:" % subject]
    for rec in open_[:SIBLINGS]:
        last = (sessions.summary(rec, base).get("last_card") or {})
        out.append("  - %s%s: write-up %s, last card %s" % (
            rec["id"], (' "%s"' % rec["title"]) if rec.get("title") else "",
            subjects.canonical_path(rec.get("writeup"), base) or "none",
            ('"%s"' % last["title"]) if last.get("title") else "none"))
    if len(open_) > SIBLINGS:
        out.append("  - …and %d more." % (len(open_) - SIBLINGS))
    return "\n".join(out)


def book_sense(root):
    """The textbook a course carries, as one line of its chapters, or "". A
    resource listing, not a syllabus: it points the turn at the book without
    narrowing what the course may take up.

    `board writeup new chNN` takes these numbers.
    """
    try:
        every = homework.chapters(root)
    except Exception:                                        # noqa: BLE001
        return ""
    if not every:
        return ""
    head = "book: %d chapter%s -- " % (len(every), "" if len(every) == 1 else "s")
    said, n = [], len(head)
    for c in every:
        one = ("%s %s" % (str(c.get("num") or "").strip(),
                          (c.get("title") or c.get("slug") or "").strip())).strip()
        if n + len(one) + 2 > BOOK_CHARS:
            said.append("and %d more" % (len(every) - len(said)))
            break
        said.append(one)
        n += len(one) + 2
    return head + "; ".join(said) + _book_index(root)


def _book_index(root):
    """How a reference in the book is looked up: `board textbook find` where
    textbook/ is indexed, `ingest` where it holds a PDF that is not."""
    from .course import book
    try:
        if book.indexed(root):
            return ("\nbook index: `board textbook find <ref>` (\"3.4\", \"§2.1\", "
                    "\"p. 295\") gives its pages and text")
        if book.pdfs(root):
            return ("\nbook index: none yet; `board textbook ingest %s` makes "
                    "it" % os.path.basename(os.path.normpath(root)))
    except Exception:                                        # noqa: BLE001
        pass
    return ""


def beside_sense(repo):
    """What somebody did to this workspace that you have not been told about.
    The wording says three times that it is the owner's work done elsewhere,
    because a turn claiming that work as its own is undetectable on the board.
    """
    try:
        rec = lesson_git.beside_the_lesson(repo)
    except Exception:                                        # noqa: BLE001
        return ""
    if not rec:
        return ""                       # not a git repository; nothing to say

    commits = rec.get("commits") or []
    files = rec.get("uncommitted") or []
    if not commits and not files:
        return ""                       # silent when there is nothing

    out = ["\n--- what THEY did, away from the board ---"]
    out.append(
        "Work below was done by the PERSON, in their own editor, outside this "
        "board. YOU DID NOT DO ANY OF IT. Do not describe it as something you "
        "did, and do not assume you know what is in it -- read the files if the "
        "lesson touches them.")

    if commits:
        out.append("")
        out.append("They committed %d thing%s to this workspace:"
                   % (len(commits), "" if len(commits) == 1 else "s"))
        for c in commits[:lesson_git.BESIDE_COMMITS]:
            out.append("  - %s" % c["subject"])
        if len(commits) > lesson_git.BESIDE_COMMITS:
            out.append("  - …and %d more."
                       % (len(commits) - lesson_git.BESIDE_COMMITS))

    if files:
        out.append("")
        out.append("And %d file%s in this workspace %s uncommitted right now:"
                   % (rec["files"], "" if rec["files"] == 1 else "s",
                      "is" if rec["files"] == 1 else "are"))
        out.append("  " + ", ".join(files))
        if rec["files"] > len(files):
            out.append("  (%d more, and the lesson's own live/ is not counted)"
                       % (rec["files"] - len(files)))

    out.append("")
    out.append("If it bears on what you are teaching, open it and teach THAT. "
               "If it does not, say nothing about it at all.")
    return "\n".join(out)


def briefing(repo, sense, chapter=None):
    """The whole cold briefing as one string. `sense` is passed in, not
    imported (it reaches into the course package).
    """
    root = repo.root
    st = repo.state()
    kind = _kind(repo, st)
    out = []

    head = " — ".join(x for x in (st.get("course"), st.get("session"),
                                  st.get("chapter")) if x)
    # A stored session's state names itself (`id`, `subject`, `title`): it
    # is open, even before a course or project names it.
    named = st.get("id") or st.get("subject") or st.get("title")
    if not head and getattr(repo, "stored", False):
        head = " — ".join(x for x in (st.get("subject") or st.get("title"),
                                      st.get("id")) if x)
    out.append(head or "no session open")
    # An unbound session is a generic lecture: taught now, sent at End.
    if getattr(repo, "stored", False) and not st.get("subject"):
        out.append("subject: none -- this session is a generic lecture, bound "
                   "to no course, project or media subject. Teach it now. Bind "
                   "it only when the owner names a subject: `board bind "
                   "courses/<Name>`, `board bind projects/<Name>` or `board "
                   "bind media/<Name> --medium <medium>`, `--create` only when "
                   "no subject below fits. "
                   "Otherwise the owner sends it to one at End, and the "
                   "wrap-up writes it up there. A lesson that belongs to no "
                   "subject goes to Random lessons, the catch-all: `board bind "
                   "%s`." % subjects.SCRATCH)
        names = subjects_sense(repo)
        if names:
            out.append(names)
    elif getattr(repo, "stored", False):
        beside_open = siblings_sense(repo, st.get("subject"))
        if beside_open:
            out.append(beside_open)
    canvas = canvas_sense(repo, st)
    if canvas:
        out.append(canvas)
    if kind == "media":
        out.append(media_sense(repo, st))
    elif kind == "project":
        out.append(project_sense(repo, st))
    # The write-up's counts every turn: a debt on the brief gets paid. In do
    # mode the counts stay, without the next problem or the call to pay them:
    # a request there is the scope, and a write-up is made only when asked for.
    no_writeup = kind in ("project", "media")
    hw_set = None if no_writeup else homework.bound(root, st)
    do = config.mode_of(st) == "do"
    pay = "" if do else "; `board writeup add <label>` for each agreed answer"
    if hw_set:
        try:
            hw_st = homework.status(root, st)
        except Exception:
            hw_st = None
        if hw_st and hw_st.get("total"):
            line = "writeup: %s (%s) -- %d of %d written up" % (
                hw_st["name"], hw_st["rel"], hw_st["written"], hw_st["total"])
            if hw_st.get("stated", 0) < hw_st["total"]:
                line += ", %d statement(s) not yet transcribed" % (
                    hw_st["total"] - hw_st["stated"])
            if hw_st.get("next") and not do:
                line += ", next %s unless they set it aside" % hw_st["next"]
            # The problem on their screen, when one is pinned.
            if st.get("problem") and homework.current(
                    hw_st["problems"], st["problem"]) == st["problem"]:
                line += "; problem %s is on their screen" % st["problem"]
            out.append(line + pay)
        else:
            out.append("writeup: %s (%s) -- nothing written yet%s"
                       % (hw_set["name"], hw_set["rel"], pay))
    elif not do and not no_writeup:
        out.append("writeup: none yet -- the first `board writeup add <label>` "
                   "starts it%s" % (
                       "" if not (getattr(repo, "stored", False)
                                  and not st.get("subject"))
                       else ", once the session is bound to a subject; sent "
                            "at End, the wrap-up writes up its agreed answers"))
    if not _unbound(repo) and kind != "media":
        book = book_sense(root)
        if book:
            out.append(book)
    # Who writes the code: the session's mode, and only that.
    cfg = config.read_config(root)
    out.append("mode: %s" % config.mode_of(st))
    # The check, always as `board check`, which runs from the subject's root.
    if cfg.get("check_line"):
        out.append("check: `board check` (runs `%s` from the subject's root; "
                   "before a push that changed code, and the report says "
                   "whether it passed)" % cfg["check_line"])

    out.append("\n--- the method, and what this sitting is ---\n"
               + sense.session_sense(repo))

    if not _unbound(repo):
        # The owner's RULES.md lives in the main checkout; a session's branch
        # worktree carries a copy only once main's was merged in.
        rules_root = root
        if getattr(repo, "branch_tree", None) and getattr(repo, "atlas", None) \
                and repo.subject:
            main_sub = os.path.join(repo.atlas, *str(repo.subject).split("/"))
            if os.path.isdir(main_sub):
                rules_root = main_sub
        said = rules_sense(rules_root)
        if said:
            out.append(said)
    out.append(tutor_sense(repo))
    if not _unbound(repo):
        pins = pins_sense(root)
        if pins:
            out.append(pins)

    beside = beside_sense(repo)
    if beside:
        out.append(beside)

    out.append("\n--- how a turn works here ---\n" + TURN_SENSE)

    method_file = COMPANION_METHOD if kind == "media" else METHOD
    out.append("\n--- if a rule needs its detail ---\n"
               "The method in full is %s. Open the ONE section you need, not "
               "the whole file." % method_file)
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------
# the recap
# ---------------------------------------------------------------------------
def card_meta(raw):
    """Front matter and body of a card, without pulling in a YAML parser."""
    meta, text = {}, raw
    if raw.startswith("---"):
        end = raw.find("\n---", 3)
        if end != -1:
            for line in raw[3:end].splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip().lower()] = v.strip()
            text = raw[end + 4:].lstrip("\n")
    return meta, text


def read_turns(repo):
    """Every student turn, newest revision last. The file is append-only."""
    out = []
    try:
        with open(repo.path("turns.jsonl"), "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
    except OSError:
        pass
    return out


def recap(repo, full=1, compact=False):
    """The lesson so far, as one string: the newest `LINES` cards as lines,
    the newest `full` in full, earlier turns one line each, the latest turn
    with its paths. `compact` drops the earlier turns."""
    names = repo.card_names()
    st = repo.state()
    out = []

    head = " — ".join(x for x in (st.get("course"), st.get("session"),
                                  st.get("chapter")) if x)
    out.append(head or "no session open")
    if st.get("hw"):
        out.append("homework set: %s" % st["hw"])

    # Newest revision per turn id.
    newest = {}
    for t in read_turns(repo):
        tid = t.get("id")
        if tid and t.get("rev", 1) >= newest.get(tid, {}).get("rev", 0):
            newest[tid] = t
    turns = sorted(newest.values(), key=lambda t: t.get("t") or 0)
    answered = {t.get("answers") for t in turns if t.get("answers")}
    # A question older than the newest one answered was passed over: they
    # moved on, and it is not re-posed unless they reopen it.
    latest = max((str(a)[:4] for a in answered if str(a)[:4].isdigit()),
                 default="")

    if not names:
        out.append("no cards yet — nothing has been taught in this session")
    else:
        out.append("%d card(s), %d student turn(s)\n" % (len(names), len(turns)))
        shown = names if full >= len(names) else names[-LINES:]
        if len(shown) < len(names):
            out.append("  (%d earlier card(s) not listed — TUTOR.md is what "
                       "carries the subject, `board recap --all` lists them)"
                       % (len(names) - len(shown)))
        for n in shown:
            with open(os.path.join(repo.cards, n), "r", encoding="utf-8") as fh:
                meta, _ = card_meta(fh.read())
            mark = ""
            kind = (meta.get("kind") or "lesson").lower()
            if kind == "question":
                mark = ("  <- answered" if n[:4] in answered or n in answered
                        else "  <- passed over" if n[:4] < latest
                        else "  <- OPEN, not answered yet")
            out.append("  %s %-9s %s%s" % (n[:4], kind, meta.get("title", ""), mark))

    for n in names[len(names) - full:] if full else []:
        with open(os.path.join(repo.cards, n), "r", encoding="utf-8") as fh:
            raw = fh.read()
        # Read through the board's own gate, so leaked deliberation is not
        # the lesson.
        _meta, body = card_meta(raw)
        clean = reasoning.card_body(body)
        if clean != body:
            raw = raw[:len(raw) - len(body)] + clean
        out.append("\n--- %s, in full ---\n%s" % (n, raw.strip()))

    if len(turns) > 1 and not compact:
        out.append("\ntheir turns so far:")
        for t in turns[:-1]:
            what = (t.get("text") or "").strip().replace("\n", " ")
            if t.get("signal"):
                what = "[%s] %s" % (t["signal"], what)
            what = what[:96]
            if t.get("png"):
                # The page's whole path, so a turn can open what they wrote.
                what = (what + " " if what else "") + "handwriting " + \
                    os.path.join(repo.session, str(t["png"]).lstrip("/"))
            out.append("  %-19s %-6s %s" % (
                t.get("iso") or "?",
                ("-> " + t["answers"]) if t.get("answers") else "", what))
    elif len(turns) > 1:
        out.append("\n(%d earlier turn(s) of theirs not listed; `board recap` "
                   "lists them)" % (len(turns) - 1))

    if turns:
        t = turns[-1]
        out.append("\n--- their most recent turn (%s) ---" % (t.get("iso") or "?"))
        if t.get("answers"):
            out.append("answers card %s" % t["answers"])
        if t.get("signal"):
            out.append("signal: %s" % t["signal"])
        text = (t.get("text") or "").strip()
        if text:
            out.append(text if not compact or len(text) <= 400
                       else text[:400] + " […]")
        if t.get("png"):
            out.append("handwriting: %s" % os.path.join(
                repo.session, str(t["png"]).lstrip("/")))
        for f in t.get("files", []) or []:
            out.append("file: %s" % os.path.join(repo.uploads, f))

    unread = inbox.unread(repo)
    if unread:
        out.append("\n%d unread message(s) in the inbox — `board inbox` has them"
                   % len(unread))
    return "\n".join(out) + "\n"


def guarded_recap(repo, limit=RECAP_LIMIT):
    """The recap a turn is handed: whole, or compact past `limit` characters."""
    text = recap(repo)
    if len(text) <= limit:
        return text
    return recap(repo, compact=True)


# ---------------------------------------------------------------------------
# what a turn is handed
# ---------------------------------------------------------------------------
def turn_brief(repo, signal=""):
    """The brief a turn woken for `signal` reads, from what the runner knows."""
    from . import sense            # reaches into the course package; see briefing
    return briefing(repo, sense)


def turn_context(repo, signal="", brief=True):
    """The brief and the recap, as one block above the prompt. `brief=False`
    gives the recap alone. A part that fails says so and names the command
    that prints it."""
    parts = []
    if brief:
        try:
            text = turn_brief(repo, signal)
        except Exception as exc:                             # noqa: BLE001
            text = ("(the brief could not be rendered here: %s. Run `board "
                    "brief` for it.)\n" % exc)
        parts.append("=== THE BRIEF: the method, RULES.md, TUTOR.md ===\n" + text)
    try:
        text = guarded_recap(repo)
    except Exception as exc:                                 # noqa: BLE001
        text = ("(the recap could not be rendered here: %s. Run `board "
                "recap` for it.)\n" % exc)
    parts.append("=== THE RECAP: the lesson so far ===\n" + text)
    parts.append("=== END OF %s ===" % ("THE BRIEF AND THE RECAP" if brief
                                        else "THE RECAP"))
    return "\n".join(parts)
