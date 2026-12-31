"""Artifacts: a directory holding `doc.json` = {title, source, sessions, asked_at}.

    create(subject, title, session, ext)   a new one at `<subject>/docs/<slug>/`
                                           (`source=` names its file)
    place(dir, source, title)              doc.json written in place, in an existing tree
    list(root), get(root, id)              every artifact of a subject; one by id
    kept(artifact)                         the paths an End commits for it
    status(dir)                            writing | done | failed, from mtimes
    delete(root, dir, ...)                 to the trash, its ink with it, one commit

`source` is relative to the artifact's directory; `sessions` lists the
sessions that asked; `asked_at` is local time, or null for a document
nobody asked for. Type comes from the source: a `.tex` is an article (a
course write-up), a `.md` is Markdown (a canvas note or a project's
documentation).

The constraint: ids are stable. `docs/<slug>/` has id `<slug>`; one placed
in place keeps the id the library's walk gives its source, so ink keyed
`doc/<id>/p<n>` still finds it.
"""

import builtins
import json
import os
import re
import shutil
import time

from . import gitops, paths, subjects

DOCS = "docs"
DOC_JSON = "doc.json"
WHEN = "%Y-%m-%d %H:%M:%S"
STAMP = "%Y%m%d-%H%M%S"
EXTS = (".tex", ".md")

# `writing.ANN_DOC` allows 40 characters in an id.
SLUG_MAX = 40
SLUG_RE = re.compile(r"\A[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?\Z")

# How long an asking session's turn must have been over, with nothing moving,
# before an artifact with no output is "failed".
QUIET = 120

# What built output sits beside a source, by the source's extension. Markdown
# is documentation, never built.
OUTPUTS = {".tex": (".pdf",)}

# A write-up builds two PDFs from one source: the accessible reading copy
# beside it, and the formal turn-in copy beside its own `-formal.tex`. The
# second is built output of that generated source, so End commits it and
# `status` sees it; the formal source is never walked as a document of the
# subject (its stem would collide with the accessible one).
FORMAL = "-formal"
FORMAL_EXTS = (".tex", ".pdf")

# Never entered by the in-place walk (besides dot dirs and
# `library.IGNORE`): uploads, the sessions store, and new artifacts.
SKIP = ("materials", "sessions", DOCS)
MAX_DEPTH = 4


def _mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0


def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return None
    return got if isinstance(got, dict) else None


def _write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


def _when(said):
    """`asked_at` as epoch seconds, or 0."""
    if isinstance(said, (int, float)):
        return float(said)
    try:
        return time.mktime(time.strptime(str(said or ""), WHEN))
    except (ValueError, OverflowError):
        return 0


def slugify(title):
    """A directory name and an id out of a title: lower case, dashes, 40 at most."""
    slug = re.sub(r"[^a-z0-9]+", "-", str(title or "").lower()).strip("-")
    return slug[:SLUG_MAX].strip("-") or "document"


def _session_id(session):
    """A session id out of an id or a session directory, or None."""
    if not session:
        return None
    said = str(session).rstrip("/")
    return os.path.basename(said) if os.sep in said else said


def subject_root(subject, base=None):
    """The directory of `subject`: a subject id, slug or path. ValueError when
    it is none of those, or is the Atlas root."""
    if subject and os.path.isdir(str(subject)):
        root = os.path.realpath(str(subject))
    else:
        found = None
        tree = base
        if base:
            try:
                from . import sessionbranch              # local: a cycle
                tree = sessionbranch.chain_root(None, str(base))
            except (ImportError, OSError, ValueError):
                tree = base
        if tree and tree != base:
            found = subjects.find(subject, tree)
        if not found:
            found = subjects.find(subject, base)
        if not found:
            raise ValueError("no subject %r" % (subject,))
        root = os.path.realpath(found["root"])
    if os.path.isfile(os.path.join(root, "board", "bin", "board")):
        raise ValueError("the Atlas root is not a subject; bind one first")
    return root


def type_of(source):
    """`article` for a `.tex`, `markdown` for a `.md`, and nothing else."""
    ext = os.path.splitext(str(source or ""))[1].lower()
    if ext == ".md":
        return "markdown"
    if ext == ".tex":
        return "article"
    return ""


def read(d):
    """doc.json of the artifact at directory `d`, or None."""
    return _read_json(os.path.join(d, DOC_JSON))


def create(subject, title, session=None, ext=".md", base=None, now=None,
           source=None):
    """Make `<subject>/docs/<slug>/doc.json` and return the artifact.

    The source is `<slug><ext>`, or `source` (a file name, such as a session
    write-up's `writeup.tex`), and does not exist yet: whoever asked for it
    writes it. A slug already taken takes `-2`, `-3`, ...; `os.mkdir` claims
    it, so two callers never share one.
    """
    if source is not None:
        source = str(source)
        if os.path.basename(source) != source or source.startswith("."):
            raise ValueError("an artifact's source is a file name, not %r" % source)
        ext = os.path.splitext(source)[1]
    ext = "." + str(ext or "").lstrip(".").lower()
    if ext not in EXTS:
        raise ValueError("an artifact's source is .tex or .md, not %s" % ext)
    root = subject_root(subject, base)
    top = os.path.join(root, DOCS)
    os.makedirs(top, exist_ok=True)
    stem = slugify(title)
    slug, n = stem, 1
    while True:
        try:
            os.mkdir(os.path.join(top, slug))
            break
        except FileExistsError:
            n += 1
            tail = "-%d" % n
            slug = stem[:SLUG_MAX - len(tail)].rstrip("-") + tail
    now = time.time() if now is None else now
    sid = _session_id(session)
    rec = {"title": str(title or "").strip() or slug, "source": source or slug + ext,
           "sessions": [sid] if sid else [],
           "asked_at": time.strftime(WHEN, time.localtime(now))}
    where = os.path.join(top, slug)
    _write_json(os.path.join(where, DOC_JSON), rec)
    return _entry(root, where, rec, slug)


def place(d, source, title, session=None):
    """Write doc.json in place in an existing tree, so the document keeps its
    directory and its id. `source` is a path inside `d`, absolute or relative
    to it. An existing doc.json keeps its sessions and asked_at."""
    d = os.path.realpath(d)
    full = source if os.path.isabs(str(source)) else os.path.join(d, str(source))
    full = os.path.realpath(full)
    rel = os.path.relpath(full, d)
    if rel.startswith("..") or os.path.isabs(rel):
        raise ValueError("%s is not inside %s" % (source, d))
    if os.path.splitext(full)[1].lower() not in EXTS:
        raise ValueError("an artifact's source is .tex or .md, not %s" % source)
    rec = read(d) or {}
    sessions = rec.get("sessions") if isinstance(rec.get("sessions"), builtins.list) else []
    sid = _session_id(session)
    if sid and sid not in sessions:
        sessions.append(sid)
    out = {"title": str(title or "").strip() or os.path.splitext(
               os.path.basename(full))[0],
           "source": rel.replace(os.sep, "/"), "sessions": sessions,
           "asked_at": rec.get("asked_at")}
    _write_json(os.path.join(d, DOC_JSON), out)
    return out


def _own(root, d):
    """Is `d` a new artifact's own directory, `<root>/docs/<slug>/`?"""
    rel = os.path.relpath(d, root).replace(os.sep, "/").split("/")
    return len(rel) == 2 and rel[0] == DOCS


def _entry(root, d, rec, ident=None):
    source = str(rec.get("source") or "")
    path = os.path.normpath(os.path.join(d, source)) if source else ""
    own = _own(root, d)
    if ident is None:
        if own:
            ident = os.path.basename(d)
        else:
            from .course import library                 # local: library imports this
            src_rel = os.path.relpath(os.path.dirname(path), root) if path else "."
            ident = library._ident(src_rel, os.path.splitext(
                os.path.basename(path))[0], set())
    sessions = rec.get("sessions")
    return {"id": ident, "dir": d,
            "rel": os.path.relpath(d, root).replace(os.sep, "/"),
            "title": str(rec.get("title") or ident), "source": source,
            "path": path, "sessions": sessions if isinstance(sessions, builtins.list) else [],
            "asked_at": rec.get("asked_at"), "own": own,
            "type": type_of(path) if path else ""}


def list(root):                                              # noqa: A001
    """Every artifact of the subject at `root`: `docs/*/` by name, then the
    ones placed in place, in walk order."""
    from .course import library                          # local: library imports this
    root = os.path.realpath(root)
    # On a session's branch worktree, an artifact placed in place that main
    # holds and the session wrote its own doc.json for is the session's too
    # (the same file, in place, on the branch).
    try:
        from . import sessionbranch                      # local: a cycle
        inner = sessionbranch.base_for_path(root)
    except (OSError, ValueError):
        inner = None
    out = _inside(root)
    if not inner:
        return out
    rel = os.path.relpath(root, inner).replace(os.sep, "/")
    if rel in (".", "") or rel.startswith(".."):
        return out
    main_root = os.path.realpath(os.path.join(sessionbranch._main_of(inner),
                                              *rel.split("/")))
    if main_root == root or not os.path.isdir(main_root):
        return out
    have = set(os.path.realpath(a["dir"]) for a in out)
    _main_arts = _inside(main_root)
    for a in _main_arts:
        if a.get("own"):
            continue
        d = os.path.join(root, a["rel"])
        if os.path.realpath(d) in have or not os.path.isdir(d):
            continue
        rec = read(d)
        if rec and rec.get("source") and rec.get("sessions"):
            out.append(_entry(root, d, rec))
    return out


def _inside(root):
    """`list` of the subject at `root` itself: `docs/*/` by name, then the
    ones placed in place, in walk order."""
    from .course import library                          # local: library imports this
    out = []
    top = os.path.join(root, DOCS)
    try:
        names = sorted(os.listdir(top))
    except OSError:
        names = []
    for name in names:
        d = os.path.join(top, name)
        if not SLUG_RE.match(name):
            continue
        rec = read(d)
        if rec:
            out.append(_entry(root, d, rec))
    # A hand-made `docs/` holding its own documents is placed in place, with
    # doc.json in `docs/` itself; the walk below never enters `docs/`.
    rec = read(top)
    if rec and rec.get("source"):
        out.append(_entry(root, top, rec))
    # The top level itself: a file placed in place directly in the subject
    # (materials/, say), whose `doc.json` sits beside it.
    top_rec = read(root)
    if top_rec and top_rec.get("source"):
        out.append(_entry(root, root, top_rec))
    for here, dirs, files in os.walk(root):
        rel = os.path.relpath(here, root)
        depth = 0 if rel == "." else rel.count(os.sep) + 1
        dirs[:] = sorted(x for x in dirs if not x.startswith(".")
                         and x not in library.IGNORE
                         and not (depth == 0 and x in SKIP))
        if depth >= MAX_DEPTH:
            dirs[:] = []
        if rel == "." or DOC_JSON not in files:
            continue
        rec = read(here)
        if rec and rec.get("source"):
            out.append(_entry(root, here, rec))
    return out


def get(root, ident):
    """The artifact with this id, or None. An id, never a path."""
    ident = str(ident or "").strip().lower()
    if not SLUG_RE.match(ident):
        return None
    d = os.path.join(os.path.realpath(root), DOCS, ident)
    rec = read(d)
    if rec:
        return _entry(os.path.realpath(root), d, rec)
    for one in list(root):
        if one["id"] == ident:
            return one
    return None


def for_session(root, sid):
    """The artifacts of the subject at `root` whose doc.json lists `sid`."""
    return [a for a in list(root) if sid in a["sessions"]]


def _formal_stems(path):
    """`<stem>-formal` beside a write-up source, and the write-up's stem
    beside a formal source; nothing for any other file."""
    stem, ext = os.path.splitext(str(path))
    if ext.lower() != ".tex":
        return []
    if stem.endswith(FORMAL):
        return [stem, stem[:-len(FORMAL)]]
    return [stem + FORMAL]


def outputs(path):
    """The built files beside a source that exist, newest first: the
    write-up's formal PDF is among them, because it is built from the
    `<stem>-formal.tex` generated beside it."""
    stem, ext = os.path.splitext(path)
    got = [stem + o for o in OUTPUTS.get(ext.lower(), ()) if os.path.isfile(stem + o)]
    for other in _formal_stems(path):
        built_here = other + ".pdf"
        if os.path.isfile(built_here) and built_here not in got:
            got.append(built_here)
    return sorted(got, key=_mtime, reverse=True)


def built(path):
    """Every built file a source can have beside it, there or not: End
    commits one a failed build deleted (`sessions._kept` drops the ones
    never tracked). A write-up's formal PDF is one of them, and its formal
    source and that source's PDF are committed beside it."""
    stem, ext = os.path.splitext(path)
    out = [stem + o for o in OUTPUTS.get(ext.lower(), ())]
    for other in _formal_stems(path):
        out.append(other + ".tex")
        out.append(other + ".pdf")
    return out


# What a source pulls in from a file of its own: LaTeX by command, with its
# optional argument; Markdown by image link.
TEX_PULL = re.compile(r"\\(includegraphics|includepdf|input|include|subfile|"
                      r"lstinputlisting|verbatiminput|bibliography|"
                      r"addbibresource)\*?\s*(?:\[[^\]]*\]\s*)?\{([^{}]*)\}")
TEX_PATHS = re.compile(r"\\graphicspath\s*\{((?:\s*\{[^{}]*\})*)\s*\}")
TEX_COMMENT = re.compile(r"(?<!\\)%.*")
MD_PULL = re.compile(r"!\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+[\"'][^)]*)?\)")
# The extensions a name without one is tried with, by command.
TRIED = {"includegraphics": (".pdf", ".png", ".jpg", ".jpeg", ".eps"),
         "includepdf": (".pdf",), "input": (".tex",), "include": (".tex",),
         "subfile": (".tex",), "bibliography": (".bib",)}
PULL_DEPTH = 4


def pulled(path):
    """The files the source at `path` pulls in -- an image, a sub-file, a
    bibliography -- that exist inside its own directory, following sub-files
    of sub-files. A revision that adds one beside the document has End commit
    it with the source that names it. Commented-out LaTeX pulls nothing. A
    write-up source's `<stem>-formal.tex` is not pulled: it is built from the
    source, not read by it."""
    here = os.path.dirname(os.path.abspath(path))
    out, seen, todo = [], set(), [(os.path.abspath(path), 0)]
    while todo:
        src, depth = todo.pop(0)
        if src in seen:
            continue
        seen.add(src)
        try:
            with open(src, "r", encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError:
            continue
        found = []
        if src.lower().endswith(FORMAL + ".tex"):
            continue
        if src.lower().endswith(".md"):
            found = [("", m.group(1)) for m in MD_PULL.finditer(text)]
        else:
            text = "\n".join(TEX_COMMENT.sub("", line)
                             for line in text.splitlines())
            prefixes = [""]
            for m in TEX_PATHS.finditer(text):
                prefixes += re.findall(r"\{([^{}]*)\}", m.group(1))
            for m in TEX_PULL.finditer(text):
                cmd, arg = m.group(1), m.group(2)
                names = arg.split(",") if cmd == "bibliography" else [arg]
                for name in names:
                    for pre in (prefixes if cmd == "includegraphics" else [""]):
                        found.append((cmd, pre.strip() + name.strip()))
        # LaTeX reads every name from the main file's directory.
        for cmd, name in found:
            if not name or "://" in name or name.startswith("#"):
                continue
            stem = os.path.normpath(os.path.join(here, name))
            for cand in [stem] + [stem + e for e in TRIED.get(cmd, ())]:
                rel = os.path.relpath(cand, here)
                if rel.startswith("..") or not os.path.isfile(cand):
                    continue
                if cand not in out and cand != os.path.abspath(path):
                    out.append(cand)
                if cand.lower().endswith(".tex") and depth < PULL_DEPTH:
                    todo.append((cand, depth + 1))
                break
    return out



def kept(art):
    """The absolute paths an End commits for artifact `art` (an entry of
    `list`). A `docs/<slug>/` artifact owns its directory, so all of it that
    git does not ignore. One
    placed in place shares its directory with other work, so only doc.json,
    the source, its built files (`built`, a deleted one too), what it pulls
    in beside it (`pulled`) and the pages a write-up files in `handwritten/`
    beside it."""
    if art["own"]:
        return [art["dir"]]
    out = [os.path.join(art["dir"], DOC_JSON)]
    path = art["path"]
    if not path:
        return out
    out += [path] + built(path) + [p for p in pulled(path) if p not in out]
    hand = os.path.join(os.path.dirname(path), "handwritten")
    if os.path.isdir(hand):
        out.append(hand)
    return out


def _running(session_dir):
    """Is a turn running or queued in this session? agent.json saying
    `working` or owing a message, or an unread inbox line."""
    agent = _read_json(os.path.join(session_dir, "agent.json")) or {}
    if agent.get("state") == "working" or agent.get("owed"):
        return True
    try:
        with open(os.path.join(session_dir, "inbox", "messages.jsonl"), "r",
                  encoding="utf-8") as fh:
            for line in fh:
                try:
                    m = json.loads(line)
                except ValueError:
                    continue
                if (isinstance(m, dict) and m.get("read") is False
                        and m.get("wake") is not False):
                    return True
    except OSError:
        pass
    return False


def status(d, now=None, base=None, session_dir=None):
    """`writing`, `done` or `failed` for the artifact at `d`, or "" without one.

    done     the source and its newest built output are both newer than asked_at
    failed   not done, the asking session's turn is over, and nothing in the
             artifact or that session's agent.json moved for `QUIET` seconds
    writing  otherwise

    Nothing asked (asked_at null) is done. `session_dir` stands in for the
    asking session when doc.json names none (a workspace's `live/`).
    """
    rec = read(d)
    if not rec:
        return ""
    asked = _when(rec.get("asked_at"))
    if not asked:
        return "done"
    source = os.path.join(d, str(rec.get("source") or ""))
    built = outputs(source)
    if _mtime(source) > asked and built and _mtime(built[0]) > asked:
        return "done"
    now = time.time() if now is None else now
    asking = [s for s in (rec.get("sessions") or []) if isinstance(s, str)]
    last = asked
    where = session_dir
    if asking:
        from . import sessions                          # local: sessions imports this
        where = sessions.path(asking[-1], base) or where
    if where and os.path.isdir(where):
        if _running(where):
            return "writing"
        last = max(last, _mtime(os.path.join(where, "agent.json")))
    for here, _, files in os.walk(d):
        for n in files:
            last = max(last, _mtime(os.path.join(here, n)))
    return "failed" if now - last >= QUIET else "writing"


# ---------------------------------------------------------------------------
# delete
# ---------------------------------------------------------------------------
def ink_files(ink_dir, idents):
    """The files in `ink_dir` holding ink keyed `doc/<id>/p<n>` for an id in
    `idents` (`sessions._ink_of`, which checks each name against
    `writing.ann_file`)."""
    from . import sessions                              # local: sessions imports this
    out = []
    for ident in sorted(set(idents or [])):
        out += [os.path.join(ink_dir, name)
                for name, _key, _ext in sessions._ink_of(ink_dir, ident)]
    return out


def _trash(now, name):
    stamp = time.strftime(STAMP, time.localtime(now))
    dest = os.path.join(paths.TRASH, stamp, name)
    n = 1
    while os.path.exists(dest):
        n += 1
        dest = os.path.join(paths.TRASH, "%s-%d" % (stamp, n), name)
    os.makedirs(dest)
    return dest


def _git_top(path):
    code, out = gitops._git(path, "rev-parse", "--show-toplevel")
    return os.path.realpath(out) if code == 0 and out else ""


def delete(root, d, idents=None, ink_dirs=None, now=None):
    """Delete the artifact at `d` in the subject at `root`.

    Its own directory (`docs/<slug>/`) goes to the trash whole. One placed in
    place shares its directory with other work, so only doc.json and the
    files named after its source's stem go. The ink keyed on any of `idents`
    (default: the artifact's id) in each of `ink_dirs` (default:
    `<root>/.ink`) goes with it, into the same trash directory. The tracked
    files that left are removed in one gitops commit.

    `{ok, said, trash, ink, committed}`.
    """
    root = os.path.realpath(root)
    d = os.path.realpath(d)
    rel = os.path.relpath(d, root)
    if rel.startswith("..") or rel == ".":
        return {"ok": False, "said": "%s is not an artifact of %s" % (d, root)}
    rec = read(d)
    if not rec:
        return {"ok": False, "said": "%s holds no doc.json" % rel}
    art = _entry(root, d, rec)
    now = time.time() if now is None else now
    top = _git_top(root)
    # A session's branch worktree: the commit goes to the branch (never
    # pushed, hosts-local); the main checkout keeps nothing until End.
    try:
        from . import sessionbranch                  # local: a cycle
        in_branch = bool(sessionbranch.session_branch_at(root))
    except (OSError, ValueError):
        in_branch = False
    if art["own"]:
        leaving = [d]
    else:
        stem = os.path.splitext(os.path.basename(art["path"]))[0]
        here = os.path.dirname(art["path"]) or d
        leaving = [os.path.join(d, DOC_JSON)] + sorted(
            os.path.join(here, n) for n in os.listdir(here)
            if os.path.splitext(n)[0] == stem
            and os.path.isfile(os.path.join(here, n)))
    tracked = []
    if top:
        rels = [os.path.relpath(p, top) for p in leaving]
        code, out = gitops._git(top, "ls-files", "--", *rels)
        tracked = sorted(set(l for l in out.splitlines() if l.strip())) if code == 0 else []
    dest = _trash(now, art["rel"].replace("/", "-"))
    for p in leaving:
        shutil.move(p, os.path.join(dest, os.path.basename(p)))
    gone = []
    from . import sessions                              # local: sessions imports this
    dirs = ink_dirs if ink_dirs is not None else [os.path.join(root, sessions.INK)]
    for ink_dir in dirs:
        found = ink_files(ink_dir, idents or [art["id"]])
        if found:
            keep = os.path.join(dest, ".ink")
            os.makedirs(keep, exist_ok=True)
            for p in found:
                shutil.move(p, os.path.join(keep, os.path.basename(p)))
            gone += found
    said = ["moved %s to %s" % (art["rel"], dest)]
    if gone:
        said.append("took %d ink file%s with it" % (len(gone), "" if len(gone) == 1 else "s"))
    committed = False
    ok = True
    if tracked:
        subject = os.path.relpath(root, top).replace(os.sep, "/")
        if in_branch:
            from . import sessionbranch              # local: a cycle
            ok, out = sessionbranch.save(
                top, tracked, "%s: delete %s" % (subject, art["rel"]))
        else:
            ok, out = gitops.commit(top, tracked,
                                    "%s: delete %s" % (subject, art["rel"]))
        committed = ok and "committed:" in out
        said.append(out)
    return {"ok": ok, "said": "\n".join(said), "trash": dest, "ink": len(gone),
            "committed": committed, "id": art["id"]}
