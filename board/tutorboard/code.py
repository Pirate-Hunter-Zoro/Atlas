"""code.py -- a coding session: `board code`.

The owner writes code in a terminal (on a laptop, or on the host itself) and
the tutor coaches from the host. One git ref
carries it, `code/<session>`:

    board code <session> <path>...    hold these paths and watch them
    board code <session>              resume watching a session held here
    board code <session> --end [--title T]
                                      one commit of the held paths on main
    board code <session> --abandon    drop the ref and the registration
    board code --list                 the sessions held on this machine

A new hold on a checkout that is not the board's own (a laptop) fast-forwards
it first (`pull_first`), so the steps start from current main; a
refused pull is said and the hold goes on.

A registration, `~/.local/state/tutor-board/code/<session>.json`, is the
session on this machine: {session, subject, paths, base, last, step, root},
and `local` in host-local mode;
paths are repository-relative inside one subject. Each step: after `QUIET`
seconds without an mtime change the held paths are snapshot through a
temporary index (`GIT_INDEX_FILE`), so HEAD, the real index and main never
move; the commit-time gate (`audit.gate`) runs, then the subject's check,
and the step is pushed fast-forward to `refs/heads/code/<session>`. A
commit the loop did not make (a vibe push) is applied when the held paths
are unchanged since the last snapshot, else "both sides changed" waits.
`--end` takes `board-code.lock` in the git common directory (`lock_path`),
so two never overlap, and commits the held paths to main as one commit, then
pushes. The host's side of the ref (`vibe`, `step_of`, `edited`) and
the check and its output rules live here too.

host-local mode, where `<top>/sessions/<session>/session.json` exists (the
board's own checkout): each step goes to the local `refs/heads/code/<session>`
and is never pushed; the server's ear hears it there without the network. The
loop takes no step while a turn is answering the session (`answering`),
because it may be writing the held files. In do mode (`tutor_writes`, at the
turn's start or end) what changed under the turn is one step of its own,
taken as it ends and marked `by: tutor`, which the ear records without waking
a turn. In teach mode the tutor writes no held file, so a change made under
the turn is the owner's: an ordinary step after the quiet, which wakes one. The registration's `local` decides where the ref is
(`keeps_local`), never a local branch of that name alone. `--end` commits on main
exempt from its own session's hold (`gitops.commit(exempt=)`, which also sets
the pre-commit hook's `END_ENV`), pushes, deletes the local ref and clears
session.json `code`. A linked worktree of that checkout, or a branch other
than main, is refused.

The constraint: standard library only.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

from . import gitops, paths, platforms, sessionbranch, subjects

POLL = 2.0
QUIET = 10.0
# How often the loop asks origin for a commit it did not make.
FETCH_EVERY = 10.0
# How long `--end` waits for another `--end` to let go of `LOCK`, which lives in
# `git rev-parse --git-common-dir`: one per repository, its worktrees too.
LOCK_WAIT = 300
LOCK = "board-code.lock"

SESSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
# Never walked by the mtime poll.
SKIP_DIRS = (".git", "node_modules", "__pycache__", ".lake")

# The host's session store under the Atlas root: host-local mode.
SESSIONS = "sessions"

# A check's cap.
CHECK_SECONDS = 30 * 60

MAX_LINES = 40
MAX_LINE = 300
# An open subject's output: head and tail lines, bounded; failures are at
# the end.
OUT_HEAD = 40
OUT_TAIL = 120
OUT_BYTES = 16 * 1024
RELAY_LINE = re.compile(r"^RELAY:\s?(.*)$")
# Only the exception type: its message can print a value.
CRASH_LINE = re.compile(r"^([A-Za-z_][\w.]*(?:Error|Exception|Interrupt|Exit))\b")
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"
                     r"|\x1b[@-Z\\-_]")

USAGE = """\
board code <session> <path>...        hold these paths here and watch them:
                                      each pause of 10 s is a step on
                                      code/<session> with its check, pushed
                                      (kept local in the host's own checkout);
                                      main is pulled first, except there
board code <session>                  resume watching a session held here
board code <session> --end [--title T]
                                      commit the held paths to main as one
                                      commit, push, and drop code/<session>
board code <session> --abandon        drop code/<session> and the registration;
                                      the working tree is left as it is
board code --list                     the sessions held on this machine

Paths are relative to here or to the Atlas root, inside one course or
project."""


# ---------------------------------------------------------------------------
# git
# ---------------------------------------------------------------------------
def _git(top, *args, **kw):
    """`(code, text)`: stdout stripped on success, stdout and stderr on a
    failure. `env` adds to the environment, `input` is stdin. Never raises."""
    env = platforms.git_env(os.environ)
    env.update(kw.get("env") or {})
    try:
        p = subprocess.run(["git"] + list(args), cwd=top, env=env,
                           input=kw.get("input"), stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, universal_newlines=True,
                           timeout=kw.get("timeout", 120))
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, str(exc)
    if p.returncode == 0:
        return 0, (p.stdout or "").strip()
    return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()


def top_of(root):
    code, out = _git(root, "rev-parse", "--show-toplevel", timeout=10)
    return out if code == 0 else ""


def _ancestor(top, a, b):
    code, _ = _git(top, "merge-base", "--is-ancestor", a, b, timeout=30)
    return code == 0


def _tree_of(top, rev):
    code, out = _git(top, "rev-parse", "--verify", "--quiet", rev + "^{tree}")
    return out if code == 0 else ""


def ref(sid):
    return "refs/heads/code/%s" % sid


def tracking(sid):
    return "refs/remotes/origin/code/%s" % sid


def remote_tip(top, sid):
    """`(sha, error)`: `code/<sid>` as origin has it, fetched here. `("", "")`
    where origin has no such ref."""
    code, out = _git(top, "ls-remote", "--", "origin", ref(sid), timeout=60)
    if code != 0:
        return "", "could not ask origin for code/%s: %s" % (
            sid, (out.splitlines() or ["no answer"])[-1])
    sha = out.split()[0] if out.split() else ""
    if not sha:
        _git(top, "update-ref", "-d", tracking(sid))
        return "", ""
    if _git(top, "cat-file", "-e", sha + "^{commit}")[0] != 0:
        code, out = _git(top, "fetch", "--quiet", "--", "origin",
                         "+%s:%s" % (ref(sid), tracking(sid)), timeout=120)
        if code != 0:
            return "", "could not fetch code/%s: %s" % (
                sid, (out.splitlines() or ["no answer"])[-1])
    else:
        _git(top, "update-ref", tracking(sid), sha)
    return sha, ""


def local_tip(top, sid):
    """`code/<sid>` as this checkout keeps it itself, or "": a host-local
    session's ref, which is never pushed."""
    code, out = _git(top, "rev-parse", "--verify", "--quiet", ref(sid))
    return out if code == 0 else ""


def tip_of(top, sid, local):
    """`(sha, error)`: `code/<sid>` where the session keeps it, the local ref
    in host-local mode (no network), else origin's (`remote_tip`)."""
    if local:
        return local_tip(top, sid), ""
    return remote_tip(top, sid)


# ---------------------------------------------------------------------------
# host-local mode: the board's own checkout
# ---------------------------------------------------------------------------
def _stored(top, sid):
    # A session's store lives in the main checkout always; a branch worktree
    # never holds it.
    try:
        top = sessionbranch._main_of(top) or top
    except (OSError, ValueError):
        pass
    return os.path.isfile(os.path.join(top, SESSIONS, sid, "session.json"))


def mode(top, sid):
    """`(local, refusal)` for session `sid` in checkout `top`. `local` when
    `top` is the board's own checkout (or session `sid`'s branch worktree
    there), which holds session `sid`: code/<sid> stays local. Refused: a
    linked worktree of it that is not `session/<sid>` (the session codes in
    its own branch worktree or in the main checkout), and a branch other than
    main or `session/<sid>` (the commit goes to that branch)."""
    ws = sessionbranch.session_branch_at(top)
    if ws:
        ws_sid, _branch = ws
        main = sessionbranch._main_of(top)
        if _stored(main, sid):
            if ws_sid != sid:
                return True, ("this is the branch worktree of session %s, "
                              "not %s: code session %s in its own worktree or "
                              "in %s" % (ws_sid, sid, sid, main))
            return True, ""
        return False, ""
    code, out = _git(top, "rev-parse", "--git-dir", "--git-common-dir",
                     timeout=10)
    dirs = [os.path.realpath(os.path.join(top, l))
            for l in out.splitlines()] if code == 0 else []
    if len(dirs) == 2 and dirs[0] != dirs[1]:
        main = os.path.dirname(dirs[1])
        if _stored(main, sid):
            return True, ("this is a linked worktree of %s, whose board holds "
                          "session %s: code it there, on main" % (main, sid))
        return False, ""
    if not _stored(top, sid):
        return False, ""
    code, branch = _git(top, "symbolic-ref", "--quiet", "--short", "HEAD",
                        timeout=10)
    if code != 0 or branch != "main":
        return True, ("this checkout is on %s, not main: a session of this "
                      "board codes on main" % (branch if code == 0
                                               else "a detached HEAD"))
    return True, ""


def _store_top(top, sid):
    """The main checkout root `top` belongs to (the session's store lives
    there, never inside a session's branch worktree): `top` itself when it
    is not a session worktree."""
    try:
        if sessionbranch.is_workspace_top(top):
            main = sessionbranch._main_of(top)
            if main:
                return main
    except (OSError, ValueError):
        pass
    return top


def _ops_top(top, sid):
    """Where a coding session for board session `sid` works: its branch
    worktree when it has one and the session is open (a session ended before
    it codeds works on main, as before, its branch not made for it), else
    `top` (the main checkout)."""
    if not sessionbranch.is_workspace_top(top):
        from . import sessions                       # local: a cycle
        if not sessions.ID_RE.match(str(sid or "")):
            return top
        ws = sessionbranch.workspace(sid, top)
        if ws:
            rec = sessions.get(sid, _store_top(top, sid)) or {}
            if rec.get("ended"):
                return top
            return ws["root"]
    return top


# A running turn's heartbeat rewrites agent.json every 30 s (`runner/loop.py`).
TURN_STALE = 120.0


def _json(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return None
    return got if isinstance(got, dict) else None


def answering(top, sid, now=None):
    """Is a turn answering host session `sid` now: its `agent.json` has `owed`
    set, says `working` or `wrapping up`, and was written in the last
    `TURN_STALE` seconds. Such a turn may be writing the held files. `owed`
    alone is not enough: a turn nobody could take leaves it set, and only a
    step would wake the next one."""
    got = _json(os.path.join(top, SESSIONS, sid, "agent.json"))
    if not got or not got.get("owed") \
            or got.get("state") not in ("working", "wrapping up"):
        return False
    try:
        seen = float(got.get("last_seen") or 0)
    except (TypeError, ValueError):
        return False
    return (time.time() if now is None else now) - seen < TURN_STALE


def tutor_writes(top, sid):
    """May a turn write the held files of host session `sid`: its session.json
    `mode` is `do`. In teach mode the tutor withholds the code, so a held file
    that changes is the owner's."""
    got = _json(os.path.join(top, SESSIONS, sid, "session.json")) or {}
    return str(got.get("mode") or "").strip().lower() == "do"


def keeps_local(top, sid):
    """Does session `sid` keep `code/<sid>` in this checkout, never pushed?
    Its registration here says, else session.json `code`; with neither, a
    local ref in the board's own checkout (`mode`). A local branch of that
    name alone (a `git checkout code/<sid>`) is not the session's."""
    rec = read(sid, top)
    if rec:
        return bool(rec.get("local"))
    if not SESSION_RE.match(str(sid or "")):
        return False
    stored = _json(os.path.join(top, SESSIONS, sid, "session.json")) or {}
    held = stored.get("code")
    if isinstance(held, dict) and held.get("ref"):
        return bool(held.get("local"))
    return bool(local_tip(top, sid)) and mode(top, sid)[0]


def _unhold(top, sid, text):
    """Clear host session `sid`'s session.json `code` and leave a non-waking
    `[unheld]` line. The ear never releases a local ref, so `--end` and
    `--abandon` do it; nothing in the working tree moves."""
    from . import sessions
    try:
        where = sessions.path(sid, top)
        if not where:
            return
        sessions.set_code(sid, None, base=top)
        sessions._line(where, "[unheld] " + text, "unheld", ref=ref(sid))
    except Exception:                                        # noqa: BLE001
        pass


# ---------------------------------------------------------------------------
# registrations
# ---------------------------------------------------------------------------
def reg_dir():
    return os.path.join(paths.STATE_DIR, "code")


def reg_path(sid):
    return os.path.join(reg_dir(), sid + ".json")


def _same(a, b):
    return os.path.realpath(a or "") == os.path.realpath(b or "")


def read(sid, top=None):
    """The registration of session `sid` on this machine, or None. With
    `top`, only one made for that checkout (or for the session's branch
    worktree of it: the registration keeps the main root, the work lives in
    the worktree)."""
    if not SESSION_RE.match(str(sid or "")):
        return None
    try:
        with open(reg_path(sid), "r", encoding="utf-8") as fh:
            rec = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(rec, dict) or not isinstance(rec.get("paths"), list):
        return None
    if top and rec.get("root") and not _same(rec["root"], top):
        if not _same(_ops_top(rec["root"], rec.get("session") or sid), top):
            return None
    return rec


def registrations(top=None):
    """Every registration on this machine, for `top` only where given."""
    try:
        names = sorted(os.listdir(reg_dir()))
    except OSError:
        return []
    out = []
    for name in names:
        if name.endswith(".json"):
            rec = read(name[:-len(".json")], top)
            if rec:
                out.append(rec)
    return out


def held(top):
    """Repository-relative paths an open coding session holds in `top`."""
    out = []
    for rec in registrations(top):
        out.extend(p for p in rec.get("paths") or [] if isinstance(p, str) and p)
    return sorted(set(out))


def _save(rec):
    path = reg_path(rec["session"])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(rec, fh, indent=2, sort_keys=True)
        fh.write("\n")
    os.replace(path + ".tmp", path)


def forget(sid):
    try:
        os.remove(reg_path(sid))
    except OSError:
        pass


def _under(rel, base):
    return rel == base or rel.startswith(base + "/")


# ---------------------------------------------------------------------------
# what may be held
# ---------------------------------------------------------------------------
def subject_of(rel):
    """`courses/X`, `projects/X` or `media/X` for a repository-relative path, or ""."""
    parts = rel.split("/")
    if len(parts) >= 2 and parts[0] in dict(subjects.DIRS) and parts[1] \
            and not parts[1].startswith("."):
        return parts[0] + "/" + parts[1]
    return ""


def resolve(top, words, cwd=None, others=None):
    """`(paths, subject, problems)` for `board code`'s path words, relative to
    `cwd` else `top`, inside one subject. Refused: no words, the
    subject itself, ignored or audit-refused, two
    subjects, or held by another session here (`others`). All problems at
    once."""
    from . import audit
    real = os.path.realpath(top)
    found, problems = [], []
    if not words:
        return [], "", ["no paths: name what you will write, "
                        "`board code <session> <path>...`"]
    cwd_in = bool(cwd) and (os.path.realpath(cwd) == real
                            or os.path.realpath(cwd).startswith(real + os.sep))
    for w in words:
        cand = None
        for base in ([cwd] if cwd_in else []) + [top]:
            full = os.path.realpath(os.path.join(base, w))
            if os.path.lexists(full):
                cand = full
                break
        if cand is None:
            problems.append("%s is not there, here or under the Atlas root"
                            % w)
            continue
        rel = os.path.relpath(cand, real).replace(os.sep, "/")
        if rel == "." or rel.startswith("../") or rel == "..":
            problems.append("%s is outside the Atlas checkout" % w)
            continue
        subject = subject_of(rel)
        if not subject:
            problems.append("%s is not inside a course, project or media subject" % rel)
            continue
        if rel == subject:
            problems.append("%s is the whole subject; name the directories or "
                            "files you will write inside it" % rel)
            continue
        if _git(top, "check-ignore", "-q", "--", rel)[0] == 0:
            problems.append("git ignores %s, so a step could never carry it"
                            % rel)
            continue
        said = audit.problems(rel)
        if said:
            problems.extend(said)
            continue
        if rel not in found:
            found.append(rel)
    # A path inside another held one adds nothing.
    found = [p for p in found
             if not any(q != p and _under(p, q) for q in found)]
    subjects = sorted(set(subject_of(p) for p in found))
    if len(subjects) > 1:
        problems.append("the paths are in %d subjects (%s); a coding session "
                        "holds paths in one" % (len(subjects),
                                                ", ".join(subjects)))
    for sid, theirs in sorted((others or {}).items()):
        for p in found:
            for q in theirs or []:
                if _under(p, q) or _under(q, p):
                    problems.append("%s is already held by coding session %s "
                                    "(%s)" % (p, sid, q))
    if problems:
        return [], "", problems
    return sorted(found), subjects[0], []


def start(top, sid, words, cwd=None, now=None):
    """`(registration, problems)`: register a session, or resume one held
    here. Writes only the registration; nothing in git moves."""
    if not SESSION_RE.match(str(sid or "")):
        return None, ["%r is not a session id (letters, digits, - and _)"
                      % (sid,)]
    rec = read(sid)
    if rec and not _same(rec.get("root"), top):
        return None, ["session %s is held in %s, not here" % (sid, rec.get("root"))]
    local, why = mode(top, sid)
    if why:
        return None, [why]
    if rec and not words:
        return rec, []
    others = dict((r["session"], r["paths"]) for r in registrations()
                  if r.get("session") != sid)
    found, subject, problems = resolve(top, words, cwd, others)
    if problems:
        return None, problems
    if rec:
        if found == sorted(rec["paths"]):
            return rec, []
        return None, ["session %s already holds %s. `board code %s --end` or "
                      "`--abandon` it before holding other paths"
                      % (sid, ", ".join(rec["paths"]), sid)]
    from . import worktree
    busy = worktree.busy_reason(top)
    if busy:
        return None, ["%s, so nothing is held" % busy]
    code, base = _git(top, "rev-parse", "HEAD")
    if code != 0:
        return None, ["this checkout has no commit to start from"]
    rec = {"session": sid, "subject": subject, "paths": found, "base": base,
           "last": base, "step": 0, "root": os.path.realpath(top),
           "started": round(float(now or time.time()), 3)}
    if local:
        rec["local"] = True
        # A local session started on main keeps its steps and its --end on
        # main only when its board session has no branch worktree: one held
        # on the session's own branch worktree keeps them (and commits them
        # on session/<id>) there.
        steps_main = True
        if sessionbranch.session_branch_at(top):
            steps_main = False
            rec["worktree"] = os.path.realpath(top)
        elif sessionbranch.is_workspace_top(top):
            steps_main = True
        else:
            from . import sessions                       # local: a cycle
            main_top = _store_top(top, sid)
            srec = sessions.get(sid, main_top) or {}
            if not srec.get("ended") and sessionbranch.workspace(
                    sid, main_top) is not None:
                steps_main = False
        if steps_main:
            rec["steps_on"] = "main"
    _save(rec)
    return rec, []


# ---------------------------------------------------------------------------
# trees through a temporary index
# ---------------------------------------------------------------------------
class _Index(object):
    """A scratch index, removed on exit. `env` points git at it."""

    def __enter__(self):
        self.dir = tempfile.mkdtemp(prefix="board-code-")
        self.env = {"GIT_INDEX_FILE": os.path.join(self.dir, "index")}
        return self

    def __exit__(self, *exc):
        shutil.rmtree(self.dir, ignore_errors=True)
        return False


def _present(top, held_paths, env):
    """The held paths `git add` can be given: on disk, or in the index."""
    out = []
    for p in held_paths:
        if os.path.lexists(os.path.join(top, p)) or _git(
                top, "ls-files", "--error-unmatch", "--", p, env=env)[0] == 0:
            out.append(p)
    return out


def _fill(top, start, held_paths, env):
    """`read-tree <start>`, then the held paths as the working tree has them.
    "" or the error."""
    code, out = _git(top, "read-tree", start, env=env)
    if code != 0:
        return "read-tree failed: %s" % out
    there = _present(top, held_paths, env)
    if there:
        code, out = _git(top, "add", "-A", "--", *there, env=env)
        if code != 0:
            return "git add failed: %s" % out
    return ""


def tree(top, start, held_paths):
    """`(tree, error)`: `start`'s tree with the held paths as on disk."""
    with _Index() as ix:
        err = _fill(top, start, held_paths, ix.env)
        if err:
            return "", err
        code, out = _git(top, "write-tree", env=ix.env)
        return (out, "") if code == 0 else ("", "write-tree failed: %s" % out)


def _changed(top, a, b, held_paths=None):
    """Paths that differ between two tree-ishes, under `held_paths` if given."""
    args = ["diff-tree", "-r", "--name-only", "--no-renames", a, b]
    if held_paths:
        args += ["--"] + list(held_paths)
    code, out = _git(top, *args)
    return [l for l in out.splitlines() if l.strip()] if code == 0 else []


def gate(top, held_paths):
    """Every refusal the commit-time gate gives what the held paths change
    against HEAD: the audit, as `.githooks/pre-commit` asks it (`audit.gate`). `[]` is a pass. A gate
    that cannot run refuses."""
    from . import audit
    with _Index() as ix:
        err = _fill(top, "HEAD", held_paths, ix.env)
        if err:
            return ["the gate could not stage the step: %s" % err]
        old = os.environ.get("GIT_INDEX_FILE")
        os.environ["GIT_INDEX_FILE"] = ix.env["GIT_INDEX_FILE"]
        try:
            return audit.gate(top, top, False)
        except Exception as exc:                             # noqa: BLE001
            return ["the gate failed (%s), so nothing was sent"
                    % type(exc).__name__]
        finally:
            if old is None:
                os.environ.pop("GIT_INDEX_FILE", None)
            else:
                os.environ["GIT_INDEX_FILE"] = old


def apply(top, last, tip, held_paths):
    """Bring the held paths to `tip`: `git checkout <tip> -- <paths>` through a
    scratch index, and a file `tip` removed is removed. "" or the error."""
    gone = _changed(top, last, tip, held_paths)
    code, out = _git(top, "ls-tree", "-r", "--name-only", tip, "--",
                     *held_paths)
    keep = [l for l in out.splitlines() if l.strip()] if code == 0 else []
    with _Index() as ix:
        code, out = _git(top, "read-tree", tip, env=ix.env)
        if code != 0:
            return "read-tree failed: %s" % out
        if keep:
            code, out = _git(top, "checkout", tip, "--", *keep, env=ix.env)
            if code != 0:
                return "checkout failed: %s" % out
    for rel in gone:
        if rel not in keep:
            try:
                os.remove(os.path.join(top, rel))
            except OSError:
                pass
    return ""


# ---------------------------------------------------------------------------
# the host's side of the ref: a vibe push, and the held files it keeps current
# ---------------------------------------------------------------------------
VIBE = "from the host"


def _blob(top, rev, rel):
    code, out = _git(top, "rev-parse", "--verify", "--quiet",
                     "%s:%s" % (rev, rel))
    return out if code == 0 else ""


def edited(top, since, held_paths):
    """Held files the working tree changed against commit `since`."""
    here, err = tree(top, since, held_paths)
    if err:
        return None
    return _changed(top, since, here, held_paths)


def vibe(top, sid, held_paths, since, message):
    """Push the working tree's held files to `code/<sid>` from the host (D17).
    `(sha, said)`; sha "" when nothing was pushed.

    The parent is origin's tip; the tree is that tip's plus the held files
    changed since `since` (`code.seen`, else HEAD). A file the tip changed
    differently is refused by name. Gated first; fast-forward only. A
    host-local session's ref is here (`keeps_local`): its loop takes the held
    files as they are in this working tree, so nothing is pushed. With no
    `message`, it is `save: <changed files>` (`gitops.save_message`).
    """
    if keeps_local(top, sid):
        return "", ("nothing to push: session %s codes in this checkout, so "
                    "the held files here are its own and its loop takes them "
                    "as the next step" % sid)
    tip, err = remote_tip(top, sid)
    if err:
        return "", err
    if not tip:
        return "", ("code/%s is not on origin: the coding session ended or "
                    "has not pushed a step yet, so nothing was pushed" % sid)
    here, err = tree(top, since, held_paths)
    if err:
        return "", "could not read the held paths against %s: %s" % (
            since[:12], err)
    mine = _changed(top, since, here, held_paths)
    if not mine:
        return "", "nothing to push: the held files are as code/%s has them" % sid
    theirs = set(_changed(top, since, tip, held_paths))
    clash = [f for f in mine if f in theirs
             and _blob(top, here, f) != _blob(top, tip, f)]
    if clash:
        return "", ("both sides changed: %s, here and on code/%s since %s. "
                    "Nothing was pushed. Bring the ref's version in first "
                    "(`git restore --source=%s --worktree -- <file>`), redo the "
                    "edit, and push again." % (", ".join(clash), sid,
                                               since[:12], tip[:12]))
    refused = gate(top, held_paths)
    if refused:
        return "", ("the commit-time gate refuses it, so nothing was pushed:\n  "
                    + "\n  ".join(refused))
    with _Index() as ix:
        code, out = _git(top, "read-tree", tip, env=ix.env)
        if code != 0:
            return "", "read-tree failed: %s" % out
        there = [f for f in mine if os.path.lexists(os.path.join(top, f))]
        gone = [f for f in mine if f not in there]
        if there:
            code, out = _git(top, "add", "--", *there, env=ix.env)
            if code != 0:
                return "", "git add failed: %s" % out
        if gone:
            _git(top, "rm", "--cached", "-q", "--ignore-unmatch", "--", *gone,
                 env=ix.env)
        code, new = _git(top, "write-tree", env=ix.env)
        if code != 0:
            return "", "write-tree failed: %s" % new
    if new == _tree_of(top, tip):
        return "", "nothing to push: the held files are as code/%s has them" % sid
    said = (message or "").strip() or gitops.save_message(mine)
    msg = "%s\n\n%s\nsession: %s\nfiles: %s\n" % (
        said.splitlines()[0], VIBE, sid, ", ".join(mine))
    code, sha = _git(top, "commit-tree", new, "-p", tip, "-F", "-", input=msg)
    if code != 0:
        return "", "commit-tree failed: %s" % sha
    code, out = _git(top, "push", "--quiet", "--", "origin",
                     "%s:%s" % (sha, ref(sid)), timeout=180)
    if code != 0:
        return "", "the push to code/%s failed: %s" % (
            sid, (out.splitlines() or ["no answer"])[-1])
    _git(top, "update-ref", tracking(sid), sha)
    return sha, "pushed %s to code/%s: %s" % (sha[:12], sid, ", ".join(mine))


# A step's line when a turn's edit made it (`Loop.tick`).
BY_TUTOR = "by: tutor"


def step_of(top, sha):
    """What a commit on a code ref says of itself: `{step, subject, paths,
    title, vibe, tutor}`. `step` is 0 for a commit that is not a step (a vibe
    push); `tutor` when a turn's own edit made the step."""
    _, body = _git(top, "log", "-1", "--format=%B", sha)
    lines = body.splitlines()
    out = {"step": 0, "subject": "", "paths": [],
           "title": lines[0].strip() if lines else "",
           "vibe": VIBE in lines,
           "tutor": BY_TUTOR in [l.strip() for l in lines]}
    for line in lines:
        m = re.match(r"^Step (\d+)$", line.strip())
        if m:
            out["step"] = int(m.group(1))
        elif line.startswith("subject: "):
            out["subject"] = line[len("subject: "):].strip()
        elif line.startswith("paths: "):
            out["paths"] = [p.strip() for p in line[len("paths: "):].split(",")
                            if p.strip()]
    return out


# ---------------------------------------------------------------------------
# the check
# ---------------------------------------------------------------------------
def check_spec(spec, files):
    """`(check, problems)`: the subject's declared check, made concrete for
    these held paths. Pure. `one` when exactly one held path fills it, else
    `all`. Placeholders are subject paths, never options: `{dir}`, `{file}`,
    `{module}` (dotted, extension dropped: `Exercises.Sets.E01`). `files` is
    `[(rel, is_dir)]`, relative to the subject.
    """
    if not spec:
        return None, []
    one, every = spec.get("one"), spec.get("all")
    if one and len(files or []) == 1:
        rel, is_dir = files[0]
        values = {"{dir}": rel if is_dir else (os.path.dirname(rel) or "."),
                  "{module}": os.path.splitext(rel)[0].replace("/", ".")}
        if not is_dir:
            values["{file}"] = rel
        argv, bad = [], []
        for word in one:
            for hole in re.findall(r"\{[^}]*\}", word):
                val = values.get(hole)
                if val is None:
                    bad.append("%s needs a held file, and %s is a directory"
                               % (hole, rel))
                    continue
                if (val != "." and _rel(val) != val) \
                        or val.startswith("-") or "{" in val:
                    bad.append("%r is not a path a check may be given" % val)
                    continue
                word = word.replace(hole, val)
            argv.append(word)
        if not bad:
            return {"spec": "one", "argv": argv}, []
        if not every:
            return None, bad
    if every:
        return {"spec": "all", "argv": list(every)}, []
    return None, ["the subject's check has only `one`, which needs exactly "
                  "one held path"]


def check_label(chk):
    """How a check is written in a message."""
    if not chk:
        return "none"
    if chk.get("script"):
        return chk["script"]
    return " ".join(chk.get("argv") or [])


def _program_ok(word, tracked_paths):
    from .course import config
    if word in config.CHECK_PROGRAMS:
        return True
    return config.check_program(word) and word in set(tracked_paths or ())


def tracked(root):
    """Subject-relative paths tracked and unchanged at HEAD, that resolve
    inside the subject: a tracked symlink to another subject's script is not
    this subject's check."""
    def lines(*args):
        code, out = _git(root, *args, timeout=30)
        return [x for x in out.split("\0") if x] if code == 0 else []
    have = set(lines("ls-files", "-z", "--", "."))
    changed = set(lines("diff", "--name-only", "-z", "--relative", "HEAD",
                        "--", "."))
    real = os.path.realpath(root)
    return set(p for p in have - changed
               if os.path.realpath(os.path.join(real, p)).startswith(real + os.sep))


def _rel(value):
    """A path inside a subject, normalized, or None."""
    out = str(value or "").strip().replace("\\", "/").lstrip("/")
    while out.startswith("./"):
        out = out[2:]
    out = out.rstrip("/")
    if not out or out == "." or ".." in out.split("/") or out.startswith("~"):
        return None
    return out


_PATH_RE = re.compile(r"(?<![\w.~:/-])(?:~/|/)(?:[^\s/:'\"]+/)*[^\s/:'\",;)]+")
_CTRL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def public(text, limit=MAX_LINE):
    """`text` fit for a public commit: control characters go, paths become
    `<path>`, cut to `limit`."""
    s = _CTRL_RE.sub("", str(text or "")).strip()
    s = _PATH_RE.sub("<path>", s)
    if len(s) > limit:
        s = s[:limit - 1].rstrip() + "\u2026"
    return s


def relay_lines(text):
    """The `RELAY:` lines of a program's output, prefix dropped, each through
    `public`, at most `MAX_LINES`."""
    out = []
    for line in (text or "").splitlines():
        m = RELAY_LINE.match(line.rstrip("\r"))
        if not m:
            continue
        said = public(m.group(1), MAX_LINE)
        if said and len(out) < MAX_LINES:
            out.append(said)
    return out


def check_output(text, root, top=None):
    """`{output, output_total, output_cut}`: a check's output fit for a
    public commit. Pure. Control codes go; subject and repository paths
    become relative, other paths `<path>` (`public`); head and tail lines are
    kept within `OUT_BYTES`, the cut marked.
    """
    prefixes = []
    for base in (root, os.path.realpath(root) if root else "",
                 top, os.path.realpath(top) if top else ""):
        if base and base not in prefixes:
            prefixes.append(base.rstrip("/"))
    prefixes.sort(key=len, reverse=True)
    pats = [re.compile(re.escape(b) + r"(?:/|(?![\w.-]))") for b in prefixes]
    kept = []
    for raw in (text or "").splitlines():
        line = ANSI_RE.sub("", raw.rstrip("\r")).expandtabs(4)
        for pat in pats:
            line = pat.sub(lambda m: "" if m.group(0).endswith("/") else ".",
                           line)
        indent = len(line) - len(line.lstrip(" "))
        said = public(line, MAX_LINE - min(indent, 40))
        if not said:
            continue
        kept.append(" " * min(indent, 40) + said)
    total = len(kept)
    if total > OUT_HEAD + OUT_TAIL:
        head, tail = kept[:OUT_HEAD], kept[-OUT_TAIL:]
    else:
        head, tail = kept, []
    size = sum(len(x) + 1 for x in head + tail)
    while size > OUT_BYTES and (head or tail):
        gone = head.pop() if head else tail.pop(0)
        size -= len(gone) + 1
    cut = total - len(head) - len(tail)
    out = head + (["… %d line%s cut …" % (cut, "" if cut == 1 else "s")]
                  if cut else []) + tail
    return {"output": out, "output_total": total, "output_cut": cut}


def crash_type(text):
    """The exception type a traceback ended on, or ""."""
    for line in reversed((text or "").strip().splitlines()):
        m = CRASH_LINE.match(line.strip())
        if m:
            return m.group(1).rsplit(".", 1)[-1]
    return ""


def check_argv(root, rel):
    """The argv that runs the subject script `root/rel` without a shell: Python
    through this interpreter (`sys.executable`), a batch file as itself, bash
    only where bash exists, and a readable error on Windows for a script type
    that cannot run there."""
    path = os.path.join(root, rel)
    ext = os.path.splitext(rel)[1].lower()
    if ext == ".py":
        py = sys.executable or ("python" if platforms.is_windows()
                                else "python3")
        return [py, path]
    if platforms.is_windows():
        if ext in (".cmd", ".bat"):
            return [path]
        if ext == ".sh":
            bash = shutil.which("bash")
            if not bash:
                raise ValueError(
                    "%s is a .sh script and bash is not installed on Windows; "
                    "write the check in Python or provide bash" % rel)
            return [bash, path]
        raise ValueError(
            "%s cannot be run as a check on Windows; use a .py, .cmd or .bat "
            "script" % rel)
    if ext == ".sh" or not os.access(path, os.X_OK):
        return ["bash", path]
    return [path]


def _argv_env(root, chk, cfg_path=None):
    """`(argv, env)` for a check, run without a shell. A check word that is a
    workspace script is resolved through `check_argv`; on Windows the python
    launchers resolve to this interpreter (`sys.executable`)."""
    env = dict(os.environ)
    if chk.get("script"):
        argv = check_argv(root, chk["script"])
    else:
        argv = list(chk.get("argv") or [])
        from .course import config
        if argv:
            head = argv[0]
            if head in config.CHECK_PROGRAMS:
                if platforms.is_windows() and head in ("python3", "python", "py"):
                    argv[0] = sys.executable or head
            else:
                argv = check_argv(root, head) + argv[1:]
    if platforms.is_windows() and argv and platforms.is_batch(argv[0]):
        # Windows starts a .cmd/.bat through cmd.exe, which parses the path
        # and every argument as a command line: metacharacters there would be
        # executed, not passed. Refuse anything that is not a plain literal.
        if not platforms.batch_path_safe(argv[0]):
            raise ValueError(
                "%s has shell metacharacters in its path and cannot be run "
                "as a check" % argv[0])
        for word in argv[1:]:
            if not platforms.cmd_arg_safe(word):
                raise ValueError(
                    "%r cannot be passed to the batch check %s; cmd.exe "
                    "would interpret it" % (word, os.path.basename(argv[0])))
    if cfg_path:
        env["PATH"] = os.pathsep.join(list(cfg_path) + [env.get("PATH", "")])
    return argv, env


def run_check(root, chk, run=subprocess.run, timeout=CHECK_SECONDS,
              path=None):
    """Run a check here, from the subject's root: `{exit, relay, crash,
    seconds, output, output_total, output_cut}` (`check_output`). `chk` is `{"spec", "argv"}`, `{"script"}` or a script path.
    """
    if isinstance(chk, str):
        chk = {"script": chk}
    try:
        argv, env = _argv_env(root, chk, path)
    except ValueError as exc:
        return {"exit": 127, "relay": [], "seconds": 0.0,
                "output": ["check not run: %s" % exc],
                "output_total": 1, "output_cut": 0}
    t0 = time.time()
    try:
        p = run(argv, cwd=root, env=env, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                universal_newlines=True, timeout=timeout)
        code, out, err = p.returncode, p.stdout or "", p.stderr or ""
    except subprocess.TimeoutExpired:
        code, out, err = 124, "", "TimeoutExpired"
    except OSError as exc:
        code, out, err = 127, "", type(exc).__name__
    got = {"exit": code, "relay": relay_lines(out),
           "seconds": round(time.time() - t0, 1)}
    got.update(check_output(out + err, root, top_of(root) or None))
    if code != 0:
        crash = crash_type(out + err)
        if crash:
            got["crash"] = crash
    return got


def step_check(top, rec, run=subprocess.run):
    """The subject's check over the held paths: `state` pass, fail or none;
    `label`; `why` where none; and what `run_check` returns.
    """
    from .course import config
    sroot = os.path.join(top, rec["subject"])
    cfg = config.read_config(sroot)
    spec = cfg.get("check")
    if not spec:
        return {"state": "none", "label": "none",
                "why": "the subject's tutorboard.json declares no check"}
    rels = []
    for p in rec["paths"]:
        sub = p[len(rec["subject"]) + 1:]
        rels.append((sub, os.path.isdir(os.path.join(top, p))))
    chk, bad = check_spec(spec, rels)
    if not chk:
        return {"state": "none", "label": "none", "why": "; ".join(bad)}
    if not _program_ok(chk["argv"][0], tracked(sroot)):
        return {"state": "none", "label": check_label(chk),
                "why": "it runs %s, which is not tracked and unchanged at HEAD"
                       % chk["argv"][0]}
    got = run_check(sroot, chk, run=run, path=spec.get("path"))
    got["state"] = "pass" if got["exit"] == 0 else "fail"
    got["label"] = check_label(chk)
    return got


def message(rec, n, changed, got, ran_at, tutor=False):
    """A step's commit message. Public: every line in it is a file name, a
    number, or what `run_check` already made public. `tutor` when a turn's
    own edit made the step (`BY_TUTOR`)."""
    state = got.get("state") or "none"
    shown = ", ".join(changed[:3]) + (" and %d more" % (len(changed) - 3)
                                      if len(changed) > 3 else "")
    lines = ["Step %d (check: %s%s): %s" % (n, state, ", by the tutor"
                                            if tutor else "", shown), "",
             "Step %d" % n] + ([BY_TUTOR] if tutor else []) + [
             "check: %s" % state,
             "session: %s" % rec["session"],
             "subject: %s" % rec["subject"],
             "paths: %s" % ", ".join(rec["paths"]),
             "files: %s" % ", ".join(changed),
             "ran_at: %s" % (ran_at or "unknown")]
    if state != "none":
        lines.append("command: %s" % got.get("label"))
        lines.append("exit: %s%s" % (got.get("exit"), ", " + got["crash"]
                                     if got.get("crash") else ""))
    elif got.get("why"):
        lines.append("why none: %s" % got["why"])
    for line in got.get("relay") or []:
        lines.append("RELAY: %s" % line)
    if got.get("output") is not None:
        lines.append("output: %d line(s)%s" % (
            got.get("output_total") or 0,
            ", %d cut from the middle" % got["output_cut"]
            if got.get("output_cut") else ""))
        lines.extend("    " + x for x in got["output"])
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# the loop
# ---------------------------------------------------------------------------
def signature(top, held_paths):
    """`(signature, newest mtime)` of everything under the held paths."""
    sig, newest = [], 0.0
    for p in held_paths:
        full = os.path.join(top, p)
        if not os.path.lexists(full):
            sig.append((p, "missing"))
            continue
        todo = [full]
        while todo:
            here = todo.pop()
            try:
                st = os.lstat(here)
            except OSError:
                continue
            sig.append((os.path.relpath(here, top), st.st_mtime_ns, st.st_size))
            newest = max(newest, st.st_mtime)
            if os.path.isdir(here) and not os.path.islink(here):
                try:
                    names = os.listdir(here)
                except OSError:
                    continue
                todo.extend(os.path.join(here, n) for n in names
                            if n not in SKIP_DIRS)
    return tuple(sorted(sig, key=str)), newest


class Loop(object):
    """One registered session, watched. `tick()` is one poll."""

    def __init__(self, top, rec, say=print, clock=time.time,
                 run=subprocess.run):
        self.top, self.rec, self.say, self.clock, self.run = (
            top, rec, say, clock, run)
        # The session's own store (its session.json, agent.json, lines) is
        # in the main checkout, also when `top` is the session's branch
        # worktree: read there. A host-local session's held files and code ref
        # live on main unless its registration named its branch worktree.
        if rec.get("local") and not rec.get("worktree") \
                and not sessionbranch.is_workspace_top(top):
            self.top = top
        self.store = _store_top(top, rec.get("session") or "")
        self.sig = None
        self.changed_at = 0.0
        self.checked = None
        self.fetched_at = None
        self.retry_at = 0.0
        self.waiting = None
        self.stopped = False
        self.owing = False
        # The held files' signature as a turn began, and the one it left them
        # at: that step is the turn's own, in do mode only (`writes`).
        self.before = None
        self.writes = False
        self.turn_sig = None
        self.said = set()

    def _once(self, line):
        if line not in self.said:
            self.said.add(line)
            self.say(line)

    def tick(self, fetch=None):
        """Fetch when due (or when `fetch`), then snapshot after the quiet.
        True when a step was pushed."""
        now = self.clock()
        if fetch or (fetch is None and (self.fetched_at is None
                                        or now - self.fetched_at >= FETCH_EVERY)):
            self.fetched_at = now
            self.remote()
        if self.stopped or self.waiting:
            return False
        if self.rec.get("local") and answering(self.store, self.rec["session"]):
            if not self.owing:
                self.say("the tutor is answering session %s: the next step "
                         "waits for its turn to end" % self.rec["session"])
                self.before = signature(self.top, self.rec["paths"])[0]
                self.writes = tutor_writes(self.store, self.rec["session"])
            self.owing = True
            return False
        sig, newest = signature(self.top, self.rec["paths"])
        if self.owing:
            self.owing = False
            # The turn changed the held files in do mode: its own step, taken
            # now, so the owner's next edit is a step of theirs. In teach mode
            # the change is the owner's, taken after the quiet, and it wakes.
            if sig != self.before and (
                    self.writes or tutor_writes(self.store, self.rec["session"])):
                self.turn_sig = sig
        if sig != self.sig:
            if self.sig is not None:
                self.changed_at = now
            self.sig = sig
        tutor = sig == self.turn_sig
        if (not tutor and now - max(newest, self.changed_at) < QUIET) \
                or now < self.retry_at:
            return False
        if sig == self.checked:
            return False
        self.checked = sig
        return self.snapshot(tutor=tutor)

    def remote(self):
        """Apply a commit on `code/<session>` the loop did not make."""
        rec, top = self.rec, self.top
        sid = rec["session"]
        tip, err = tip_of(top, sid, rec.get("local"))
        if err:
            self._once(err)
            return
        if not tip:
            if rec.get("pushed"):
                self.say("code/%s is gone from %s: the session was ended "
                         "or abandoned elsewhere. Stopped watching; the "
                         "registration stays until `board code %s --abandon`."
                         % (sid, "here" if rec.get("local") else "origin",
                            sid))
                self.stopped = True
            return
        if tip == rec["last"]:
            self.waiting = None
            return
        if not _ancestor(top, rec["last"], tip):
            if _ancestor(top, tip, rec["last"]):
                return
            self._once("code/%s moved to %s, which does not hold the last "
                       "step %s. Waiting; `--end` or `--abandon` settles it."
                       % (sid, tip[:12], rec["last"][:12]))
            self.waiting = tip
            return
        ok, said = settle(top, rec, tip)
        if ok:
            self.waiting = None
            self.checked = None
            self.say(said)
        else:
            self.waiting = tip
            self._once(said)

    def snapshot(self, tutor=False):
        """One step of the held paths as they are; `tutor` when a turn's own
        edit made it. True when it landed."""
        rec, top = self.rec, self.top
        parent = rec["last"]
        new, err = tree(top, parent, rec["paths"])
        if err:
            self.say("step not sent: %s" % err)
            return False
        if new == _tree_of(top, parent):
            return False
        changed = _changed(top, parent, new)
        refused = gate(top, rec["paths"])
        if refused:
            self.say("step not sent, the commit-time gate refuses it:")
            for line in refused:
                self.say("  " + line)
            return False
        n = int(rec.get("step") or 0) + 1
        self.say("step %d: %s -- running the check" % (n, ", ".join(changed[:6])))
        got = step_check(top, rec, run=self.run)
        code, ran_at = _git(top, "rev-parse", "--short", "HEAD")
        msg = message(rec, n, changed, got, ran_at if code == 0 else "",
                      tutor=tutor)
        code, sha = _git(top, "commit-tree", new, "-p", parent, "-F", "-",
                         input=msg)
        if code != 0:
            self.say("step not sent: commit-tree failed: %s" % sha)
            return False
        if rec.get("local"):
            # Never pushed: the ear hears it here. Moved only from `parent`,
            # or created only where it is not there yet. A host-local session
            # started on main keeps its steps on main (`steps_on`), so `--end`
            # commits them there; a registration naming a branch worktree's
            # steps stays there.
            code, out = _git(top, "update-ref", "-m", "board code: step %d" % n,
                             ref(rec["session"]), sha,
                             parent if rec.get("pushed") else "")
        else:
            code, out = _git(top, "push", "--quiet", "--", "origin",
                             "%s:%s" % (sha, ref(rec["session"])), timeout=180)
        if code != 0:
            self.say("step %d is not on code/%s (%s); tried again shortly"
                     % (n, rec["session"],
                        (out.splitlines() or ["no answer"])[-1]))
            self.checked = None
            self.retry_at = self.clock() + FETCH_EVERY
            self.fetched_at = None
            return False
        if not rec.get("local"):
            _git(top, "update-ref", tracking(rec["session"]), sha)
        if rec.get("local") and not rec.get("worktree"):
            from . import sessions as _sessions          # local: a cycle
            _store = _store_top(top, rec["session"])
            _srec = _sessions.get(rec["session"], _store) or {}
            if _srec.get("ended") or sessionbranch.workspace(
                    rec["session"], _store) is None:
                rec["steps_on"] = "main"
        rec.update(last=sha, step=n, pushed=True)
        _save(rec)
        for line in got.get("relay") or []:
            self.say("  RELAY: " + line)
        self.say("step %d %s code/%s: check %s%s%s" % (
            n, "on" if rec.get("local") else "pushed to", rec["session"],
            got.get("state"),
            "" if got.get("state") == "none" else ", exit %s" % got.get("exit"),
            " (the tutor's edit)" if tutor else ""))
        return True


def settle(top, rec, tip):
    """Take `tip`, a commit on `code/<session>` after `last`. `(ok, said)`.

    Applied when the held paths are unchanged since `last`, or adopted when
    they already match it; otherwise refused, naming both sides' files.
    """
    sid = rec["session"]
    here, err = tree(top, rec["last"], rec["paths"])
    if err:
        return False, "could not read the held paths: %s" % err
    mine = _changed(top, rec["last"], here)
    theirs = _changed(top, rec["last"], tip, rec["paths"])
    outside = [p for p in _changed(top, rec["last"], tip)
               if p not in theirs]
    note = ("" if not outside else
            " It also changes %s, outside the held paths; that is not applied "
            "here and does not reach main at --end." % ", ".join(outside[:6]))
    if not mine:
        err = apply(top, rec["last"], tip, rec["paths"])
        if err:
            return False, "could not apply code/%s at %s: %s" % (
                sid, tip[:12], err)
        how = "applied"
    elif not _changed(top, here, tip, rec["paths"]):
        how = "matched"
    else:
        return False, ("both sides changed: %s here, %s on code/%s (%s). "
                       "Waiting: put the held files back as the last step had "
                       "them, or settle it by hand."
                       % (", ".join(mine), ", ".join(theirs) or "nothing held",
                          sid, tip[:12]))
    _, subject = _git(top, "log", "-1", "--format=%s", tip)
    rec["last"] = tip
    rec["pushed"] = True
    _save(rec)
    return True, "%s %s from code/%s: %s%s" % (how, tip[:12], sid, subject, note)


def watch(top, rec, say=print, sleep=time.sleep, clock=time.time,
          ticks=None, run=subprocess.run):
    """The loop: a tick every `POLL` seconds until Ctrl-C. Exit code."""
    loop = Loop(top, rec, say=say, clock=clock, run=run)
    say("holding %s for session %s. Each pause of %d s is a step %s "
        "code/%s with its check. Ctrl-C stops watching; `board code %s --end` "
        "commits to main." % (", ".join(rec["paths"]), rec["session"],
                              int(QUIET), "on this checkout's" if rec.get("local")
                              else "pushed to", rec["session"], rec["session"]))
    try:
        while not loop.stopped:
            loop.tick()
            if ticks is not None:
                ticks -= 1
                if ticks <= 0:
                    break
            sleep(POLL)
    except KeyboardInterrupt:
        say("\nstopped watching. Session %s stays open: `board code %s` "
            "resumes it, `--end` commits it to main, `--abandon` drops it."
            % (rec["session"], rec["session"]))
    return 1 if loop.stopped else 0


# ---------------------------------------------------------------------------
# --end and --abandon
# ---------------------------------------------------------------------------
def lock_path(top):
    """`board-code.lock` in `top`'s git common directory, or None where git
    cannot say. Every `--end` takes it."""
    code, out = _git(top, "rev-parse", "--git-common-dir")
    if code != 0 or not out.strip():
        return None
    return os.path.join(os.path.abspath(os.path.join(top, out.strip())), LOCK)


def _lock(top, wait):
    """`lock_path`, held, or None after `wait` seconds."""
    path = lock_path(top)
    if path is None:
        return None
    deadline = time.time() + wait
    while True:
        try:
            return platforms.acquire_lock(path, blocking=False)
        except OSError:
            if time.time() >= deadline:
                return None
            time.sleep(1)


def _drop_ref(top, sid, local=False):
    """Delete `code/<sid>` on origin, where it is, or here in host-local mode.
    "" or the error."""
    if local:
        if local_tip(top, sid):
            code, out = _git(top, "update-ref", "-d", ref(sid))
            if code != 0:
                return "could not delete code/%s here: %s" % (
                    sid, (out.splitlines() or ["no answer"])[-1])
        return ""
    tip, err = remote_tip(top, sid)
    if err:
        return err
    if tip:
        code, out = _git(top, "push", "--quiet", "--", "origin", ":" + ref(sid),
                         timeout=180)
        if code != 0:
            return "could not delete code/%s on origin: %s" % (
                sid, (out.splitlines() or ["no answer"])[-1])
    _git(top, "update-ref", "-d", tracking(sid))
    return ""


def end(top, sid, title=None, say=print, wait=LOCK_WAIT):
    # (A host-local session holds its files on its branch worktree, never in
    # the main checkout; `--end` commits them there and never pushes.)
    """`--end`: the held paths as one commit on main, pushed; then the ref
    and the registration go. Exit code.

    The commit is exempt from this session's own hold, in `gitops.commit`
    and in the pre-commit hook, and from nobody else's."""
    from . import gitops
    rec = read(sid, top)
    if not rec:
        # A session held on its branch worktree registers with the main
        # checkout as its root; find it through the worktree.
        work0 = _ops_top(top, sid)
        if os.path.realpath(work0) != os.path.realpath(top):
            rec = read(sid, work0)
            if rec:
                rec = dict(rec, root=os.path.realpath(top),
                           worktree=os.path.realpath(work0))
        if not rec:
            say("board code: no coding session %s is held in this checkout"
                % sid)
            return 1
    # The registration says where the ref is, not a branch of that name.
    local = bool(rec.get("local"))
    _, why = mode(top, sid)
    if why:
        say("board code: nothing was ended: " + why)
        return 1
    fh = _lock(top, wait)
    if fh is None:
        say("board code: another --end held %s for %d s; "
            "nothing was ended. Try again." % (LOCK, wait))
        return 1
    try:
        # A code session whose registration names its branch worktree
        # (`worktree`): its held files live there, and `--end` commits there
        # (the branch is host-local and merges at End). A host-local session
        # started on main, with no branch worktree for it, commits on main as
        # before.
        wt = rec.get("worktree")
        work = wt if wt and os.path.realpath(wt) != os.path.realpath(top) \
            and rec.get("steps_on") != "main" else top
        if os.path.realpath(work) != os.path.realpath(top):
            want = sessionbranch.branch_name(sid)
            code_b, branch = _git(work, "symbolic-ref", "--quiet",
                                  "--short", "HEAD")
            if code_b != 0 or branch != want:
                say("board code: nothing was ended: %s is not on %s" % (
                    work, want))
                return 1
            return _end_branch(top, work, sid, rec, title=title, say=say,
                               wait=wait)
        tip, err = tip_of(top, sid, local)
        if err:
            say("board code: nothing was ended: " + err)
            return 1
        if tip and tip != rec["last"]:
            if not _ancestor(top, rec["last"], tip):
                say("board code: code/%s is at %s, which does not hold the "
                    "last step. Nothing was ended; `--abandon` drops it."
                    % (sid, tip[:12]))
                return 1
            ok, said = settle(top, rec, tip)
            say(said)
            if not ok:
                say("board code: nothing was ended.")
                return 1
        code, branch = _git(top, "symbolic-ref", "--quiet", "--short", "HEAD")
        if code != 0:
            say("board code: HEAD is detached; nothing was ended")
            return 1
        code, out = _git(top, "fetch", "--quiet", "--", "origin", branch, timeout=120)
        if code != 0:
            say("board code: could not fetch origin/%s, so nothing was "
                "ended: %s" % (branch, (out.splitlines() or [""])[-1]))
            return 1
        up = "refs/remotes/origin/%s" % branch
        here, err = tree(top, "HEAD", rec["paths"])
        if err:
            say("board code: " + err)
            return 1
        mine = set(_changed(top, "HEAD", here))
        code, out = _git(top, "diff", "--name-only", "HEAD..." + up, "--",
                         *rec["paths"])
        theirs = set(l for l in out.splitlines() if l.strip()) if code == 0 \
            else set()
        clash = sorted(mine & theirs)
        if clash:
            say("board code: main changed %s too, since this checkout last "
                "pulled. Nothing was committed; merge them by hand, then "
                "--end again." % ", ".join(clash))
            return 1
        behind = _git(top, "rev-list", "--count", "HEAD.." + up)[1]
        ahead = _git(top, "rev-list", "--count", up + "..HEAD")[1]
        if behind not in ("", "0") and ahead in ("", "0"):
            code, out = _git(top, "merge", "--ff-only", "--no-autostash",
                             "--quiet", up)
            if code != 0:
                say("board code: could not fast-forward to origin/%s, so "
                    "nothing was committed: %s"
                    % (branch, (out.splitlines() or [""])[-1]))
                return 1
        with _Index() as ix:
            _git(top, "read-tree", "HEAD", env=ix.env)
            there = _present(top, rec["paths"], ix.env)
        title = (title or "").strip() or "%s, coded with the tutor (%d step%s)" % (
            ", ".join(rec["paths"][:3]), int(rec.get("step") or 0),
            "" if int(rec.get("step") or 0) == 1 else "s")
        msg = "%s: %s" % (rec["subject"], title.splitlines()[0])
        if there:
            ok, said = gitops.commit(top, there, msg, exempt=sid)
            if not ok:
                say("board code: %s\nNothing was ended." % said)
                return 1
            say(said)
        ok, said = gitops.push(top)
        if not ok:
            say("board code: the commit is made here and NOT pushed: %s\n"
                "The session stays open; --end again pushes it." % said)
            return 1
        say(said)
        err = _drop_ref(top, sid, local)
        if err:
            say("board code: main is pushed, but " + err)
            return 1
        forget(sid)
        if local:
            _unhold(top, sid, "code/%s ended here: its held paths are "
                    "committed to %s and the ref is gone." % (sid, branch))
        say("session %s ended: its paths are committed to %s and code/%s is "
            "gone." % (sid, branch, sid))
        return 0
    finally:
        fh.close()


def _end_branch(main, work, sid, rec, title=None, say=print, wait=LOCK_WAIT):
    """`--end` for a host-local session whose held files live on its branch
    worktree `work`: commit the held paths there (ledgered, exempt from its
    own hold), never push (the branch is host-local and merges at End), drop
    the local code ref and the registration, and clear `code` in the main
    session directory. Exit code. The caller holds `board-code.lock`."""
    from . import gitops
    try:
        branch = sessionbranch.branch_name(sid)
        here, err = tree(work, "HEAD", rec["paths"])
        if err:
            say("board code: " + err)
            return 1
        mine = set(_changed(work, "HEAD", here))
        # Nothing in the branch worktree is the owner's to push: a pending
        # owner or board file refuses --end before anything is committed, and
        # the ref and the registration stay (nothing is ended).
        bad_owner = sessionbranch.owner_pending(work)
        if bad_owner:
            say("board code: %s %s the owner's and a session branch does not "
                "commit %s; restore or remove %s in %s and --end again."
                % (", ".join(bad_owner[:6]),
                   "is" if len(bad_owner) == 1 else "are",
                   "it" if len(bad_owner) == 1 else "them",
                   "it" if len(bad_owner) == 1 else "them", work))
            return 1
        if mine:
            # Nothing in the branch worktree is the owner's to push: the
            # session's own held files only.
            there = _present(work, rec["paths"], {})
            title = (title or "").strip() or "%s, coded with the tutor (%d step%s)" % (
                ", ".join(rec["paths"][:3]), int(rec.get("step") or 0),
                "" if int(rec.get("step") or 0) == 1 else "s")
            msg = "%s: %s" % (rec["subject"], title.splitlines()[0])
            # The held files are the session's, not the owner's: a session
            # branch never commits an owner or board path. Never pushes.
            ok, said = sessionbranch.commit(work, there or sorted(mine), msg,
                                            exempt=sid)
            if not ok:
                say("board code: %s\nNothing was ended." % said)
                return 1
            say(said)
        else:
            say("board code: the held paths are as %s already has them" % branch)
        if local_tip(main, sid):
            code, out = _git(main, "update-ref", "-d", ref(sid))
            if code != 0:
                say("board code: the commit is made, but code/%s could not be "
                    "dropped here: %s" % (sid, out))
                return 1
        forget(sid)
        _unhold(main, sid, "code/%s ended here: its held paths are committed "
                "to %s and the ref is gone." % (sid, branch))
        say("session %s ended: its paths are committed to %s (merged into main "
            "at End) and code/%s is gone." % (sid, branch, sid))
        return 0
    finally:
        pass


def _ensure_branch(top, sid):
    """An existing open board session with no branch gets one from local
    main (no network), at the main root holding its store (`top`, or the
    main checkout of `top`'s repository when `top` is its worktree)."""
    main = sessionbranch._main_of(top)
    where = os.path.join(main, SESSIONS, sid, "session.json")
    if not os.path.isfile(where):
        return
    try:
        with open(where, "r", encoding="utf-8") as fh:
            rec = json.load(fh)
    except (OSError, ValueError):
        return
    if isinstance(rec, dict) and not rec.get("ended"):
        sessionbranch.ensure(sid, main)


def abandon(top, sid, say=print):
    """`--abandon`: the ref and the registration go; the tree stays."""
    rec = read(sid, top)
    local = keeps_local(top, sid)
    err = _drop_ref(top, sid, local)
    if err:
        say("board code: " + err)
        return 1
    forget(sid)
    if local:
        _unhold(top, sid, "code/%s was abandoned here; the held files are as "
                "they were." % sid)
    say("session %s abandoned: code/%s is gone%s. The working tree is as it "
        "was." % (sid, sid, "" if rec else " (nothing was registered here)"))
    return 0


# ---------------------------------------------------------------------------
# a request pinned to the session's ref
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# the command
# ---------------------------------------------------------------------------
def pull_first(top, sid, say=print, pull=None):
    """Before a new hold on a checkout that is not the board's own (a laptop),
    fast-forward it (`gitops.pull`), so the steps start from
    current main. A refused or failed pull is said and the hold goes on, on
    what is here. The board's own checkout is not pulled here; its server
    pulls it. True when it pulled, False when refused, None when skipped."""
    local, why = mode(top, sid)
    if local or why:
        return None
    if pull is None:
        from . import gitops
        pull = gitops.pull
    said = []
    got = pull(top, quiet=True, timeout=60, say=said.append)
    if got is False:
        say("board code: main was not pulled first (%s); holding on what is "
            "here" % ("; ".join(s for s in said if s) or "pull refused"))
    else:
        for line in said:
            say(line)
    return got


def main(argv, top=None, say=print, cwd=None):
    """`board code ...`. Exit code."""
    argv = list(argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        say(USAGE)
        return 0
    if top is None:
        from . import subjects
        top = top_of(subjects.root()) or subjects.root()
    if argv[0] == "--list":
        recs = registrations(top)
        for rec in recs:
            say("%s  %s  step %s  %s" % (rec["session"], rec["subject"],
                                         rec.get("step") or 0,
                                         ", ".join(rec["paths"])))
        if not recs:
            say("no coding session is held here")
        return 0
    sid, rest = argv[0], argv[1:]
    if "--end" in rest:
        title = None
        if "--title" in rest:
            i = rest.index("--title")
            title = rest[i + 1] if i + 1 < len(rest) else ""
        return end(top, sid, title=title, say=say)
    if "--abandon" in rest:
        return abandon(top, sid, say=say)
    bad = [w for w in rest if w.startswith("-")]
    if bad:
        say("board code: unknown option %s\n\n%s" % (bad[0], USAGE))
        return 2
    if rest and read(sid) is None:
        # The board's own session with no branch yet: an existing open
        # session gets one from local main before holding, so the coding work
        # lands on session/<id>. (Outside the board's checkout: nothing.)
        try:
            _ensure_branch(top, sid)
        except sessionbranch.Refused as exc:
            say("board code: nothing is held: %s" % exc)
            return 1
        pull_first(top, sid, say=say)
    # A board session's coding work lives in its branch worktree when it has
    # one: hold, watch and step there; the registration keeps the main root.
    work = _ops_top(top, sid)
    rec, problems = start(work, sid, rest, cwd=cwd or os.getcwd())
    if problems:
        say("board code: nothing is held:")
        for p in problems:
            say("  " + p)
        return 1
    return watch(work, rec, say=say)

