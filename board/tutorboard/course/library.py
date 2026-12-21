"""library.py -- one inventory of a subject's documents.

Two views, each a filter of one walk (`_files`): `documents` (every stem
the subject wrote, as artifacts, then legacy documents, then materials) and
`drawer` (the PDFs the reader opens by id). A document is a stem in a directory
in however many formats it has; title, kind and staleness are read from the
files, never declared.

A project has no write-up: nothing under `projects/*/docs` is ever listed.

The constraint: an id, never a path. What arrives from a browser is matched
against what discovery found.
"""

import os
import re
import subprocess
import time

from . import paper
from .. import artifacts, paths, subjects

# A stem with neither a source nor a PDF is not a document.
SOURCE = (".tex", ".md")
BUILT = (".pdf", ".docx")
FORMATS = SOURCE + BUILT

# Where a document this board makes goes, one directory per document.
WRITEUPS = "writeups"

# Never entered.
IGNORE = {"live", "node_modules", "__pycache__", "build", "dist", "target",
          "venv", ".venv", "env", "site-packages", "vendor", "results",
          "data", "test_data", "archive"}

# Reference libraries of other people's papers.
NOT_OURS = ("references", "reference", "library", "papers", "reading",
            "literature", "formats")

# A project has no write-up, and the library never lists its `docs/`.
PROJECT_DOCS = re.compile(r"(?:^|/)projects/[^/]+/docs(?:/|$)")

# Bounded, because the walk is the one thing here that costs more than a stat.
MAX_DEPTH = 4

# A subject with more than this has something other than documents in it.
MAX_DOCS = 120

# A sourceless PDF smaller than this is a figure, not a document.
MIN_PDF_BYTES = 20000

# Repository furniture, matched on the stem.
FURNITURE = {"readme", "handoff", "license", "licence", "notice", "changelog",
             "contributing", "todo", "ai_instructions", "teaching", "claude",
             "agents", "direction", "index", "rules", "tutor"}

# A write-up's formal turn-in copy (`<stem>-formal`, `homework.FORMAL_SUFFIX`)
# is generated from the accessible source and listed with it, never on its own.
FORMAL_STEM = re.compile(r"\A.+%s\Z" % re.escape("-formal"))

# The turn-in PDF that sits beside a document's reading PDF. It is the SAME
# document's alternate, not a row of its own: `<stem>.pdf` and
# `<stem>-formal.pdf` are one write-up in two formats.
TURNIN_SUFFIX = "-formal.pdf"

# `writing.ANN_DOC` allows forty characters for `doc/<ident>/p<n>`.
IDENT_MAX = 40

# A piece of a manuscript (`<dir>/parts/<stem>/`) names the `whole` it was cut
# from, because an edit to a piece is lost on the next cut.
PIECES = ("parts", "sections")

# Every view is rebuilt on demand and the hub asks often.
CACHE_SECONDS = 30


def _mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0


def _size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


# ---------------------------------------------------------------------------
# what the source says about itself
# ---------------------------------------------------------------------------
# A `.tex` title can sit far into the preamble, so read all of it.
_TEX_TITLE = re.compile(r"\\title\s*(?:\[[^\]]*\])?\{(.+?)\}", re.S)
_MD_TITLE = re.compile(r"^#[ \t]+(.+?)\s*$", re.M)
_TEX_NOISE = re.compile(r"\\[a-zA-Z]+\s*|[{}~$\\]")


def _said(path, limit=200000):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read(limit)
    except OSError:
        return ""


def _plain(text):
    """A title out of a source file, as a person would read it aloud."""
    return re.sub(r"\s+", " ", _TEX_NOISE.sub(" ", text or "")).strip()


def _from_source(src, stem):
    """`(title, kind)` out of the source; a document naming no title is
    called after its file. A `.tex` is an article, a `.md` Markdown."""
    fallback = _pretty(stem)
    if not src:
        return fallback, "document"
    text = _said(src)
    if src.lower().endswith(".tex"):
        kind = "article"
        found = _TEX_TITLE.search(text)
        title = _plain(found.group(1)) if found else ""
    else:
        kind = "markdown"
        found = _MD_TITLE.search(text)
        title = _plain(found.group(1)) if found else ""
    return (title or fallback), kind


# Page counts come from `pdfinfo`, because a compressed page tree hides
# `/Type /Page` from a byte count. Memoised on mtime.
_PAGES = {}


def _pages(path):
    if not path:
        return 0
    key = (os.path.realpath(path), _mtime(path))
    if key in _PAGES:
        return _PAGES[key]
    n = 0
    env = paper.raster_env()
    try:
        p = subprocess.run(["pdfinfo", path], env=env,
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=20)
        found = re.search(r"^Pages:\s+(\d+)", p.stdout.decode("utf-8", "replace"),
                          re.M)
        n = int(found.group(1)) if found else 0
    except (OSError, ValueError, subprocess.SubprocessError):
        n = 0
    if len(_PAGES) > 400:
        _PAGES.clear()
    _PAGES[key] = n
    return n


# ---------------------------------------------------------------------------
# the walk
# ---------------------------------------------------------------------------
def _pretty(path, fallback="document"):
    """What to call a file in a list: its name, unpunctuated."""
    stem = os.path.splitext(os.path.basename(path))[0]
    return re.sub(r"[_-]+", " ", stem).strip() or fallback


def _depth(rel):
    return 0 if rel in (".", "") else rel.count(os.sep) + 1


def _project_doc(path):
    """Is `path` under a project's `docs/` (`projects/<name>/docs`)? Never
    listed: projects carry no write-up."""
    return bool(PROJECT_DOCS.search(str(path).replace(os.sep, "/")))


def _files(root, skip=()):
    """`(rel, name, path)` for every file the subject may offer, in walk order.

    Hidden names, `IGNORE`, `NOT_OURS` and anything below
    `MAX_DEPTH` are never entered; nor are `skip` directories (artifacts at
    `docs/<slug>/`, listed from their doc.json), nor anything under a project's
    `docs/`.
    """
    real = os.path.realpath(root)
    for here, dirs, files in os.walk(root):
        rel = os.path.relpath(here, root)
        if _depth(rel) >= MAX_DEPTH:
            dirs[:] = []
        dirs[:] = sorted(d for d in dirs if not d.startswith(".")
                         and d not in IGNORE
                         and d.lower() not in NOT_OURS
                         and not _project_doc(os.path.join(real, rel, d))
                         and (d if rel == "." else os.path.join(rel, d))
                         .replace(os.sep, "/") not in skip)
        for name in sorted(files):
            if name.startswith("."):
                continue
            if _project_doc(os.path.join(real, rel, name)):
                continue
            yield rel, name, os.path.join(here, name)


# A marked copy (`<stem>-marked[-N].pdf`, burn.py) belongs to its PDF and is
# never a document of its own.
MARKED = "-marked"
_MARKED_STEM = re.compile(r"\A(.+)-marked(?:-\d+)?\Z")


def marked_copy(path):
    """Is the file at `path` a marked copy of a PDF beside it?"""
    stem, ext = os.path.splitext(os.path.basename(path))
    m = _MARKED_STEM.match(stem)
    return bool(m) and ext.lower() == ".pdf" and os.path.isfile(
        os.path.join(os.path.dirname(path), m.group(1) + ".pdf"))


def _walk(root, skip=()):
    """Every stem in this subject that has a document's formats beside it, as
    `((rel, stem), {ext: path})`, in walk order."""
    found, order = {}, []
    for rel, name, path in _files(root, skip):
        if name.startswith("_"):
            continue
        stem, ext = os.path.splitext(name)
        if not stem or ext.lower() not in FORMATS:
            continue
        if stem.lower() in FURNITURE or marked_copy(path) or FORMAL_STEM.match(stem):
            continue
        key = (rel, stem)
        if key not in found:
            found[key] = {}
            order.append(key)
        found[key][ext.lower()] = path
    return [(k, found[k]) for k in order]


def _ident(rel, stem, taken):
    """A short, stable, URL-safe name for one document, derived from where it
    is so a restarted board hands out the same ids."""
    base = stem if rel in (".", "") else rel.replace(os.sep, "-") + "-" + stem
    slug = re.sub(r"[^a-z0-9]+", "-", base.lower()).strip("-")[:IDENT_MAX] or "document"
    out, n = slug, 1
    while out in taken:
        n += 1
        out = "%s-%d" % (slug[:IDENT_MAX - 4], n)
    return out


def _offered(formats, material=False):
    """The source and the PDF of one stem, or None if it is not a document.
    The one definition `_listing` reads. A material is any PDF under
    `materials/`, whatever its size."""
    src = formats.get(".tex") or formats.get(".md") or ""
    pdf = formats.get(".pdf") or ""
    if material:
        return ("", pdf) if pdf else None
    if not src and not pdf:
        return None
    # A PDF nobody here wrote the source of, and small enough to be a figure.
    if not src and _size(pdf) < MIN_PDF_BYTES:
        return None
    return src, pdf


def _record(root, rel, stem, formats, ident, group="legacy", art=None):
    """One document as the library draws it. `art` is its artifact, when it
    has a doc.json; then the title, type and status come from there."""
    if art:
        src = art["path"]
        pdf = formats.get(".pdf") or ""
        title = art["title"]
        kind = art["type"] or "document"
    else:
        src, pdf = _offered(formats, group == "material")
        title, kind = _from_source(src, stem)
    where = "" if rel in (".", "") else rel.replace(os.sep, "/")
    built = _mtime(pdf)
    # THE TURN-IN COPY IS AN ALTERNATE OF THIS DOCUMENT, not a document of its
    # own (`_walk` skips its stem). Found from the reading PDF beside it.
    turnin = ""
    if pdf:
        beside = os.path.splitext(pdf)[0] + TURNIN_SUFFIX
        if os.path.isfile(beside):
            turnin = beside
    rec = {
        "id": ident,
        "group": group,
        "dir": where,
        "stem": stem,
        "title": title,
        "kind": kind,
        "formats": sorted(e.lstrip(".") for e in formats),
        "rel": os.path.relpath(pdf or src, root).replace(os.sep, "/"),
        # The source, not `rel` (which is the PDF on the glass).
        "source": (os.path.relpath(src, root).replace(os.sep, "/") if src else ""),
        "at": built or max([_mtime(p) for p in formats.values()] or [0]),
        "built": built,
        "size": _size(pdf or src),
        "pages": _pages(pdf),
        # Source newer than PDF.
        "stale": bool(src and pdf and _mtime(src) > built),
        "pdf": bool(pdf),
        # The formal copy beside the reading one, in the same row.
        "turnin": (os.path.relpath(turnin, root).replace(os.sep, "/")
                   if turnin else ""),
        "turnin_pdf": bool(turnin),
        "turnin_title": ("%s (turn-in)" % title) if turnin else "",
        "turnin_name": (os.path.basename(turnin) if turnin else ""),
        # A `docs/<slug>/` artifact owns its directory.
        "own": bool(art and art["own"]),
    }
    if art:
        rec.update({"artifact": art["rel"], "type": art["type"],
                    "status": artifacts.status(art["dir"]),
                    "asked_at": art["asked_at"], "sessions": art["sessions"]})
    rec["piece"] = group == "legacy" and _piece_of(where) is not None
    return rec


def _piece_of(where):
    """`(dir, stem)` of the whole a piece in `where` was cut from, or None:
    `paper1/parts/manuscript` is a piece of `paper1/manuscript`."""
    bits = where.split("/") if where else []
    for i in range(len(bits) - 1):
        if bits[i].lower() in PIECES:
            return "/".join(bits[:i]), bits[i + 1]
    return None


# One `pdfinfo` per document, paid once.
_cache = {}


def documents(root):
    """Every document this workspace has written, grouped, in file order."""
    key = os.path.realpath(root)
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    got = _documents(key)
    _cache[key] = (time.time(), got)
    return got


def _listing(root):
    """Every document, in library order, as `(group, id, rel, stem, formats,
    art)`. Stats, listings and doc.json reads only.

    Ids are handed out in walk order before reordering, so a legacy document
    and an artifact placed in place keep their ids (ink is keyed on them). A
    `docs/<slug>/` artifact is not walked; its id is its slug.
    """
    arts = [a for a in artifacts.list(root) if not _project_doc(a["dir"])]
    own = [a for a in arts if a["own"]]
    placed = {}
    for a in arts:
        if not a["own"] and a["path"]:
            src_rel = os.path.relpath(os.path.dirname(a["path"]), root)
            placed[(src_rel, os.path.splitext(os.path.basename(a["path"]))[0])] = a
    taken, walked = set(), []
    for (rel, stem), formats in _walk(root, skip=set(a["rel"] for a in own)):
        material = rel.replace(os.sep, "/").split("/")[0] == "materials"
        if not _offered(formats, material):
            continue
        ident = _ident(rel, stem, taken)
        taken.add(ident)
        art = placed.get((rel, stem))
        group = "material" if material else ("artifact" if art else "legacy")
        walked.append((group, ident, rel, stem, formats, art))
        if len(walked) >= MAX_DOCS:
            break
    out = []
    for a in own:
        ident, n = a["id"], 1
        while ident in taken:
            n += 1
            tail = "-%d" % n
            ident = a["id"][:IDENT_MAX - len(tail)] + tail
        taken.add(ident)
        stem = os.path.splitext(os.path.basename(a["path"]))[0]
        formats = {}
        for ext in FORMATS:
            p = os.path.join(a["dir"], stem + ext)
            if os.path.isfile(p):
                formats[ext] = p
        out.append(("artifact", ident, a["rel"], stem, formats, a))
    for group in ("artifact", "legacy", "material"):
        out += [w for w in walked if w[0] == group]
    return out


def _documents(root):
    out = []
    for group, ident, rel, stem, formats, art in _listing(root):
        out.append(_record(root, rel, stem, formats, ident, group, art))
    # Wholes before pieces inside the legacy group, each in file order.
    wholes = [d for d in out if not d["piece"]]
    for d in out:
        if d["piece"]:
            base, stem = _piece_of(d["dir"])
            d["whole"] = next((w["id"] for w in wholes
                               if w["dir"] == base and w["stem"] == stem), "")
    first = [d for d in out if d["group"] == "artifact"]
    legacy = [d for d in out if d["group"] == "legacy"]
    return (first + [d for d in legacy if not d["piece"]]
            + [d for d in legacy if d["piece"]]
            + [d for d in out if d["group"] == "material"])


def forget():
    """Drop every cache: documents, page counts and the drawer.
    For a test, and for a job that has just written a file."""
    _cache.clear()
    _PAGES.clear()
    _shown.clear()


def find(root, ident_wanted):
    """The document with this id, or None. Matched against discovery."""
    wanted = str(ident_wanted or "").strip().lower()
    if not wanted:
        return None
    for doc in documents(root):
        if doc["id"] == wanted:
            return doc
    return None


def path_of(root, doc, ext=".pdf"):
    """Where one format of one document is, or "". Built from the found
    document, so nothing from a browser touches the filesystem."""
    if not doc:
        return ""
    here = os.path.join(root, *([] if not doc["dir"] else doc["dir"].split("/")))
    target = os.path.join(here, doc["stem"] + ext)
    return target if os.path.isfile(target) else ""


def pages(repo, ident_wanted, width=paper.PAGE_WIDTH):
    """Every page of one document, drawn and cached by `course/paper.py`."""
    doc = find(repo.root, ident_wanted)
    if not doc:
        return {"ok": False, "why": "none",
                "detail": "This workspace has no document by that name."}
    target = path_of(repo.root, doc, ".pdf")
    if not target:
        return {"ok": False, "why": "unbuilt",
                "detail": ("%s has no PDF beside it yet, so there are no pages "
                           "to draw." % doc["title"])}
    out = paper.pages_of(repo, target, doc["stem"] + ".pdf", "library", width)
    if out.get("ok"):
        out["ink"] = ink(repo, doc)
        # The build on the glass, so a save records what marks were drawn on.
        out["build"] = {"digest": out.get("digest") or "",
                        "at": _mtime(target), "pages": out.get("n") or 0}
        out["rebuilt"] = drawn_on(repo, doc, out["build"]["digest"],
                                  out["ink"])["rebuilt"]
    return out


def turnin(root, ident_wanted):
    """`(path, name)` of a document's formal turn-in PDF, or `(None, None)`.

    Recomputed from the discovered document's own reading PDF: the turn-in copy
    is the sibling `<stem>-formal.pdf` (`homework.FORMAL_SUFFIX`). A browser
    names a document by id; the id is matched against discovery, and nothing it
    sends is ever joined onto a path.
    """
    doc = find(root, ident_wanted)
    if not doc:
        return None, None
    # `rel` is the reading PDF when the document has one; fall back to the
    # stem only for a document discovered without a PDF.
    rel = str(doc.get("rel") or "")
    if rel.lower().endswith(".pdf"):
        pdf = os.path.join(root, *rel.split("/"))
    else:
        pdf = path_of(root, doc, ".pdf")
    if not pdf:
        return None, None
    target = os.path.splitext(pdf)[0] + TURNIN_SUFFIX
    real_root = os.path.realpath(root)
    real = os.path.realpath(target)
    if real != real_root and not real.startswith(real_root + os.sep):
        return None, None
    if not os.path.isfile(real):
        return None, None
    return real, os.path.basename(real)


def turnin_pages(repo, ident_wanted, width=paper.PAGE_WIDTH):
    """Every page of one document's formal turn-in copy, drawn and cached by
    `course/paper.py`, or a sentence saying there is none."""
    target, name = turnin(repo.root, ident_wanted)
    if not target:
        return {"ok": False, "why": "none",
                "detail": "This document has no turn-in copy beside its PDF."}
    return paper.pages_of(repo, target, name, "turn-in", width)


def when_built(at):
    """`28 Sep 21:40`: a build, named the way the reader says it."""
    if not at:
        return "an earlier"
    return time.strftime("%d %b %H:%M", time.localtime(at)).lstrip("0")


def drawn_on(repo, doc, current, ink_now=None):
    """Which build this document's marks were drawn on, against `current`.

    `current` is `paper._digest` of the PDF on disk now. Returns
    `{"digest", "rebuilt", "refuse"}`:

        digest    the build a marked copy is burned from -- `current`, or the
                  one older build every stamped mark was drawn on
        rebuilt   None when nothing was drawn on another build; otherwise
                  `{at, when, pages, copy, detail}` for the reader's flag
        refuse    "" or the sentence saying why no copy can be made

    A page with no stamp goes with whichever build is burned. An older build
    is burned only from its own cached rendering, because marks drawn on one
    build must not land on another's pages. Marks on two builds are refused.
    Every older build ink points at is touched in the page cache, so its
    rendering outlives `paper._prune` while that ink is on the document.
    """
    from ..lesson import notes as lesson_notes        # local: avoids a cycle
    from ..server.routes import writing               # local: avoids a cycle

    ink_now = ink(repo, doc) if ink_now is None else ink_now
    builds = lesson_notes.load_notes_builds(repo)
    older, on_current = {}, False
    for key in ink_now:
        b = builds.get(key)
        if not b:
            continue
        if b.get("digest") == current:
            on_current = True
            continue
        got = older.setdefault(b["digest"], {"at": b.get("at") or 0,
                                             "was": b.get("pages") or 0,
                                             "pages": []})
        page = writing.ann_doc_page(key)
        if page and page[1] not in got["pages"]:
            got["pages"].append(page[1])
    for d in older:
        paper._touch(d)
    if not older:
        return {"digest": current, "rebuilt": None, "refuse": ""}
    digest = min(older, key=lambda d: older[d]["at"])
    first = older[digest]
    refuse = ""
    if len(older) > 1:
        refuse = ("These marks were drawn on %d different builds, so no one "
                  "rendering of the document is under all of them and a marked "
                  "copy cannot be made." % len(older))
    elif on_current:
        refuse = ("Some of these marks were drawn on the %s build and some on "
                  "this one, so no one rendering is under all of them and a "
                  "marked copy cannot be made." % when_built(first["at"]))
    elif not paper.cached(digest):
        refuse = ("The %s build these marks were drawn on is no longer in the "
                  "page cache, so a marked copy of it cannot be made."
                  % when_built(first["at"]))
    pages_on = sorted(p for o in older.values() for p in o["pages"])
    return {"digest": digest if not refuse else "", "refuse": refuse,
            "rebuilt": {"at": first["at"], "when": when_built(first["at"]),
                        "was": first["was"], "pages": pages_on,
                        "copy": not refuse, "detail": refuse}}


def ink(repo, doc):
    """The strokes already on this document's pages, `{key: strokes}`.

    Sent with the pages, because this page holds no live payload. Coordinates
    are fractions of the page box, read only by `annotate.js`. Read under both
    names the document has (`mark_idents`).
    """
    from ..lesson import notes as lesson_notes        # local: avoids a cycle
    from ..server.routes import writing               # local: avoids a cycle

    wanted = set(mark_idents(repo.root, doc))
    out = {}
    for key, strokes in lesson_notes.load_notes(repo).items():
        found = writing.ann_doc_page(key)
        if found and strokes and found[0] in wanted:
            out[key] = strokes
    return out


# ---------------------------------------------------------------------------
# MARKS ON DOCUMENT PAGES
# ---------------------------------------------------------------------------
# Strokes saved against `doc/<ident>/p<n>` are the document's own ink. A
# document has two idents (the drawer's filename slug and the library's), and
# both are read here.

def marked_pages(repo, strokes_of=None):
    """Every page of every document with ink on it, `{ident: {page: n}}`, `n`
    counting strokes. One pass over the drawer for the whole library, because
    per document it is thousands of reads. No page count is consulted: a
    missing `pdfinfo` must not lose ink. `strokes_of` is `load_notes`, for a
    caller that has read the drawer.
    """
    from ..lesson import notes as lesson_notes        # local: avoids a cycle
    from ..server.routes import writing               # local: avoids a cycle

    if strokes_of is None:
        strokes_of = lesson_notes.load_notes(repo)
    out = {}
    for key, strokes in strokes_of.items():
        found = writing.ann_doc_page(key)
        n = len(strokes or []) if found else 0
        if not n:
            continue
        out.setdefault(found[0], {})[found[1]] = n
    return out


def mark_idents(root, doc):
    """Every annotation ident this one document could have been marked under."""
    out = [doc["id"]]
    target = path_of(root, doc, ".pdf")
    if target:
        drawer = drawer_ident(root, target)
        if drawer and drawer not in out:
            out.append(drawer)
    return out


def _current_writeup(repo, subject):
    """The compiled write-up the newest session on `subject` is working on:
    `{path, rel, title, set, iso}` or None.

    A session pins its set in session.json `writeup`; its last compile records
    the PDF in `hw.json`. Both are files, so both are checked: the subject is
    one of ours (`sessions.subject_dir`), and every path resolves inside it
    (`paper.resolve`, whose `pdf_in` is the containment test, and
    `paths.within` for a PDF beside the pinned source). A miss is ordinary.
    """
    from .. import sessions                           # local: avoids a cycle

    if not subject:
        return None
    base = getattr(repo, "atlas", None) or subjects.root()
    subject = subjects.canonical(subject, base)
    found = sessions.subject_dir(subject, base)
    if not found:
        return None
    root = os.path.realpath(found["root"])
    if _project_doc(os.path.join(root, "docs")):
        return None
    for rec in sessions.all(base):
        sid = rec.get("id")
        if subjects.canonical(rec.get("subject"), base) != subject or not sid:
            continue
        try:
            home = sessions.repo(sid, base)
        except (LookupError, OSError):
            continue
        built = paper.record(home, "homework") or {}
        target, _filename = paper.resolve(home, "homework")
        if not target:
            # Not compiled through hw.json: the set's own PDF beside its pin,
            # when the pin is inside this subject.
            rel = subjects.canonical_path(str(rec.get("writeup") or ""), base)
            if not rel.endswith(".tex") or not rel.startswith(subject + "/"):
                continue
            parts = rel.replace("\\", "/").split("/")
            if any(p in ("", ".", "..") for p in parts):
                continue
            tex = os.path.realpath(os.path.join(base, rel))
            beside = os.path.splitext(tex)[0] + ".pdf"
            if not paths.within(tex, root) or not paths.within(beside, root) \
                    or not os.path.isfile(beside):
                continue
            target = beside
        target = os.path.realpath(target)
        if not paths.within(target, root):
            continue
        at = _mtime(target)
        return {
            "path": target,
            "rel": os.path.relpath(target, root).replace(os.sep, "/"),
            "title": _pretty(os.path.splitext(os.path.basename(target))[0]),
            "set": str(built.get("set") or ""),
            "iso": time.strftime("%Y-%m-%d", time.localtime(at)) if at else "",
        }
    return None


def status(repo):
    """What the library page draws, and nothing more."""
    root = repo.root
    base = getattr(repo, "atlas", None) or subjects.root()
    try:
        found = list(documents(root))
    except Exception:                                        # noqa: BLE001
        found = []
    found_subject = subjects.find(root, base) if root else None
    subject = (found_subject or {}).get("id") or ""
    try:
        current = _current_writeup(repo, subject)
    except Exception:                                        # noqa: BLE001
        current = None
    current_id = ""
    if current:
        for doc in found:
            try:
                same = os.path.realpath(
                    os.path.join(root, *doc["rel"].split("/"))) == current["path"]
            except (KeyError, OSError, ValueError):
                same = False
            if same:
                current_id = doc["id"]
                break
    try:
        index = marked_pages(repo)
    except Exception:                                        # noqa: BLE001
        index = {}
    for doc in found:
        doc["current"] = bool(current_id) and doc["id"] == current_id
        doc["iso"] = (time.strftime("%Y-%m-%d", time.localtime(doc["at"]))
                      if doc["at"] else "")
        # How much ink is on it, so the row can say it has been marked up.
        pages = strokes = 0
        try:
            for ident in mark_idents(root, doc):
                for _page, n in (index.get(ident) or {}).items():
                    pages += 1
                    strokes += n
        except Exception:                                    # noqa: BLE001
            pages = strokes = 0
        doc["marks"] = {"pages": pages, "strokes": strokes}
    # The current write-up sorts first, so the page's own card is the top row.
    if current_id:
        found = ([d for d in found if d["id"] == current_id]
                 + [d for d in found if d["id"] != current_id])
    current_doc = next((d for d in found if d["id"] == current_id), None)
    out_current = None
    if current:
        out_current = {
            "id": current_id,
            "title": (current_doc or {}).get("title") or current["title"],
            "set": current.get("set") or "",
            "rel": current.get("rel") or "",
            "iso": (current_doc or {}).get("iso") or current.get("iso") or "",
            "pdf": True,
        }
    return {"workspace": subjects.identify(root, base), "documents": found,
            "subject": subject, "current": out_current,
            "writeups": WRITEUPS}


# ---------------------------------------------------------------------------
# THE DRAWER -- PDFs the reader opens by id
# ---------------------------------------------------------------------------
# A filter of the walk with the reading limits, plus what the README points at.
# Ids are the filename slug; board ink is keyed on them (`mark_idents`).

# How deep below the subject a drawer PDF may sit.
DRAWER_DEPTH = 3

# A drawer is not a file manager.
DRAWER_MAX = 24

# A `.pdf` path the subject's README names.
POINTER = re.compile(r"[~\w./-]+\.pdf\b")

_shown = {}


def _big(path):
    return _size(path) >= MIN_PDF_BYTES


def _ours(path):
    """Not a reference library, asked of the whole path, because the README
    reaches files the walk never pruned to."""
    norm = os.path.normpath(path)
    return not any(p.lower() in NOT_OURS for p in norm.split(os.sep))


def _drawer_walked(root):
    """The walk's PDFs the reader may open: shallow enough, big enough, ours."""
    return [path for rel, name, path in _files(root)
            if _depth(rel) <= DRAWER_DEPTH and name.lower().endswith(".pdf")
            and _big(path) and _ours(path) and not marked_copy(path)]


def _pointed_at(root):
    """Every PDF the subject's README names and can reach, in README order.

    Bounded to the subject, its parent, the Atlas root and
    `paths.outside_tree()`, because a path from a file is untrusted. A bare
    filename is looked for beside the decks already found.
    """
    try:
        with open(os.path.join(root, "README.md"), "r", encoding="utf-8") as fh:
            text = fh.read(200000)
    except OSError:
        return []
    root = os.path.realpath(root)
    parent = os.path.dirname(root)
    base = subjects.root()

    def keep(target):
        if not os.path.isfile(target) or not _big(target) or not _ours(target) \
                or _project_doc(target):
            return False
        return paths.within(target, root, base, *paths.outside_tree())

    named = [m.group(0) for m in POINTER.finditer(text)]
    out, seen, where = [], set(), [root, parent, base]

    for rel in named:
        if not os.path.dirname(rel.lstrip("~/")):
            continue                      # a bare name; the second pass has it
        tries = ([os.path.expanduser(rel)] if rel.startswith("~")
                 else [os.path.join(root, rel), os.path.join(parent, rel),
                       os.path.join(base, rel)])
        for candidate in tries:
            target = os.path.realpath(candidate)
            if keep(target) and target not in seen:
                seen.add(target)
                out.append(target)
                if os.path.dirname(target) not in where:
                    where.append(os.path.dirname(target))
                break

    for rel in named:
        if os.path.dirname(rel.lstrip("~/")):
            continue
        for folder in where:
            target = os.path.realpath(os.path.join(folder, rel))
            if keep(target) and target not in seen:
                seen.add(target)
                out.append(target)
                break
    return out


def drawer(root):
    """The PDFs the reader opens by id, README-named first, then walk order,
    as `{id, name, rel, at, size}`. Remembered for `CACHE_SECONDS`."""
    key = os.path.realpath(root)
    hit = _shown.get(key)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    got = _drawer(key)
    _shown[key] = (time.time(), got)
    return got


def _drawer(root):
    seen, out = set(), []
    for path in _pointed_at(root) + _drawer_walked(root):
        key = os.path.realpath(path)
        if key in seen or _project_doc(key):
            continue
        seen.add(key)
        out.append({"id": drawer_ident(root, key), "name": _pretty(key),
                    "rel": _drawer_rel(root, key), "at": _mtime(key),
                    "size": _size(key)})
        if len(out) >= DRAWER_MAX:
            break
    return out


def _drawer_rel(root, path):
    """The PDF's path as a person would write it."""
    root = os.path.realpath(root)
    if path.startswith(root + os.sep):
        return os.path.relpath(path, root)
    home = os.path.realpath(os.path.expanduser("~"))
    if path.startswith(home + os.sep):
        return "~/" + os.path.relpath(path, home)
    return path


def drawer_ident(root, path):
    """The drawer's id for one PDF: the slug of its filename, derived and never
    stored, so a restarted board hands out the same ids."""
    stem = re.sub(r"[^a-z0-9]+", "-", _pretty(path).lower()).strip("-")
    return (stem or "doc")[:40]


def drawer_find(root, ident_wanted):
    """The drawer PDF with this id, as `(path, name)`, or `(None, None)`.
    Matched against `drawer`, and `_ours` asked once more, because this
    turns a browser's name into a file the rasteriser opens."""
    wanted = str(ident_wanted or "").strip().lower()
    if not wanted:
        return None, None
    for doc in drawer(root):
        if doc["id"] == wanted:
            target = os.path.realpath(os.path.expanduser(doc["rel"])
                                      if doc["rel"].startswith("~")
                                      else os.path.join(root, doc["rel"]))
            if not _ours(target):
                return None, None
            return (target, doc["name"]) if os.path.isfile(target) else (None, None)
    return None, None


# ---------------------------------------------------------------------------
# every PDF the board's reader opens as `doc/<id>`
# ---------------------------------------------------------------------------
# An upload's id is `_ident` on `uploads/<name>`, the id `sessions.ink_ident`
# keys its ink on, so `board file` can re-key it (`ident_map`).
UPLOADS = "uploads"


def uploads(repo):
    """The PDFs in the session's `uploads/`, by name: `[{id, name, path,
    size, at}]`. Dot files and a part still arriving are not listed."""
    where = getattr(repo, "uploads", None)
    try:
        names = sorted(os.listdir(where)) if where else []
    except OSError:
        names = []
    taken, out = set(), []
    for name in names:
        path = os.path.join(where, name)
        if name.startswith(".") or not name.lower().endswith(".pdf") \
                or not os.path.isfile(path):
            continue
        ident = _ident(UPLOADS, os.path.splitext(name)[0], taken)
        taken.add(ident)
        out.append({"id": ident, "name": name, "path": path,
                    "size": _size(path), "at": _mtime(path)})
    return out


def upload_find(repo, ident_wanted):
    """The upload with this id, as a path, or ""."""
    wanted = str(ident_wanted or "").strip().lower()
    for up in uploads(repo) if wanted.startswith(UPLOADS + "-") else ():
        if up["id"] == wanted:
            return up["path"]
    return ""


def readable(repo, ident_wanted):
    """`(path, name)` of the PDF the reader opens as `doc/<id>`, or `(None,
    None)`: the session's upload of that id, else the drawer's PDF, else any
    library document with a PDF -- a material among them. Matched against what
    was found, never joined onto a path."""
    wanted = str(ident_wanted or "").strip().lower()
    if not wanted:
        return None, None
    up = upload_find(repo, wanted)
    if up:
        return up, _pretty(up)
    target, name = drawer_find(repo.root, wanted)
    if target:
        return target, name
    # The Atlas root is no subject: its walk would be every subject's.
    if os.path.isfile(os.path.join(repo.root, "board", "bin", "board")):
        return None, None
    doc = find(repo.root, wanted)
    pdf = path_of(repo.root, doc, ".pdf") if doc else ""
    if pdf and _ours(pdf):
        return pdf, _pretty(pdf)
    return None, None


def ident_map(root):
    """`{real path: library id}` for every file of every document the library
    lists, stats only (`_listing`): what `board file` re-keys ink to, and the
    id a material's row opens in the reader."""
    out = {}
    for _group, ident, _rel, _stem, formats, _art in _listing(root):
        for p in formats.values():
            out.setdefault(os.path.realpath(p), ident)
    return out


def drawer_pages(repo, ident_wanted, width=paper.PAGE_WIDTH):
    """Every page of one PDF the reader opens as `doc/<id>` (`readable`),
    drawn and cached by `paper.pages_of`."""
    target, name = readable(repo, ident_wanted)
    if not target:
        return {"ok": False, "why": "none",
                "detail": "This course does not offer a document by that name."}
    return paper.pages_of(repo, target, name + ".pdf", "reading", width)
