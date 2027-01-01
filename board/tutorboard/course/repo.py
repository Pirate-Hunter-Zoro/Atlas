"""A workspace on disk, its session directory, and the paths inside it.

Every path the board reads or writes during a lesson hangs off a Repo, so a
layout change happens here only. A Repo is always handed its session
directory; a stored session (`sessions/<id>/` with session.json) has its
state in session.json and its root at the bound subject, or the Atlas root
while unbound.
"""

import json
import os
import re
import threading

from .. import platforms


# The session a CLI process bound (`resolve`), for code holding only a root.
_BOUND = {}


def session_dir(root):
    """The session directory `resolve` bound for the workspace at `root` in
    this process, else None. A path inside a session's branch worktree is
    bound to that session too."""
    real = os.path.realpath(root)
    said = _BOUND.get(real)
    if said:
        return said
    # A caller naming a file in the session's branch worktree (`<worktree>/
    # <subject>/TUTOR.md`) rather than the subject root: the main checkout's
    # `sessions/<id>/` for that worktree holds the session.
    try:
        from .. import sessionbranch                        # local: a cycle
        inner = sessionbranch.base_for_path(real)
    except (OSError, ValueError):
        inner = None
    if not inner:
        return None
    sid = os.path.basename(inner)
    atlas = sessionbranch._main_of(inner)
    cand = os.path.join(atlas, "sessions", sid)
    return cand if is_stored(cand) else None


def session_path(root, *parts):
    """A path inside the session directory bound for the workspace at
    `root`, else None."""
    said = session_dir(root)
    return os.path.join(said, *parts) if said else None


SESSION_JSON = "session.json"

# The keys every session.json carries; `set_state` writes None into these as
# null rather than dropping them.
SESSION_KEYS = ("id", "title", "subject", "mode", "opened", "ended", "writeup",
                "problem", "seen", "code", "view", "doc")


def is_stored(session):
    """Is `session` a stored session, `sessions/<id>/` with its session.json?"""
    return os.path.isfile(os.path.join(session, SESSION_JSON))


def session_state(root):
    """The state of the session bound to `root`: what `Repo.state()` says,
    and always a dict; {} where no session is bound."""
    where = session_dir(root)
    if not where:
        return {}
    said = Repo(root, where, create=False).state()
    return said if isinstance(said, dict) else {}


def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def _write_json(path, data):
    """Whole or not at all: a reader never sees half a file."""
    tmp = "%s.tmp-%d-%d" % (path, os.getpid(), threading.get_ident())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


def _is_set_source(rel):
    """Is `rel`, relative to a subject root, where a write-up lives: a
    homework set, or a session's own `docs/<slug>/*.tex`?"""
    from fnmatch import fnmatch
    from . import homework                                   # local: light
    rel = rel.replace(os.sep, "/")
    return any(fnmatch(rel, pat.replace(os.sep, "/")) for pat in homework.PINNABLE)


# ---------------------------------------------------------------------------
# where a mark's record lives
# ---------------------------------------------------------------------------
DOC_KEY = "doc/"


def ink_dir(repo, key):
    """The directory holding the ink of annotation `key`: a card's in the
    session (`repo.notes`), a document page's (`doc/...`) in `repo.doc_ink`
    when the repo has one: a session's branch worktree keeps its document
    ink in its own tree's subject `.ink/`, never the main checkout's."""
    if str(key or "").startswith(DOC_KEY):
        return getattr(repo, "doc_ink", None) or repo.notes
    return repo.notes


def ink_dirs(repo):
    """Every directory `ink_dir` can answer for `repo`, session first. A
    session's branch worktree reads the subject's `.ink/` in the main
    checkout too: ink drawn there while bound before the branch, or by
    another session, is the same subject's."""
    out = [repo.notes]
    doc = getattr(repo, "doc_ink", None)
    if doc and doc != repo.notes:
        out.append(doc)
    # A session's branch worktree root `.ink/`: a file filed there while the
    # session was unbound (a canvas, a subject the session made) keeps its
    # ink there, and the reader finds it by the document's stable id.
    try:
        from .. import sessionbranch                    # local: a cycle
        wroot = sessionbranch.base_for_path(getattr(repo, "root", "") or "")
        if wroot:
            top_ink = os.path.join(wroot, INK_DIR)
            if os.path.realpath(top_ink) not in [os.path.realpath(x) for x in out]:
                out.append(top_ink)
    except (OSError, ValueError):
        pass
    return out


INK_DIR = ".ink"


def ink_records(repo, suffix=".json"):
    """`(dir, name)` of every ink file ending in `suffix`, from the session
    for cards and `doc_ink` for document pages."""
    out = []
    for where in ink_dirs(repo):
        try:
            names = sorted(os.listdir(where))
        except OSError:
            continue
        out += [(where, n) for n in names if n.endswith(suffix)]
    return out


# ---------------------------------------------------------------------------
# which workspace a command runs in
# ---------------------------------------------------------------------------
class NoWorkspace(SystemExit):
    """Raised instead of answering with the Atlas root or with no session
    where one is needed; uncaught, the CLI exits 1 having created nothing."""


# A sessionless Repo's session directory: never created.
NONE = ".none"


# This checkout's root: the parent of `board/`, from this file's own path.
ATLAS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.realpath(__file__)))))


def is_atlas_root(d):
    """Is `d` the root of an Atlas checkout, this one or another?"""
    real = os.path.realpath(d)
    return real == ATLAS or os.path.isfile(os.path.join(real, "board", "bin", "board"))


def _marked(d):
    return (os.path.exists(os.path.join(d, ".git"))
            or os.path.isfile(os.path.join(d, "tutorboard.json"))
            or os.path.isfile(os.path.join(d, "AI_INSTRUCTIONS.md")))


def nearest(start=None):
    """The nearest ancestor of `start` (default: the cwd) that is a workspace,
    or None. The Atlas root is never one: the walk stops there."""
    d = os.path.abspath(start or os.getcwd())
    while True:
        if is_atlas_root(d):
            return None
        if _marked(d):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def find_repo(start=None):
    """The workspace a command run in `start` (default: the cwd) is about.

    The nearest ancestor holding .git, tutorboard.json or AI_INSTRUCTIONS.md;
    with none, `start` itself. Never the Atlas root: from there, or from
    anywhere whose walk reaches it first, NoWorkspace is raised.
    """
    start = os.path.abspath(start or os.getcwd())
    found = nearest(start)
    if found:
        return found
    if is_atlas_root(start) or any(is_atlas_root(a) for a in _ancestors(start)):
        raise NoWorkspace(
            "%s is not a workspace: run this inside a course, project or media subject, pass "
            "--repo, or set TUTORBOARD_SESSION" % start)
    return start


def _ancestors(d):
    while True:
        parent = os.path.dirname(d)
        if parent == d:
            return
        yield parent
        d = parent


def resolve(root=None, create=True, need_session=True):
    """The Repo a CLI command works on.

    With `TUTORBOARD_SESSION`, that session over `root`, else the nearest
    workspace above the cwd, else the Atlas root. Without it, a command
    needing a session raises NoWorkspace; others get `sessionless`.
    """
    said = os.environ.get("TUTORBOARD_SESSION")
    if said:
        session = os.path.abspath(platforms.expanduser(said))
        # A session directory or a path inside its branch worktree both name
        # the session; `session` stays the Atlas root's `sessions/<id>/`.
        inner = None
        try:
            from .. import sessionbranch                    # local: a cycle
            inner = sessionbranch.base_for_path(session)
        except (OSError, ValueError):
            inner = None
        if inner:
            sid = os.path.basename(inner)
            atlas = sessionbranch._main_of(inner)
            cand = os.path.join(atlas, "sessions", sid)
            if is_stored(cand):
                session = cand
        if root:
            where = os.path.abspath(root)
        elif is_stored(session):
            from .. import sessionbranch                    # local: a cycle
            where = stored_root(session)
            # An existing open session with no branch gets one on its next
            # command that works on it, from local main (no network).
            if not _read_json(session).get("ended"):
                from .. import sessionbranch                # local: a cycle
                atlas = _tree_atlas(session)
                sid = os.path.basename(os.path.abspath(session))
                if sessionbranch._valid(sid) and sessionbranch.gitops.git_here(atlas) \
                        and sessionbranch._main_exists(atlas):
                    # Fail closed: an open session whose branch cannot be made
                    # refuses, never working in the main checkout.
                    ws = sessionbranch.ensure(sid, atlas, strict=True)
                    if ws:
                        where = stored_root(session)
        else:
            where = nearest() or ATLAS
        _BOUND.clear()
        _BOUND[os.path.realpath(where)] = session
        return Repo(where, session=session, create=create)
    if need_session:
        raise NoWorkspace(
            "this command works on a session, and none is named: it runs "
            "inside a tutor turn, or with TUTORBOARD_SESSION set to "
            "sessions/<id>")
    return sessionless(find_repo(root))


def sessionless(root, atlas=None):
    """A Repo over `root` with no session; its session directory
    `<atlas>/sessions/.none` is never created, so writes fail loudly."""
    repo = Repo(root, os.path.join(atlas or ATLAS, "sessions", NONE),
                create=False)
    repo.sessionless = True
    return repo


def _atlas_of(session):
    """The main checkout root whose `sessions/<id>/` directory is `session`
    (the session store always lives in the main checkout, never inside a
    session's branch worktree). A path inside a worktree folds back to that
    checkout; anything else is two directories above the session dir."""
    said = os.path.abspath(session)
    try:
        from .. import sessionbranch                    # local: light here
        inner = sessionbranch.base_for_path(said)
    except (OSError, ValueError):
        inner = None
    if inner:
        return sessionbranch._main_of(inner)
    return os.path.dirname(os.path.dirname(said))


def _tree_atlas(session):
    """The Atlas root holding `sessions/` for a stored session directory."""
    return _atlas_of(session)


def _branch_base(session, atlas):
    """The session's host-local branch worktree root when it has one, else
    None. Only a session under `atlas` (`<atlas>/sessions/<id>/`) has one;
    a directory elsewhere (a copied or synthetic session) has none."""
    from .. import sessionbranch                        # local: a cycle
    sid = os.path.basename(os.path.abspath(session))
    if not sessionbranch._valid(sid):
        return None
    ws = sessionbranch.workspace(sid, os.path.abspath(atlas))
    if not ws:
        return None
    # Only a session under this Atlas (`<atlas>/sessions/<id>/`) names its
    # branch: a copied or synthetic session directory elsewhere does not.
    parent = os.path.dirname(os.path.abspath(session))
    want = os.path.join(os.path.abspath(atlas), "sessions")
    if parent != want and os.path.realpath(parent) != os.path.realpath(want):
        return None
    return ws["root"]


def stored_root(session):
    """The root a stored session works in: its bound subject's directory in
    the session's branch worktree when it has one (else in the Atlas root),
    or the worktree root (else the Atlas root) while it is unbound."""
    atlas = _tree_atlas(session)
    base = _branch_base(session, atlas) or atlas
    subject = _read_json(os.path.join(session, SESSION_JSON)).get("subject")
    if subject:
        from .. import subjects                             # local: light here
        subject = subjects.canonical(subject, atlas)
        where = os.path.abspath(os.path.join(base, str(subject)))
        inside = os.path.relpath(os.path.realpath(where), os.path.realpath(base))
        if os.path.isdir(where) and not inside.startswith(".."):
            return where
    return base


# ---------------------------------------------------------------------------
# repository paths
# ---------------------------------------------------------------------------
class Repo:
    """`create` makes every directory the board writes into; False makes none,
    and `ensure_dirs(cli=True)` makes the set a CLI command writes into."""

    sessionless = False

    def __init__(self, root, session, create=True):
        if not session:
            raise ValueError("a Repo needs its session directory")
        self.root = os.path.abspath(root)
        self.session = os.path.abspath(session)
        # A branch worktree's root given through a symlinked parent (macOS
        # /var -> /private/var) is the worktree's real path, as
        # `sessionbranch.workspace` reports it: one Repo.root per session.
        try:
            from .. import sessionbranch                # local: light
            inner = sessionbranch.base_for_path(self.root)
        except (OSError, ValueError):
            inner = None
        self.branch_tree = os.path.realpath(self.root) if inner else None
        if inner:
            self.root = os.path.realpath(self.root)
        # macOS hands back `/private/var/...` for `/var/...`: the session
        # directory keeps the path the caller named it by when it is a
        # stored session, so its Atlas root and `sessions/<id>/` are where
        # the caller put them.
        if not is_stored(session):
            named = os.path.abspath(session)
            if is_stored(os.path.realpath(named)):
                session = os.path.realpath(named)
        self.session = os.path.abspath(session)
        # The Atlas root and the bound subject id on real paths too, so a
        # comparison between one Repo's root and another's (`==`, `same_dir`)
        # never turns on macOS's /var against /private/var.
        self._real_root = os.path.realpath(self.root)
        # A stored session (`sessions/<id>/`) rather than a workspace's live/.
        self.stored = is_stored(self.session)
        # The Atlas root holding `sessions/`, for a stored session.
        self.atlas = _tree_atlas(self.session) if self.stored else None
        if self.atlas:
            self.atlas = os.path.realpath(self.atlas)
        # The stored session's bound subject id (its write-ups and session.json
        # paths are relative to the Atlas root, the files in the branch root).
        # Mapped forward through `subjects.canonical`, like `stored_root` and
        # `Repo.state`, so a pre-rename subject still matches its write-up.
        self.subject = None
        if self.stored:
            subject = _read_json(os.path.join(self.session, SESSION_JSON)).get(
                "subject")
            if subject:
                from .. import subjects                     # local: light here
                subject = subjects.canonical(str(subject).strip().rstrip("/"),
                                             self.atlas)
            self.subject = str(subject).strip().rstrip("/") if subject else None
        # The legacy name for the session directory.
        self.live = self.session
        self.cards = os.path.join(self.live, "cards")
        self.inbox = os.path.join(self.live, "inbox")
        self.uploads = (os.path.join(self.live, "uploads") if self.stored
                        else os.path.join(self.inbox, "uploads"))
        # Compiled TikZ, keyed by source and subject macros (`server/tikz.py`).
        self.tikz = (os.path.join(os.path.dirname(self.session), ".tikz")
                     if self.stored else os.path.join(self.live, "tikzcache"))
        self.archive = os.path.join(self.live, "archive")
        self.slate = os.path.join(self.live, "slate")
        # What was handed in, frozen: the slate is written over.
        self.answers = os.path.join(self.live, "answers")
        # Ink on cards, per card: the anchor that survives reflow.
        self.notes = os.path.join(self.live, "annotations")
        # Typed answers drafted per question, kept across input switches.
        self.text = os.path.join(self.live, "text")
        # Document-page ink of a bound session lives in the subject's ignored
        # `.ink/`, shared by its sessions; elsewhere it stays in `notes`.
        self.doc_ink = None
        if self.stored and os.path.realpath(self.root) != os.path.realpath(self.atlas):
            self.doc_ink = os.path.join(self.root, ".ink")
        if create:
            self.ensure_dirs()

    # Re-asserted on every call, not only at startup: a pull can remove an
    # emptied tracked directory under a running board, and every write there
    # would then 500. `cli=True` skips `annotations` and `text`, which only a
    # board creates.
    def ensure_dirs(self, cli=False):
        dirs = [self.live, self.cards, self.inbox, self.uploads, self.tikz,
                self.slate, self.answers]
        # A stored session has no archive: only End ends it.
        if not self.stored:
            dirs.append(self.archive)
        if not cli:
            dirs += [self.notes, self.text]
        for d in dirs:
            os.makedirs(d, exist_ok=True)

    def path(self, *parts):
        return os.path.join(self.live, *parts)

    def info(self):
        """The running board's record, `.board.json`, or None."""
        try:
            with open(self.path(".board.json"), "r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            return None

    def set_state(self, **kw):
        """Merge `kw` into the state file; a None value clears its key. In a
        stored session `hw` is written as `writeup` (relative to the Atlas
        root), and the always-present keys are nulled, not dropped."""
        if self.stored:
            return self._set_session(kw)
        s = self.state()
        for k, v in kw.items():
            if v is None:
                s.pop(k, None)
            else:
                s[k] = v
        with open(self.state_path, "w", encoding="utf-8") as fh:
            json.dump(s, fh, indent=2)
        return s

    def _set_session(self, kw):
        s = _read_json(self.state_path)
        for k, v in kw.items():
            if k == "hw":
                k, v = "writeup", self._writeup_for(v)
            if v is None and k not in SESSION_KEYS:
                s.pop(k, None)
            else:
                s[k] = v
        _write_json(self.state_path, s)
        return self.state()

    def _writeup_for(self, hw):
        """A legacy `hw` value -- a set's path under the root, or its name --
        as session.json's `writeup`: that source relative to the Atlas root.
        The file is in `self.root` (a branch worktree's subject, or main's),
        so the subject id leads the Atlas-relative path."""
        if not hw:
            return None
        hw = str(hw)
        if not hw.endswith(".tex"):
            from . import homework                           # local: light
            for one in homework.sets(self.root):
                if one["name"] == hw:
                    hw = one["rel"]
                    break
        full = os.path.abspath(os.path.join(self.root, hw))
        rel = os.path.relpath(full, self.atlas).replace(os.sep, "/")
        if rel.startswith(".."):
            sub = self.subject or ""
            if sub:
                try:
                    inside = os.path.relpath(full, self.root).replace(os.sep, "/")
                except ValueError:
                    inside = hw
                if not inside.startswith(".."):
                    return "%s/%s" % (sub.rstrip("/"), inside.lstrip("/"))
        return rel

    def card_names(self):
        return sorted(n for n in os.listdir(self.cards) if re.match(r"^\d{4}[-_.]", n))

    def next_index(self):
        names = self.card_names()
        return (int(names[-1][:4]) + 1) if names else 1

    @property
    def state_path(self):
        return os.path.join(self.live, SESSION_JSON if self.stored else "state.json")

    @property
    def messages_path(self):
        return os.path.join(self.inbox, "messages.jsonl")

    @property
    def turns_path(self):
        return os.path.join(self.live, "turns.jsonl")

    def state(self):
        """The session's state: a stored session's session.json, plus the
        legacy `hw` key derived from `writeup` for `board writeup`."""
        if not self.stored:
            try:
                with open(self.state_path, "r", encoding="utf-8") as fh:
                    return json.load(fh)
            except Exception:
                return {}
        s = _read_json(self.state_path)
        said = s.get("writeup")
        if said:
            from .. import subjects                         # local: light here
            said = s["writeup"] = subjects.canonical_path(said, self.atlas)
        if said and not s.get("hw"):
            # `writeup` is relative to the Atlas root (`courses/X/docs/...`);
            # the file itself lives under this Repo's root, which is the
            # branch worktree's subject when the session has a branch.
            full = os.path.join(self.atlas, str(said))
            rel = os.path.relpath(full, self.root)
            if rel.startswith(".."):
                sub = self.subject or ""
                if sub and (str(said) == sub or str(said).startswith(sub + "/")):
                    inside = str(said)[len(sub):].lstrip("/")
                    if inside and _is_set_source(inside):
                        rel = inside
            if not rel.startswith("..") and _is_set_source(rel):
                s["hw"] = rel
        return s
