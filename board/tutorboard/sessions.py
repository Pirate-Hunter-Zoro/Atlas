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
    coding()          {id: code} for every session with `code` set
    file(id, upload)  move an upload into the bound subject, ink and all
    file_canvas(id)   a canvas's inked pages into the bound subject's
                      `docs/<slug>/`, beside a notes.md and a doc.json
    give(id)          hand a canvas to the tutor: one waking `[canvas]` line
    all(), get(id), path(id), repo(id)

A session is Mac-only and ignored (`/sessions/`; the audit refuses any path
under it) and persists until `end`. session.json = {id, title, subject,
mode, opened, ended, writeup, problem, seen, code, view, doc, hidden?,
sent_late?, canvas?, given?, transcribe?};
`subject` is a subject id or null, `writeup` a source path from the Atlas
root or null, `problem` the label of the write-up's problem on their screen
or null,
times local `YYYY-MM-DD HH:MM:SS`. `sent_late`, the subject id, is set when
a session taught bound to nothing is sent at or after its End, and cleared
once its wrap-up has written it up there. `code` is the coding session as the Mac last
heard it ({ref, sha, paths, step, subject, prev, seen, at}); while set,
`gitops.commit` refuses the held paths on main and `board push` goes to the
ref. A canvas (`view: slate`) records where its pages are filed as `canvas`
({subject, dir}), when it was last handed to the tutor as `given`, and
whether its End asked for a transcript as `transcribe`. `doc` is the document on
the glass, `{id, page, name, subject?}`, or null; `subject` names the subject the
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
import threading
import time
import urllib.parse

from . import gitops, paths, subjects
from .course import repo as course_repo

STORE = "sessions"
ID_RE = re.compile(r"^\d{8}-\d{6}(?:-\d+)?$")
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
    """`<Atlas root>/sessions`."""
    return os.path.join(base or subjects.root(), STORE)


def path(sid, base=None):
    """The directory of session `sid`, or None when there is no such session."""
    sid = str(sid or "").strip()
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


def _save(where, rec):
    course_repo._write_json(os.path.join(where, course_repo.SESSION_JSON), rec)


# How a session is shown: the board, or the full slate of a notes canvas,
# whose End has the tutor transcribe its pages into notes.md.
VIEWS = ("board", "slate")


def new(title=None, base=None, now=None, view="board"):
    """Create a session and return its session.json. The id is the local
    second (`-2`, ... on a clash); `os.mkdir` claims it, so two callers never
    share one. `view` is one of VIEWS."""
    if view not in VIEWS:
        raise Refused("a session's view is board or slate, not %r" % (view,))
    now = time.time() if now is None else now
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
    return rec


def _artifacts(base, subject, sid):
    """The directories of the subject's artifacts whose doc.json lists this
    session -- new ones under `docs/` and ones placed in place -- relative to
    the Atlas root."""
    from . import artifacts                              # local: artifacts imports this
    return ["%s/%s" % (subject, a["rel"])
            for a in artifacts.for_session(os.path.join(base, subject), sid)]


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


def _settle(base, subject, sid):
    """Write out every feedback round on the artifacts listing this session
    -- the note's `## What was changed`, the round's `after` copy -- which
    the library otherwise writes only when it is next read. The rounds stay
    on disk, out of End's commit. A failure costs that round's account,
    never End."""
    from . import artifacts                              # local: artifacts imports this
    from .course import library
    root = os.path.join(base, subject)
    repo = course_repo.sessionless(root, base)
    try:
        # By directory, not id: a `docs/<slug>/` artifact whose slug a walked
        # document already took has another id in the library.
        rels = set(a["rel"] for a in artifacts.for_session(root, sid))
        # Uncached: End must not leave the library a stale listing to serve.
        docs = [d for d in library._documents(os.path.realpath(root))
                if d.get("artifact") in rels] if rels else []
    except Exception:                                        # noqa: BLE001
        return
    for doc in docs:
        library._settle(repo, doc)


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


def end(sid, base=None, now=None):
    """End session `sid`: set `ended`, then commit the bound subject's
    TUTOR.md and every artifact listing the session (`_kept`), its feedback
    settled on disk first (`_settle`), and push (`gitops.push(board=True)`: main
    only, and not past a commit of the owner's), recording the outcome in the
    session's `push.json` for the board's banner. `(record, ok,
    said)`: `ok` is the commit's; a push that failed is in `said`. Ending
    again keeps the time and retries the commit and the push. Every path writes
    `push.json`, so a failed End never leaves the last success to paint."""
    base = base or subjects.root()
    where = _need(sid, base)
    rec = get(sid, base)
    if not rec.get("ended"):
        now = time.time() if now is None else now
        rec["ended"] = time.strftime(WHEN, time.localtime(now))
        _save(where, rec)
    found = subjects.find(rec.get("subject"), base) if rec.get("subject") else None
    if not found:
        said = ("ended; the session is bound to no subject, so nothing was "
                "committed")
        _remember_push(where, True, rec.get("subject"), said)
        return rec, True, said
    subject = found["id"]
    rec = _filed(rec["id"], base, rec)
    keep = []
    if os.path.isfile(os.path.join(base, subject, "TUTOR.md")):
        keep.append("%s/TUTOR.md" % subject)
    _settle(base, subject, rec["id"])
    keep += _kept(base, subject, rec["id"])
    if not keep:
        said = "ended; nothing of %s to commit" % subject
        _remember_push(where, True, subject, said)
        return rec, True, said
    ok, said = gitops.commit(base, keep, "%s: session %s ended" % (subject, rec["id"]))
    if not ok:
        _remember_push(where, False, subject, said)
        return rec, ok, said
    # Pushed at once, so a laptop's `board code --end` meanwhile never leaves
    # main diverged here; a failed push leaves the commit, and the sync
    # thread merges and pushes once origin moves. A board push: main only,
    # and never a commit of the owner's not pushed yet.
    _pushed, pushed = gitops.push(base, board=True)
    said = "%s\n%s" % (said, pushed)
    _remember_push(where, bool(ok and _pushed), subject, said)
    return rec, ok, said


def reopen(sid, base=None):
    """Clear `ended`. A coding step for an ended session reopens it."""
    where = _need(sid, base)
    rec = get(sid, base)
    if rec.get("ended"):
        rec["ended"] = None
        _save(where, rec)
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
    """Move session `sid` to `<trash>/<stamp>/<id>` and return that path."""
    where = _need(sid, base)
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
    where = _need(sid, base)
    found = subjects.find(subject, base) if subject else None
    if not found:
        raise Refused("no subject %r: name one of courses/<name> or "
                      "projects/<name>, or make it with --create" % subject)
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
    that fails leaves the pages in the session, and End files them again."""
    if rec.get("view") != "slate":
        return rec
    try:
        file_canvas(sid, base=base)
    except (Refused, OSError, ValueError):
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
    found = subjects.find(subject, base) if subject else None
    if not found:
        raise Refused("no subject %r: name one of courses/<name> or "
                      "projects/<name>" % subject)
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
    not: a coding session on a laptop outlives the Mac session's End."""
    out = {}
    for rec in all(base):
        code = rec.get("code")
        if isinstance(code, dict) and code.get("ref") and rec.get("id"):
            out[rec["id"]] = code
    return out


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
    where = _need(sid, base)
    rec = get(sid, base)
    found = subjects.find(rec.get("subject"), base) if rec.get("subject") else None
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
        # session; `.ink/` first, so it wins a key held in both.
        for folder in (ink, notes):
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
    `courses/<X>` or `projects/<X>` directory of the Atlas at `base`; else
    None. What a document's `subject` must be before anything reads there."""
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
    order: what a notes canvas's End has the tutor transcribe."""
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
    where = _need(sid, base)
    rec = get(sid, base)
    if rec.get("view") != "slate":
        raise Refused("session %s is not a canvas" % sid)
    found = subjects.find(rec.get("subject"), base) if rec.get("subject") else None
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
