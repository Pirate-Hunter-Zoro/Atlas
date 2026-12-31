"""Host-local session branches: one git worktree per open board session.

    branch_name(sid)        'session/<sid>', only for a sessions.ID_RE id
    worktree_path(sid, base)
                            <state>/session-worktrees/<hash of the main checkout>/<sid>
    base_for_path(path)     the worktree root a path inside one is under, or None
    workspace(sid, base)    the worktree of session `sid` if it exists
    open(sid, base)         bring main up to date, then create or reuse the branch
    ensure(sid, base)       give an existing open session its branch, from local main
    reopen(sid, base)       reuse the branch, or refresh main and make a fresh one
    tree_root / repo_root / turn_root
                            what a Repo of the session is rooted at
    commit / save / settle  commits on the branch worktree, ledgered, never pushed
    finish(sid, base)       End: settle, merge main and origin into the branch,
                            merge the branch into main, push main, delete the branch
    discard(sid, base)      drop the worktree and the branch
    health_lines(atlas)     every open session whose last End failed
    record_push(...)        sessions/<id>/push.json
    repo_lock(base)         one End or refresh at a time, per repository

The main checkout stays on main, serving the iPad, while every session works
in its own worktree on `session/<sid>`, outside the tree (host-local). A
clean End fast-forwards main to the branch tip and removes the worktree and
branch; a conflict, a failed push or anything unsafe leaves main as it was
and keeps the branch for the next End to retry.

All git plumbing that uses `merge`, `worktree`, `checkout`, `branch -D` or
`abort` lives here and in `sessionresolve.py`, never in `gitops.py` or
`sync.py`.

The constraint: a branch ref or worktree path is built only from a
`sessions.ID_RE`-validated id, never from a title, subject or model text.
"""

import contextlib
import errno
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import time

from . import gitops, paths, worktree

# The built-in, by name: this module defines `open` (the session's branch
# worktree) below, and a function here would shadow it.
_open = __builtins__["open"] if isinstance(__builtins__, dict) \
    else __builtins__.open

BRANCH_PREFIX = "session/"
ID_RE = re.compile(r"\A\d{8}-\d{6}(?:-\d+)?\Z")
MAIN = "main"
ORIGIN = "origin"
UPSTREAM = "upstream"
REMOTES = (ORIGIN, UPSTREAM)
WORKTREES = "session-worktrees"
LOCK = "repo.lock"
WHEN = "%Y-%m-%d %H:%M:%S"

_ENV = {"GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "/bin/false"}


class Refused(ValueError):
    """A session branch operation that cannot be done as asked; says why."""


# Read-only git answers (`rev-parse`, `symbolic-ref`) that a running turn
# asks for over and over -- the Repo, the turn's root and the turn's cwd all
# resolve the same worktree on one /say. Each is a subprocess (a few ms on
# this machine), and /say must reach the assistant within 300 ms, so an
# answer is remembered for a moment: a session branch's ref does not move
# mid-answer, and any write here (`_forget`) drops what was remembered.
_CACHE = {}
_CACHE_TTL = 2.0
_CACHE_ARGS = (("rev-parse", "--show-toplevel"), ("rev-parse", "--git-dir"),
               ("rev-parse", "--git-common-dir"), ("symbolic-ref",))


def _forget(root=None):
    """Drop remembered git answers (all of them, or one directory's)."""
    if root is None:
        _CACHE.clear()
        return
    real = os.path.realpath(str(root))
    for key in [k for k in _CACHE if k[0] == real]:
        _CACHE.pop(key, None)


def _git(root, *args, **kw):
    """`(code, output)` of one git command in `root`, stderr folded in.
    Never raises: a timeout is 124, a missing git 127."""
    env = dict(os.environ, **_ENV)
    env.update(kw.get("env") or {})
    cacheable = not kw.get("env") and args and (
        (len(args) >= 2 and args[:2] in _CACHE_ARGS)
        or (args[0] == "symbolic-ref" and "--quiet" in args))
    key = None
    if cacheable:
        key = (os.path.realpath(str(root)),) + tuple(args)
        got = _CACHE.get(key)
        if got is not None and got[0] > time.time():
            return got[1], got[2]
    try:
        p = subprocess.run(["git"] + list(args), cwd=root, env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=kw.get("timeout", gitops.LOCAL_TIMEOUT))
    except subprocess.TimeoutExpired:
        out = (124, "git %s timed out" % args[0])
    except OSError as exc:
        out = (127, str(exc))
    else:
        out = (p.returncode, p.stdout.decode("utf-8", "replace").strip())
    if key is not None:
        _CACHE[key] = (time.time() + _CACHE_TTL, out[0], out[1])
    elif not _read_only(args):
        _forget(root)
    return out


def _read_only(args):
    """Is this git command one that never changes a ref or an index?"""
    if not args:
        return True
    if args[0] in ("rev-parse", "symbolic-ref", "ls-files", "status",
                   "diff", "log", "show", "merge-base", "rev-list",
                   "cat-file", "hash-object", "check-ignore", "ls-remote",
                   "remote", "config", "for-each-ref", "describe",
                   "rev-list", "blame", "grep", "name-rev", "shortlog"):
        return True
    if args[0] == "worktree" and len(args) > 1 and args[1] == "list":
        return True
    return False


def _valid(sid):
    return isinstance(sid, str) and bool(ID_RE.match(sid))


def branch_name(sid):
    """`session/<sid>` for a session id that matches `ID_RE`, else `Refused`."""
    if not _valid(sid):
        raise Refused("%r is not a session id" % (sid,))
    return BRANCH_PREFIX + sid


def is_session_branch(branch):
    """Is `branch` one of the board's session branches, `session/<id>`?"""
    said = str(branch or "")
    if not said.startswith(BRANCH_PREFIX):
        return False
    return _valid(said[len(BRANCH_PREFIX):])


def is_workspace_top(root):
    """Is `root` the top of a session's branch worktree?"""
    return base_for_path(root) is not None and os.path.realpath(root) == \
        os.path.realpath(base_for_path(root) or "")


def _branch(sid):
    """Session `sid`'s validated branch name, or None for a bad id."""
    return branch_name(sid) if _valid(sid) else None


# ---------------------------------------------------------------------------
# where the worktrees live, and which repository they belong to
# ---------------------------------------------------------------------------
def state_dir():
    """This machine's state directory, where session worktrees and locks live."""
    return os.environ.get("BOARD_STATE_DIR") or paths.STATE_DIR


def worktrees_root():
    """The parent of every session worktree."""
    return os.path.join(state_dir(), WORKTREES)


def _main_of(base):
    """The main checkout root of the repository `base` is in: `base` itself,
    asked of git (a linked worktree answers its main checkout), or `base`
    where git cannot say."""
    base = os.path.abspath(base)
    code, out = _git(base, "rev-parse", "--show-toplevel", "--git-dir",
                     "--git-common-dir", timeout=10)
    if code != 0 or not out:
        return base
    lines = out.splitlines()
    if len(lines) < 3:
        return base
    top = os.path.realpath(lines[0])
    gd = os.path.realpath(os.path.join(top, lines[1].strip()))
    cd = os.path.realpath(os.path.join(top, lines[2].strip()))
    if gd != cd and os.path.basename(cd) == ".git":
        # A linked worktree. The main checkout holds the common dir as .git.
        cand = os.path.dirname(cd)
        if os.path.isdir(cand):
            return cand
    if gd == cd and os.path.basename(gd) == ".git":
        # The main checkout itself: its toplevel is the checkout.
        return top
    # A linked worktree whose common dir is not named `.git` (a bare
    # repository, or an unusual layout): the first worktree of the repo is
    # the main checkout when it is not this one.
    code2, listed = _git(top, "worktree", "list", "--porcelain", timeout=10)
    if code2 == 0 and listed:
        firsts = [l[len("worktree "):].strip() for l in listed.splitlines()
                  if l.startswith("worktree ")]
        if firsts and os.path.realpath(firsts[0]) != top:
            return os.path.realpath(firsts[0])
    return top


def worktree_path(sid, base):
    """The worktree path of session `sid` in the repository at `base`, outside
    the tree. Built only from the validated id and a hash of the main checkout."""
    branch_name(sid)                 # validates; never from anything else
    main = os.path.realpath(_main_of(base))
    tag = hashlib.sha1(main.encode("utf-8")).hexdigest()[:12]
    return os.path.join(worktrees_root(), tag, sid)


def base_for_path(path):
    """The worktree root the path is under (itself included), or None when it
    is not inside a session worktree."""
    if not path:
        return None
    try:
        real = os.path.realpath(path)
    except OSError:
        return None
    root = os.path.realpath(worktrees_root())
    # Resolve the whole path, not only its existing tail: a caller holding
    # a not-yet-real `realpath` of a missing worktree path still matches.
    real = os.path.realpath(path)
    if not (real == root or real.startswith(root + os.sep)):
        return None
    rest = real[len(root) + 1:].split(os.sep) if real != root else []
    if len(rest) < 2 or not rest[0]:
        return None
    cand = os.path.join(root, rest[0], rest[1])
    return cand


def _git_here(root, *args, **kw):
    code, out = _git(root, *args, **kw)
    return code, out


def _branch_exists(base, name):
    code, _ = _git(base, "rev-parse", "--verify", "--quiet",
                   "refs/heads/%s" % name)
    return code == 0


def _main_exists(base):
    return _branch_exists(base, MAIN)


def _on_main(base):
    code, out = _git(base, "symbolic-ref", "--quiet", "--short", "HEAD")
    return code == 0 and out == MAIN


def _totally(base, *args, **kw):
    return _git(base, *args, **kw)


def _worktree_registered(base, path):
    """Is `path` a worktree registered in `base`'s repository, checked out on
    some branch?"""
    code, out = _git(base, "worktree", "list", "--porcelain")
    if code != 0:
        return False
    want = os.path.realpath(path) if os.path.exists(path) else path
    for line in out.splitlines():
        if line.startswith("worktree "):
            one = line[len("worktree "):].strip()
            try:
                one = os.path.realpath(one) if os.path.exists(one) else one
            except OSError:
                pass
            if one == want:
                return True
    return False


def _worktree_list(base):
    """`[(path, branch or None, head)]` of every worktree of `base`'s repo."""
    code, out = _git(base, "worktree", "list", "--porcelain")
    out_list, cur = [], {}
    if code != 0:
        return out_list
    for line in out.splitlines():
        if not line.strip():
            if cur:
                out_list.append(cur)
                cur = {}
            continue
        key, _, val = line.partition(" ")
        if key == "worktree":
            cur["path"] = val
        elif key == "branch":
            cur["branch"] = val[len("refs/heads/"):] if val.startswith(
                "refs/heads/") else val
        elif key == "HEAD":
            cur["head"] = val
        elif key == "detached":
            cur["detached"] = True
    if cur:
        out_list.append(cur)
    return out_list


def workspace(sid, base):
    """The session's branch worktree when it exists and is checked out on
    `session/<sid>`: `{sid, base, branch, path, root, git}`; else None."""
    if not _valid(sid):
        return None
    name = branch_name(sid)
    path = worktree_path(sid, base)
    real = os.path.realpath(path)
    if not (os.path.isdir(real) and os.path.exists(os.path.join(real, ".git"))):
        # The registered worktree may live under a different state dir
        # (a caller changed BOARD_STATE_DIR): ask git for the worktree on
        # this branch.
        real = _registered_worktree(base, name) or real
    if not (os.path.isdir(real) and os.path.exists(os.path.join(real, ".git"))):
        return None
    code, branch = _git(real, "symbolic-ref", "--quiet", "--short", "HEAD",
                        timeout=10)
    if code != 0 or branch != name:
        return None
    main = _main_of(base)
    return {"sid": sid, "base": os.path.realpath(main), "branch": name,
            "path": real, "root": real, "git": True}


def _registered_worktree(base, name):
    """The existing directory of the worktree checked out on branch `name`
    (refs/heads/<name>) in the repository `base`, or None."""
    main = _main_of(base)
    code, out = _git(main, "worktree", "list", "--porcelain", timeout=20)
    if code != 0 or not out:
        return None
    want = "branch refs/heads/%s" % name
    path = None
    for line in out.splitlines():
        line = line.rstrip("\r")
        if line.startswith("worktree "):
            path = line[len("worktree "):]
        elif line.strip() == want and path:
            real = os.path.realpath(path)
            if os.path.isdir(real):
                return real
    return None


def sid_for_top(root):
    """The session id whose branch worktree `root` is the top of, or None."""
    ws = _ws_for_top(root)
    return ws["sid"] if ws else None


def _ws_for_top(root):
    if not root:
        return None
    top = os.path.realpath(root)
    inner = base_for_path(top)
    if not inner or os.path.realpath(inner) != top:
        return None
    if not _valid(os.path.basename(top)):
        return None
    code, branch = _git(top, "symbolic-ref", "--quiet", "--short", "HEAD",
                        timeout=10)
    if code != 0 or branch != branch_name(os.path.basename(top)):
        return None
    return {"sid": os.path.basename(top), "branch": branch, "path": top}


def _current_branch(root):
    code, out = _git(root, "symbolic-ref", "--quiet", "--short", "HEAD",
                     timeout=10)
    return out if code == 0 else ""


def session_branch_at(root):
    """If `root` is inside a session branch worktree, `(sid, branch)`, else
    None. A root under a session worktree resolves to its worktree top."""
    inner = base_for_path(root)
    if not inner:
        return None
    top = inner
    if not _is_worktree(path=top):
        return None
    sid = os.path.basename(top)
    if not _valid(sid):
        return None
    branch = _current_branch(top)
    if branch != branch_name(sid):
        return None
    return sid, branch


def _is_worktree(path):
    try:
        return os.path.isdir(path) and os.path.exists(
            os.path.join(path, ".git"))
    except OSError:
        return False


# Ignored files a session branch starts with: the subject data that is not
# tracked (filed materials, drawn ink, PDFs and readings), so an open session
# on this machine keeps what the main checkout already has.
_IGNORED_MAX = 8192
_IGNORED_BYTES_MAX = 2 * 1024 * 1024 * 1024
_IGNORED_TIME = 20.0


def _ignored_files(root):
    """The ignored files of checkout `root` (`.ink/`, `materials/`, PDFs,
    readings), relative to it, newest first, capped: the ones copied into a
    new session worktree so a session on this machine sees what main has.
    `(paths, total_bytes)`; `([], 0)` outside git or with none ignored."""
    code, out = _git(root, "ls-files", "--others", "--ignored",
                     "--exclude-standard", "-z")
    if code != 0 or not out:
        return [], 0
    names = sorted(set(p for p in out.split("\0") if p))
    names = [p for p in names if p != "sessions" and not p.startswith("sessions/")]
    if not names:
        return [], 0
    # A file `main` holds untracked (not a session's own material) is not
    # copied into a new branch; the session starts with the tracked tree.
    code, untracked = _git(root, "ls-files", "--others", "--exclude-standard",
                           "-z")
    have_untracked = set(p for p in (untracked or "").split("\0") if p) \
        if code == 0 else set()
    got = []
    for rel in names:
        if rel in have_untracked:
            continue
        # The session store (`sessions/`, five hundred files or more of state
        # on a real checkout) is shared: every session reads it in the main
        # checkout, and no worktree needs a copy.
        if rel == "sessions" or rel.startswith("sessions/"):
            continue
        full = os.path.join(root, rel)
        try:
            st = os.lstat(full)
        except OSError:
            continue
        if not os.path.isfile(full) or os.path.islink(full):
            continue
        got.append((st.st_size, st.st_mtime, rel))
    got.sort(key=lambda g: (-g[1], g[2]))
    if len(got) > _IGNORED_MAX:
        got = got[:_IGNORED_MAX]
    files = [rel for _size, _at, rel in got][::-1]
    return files, sum(size for size, _at, _rel in got)


def _copy_ignored_into(root, base, say=None, deadline=None):
    """Copy `base`'s ignored files into the new session worktree `root`:
    the subject data a session on this machine already holds (materials,
    ink, PDFs, readings). One already in the worktree with the same size and
    mtime is left alone; never overwrites the worktree's own copy. Returns
    the number of files copied; stops early when out of time."""
    files, total = _ignored_files(base)
    if total > _IGNORED_BYTES_MAX:
        if say is not None:
            say("not copied into the session worktree: %d ignored files in "
                "main are over the copy limit; the session sees a subject's "
                "tracked files only" % len(files))
        return 0
    done = 0
    for rel in files:
        if deadline is not None and time.time() > deadline:
            if say is not None:
                say("not copied into the session worktree: %d of %d ignored "
                    "files in main ran over the copy time" % (
                        len(files) - done, len(files)))
            return done
        src = os.path.join(base, rel)
        dst = os.path.join(root, rel)
        try:
            if os.path.lexists(dst):
                sst, dst_st = os.stat(src), os.stat(dst)
                if dst_st.st_size == sst.st_size and \
                        dst_st.st_mtime == sst.st_mtime:
                    continue
                if not os.path.isfile(dst):
                    continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            done += 1
        except OSError:
            continue
    return done


def _main_checkout(base):
    """The main checkout root of `base`'s repository when `base` is a linked
    worktree, else None (a session worktree's own parent is never seeded)."""
    inner = base_for_path(base)
    if inner:
        return None
    base = os.path.abspath(base)
    code, out = _git(base, "rev-parse", "--show-toplevel", "--git-dir",
                     "--git-common-dir", timeout=10)
    if code != 0 or not out:
        return None
    lines = out.splitlines()
    if len(lines) < 3:
        return None
    top = os.path.realpath(lines[0])
    gd = os.path.realpath(os.path.join(top, lines[1].strip()))
    cd = os.path.realpath(os.path.join(top, lines[2].strip()))
    if gd != cd and os.path.basename(cd) == ".git":
        cand = os.path.dirname(cd)
        return cand if os.path.isdir(cand) and cand != top else None
    return None


# ---------------------------------------------------------------------------
# the per-repository lock: one End or refresh at a time
# ---------------------------------------------------------------------------
@contextlib.contextmanager
def repo_lock(base):
    """Hold an exclusive lock for the repository at `base`, under the state
    dir. Re-entrant within a process? No: one flock per call, so nested
    callers must not nest; the public functions are written not to."""
    main = os.path.realpath(_main_of(base))
    tag = hashlib.sha1(main.encode("utf-8")).hexdigest()[:12]
    folder = os.path.join(state_dir(), "locks")
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        pass
    path = os.path.join(folder, "repo-%s.lock" % tag)
    handle = _open(path, "a+")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


# ---------------------------------------------------------------------------
# bringing main up to date before opening, and creating the branch
# ---------------------------------------------------------------------------
def _origin_name(base):
    code, out = _git(base, "remote")
    if code != 0:
        return []
    return [x.strip() for x in out.splitlines() if x.strip()]


def refresh_main(base, say=None, timeout=60):
    """Bring the main checkout at `base` up to date, guarded: `gitops.pull`
    (origin), then, when the checkout also has `upstream`, a fetch and the
    guarded `gitops.merge_in` from `upstream/main`. Never fails a session;
    `{ok, said, reasons, changed}` with each reason a sentence."""
    said, reasons = [], []
    if say is not None:
        def tell(msg):
            if msg and msg.strip():
                said.append(msg.strip())
                say(msg.strip())
    else:
        def tell(msg):
            if msg and msg.strip():
                said.append(msg.strip())
    base = os.path.abspath(base)
    if not gitops.git_here(base):
        return {"ok": False, "said": said,
                "reasons": ["not a git repository"], "changed": False}
    if not _on_main(base):
        # Another branch is checked out here (the owner's): pull would move
        # it, so main is not refreshed and the branch is made from local
        # main's ref anyway. The reason is said; the session still opens.
        code, now = _git(base, "symbolic-ref", "--quiet", "--short", "HEAD")
        why = ("main is not the checked-out branch here (%s is), so main was "
               "not refreshed" % (now if code == 0 and now else "detached HEAD"))
        reasons.append(why)
        tell(why)
        return {"ok": False, "said": said, "reasons": reasons, "changed": False}
    busy = worktree.busy_reason(base)
    if busy:
        why = busy
        reasons.append(why)
        if say is not None:
            say("  main was not refreshed: %s" % why)
        return {"ok": False, "said": said or [why], "reasons": reasons,
                "changed": False}
    _, before = _git(base, "rev-parse", "HEAD")
    got = gitops.pull(base, quiet=True, timeout=timeout, say=tell)
    if got is False:
        reasons.append("; ".join(said) if said else "pull was refused")
    remotes = _origin_name(base)
    if UPSTREAM in remotes:
        code, out = _git(base, "fetch", "--quiet", UPSTREAM, MAIN,
                         timeout=timeout)
        if code != 0:
            why = "could not fetch upstream/main: %s" % gitops.why(out)
            reasons.append(why)
            if say is not None:
                say("  " + why)
        else:
            code, sha = _git(base, "rev-parse", "--verify", "--quiet",
                             "refs/remotes/upstream/main")
            if code == 0 and sha:
                _, pre = _git(base, "rev-parse", "--verify", "--quiet", "HEAD")
                ok, why = gitops.merge_in(base, sha, "upstream/main",
                                          timeout=timeout)
                if not ok:
                    reasons.append(why)
                    if say is not None:
                        say("  upstream/main not merged: %s" % why)
                elif "merged" in why:
                    # The merge commit is this refresh's, and the upstream
                    # commits it brings are not the owner's own work: ledger
                    # them so a board push (End, sync) may publish them.
                    _note_merge_and_merged(base, pre, sha)
                    if say is not None:
                        say("  " + why)
                    said.append(why)
    _, after = _git(base, "rev-parse", "HEAD")
    return {"ok": not reasons, "said": said, "reasons": reasons,
            "changed": bool(before != after)}


def _warned_new(warnings):
    return warnings


def _carry_pending_into_worktree(sid, main, root):
    """A branchless open session's uncommitted subject files in the main
    checkout move with it into the branch worktree just created from local
    main (any creation path: open, bind, tools add, End). Only the bound
    subject's non-owner pending files are carried; main's copy is put back to
    HEAD so a later merge lands cleanly. `[]` when there is nothing to carry."""
    import builtins as _builtins
    import json as _json
    import subprocess as _sp
    rec_path = os.path.join(main, "sessions", sid, "session.json")
    try:
        with _builtins.open(rec_path, "r", encoding="utf-8") as fh:
            rec = _json.load(fh)
    except (OSError, ValueError):
        return []
    if not isinstance(rec, dict) or rec.get("ended"):
        return []
    subject = str(rec.get("subject") or "")
    if not subject:
        return []
    from . import gitops                              # local: a cycle
    try:
        pending = gitops.pending(main)
    except (OSError, ValueError):
        return []
    moved = []
    for rel in pending:
        rel = str(rel or "").replace("\\", "/")
        if not (rel == subject or rel.startswith(subject + "/")):
            continue
        if _is_owner_file(rel):
            continue
        src = os.path.join(main, rel)
        dst = os.path.join(root, rel)
        try:
            if not os.path.isfile(src) or os.path.islink(src):
                continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
            with _builtins.open(src, "rb") as fh:
                was = fh.read()
            moved.append(rel)
            proc = _sp.run(["git", "show", "HEAD:" + rel], cwd=main,
                           stdout=_sp.PIPE, stderr=_sp.PIPE)
            if proc.returncode == 0:
                with _builtins.open(src, "rb") as fh:
                    if fh.read() == was:
                        with _builtins.open(src, "wb") as out:
                            out.write(proc.stdout)
            else:
                os.remove(src)
        except OSError:
            continue
    return moved


def _try_branch(sid, base, say=None):
    """Create the branch `session/<sid>` and its worktree from local main, or
    reuse an existing branch/worktree. Returns `(workspace, warnings)`."""
    name = branch_name(sid)
    base = os.path.abspath(base)
    main = _main_of(base)
    # One key for the repository whatever spelling the caller names it by
    # (macOS /var vs /private/var): a workspace at one spelling must be found
    # at the other.
    if not gitops.git_here(main):
        return None, ["not a git repository, so no session branch was made"]
    if not _main_exists(main):
        return None, ["no main branch yet, so no session branch was made"]
    base_ref = "refs/heads/%s" % MAIN
    path = worktree_path(sid, main)
    warnings = []
    ws = workspace(sid, main)
    if ws:
        return ws, warnings
    # A worktree that already exists for the branch (its `workspace` lookup
    # failed only on a spelling or a momentarily unreadable `.git`) is not
    # pruned or refused: clean up only when there is no branch of that name.
    # An existing worktree path on a different branch or detached: leave it.
    if os.path.exists(path) or _worktree_registered(main, path):
        if not _is_worktree(path):
            # A stale registration whose directory is gone: prune it.
            _git(main, "worktree", "prune", timeout=30)
        if os.path.exists(path) or _worktree_registered(main, path):
            if _is_worktree(path):
                # A real worktree of this repository on some branch: leave it.
                return None, ["a worktree already exists at %s on another "
                              "branch, so no session branch was made" % path]
            # Not this repository's worktree (a plain directory, a foreign
            # checkout): the branch's own worktree cannot be opened here.
            return None, ["could not create the worktree at %s: %s is in the "
                          "way, so no session branch was made"
                          % (path, path)]
    if os.path.exists(path) and not os.path.isdir(path):
        return None, ["a file is in the way of the worktree at %s, so no "
                      "session branch was made" % path]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    existed = _branch_exists(main, name)
    if existed:
        # Reusing a kept branch: its worktree is added at the branch tip and
        # the branch is moved onto current main's tip as well (the branch
        # keeps its own commits and starts from current main: End merges
        # main into it anyway, so no commit and no file is lost).
        code, out = _git(main, "worktree", "add", "--quiet", path, name,
                         timeout=60)
        if code != 0 and os.path.exists(path):
            # Half-made by a killed process: remove the directory and retry once.
            shutil.rmtree(path, ignore_errors=True)
            _git(main, "worktree", "prune", timeout=30)
            code, out = _git(main, "worktree", "add", "--quiet", path, name,
                             timeout=60)
        # A kept branch with its own commits is re-added as it is: End merges
        # main into it through its own checks and resolver, never here (a
        # raw merge would bypass the pre-commit hook and could advance the
        # branch past a refused End).
    else:
        code, out = _git(main, "worktree", "add", "--quiet", "-b", name, path,
                         base_ref, timeout=60)
        if code != 0 and os.path.exists(path):
            shutil.rmtree(path, ignore_errors=True)
            _git(main, "worktree", "prune", timeout=30)
            code, out = _git(main, "worktree", "add", "--quiet", "-b", name,
                             path, base_ref, timeout=60)
    if code != 0:
        return None, ["could not create branch %s: %s"
                      % (name, gitops.why(out))]
    ws = workspace(sid, main)
    if not ws:
        return None, ["branch %s was made but its worktree could not be opened"
                      % name]
    if not existed:
        _carry_pending_into_worktree(sid, main, ws["root"])
        _copy_ignored_into(ws["root"], main, say=say,
                           deadline=time.time() + _IGNORED_TIME)
    else:
        # A branch kept after a failed End (or one whose worktree was removed):
        # its worktree is re-added from the branch tip, and the ignored files
        # main holds (materials, ink, PDFs) are copied in again so the retry
        # sees the same subject; the branch's own ignored files were copied
        # to main by the failed End.
        _copy_ignored_into(ws["root"], main, say=say,
                           deadline=time.time() + _IGNORED_TIME)
    return ws, warnings


def _session_exists(sid, base):
    """Is session `sid` stored in the main checkout `base` holds?"""
    if not _valid(sid):
        return False
    main = _main_of(base)
    for cand in (main, os.path.abspath(base)):
        if os.path.isfile(os.path.join(cand, "sessions", sid, "session.json")):
            return True
    return False


def open(sid, base, refresh=True, say=None, create=True):
    """Open session `sid`'s branch: create or reuse its worktree, refreshing
    main first when asked. A refresh that fails is said and the branch is
    still made from local main. Always returns a dict: `{ok, workspace,
    warnings, said, branch, path, sid}`; `workspace` is None only when the
    repository is not git, the session does not exist, or the branch could
    not be made."""
    if not _valid(sid):
        return {"ok": False, "workspace": None, "warnings": [],
                "said": ["%r is not a session id" % (sid,)], "sid": None,
                "branch": None, "path": None}
    base = os.path.abspath(base)
    main = _main_of(base)
    if not _session_exists(sid, base):
        return {"ok": False, "workspace": None, "warnings": [],
                "said": ["no session %s here, so no branch was made" % sid],
                "sid": sid, "branch": None, "path": None}
    said, warnings = [], []
    if not create:
        ws = workspace(sid, main)
        return {"ok": bool(ws), "workspace": ws, "warnings": warnings,
                "said": said, "sid": sid, "branch": branch_name(sid),
                "path": worktree_path(sid, main)}
    try:
        with repo_lock(main):
            ws = workspace(sid, main)
            # An existing worktree is reused: its branch already starts from
            # the main it was made from, and refreshing main first would be
            # network work for a session that is already open. A kept branch
            # whose worktree is gone (a failed End) is re-added; refresh main
            # before a branch is made from it.
            if ws is None:
                if refresh:
                    got = refresh_main(main, say=say)
                    said += got["said"]
                    warnings += got["reasons"]
                ws, warns = _try_branch(sid, base, say=say)
                warnings += warns
    except OSError as exc:
        return {"ok": False, "workspace": None, "warnings": [str(exc)],
                "said": said, "sid": sid, "branch": branch_name(sid),
                "path": worktree_path(sid, main)}
    return {"ok": bool(ws), "workspace": ws, "warnings": warnings,
            "said": said, "sid": sid, "branch": branch_name(sid),
            "path": worktree_path(sid, main)}


def work_root(sid, base):
    """The tree a session's writes land in right now: its branch worktree
    when it has one, else the main checkout `base` (a session the board is
    not branching, or one whose branch the board has not made). Never makes
    a branch: the caller's `ensure` does, when it wants one."""
    ws = workspace(sid, base or os.environ.get("TUTORBOARD_COURSES") or "")
    return ws["root"] if ws else (base or os.environ.get("TUTORBOARD_COURSES")
                                  or "")


def ensure(sid, base, say=None, strict=False):
    """Give an existing open session its branch from local main, with no
    network. Reuses an existing worktree or branch. The workspace or None.

    `strict` refuses (raises `Refused`) when the branch cannot be made: a
    session-caused write must never fall back to the main checkout. A bad id
    always raises `Refused`."""
    if not _valid(sid):
        if strict:
            raise Refused("%r is not a session id" % (sid,))
        return None
    base = os.path.abspath(base)
    main = _main_of(base)
    ws = workspace(sid, main)
    if ws:
        return ws
    if not gitops.git_here(main):
        if strict:
            raise Refused("not a git repository, so session %s has no branch"
                          % sid)
        return None
    if strict and not _branch_exists(main, branch_name(sid)) \
            and not os.path.exists(os.path.join(main, "sessions", sid,
                                                "session.json")) \
            and not os.path.exists(os.path.join(base, "sessions", sid,
                                                "session.json")):
        raise Refused("no session %s here, so no branch was made" % sid)
    try:
        with repo_lock(main):
            ws, warns = _try_branch(sid, base, say=say)
            if not ws:
                if strict:
                    raise Refused(warns[0] if warns
                                  else "session %s has no branch" % sid)
                if warns and say is not None:
                    say(warns[0])
                return None
            if warns and say is not None:
                say(warns[0])
            return ws
    except OSError as exc:
        if strict:
            raise Refused("session %s has no branch: %s" % (sid, exc))
        return None


def reopen(sid, base):
    """Reopening a session: reuse its branch/worktree when it still exists,
    else refresh main and create a fresh branch from current main. The
    workspace or None."""
    if not _valid(sid) or not _session_exists(sid, base):
        return None
    base = os.path.abspath(base)
    main = _main_of(base)
    ws = workspace(sid, main)
    if ws:
        return ws
    try:
        with repo_lock(main):
            if _branch_exists(main, branch_name(sid)):
                ws, _warns = _try_branch(sid, base)
                return ws
            refresh_main(main)
            ws, _warns = _try_branch(sid, base)
            return ws
    except OSError:
        return None


# ---------------------------------------------------------------------------
# roots for a Repo and a turn
# ---------------------------------------------------------------------------
def _subject_in(root, subject=None):
    """`subject` under `root`, when it is a `<parent>/<slug>` inside it."""
    said = str(subject or "").strip().rstrip("/")
    if not said:
        return None
    bits = said.split("/")
    if len(bits) != 2 or any(b in ("", ".", "..") for b in bits):
        return None
    return os.path.join(root, bits[0], bits[1])


def _maybe_base(base):
    """If `base` is a path inside a session worktree, that worktree root;
    else `base`."""
    inner = base_for_path(base)
    return inner if inner else base


def main_root(base):
    """The main checkout root for `base`: `base` itself, or the main checkout
    above a session worktree when `base` is inside one. A session's store
    (`sessions/<id>/`) always lives in the main checkout. None outside git."""
    base = base or os.environ.get("TUTORBOARD_COURSES") or ""
    if not base:
        return None
    inner = _maybe_base(base)
    if inner and os.path.realpath(inner) != os.path.realpath(base):
        base = inner
    if not gitops.git_here(base):
        return None
    return os.path.realpath(_main_of(base))


def tree_root(sid, base, ensure_branch=True):
    """The tree a session's repos read and write: its branch worktree when
    there is one, else `base`. With `ensure_branch` (the default) an open
    session with no branch gets one from local main here; a read-only caller
    (`sessions.work_path`) passes False so looking never creates a branch."""
    base = base or os.environ.get("TUTORBOARD_COURSES") or ""
    inner = _maybe_base(base) if base else None
    if inner and os.path.realpath(inner) != os.path.realpath(base):
        return inner
    ws = workspace(sid, base) if (_valid(str(sid or "")) and base) else None
    if ws:
        return ws["root"]
    base = os.path.abspath(base) if base else base
    inner = _maybe_base(base) if base else None
    if inner and os.path.realpath(inner) != os.path.realpath(base):
        return inner
    if not ensure_branch:
        return base
    if inner and not _valid(str(sid or "")) and _is_worktree(inner):
        # The caller already rooted this in a session worktree (unbound, so
        # `_maybe_base(base) == base`): that worktree is the tree.
        return inner
    # A fresh session's directory may exist before its branch does (the
    # caller passes the session dir as `TUTORBOARD_SESSION`), and an open
    # session with no branch gets one from local main at its first write.
    # Fail closed: a session whose branch cannot be made raises `Refused`
    # rather than returning the main checkout, so no session-caused write
    # ever falls back to main.
    if not base:
        return base
    if not sid:
        return base
    if not _valid(str(sid)):
        raise Refused("%r is not a session id" % (sid,))
    if not base:
        raise Refused("no repository named for session %s" % sid)
    if not (os.path.realpath(_main_of(base)) == os.path.realpath(base)):
        raise Refused("session %s's tree is not the main checkout" % sid)
    # The session must exist before a branch is made for it: a valid-format
    # id that names no stored session leaves no dangling branch or worktree.
    if not os.path.exists(os.path.join(base, "sessions", sid, "session.json")):
        raise Refused("no session %s here, so no branch was made" % sid)
    ws = ensure(sid, base, strict=True)
    if ws and ws.get("root"):
        return ws["root"]
    raise Refused("session %s has no branch worktree" % sid)


def repo_root(sid, base, subject=None, ensure_branch=True):
    """Where a Repo for session `sid` is rooted: the branch worktree's subject
    directory when bound, else the worktree root. A read-only caller
    (`ensure_branch=False`) gets the existing worktree, else `base`."""
    root = tree_root(sid, base, ensure_branch=ensure_branch)
    sub = _subject_in(root, subject)
    if sub and os.path.isdir(sub):
        return sub
    return root


def turn_root(sid, base):
    """The working directory of a turn: the branch worktree when the session
    has one, else its branch made from local main (no network). Fail closed:
    `Refused` when no branch worktree can be had, never the main checkout."""
    ws = workspace(sid, base) if (_valid(str(sid or "")) and base) else None
    if ws:
        return ws["root"]
    inner = _maybe_base(base) if base else None
    if inner and _is_worktree(inner):
        return inner
    if not _valid(str(sid or "")):
        raise Refused("%r is not a session id" % (sid,))
    abs_base = os.path.abspath(base) if base else base
    if not (abs_base and gitops.git_here(abs_base)):
        # Outside a git repository (a fixture session, an Atlas root that is
        # not a checkout): there is no branch to make, so the turn runs in
        # `base` as it did before session branches.
        return abs_base
    # An existing open session with no branch works on its own branch from
    # local main (no network) on its first turn.
    abs_base = os.path.abspath(base) if base else base
    if not (abs_base and gitops.git_here(abs_base)
            and os.path.realpath(_main_of(abs_base)) == os.path.realpath(abs_base)):
        raise Refused("no repository at %s for session %s" % (base, sid))
    got = ensure(sid, abs_base, strict=True)
    if got:
        return got["root"]
    raise Refused("session %s has no branch worktree" % sid)


# ---------------------------------------------------------------------------
# commits on the branch worktree: ledgered, never pushed
# ---------------------------------------------------------------------------
def _diff_names(base, lo, hi):
    """Names of the paths `lo..hi` changed in `base`'s repo."""
    if not lo or not hi or lo == hi:
        return []
    code, out = _git(base, "diff", "--no-renames", "--name-only", "-z", lo,
                     hi, timeout=60)
    if code != 0:
        return []
    return sorted(set(p for p in (out or "").split("\0") if p))


_BLOB_SHA_RE = re.compile(r"\A[0-9a-f]{40,64}\Z")


def _diff_side(base, lo, hi):
    """`{path: (before, after)}` for every path `lo..hi` changed in `base`'s
    repo: a regular file's blob sha on each side, None when absent (or a
    non-file: a symlink or a mode change is always a change). The pairs let
    a merge carry main's own advance of a path and refuse a session's own
    change to the same path. `None` when git cannot say (fail closed)."""
    if not lo or not hi or lo == hi:
        return {}
    code, out = _git(base, "diff", "--no-renames", "--raw", "-z", lo, hi,
                     timeout=60)
    if code != 0:
        return None
    bits = (out or "").split("\0")
    got = {}
    i = 0
    while i + 1 < len(bits):
        head = bits[i]
        path = bits[i + 1]
        i += 2
        if not head.startswith(":"):
            return None
        fields = head[1:].split()
        if len(fields) < 5:
            return None
        old_mode, new_mode, old_sha, new_sha, status = fields[:5]
        if "R" in status or "C" in status:
            # --no-renames makes this impossible; treat as unknowable.
            return None
        got[path] = (
            old_sha if old_mode in ("100644", "100755")
            and _BLOB_SHA_RE.match(old_sha) else None,
            new_sha if new_mode in ("100644", "100755")
            and _BLOB_SHA_RE.match(new_sha) else None)
    return got


def branch_offenses(base, name, against=None):
    """Paths a session branch `name` (in repository `base`) changed or added
    that a session branch may never carry: owner files (RULES.md, any
    README.md, HANDOFF.md, AI_INSTRUCTIONS.md, a tutorboard.json, a TUTOR.md
    outside the board memo), the board's own code under board/, the board's
    hooks and the shared session store. The range is
    `against..name` when `against` is a commit the branch already had (an End
    that had merged main earlier), else `merge-base(main, name)..name` (the
    branch's own commits since it left main). A merge commit that only brought
    in what main already had is not an offense: the merged side's own paths
    are compared with main's. `[]` when clean; `[paths]` when git cannot say
    (fail closed)."""
    base = os.path.abspath(base)
    ref = "refs/heads/%s" % name
    code, tip = _git(base, "rev-parse", "--verify", "--quiet", ref)
    if code != 0 or not tip:
        return []
    if against:
        code, anc = _git(base, "merge-base", "--is-ancestor", against, tip)
        if code != 0:
            return [".git/refs"]
        lo = against
    else:
        code, mb = _git(base, "merge-base", "refs/heads/%s" % MAIN, ref)
        if code != 0 or not mb:
            return [".git/refs"]
        lo = mb
    if lo == tip:
        return []
    code, out = _git(base, "diff", "--no-renames", "--name-only", "-z", lo,
                     tip, timeout=60)
    if code != 0:
        return [".git/diff"]
    touched = sorted(set(p for p in (out or "").split("\0") if p))
    bad = [p for p in touched
           if _is_owner_file(p) or p == "sessions" or p.startswith("sessions/")
           or p == ".githooks" or p.startswith(".githooks/")]
    return bad


BOARD_OWNED_CARD = "tutorboard.json"


def _owner_refusal(root, paths_, refuse=None, staged=True, writer=None):
    """A refusal reason when any of `paths_` is an owner or board path, or
    (with `staged`) when an owner file is already staged in `root` (a commit
    would carry it): a session branch never commits one, whoever calls. Only
    a board writer's own commit (`writer` names the paths that writer
    creates or edits: `subjects.create`'s card, the blueprint writer's card)
    may carry a subject's `tutorboard.json`, and only when that exact path is
    named; a dirty card elsewhere is still refused."""
    allow_card = set(str(p or "").replace("\\", "/").strip("/")
                     for p in (writer or ()))

    def deny(rel):
        if _is_owner_file(rel):
            base = str(rel or "").replace("\\", "/").strip("/").rsplit("/", 1)[-1]
            if base == BOARD_OWNED_CARD and rel in allow_card:
                return False
            return True
        return False
    bad = [p for p in (paths_ or []) if deny(p)]
    if bad:
        return ("nothing was committed: %s %s the owner's and a session "
                "branch never commits %s; restore or remove %s."
                % (", ".join(bad[:6]), "is" if len(bad) == 1 else "are",
                   "it" if len(bad) == 1 else "them",
                   "it" if len(bad) == 1 else "them"))
    if staged:
        code, held = _git(root, "diff", "--cached", "--name-only", "-z")
        if code == 0 and held:
            bad = [p for p in held.split("\0") if p and deny(p)]
            if bad:
                return ("nothing was committed: %s %s the owner's, staged, "
                        "and a session branch never commits %s; restore or "
                        "remove %s."
                        % (", ".join(bad[:6]),
                           "is" if len(bad) == 1 else "are",
                           "it" if len(bad) == 1 else "them",
                           "it" if len(bad) == 1 else "them"))
    return refuse(paths_) if refuse is not None else ""


def commit(root, paths_, message, refuse=None, exempt=None, writer=None):
    """Commit named paths in the session branch worktree `root`. Never
    pushes; the commit is ledgered in the common git dir (`gitops.commit`).
    A named or staged owner/board file is refused; `writer` names the paths
    a board writer's own commit may carry a subject card for. `(ok, said)`."""
    why = _owner_refusal(root, paths_, refuse=refuse, writer=writer)
    if why:
        return False, why
    return gitops.commit(root, paths_, message, refuse=refuse, exempt=exempt)


def save(root, paths_, message, refuse=None, writer=None):
    """A save from a session branch worktree: commit only, never a push. A
    path that is not a session worktree falls back to `gitops.save`. `(ok,
    said)`."""
    inner = base_for_path(root)
    if inner and _is_worktree(inner) and session_branch_at(inner):
        ok, said = commit(inner, paths_, message, refuse=refuse, writer=writer)
        if ok:
            return ok, said + "\nnot pushed: session branches are host-local " \
                "and merge at End"
        return ok, said
    return gitops.save(root, paths_, message, refuse=refuse)


def pending(root):
    """Every path in the worktree `root` a commit would carry, relative to it:
    the session's own files only. An owner file pending in a session worktree
    (RULES.md, a subject README.md, a nested TUTOR.md) is the owner's and
    never carried by a commit, so it is not counted here; End refuses to
    settle when one is pending (`_owner_pending`), before this is asked."""
    return [p for p in gitops.pending(root) if not _is_owner_file(p)]


def settle(sid, base, message, paths_=None):
    """Commit every pending non-ignored path of the branch worktree (or the
    named `paths_`), so the merge in End starts clean. `(ok, said)`; nothing
    pending is ok."""
    ws = workspace(sid, base)
    if not ws or not ws.get("git"):
        return True, "no branch worktree to settle"
    root = ws["root"]
    todo = gitops.pending(root) if paths_ is None else list(paths_)
    bad = _owner_pending(todo)
    if bad:
        return False, ("%s %s the owner's and %s not committed by End; restore "
                       "or remove it in %s and End again"
                       % (", ".join(bad[:6]),
                          "is" if len(bad) == 1 else "are",
                          "is" if len(bad) == 1 else "are", root))
    if not todo:
        return True, "branch already clean"
    ok, said = commit(root, todo, message)
    if ok and (not message.endswith("ended") or message.endswith(" ended")):
        tip = _tip(root, ws["branch"])
        if tip:
            _ledger_add(ws["base"], [tip])
    return ok, said


# ---------------------------------------------------------------------------
# End: merge into the branch, then fast-forward main, push, delete
# ---------------------------------------------------------------------------
def _resolver():
    """The conflict-resolution module, or None where it is not there yet."""
    try:
        from . import sessionresolve
    except ImportError:
        return None
    return sessionresolve


def _merge_refs(ws, refs=None, say=None):
    """The End merge, done by the resolver module in the branch worktree
    (`sessionresolve.merge_refs(ws, None)`): refs None makes it compute the
    refs (local main, fetched origin/main) and merge them itself. Clean
    merges, build output and text conflicts are all handled there."""
    mod = _resolver()
    if mod is None or not hasattr(mod, "merge_refs"):
        return {"ok": False, "said": "the conflict resolver is not available, "
                "so main was not merged into the branch",
                "conflicts": [], "resolved": []}
    try:
        return mod.merge_refs(ws, None, say=say, sid=ws.get("sid"),
                              base=ws.get("base"))
    except Exception as exc:                                 # noqa: BLE001
        return {"ok": False, "said": "the merge failed: %s" % exc,
                "conflicts": [], "resolved": False, "aborted": False}


def _update_ref(base, branch, sha):
    code, out = _git(base, "update-ref", "refs/heads/%s" % branch, sha)
    return code == 0, out


def _remove_worktree(base, path, branch=None, force=True):
    """Remove the worktree at `path` from `base`'s repo (its branch stays)."""
    args = ["worktree", "remove"]
    if force:
        args.append("--force")
    code, out = _git(base, *(args + [path]), timeout=60)
    if code != 0:
        _git(base, "worktree", "prune", timeout=30)
    return code == 0, out


def _delete_branch(base, name):
    """Delete the fully merged branch `name`. Refuses an unmerged branch."""
    code, out = _git(base, "branch", "-d", name, timeout=30)
    return code == 0, out


def _branch_merged(base, name):
    code, _ = _git(base, "merge-base", "--is-ancestor",
                   "refs/heads/%s" % name, "refs/heads/%s" % MAIN)
    return code == 0


def _tip(base, ref):
    code, out = _git(base, "rev-parse", "--verify", "--quiet",
                     "refs/heads/%s" % ref)
    return out if code == 0 else ""


def _branch_has_work(sid, base, name):
    """Does branch `name` hold commits beyond main?"""
    main = _tip(base, MAIN)
    tip = _tip(base, name)
    if not tip:
        return False
    if not main:
        return True
    return tip != main


def finish(sid, base, now=None, say=None):
    """End: settle the branch, merge local main and fetched origin/main into
    the branch worktree, then fast-forward main to it, push main (board push,
    never forced, never past an unpushed owner commit), remove the worktree
    and delete the branch.

    Any failure aborts nothing in main: the branch worktree's merge is
    aborted, the clean worktree is removed, the branch is kept, main is
    unchanged and the caller records the failure. Returns `(ok, said)`; the
    last line of `said` is the short reason when it fails."""
    if not _valid(sid):
        return False, "%r is not a session id" % (sid,)
    base = os.path.abspath(base)
    main = _main_of(base)
    name = branch_name(sid)
    try:
        with repo_lock(main):
            return _finish(sid, main, name, say=say)
    except Refused as exc:
        said = "session %s End failed: %s" % (sid, exc)
    except OSError as exc:
        said = "session %s End failed: %s" % (sid, exc)
    _remember_end(main, sid, name, False, said)
    return False, said


def _end_base_file(main, sid):
    return os.path.join(main, "sessions", sid, "end-base.json")


def _read_end_notes(main, sid):
    """`{base: sha, lock: sha}` kept beside the session while an End is in
    progress: the commit the branch left main at (`base`), and the branch tip
    the lock took (`lock`) so another End cannot run at once.

    On a session that ended before this store existed the base is also read
    from the session directory's `end-base` written beside the conflicts
    manifest (`sessions/<id>/end-base`), where End's first note went before
    the file was split. A missing notes file falls back to the merge base of
    the branch with main, the commit the branch's own commits left main at."""
    try:
        with _open(_end_base_file(main, sid), "r", encoding="utf-8") as fh:
            rec = json.load(fh)
    except (OSError, ValueError):
        return {}
    return rec if isinstance(rec, dict) else {}
    if not isinstance(rec, dict):
        return {}
    out = {}
    for k in ("base", "lock"):
        if isinstance(rec.get(k), str) and _sha_re(rec[k]):
            out[k] = rec[k]
    return out


def _write_end_notes(main, sid, notes):
    try:
        path = _end_base_file(main, sid)
        tmp = path + ".tmp"
        with _open(tmp, "w", encoding="utf-8") as fh:
            json.dump(notes, fh)
        os.replace(tmp, path)
    except OSError:
        pass


def _restore_end_notes(main, sid, notes):
    """Put the session's End notes back to `notes` (the state before a failed
    End moved the base): a retry starts from the base the branch left main
    at, so it judges the session's own commits against main's own advance."""
    try:
        if notes:
            _write_end_notes(main, sid, notes)
        else:
            _drop_end_base(main, sid)
    except OSError:
        pass


def _drop_end_base(main, sid):
    try:
        os.remove(_end_base_file(main, sid))
    except OSError:
        pass


def _sha_re(sha):
    return bool(re.match(r"\A[0-9a-f]{40,64}\Z", sha))


def _branch_offenses(main, sid, name):
    """What this End must never merge into main: paths the branch's own
    commits changed since the base it left main at. `[paths]`."""
    base = _read_end_notes(main, sid).get("base") or ""
    return branch_offenses(main, name, against=base or None)


def _branches_offenses(main, sid, name):
    """Owner or board paths the branch itself changed (its own commits since
    the merge base with main), for refusing a branch that committed or merged
    an owner file or board/. `[paths]`. Paths main already carried into the
    branch are not the session's."""
    touched = _branch_touched(main, name)
    return [p for p in touched if _is_owner_file(p)
            or p == "sessions" or p.startswith("sessions/")
            or p == ".githooks" or p.startswith(".githooks/")]


def _branch_touched(main, name):
    """Paths the branch changed relative to main's own history (the branch's
    commits since the merge base with main), never paths main itself already
    had: what the session alone brought."""
    base = os.path.abspath(main)
    ref = "refs/heads/%s" % name
    code, tip = _git(base, "rev-parse", "--verify", "--quiet", ref)
    if code != 0 or not tip:
        return []
    code, mb = _git(base, "merge-base", "refs/heads/%s" % MAIN, ref)
    if code != 0 or not mb:
        return [".git/refs"]
    if mb == tip:
        return []
    code, out = _git(base, "diff", "--no-renames", "--name-only", "-z", mb,
                     tip, timeout=60)
    if code != 0:
        return [".git/diff"]
    return sorted(set(p for p in (out or "").split("\0") if p))


def _remember_end(main, sid, name, ok, said):
    """Record an End's outcome in `sessions/<id>/push.json` (the board's
    banner and `health_lines` read it), keeping the last good workspace
    name and the branch it concerns."""
    old = {}
    try:
        with _open(os.path.join(main, "sessions", sid, "push.json"), "r",
                   encoding="utf-8") as fh:
            got = json.load(fh)
        if isinstance(got, dict):
            old = got
    except (OSError, ValueError):
        pass
    workspace = old.get("workspace") or _subject_of(sid, main)
    detail = str(said or "")
    if not ok and not detail.startswith("session %s End failed:" % sid):
        detail = "session %s End failed: %s" % (sid, detail or "the End failed")
    return record_push(sid, main, ok, workspace, detail,
                       branch=(name if not ok and _branch_exists(main, name)
                               else None))


def _finish(sid, main, name, say=None):
    # One End of this session at a time beyond the repository lock (the two
    # End entry points, sessions.end and sessionbranch.finish, both land
    # here): a second End while one runs is refused, never merging twice.
    notes = _read_end_notes(main, sid)
    tip_now = _tip(main, name)
    if notes.get("lock"):
        raise Refused("another End of session %s is running" % sid)
    if tip_now:
        notes["lock"] = tip_now
        _write_end_notes(main, sid, notes)
    try:
        ok, said = _finish_locked(sid, main, name, say=say)
    finally:
        after = _read_end_notes(main, sid)
        if after.get("lock"):
            after.pop("lock", None)
            if after:
                _write_end_notes(main, sid, after)
            else:
                _drop_end_base(main, sid)
    _remember_end(main, sid, name, ok, said)
    return ok, said


def _finish_locked(sid, main, name, say=None):
    ws = workspace(sid, main)
    if ws is None:
        # No worktree: maybe a branch kept after a failed End.
        if not _branch_exists(main, name):
            _drop_end_base(main, sid)
            return True, "no session branch to merge"
        if not _branch_has_work(sid, main, name):
            notes_here = _read_end_notes(main, sid)
            if notes_here.get("merged") or notes_here.get("push_pending"):
                okp, pushed = gitops.push(main, board=True)
                if not okp:
                    notes_here["push_pending"] = True
                    _write_end_notes(main, sid, notes_here)
                    return False, "session %s End failed: %s" % (sid, pushed)
                notes_here.pop("push_pending", None)
                _write_end_notes(main, sid, notes_here)
                _delete_branch(main, name)
                _drop_end_base(main, sid)
                return True, ("session %s merged and pushed to main; branch "
                              "%s deleted" % (sid, name))
            _delete_branch(main, name)
            _drop_end_base(main, sid)
            return True, "session branch %s had no commits beyond main" % name
        ws, warns = _try_branch(sid, main)
        if not ws:
            return False, "session %s End failed: %s" % (
                sid, warns[0] if warns else "could not add the branch worktree")
    root = ws["root"]
    # Ignored files the session created in its worktree (an upload, ink) are
    # copied into the main checkout before anything removes the worktree: a
    # failed End keeps the branch and a retry re-adds the worktree from the
    # branch, so its ignored files must already be on main. A file main
    # already holds keeps main's copy. Done before the on-main check too:
    # End may refuse for another reason while the copy still happens.
    _copy_new_ignored_to_main(root, main)
    if not _on_main(main):
        return False, ("session %s End failed: main is not the current branch "
                       "in %s" % (sid, main))
    # 1. Settle the worktree, so the merge starts clean. What is pending
    # must be the session's own files: an owner file (RULES.md, a subject's
    # README.md, a TUTOR.md that is not the subject's board memo) is never
    # committed by End, which runs outside the turn (its refusal is only
    # for a turn's commit). Nothing is committed and main is untouched.
    all_pending = gitops.pending(root)
    card_ok = [p for p in all_pending
               if _is_card(p) and _board_card_changed(main, name, p)]
    all_pending = [p for p in all_pending if p not in card_ok]
    bad = _owner_pending(all_pending)
    if bad:
        return False, ("session %s End failed: %s is the owner's and is "
                       "not committed by End; restore or remove it in %s "
                       "and End again" % (sid, ", ".join(bad[:6]), root))
    # A session branch never carries the owner's files or the board's own
    # code, whether pending or already committed on it (a turn bypassing the
    # pre-commit hook, a writer outside one): refused before anything merges,
    # with main untouched and the branch kept.
    pending_bad = [p for p in all_pending if _is_owner_file(p)]
    if pending_bad:
        return False, ("session %s End failed: %s is the owner's and is "
                       "not committed by End; restore or remove it in %s "
                       "and End again"
                       % (sid, ", ".join(pending_bad[:6]), root))
    # A session branch never carries the owner's files or the board's own
    # code in its history either (a turn bypassing the pre-commit hook): the
    # branch's own commits are checked before anything merges. Main stays
    # untouched; the branch is kept. A subject's tutorboard.json card that
    # the board's own writer made in the branch worktree (a new subject
    # `--create`, or the blueprint writer editing it) is the board's, not the
    # session's: allowed only when the card is new or the only change to it
    # since the branch left main is the board's.
    code_mt, main_tip_now = _git(main, "rev-parse", "--verify", "--quiet",
                                 "refs/heads/main")
    main_tip_now = main_tip_now if code_mt == 0 and main_tip_now else ""
    base_for_m = _read_end_notes(main, sid).get("base") or ""
    raw = [p for p in (_branch_offenses(main, sid, name)
                       or _branches_offenses(main, sid, name))
           if not (_is_card(p) and _board_card_changed(main, name, p))]
    # An owner/board path the branch's own commits changed since the base it
    # left main at is the session's, refused whatever main did to that path
    # meanwhile: main's own advance may merge into main at End, but a session
    # edit to the same path never rides along.
    code_b2, btip2 = _git(main, "rev-parse", "--verify", "--quiet",
                          "refs/heads/%s" % name)
    code_mb2, mbv = _git(main, "merge-base", "refs/heads/%s" % MAIN,
                         "refs/heads/%s" % name)
    mb2 = mbv.strip() if code_mb2 == 0 and mbv else ""
    base_cut = mb2 or base_for_m

    def _blob_at2(commit, rel):
        if not commit:
            return "?"
        code_b, out_b = _git(main, "rev-parse", "--verify", "--quiet",
                             "%s:%s" % (commit, rel))
        return out_b if code_b == 0 else None

    off_list = []
    for p in raw:
        # The branch's own commits touched `p` since `base_cut`: if the
        # branch's pre-End tip holds the same blob as main's base at
        # `base_cut` (or as local main / origin/main), the session did not
        # change it (the touch came from a merge of main): allowed. Any
        # other blob is the session's change: refused.
        base_blob = _blob_at2(base_cut, p)
        pre_blob = _blob_at2(btip2, p) if code_b2 == 0 and btip2 else "?"
        mine_blob = _blob_at2(btip2, p) if code_b2 == 0 and btip2 else "?"
        main_tips = [c for c in (main_tip_now, base_cut) if c]
        code_o, osha = _git(main, "rev-parse", "--verify", "--quiet",
                            "refs/remotes/origin/main")
        if code_o == 0 and osha and osha not in main_tips:
            main_tips.append(osha)
        code_f, fsha = _git(main, "rev-parse", "--verify", "--quiet",
                            "FETCH_HEAD^{commit}")
        if code_f == 0 and fsha and fsha not in main_tips:
            main_tips.append(fsha)
        if any(_blob_at2(c, p) == mine_blob for c in main_tips):
            continue
        off_list.append(p)
    offenses = off_list
    if offenses:
        _remove_worktree(main, ws["path"], name)
        return False, ("session %s End failed: the session branch carries "
                       "%s, which is the owner's or the board's and a "
                       "session branch never merges it; restore or remove it"
                       % (sid, ", ".join(offenses[:6])))
    todo = [p for p in all_pending if not _is_owner_file(p)]
    if todo:
        ok, said = commit(root, todo, "%s: session %s work" % (
            _subject_of(sid, main) or "session", sid))
        if not ok:
            return False, "session %s End failed: %s" % (sid, said)
    busy = worktree.busy_reason(root)
    if busy:
        return False, "session %s End failed: %s in the branch worktree" % (
            sid, busy)
    # The tip this End starts from: any failed merge or refused resolution
    # puts the branch back here (never a poisoned merge, never half-merged
    # through a second ref), keeping the session's own commits.
    code_t, pre_tip = _git(root, "rev-parse", "--verify", "--quiet",
                           "refs/heads/%s" % name)
    pre_tip = pre_tip if code_t == 0 and pre_tip else ""
    if not pre_tip:
        return False, "session %s End failed: the branch has no commit" % sid
    # The commit the branch last left main at: written now so a failed End
    # that merged some of main into the branch earlier still knows which
    # paths the branch itself changed (the commits after this base), and a
    # retry never blames main's own files on the branch.
    _notes = _read_end_notes(main, sid)
    prev_notes = json.loads(json.dumps(_notes))
    code_m, mb = _git(main, "merge-base", "refs/heads/%s" % MAIN,
                      "refs/heads/%s" % name)
    base0 = _notes.get("base") or (mb.strip() if code_m == 0 and mb else "")
    if base0:
        _notes["base"] = base0
        _write_end_notes(main, sid, _notes)
    # 2. Merge local main and fetched origin/main into the branch worktree,
    # inside the worktree but never touching main. The worktree's resolver
    # (of this checkout's board, or the session's subject's) does it.
    ws = dict(ws, root=root, head0=pre_tip)
    merged = _merge_refs(ws, say=say)
    if merged.get("ok"):
        merged_ok = True
    else:
        merged_ok = False
    if not merged_ok:
        # The merge failed or was refused: put the branch ref and worktree
        # back at the pre-End tip whatever state the merge left (a clean first
        # ref's merge commit, a resolver's commit, a standing merge), then
        # drop the clean worktree; keep the branch.
        _restore_branch_tip(ws, pre_tip)
        _remove_worktree(main, ws["path"], name)
        _restore_end_notes(main, sid, prev_notes)
        why = merged.get("said") or "the merge failed"
        if merged.get("conflicts"):
            why = "%s: %s" % (why, ", ".join(merged["conflicts"][:6]))
        return False, "session %s End failed: %s" % (sid, why)
    # Main's own advance is now part of the branch. The recorded base stays
    # the commit the branch left main at (moving it to main's tip would hide
    # main's advance from a retry whose branch already merged main in); the
    # blob comparison allows main's own change and refuses a session change.
    _notes2 = _read_end_notes(main, sid)
    if main_tip_now:
        _notes2["merged"] = True
        _write_end_notes(main, sid, _notes2)
    # The resolved worktree must be clean after the merge: whatever the
    # writers left (the others' baseline copies) goes with the resolved state
    # of the branch (a writer's commit on the branch holds the resolved files
    # in its tree, but its `gitops.commit` restored the worktree to it; the
    # worktree is reset to the branch tip through `read-tree --reset -u` by
    # `commit_merge`).
    # After the merge the worktree must hold the branch tip: the branch ref
    # is authority; a writer's commit on it may have left the worktree HEAD
    # or index behind. Point HEAD at the tip (no file is touched: the
    # resolved files on disk are already the tip's).
    code2, btip = _git(main, "rev-parse", "--verify", "--quiet",
                       "refs/heads/%s" % name)
    if code2 == 0 and btip:
        # Git's merge-tree (the test that `merge_in` makes) answers "would
        # this merge commit conflict" against the worktrees of the repo. A
        # session worktree left dirty by a writer's commit (a restored
        # baseline) would make the test read stale files: reset it to the
        # branch tip, which is the resolved tree (the files on disk are the
        # resolved ones, never main's).
        _git(root, "reset", "--quiet", "--hard", btip)
        _git(root, "update-ref", "-m", "bd-merge-head", "HEAD", btip)
        # The main checkout must hold the merge's own state too: main may
        # carry untracked files that conflict with the branch's tracked ones
        # (a file main once had, then removed, and a writer wrote on the
        # branch, whose reset left the baseline untracked in main); those
        # hold the branch's bytes, so keeping them is holding its copy.
    # What the merge added to the branch must be the session's own files
    # only: a resolver merge that brought an owner file or board/ code into
    # the branch (main's own history is checked below) is refused here too.
    # Paths the merge brought IN FROM main (`main..pre_tip`: owner files and
    # board/ that advanced on main while the session ran) are main's, not the
    # session's, and are not offenses. The check compares the branch to the
    # snapshot taken BEFORE the merge (`head0`): a path the session's own
    # commits changed (base..head0) is the session's, refused even when main
    # also advanced it, while a path only main advanced is allowed.
    code_mt2, tip_m2 = _git(main, "rev-parse", "--verify", "--quiet",
                            "refs/heads/%s" % name)
    code_mn, mn = _git(main, "rev-parse", "--verify", "--quiet",
                       "refs/heads/main")
    mnow = mn if code_mn == 0 and mn else main_tip_now

    def _blob_at(commit, rel):
        if not commit:
            return "?"
        code_b, out_b = _git(main, "rev-parse", "--verify", "--quiet",
                             "%s:%s" % (commit, rel))
        return out_b if code_b == 0 else None

    # The session's own owner/board changes: paths the branch's own commits
    # (since the base it left main at, or its merge base with main) changed
    # and whose branch tip blob differs from some mainline tip (local main,
    # a fetched origin/main, or main's base state). A session edit to an
    # owner/board path is refused even when main also touched the path;
    # main's own advance is allowed.
    main_tips = [c for c in (mnow, main_tip_now) if c]
    code_o, osha = _git(main, "rev-parse", "--verify", "--quiet",
                        "refs/remotes/origin/main")
    if code_o == 0 and osha and osha not in main_tips:
        main_tips.append(osha)
    # The base the branch left main at: its merge base with main before the
    # merge (`mb`), or where the branch's own history started from main.
    base_cut = (mb.strip() if (code_m == 0 and mb) else "") or base_for_m
    # The branch's own commits' owner paths: every owner path either the
    # branch's history since `base_cut` or its merge since `head0` moved.
    candidates = set()
    if pre_tip:
        for lo in (base_cut, pre_tip):
            if not lo:
                continue
            if lo == pre_tip:
                continue
            for nm in _diff_names(main, lo, pre_tip):
                if _is_owner_file(nm):
                    candidates.add(nm)
    for nm in _diff_names(main, pre_tip, tip_m2):
        if _is_owner_file(nm):
            candidates.add(nm)
    off_list = []
    for p in sorted(candidates):
        if _is_card(p) and _board_card_changed(main, name, p):
            continue
        mine_b = _blob_at(tip_m2, p) if tip_m2 else "?"
        if any(_blob_at(c, p) == mine_b for c in main_tips):
            # main's own advance of `p`, already at that blob: allowed.
            continue
        # The session's own change to an owner/board path (even when main
        # also touched it): refused.
        off_list.append(p)
    offenses = off_list
    if offenses:
        _restore_branch_tip(ws, pre_tip)
        _remove_worktree(main, ws["path"], name)
        _restore_end_notes(main, sid, prev_notes)
        return False, ("session %s End failed: the merge carried %s, which a "
                       "session branch never carries; the branch is as it was"
                       % (sid, ", ".join(offenses[:6])))
    # 3. Fast-forward main to the branch tip (never touching main before this).
    # The branch tip is the branch ref's commit (the worktree HEAD follows
    # it after merge_refs); never a stale worktree HEAD.
    code, tip = _git(main, "rev-parse", "--verify", "--quiet",
                     "refs/heads/%s" % name)
    if code != 0 or not tip:
        code, tip = _git(root, "rev-parse", "--verify", "--quiet", "HEAD")
    if code != 0 or not tip:
        return False, "session %s End failed: the branch has no commit" % sid
    code, cur = _git(main, "rev-parse", "--verify", "--quiet",
                     "refs/heads/%s" % MAIN)
    if code != 0 or not cur:
        return False, "session %s End failed: main is missing" % sid
    # Main is never edited before the merge: a linked worktree has its own
    # index, and the main checkout may hold the owner's uncommitted or
    # untracked work. `merge_in` refuses an overlap and leaves main as it was.
    ok, why = gitops.merge_in(main, tip, name)
    if not ok:
        _abort_and_keep(sid, main, ws, name)
        return False, "session %s End failed: %s" % (sid, why)
    # The merge commit landed on main under this lock: the board made it, so
    # it is ledgered (any commit `gitops.commit` made in the worktree or a
    # resolver merge on the branch was ledgered when it was made).
    code, landed = _git(main, "rev-parse", "--verify", "--quiet", "HEAD")
    note_merge_into(main, cur, landed if code == 0 else "")
    # 4. Push main (board push: only main, never forced, never past an owner's
    # unpushed commit; the branch commits are ledgered). A failed push keeps
    # the branch for the retry (main already merged), and keeps the base the
    # branch left main at so the retry's own-commit check stays honest.
    ok, pushed = gitops.push(main, board=True)
    if not ok:
        _notes3 = _read_end_notes(main, sid)
        _notes3["push_pending"] = True
        if prev_notes.get("base"):
            _notes3["base"] = prev_notes["base"]
        _write_end_notes(main, sid, _notes3)
        return False, "session %s End failed: %s" % (sid, pushed)
    _notes4 = _read_end_notes(main, sid)
    if _notes4.get("push_pending"):
        _notes4.pop("push_pending", None)
        _write_end_notes(main, sid, _notes4)
    # 5. Keep the session's ignored files (filed materials, ink) in the
    # main checkout: git worktree remove deletes the whole directory.
    _copy_new_ignored_to_main(root, main)
    # 6. Delete the worktree and the branch; verify.
    okrm, out = _remove_worktree(main, ws["path"], name)
    if not okrm:
        return False, ("session %s End failed: main is pushed, but the session "
                       "worktree could not be removed: %s" % (sid, out))
    if _branch_merged(main, name):
        okb, outb = _delete_branch(main, name)
        if not okb:
            return False, ("session %s End failed: main is pushed, but branch "
                           "%s could not be deleted: %s" % (sid, name, outb))
    else:
        return False, ("session %s End failed: main is pushed, but branch %s "
                       "is not merged" % (sid, name))
    _drop_end_base(main, sid)
    return True, "%s\nsession %s merged and pushed to main; branch %s deleted" % (
        pushed, sid, name)


def _restore_branch_tip(ws, tip):
    """Put the branch ref and the worktree back at `tip` exactly (index,
    tracked files, no merge state, no untracked leftovers of a resolver turn):
    the branch keeps only its own commits, never a merge from a failed End."""
    mod = _resolver()
    if mod is not None and hasattr(mod, "_restore_tip"):
        try:
            ok, _said = mod._restore_tip(ws, tip)
            if ok:
                return True, ""
        except Exception:                                    # noqa: BLE001
            pass
    root = ws["root"]
    _git(root, "update-ref", "-m", "End failed: restored", "HEAD", tip)
    _git(root, "read-tree", "--reset", "-u", tip, timeout=60)
    _git(root, "update-ref", "-m", "End failed: restored",
         "refs/heads/%s" % ws["branch"], tip)
    gd = _git(root, "rev-parse", "--git-dir", timeout=10)
    if gd[0] == 0 and gd[1]:
        base = os.path.abspath(os.path.join(root, gd[1]))
        for residue in ("MERGE_HEAD", "MERGE_MSG", "MERGE_MODE", "ORIG_HEAD"):
            try:
                os.remove(os.path.join(base, residue))
            except OSError:
                pass
    return False, "the branch was put back"


def files_same(a, b):
    """Do the files at `a` and `b` hold the same bytes?"""
    try:
        with _open(a, "rb") as fa, _open(b, "rb") as fb:
            return fa.read() == fb.read()
    except OSError:
        return False


def worktree_pending(root):
    """Paths in the worktree `root` a commit would still carry."""
    return gitops.pending(root)


def carry_pending_to_branch(root, paths_, say=None):
    """Move the session's uncommitted files `paths_` (relative to the main
    checkout) into its branch worktree `root`, so a commit made there lands
    on the branch and never on main: each file is copied, the copy is
    byte-identical to it, and main's copy is put back to HEAD (or removed
    when HEAD lacks it). An owner or board path is never moved. Returns the
    moved paths; one that cannot be moved safely is left where it was."""
    if not root or not paths_:
        return []
    main = _main_of(root)
    env = dict(os.environ, **_ENV)
    moved = []
    for rel in list(paths_):
        rel = str(rel or "").replace("\\", "/")
        if not rel or rel.startswith("/") or ".." in rel.split("/"):
            continue
        if _is_owner_file(rel):
            continue
        src = os.path.join(main, rel)
        dst = os.path.join(root, rel)
        try:
            if not os.path.isfile(src) or os.path.islink(src):
                continue
            with _open(src, "rb") as fh:
                was = fh.read()
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with _open(dst, "wb") as fh:
                fh.write(was)
            if not (os.path.isfile(dst) and files_same(src, dst)):
                continue
            proc = subprocess.run(
                ["git", "show", "HEAD:" + rel], cwd=main, env=env,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30)
            with _open(src, "rb") as fh:
                still = fh.read()
            if still != was:
                # Someone changed main's copy while it was being moved: the
                # branch copy is theirs too, and main keeps the edit.
                with _open(dst, "wb") as fh:
                    fh.write(still)
                continue
            if proc.returncode == 0:
                with _open(src, "wb") as out:
                    out.write(proc.stdout)
                moved.append(rel)
            else:
                os.remove(src)
                moved.append(rel)
        except (OSError, subprocess.SubprocessError):
            continue
    if moved and say is not None:
        say("moved %s to the session branch worktree" % ", ".join(moved[:6]))
    return moved


def note_merge_into(base, before, after):
    """Ledger the merge commit End just landed on `base`'s `main` (`after`,
    from `before`): the board made it under the lock. Its first parent is
    `before`; the foreign rule ignores merges anyway, and a board push may
    always publish a commit the board made."""
    if not after or after == before:
        return
    code, out = _git(base, "log", "-1", "--format=%H %P", after)
    if code != 0 or not out:
        return
    parts = out.split()
    if len(parts) < 3 or parts[0] != after or parts[1] != before:
        return
    try:
        path = gitops._ledger(base)
        if not path:
            return
        with _open(path, "r", encoding="utf-8") as fh:
            have = set(l.strip() for l in fh if l.strip())
        if after in have:
            return
        with _open(path, "a", encoding="utf-8") as fh:
            fh.write(after + "\n")
    except OSError:
        pass


def _ledger_add(root, shas):
    """Add commit shas to the board-commit ledger (the common git dir)."""
    shas = [s for s in shas if s]
    if not shas:
        return
    try:
        path = gitops._ledger(root)
        if not path:
            return
        have = set()
        try:
            with _open(path, "r", encoding="utf-8") as fh:
                have = set(l.strip() for l in fh if l.strip())
        except OSError:
            pass
        new = [s for s in shas if s not in have]
        if not new:
            return
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with _open(path, "a", encoding="utf-8") as fh:
            fh.write("\n".join(new) + "\n")
    except OSError:
        pass


def _note_merge_and_merged(base, before, theirs):
    """Ledger a merge of `theirs` into `base` that just landed (the merge
    commit and every commit it brought beyond `before` not already in the
    ledger): the refresh merged them, they are not unpushed owner work."""
    if not theirs:
        return
    code, after = _git(base, "rev-parse", "--verify", "--quiet", "HEAD")
    if code != 0 or not after:
        return
    note_merge_into(base, before or "", after)
    # Every commit of `theirs` the ledger does not hold yet (its past is
    # `theirs`'s own, not `theirs..after`'s: HEAD is now the merge commit).
    if not before:
        return
    code, out = _git(base, "rev-list", "--no-merges", after, "^" + before)
    if code == 0 and out:
        _ledger_add(base, out.split())


def _abort_and_keep(sid, main, ws, name):
    """After a failed merge into main: drop the clean worktree, keep the
    branch."""
    _remove_worktree(main, ws["path"], name)


OWNER_ROOT_FILES = ("HANDOFF.md", "README.md", "README", "AI_INSTRUCTIONS.md",
                    "tutorboard.json")
OWNER_DIRS = (".githooks", "sessions", ".git")


def _is_owner_file(rel):
    """Is `rel` (repository-relative) a file a session never commits: an
    owner's RULES.md, any README.md (a root one, or a subject's), a TUTOR.md
    outside a subject's board memo (`<kind>/<slug>/TUTOR.md`), the board's
    own names (HANDOFF.md, AI_INSTRUCTIONS.md, a tutorboard.json, the hooks,
    the session store), or the board's own code under `board/`? A subject's
    tutorboard.json is the board's own record: created by the board's own
    `subjects.create` commit and edited by its blueprint writer, never
    committed by a session."""
    rel = str(rel or "").replace("\\", "/").strip("/")
    if not rel:
        return False
    first = rel.split("/", 1)[0]
    if first in OWNER_DIRS or rel == "board" or rel.startswith("board/"):
        return True
    base = rel.rsplit("/", 1)[-1]
    if base == "RULES.md":
        return True
    if base.lower() == "readme.md":
        return True
    if base in OWNER_ROOT_FILES:
        return True
    if base == "TUTOR.md":
        parts = rel.split("/")
        return not (len(parts) == 3 and parts[0] in ("courses", "projects",
                                                     "media"))
    return False


def _owner_pending(paths_):
    """The owner files among `paths_` a commit would carry."""
    return [p for p in (paths_ or []) if _is_owner_file(p)]


def _is_card(rel):
    """Is `rel` a subject's `tutorboard.json` card (the board's own record,
    created by `subjects.create` and edited by the blueprint writer; a board
    writer's commit on the session branch creates or changes it, never a
    session's turn: the turn's refusals still refuse any change to it on a
    session branch worktree)?"""
    rel = str(rel or "").replace("\\", "/").strip("/")
    parts = rel.split("/")
    return (len(parts) >= 3 and parts[0] in ("courses", "projects", "media")
            and parts[-1] == "tutorboard.json")


def _valid_new_card(rel, blob):
    """Is `blob` a valid new subject's `tutorboard.json` card (the whole
    subject created in the branch worktree, as `subjects.create` makes it):
    a JSON object with a non-empty string `name`, and for `media/<slug>/` a
    `medium` from `subjects.MEDIA_MEDIUMS` (and no `medium` for a course or
    project). Owner fields the board never writes may be present only as
    the known config keys; anything else is refused."""
    from . import subjects                                 # local: a cycle
    try:
        card = json.loads(blob)
    except (ValueError, TypeError, RecursionError):
        return False
    if not isinstance(card, dict):
        return False
    name = card.get("name")
    if not isinstance(name, str) or not name.strip():
        return False
    parts = str(rel or "").replace("\\", "/").strip("/").split("/")
    kind = parts[0] if parts else ""
    medium = card.get("medium")
    if kind == "media":
        if not medium or subjects.clean_medium(medium) != medium:
            return False
    elif medium is not None:
        return False
    known = ("name", "medium")
    for key in card:
        if key not in known:
            # A new subject's card holds only the board's own fields: what
            # `subjects.create` writes (`name`, and `medium` for media). An
            # owner config field (`check`, `speech`, `mode`, ...) is the
            # owner's, never a session's to add: `check` runs a command.
            return False
    return True


def _board_card_changed(main, name, rel):
    """Did the branch's own commits since it left main change the subject
    card `rel` beyond what the board's writers make: a new card (the whole
    subject created in the branch worktree, as `board bind --create` does
    there) or a card whose changed JSON fields are only the blueprint's
    own (`progress`, `next`, `current`, `components`, `relations`, `parts`,
    `part_relations`)? The card's owner fields (name, medium, check, speech,
    mode, ...) never change, and a card deleted at the branch head is never
    the board's (`False`). `False` when the branch only converted or made
    the whole subject new."""
    ref = "refs/heads/%s" % name
    code, base = _git(main, "merge-base", "refs/heads/%s" % MAIN, ref)
    if code != 0 or not base:
        return False
    code, head = _git(main, "rev-parse", "--verify", "--quiet", ref)
    if code != 0 or not head or head == base:
        return False
    code, outb = _git(main, "show", "%s:%s" % (base, rel))
    code2, outh = _git(main, "show", "%s:%s" % (head, rel))
    if code2 != 0:
        # The card is absent at the branch head (deleted): no board writer
        # deletes a subject's card. Refused as an offense.
        return False
    if code != 0:
        parts = str(rel or "").replace("\\", "/").strip("/").split("/")
        if len(parts) == 3 and parts[0] in ("courses", "projects", "media"):
            # A new card in a new subject's directory at its root.
            return _valid_new_card(rel, outh)
        # A card at a deeper path (a nested one) is never a new subject.
        return False
    # An existing subject's card: only a board writer's exact fields may
    # change. The blueprint writer never edits the card (it writes
    # blueprint.json); the card is the owner's, and a session's change to it
    # (its name, medium, check, speech, mode, progress, next, ...) is never
    # the board's. Refused as an offense.
    return False


def owner_pending(root):
    """Every pending path (relative to `root`, tracked or untracked) a commit
    in the worktree `root` would carry that is the owner's or the board's own
    code: refused, never committed by a session's End. `[]` when clean."""
    return [p for p in gitops.pending(root) if _is_owner_file(p)]


def _ignored_on_disk(root):
    """Every ignored file in the worktree `root` that is not already in main:
    a filed upload (`materials/`, ignored) and document ink (`.ink/`, ignored)
    live only in the branch worktree while a session runs. A path tracked in
    the branch's history that is ignored on disk (`sessions/<id>/...`) is
    the shared session store, never a session's own ignored file: it is
    skipped. Relative paths, sorted."""
    code, out = _git(root, "ls-files", "--others", "--ignored",
                     "--exclude-standard", "-z")
    if code != 0 or not out:
        return []
    code2, tracked = _git(root, "ls-files", "-z", timeout=30)
    have = set(p for p in (tracked or "").split("\0") if p) \
        if code2 == 0 else set()
    out_now = []
    for rel in sorted(set(p for p in out.split("\0") if p)):
        if rel in have or rel == "sessions" or rel.startswith("sessions/"):
            continue
        full = os.path.join(root, rel)
        if not os.path.isfile(full) or os.path.islink(full):
            continue
        out_now.append(rel)
    return out_now


def _copy_new_ignored_to_main(root, main):
    """Keep the ignored files session `root` made and main does not: a branch
    worktree starts with the main checkout's ignored files (see `_copy_ignored_
    into`), so an ignored file absent from `main` is the session's own and
    travels with it, even when End fails and the worktree is re-added from the
    branch on a retry. A file main already holds is neither overwritten nor
    copied over: it stays main's, and on a successful End it is also saved
    beside the session (`sessions/<id>/worktree/<rel>`) in case the session
    changed it (an upload replaced, ink drawn on a main-held file, before the
    session's own copy is the one recorded): the session's material is not
    lost when the worktree is removed. Returns the number of files copied."""
    copied = 0
    sid = sid_for_top(root)
    keep = os.path.join(main, "sessions", sid, "worktree") if sid else ""
    files = _ignored_on_disk(root)
    for rel in files:
        # The session store (`sessions/<id>/`) is shared between the branch
        # worktree and the main checkout: it always exists on main and is
        # never copied onto itself.
        if rel == "sessions" or rel.startswith("sessions/"):
            continue
        src = os.path.join(root, rel)
        dst = os.path.join(main, rel)
        try:
            if os.path.lexists(dst):
                if not os.path.isfile(dst) or not files_same(src, dst):
                    if keep:
                        saved = os.path.join(keep, *rel.split("/"))
                        os.makedirs(os.path.dirname(saved), exist_ok=True)
                        if not (os.path.isfile(saved) and files_same(src, saved)):
                            shutil.copy2(src, saved)
                continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            copied += 1
        except OSError:
            continue
    return copied


def _subject_of(sid, base):
    """Session `sid`'s bound subject id, or None."""
    try:
        with _open(os.path.join(base, "sessions", sid, "session.json"), "r",
                   encoding="utf-8") as fh:
            rec = json.load(fh)
    except (OSError, ValueError):
        return None
    sub = rec.get("subject") if isinstance(rec, dict) else None
    return sub if isinstance(sub, str) and sub else None


def discard(sid, base, delete_branch=True):
    """Drop session `sid`'s worktree and (with `delete_branch`) its branch.
    `(ok, said)`. Used by delete and by an abandoned session; a session branch
    has no meaning once the session is gone."""
    if not _valid(sid):
        return False, "%r is not a session id" % (sid,)
    base = os.path.abspath(base)
    main = _main_of(base)
    name = branch_name(sid)
    path = worktree_path(sid, main)
    said = []
    ok = True
    if os.path.exists(path) or _worktree_registered(main, path):
        okrm, out = _remove_worktree(main, path, name)
        if not okrm and os.path.exists(path):
            shutil.rmtree(path, ignore_errors=True)
            _git(main, "worktree", "prune", timeout=30)
        if okrm:
            said.append("removed the session worktree")
    if delete_branch and _branch_exists(main, name):
        okd, outd = _delete_branch(main, name)
        if okd:
            said.append("deleted branch %s" % name)
        else:
            okd2 = _git(main, "branch", "-D", name)[0] == 0
            if okd2:
                said.append("deleted branch %s" % name)
            else:
                ok = False
                said.append("could not delete branch %s: %s" % (name, outd))
    return ok, "; ".join(said) if said else "no session branch to discard"


# ---------------------------------------------------------------------------
# push.json and the health lines
# ---------------------------------------------------------------------------
def record_push(sid, base, ok, workspace, said, stage=None, conflicts=None,
                branch=None):
    """Write `sessions/<sid>/push.json` for End's outcome: `{ok, at, iso,
    workspace, detail}`, plus `stage`, `conflicts` and `branch` when given.
    `base` may be the main checkout or the session's branch worktree: the
    store is always the main checkout's. Returns the record."""
    base = os.path.abspath(base)
    if base_for_path(base):
        main = _main_of(base)
        if main:
            base = os.path.abspath(main)
    where = os.path.join(base, "sessions", str(sid))
    if not os.path.isdir(where):
        # A caller holding the session's branch worktree: the store is always
        # in the main checkout, never in the worktree.
        inner = base_for_path(base)
        if inner:
            main = _main_of(inner)
            if main:
                where = os.path.join(main, "sessions", str(sid))
    if not _valid(sid) or not os.path.isdir(where):
        return {}
    record = {
        "ok": bool(ok),
        "at": time.time(),
        "iso": time.strftime(WHEN),
        "workspace": workspace,
        "detail": str(said or "")[-1200:],
    }
    if stage:
        record["stage"] = str(stage)
    if conflicts:
        record["conflicts"] = [str(c) for c in conflicts][:80]
    if branch:
        record["branch"] = str(branch)
    try:
        tmp = os.path.join(where, "push.json.tmp")
        with _open(tmp, "w", encoding="utf-8") as fh:
            json.dump(record, fh, indent=2)
        os.replace(tmp, os.path.join(where, "push.json"))
    except OSError:
        pass
    return record


def _sessions(base):
    folder = os.path.join(base, "sessions")
    try:
        names = sorted(os.listdir(folder), reverse=True)
    except OSError:
        return []
    return [n for n in names if _valid(n)]


def health_lines(atlas):
    """One short line per open or ended session whose last End failed (its
    `push.json` says ok False): `session <id> End failed: <detail>`. Empty
    when every session's End succeeded or none has tried yet."""
    out = []
    for sid in _sessions(atlas):
        where = os.path.join(atlas, "sessions", sid)
        try:
            with _open(os.path.join(where, "push.json"), "r",
                       encoding="utf-8") as fh:
                rec = json.load(fh)
        except (OSError, ValueError):
            continue
        if not isinstance(rec, dict) or rec.get("ok") is not False:
            continue
        detail = str(rec.get("detail") or "the merge or push failed").strip()
        detail = " ".join(detail.splitlines())[-300:]
        prefix = "session %s End failed: " % sid
        if not detail.startswith(prefix):
            detail = prefix + detail
        out.append(detail)
    return out


def push_failed(base, sid):
    """Does session `sid`'s push.json record a failed End?"""
    try:
        with _open(os.path.join(base, "sessions", sid, "push.json"), "r",
                   encoding="utf-8") as fh:
            rec = json.load(fh)
    except (OSError, ValueError):
        return False
    return isinstance(rec, dict) and rec.get("ok") is False


def chain_root(sid, base):
    """The tree a command or write for session `sid` works in: its branch
    worktree when there is one; an unended session with no branch gets one
    from local main (no network) here; an ended session keeps working in the
    main checkout (`base`) until it is reopened (which makes a fresh branch).
    Raises `Refused` when an open session's branch cannot be made (fail
    closed: never the main checkout); `base` outside git or for a bad id."""
    base = base or os.environ.get("TUTORBOARD_COURSES") or ""
    inner = _maybe_base(base) if base else None
    if inner and os.path.realpath(inner) != os.path.realpath(base):
        return inner
    sid = str(sid or "")
    if not sid:
        return base
    ws = workspace(sid, base) if (_valid(sid) and base) else None
    if ws:
        return ws["root"]
    abs_base = os.path.abspath(base) if base else base
    if not (abs_base and gitops.git_here(abs_base)) or not _valid(sid) \
            or not (os.path.realpath(_main_of(abs_base))
                    == os.path.realpath(abs_base)):
        return base
    rec = _session_rec(abs_base, sid)
    if rec is None or rec.get("ended"):
        return base
    got = ensure(sid, abs_base, strict=True)
    if got:
        return got["root"]
    raise Refused("session %s has no branch worktree" % sid)


def _session_rec(main, sid):
    """`sessions/<sid>/session.json` of the main checkout `main`, or None."""
    try:
        with _open(os.path.join(main, "sessions", sid, "session.json"), "r",
                   encoding="utf-8") as fh:
            rec = json.load(fh)
    except (OSError, ValueError):
        return None
    return rec if isinstance(rec, dict) else None
