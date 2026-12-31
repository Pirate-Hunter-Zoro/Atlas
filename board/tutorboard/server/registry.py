"""The sessions this server is serving: a Repo and a Hub per session, made on
first use and dropped after IDLE_SECONDS without an SSE client.

    Registry(atlas).get(sid)      the Entry for `sid`, or None
    Registry(atlas).subject(id)   a sessionless Repo over a subject, for the
                                  unprefixed subject routes (`?subject=`)
    Registry(atlas).atlas_repo()  a sessionless Repo over the Atlas root, for
                                  the cross-subject routes
    Registry(atlas).sweep()       drop idle entries; `sweep_loop` runs it
    runner_route(subject, line)   hand a line to the tutor of another subject

A sessionless Repo has no session directory (`sessions/.none`, never matched
by `sessions.ID_RE`): document ink goes to its root's `.ink/`, and anything
that would write a card, turn or inbox line refuses or uses `runner_route`.
An entry's Repo roots at the bound subject (or the Atlas root); `get`
re-reads it each request, so a bind swaps the Repo while the Hub and its
stream survive.
"""

import json
import os
import threading
import time

from .. import sessions, subjects
from ..course import repo as course_repo
from ..lesson import turns
from .hub import Hub
from .tikz import TikzWorker

IDLE_SECONDS = 600.0
SWEEP_SECONDS = 30.0


class Entry(object):
    def __init__(self, sid, repo, hub, worker):
        self.sid = sid
        self.repo = repo
        self.hub = hub
        self.worker = worker
        self.touched = time.monotonic()

    def stop(self):
        self.hub.stop()
        self.worker.stop()


class Registry(object):
    def __init__(self, atlas, start=True):
        self.atlas = os.path.abspath(atlas)
        self.entries = {}
        self.last_warnings = {}
        self.warnings_of = {}
        self._warned = set()
        self.recent_warnings = {}
        self.lock = threading.Lock()
        # False in a test that drives `Hub.tick` itself.
        self.start = start

    def get(self, sid):
        """The Entry serving session `sid`, made on first use; None when
        there is no such session (a bad id, or deleted since)."""
        where = sessions.path(sid, self.atlas)
        with self.lock:
            entry = self.entries.get(sid)
            if not where:
                if entry:
                    del self.entries[sid]
                    entry.stop()
                    self._warned.discard(sid)
                    self.warnings_of.pop(sid, None)
                return None
            if entry is None:
                if not (sessions.get(sid, self.atlas) or {}).get("ended"):
                    # Opening an open session from the app: main is brought
                    # up to date first, then its branch worktree is made or
                    # reused. A refresh that fails says why and the branch is
                    # still made from local main; nothing stops the session
                    # from opening.
                    try:
                        from .handler import _log          # local: a cycle
                    except ImportError:
                        _log = None
                    try:
                        said = []
                        got = sessions.open_session(sid, self.atlas,
                                                    refresh=True,
                                                    say=said.append)
                        reasons = []
                        if isinstance(got, dict):
                            reasons = list(got.get("warnings") or [])
                        spoke = set(said)
                        for line in reasons:
                            if line and line not in spoke:
                                said.append(line)
                                spoke.add(line)
                        if _log is not None:
                            for line in said:
                                if line:
                                    _log("session %s: %s" % (sid, line))
                        # Surface the warnings to the app too: the session
                        # still opens on local main, and its reply names why
                        # the refresh or the branch failed.
                        import time as _time
                        said = [x for x in said if x
                                and "not a git repository" not in x]
                        if said:
                            self._note_warning(sid, said)
                    except (OSError, ValueError) as exc:
                        why = str(exc)
                        if "not a git repository" not in why:
                            # A fixture directory that is not a checkout: no
                            # refresh failed, so there is no warning to paint.
                            self._note_warning(sid, [why])
                entry = self._make(sid, where)
                self.entries[sid] = entry
            else:
                # A bound session's Repo roots at its subject in its branch
                # worktree when it has one; an unbound one at the worktree
                # root, as before. Either way the same Repo.root comparison
                # rebuilds it after a bind, a branch made, or End's cleanup.
                root = course_repo.stored_root(where)
                if os.path.realpath(root) != os.path.realpath(entry.repo.root):
                    repo = course_repo.Repo(root, session=where)
                    _unify_ink(repo)
                    entry.repo = repo
                    entry.hub.repo = repo
                    entry.worker.repo = repo
                    entry.worker.dirty.set()
            entry.touched = time.monotonic()
            return entry

    def _note_warning(self, sid, said):
        """Keep what opening session `sid` warned about: one request's reply
        carries it (`handler._scope` reads `warnings_of` and pops `last_warnings`
        on the request that made the entry), never a later page twice."""
        said = [str(x) for x in said if x]
        if not said:
            return
        self.last_warnings[sid] = said
        if sid not in self._warned:
            self._warned.add(sid)
            self.warnings_of[sid] = said

    def _make(self, sid, where):
        from ..runner import service as runner
        if runner.RUNNER is not None:
            # This server's runner is the tutor on every session it serves.
            try:
                runner.RUNNER.attach(where)
            except Exception:                                # noqa: BLE001
                pass
        repo = course_repo.Repo(course_repo.stored_root(where), session=where)
        _unify_ink(repo)
        worker = TikzWorker(repo)
        hub = Hub(repo, worker)
        if self.start:
            worker.start()
            try:
                hub.tick()
            except Exception:                                # noqa: BLE001
                hub.payload = "{}"
            threading.Thread(target=hub.poll_loop, daemon=True).start()
        return Entry(sid, repo, hub, worker)

    def loaded(self):
        """The ids being served now."""
        return sorted(self.entries)

    def sweep(self, now=None):
        """Drop every entry with no SSE client that nothing has asked for in
        IDLE_SECONDS. Returns the ids dropped."""
        now = time.monotonic() if now is None else now
        gone = []
        with self.lock:
            for sid, entry in list(self.entries.items()):
                if entry.hub.clients:
                    entry.touched = now
                    continue
                if now - entry.touched >= IDLE_SECONDS:
                    del self.entries[sid]
                    entry.stop()
                    gone.append(sid)
        return gone

    def sweep_loop(self):
        while True:
            time.sleep(SWEEP_SECONDS)
            try:
                self.sweep()
            except Exception:                                # noqa: BLE001
                pass

    # -- the unprefixed routes ---------------------------------------------
    def sessionless(self, root):
        """A Repo over `root` with no session: reads, and document ink in
        `<root>/.ink/`. Nothing it is handed may write a session."""
        return sessionless(root, self.atlas)

    def subject(self, ident):
        """A sessionless Repo over the subject `ident` names, or None when it
        names none. An ask from it reaches a session through `runner_route`.

        A session's filed material (a canvas page, an upload) lives on the
        session's branch worktree until End; when main lacks it and one open
        session has it on its branch, this reads that branch's copy."""
        found = subjects.find(ident, self.atlas) if ident else None
        if not found:
            return None
        root = found["root"]
        from .. import sessionbranch                       # local: a cycle
        if sessionbranch.base_for_path(root):
            return self.sessionless(root)
        # A session's filed material (a canvas page, an upload, its ink) lives
        # on its session branch worktree until End; the main checkout lacks it
        # while it is open. Read the branch's copy whenever its owner session
        # is open, so a page opened from anywhere sees what the session filed.
        rel = os.path.relpath(root, self.atlas)
        for rec in sessions.all(self.atlas):
            if rec.get("ended") or rec.get("subject") != found["id"]:
                continue
            ws = sessionbranch.workspace(rec["id"], self.atlas)
            if not ws:
                continue
            branch_sub = os.path.join(ws["root"], rel)
            if os.path.isdir(branch_sub):
                return self.sessionless(branch_sub)
        return self.sessionless(root)

    def atlas_repo(self):
        """A sessionless Repo over the Atlas root, for the cross-subject routes."""
        return self.sessionless(self.atlas)


# The session directory of a sessionless Repo. Never created by a write: a
# route handed one refuses card ink, turns and inbox lines.
NONE = course_repo.NONE


def sessionless(root, atlas):
    repo = course_repo.sessionless(root, atlas)
    repo.doc_ink = os.path.join(repo.root, sessions.INK)
    # The one TikZ cache every session shares (`server/tikz.py`).
    repo.tikz = os.path.join(sessions.store(atlas), ".tikz")
    repo.atlas = os.path.abspath(atlas)
    return repo


def _unify_ink(repo):
    """A session's Repo reads document ink from its own branch worktree's
    subject `.ink/` and from the subject's `.ink/` in the main checkout when
    those are different: a page opened from the start screen, the library or
    another surface finds the session's ink and the main checkout's alike,
    under one document id. Only that Repo's answer changes (an attribute
    `ink_dirs` on it; every other Repo, and `ink_dir`, stays as it was)."""
    try:
        base = getattr(repo, "atlas", None)
        if not base or not getattr(repo, "subject", None):
            return
        main_sub = os.path.join(base, *str(repo.subject).split("/"))
        if os.path.realpath(main_sub) == os.path.realpath(repo.root):
            return
        own = course_repo.ink_dirs(repo)
        extra = os.path.join(os.path.realpath(main_sub), sessions.INK)
        if os.path.realpath(extra) in [os.path.realpath(x) for x in own]:
            return
        repo.ink_dirs = lambda: own + [extra]
    except (OSError, ValueError, ImportError):
        pass


def is_sessionless(repo):
    """Was `repo` made by `sessionless`, i.e. is there no session to write?"""
    return bool(getattr(repo, "sessionless", False))


def base_of(repo):
    """The Atlas root `repo` belongs to: a stored or sessionless Repo knows
    it; any other answers `subjects.root()`."""
    return getattr(repo, "atlas", None) or subjects.root()


def subject_of(repo):
    """The id of the subject `repo` is rooted at, or "" (the Atlas root)."""
    found = subjects.find(repo.root, base_of(repo))
    return found["id"] if found else ""


def newest_open(atlas, subject):
    """The id of the newest open session bound to `subject`, or ""."""
    for rec in sessions.all(atlas):
        if rec.get("subject") == subject and not rec.get("ended"):
            return rec.get("id") or ""
    return ""


def open_bound(atlas, subject, title):
    """A new session bound to `subject`; its id. `sessions.new` made the
    session's branch worktree; the saved Repo is re-rooted on that worktree's
    subject. The warnings `sessions.new` spoke (the refresh failed, or the
    branch was not made: the session opens on local main anyway) are kept on
    `open_bound.last_warnings` and said through the log, so a caller can
    surface them."""
    said = []
    rec = sessions.new(title, base=atlas, say=said.append)
    open_bound.last_warnings = [x for x in said if x]
    where = sessions.path(rec["id"], atlas)
    course_repo.Repo(course_repo.stored_root(where), session=where,
                     create=False).set_state(subject=subject)
    return rec["id"]


open_bound.last_warnings = []


# ---------------------------------------------------------------------------
# the one way into another subject's tutor
# ---------------------------------------------------------------------------
def runner_route(subject, line, base=None, ask="", turn=False, before=None, wake=True):
    """Hand `line` to the tutor of `subject` and queue a turn: the only way a
    route asks another subject for work. It goes to the newest open session
    bound to `subject`, else a new one titled `<subject name>: <ask>`.

    `line` is text or a record (`id` defaults to the next turn id).
    `before(repo, id)` runs once the session is chosen, before any write;
    a dict it returns merges into the record. `turn` also writes the record
    into the transcript; `wake` False queues no turn. Returns {"session",
    "repo", "id", "record"}; LookupError when `subject` names none.
    """
    from ..runner import service as runner
    base = os.path.abspath(base or subjects.root())
    found = subjects.find(subject, base) if subject else None
    if not found:
        raise LookupError("no subject %r" % (subject,))
    sid = newest_open(base, found["id"])
    warning = []
    if not sid:
        title = "%s: %s" % (found["name"], (ask or "an ask").strip()[:80])
        sid = open_bound(base, found["id"], title)
        warning = [str(x) for x in getattr(open_bound, "last_warnings", [])
                   if x]
        if warning:
            import sys as _sys
            for line in warning:
                _sys.stderr.write("session %s: %s\n" % (sid, line))
    repo = sessions.repo(sid, base)
    rec = dict(line) if isinstance(line, dict) else {"text": str(line or "")}
    tid = rec.get("id") or turns.next_turn_id(repo)
    now = time.time()
    record = {"id": tid, "rev": 0, "kind": "text", "answers": None, "t": now,
              "iso": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)),
              "from": "student", "text": "", "signal": None, "read": False}
    record.update(rec)
    record["id"] = tid
    if before:
        more = before(repo, tid)
        if isinstance(more, dict):
            record.update(more)
            record["id"] = tid
    if turn:
        record["rev"] = turns.turn_revision(repo, tid)
        turns.write_turn(repo, record)
    os.makedirs(repo.inbox, exist_ok=True)
    with open(repo.messages_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")
    if wake:
        runner.wake(repo)
    out = {"session": sid, "repo": repo, "id": tid, "record": record}
    if warning:
        out["warning"] = "; ".join(warning)[:400]
    return out
