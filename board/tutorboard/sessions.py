"""The session store: `sessions/<YYYYMMDD-HHMMSS>/` under the Atlas root.

    new(title=None, view="board")   a fresh session, unbound, in teach mode;
                      `view` slate is a notes canvas
    end(id)           set `ended`, then commit and push what the session leaves
    reopen(id)        clear `ended`
    delete(id)        move the directory to the trash
    prune_trash()     drop trash entries older than 30 days (server start)
    bind(id, subject) set `subject`, with a non-waking `[bind]` line
    send(id, subject) bind, then file every upload left into `materials/`
    held(id)          the lock that serialises sending and ending one session
    wrote_late(id)    clear `sent_late` once the wrap-up has written it up
    set_code(id, code) record or clear the session's coding session
    set_focus(id, component) record or clear the session's focus component
    coding()          {id: code} for every session with `code` set
    file(id, upload)  move an upload into the bound subject, ink and all
    file_canvas(id)   a canvas's inked pages into the bound subject's
                      `docs/<slug>/`, beside a notes.md and a doc.json
    give(id)          hand a canvas to the tutor: one waking `[canvas]` line
    all(), get(id), path(id), repo(id)

A session is host-local and ignored (`/sessions/`; the audit refuses any path
under it) and persists until `end`. session.json = {id, title, subject,
mode, opened, ended, writeup, problem, seen, code, view, doc, hidden?,
sent_late?, canvas?, given?};
`subject` is a subject id or null, `writeup` a source path from the Atlas
root or null, `problem` the label of the write-up's problem on their screen
or null,
times local `YYYY-MM-DD HH:MM:SS`. `sent_late`, the subject id, is set when
a session taught bound to nothing is sent at or after its End, and cleared
once its wrap-up has written it up there. `code` is the coding session as the host last
heard it ({ref, sha, paths, step, subject, prev, seen, at}); while set,
`gitops.commit` refuses the held paths on main and `board push` goes to the
ref. A canvas (`view: slate`) records where its pages are filed as `canvas`
({subject, dir}) and when it was last handed to the tutor as `given`. `doc` is the
document on the glass, `{id, page, name, subject?}`, or null; `subject` names the subject the
document is in when that is not the session's, and the board reads it there
(`reading`). `url` resumes it. A session with no
`doc` resumes the newest PDF a `[filed]` line names (`resumed`), once per line:
`filed_seen` keeps that line's time, so a document closed afterwards stays closed.

The constraint: an id is matched against `ID_RE`, never joined onto a path
unchecked.
"""

import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.parse

from . import gitops, paths, platforms, subjects
from .course import repo as course_repo

STORE = "sessions"
ID_RE = re.compile(r"\A\d{8}-\d{6}(?:-\d+)?\Z")
DOC_ID = re.compile(r"^[a-z0-9-]{1,40}$")
# A document with this id is the session's own upload (`library.UPLOADS`):
# it opens on the board whatever subject the session is bound to.
UPLOAD_DOC = "uploads-"
STAMP = "%Y%m%d-%H%M%S"
WHEN = "%Y-%m-%d %H:%M:%S"

# Directories every session starts with; files appear when written.
LAYOUT = ("cards", "slate", "answers", "inbox", "uploads", "text", "annotations")


class NoSession(LookupError):
    """No session by that id in this store."""


class Refused(ValueError):
    """A bind or a filing that cannot be done as asked; the message says why."""


class Unconfirmed(Refused):
    """A move away from a subject the session has already left work in: done
    only when the owner confirms it (`bind(..., force=True)`)."""


# A subject's document ink, ignored: `<subject>/.ink/`, keyed `doc/<id>/p<n>`.
INK = ".ink"
# The default home of a filed upload, ignored: `<subject>/materials/`.
MATERIALS = "materials"


def store(base=None):
    """`<Atlas root>/sessions`; a session's branch worktree folds to the main
    checkout that holds the store (the store is always main's)."""
    said = base or subjects.root()
    try:
        from . import sessionbranch
        inner = sessionbranch.base_for_path(os.path.realpath(
            platforms.expanduser(said)))
    except (ImportError, OSError, ValueError):
        inner = None
    if inner:
        said = sessionbranch._main_of(inner) or said
    return os.path.join(said, STORE)


def path(sid, base=None):
    """The directory of session `sid`, or None when there is no such session."""
    sid = str(sid or "")
    if not ID_RE.match(sid):
        return None
    where = os.path.join(store(base), sid)
    return where if course_repo.is_stored(where) else None


# One re-entrant lock per session directory: a send, and an End that sends,
# run whole, so two taps never bind and file the same uploads at once.
_LOCKS = {}
_LOCKS_GUARD = threading.Lock()


def held(sid, base=None):
    """The lock that serialises sending and ending session `sid` in this
    process. Re-entrant: an End holds it across the send it makes."""
    key = os.path.abspath(os.path.join(store(base), str(sid or "")))
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.RLock())


def _need(sid, base):
    where = path(sid, base)
    if not where:
        raise NoSession("no session %r in %s" % (sid, store(base)))
    return where


def get(sid, base=None):
    """session.json of `sid`, or None."""
    where = path(sid, base)
    if not where:
        return None
    return course_repo._read_json(os.path.join(where, course_repo.SESSION_JSON))


def all(base=None):                                          # noqa: A001
    """Every session's session.json, newest first."""
    top = store(base)
    try:
        names = os.listdir(top)
    except OSError:
        return []
    out = []
    for sid in sorted((n for n in names if ID_RE.match(n)), reverse=True):
        one = get(sid, base)
        if one:
            out.append(one)
    return out


def repo(sid, base=None, create=False):
    """A Repo serving session `sid`: its root is the bound subject's, or the
    Atlas root while unbound."""
    where = _need(sid, base)
    return course_repo.Repo(course_repo.stored_root(where), session=where,
                            create=create)


def _store_base(sid, base):
    """The main checkout whose `sessions/` holds session `sid`: `base`
    itself, or the main checkout above it when `base` is the session's branch
    worktree (the store is always the main checkout's)."""
    mod = _branch()
    if mod is None:
        return base
    try:
        main = mod.main_root(base)
    except (OSError, ValueError):
        return base
    if main and main != os.path.realpath(base) and _has_session(sid, main):
        return main
    return base


def _find_subject(subject, base, tree):
    """The subject `subject` names for a session: main's own subject,
    looked up in the session's tree (its branch worktree while open: the
    files there are the session's), or a subject made there and not yet on
    main; else the main checkout. When the session is on its own branch
    (`tree` is that worktree), its subject lives there only: a session's
    writes never fall through to the main checkout's copy."""
    if not subject:
        return None
    if tree and os.path.realpath(tree) != os.path.realpath(base):
        # The subject in the session's own tree (its branch worktree): the
        # session's writes land there, so its subject record is the tree's.
        # A subject the branch lacks is picked up from main only by the
        # branch itself (End merges main in); filling another subject's
        # materials on main would leave main changed before End.
        there = _subject_there(subject, tree)
        if there:
            return there
        return None
    return subjects.find(subject, base)


def _subject_there(subject, tree):
    """The subject `subject` names in the tree `tree` itself (a session's
    branch worktree included), by id, slug or path; None when it is absent.
    Never falls through to the main checkout."""
    if not subject or not tree or not os.path.isdir(tree):
        return None
    raw = str(subject).strip().rstrip("/")
    for parent, kind in subjects.DIRS:
        here = os.path.join(tree, parent)
        try:
            names = sorted(os.listdir(here))
        except OSError:
            continue
        for slug in names:
            if slug.startswith("."):
                continue
            where = os.path.join(here, slug)
            if not os.path.isdir(where):
                continue
            if "%s/%s" % (parent, slug) == raw or slug == raw \
                    or os.path.realpath(where) == os.path.realpath(raw):
                return subjects._record(parent, kind, slug, where)
    return None


def _has_session(sid, base):
    """Is session `sid` stored under `base`'s sessions/?"""
    sid = str(sid or "")
    if not ID_RE.match(sid) or not base:
        return False
    return course_repo.is_stored(os.path.join(store(base), sid))


def _save(where, rec):
    course_repo._write_json(os.path.join(where, course_repo.SESSION_JSON), rec)


# How a session is shown: the board, or the full slate of a notes canvas.
VIEWS = ("board", "slate")


def _branch():
    """The session-branch module, or None where it is not there."""
    try:
        from . import sessionbranch
    except ImportError:
        return None
    return sessionbranch


def _branch_error():
    """The exception type a session branch refusal raises (`Refused`), or a
    type nothing raises when the module is absent."""
    mod = _branch()
    return getattr(mod, "Refused", LookupError) if mod is not None else LookupError


def _say(say, msg):
    if say is not None and msg:
        say(msg)


def open_session(sid, base=None, refresh=True, say=None):
    """Open session `sid` from the app: bring main up to date (origin, and
    upstream when that remote exists; failures are said and the session
    still opens on local main) and create or reuse its host-local branch
    `session/<id>`. Returns `sessionbranch.open`'s dict, or None for a bad
    id or a missing session."""
    base = base or subjects.root()
    if not isinstance(sid, str) or not ID_RE.match(sid) or not path(sid, base):
        return None
    mod = _branch()
    if mod is None:
        return {"ok": False, "workspace": None, "warnings": [],
                "said": [], "sid": sid, "branch": None, "path": None}
    return mod.open(sid, base, refresh=refresh, say=say)


def _write_tree(sid, base):
    """The tree an open session's writes land in, fail closed: its branch
    worktree, or the branch made from local main here; `base` only outside
    git, for an ended session, or with no session-branch module. Raises
    sessionbranch.Refused when an open session's branch cannot be made, so a
    session-caused write never falls back to the main checkout."""
    base = base or subjects.root()
    mod = _branch()
    if mod is None:
        return base
    inner = mod.base_for_path(base)
    if inner:
        return inner
    try:
        main = mod._main_of(base) or base
    except (OSError, ValueError):
        main = base
    rec = get(sid, main) or get(sid, base) or {}
    abs_main = os.path.abspath(main)
    if not gitops.git_here(abs_main):
        return abs_main
    ws0 = mod.workspace(sid, abs_main)
    if ws0 and ws0.get("root"):
        return ws0["root"]
    if rec.get("ended"):
        # An ended session keeps working in the branch worktree while its
        # branch still exists (End retry, wrap-up); when that worktree cannot
        # be opened, fail closed: never a commit on main.
        if mod._branch_exists(abs_main, mod.branch_name(sid)):
            ws1 = mod.ensure(sid, abs_main, strict=True)
            if ws1 and ws1.get("root"):
                return ws1["root"]
            raise Refused("session %s has a branch but no branch worktree"
                          % sid)
        return abs_main
    # A repository with no main branch (a legacy fixture) has no session
    # branch to make; the session works in the local main checkout as before.
    try:
        has_main = mod._main_exists(abs_main)
    except (OSError, ValueError):
        has_main = False
    if not has_main:
        return abs_main
    if not os.path.exists(os.path.join(abs_main, "sessions", sid,
                                       "session.json")):
        raise Refused("no session %s here, so no branch was made" % sid)
    ws = mod.ensure(sid, abs_main, strict=True)
    if not ws or not ws.get("root"):
        raise Refused("session %s has no branch worktree" % sid)
    return ws["root"]


def work_base(sid, base=None, ensure_branch=True):
    """The tree session `sid`'s writes land in: its branch worktree when it
    has one; an open session with no branch gets one from local main here
    (`ensure_branch`); an ended session keeps working in the main checkout
    until reopened. Raises sessionbranch.Refused when an open session's
    branch cannot be made (fail closed; never the main checkout)."""
    base = base or subjects.root()
    _need(sid, base)
    mod = _branch()
    if mod is None or not ensure_branch:
        return base
    return mod.chain_root(sid, base)


def _branch_root(sid, base):
    """The tree a session's writes land in: its branch worktree when it has
    one, else `base` (the main checkout, where a session the board is not
    branching writes)."""
    base = base or subjects.root()
    mod = _branch()
    if mod is None:
        return base
    try:
        return mod.work_root(sid, base) or base
    except (ValueError, OSError):
        return base


def _worktree_root(sid, base):
    """The session branch worktree of `sid` when it has one, else None."""
    mod = _branch()
    if mod is None:
        return None
    ws = mod.workspace(sid, base or subjects.root())
    return ws["root"] if ws else None


def new(title=None, base=None, now=None, view="board", say=None):
    """Create a session and return its session.json. The id is the local
    second (`-2`, ... on a clash); `os.mkdir` claims it, so two callers never
    share one. `view` is one of VIEWS.

    Opening a session brings main up to date first (`refresh_main`: origin,
    and upstream when that remote exists; against a guarded pull/merge, never
    a stash, reset or force), then makes the host-local branch `session/<id>`
    from it. A refresh or branch failure is said through `say` and the
    session opens on local main anyway. `base` may be given as the session's
    store root (always the main checkout's)."""
    if view not in VIEWS:
        raise Refused("a session's view is board or slate, not %r" % (view,))
    now = time.time() if now is None else now
    base = base or subjects.root()
    top = store(base)
    os.makedirs(top, exist_ok=True)
    stem = time.strftime(STAMP, time.localtime(now))
    sid, n = stem, 1
    while True:
        try:
            os.mkdir(os.path.join(top, sid))
            break
        except FileExistsError:
            n += 1
            sid = "%s-%d" % (stem, n)
    where = os.path.join(top, sid)
    rec = {"id": sid, "title": title or None, "subject": None, "mode": "teach",
           "opened": time.strftime(WHEN, time.localtime(now)), "ended": None,
           "writeup": None, "problem": None, "seen": 0, "code": None,
           "view": view, "doc": None}
    _save(where, rec)
    for d in LAYOUT:
        os.makedirs(os.path.join(where, d), exist_ok=True)
    mod = _branch()
    if mod is not None:
        try:
            got = mod.open(sid, base, refresh=True, say=say)
        except (OSError, ValueError) as exc:
            _say(say, "no session branch was made: %s" % exc)
        else:
            for line in (got or {}).get("warnings") or ():
                _say(say, line)
    return rec


def _artifacts(base, subject, sid):
    """The directories of the subject's artifacts whose doc.json lists this
    session -- new ones under `docs/` and ones placed in place -- relative to
    the Atlas root."""
    from . import artifacts                              # local: artifacts imports this
    return ["%s/%s" % (subject, a["rel"])
            for a in artifacts.for_session(os.path.join(base, subject), sid)]


def _carry_pending_to_branch(sid, base, tree, rec):
    """A branchless open session's uncommitted session files (its subject's
    non-owner pending paths in the main checkout) move with it into its new
    branch worktree, so End commits them on the branch, never on main."""
    subject = rec.get("subject")
    if not subject:
        return []
    try:
        from . import sessionbranch as _sb
        pending = gitops.pending(base)
    except (OSError, ValueError):
        return []
    moved = []
    for rel in pending:
        rel = rel.replace("\\", "/")
        if not (rel == subject or rel.startswith(subject + "/")):
            continue
        if _sb._is_owner_file(rel):
            continue
        src = os.path.join(base, rel)
        dst = os.path.join(tree, rel)
        try:
            if not os.path.isfile(src) or os.path.islink(src):
                continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
            with open(src, "rb") as fh:
                was = fh.read()
            moved.append(rel)
            # The session's pending file now lives on its branch: restore
            # main's copy to HEAD so the merge lands cleanly (only when the
            # worktree still holds exactly what was moved).
            proc = subprocess.run(
                ["git", "show", "HEAD:" + rel], cwd=base,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if proc.returncode == 0:
                with open(src, "rb") as fh:
                    if fh.read() == was:
                        with open(src, "wb") as out:
                            out.write(proc.stdout)
            else:
                os.remove(src)
        except (OSError, ValueError):
            continue
    return moved


def _kept(base, subject, sid):
    """What End commits of the artifacts listing this session
    (`artifacts.kept`), relative to the Atlas root. A path `git add` would
    refuse -- ignored and untracked, or gone and never tracked -- is left
    out."""
    from . import artifacts                              # local: artifacts imports this
    root = os.path.realpath(os.path.join(base, subject))
    out = []
    for a in artifacts.for_session(root, sid):
        for p in artifacts.kept(a):
            rel = "%s/%s" % (subject, os.path.relpath(p, root).replace(os.sep, "/"))
            if rel not in out:
                out.append(rel)
    if not out:
        return out
    code, said = gitops._git(base, "-c", "core.quotePath=false",
                             "check-ignore", "--", *out)
    ignored = set(said.splitlines()) if code == 0 else set()
    kept = []
    for rel in out:
        if rel in ignored:
            continue
        if not os.path.lexists(os.path.join(base, *rel.split("/"))):
            code, said = gitops._git(base, "ls-files", "--", rel)
            if code != 0 or not said.strip():
                continue
        kept.append(rel)
    return kept


def _remember_push(where, ok, workspace, said):
    """Write `<session>/push.json`, the record the board's banner paints, even
    when End committed nothing: a stale success must never outlive a failure."""
    record = {
        "ok": bool(ok),
        "at": time.time(),
        "iso": time.strftime(WHEN),
        "workspace": workspace,
        "detail": str(said or "")[-1200:],
    }
    try:
        with open(os.path.join(where, "push.json"), "w", encoding="utf-8") as fh:
            json.dump(record, fh, indent=2)
    except OSError:
        pass
    return record


def _end_commit(sid, main, rec):
    """First stage of End: commit what the session left -- the bound
    subject's TUTOR.md, the artifacts listing the session, a media
    subject's tracked store and a project's blueprint -- on the session's
    branch worktree (or, for a session with no branch: the main checkout when
    it has been reopened, an unbound session, nothing at all). `(subject, ok,
    said)`."""
    mod = _branch()
    if mod is None or not gitops.git_here(main):
        tree = main
    else:
        # An open session gets its branch from local main; an ended session
        # with a kept branch uses (or re-adds) its worktree and never commits
        # on main. Fail closed: a branch that cannot be made raises
        # `Refused`, never a commit on main.
        tree = _write_tree(sid, main)
    if tree == main or os.path.realpath(tree) == os.path.realpath(main):
        tree = main
    found = _find_subject(rec.get("subject"), main, tree) \
        if rec.get("subject") else None
    if not found:
        return None, True, ("ended; the session is bound to no subject, so "
                            "nothing was committed")
    subject = found["id"]
    # A canvas's pages are filed in the session's tree (its branch worktree
    # while open): a failure is said, never swallowed.
    if tree != main:
        found = subjects.find(subject, tree) or found
    try:
        if tree == main or rec.get("ended"):
            file_canvas(sid, base=main)
        else:
            file_canvas(sid, base=tree)
    except (Refused, OSError, ValueError) as exc:
        said_canvas = "canvas pages not filed: %s" % exc
    else:
        said_canvas = ""
    rec = get(sid, main) or rec
    keep = []
    if os.path.isfile(os.path.join(tree, subject, "TUTOR.md")):
        keep.append("%s/TUTOR.md" % subject)
    keep += _kept(tree, subject, sid)
    if found.get("kind") == "media":
        for name in ("guide.json", "progress.json", "map.json"):
            rel = "%s/%s" % (subject, name)
            if rel not in keep and os.path.isfile(
                    os.path.join(tree, subject, name)):
                keep.append(rel)
    if found.get("kind") == "project":
        rel = "%s/blueprint.json" % subject
        if rel not in keep and os.path.isfile(
                os.path.join(tree, subject, "blueprint.json")):
            keep.append(rel)
    if not keep:
        said = "ended; nothing of %s to commit" % subject
        said = "%s\n%s" % (said, said_canvas) if said_canvas else said
        return subject, True, said
    if tree != main:
        ok, said = gitops.commit(tree, keep, "%s: session %s ended" % (
            subject, sid))
        if ok and mod is not None:
            tip = mod._tip(tree, mod.branch_name(sid))
            if tip:
                mod._ledger_add(main, [tip])
    elif keep:
        # No branch worktree (outside git, or a session ended without one):
        # commit on main as before. Never push here; `end`/`finish` push
        # only when a branch was merged. A kept artifact can be an owner or
        # board path: a session-caused commit never carries one.
        bad = [p for p in keep if mod._is_owner_file(p)] if mod is not None \
            else []
        if bad:
            return subject, False, ("%s is the owner's and a session-sourced "
                                    "commit never carries it" % ", ".join(
                                        bad[:6]))
        ok, said = gitops.commit(main, keep, "%s: session %s ended" % (
            subject, sid))
    if said_canvas:
        said = "%s\n%s" % (said, said_canvas)
    return subject, ok, said


def finish(sid, base=None, now=None):
    """Second stage of End, on the main checkout: merge `session/<id>` into
    main (cleanly merged automatically, conflicts resolved by a tutor turn
    keeping both sides), push main only after the merge (board push: never
    forced, never past an unpushed commit of the owner's), delete the branch.
    Any failure leaves main unchanged, keeps the branch and records it in
    `push.json` and the board's health. `(record, ok, said)`."""
    base = base or subjects.root()
    where = _need(sid, base)
    rec = get(sid, base) or {}
    mod = _branch()
    if mod is None:
        said = "ended; no session branch to merge"
        _remember_push(where, True, rec.get("subject"), said)
        return rec, True, said
    ok, said = mod.finish(sid, base)
    return get(sid, base) or rec, ok, said


def mark_wrapped(sid, base=None):
    """Record that the End wrap-up turn has run for `sid` (`wrapped`), so the
    next End finishes the branch instead of queueing a second wrap-up."""
    where = _need(sid, base)
    rec = get(sid, base) or {}
    if not rec.get("wrapped"):
        rec["wrapped"] = True
        _save(where, rec)
    return rec


def end(sid, base=None, now=None, final=True):
    """End session `sid`: set `ended`, then commit what the session leaves.
    With `final` (the default) the branch is merged into main, main pushed
    and the branch deleted (`sessionbranch.finish`) in the same call.
    `final=False` is End's first stage only: the commit lands on the
    session's branch worktree (`session/<id>`) and main receives nothing
    until `finish`. `(record, ok, said)`: `ok` is the commit's and, with
    `final`, the merge and push's; every outcome is in `push.json`. Ending
    again keeps the time and retries. Every path writes `push.json`, so a
    failed End never leaves the last success to paint."""
    base = base or subjects.root()
    where = _need(sid, base)
    rec = get(sid, base)
    # The branch is made (fail closed) before `ended` is stamped: an open
    # session whose branch cannot be made raises `Refused` and its record is
    # left open (nothing has changed yet).
    if rec.get("ended") is None and _branch() is not None \
            and gitops.git_here(base):
        before_ws = _worktree_root(sid, base)
        new_tree = _write_tree(sid, base)   # fail closed; legacy no-main repos stay local
        rec = get(sid, base) or rec
        if not before_ws and new_tree and os.path.realpath(new_tree) != os.path.realpath(base):
            _carry_pending_to_branch(sid, base, new_tree, rec)
    if not rec.get("ended"):
        now = time.time() if now is None else now
        rec["ended"] = time.strftime(WHEN, time.localtime(now))
        _save(where, rec)
    try:
        subject, ok, said = _end_commit(sid, base, rec)
    except (Refused, _branch_error()) as exc:
        # Fail closed: a branch that cannot be opened never commits on main;
        # the failure is recorded like any other failed End.
        _remember_push(where, False, rec.get("subject"), str(exc))
        return get(sid, base) or rec, False, str(exc)
    rec = get(sid, base) or rec
    if not ok:
        _remember_push(where, False, subject, said)
        return rec, False, said
    if not final:
        _remember_push(where, True, subject, said)
        return rec, True, said
    mod = _branch()
    if mod is not None and (mod.workspace(sid, base)
                            or mod._branch_exists(base, mod.branch_name(sid))):
        # The branch holds the session's work: merge it into main, push
        # main only after the merge, delete the branch. A failure keeps the
        # branch and is recorded in push.json and the board's health.
        finished, fin_said = mod.finish(sid, base)
        said = "%s\n%s" % (said, fin_said)
        rec = get(sid, base) or rec
        if not finished:
            return rec, False, said
        _remember_push(where, True, subject, said)
        return rec, True, said
    _remember_push(where, True, subject, said)
    return rec, True, said


def reopen(sid, base=None):
    """Clear `ended`. A coding step for an ended session reopens it. The
    session's branch is reused, or recreated from current main by the next
    write (and here when a branch can be made: `sessionbranch.open`)."""
    where = _need(sid, base)
    rec = get(sid, base)
    if rec.get("ended"):
        rec["ended"] = None
        rec["wrapped"] = False
        _save(where, rec)
    mod = _branch()
    if mod is not None:
        # Reopening reuses the branch or makes a fresh one from current main
        # (`refresh_main` + branch), whichever spelling the caller passed (no
        # base means this checkout's root). The refresh is network work for a
        # branch that is gone; a failure is said and the branch is still
        # made from local main by `open`/`ensure`.
        root = (base or subjects.root())
        try:
            ws = mod.workspace(sid, root)
            if ws is None and mod._branch_exists(
                    mod._main_of(root), mod.branch_name(sid)):
                ws = mod.ensure(sid, root)
            if ws is None:
                mod.open(sid, root, refresh=True)
        except (OSError, ValueError):
            pass
    return rec


def trash(name, now=None):
    """A fresh `<trash>/<stamp>[-n]/` directory for one delete, and the path
    `name` takes inside it (not yet made)."""
    now = time.time() if now is None else now
    stamp = time.strftime(STAMP, time.localtime(now))
    dest = os.path.join(paths.TRASH, stamp, name)
    n = 1
    while os.path.lexists(dest):
        n += 1
        dest = os.path.join(paths.TRASH, "%s-%d" % (stamp, n), name)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    return dest


# How long a delete stays in the trash before the server's startup prunes it.
TRASH_DAYS = 30


def prune_trash(now=None, days=TRASH_DAYS):
    """Remove every `<trash>/<stamp>[-n]/` older than `days`, judged by the
    stamp in its name. Anything else in the trash is left alone. Returns the
    names removed."""
    now = time.time() if now is None else now
    try:
        names = sorted(os.listdir(paths.TRASH))
    except OSError:
        return []
    gone = []
    for name in names:
        m = re.match(r"\A(\d{8}-\d{6})(?:-\d+)?\Z", name)
        if not m:
            continue
        try:
            at = time.mktime(time.strptime(m.group(1), STAMP))
        except (ValueError, OverflowError):
            continue
        if now - at < days * 86400:
            continue
        shutil.rmtree(os.path.join(paths.TRASH, name), ignore_errors=True)
        gone.append(name)
    return gone


def delete(sid, base=None, now=None):
    """Move session `sid` to `<trash>/<stamp>/<id>` and return that path. Its
    branch worktree and branch go too (`sessionbranch.discard`)."""
    where = _need(sid, base)
    mod = _branch()
    if mod is not None:
        try:
            mod.discard(sid, base or subjects.root())
        except (OSError, ValueError):
            pass
    dest = trash(os.path.basename(where), now)
    shutil.move(where, dest)
    return dest


def set_hidden(sid, hidden=True, base=None):
    """Keep session `sid` but take it out of Continue: `hidden` is its place
    on the home screen, never whether it exists or is ended. Clearing it
    removes the key, so a session nobody hid has no `hidden` at all."""
    where = _need(sid, base)
    rec = get(sid, base)
    if rec is None:
        raise NoSession("no session %r" % (sid,))
    if hidden:
        rec["hidden"] = True
    else:
        rec.pop("hidden", None)
    _save(where, rec)
    return rec


def quiet_line(messages_path, text, signal, now=None, **extra):
    """Append a line to an inbox that wakes nothing: `"wake": false`, so the
    runner queues no turn for it, and the next turn takes it with the rest
    (`lesson/inbox.py`)."""
    now = time.time() if now is None else now
    rec = {"t": now, "iso": time.strftime(WHEN, time.localtime(now)),
           "from": "board", "text": text, "signal": signal, "read": False,
           "wake": False}
    rec.update(extra)
    os.makedirs(os.path.dirname(messages_path), exist_ok=True)
    with open(messages_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec) + "\n")
    return rec


def _line(where, text, signal, now=None, **extra):
    """`quiet_line` into the inbox of the session at `where`."""
    return quiet_line(os.path.join(where, "inbox", "messages.jsonl"), text,
                      signal, now=now, **extra)


def bind(sid, subject, base=None, now=None, force=False):
    """Bind session `sid` to `subject` (matched against `subjects.all()`).
    `(record, changed)`. Appends a non-waking `[bind] <id>` line; nothing is
    filed or moved (D21), but a canvas's pages, which are filed there
    (`file_canvas`) on every bind, the same subject's again included.
    Rebinding the same subject writes no line.

    Moving a session off a subject it has already left something in -- a
    filed upload, an artifact, its write-up (`_left_in`) -- or any cards of
    a lesson raises `Unconfirmed` unless `force`: one stray tap on the chip
    otherwise sends every later turn's notes and write-up into the wrong
    subject."""
    base = base or subjects.root()
    base = _store_base(sid, base)
    where = _need(sid, base)
    has = subjects.find(subject, base) if subject else None
    tree = _write_tree(sid, base) if gitops.git_here(base) else base
    found = _find_subject(subject, base, tree) \
        or (has if os.path.realpath(tree) == os.path.realpath(base) else None)
    if not found:
        raise Refused("no subject %r: name one of courses/<name>, "
                      "projects/<name> or media/<name>, or make it with "
                      "--create" % subject)
    rec = get(sid, base)
    if subjects.canonical(rec.get("subject"), base) == found["id"]:
        return _filed(sid, base, rec), False
    was = subjects.canonical(rec.get("subject"), base)
    if was and not force:
        left = _left_in(where, base, was, rec)
        if left:
            raise Unconfirmed("this session is bound to %s and has already "
                              "left %s there; moving it to %s leaves that "
                              "behind." % (was, ", ".join(left), found["id"]))
        taught = _cards(where)
        if taught:
            # Nothing written up yet, but a lesson under way: a stray tap
            # here sends its first write-up to the wrong subject.
            raise Unconfirmed("this session is bound to %s and has %d card%s "
                              "of a lesson there; moving it to %s sends its "
                              "write-up and notes there instead."
                              % (was, taught, "" if taught == 1 else "s",
                                 found["id"]))
    rec["subject"] = found["id"]
    doc = rec.get("doc")
    if was and isinstance(doc, dict) and not doc.get("subject") \
            and not str(doc.get("id") or "").startswith(UPLOAD_DOC):
        # The document stays in the subject it was read in; an upload stays
        # in the session.
        rec["doc"] = dict(doc, subject=was)
    _save(where, rec)
    _line(where, "[bind] %s" % found["id"], "bind", now=now,
          subject=found["id"])
    return _filed(sid, base, rec), True


def _filed(sid, base, rec):
    """A canvas's pages filed where it is bound (`file_canvas`), and its
    record as that leaves it; any other session's record as it is. A filing
    that fails leaves the pages in the session, says why in its inbox (an
    error line), and End files them again."""
    if rec.get("view") != "slate":
        return rec
    try:
        file_canvas(sid, base=base)
    except (Refused, OSError, ValueError) as exc:
        where = path(sid, base)
        if where:
            try:
                _line(where, "[error] canvas pages not filed: %s" % exc,
                      "error")
            except OSError:
                pass
        return rec
    return get(sid, base) or rec


def _cards(where):
    """How many cards session folder `where` holds."""
    from .lesson import cards as lesson_cards               # local: heavy
    try:
        return sum(1 for n in os.listdir(os.path.join(where, "cards"))
                   if lesson_cards.CARD_RE.match(n))
    except OSError:
        return 0


def _left_in(where, base, subject, rec):
    """What session `rec` has already left in `subject`: the files its
    `[filed]` lines name, its artifacts there, its write-up. Relative to the
    Atlas root."""
    head = subject + "/"
    out = []
    try:
        with open(os.path.join(where, "inbox", "messages.jsonl"), "r",
                  encoding="utf-8") as fh:
            lines = fh.readlines()
    except OSError:
        lines = []
    for raw in lines:
        try:
            one = json.loads(raw)
        except ValueError:
            continue
        if isinstance(one, dict) and one.get("signal") == "filed":
            out += [f for f in one.get("files") or ()
                    if isinstance(f, str) and f.startswith(head) and f not in out]
    out += [a for a in _artifacts(base, subject, rec["id"]) if a not in out]
    writeup = subjects.canonical_path(rec.get("writeup"), base)
    if isinstance(writeup, str) and writeup.startswith(head) and writeup not in out:
        out.append(writeup)
    return out


def send(sid, subject, base=None, now=None, late=False):
    """Send session `sid` to `subject`: bind it (`bind`), then file every
    upload left in its `uploads/` into the subject's `materials/` (`file`).
    `(record, filed, refused)`: `filed` holds `file`'s results, `refused`
    `{upload, error}` for each upload that could not go (its name already
    taken there, or gone from under it), which stops none of the rest.
    `late` (an End, or a send after it): a session bound to nothing until
    now has `sent_late` set, so its wrap-up writes it up there. Runs whole
    under `held`.

    Refused, with nothing changed, when `subject` is no subject, or when the
    session is bound to another subject that already holds something of it
    -- a filed upload, an artifact, its write-up -- since those stay where
    they are. The same subject again, or a session bound to nothing: fine.
    """
    base = base or subjects.root()
    with held(sid, base):
        return _send(sid, subject, base, now, late)


def _send(sid, subject, base, now, late):
    where = _need(sid, base)
    found = _find_subject(subject, base, _branch_root(sid, base)) \
        if subject else None
    if not found:
        raise Refused("no subject %r: name one of courses/<name>, "
                      "projects/<name> or media/<name>" % subject)
    rec = get(sid, base)
    was = rec.get("subject")
    if was and was != found["id"]:
        left = _left_in(where, base, was, rec)
        if left:
            raise Refused("this session is bound to %s and has already left "
                          "%s there, which would stay behind; it cannot be "
                          "sent to %s" % (was, ", ".join(left), found["id"]))
    # Checked above: what it left elsewhere refuses the send, and a send is
    # the owner's own ask, so a lesson's cards do not stop it.
    rec, _changed = bind(sid, found["id"], base=base, now=now, force=True)
    if late and not was:
        rec["sent_late"] = found["id"]
        _save(where, rec)
    filed, refused = [], []
    folder = os.path.join(where, "uploads")
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        names = []
    for name in names:
        if name.startswith(".") or not os.path.isfile(os.path.join(folder, name)):
            continue
        try:
            filed.append(file(sid, name, base=base, now=now))
        except (Refused, OSError) as exc:
            refused.append({"upload": "uploads/" + name, "error": str(exc)})
    return rec, filed, refused


def wrote_late(sid, base=None):
    """The wrap-up has written session `sid` up where it was sent late:
    clear `sent_late`. The record."""
    with held(sid, base):
        where = _need(sid, base)
        rec = get(sid, base)
        if rec.pop("sent_late", None) is not None:
            _save(where, rec)
        return rec


def set_code(sid, code, base=None):
    """Set session `sid`'s `code` to `code` (a dict), or clear it (None).
    The record."""
    where = _need(sid, base)
    rec = get(sid, base)
    rec["code"] = dict(code) if code else None
    _save(where, rec)
    return rec


def coding(base=None):
    """`{id: code}` for every session in the store with `code` set, ended or
    not: a coding session on a laptop outlives the host session's End."""
    out = {}
    for rec in all(base):
        code = rec.get("code")
        if isinstance(code, dict) and code.get("ref") and rec.get("id"):
            out[rec["id"]] = code
    return out


def focus(rec):
    """The focus component id a session record carries, validated against
    `blueprint.ID_RE`, or None. A malformed or absent focus is ignored."""
    if not isinstance(rec, dict):
        return None
    said = rec.get("focus")
    if not isinstance(said, str):
        return None
    from . import blueprint                                  # local: light
    return said if blueprint.ID_RE.match(said) else None


def get_focus(sid, base=None):
    """Session `sid`'s focus component id, or None."""
    return focus(get(sid, base))


def set_focus(sid, component, base=None):
    """Set session `sid`'s focus component id, or clear it with None. The id
    must be a component id matching `blueprint.ID_RE`; returns the record."""
    where = _need(sid, base)
    rec = get(sid, base)
    if rec is None:
        raise NoSession("no session %r" % (sid,))
    if component is None or component == "":
        rec.pop("focus", None)
    else:
        if not isinstance(component, str):
            raise Refused("a session focus is a component id string")
        from . import blueprint                              # local: light
        if not blueprint.ID_RE.match(component):
            raise Refused("focus id %r must match [a-z0-9][a-z0-9-]* (at most "
                          "64 characters)" % (component,))
        rec["focus"] = component
    _save(where, rec)
    return rec


# ---------------------------------------------------------------------------
# filing an upload, and the ink that follows it
# ---------------------------------------------------------------------------
INK_FILE = re.compile(r"\Adoc-(.+)-p(\d{1,4})-[0-9a-f]{8}\Z")
INK_EXTS = (".dir.png", ".png", ".json", ".gone")


def ink_ident(rel):
    """The ink id of a file at `rel` (relative to where it is kept), by the
    library's id rule (`library._ident`), so ink keys match library ids;
    `file` asks `library.ident_map` where two files collide."""
    from .course import library                        # local: a cycle
    rel = str(rel or "").replace(os.sep, "/").strip("/")
    where, name = os.path.split(rel)
    return library._ident(where, os.path.splitext(name)[0], ())


def _ink_of(folder, ident):
    """`[(filename, key, ext)]`: every ink file in `folder` keyed on a page of
    document `ident`. The key is recovered from the name and kept only when
    `writing.ann_file` derives that very name from it."""
    from .server.routes import writing                 # local: avoids a cycle
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return []
    out = []
    for name in names:
        ext = next((e for e in INK_EXTS if name.endswith(e)), None)
        if not ext:
            continue
        stem = name[:-len(ext)]
        m = INK_FILE.match(stem)
        if not m or m.group(1) != ident:
            continue
        key = "doc/%s/p%d" % (ident, int(m.group(2)))
        if writing.ann_file(key) == stem:
            out.append((name, key, ext))
    return out


def _upload(where, upload):
    """The upload's path inside the session's `uploads/`, or Refused."""
    top = os.path.realpath(os.path.join(where, "uploads"))
    said = str(upload or "").strip()
    if not said:
        raise Refused("name the upload to file")
    if os.path.isabs(said):
        full = os.path.realpath(said)
    else:
        bare = said[len("uploads/"):] if said.startswith("uploads/") else said
        full = os.path.realpath(os.path.join(top, bare))
    if os.path.dirname(full) != top or not os.path.isfile(full):
        raise Refused("%s is not an upload of this session (%s)" % (said, top))
    return full


def _dest(home, name, dest):
    """`(relpath, full path)` of where an upload named `name` is filed inside
    the subject at `home`, or Refused."""
    said = str(dest or MATERIALS).strip()
    if os.path.isabs(said) or said.startswith("~"):
        raise Refused("%s: file into a path inside the subject, not an "
                      "absolute one" % said)
    rel = said.replace("\\", "/")
    if rel.endswith("/") or rel in (".", MATERIALS) \
            or os.path.isdir(os.path.join(home, rel)):
        rel = "%s/%s" % (rel.rstrip("/"), name)
    rel = os.path.normpath(rel).replace(os.sep, "/")
    parts = rel.split("/")
    if rel.startswith("../") or rel == ".." or any(p == ".." for p in parts):
        raise Refused("%s leaves the subject" % said)
    if any(p.startswith(".") for p in parts):
        raise Refused("%s: not into a hidden directory (.git, .ink, ...)" % said)
    full = os.path.join(home, rel)
    inside = os.path.relpath(os.path.realpath(os.path.dirname(full)),
                             os.path.realpath(home))
    if inside == ".." or inside.startswith("../"):
        raise Refused("%s leaves the subject" % said)
    if os.path.lexists(full):
        raise Refused("%s already exists in the subject; name another path" % rel)
    return rel, full


def file(sid, upload, dest=None, base=None, now=None):           # noqa: A001
    """Move `upload` from session `sid`'s `uploads/` into its bound subject:
    `materials/` by default, or `dest` inside the subject (a directory or a
    new name). Its ink moves to `<subject>/.ink/`, re-keyed to the file's
    new library id. Refused: unbound, not an upload, a destination outside
    the subject, hidden or taken, or ink already under the new keys.
    Nothing is committed (D1).

    Returns {from, to, subject, keys, doc}: `to` relative to the subject,
    `keys` old ink key to new, `doc` the file's ink id now.
    """
    base = base or subjects.root()
    base = _store_base(sid, base)
    where = _need(sid, base)
    rec = get(sid, base)
    found0 = _find_subject(rec.get("subject"), base, base) \
        if rec.get("subject") else None
    tree = _write_tree(sid, base) if found0 else _branch_root(sid, base)
    found = _find_subject(rec.get("subject"), base, tree) \
        if rec.get("subject") else None
    if not found and found0 and os.path.realpath(tree) == os.path.realpath(base):
        found = found0
    if not found:
        raise Refused("this session is bound to no subject, so an upload has "
                      "nowhere to go: bind it first (board bind <subject>)")
    src = _upload(where, upload)
    name = os.path.basename(src)
    rel, full = _dest(found["root"], name, dest)

    from .course import library                        # local: a cycle
    from .server.routes import writing                 # local: avoids a cycle
    notes = os.path.join(where, "annotations")
    ink = os.path.join(found["root"], INK)
    old = next((u["id"] for u in library.uploads(repo(sid, base))
                if u["name"] == name), "") or ink_ident("uploads/" + name)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    shutil.move(src, full)
    # The library's id for the file where it now is, else the rule's.
    new = library.ident_map(found["root"]).get(os.path.realpath(full)) \
        or ink_ident(rel)
    moves = []
    try:
        # Ink drawn while bound is already in `.ink/`, earlier ink in the
        # session; `.ink/` first, so it wins a key held in both. Ink drawn
        # before the session was bound (on a document in an unbound session)
        # sits in the branch worktree's top-level `.ink/`.
        ink_dirs = [ink]
        try:
            mod = _branch()
            inner = mod.base_for_path(found["root"]) if mod else None
            if inner:
                top_ink = os.path.join(inner, INK)
                if os.path.realpath(top_ink) != os.path.realpath(ink):
                    ink_dirs.append(top_ink)
        except (OSError, ValueError):
            pass
        for folder in ink_dirs + [notes]:
            for fname, key, ext in _ink_of(folder, old):
                page = key.rsplit("/p", 1)[1]
                nkey = "doc/%s/p%s" % (new, page)
                target = os.path.join(ink, writing.ann_file(nkey) + ext)
                if nkey == key or any(m[1] == target for m in moves):
                    continue
                if os.path.lexists(target):
                    raise Refused("%s already holds ink for %s; it belongs to no "
                                  "file there now -- delete it, or file under "
                                  "another name" % (target, nkey))
                moves.append((os.path.join(folder, fname), target, key, nkey, ext))
    except Refused:
        shutil.move(full, src)
        raise
    keys = {}
    if moves:
        os.makedirs(ink, exist_ok=True)
    for path_from, path_to, key, nkey, ext in moves:
        got = course_repo._read_json(path_from) if ext in (".json", ".gone") else {}
        if got.get("card") == key:
            got["card"] = nkey
            course_repo._write_json(path_to, got)
            os.remove(path_from)
        else:
            shutil.move(path_from, path_to)
        keys[key] = nkey
    shown = "%s/%s" % (found["id"], rel)
    line = _line(where, "[filed] uploads/%s -> %s" % (name, shown), "filed",
                 now=now, files=[shown])
    library.forget()
    doc = rec.get("doc")
    if isinstance(doc, dict):
        # Filed while a document was on the glass: that one stays the resume.
        if old and doc.get("id") == old:
            doc = dict(doc, id=new)
            doc.pop("subject", None)
        rec.update(doc=doc, filed_seen=line["t"])
        _save(where, rec)
    return {"from": "uploads/" + name, "to": rel, "subject": found["id"],
            "keys": keys, "doc": new}


def current():
    """The id of the session `TUTORBOARD_SESSION` names, or ""."""
    said = os.environ.get("TUTORBOARD_SESSION") or ""
    if said and course_repo.is_stored(said):
        return os.path.basename(os.path.normpath(said))
    return ""


FILED_SEEN = "filed_seen"


def url(rec, base=None, resume=True):
    """Where a session opens, never outside it: its board, or the slate of a
    canvas not yet handed to the tutor (`given`). Its document (`resumed`,
    unless `resume` is False) opens on the board on the page it was read at,
    in the subject the document is in (`doc_home`); a document naming a
    subject that is not one leaves the bare board. `base` is the Atlas the
    session is in, as for `path`."""
    sid = rec.get("id")
    canvas = rec.get("view") == "slate" and not rec.get("given")
    if canvas:
        return "/s/%s/slate" % sid
    if resume:
        rec = resumed(rec, base)
    doc = rec.get("doc")
    if isinstance(doc, dict):
        ident = doc.get("id")
        if isinstance(ident, str) and DOC_ID.match(ident) \
                and doc_home(rec, doc, base) is not None:
            out = "/s/%s/board#/s/%s/doc/%s" % (
                sid, sid, urllib.parse.quote(ident, safe=""))
            page = doc.get("page")
            if isinstance(page, int) and not isinstance(page, bool) \
                    and 1 <= page <= 9999:
                out += "/p%d" % page
            return out
    return "/s/%s/board" % sid


def subject_dir(subject, base=None):
    """The subject record `subject` names when it is exactly an existing
    `courses/<X>`, `projects/<X>` or `media/<X>` directory of the Atlas at
    `base`; else None. What a document's `subject` must be before anything
    reads there."""
    if not isinstance(subject, str) or "\\" in subject or "\0" in subject:
        return None
    subject = subjects.canonical(subject, base)
    bits = subject.split("/")
    if len(bits) != 2 or bits[0] not in dict(subjects.DIRS) \
            or bits[1] in ("", ".", ".."):
        return None
    found = subjects.find(subject, base)
    if not found or found["id"] != subject or not os.path.isdir(found["root"]):
        return None
    return found


def doc_home(rec, doc, base=None):
    """The subject session `rec` reads `doc` in: "" for its own (a session's
    upload is always its own), the id `doc.subject` names when that is
    another existing subject (`subject_dir`), None when it names none."""
    subject = doc.get("subject") if isinstance(doc, dict) else None
    if not subject or subject == rec.get("subject") \
            or str(doc.get("id") or "").startswith(UPLOAD_DOC):
        return ""
    return subject if subject_dir(subject, base) else None


class NotReadable(LookupError):
    """A document asked for in a subject that is none, or that does not hold
    it; the message says which."""


def reading(repo, ident, subject=None):
    """The Repo session `repo` reads document `ident` through: its own, or
    one over the subject the document is in, sharing the session's
    directory. `subject` is the subject the board names (`?subject=`); None
    takes the subject the session's stored `doc` names when it is `ident`.
    Another subject than the session's must be an existing subject
    (`subject_dir`) whose library holds `ident`, else `NotReadable`. A
    sessionless Repo is already its subject's, and an upload the session's."""
    if not getattr(repo, "stored", False):
        return repo
    ident = str(ident or "")
    if not DOC_ID.match(ident) or ident.startswith(UPLOAD_DOC):
        return repo
    state = repo.state()
    if subject is None:
        doc = state.get("doc")
        if isinstance(doc, dict) and doc.get("id") == ident:
            subject = doc.get("subject")
    if not subject or subject == state.get("subject"):
        return repo
    found = subject_dir(subject, repo.atlas)
    if not found:
        raise NotReadable("no such subject")
    home = course_repo.Repo(found["root"], repo.session, create=False)
    from .course import library                        # local: a cycle
    target, _name = library.readable(home, ident)
    root = os.path.realpath(found["root"])
    if not target or not os.path.realpath(target).startswith(root + os.sep):
        raise NotReadable("%s holds no document by that name" % subject)
    return home


def resumed(rec, base=None):
    """`rec` with the document it resumes. A stored `doc` stands. With none,
    the newest PDF a `[filed]` line names that is still in its subject's
    library becomes `doc`, `{id, page, name, subject}`, and is saved with
    the line's time as `filed_seen`; only a newer line backfills again."""
    if not isinstance(rec, dict) or isinstance(rec.get("doc"), dict):
        return rec
    where = path(rec.get("id"), base)
    if not where:
        return rec
    try:
        after = float(rec.get(FILED_SEEN) or 0)
    except (TypeError, ValueError):
        after = 0.0
    got = _filed_pdf(where, base, after)
    if not got:
        return rec
    at, doc = got
    fresh = course_repo._read_json(os.path.join(where, course_repo.SESSION_JSON))
    if not fresh or isinstance(fresh.get("doc"), dict):
        return fresh or rec
    fresh.update(doc=doc, filed_seen=at)
    _save(where, fresh)
    return fresh


def _filed_pdf(where, base, after):
    """`(t, doc)` for the newest `[filed]` line of the session at `where`,
    newer than `after`, whose PDF is still in its subject's library; else
    None. The subject comes from the line, never from the session's binding."""
    lines = []
    try:
        with open(os.path.join(where, "inbox", "messages.jsonl"), "r",
                  encoding="utf-8") as fh:
            for raw in fh:
                if '"filed"' not in raw:
                    continue
                try:
                    one = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(one, dict) or one.get("signal") != "filed":
                    continue
                at = one.get("t")
                if isinstance(at, bool) or not isinstance(at, (int, float)) \
                        or at <= after:
                    continue
                said = one.get("files")
                shown = said[0] if isinstance(said, list) and said else ""
                if not shown:
                    shown = str(one.get("text") or "").partition(" -> ")[2]
                if isinstance(shown, str) and shown.lower().endswith(".pdf"):
                    lines.append((at, shown.strip()))
    except (OSError, UnicodeDecodeError):
        return None
    from .course import library                        # local: a cycle
    for at, shown in sorted(lines, key=lambda one: one[0], reverse=True):
        bits = shown.replace("\\", "/").split("/")
        if len(bits) < 3 or any(b in ("", ".", "..") for b in bits):
            continue
        if any("\0" in b for b in bits):
            continue
        subject, rel = "/".join(bits[:2]), "/".join(bits[2:])
        subject = subjects.canonical(subject, base)
        found = subjects.find(subject, base)
        if not found or found["id"] != subject:
            continue
        home = os.path.realpath(found["root"])
        full = os.path.realpath(os.path.join(home, *bits[2:]))
        if not full.startswith(home + os.sep) or not os.path.isfile(full):
            continue
        ident = library.ident_map(home).get(full)
        if not ident or not DOC_ID.match(ident):
            continue
        return at, {"id": ident, "page": _inked_page(home, ident),
                    "name": os.path.basename(rel), "subject": found["id"]}
    return None


def _inked_page(home, ident):
    """The page of document `ident` with the newest ink in the subject at
    `home`, or None."""
    best, page = 0.0, None
    folder = os.path.join(home, INK)
    for name, key, ext in _ink_of(folder, ident):
        if ext != ".json":
            continue
        try:
            at = os.path.getmtime(os.path.join(folder, name))
        except OSError:
            continue
        if at > best:
            best, page = at, int(key.rsplit("/p", 1)[1])
    return page


def slate_pages(sid, base=None):
    """The page pictures of session `sid`'s slate with ink on them, in page
    order: what a canvas files and hands to the tutor."""
    from .lesson import slate as lesson_slate               # local: heavy
    where = _need(sid, base)

    class _At(object):
        slate = os.path.join(where, "slate")
    out = []
    for page in lesson_slate.read_slate_pages(_At):
        png = os.path.join(_At.slate, "page-%02d.png" % page["page"])
        if page.get("strokes") and os.path.isfile(png):
            out.append(png)
    return out


# ---------------------------------------------------------------------------
# a canvas: its pages filed, and handed to the tutor
# ---------------------------------------------------------------------------
CANVAS_HAND = "handwritten"
CANVAS_NOTES = "notes.md"


def _page_link(n):
    return "![page %d](%s/page-%02d.png)" % (n, CANVAS_HAND, n)


def _page_links(text):
    """notes.md's image lines as `[(page, start, end)]`: each page's section
    runs from its image line to the next image line, or to the end."""
    found = [(int(m.group(1)), m.start()) for m in _PAGE_LINE.finditer(text)]
    return [(n, at, found[i + 1][1] if i + 1 < len(found) else len(text))
            for i, (n, at) in enumerate(found)]


_PAGE_LINE = re.compile(r"^!\[page (\d+)\]\(%s/page-\d+\.png\)[ \t]*$"
                        % CANVAS_HAND, re.M)


def _canvas_dir(root, held_, subject, sid):
    """The filed directory session.json `canvas` names, relative to `root`,
    when it is still this session's: `docs/<slug>` exactly, for this
    subject, its doc.json listing `sid`. Else None."""
    from . import artifacts                              # local: artifacts imports this
    rel = held_.get("dir") if held_.get("subject") == subject else None
    parts = str(rel or "").split("/")
    if not (len(parts) == 2 and parts[0] == artifacts.DOCS
            and artifacts.SLUG_RE.match(parts[1])):
        return None
    doc = artifacts.read(os.path.join(root, *parts)) or {}
    listed = doc.get("sessions") if isinstance(doc.get("sessions"), list) else []
    return rel if sid in listed else None


def file_canvas(sid, base=None):
    """File canvas `sid`'s inked pages into its bound subject:
    `<subject>/docs/<slug>/handwritten/page-NN.png`, each the picture the
    canvas saved (drawn at the send cap), beside a `notes.md` with one image
    link per page and a `doc.json` naming the session (`artifacts.create`).
    `<slug>` is the title's, kept in session.json `canvas` so a second filing
    -- every bind and every End files it -- writes into the same directory,
    used only while its doc.json lists this session. Pictures are written
    over; notes.md keeps what was written under them and gains a link for a
    page it lacks. A page erased since the last filing loses its picture and
    its section of notes.md, from its image line to the next. Nothing is
    committed here: End's `_kept` commits the directory, a removed page
    included. The directory relative to the subject, or None for an unbound
    canvas, or one with no ink and nothing filed. Refused for a session that
    is not a canvas."""
    from . import artifacts                              # local: artifacts imports this
    base = base or subjects.root()
    base = _store_base(sid, base)
    where = _need(sid, base)
    rec = get(sid, base)
    if rec.get("view") != "slate":
        raise Refused("session %s is not a canvas" % sid)
    found0 = _find_subject(rec.get("subject"), base, base) \
        if rec.get("subject") else None
    tree = _write_tree(sid, base) if found0 else _branch_root(sid, base)
    found = _find_subject(rec.get("subject"), base, tree) \
        if rec.get("subject") else None
    if not found and found0 and os.path.realpath(tree) == os.path.realpath(base):
        found = found0
    if not found:
        return None
    pngs = []
    for png in slate_pages(sid, base):
        m = re.search(r"page-(\d+)\.png\Z", png)
        if m:
            pngs.append((int(m.group(1)), png))
    root = found["root"]
    held_ = rec.get("canvas") if isinstance(rec.get("canvas"), dict) else {}
    rel = _canvas_dir(root, held_, found["id"], sid)
    if not pngs and not rel:
        return None
    if not rel:
        title = rec.get("title") or "Canvas %s" % rec.get("opened", "")[:10]
        art = artifacts.create(root, title, sid, source=CANVAS_NOTES)
        rel = art["rel"]
        rec["canvas"] = {"subject": found["id"], "dir": rel}
        _save(where, rec)
    d = os.path.join(root, *rel.split("/"))
    hand = os.path.join(d, CANVAS_HAND)
    os.makedirs(hand, exist_ok=True)
    inked = set(n for n, _png in pngs)
    for n, png in pngs:
        shutil.copyfile(png, os.path.join(hand, "page-%02d.png" % n))
    for name in os.listdir(hand):
        m = re.match(r"page-(\d+)\.png\Z", name)
        if m and int(m.group(1)) not in inked:
            os.remove(os.path.join(hand, name))
    notes = os.path.join(d, CANVAS_NOTES)
    try:
        with open(notes, "r", encoding="utf-8") as fh:
            text = was = fh.read()
    except OSError:
        text = was = None
    if text is None:
        text = "# %s\n" % (rec.get("title") or "Canvas")
    for n, at, end in reversed(_page_links(text)):
        if n not in inked:
            text = text[:at] + text[end:]
    missing = [n for n, _png in pngs if _page_link(n) not in text]
    if missing or text != was:
        text = text.rstrip("\n") + "\n"
        for n in missing:
            text += "\n%s\n" % _page_link(n)
        with open(notes, "w", encoding="utf-8") as fh:
            fh.write(text)
    return rel


def canvas_line(pages):
    """The waking `[canvas]` line's text for `pages`, in page order."""
    listed = "\n".join("    page %d: %s" % (i, p) for i, p in enumerate(pages, start=1))
    return ("[canvas] They handed you their canvas: %d page%s written with no "
            "tutor, in this order. Open every picture and read all of it before "
            "you answer, then teach from what is on it: answer a question it "
            "asks, check working it shows, and say what it leaves open.\n%s"
            % (len(pages), "" if len(pages) == 1 else "s", listed))


def give(sid, base=None, now=None):
    """Hand canvas `sid` to the tutor: reopened first when it has ended, then
    one transcript turn and one waking `[canvas]` line naming every inked
    page in order (`slate_pages`). `(record, pages)`; the caller queues the
    turn. Refused for a session that is not a canvas, or one with no ink."""
    from .lesson import turns as lesson_turns               # local: heavy
    base = base or subjects.root()
    with held(sid, base):
        where = _need(sid, base)
        rec = get(sid, base)
        if rec.get("view") != "slate":
            raise Refused("only a canvas is handed to the tutor whole")
        pages = slate_pages(sid, base)
        if not pages:
            raise Refused("nothing is written on this canvas yet")
        if rec.get("ended"):
            rec = reopen(sid, base)
        now = time.time() if now is None else now
        rec["given"] = time.strftime(WHEN, time.localtime(now))
        _save(where, rec)
        repo_ = repo(sid, base)
        tid = lesson_turns.next_turn_id(repo_)
        record = {"id": tid, "rev": lesson_turns.turn_revision(repo_, tid),
                  "kind": "text", "answers": None, "t": now,
                  "iso": time.strftime(WHEN, time.localtime(now)),
                  "from": "student",
                  "text": "Here is my canvas (%d page%s)." % (
                      len(pages), "" if len(pages) == 1 else "s"),
                  "signal": "canvas", "read": False}
        lesson_turns.write_turn(repo_, record)
        with open(repo_.messages_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(dict(record, text=canvas_line(pages),
                                     pages=pages)) + "\n")
        return rec, pages


def show(rec):
    """session.json as the CLI prints it."""
    return json.dumps(rec, indent=2)


def summary(rec, base=None):
    """What the home screen shows beyond session.json: `{last_card: {id,
    title} or None, new_cards}`, `new_cards` counted after `seen`. Only the
    newest card's file is opened."""
    from .lesson import cards as lesson_cards               # local: heavy
    out = {"last_card": None, "new_cards": 0}
    where = path(rec.get("id"), base)
    if not where:
        return out
    folder = os.path.join(where, "cards")
    try:
        names = sorted(n for n in os.listdir(folder)
                       if lesson_cards.CARD_RE.match(n))
    except OSError:
        return out
    try:
        seen = float(rec.get("seen") or 0)
    except (TypeError, ValueError):
        seen = 0.0
    fresh = 0
    for name in names:
        try:
            if os.stat(os.path.join(folder, name)).st_mtime > seen:
                fresh += 1
        except OSError:
            continue
    out["new_cards"] = fresh
    if names:
        last = names[-1]
        title = ""
        try:
            with open(os.path.join(folder, last), "r", encoding="utf-8") as fh:
                meta, _ = lesson_cards.parse_front_matter(fh.read(2000))
            title = (meta.get("title") or "").strip()[:120]
        except (OSError, ValueError, UnicodeDecodeError):
            title = ""
        out["last_card"] = {"id": last[:4], "title": title}
    return out
