"""`sessionresolve.py`: merging main into a session branch, and conflicts.

    merge_refs(ws, refs, say=None)       merge each `(sha, label)` into the
                                         branch worktree; clean, build-only or
                                         resolved through a tutor turn
    merge_one(ws, sha, label, say=None)  one ref, alone
    conflict_paths(root) / unmerged(root)
                                         the index's unmerged paths
    stages(root, rel)                    `{1: base, 2: session, 3: main}` bytes
    classify(root, rel) / is_build(rel) / allowed(rel)
                                         the conflict class of a path
    prepare_manifest(...)                sessions/<id>/conflicts.json, side
                                         copies and a valid main baseline
    resolve_conflicts(...)               the resolver turn, validation, stage,
                                         commit (or abort)
    validate_file / validate_memo / validate_json / validate_document
    commit_merge(ws, message) / abort_merge(ws)

Direction: main (stage 3, the target) is merged into `session/<id>` (stage 2)
inside the branch worktree, so the merge commit lives on the branch and main
can be fast-forwarded to it. Every conflict must be resolved by keeping both
sides:

  * `build/` or `/build/` output: main's copy is kept with no tutor turn;
  * TUTOR.md: a memo, at most `memo.WORDS` words, written through `board memo`;
  * guide.json, map.json, progress.json: a media store, written through its
    writers and read back with `media`'s readers;
  * blueprint.json: a project blueprint, written through its writers and read
    back with `blueprint.read_blueprint`;
  * write-ups and documents (.tex, .md, .markdown, docs/): both sides kept;
  * anything else (RULES.md, README, board/, sessions/, binary, deletes and
    renames): refused, safely.

The resolver turn runs in the branch worktree through the real turn seam
(`runner.service.resolve_turn`: `recipes.argv` + `turn.run_turn`), edits only
the conflicted paths, and is checked afterwards. Any failure aborts the merge
(`git merge --abort`) and leaves the branch tip and main as they were.
"""

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import time

from . import blueprint, gitops, media, memo, sessionbranch
from .course import homework

_ENV = {"GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "/bin/false"}

MEMO_NAMES = ("TUTOR.md",)
MEDIA_FILES = ("guide.json", "map.json", "progress.json")
BLUEPRINT_FILES = ("blueprint.json",)
DOC_EXTS = (".tex", ".md", ".markdown")
# Names owned by the owner or the board itself: never handed to a turn.
UNSAFE_NAMES = ("RULES.md", "README.md", "README", "HANDOFF.md",
                "AI_INSTRUCTIONS.md", "tutorboard.json")
UNSAFE_PREFIXES = ("board/", "sessions/", ".githooks/", ".git/")


class ResolveFailed(RuntimeError):
    """A conflict the resolver cannot settle safely; nothing was changed."""


# ---------------------------------------------------------------------------
# git helpers (worktree-aware; kept here, out of gitops.py)
# ---------------------------------------------------------------------------
def _git(root, *args, **kw):
    env = dict(os.environ, **_ENV)
    env.update(kw.get("env") or {})
    try:
        p = subprocess.run(["git"] + list(args), cwd=root, env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=kw.get("timeout", gitops.LOCAL_TIMEOUT))
    except subprocess.TimeoutExpired:
        return 124, "git %s timed out" % args[0]
    except OSError as exc:
        return 127, str(exc)
    return p.returncode, p.stdout.decode("utf-8", "replace").strip()


def _rel(root, rel):
    """A repository-relative path, normalized, or None if it escapes."""
    said = str(rel or "").replace("\\", "/").strip("/")
    if not said or said.startswith("../") or "/../" in "/%s/" % said:
        return None
    return said


def unmerged(root):
    """Paths with unresolved entries in the index, sorted."""
    code, out = _git(root, "ls-files", "--unmerged", "-z")
    if code != 0 or not out:
        return []
    names = set()
    for rec in out.split("\0"):
        if not rec:
            continue
        # "<mode> <sha> <stage>\t<path>"
        _, _, rest = rec.partition("\t")
        if rest:
            names.add(rest)
    return sorted(names)


def conflict_paths(root):
    """The unmerged paths of the index: what the merge left conflicted."""
    return unmerged(root)


def stages(root, rel):
    """`{1: base, 2: session, 3: main}` bytes for the index stages of `rel`
    while MERGE_HEAD is live. A missing stage is absent from the dict."""
    out = {}
    for n in (1, 2, 3):
        code, data = _git_bytes(root, "show", ":%d:%s" % (n, rel))
        if code == 0:
            out[n] = data
    return out


def _git_bytes(root, *args):
    env = dict(os.environ, **_ENV)
    try:
        p = subprocess.run(["git"] + list(args), cwd=root, env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           timeout=gitops.LOCAL_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return 1, b""
    if p.returncode != 0:
        return p.returncode, b""
    return 0, p.stdout


def _merge_head(root):
    gd = _gitdir(root)
    return os.path.exists(os.path.join(gd, "MERGE_HEAD")) if gd else False


def _gitdir(root):
    code, out = _git(root, "rev-parse", "--git-dir", timeout=10)
    if code != 0 or not out:
        return None
    return os.path.abspath(os.path.join(root, out))


def _clean(root):
    """The worktree has nothing uncommitted and no merge standing."""
    if _merge_head(root):
        return False
    code, out = _git(root, "status", "--porcelain", "-uall")
    return code == 0 and not out.strip()


def _find_merge_head(root):
    """The sha MERGE_HEAD names, read from the worktree's git dir (the file
    is not a ref, so `rev-parse MERGE_HEAD` does not always find it)."""
    gd = _gitdir(root)
    if not gd:
        return None
    try:
        with open(os.path.join(gd, "MERGE_HEAD"), "r", encoding="utf-8") as fh:
            said = fh.read().split()
    except OSError:
        return None
    return said[0] if said else None


def _merge_head_sha(root):
    """MERGE_HEAD's commit sha as git itself resolves it during a merge, or
    None when no merge is standing."""
    code, out = _git(root, "rev-parse", "--verify", "--quiet", "MERGE_HEAD")
    if code == 0 and out:
        return out.split()[0]
    return _find_merge_head(root)


def _ledger_commit(root, branch, before):
    """Ledger the commit on `branch` that follows `before` (the branch ref
    and the worktree HEAD both name it): `gitops._note` reads HEAD, so point
    HEAD at the new tip first (nothing on disk is touched). The board made
    it under End's lock, and the ledger says so."""
    code, sha = _git(root, "rev-parse", "--verify", "--quiet",
                     "refs/heads/%s" % branch)
    if code != 0 or not sha:
        return
    _git(root, "update-ref", "-m", "bd-merge-head", "HEAD", sha)
    try:
        gitops._note(root, before)
    except Exception:                                        # noqa: BLE001
        pass


def commit_merge(ws, message, forbid=()):
    """Conclude the merge in the worktree `ws` on `session/<id>`, through the
    normal pre-commit hook, and ledger it (`gitops._note`). `(ok, said)`.
    `forbid` is a set of paths the merge must not carry (anything outside
    the conflicted paths, the board's own code, owner files): the staged
    tree is checked against it before anything is committed. `git commit`
    is the ONLY way the merge lands: a failed commit or a pre-commit hook
    refusal fails the merge (never `commit-tree`, never `--no-verify`).

    The branch tip keeps exactly what the writers committed on it (a
    writer's `gitops.commit` already put its resolved file on the branch as
    a commit on top of the merge's tree). What is left is the commit's tree:
    a `.tex` write-up or another direct edit still uncommitted in the index
    is committed on the branch here, then the branch tip is checked to hold
    every conflicted path. `MERGE_HEAD` goes, the worktree HEAD is set to
    the branch tip and the worktree must be clean."""
    root = ws["root"]
    name = ws["branch"]
    code, ref_sha = _git(root, "rev-parse", "--verify", "--quiet",
                         "refs/heads/%s" % name)
    if code != 0 or not ref_sha:
        return False, "the branch %s has no commit" % name
    def _bad_staged(forbid_set):
        """Staged paths a merge commit must not carry in this resolver.
        `forbid_set` is the conflicts (or None when a clean merge from main
        is being committed); a clean merge stages main's own files, owner
        files and board/ included, and those are main's, not the session's.
        A conflict set (resolver) may never carry an owner/board path."""
        code, out = _git(root, "diff", "--cached", "--name-only", "-z",
                         timeout=30)
        if code != 0:
            return ["the staged paths could not be read"]
        names = [p for p in (out or "").split("\0") if p]
        allowed = set(forbid_set) if forbid_set else set()
        return [p for p in names
                if p not in allowed
                and (p == "sessions" or p.startswith("sessions/"))]

    def _merge_env():
        """The hook env for a merge commit: the paths the merge brought from
        main (owner files, board/ included) are main's, not the session's,
        so the turn/board refusals let those exact paths through while still
        refusing anything else the commit carries."""
        code_m, staged_m = _git(root, "diff", "--cached", "--name-only", "-z")
        names_m = [p for p in (staged_m or "").split("\0") if p] \
            if code_m == 0 else []
        fd = set(forbid or ())
        allowed_m = [p for p in names_m if not fd or p not in fd]
        return {"TUTORBOARD_TURN": "1",
                gitops.END_ENV: ws.get("sid") or "",
                "BOARD_MERGE_MAIN_PATHS": "\n".join(allowed_m)}

    code, _ = _git(root, "diff", "--cached", "--quiet")
    if code != 0:
        # Commit the staged state (direct edits, staged paths) as the
        # branch's next commit, with no merge standing. The pre-commit hook
        # decides: a refusal fails the merge, never a path around it.
        bad = _bad_staged(forbid)
        if bad:
            return False, ("the merge would commit paths it must not: %s"
                           % ", ".join(sorted(bad)[:6]))
        old_head = ref_sha
        _git(root, "update-ref", "-m", message, "HEAD", old_head)
        code, out = _git(root, "commit", "-q", "-m", message,
                         timeout=gitops.COMMIT_TIMEOUT, env=_merge_env())
        if code != 0:
            return False, "the merge commit failed: %s" % gitops.why(out)
        code, new_ref = _git(root, "rev-parse", "--verify", "--quiet",
                             "refs/heads/%s" % name)
        ref_sha = new_ref or old_head
        _ledger_commit(root, name, old_head)
    # The branch tip is the resolved tree: a writer's commit on the branch
    # put its file there; any resolved file still only in the index is added
    # on top; then the worktree index and HEAD follow the branch tip (the
    # files on disk are the resolved ones).
    code, tree = _git(root, "write-tree")
    if code != 0:
        return False, "write-tree failed: %s" % tree
    code2, ref_tree = _git(root, "rev-parse", "--verify", "--quiet",
                           "%s^{tree}" % ref_sha)
    if code2 == 0 and tree != ref_tree:
        # The resolved tree is not what the branch tip holds yet: commit it
        # on the branch through the pre-commit hook -- as a merge commit
        # keeping the merge's second parent (MERGE_HEAD kept until then), so
        # the branch still holds both histories. A hook refusal fails the
        # merge; nothing is committed around the hook.
        bad = _bad_staged(forbid)
        if bad:
            return False, ("the merge would commit paths it must not: %s"
                           % ", ".join(sorted(bad)[:6]))
        old_ref = ref_sha
        _git(root, "update-ref", "-m", message, "HEAD", ref_sha)
        code, out = _git(root, "commit", "-q", "-m", message,
                         timeout=gitops.COMMIT_TIMEOUT, env=_merge_env())
        if code != 0:
            _git(root, "update-ref", "-m", "resolver: refused",
                 "refs/heads/%s" % name, old_ref)
            return False, "the merge commit failed: %s" % gitops.why(out)
        code, new_ref = _git(root, "rev-parse", "--verify", "--quiet",
                             "refs/heads/%s" % name)
        ref_sha = new_ref or ref_sha
        _ledger_commit(root, name, old_ref)
    mh = _merge_head_sha(root)
    if mh:
        try:
            os.remove(os.path.join(_gitdir(root), "MERGE_HEAD"))
        except OSError:
            pass
    code, _ = _git(root, "diff", "--cached", "--quiet", ref_sha)
    code2, head_sha = _git(root, "rev-parse", "--verify", "--quiet", "HEAD")
    if code2 != 0 or head_sha != ref_sha or code != 0:
        code3, out = _git(root, "read-tree", "--reset", "-u", ref_sha)
        if code3 != 0:
            return False, "the worktree could not be set to %s: %s" % (
                name, gitops.why(out))
        _git(root, "update-ref", "-m", message, "HEAD", ref_sha)
    dirty = gitops.pending(root)
    if dirty:
        return False, ("the worktree is not clean after the merge: %s"
                       % ", ".join(dirty[:6]))
    return True, "committed the merge on %s" % name


def _restore_tip(ws, tip):
    """Put the branch worktree back to commit `tip` exactly: the branch ref
    at `tip`, the worktree HEAD at `tip`, the index and every tracked file as
    `tip` has them, the merge state gone (MERGE_HEAD, MERGE_MSG, MERGE_MODE,
    ORIG_HEAD), and every untracked file left by the turn removed. Used on
    any failed or rejected resolution so the branch is never left as a
    poisoned merge: the next End sees the branch as it was before End began,
    with its own commits kept. `(ok, said)`."""
    root = ws["root"]
    name = ws["branch"]
    if not tip:
        return False, "no branch tip to restore"
    _git(root, "update-ref", "-m", "resolver: refused",
         "refs/heads/%s" % name, tip)
    gd = _gitdir(root)
    if gd:
        for leftover in ("MERGE_HEAD", "MERGE_MSG", "MERGE_MODE", "ORIG_HEAD",
                         "AUTO_MERGE"):
            try:
                os.remove(os.path.join(gd, leftover))
            except OSError:
                pass
    code, out = _git(root, "read-tree", "--reset", "-u", tip, timeout=60)
    if code != 0:
        return False, "could not restore the worktree to %s: %s" % (
            tip[:12], gitops.why(out))
    _git(root, "update-ref", "-m", "resolver: refused", "HEAD", tip)
    # Untracked leftovers of the turn (an untracked file it made, a stray
    # file it wrote beside a conflicted path): removed, so nothing it wrote
    # stays behind for the next End to pick up. Ignored files stay (they are
    # the session's materials and ink; the confinement check refused any the
    # resolver touched, and they were restored by `_refuse_resolver`).
    code, out = _git(root, "ls-files", "--others", "--exclude-standard", "-z",
                     timeout=30)
    if code == 0 and out:
        for rel in (p for p in out.split("\0") if p):
            full = os.path.join(root, rel)
            try:
                if os.path.isdir(full) and not os.path.islink(full):
                    shutil.rmtree(full, ignore_errors=True)
                else:
                    os.remove(full)
            except OSError:
                pass
    return True, "restored %s to %s" % (name, tip[:12])


def _abort_restored(ws, conflicts, entries, sid, base, tip=None):
    """The worktree was rewritten by the harness and the turn: put it back to
    the branch tip the merge started from (`ws`'s `head0`, or `tip`), so no
    resolver commit survives and no merge is left standing. `(ok, said)`."""
    head0 = tip or ws.get("head0") or ""
    if head0:
        return _restore_tip(ws, head0)
    return abort_merge(ws)


def abort_merge(ws):
    """Abort the branch worktree's merge, restoring its tip exactly. When a
    resolver already committed (MERGE_HEAD is gone, the branch ref moved),
    the branch ref is put back at the tip the merge started from
    (`ws["head0"]`), so the rejected merge never becomes the branch. `(ok,
    said)`."""
    root = ws["root"]
    if not _merge_head(root):
        head0 = ws.get("head0") or ""
        if head0:
            return _restore_tip(ws, head0)
        return True, "no merge was standing"
    code, out = _git(root, "merge", "--abort")
    if code != 0:
        if ws.get("head0"):
            return _restore_tip(ws, ws["head0"])
        return False, "could not abort the merge: %s" % out
    return True, "the merge was aborted; the branch is as it was"


# ---------------------------------------------------------------------------
# classifying a conflicted path
# ---------------------------------------------------------------------------
def is_build(rel):
    """Generated build output, where a conflict keeps main's copy."""
    return str(rel or "").startswith("build/") or "/build/" in str(rel or "")


def _basename(rel):
    return str(rel or "").rsplit("/", 1)[-1]


def _is_doc(rel):
    low = str(rel or "").lower()
    return low.endswith(DOC_EXTS) or str(rel or "").startswith("docs/") \
        or "/docs/" in str(rel or "")


def allowed(rel):
    """Is `rel` a conflicted path the resolver may ever hand to a tutor turn:
    TUTOR.md, a media store, a blueprint, a write-up or a document, in a
    subject (not the board's own or the owner's files)?"""
    if not rel:
        return False
    rel = str(rel).replace("\\", "/")
    if rel.startswith(UNSAFE_PREFIXES) or "/" + rel in "/" + rel:
        pass
    if any(rel == p.rstrip("/") or rel.startswith(p) for p in UNSAFE_PREFIXES):
        return False
    base = _basename(rel)
    if base in UNSAFE_NAMES:
        return False
    parts = rel.split("/")
    if len(parts) < 3 or parts[0] not in ("courses", "projects", "media"):
        return False
    if sessionbranch._is_owner_file(rel):
        return False
    if base in MEMO_NAMES:
        return rel == "/".join(parts[:2]) + "/TUTOR.md"
    if base in MEDIA_FILES and parts[0] == "media":
        return True
    if base in BLUEPRINT_FILES and parts[0] == "projects":
        return True
    if _is_doc(rel):
        return True
    return False


def _unmerged_stages(root, rel, unmerged_set=None):
    """`{stage: (mode, sha)}` of the unmerged index entries for `rel`: stage
    1 the common ancestor, 2 the session's side, 3 main's. A delete/modify
    or delete/delete conflict is a missing 2 or 3; a modify/modify has 1, 2
    and 3 present. A path with no unmerged entries (a rename destination
    only one side has, or a clean path) is absent from the dict."""
    out = {}
    un = unmerged_set if unmerged_set is not None else set(unmerged(root))
    if rel not in un:
        return out
    code, lines = _git(root, "ls-files", "-u", "-z", "--", rel)
    if code != 0 or not lines:
        return out
    for rec in lines.split("\0"):
        if "\t" not in rec:
            continue
        head, _, _path = rec.partition("\t")
        bits = head.split()
        if len(bits) < 3:
            continue
        try:
            stage = int(bits[2])
        except ValueError:
            continue
        out[stage] = (bits[0], bits[1])
    return out


def _delete_or_rename(root, rel, unmerged_ok=False, unmerged_set=None,
                      entries=None):
    """Does the conflict on `rel` delete one side's copy (modify/delete,
    delete/modify, both deleted) or is it a rename? Such a conflict has no
    both-sides content: the board's classes keep a path that both sides
    hold, written through its writer.

    Decided from the unmerged index stages of the merge (computed ONCE before
    any writer commits, `unmerged_set`, so a writer commit on the branch does
    not make a live conflict look clean). A missing stage 2 or 3 is a deletion
    on that side; a mode or sha of zero is a delete/modify or rename. A path
    not in the unmerged index at all, when `unmerged_ok` is false, is a
    rename destination."""
    got = entries.get(rel) if entries is not None else \
        _unmerged_stages(root, rel, unmerged_set)
    if not got:
        return not unmerged_ok
    if 2 not in got or 3 not in got:
        return True
    for stage in (2, 3):
        mode, sha = got[stage]
        if mode == "000000" or not sha.strip("0"):
            return True
    return False


def classify(root, rel, unmerged_ok=False, entries=None):
    """The resolver class of a conflicted path: `build`, `memo`, `media`,
    `blueprint`, `document`, `unsafe` or `unsupported`. `unsafe` is an owner
    or board path; `unsupported` is anything else (binary, delete/modify,
    rename, ...): a delete or a rename is refused even on a path of an
    allowed class, because keeping both sides is not possible there.

    `unmerged_ok`: the path is a known conflict of a live merge, so not
    being in the unmerged index is not by itself a rename (a writer that
    already staged or committed its side leaves the index clean). When
    `entries` is given, it is the unmerged-stage map computed ONCE before
    any writer commit; a resolver's own staging never turns a live
    delete/modify conflict into a clean path."""
    rel = str(rel or "")
    if any(rel == p.rstrip("/") or rel.startswith(p) for p in UNSAFE_PREFIXES):
        return "unsafe"
    base = _basename(rel)
    if base in UNSAFE_NAMES or sessionbranch._is_owner_file(rel):
        return "unsafe"
    parts = rel.split("/")
    if len(parts) < 3 or parts[0] not in ("courses", "projects", "media"):
        return "unsafe"
    two = "/".join(parts[:2])
    if root and os.path.isdir(root) and _delete_or_rename(
            root, rel, unmerged_ok, entries=entries):
        return "unsupported"
    if is_build(rel):
        return "build"
    if base in MEMO_NAMES:
        # The board memo is the subject's own TUTOR.md only; any other
        # TUTOR.md is the owner's and is never handed to a resolver turn.
        return "memo" if rel == two + "/TUTOR.md" else "unsafe"
    if base in MEDIA_FILES and parts[0] == "media":
        return "media"
    if base in BLUEPRINT_FILES and parts[0] == "projects":
        return "blueprint"
    if _is_doc(rel):
        return "document"
    return "unsupported"


def _class_files(rel):
    """The worktree side copies beside `rel`: stage 2 (session), stage 3
    (main) and stage 1 (base)."""
    return {"memo": "memo", "media": "media", "blueprint": "blueprint",
            "document": "document"}.get(classify(None, rel), "file")


# ---------------------------------------------------------------------------
# merging one ref, or several, into the branch worktree
# ---------------------------------------------------------------------------
def _subject_id(rel):
    parts = str(rel or "").split("/")
    if len(parts) >= 2 and parts[0] in ("courses", "projects", "media"):
        return "%s/%s" % (parts[0], parts[1])
    return None


def _write_bytes(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def _read_bytes(path):
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError:
        return b""


def _main_snapshot(main, cap=4096):
    """The main checkout's tracked state before a resolver turn: its branch
    and HEAD (no-depend fallback when `base` is not a checkout with main)."""
    code, branch = _git(main, "symbolic-ref", "--quiet", "--short", "HEAD",
                        timeout=10)
    code2, head_ = _git(main, "rev-parse", "--verify", "--quiet", "HEAD",
                        timeout=10)
    return {"branch": branch if code == 0 else "",
            "head": head_ if code2 == 0 else ""}


def _stage_blob(root, rel):
    """`(mode, sha)` of `rel`'s index entry at HEAD, or None when absent."""
    code, out = _git(root, "ls-files", "-s", "--", rel, timeout=10)
    if code != 0 or not out.strip():
        return None
    line = out.splitlines()[0]
    mode, sha, _stage, _tab, _rest = line.split(None, 4)
    return mode, sha


def _materialise(root, rel, side=None):
    """Write `rel` from the branch tip (side "ours") or merge head (side
    "theirs"), and stage it. For build/ output: main's copy is kept."""
    return True, ""


def _keep_theirs(root, rel):
    """Materialise stage 3's (main's) copy of `root/rel` into the worktree and
    stage it (or stage its deletion). The build-output rule: main keeps.

    """
    code, typ = _git(root, "ls-files", "-u", "--", rel)
    if code != 0 or not typ.strip():
        return True, "nothing to settle"
    st = stages(root, rel)
    dest = os.path.join(root, rel)
    if 3 in st:
        _write_in_place(dest, st[3])
        code, out = _git(root, "add", "--", rel)
        if code != 0:
            return False, "could not stage %s: %s" % (rel, out)
        return True, "kept main's %s" % rel
    # Main deleted it: take the deletion in our tree.
    code, out = _git(root, "rm", "--cached", "-q", "--ignore-unmatch", "--", rel)
    try:
        os.remove(dest)
    except OSError:
        pass
    return True, "took main's removal of %s" % rel


def _keep_machine(root, rel, machine):
    """Keep this machine's (the main checkout `machine`) copy of generated
    build output `rel` on the branch: byte for byte from the checkout, or its
    deletion."""
    dest = os.path.join(root, rel)
    src = os.path.join(machine, rel) if machine else ""
    if src and os.path.isfile(src) and not os.path.islink(src):
        with open(src, "rb") as fh:
            data = fh.read()
        _write_in_place(dest, data)
        code, out = _git(root, "add", "--", rel)
        if code != 0:
            return False, "could not stage %s: %s" % (rel, out)
        return True, "kept this machine's %s" % rel
    if src and not os.path.lexists(src):
        code, out = _git(root, "rm", "--cached", "-q", "--ignore-unmatch",
                         "--", rel)
        try:
            os.remove(dest)
        except OSError:
            pass
        return True, "kept this machine's removal of %s" % rel
    return _keep_theirs(root, rel)


def _keep_ours(root, rel):
    """Keep the branch's existing copy (stage 2) of `root/rel` and stage it;
    used for generated build/ output after local main's own copy was kept, so
    a later origin/main advance never replaces this machine's build."""
    st = stages(root, rel)
    dest = os.path.join(root, rel)
    if 2 in st:
        _write_in_place(dest, st[2])
        code, out = _git(root, "add", "--", rel)
        if code != 0:
            return False, "could not stage %s: %s" % (rel, out)
        return True, "kept this machine's %s" % rel
    code, out = _git(root, "rm", "--cached", "-q", "--ignore-unmatch", "--", rel)
    try:
        os.remove(dest)
    except OSError:
        pass
    return True, "kept this machine's removal of %s" % rel


def _write_in_place(path, data):
    """`data` at `path`: written whole (the files are small and git sees the
    path change whether or not the inode stays)."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def _merge_sha(root, sha, label=None):
    """Merge commit `sha` into the worktree HEAD, without touching the branch
    ref (`git merge --no-commit --no-ff`): a clean merge is committed here,
    a conflict leaves MERGE_HEAD and the unmerged index for the resolver. A
    clean merge whose branch has advanced since (a writer's commit) is
    fast-forwarded to by `merge_refs`."""
    code, out = _git(root, "-c", "merge.conflictStyle=diff3", "merge",
                     "--no-edit", "--no-ff", "--no-commit",
                     "--no-autostash", sha, timeout=gitops.NET_TIMEOUT)
    code, un = _git(root, "ls-files", "--unmerged")
    if code == 0 and not un:
        return True, out
    return False, out


def merge_one(ws, sha, label, say=None, sid=None, base=None,
              keep_ours_build=False):
    """Merge `sha` (labelled `label`) into the branch worktree `ws`. A clean
    merge is committed; generated `build/` conflicts keep main's copy and
    commit; text conflicts go to `resolve_conflicts` (which runs the
    resolver turn, validates and commits the merge). `{ok, said, conflicts,
    resolved, aborted}`. On any failure the merge is aborted and the branch
    restored."""
    root = ws["root"]
    # The branch tip the merge starts from: any failure restores the branch
    # and worktree to it (never a poisoned merge), keeping the session's own
    # commits.
    code0, head0 = _git(root, "rev-parse", "--verify", "--quiet", "HEAD")
    if code0 == 0 and head0:
        ws = dict(ws, head0=head0)
    if not sha:
        return {"ok": True, "said": "nothing to merge", "conflicts": [],
                "resolved": False, "aborted": False}
    code, _ = _git(root, "rev-parse", "--verify", "--quiet",
                   "%s^{commit}" % sha)
    if code != 0:
        return {"ok": False, "said": "%s is not a commit here" % label,
                "conflicts": [], "resolved": False, "aborted": False}
    code, head = _git(root, "rev-parse", "--verify", "--quiet", "HEAD")
    if code == 0 and _git(root, "merge-base", "--is-ancestor", sha, head)[0] == 0:
        return {"ok": True, "said": "already holds %s" % label, "conflicts": [],
                "resolved": False, "aborted": False}
    clean, out = _merge_sha(root, sha, label)
    if clean:
        ok, said = commit_merge(ws, "Merge %s into %s" % (label, ws["branch"]))
        if ok:
            return {"ok": True, "said": "merged %s" % label, "conflicts": [],
                    "resolved": False, "aborted": False}
        abort_merge(ws)
        return {"ok": False, "said": said, "conflicts": [], "resolved": False,
                "aborted": True}
    conflicts = conflict_paths(root)
    if not conflicts:
        abort_merge(ws)
        return {"ok": False, "said": "git could not merge %s: %s"
                % (label, gitops.why(out, "merge failed")), "conflicts": [],
                "resolved": False, "aborted": True}
    # Classify every conflict ONCE, before any writer commits on the branch:
    # the unmerged index stages snapshot (delete/modify, rename) is taken
    # here, so a resolver's own staging or commit never makes a live
    # delete/rename conflict look like a clean path.
    unmerged0 = set(unmerged(root))
    stage_map = dict((rel, _unmerged_stages(root, rel, unmerged0))
                     for rel in conflicts)
    kinds = dict((rel, classify(root, rel, unmerged_ok=True,
                                entries=stage_map)) for rel in conflicts)
    unsafe = [rel for rel in conflicts
              if kinds[rel] in ("unsafe", "unsupported")
              or sessionbranch._is_owner_file(rel)
              or rel == "sessions" or rel.startswith("sessions/")]
    if unsafe:
        abort_merge(ws)
        return {"ok": False, "conflicts": conflicts, "resolved": False,
                "aborted": True,
                "said": "cannot resolve safely (%s): %s; merge by hand"
                        % (label, ", ".join(unsafe))}
    # build/ conflicts: main's side is kept, no tutor turn.
    for rel in conflicts:
        if kinds[rel] == "build":
            if base and os.path.isdir(base):
                ok, why_ = _keep_machine(root, rel, base)
            elif keep_ours_build:
                ok, why_ = _keep_ours(root, rel)
            else:
                ok, why_ = _keep_theirs(root, rel)
            if not ok:
                abort_merge(ws)
                return {"ok": False, "conflicts": conflicts, "resolved": False,
                        "aborted": True, "said": why_}
    left = conflict_paths(root)
    if not left:
        ok, said = commit_merge(ws, "Merge %s into %s" % (label, ws["branch"]))
        if not ok:
            abort_merge(ws)
            return {"ok": False, "conflicts": conflicts, "resolved": True,
                    "aborted": True, "said": said}
        return {"ok": True, "said": "merged %s; kept this machine's build "
                "output" % label, "conflicts": conflicts, "resolved": True,
                "aborted": False}
    # Text conflicts: the resolver turn.
    if sid is None or base is None:
        abort_merge(ws)
        return {"ok": False, "conflicts": left, "resolved": False,
                "aborted": True,
                "said": "conflicts need a resolver turn (%s)" % ", ".join(left)}
    ws2 = dict(ws)
    ok, said, manifest = resolve_conflicts(ws2, sid, base, left, say=say)
    if not ok:
        return {"ok": False, "conflicts": left, "resolved": False,
                "aborted": True, "said": said}
    return {"ok": True, "said": "merged %s with both sides kept (%s)"
            % (label, ", ".join(left)), "conflicts": left, "resolved": True,
            "aborted": False}


def _end_refs(base):
    """What End merges into the session branch: local main, then origin/main
    after a fetch. `(refs, error)`; refs is `[(sha, label)]`, error a sentence
    when a fetch failed (main is not changed by any of this; the branch
    worktree is a separate checkout of the same repository, so a fetch of
    `origin main` in `base` updates `refs/remotes/origin/main` which the
    worktree sees too)."""
    refs = []
    code, head_main = _git(base, "rev-parse", "--verify", "--quiet",
                           "refs/heads/%s" % sessionbranch.MAIN)
    if code == 0 and head_main:
        refs.append((head_main, sessionbranch.MAIN))
    code, remotes = _git(base, "remote")
    if code == 0 and sessionbranch.ORIGIN in remotes.split():
        code, out = _git(base, "fetch", "--quiet", sessionbranch.ORIGIN,
                         sessionbranch.MAIN, timeout=gitops.NET_TIMEOUT)
        if code != 0:
            return refs, "could not fetch origin/%s: %s" % (
                sessionbranch.MAIN, gitops.why(out))
        code, sha = _git(base, "rev-parse", "--verify", "--quiet",
                         "refs/remotes/%s/%s" % (sessionbranch.ORIGIN,
                                                 sessionbranch.MAIN))
        if code == 0 and sha and sha not in [r[0] for r in refs]:
            refs.append((sha, "%s/%s" % (sessionbranch.ORIGIN,
                                         sessionbranch.MAIN)))
    return refs, ""


def merge_refs(ws, refs=None, say=None, sid=None, base=None):
    """Merge every `(sha, label)` in `refs` into the branch worktree `ws`, in
    order. `refs` None computes them (`_end_refs`: local main, fetched
    origin/main). On the first failure the standing merge is aborted (when
    the resolver left one) and the branch restored; `{ok, said, conflicts,
    resolved, aborted}`."""
    sid = sid or ws.get("sid")
    base = base or ws.get("base")
    if refs is None:
        refs, err = _end_refs(base)
        if err:
            return {"ok": False, "said": err, "conflicts": [],
                    "resolved": False, "aborted": False}
    merged_any = False
    first_ref = True
    for sha, label in refs or []:
        code1, head0 = _git(ws["root"], "rev-parse", "--verify", "--quiet",
                            "HEAD")
        if code1 == 0 and head0:
            ws = dict(ws, head0=head0)
        got = merge_one(ws, sha, label, say=say, sid=sid, base=base,
                        keep_ours_build=not first_ref)
        first_ref = False
        if not got.get("ok"):
            return got
        merged_any = merged_any or ("already holds" not in (got.get("said") or ""))
    # A board writer's `gitops.commit` on the branch during the resolver turn
    # leaves the worktree's files and index as the resolved merge (and
    # commits the staged state), so the branch tip can be ahead of HEAD: the
    # tree the merge left is committed onto the branch here, and main can
    # fast-forward to it.
    code, _ = _git(ws["root"], "rev-parse", "--verify", "--quiet",
                   "MERGE_HEAD")
    if code == 0:
        return {"ok": False, "said": "a merge was left standing on %s"
                % ws["branch"], "conflicts": conflict_paths(ws["root"]),
                "resolved": False, "aborted": True}
    if merged_any and gitops.pending(ws["root"]):
        return {"ok": False, "said": "the branch worktree is not clean after "
                "the merge: %s" % ", ".join(gitops.pending(ws["root"])[:6]),
                "conflicts": [], "resolved": False, "aborted": True}
    return {"ok": True, "said": "merged main into %s" % ws["branch"]
            if merged_any else "already up to date", "conflicts": [],
            "resolved": False, "aborted": False}


# ---------------------------------------------------------------------------
# the manifest and the resolver's prompt
# ---------------------------------------------------------------------------
def _session_dir(sid, base):
    return os.path.join(base, "sessions", sid)


def _tracked_bytes(root, cap=4096):
    """`{rel: base64 bytes}` of every tracked or untracked-not-ignored file
    in checkout `root` now (up to `cap` files): the owner's working copy,
    uncommitted edits included, so a resolver write to main can be put back
    byte for byte (`_restore_main_files`), never only to HEAD. A missing
    file is absent."""
    import base64
    got = {}
    code, out = _git(root, "ls-files", "-z", "--cached", timeout=30)
    names = [p for p in (out or "").split("\0") if p] if code == 0 else []
    code, out = _git(root, "ls-files", "--others", "--exclude-standard", "-z",
                     timeout=30)
    if code == 0 and out:
        names += [p for p in out.split("\0") if p]
    for rel in sorted(set(names))[:cap]:
        full = os.path.join(root, rel)
        if os.path.islink(full):
            got[rel] = base64.b64encode(
                ("link:" + os.readlink(full)).encode("utf-8")).decode("ascii")
            continue
        if not os.path.isfile(full):
            continue
        try:
            with open(full, "rb") as fh:
                got[rel] = base64.b64encode(fh.read()).decode("ascii")
        except OSError:
            continue
    return got


def prepare_manifest(ws, sid, base, conflicts, nonce=None, side_bytes=None):
    """Write `sessions/<id>/conflicts.json` describing every conflicted path
    (class, stage labels, ignored side copies under `sessions/<id>/conflicts/
    <nonce>/`), and for writer JSON files write main's valid JSON into the
    conflicted path as the starting point the board writers edit. Returns
    `(manifest path, entries)`; entries carry `path, kind, base, session,
    main` (the stage copies' paths, or None), `subject`, `labels`."""
    root = ws["root"]
    where = _session_dir(sid, base)
    os.makedirs(where, exist_ok=True)
    nonce = str(nonce) if nonce else "%d-%d" % (int(time.time() * 1000),
                                                os.getpid())
    side = os.path.join(where, "conflicts", nonce)
    entries = []
    # progress.json goes first: the guide and map writers validate every
    # revealed position against the recorded one, so a position main added
    # must already be recorded when they run.
    ordered = sorted(conflicts, key=lambda r: (os.path.basename(r) !=
                                               "progress.json", str(r)))
    # The unmerged index stages of every conflict, taken ONCE now (before any
    # writer commits on the branch): a writer commit clears the index's
    # unmerged entries, and a delete/rename conflict must stay classified as
    # one whatever the resolver does later.
    unmerged0 = set(unmerged(root))
    stage_map = dict((rel, _unmerged_stages(root, rel, unmerged0))
                     for rel in conflicts)
    for rel in ordered:
        kind = classify(root, rel, unmerged_ok=True, entries=stage_map)
        st = stages(root, rel)
        held = (side_bytes or {})
        if kind in ("memo", "media", "blueprint") and 3 in st and \
                (rel, "main") in held:
            # The bytes the harness itself holds in memory, not the copy on
            # disk: a side copy tampered with during the turn is never what
            # the merge starts from.
            st = dict(st)
            st[3] = held[(rel, "main")]
        ent = {"path": rel, "kind": kind, "subject": _subject_id(rel),
               "base": None, "session": None, "main": None,
               "labels": {"base": "common ancestor", "session": "session "
                          "(yours)", "main": "main (the other side)"}}
        safe_rel = rel.replace("/", "__")
        if kind == "build":
            entries.append(ent)
            continue
        for n, key in ((1, "base"), (2, "session"), (3, "main")):
            if n in st:
                _write_bytes(os.path.join(side, key, safe_rel), st[n])
                ent[key] = "conflicts/%s/%s/%s" % (nonce, key, safe_rel)
        # For a writer JSON file, start the conflicted path from main's valid
        # JSON: the board writers edit it in place and refuse a file that
        # still holds conflict markers. TUTOR.md and documents stay as the
        # merge left them, markers and all, so the resolver edits them in
        # place (the memo writer replaces whole sections).
        if kind in ("memo", "media", "blueprint") and 3 in st:
            _write_in_place(os.path.join(root, rel), st[3])
            ent["prepared"] = "json-main" if kind in ("media", "blueprint") else "main"
        if kind == "memo" and 3 in st:
            # A memo starts from main's copy with the session's own added
            # lines carried over through the memo writer (`memo.write`), so
            # no side is dropped before the resolver turn runs; the turn then
            # edits the memo in place through `board memo`.
            base_text = (st.get(1) or b"").decode("utf-8", "replace")
            sess_text = (st.get(2) or b"").decode("utf-8", "replace")
            base_lines = set(l.strip() for l in base_text.splitlines()
                             if l.strip())
            added = []
            for ln in sess_text.splitlines():
                t = ln.strip()
                if t and not t.startswith("#") and t not in base_lines \
                        and t not in added:
                    added.append(t)
            if added:
                try:
                    memo.write(os.path.join(root, rel), "Now",
                               "\n".join(added) + "\n", append=True)
                except (OSError, ValueError):
                    pass
        entries.append(ent)
    manifest = {"session": sid, "branch": ws.get("branch"), "sid": sid,
                "conflicts": entries, "side_dir": side,
                "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    if base:
        main_was = _main_snapshot(base)
        manifest["main_before"] = main_was
        # The main checkout's tracked status and the side copies' digests:
        # the resolver runs in the branch worktree and must touch neither.
        code, main_pending = _git(base, "status", "--porcelain", "-uall", "-z")
        manifest["main_pending"] = sorted(
            p for p in (main_pending or "").split("\0") if p) if code == 0 else []
        # Everything in the main checkout the resolver must not touch: its
        # tracked and untracked state, every ignored file (materials, ink),
        # the session store, and its git config and hooks (an edit there
        # would make a later commit run a hook the resolver chose).
        manifest["main_tracked"] = _tracked_snapshot(base)
        manifest["main_ignored"] = _ignored_snapshot(base)
        manifest["main_gitfiles"] = _gitfiles_snapshot(base)
        # The sha256 digests above say what changed; the bytes before the
        # turn put a changed file back exactly (never only a deletion of
        # what the resolver made). Base64 so the manifest stays JSON.
        import base64 as _b64
        manifest["main_ignored_bytes"] = dict(
            (rel, _b64.b64encode(_read_bytes(os.path.join(base, rel))).decode(
                "ascii"))
            for rel in manifest["main_ignored"])
        _code_gd, _gd = _git(base, "rev-parse", "--git-common-dir", timeout=10)
        _gd = os.path.abspath(os.path.join(base, _gd.strip())) \
            if _code_gd == 0 and _gd else ""
        manifest["main_gitfile_bytes"] = dict(
            (rel, _b64.b64encode(_read_bytes(
                os.path.join(_gd, *rel.split("/")))).decode("ascii"))
            for rel in manifest["main_gitfiles"]
            if not rel.startswith("kind:")) if _gd else {}
        sides = {}
        for ent in entries:
            for k in ("base", "session", "main"):
                if ent.get(k):
                    sides[ent[k]] = _sha_file(
                        os.path.join(base, "sessions", sid, ent[k]))
        manifest["sides"] = sides
        # The unresolved merge state and the main checkout's working files
        # exactly as they were before the turn, for the harness's own checks
        # (never trusted from the mutable conflicts dir on disk).
        manifest["unmerged_before"] = list(unmerged(root))
        manifest["index_before"] = _index_snapshot(root)
        manifest["main_files_before"] = _tracked_bytes(base, 4096)
        manifest["session_dir"] = os.path.realpath(
            os.path.join(base, "sessions", sid))
    mpath = os.path.join(where, "conflicts.json")
    tmp = mpath + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
    os.replace(tmp, mpath)
    return mpath, entries


def _sha_file(path):
    import hashlib
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return ""


def _prompt(sid, ws, entries, manifest_path):
    root = ws["root"]
    lines = [
        "You are resolving merge conflicts in session %s's branch %s, which "
        "merges main into it. Keep BOTH sides: every change main made and "
        "every change the session made must survive." % (sid, ws["branch"]),
        "",
        "The branch worktree is %s. Work only there." % root,
        "Conflicted paths (write ONLY these; nothing else):",
    ]
    for ent in entries:
        rel = ent["path"]
        lines.append("- %s (%s%s)" % (rel, ent["kind"],
                     ", subject %s" % ent["subject"] if ent.get("subject")
                     else ""))
        for k in ("base", "session", "main"):
            if ent.get(k):
                lines.append("    %s: %s" % (ent["labels"][k], ent[k]))
        if ent["kind"] == "memo":
            lines.append("    write it ONLY through `board memo <section> "
                         "--append` or `board memo <section>` (the sections "
                         "are Where things are, Now, Open decisions, Done "
                         "recently; at most %d words in all)." % memo.WORDS)
        elif ent["kind"] == "media":
            lines.append("    write it ONLY through `board progress`, `board "
                         "guide` and `board map` (this session's board). Every "
                         "position, entry, book, chapter, bullet, character "
                         "and connection from both sides must remain.")
        elif ent["kind"] == "blueprint":
            lines.append("    write it ONLY through `board blueprint` (this "
                         "session's board). Every component, relation, part, "
                         "part relation and progress step from both sides "
                         "must remain.")
        elif ent["kind"] == "document":
            lines.append("    edit this file directly so BOTH sides' added "
                         "text is in it and no conflict markers "
                         "(<<<<<<<, =======, >>>>>>>) remain.")
        else:
            lines.append("    edit this file in place, keep both sides' text "
                         "and remove every <<<<<<<, =======, >>>>>>> line.")
    lines += [
        "",
        "Manifest: %s" % manifest_path,
        "Do not touch any other path. Do not edit RULES.md, a README, board/, "
        "sessions/ or anything outside the conflicted paths. Do not commit, "
        "stage, push, or run git commands that change history. When every "
        "conflicted file is resolved, say done."]
    return "\n".join(lines) + "\n"


def _run_resolver(sid, base, prompt, say=None):
    """Run the resolver turn synchronously through the real turn seam
    (`runner.service.resolve_turn`). `(ok, said)`."""
    from . import sessions                        # local: a cycle
    from .runner import service                   # local: heavy
    repo = sessions.repo(sid, base)
    return service.resolve_turn(base, sid, repo, prompt, say=say)


# ---------------------------------------------------------------------------
# validation of a resolved file
# ---------------------------------------------------------------------------
_MARKER = re.compile(r"^(<{7}|={7}|>{7}|\|{7})(\s|$)", re.M)


def _text(data):
    try:
        return data.decode("utf-8")
    except (UnicodeDecodeError, AttributeError):
        return None


def _has_markers(text):
    return bool(_MARKER.search(text or ""))


def _full_line(text, line):
    """Is `line` (stripped) present in `text` as a whole line?"""
    return any(l.strip() == line for l in (text or "").splitlines())


def _heading(line):
    """`(level, name)` of a Markdown heading line, or None."""
    m = re.match(r"\A(#{1,6})\s+(.*?)\s*#*\s*\Z", line or "")
    if not m:
        return None
    return len(m.group(1)), m.group(2).strip().lower()


def _is_memo_section(line):
    """Is `line` one of the four section headings (`## <section>`), the
    headings every valid TUTOR.md holds exactly once?"""
    got = _heading(line)
    if not got or got[0] != 2:
        return False
    return memo.section_name(got[1]) is not None


def validate_memo(root, rel, sides, resolved):
    """TUTOR.md under the memo rules (`memo.check_text`: the four sections,
    `memo.WORDS` words at most, no conflict markers), and every line either
    side added beyond the base survives as a whole line, subheadings
    included (only the four section headings themselves are structure a
    resolved TUTOR.md always holds)."""
    text = _text(resolved)
    if text is None:
        return False, "%s is not text" % rel
    ok, why = memo.check_text(text)
    if not ok:
        return False, "%s: %s" % (rel, why)
    base = (sides.get(1) or b"").decode("utf-8", "replace")
    have = set(l.strip() for l in (text or "").splitlines() if l.strip())
    for n, label in ((2, "session"), (3, "main")):
        side = (sides.get(n) or b"").decode("utf-8", "replace")
        for line in _added_lines(base, side):
            if _is_memo_section(line):
                continue
            if line not in have:
                return False, ("%s dropped %s's line: %s"
                               % (rel, label, line[:120]))
    return True, "ok"


def _json_doc(data):
    text = _text(data or b"")
    if text is None:
        return None
    try:
        got = json.loads(text)
    except ValueError:
        return None
    return got if isinstance(got, dict) else None


def _doc_added(base, side):
    """The `(key path, value)` pairs `side` adds beyond `base`."""
    out = []

    def walk(b, s, at):
        if isinstance(s, dict):
            b = b if isinstance(b, dict) else {}
            for k, v in s.items():
                if k in b and b.get(k) == v:
                    continue
                walk(b.get(k), v, at + [k])
        elif isinstance(s, list):
            b = b if isinstance(b, list) else []
            for item in s:
                if item not in b:
                    out.append((at, item))
        elif s != b:
            out.append((at, s))

    walk(base, side, [])
    return out


def _get_at(doc, path):
    cur = doc
    for key in path:
        if isinstance(cur, dict) and key in cur:
            cur = cur[key]
        elif isinstance(cur, list) and isinstance(key, int) and 0 <= key < len(cur):
            cur = cur[key]
        else:
            return False, None
    return True, cur


def _has_value(doc, val):
    """Does the resolved document hold `val` anywhere: a dict or list equal,
    a scalar equal, a scalar in a list, or every element of a list `val`
    present (a list both sides' values were merged into)?"""
    if isinstance(doc, dict):
        return any(_has_value(v, val) for v in doc.values())
    if isinstance(doc, list):
        if any(x == val or _has_value(x, val) for x in doc):
            return True
        if isinstance(val, list):
            # Both sides' lists merged: each element of `val` is held here.
            return bool(val) and all(
                any(x == v or _has_value(x, v) for x in doc) for v in val)
        return False
    return doc == val



# ---------------------------------------------------------------------------
# merge-aware validation helpers
# ---------------------------------------------------------------------------
def _json_id(item):
    """A stable id of one JSON item, or None for a scalar/list item."""
    if isinstance(item, dict):
        for key in ("id", "seq"):
            val = item.get(key)
            if isinstance(val, str) and val:
                return (key, val)
            if isinstance(val, int) and not isinstance(val, bool):
                return (key, val)
        return None
    return None


def _merge_item(base_it, side_it):
    """What `side_it` adds to `base_it` that stays `base_it`'s own? None when
    the whole item changed (the resolver must hold the whole changed item,
    not only the fields)."""
    if isinstance(base_it, dict) and isinstance(side_it, dict):
        if set(base_it) != set(side_it):
            return None
        changed = set(k for k in base_it if base_it[k] != side_it[k])
        if len(changed) != 1:
            return None
        only = next(iter(changed))
        return (only, side_it[only])
    return None


def _find_item(doc, bucket, ident):
    """The item named `ident` in `doc[bucket]` (a list), or None."""
    got = doc.get(bucket) if isinstance(doc, dict) else None
    if not isinstance(got, list):
        return None
    for it in got:
        if _json_id(it) == ident:
            return it
    return None


def _pull_seq(item):
    return item.get("seq") if isinstance(item, dict) else None


def _bucket_lists(doc, bucket):
    """`[(item, at)]` of `doc[bucket]`: `sections` is a dict of lists
    (`guide.json`), every other bucket a list."""
    got = doc.get(bucket) if isinstance(doc, dict) else None
    if isinstance(got, list):
        return [(it, bucket) for it in got], True
    if isinstance(got, dict):
        out = []
        for name, items in got.items():
            if isinstance(items, list):
                out += [(it, name) for it in items]
        return out, False
    return [], True


def _json_side_survives(bucket, base, side, resolved, label, rel):
    """The reason the records `side` holds in `bucket` (against `base`) are
    not kept in `resolved`, or None. `bucket` is a list, or a dict of lists
    (`guide.json` `sections`). A new record must be kept whole. A record
    both sides changed in one field must hold both values (a list holding
    each, say), never one side only; one changed in other ways must keep the
    side's whole new record or every changed value."""
    b_all, _is_list = _bucket_lists(base, bucket)
    s_all, _ = _bucket_lists(side, bucket)
    r_all, _ = _bucket_lists(resolved, bucket)
    b_list = [it for it, _n in b_all]
    r_list = [it for it, _n in r_all]
    for side_it, at in s_all:
        if side_it in b_list:
            continue
        base_it = None
        ident = _json_id(side_it)
        if ident is not None:
            if _is_list:
                base_it = next((x for x in b_list if _json_id(x) == ident),
                               None)
            else:
                base_it = next((x for x, n in b_all
                                if n == at and _json_id(x) == ident), None)
        if base_it is None:
            # A new record: it must be in the resolved list whole.
            if any(_has_value(it, side_it) for it in r_list):
                continue
            # A same-identity record with a new field (e.g. a position
            # appended to a section record the base already held) is fine;
            # one whose field changed instead replaced (rewrote) the record.
            touched = [it for it in r_list if _json_id(it) == ident] \
                if ident is not None else []
            if touched and all(isinstance(it, dict) and isinstance(side_it, dict)
                               and all(it.get(k) == v
                                       for k, v in side_it.items())
                               for it in touched):
                continue
            if isinstance(side_it, dict) and touched:
                changed = [k for k in side_it
                           if not all(isinstance(it, dict) and it.get(k) ==
                                      side_it[k] for it in touched)]
                if changed:
                    return ("%s: %s record %s from %s was rewritten; %s "
                            "changed" % (rel, bucket,
                                         json.dumps(side_it)[:80], label,
                                         ", ".join(changed[:4])))
            return ("%s: %s record %s from %s is missing"
                    % (rel, bucket, json.dumps(side_it)[:100], label))
        # An item the base held that the side changed: the side's change
        # must be kept, or its value held inside the resolved record (both
        # sides changed the same field differently -> both values kept).
        got = None
        if ident is not None:
            if _is_list:
                got = next((x for x in r_list if _json_id(x) == ident), None)
            else:
                got = next((x for x, n in r_all
                            if n == at and _json_id(x) == ident), None)
        else:
            got = side_it if side_it in r_list else None
        if got == side_it:
            continue
        field = _merge_item(base_it, side_it) \
            if isinstance(base_it, dict) and isinstance(side_it, dict) else None
        if field is not None:
            key, val = field
            if isinstance(got, dict) and got.get(key) == val:
                continue
            if _has_value(got, val) or _has_value(r_all, val):
                continue
            return ("%s: %s %s's %s changed and is missing from the resolved "
                    "file" % (rel, bucket,
                              ident[1] if ident else json.dumps(side_it)[:40],
                              key))
        changed = [(k, side_it[k]) for k in side_it
                   if base_it.get(k) != side_it[k]] \
            if isinstance(base_it, dict) and isinstance(side_it, dict) else []
        for key, val in changed:
            if isinstance(got, dict) and got.get(key) == val:
                continue
            if _has_value(got, val) or _has_value(r_all, val):
                continue
            return ("%s: %s's %s from %s is missing: %s" % (
                rel, bucket, key, label, json.dumps(val)[:80]))
    return None


def verify_json_side(base_doc, side_doc, resolved_doc, path, label):
    """Check every value `side_doc` adds beyond `base_doc` is in
    `resolved_doc`. `None` ok, else the reason."""
    if not isinstance(side_doc, dict):
        return None
    if "positions" in side_doc and isinstance(side_doc["positions"], list):
        base_pos = base_doc.get("positions", []) if isinstance(base_doc, dict) else []
        got_pos = resolved_doc.get("positions", []) if isinstance(resolved_doc, dict) else []
        for pos in side_doc["positions"]:
            if pos in base_pos:
                continue
            if pos not in got_pos:
                return "%s: progress position %r from %s is missing" % (
                    path, pos, label)
    for key, val in side_doc.items():
        if key == "positions":
            continue
        if isinstance(base_doc, dict) and base_doc.get(key) == val:
            continue
        if key in resolved_doc and resolved_doc.get(key) == val:
            continue
        added = _doc_added(base_doc.get(key) if isinstance(base_doc, dict) else None,
                           val)
        if not added and isinstance(resolved_doc, dict) \
                and resolved_doc.get(key) == val:
            continue
        if not added:
            if _has_value(resolved_doc, val):
                continue
            return "%s: %r from %s is missing" % (path, key, label)
        for at, item in added:
            if _has_value(resolved_doc.get(key, resolved_doc), item):
                continue
            at_key = "/".join(str(x) for x in at) if at else key
            return "%s: %s from %s is missing: %s" % (
                path, at_key, label, json.dumps(item)[:120])
    return None


def _validate_json_semantic(kind, root, rel, sides, resolved):
    """Semantic both-sides validation of a resolved media store or blueprint:
    every record, position, entry, component, relation, part and progress
    step either side holds is still in the resolved file as its writer wrote
    it (same record identity, same fields). A same-identity record may be
    merged into one carrying the union of both sides' fields; a duplicate
    never passes silently as a merged record. The base's common content
    survives where neither side changed it."""
    base_doc = _json_doc(sides.get(1)) or {}
    doc = _json_doc(resolved)
    if doc is None:
        return False, "%s is not valid JSON" % rel
    base_doc = _json_doc(sides.get(1)) or {}
    for n, label in ((2, "session"), (3, "main")):
        side_doc = _json_doc(sides.get(n))
        if side_doc is None:
            continue
        why = _verify_semantic_side(base_doc, side_doc, doc, rel, label)
        if why:
            return False, why
    # Base content neither side changed must still be present.
    for n, key in ((2, "session"), (3, "main")):
        pass
    for key, val in base_doc.items():
        if key == "sections":
            continue
        if isinstance(val, list):
            for item in val:
                if not _in_list(base_doc, doc.get(key) or [], item):
                    return "%s: %s from the base is missing: %s" % (
                        rel, key, json.dumps(item)[:120])
    return True, "ok"


def _verify_semantic_side(base_doc, side_doc, doc, rel, label):
    """Does every record/position/content `side_doc` holds survive in `doc`
    (a resolved store), semantically? A record is kept when an identical or
    same-identity record keeps every field of it; a list item (a position)
    must be present verbatim."""
    if not isinstance(side_doc, dict) or not isinstance(doc, dict):
        return None
    for key, val in side_doc.items():
        if key in ("sections",):
            continue
        if isinstance(val, list):
            got = doc.get(key)
            if not isinstance(got, list):
                return "%s: %s is not a list in the resolved file" % (rel, key)
            for item in val:
                if _in_list(base_doc, got, item):
                    continue
                return "%s: %s item from %s is missing: %s" % (
                    rel, key, label, json.dumps(item)[:120])
        elif isinstance(val, dict):
            got = doc.get(key)
            if not isinstance(got, dict):
                return "%s: %s is not an object in the resolved file" % (rel, key)
            why = _verify_semantic_side(val, val, got, rel, label)
            if why:
                return why
        else:
            if doc.get(key) != val:
                return "%s: %r from %s is missing" % (rel, key, label)
    return None


def _in_list(base_doc, got_list, item):
    """Is `item` present in `got_list` (exact, or with a same-identity record
    keeping all of item's fields)?"""
    return any(x == item or _record_keeps(x, item) for x in got_list)


def _record_keeps(got, item):
    """Does the record `got` keep every field of `item` (a same-identity
    record carrying a union of both sides' fields)?"""
    if not (isinstance(got, dict) and isinstance(item, dict)):
        return False
    ident_a, ident_b = _json_id(got), _json_id(item)
    if ident_a is None or ident_a != ident_b:
        return False
    for k, v in item.items():
        if k in got and got.get(k) == v:
            continue
        if k in got and _has_value(got.get(k), v):
            continue
        return False
    return True


# The list buckets of each board-writer JSON store (guide.json's sections
# are dicts of lists: handled by verify_json_side).
_JSON_BUCKETS = {
    "media": ("sections", "positions"),
    "blueprint": ("components", "relations", "parts", "part_relations",
                  "progress"),
}


def _added_lines(base_text, side_text):
    """The stripped non-empty lines `side_text` adds beyond `base_text`."""
    base = multiset((base_text or "").splitlines())
    out = []
    for line in (side_text or "").splitlines():
        s = line.strip()
        if not s:
            continue
        if base.get(s):
            base[s] -= 1
        else:
            out.append(s)
    return out


def multiset(lines):
    out = {}
    for l in lines:
        s = l.strip()
        if s:
            out[s] = out.get(s, 0) + 1
    return out


def validate_document(root, rel, sides, resolved):
    """A write-up or document: no conflict markers; both sides' added text
    survives (the resolved file holds every added line of each, as multiset
    counts); a `.tex` write-up parses under `homework.problems_in`."""
    text = _text(resolved)
    if text is None:
        return False, "%s is not text" % rel
    if _has_markers(text):
        return False, "%s still has conflict markers" % rel
    if rel.lower().endswith(".tex"):
        try:
            homework.problems_in(text)
        except Exception as exc:                             # noqa: BLE001
            return False, "%s does not parse: %s" % (rel, exc)
    base = (sides.get(1) or b"").decode("utf-8", "replace")
    have = multiset(text.splitlines())
    for n, label in ((2, "session"), (3, "main")):
        side = (sides.get(n) or b"").decode("utf-8", "replace")
        added = multiset(_added_lines(base, side))
        for line, count in added.items():
            if have.get(line, 0) < count:
                return False, ("%s dropped %s's line: %s"
                               % (rel, label, line[:120]))
    return True, "ok"


def _semantic_media(kind, sub_root, base_rel):
    """The parsed/validated model of a media store at `sub_root`, read
    through the board's own readers (`media.read_progress`, `read_guide`,
    `read_map`): `{"positions": [...]}` or the normalized guide/map, or
    `(None, reason)` on a reader refusal. `base_rel` is `"progress.json"`,
    `"guide.json"` or `"map.json"`."""
    try:
        if base_rel == "progress.json":
            return {"positions": media.read_progress(sub_root)}, None
        if base_rel == "guide.json":
            return media.read_guide(sub_root), None
        if base_rel == "map.json":
            return media.read_map(sub_root), None
    except media.Refused as exc:
        return None, str(exc)
    except OSError as exc:
        return None, "%s could not be read: %s" % (base_rel, exc)
    return None, "unknown media store %s" % base_rel


def _semantic_blueprint(sub_root):
    """The parsed/validated semantic model of a blueprint (`read_blueprint`)
    at `sub_root`, or `(None, reason)`."""
    try:
        doc = blueprint.read_blueprint(sub_root)
    except blueprint.Refused as exc:
        return None, str(exc)
    except OSError as exc:
        return None, "blueprint.json could not be read: %s" % exc
    return doc, None


def _json_side_both(kind, rel, sides, resolved, sub_root):
    """Semantic both-sides validation of a resolved media store or blueprint
    through the writers' parsed/validated models: every position, entry,
    component, relation, part and progress step of either side survives in
    the resolved file (same record identity, same fields; a same-identity
    record may merge both sides' fields), never a duplicate that readers
    silently filter out, and the base's common content survives where neither
    side changed it. Returns `(ok, reason)`."""
    name = _basename(rel)
    if kind == "media":
        if name not in ("progress.json", "guide.json", "map.json"):
            return False, "%s is not a media store" % rel
    elif kind == "blueprint":
        pass
    resolved_doc = _json_doc(resolved)
    if resolved_doc is None:
        return False, "%s is not valid JSON" % rel
    if kind == "media" and name in ("guide.json", "map.json"):
        why = _reader_duplicates(name, resolved_doc)
        if why:
            return False, why
    base_doc = _json_doc(sides.get(1))
    side_docs = [base_doc]
    for n in (2, 3):
        d = _json_doc(sides.get(n))
        if d is not None:
            side_docs.append(d)

    def _records(doc):
        out = []
        if not isinstance(doc, dict):
            return out
        for k, val in doc.items():
            if isinstance(val, list):
                bucket = ("map %s" % k) \
                    if (kind == "media" and name == "map.json") else k
                for it in val:
                    out.append((bucket, it))
            elif k == "sections" and isinstance(val, dict):
                for sec, items in val.items():
                    if isinstance(items, list):
                        for it in items:
                            out.append(("guide %s" % sec, it))
        return out

    known = {}
    all_items = []
    for doc in side_docs:
        for bucket, it in _records(doc):
            all_items.append(it)
            ident = _json_id(it)
            if ident is not None:
                known.setdefault(ident, []).append(it)
    for bucket, it in _records(resolved_doc):
        if kind == "blueprint" and bucket == "progress" \
                and isinstance(it, dict):
            # Blueprint progress identities (seq) are reassigned by the
            # writer: check field types only.
            for k, v in it.items():
                if isinstance(v, list):
                    return False, ("%s: progress has a list in scalar field "
                                   "%s; the readers would drop it"
                                   % (rel, k))
            continue
        ident = _json_id(it)
        if ident is None:
            if not any(it == x for x in all_items):
                return False, "%s: %s has an extra record %s" % (
                    rel, bucket, json.dumps(it)[:120])
            if isinstance(it, dict):
                for k, v in it.items():
                    if isinstance(v, list) and not _list_field_ok(
                            kind, name, bucket, k, it):
                        return False, ("%s: %s record has a list in scalar "
                                       "field %s; the readers would drop it"
                                       % (rel, bucket, k))
            continue
        if ident not in known:
            return False, "%s: %s has an extra record %s" % (
                rel, bucket, json.dumps(it)[:120])
        # A list is never a stand-in for a scalar field: the writers' readers
        # filter such a record out silently, dropping a side. Only the fields
        # that are lists by schema (an entry's aliases/links, a chapter's
        # summary bullets, a relation's between pair) may hold a list; a list
        # carried by a side or the branch in any scalar field is refused.
        for k, v in it.items():
            if isinstance(v, list) and not _list_field_ok(kind, name, bucket,
                                                          k, it):
                return False, ("%s: %s record %s has a list in scalar "
                               "field %s; the readers would drop it"
                               % (rel, bucket, json.dumps(ident)[:60], k))
    for n, label in ((2, "session"), (3, "main")):
        side_doc = _json_doc(sides.get(n))
        if side_doc is None:
            continue
        if kind == "blueprint":
            # Blueprint: each side's parsed model (`read_blueprint`
            # normalizes) must survive in the resolved parsed model.
            why = _blueprint_side_survives(base_doc, side_doc, resolved_doc,
                                           rel, label)
            if why:
                return False, why
            continue
        if name == "progress.json":
            why = _progress_side_survives(base_doc, side_doc, resolved_doc,
                                          rel, label)
        elif name == "guide.json":
            why = _guide_side_survives(base_doc, side_doc, resolved_doc,
                                       rel, label)
        else:
            why = _map_side_survives(base_doc, side_doc, resolved_doc,
                                     rel, label)
        if why:
            return False, why
    return True, "ok"


def _list_field_ok(kind, name, bucket, key, item):
    """Is `key` a schema list field of this record (never a scalar)? An
    entry's `aliases`/`links`, a chapter's `summary` bullets, a connection's
    `between` pair (and a guide's `sections`/`positions` lists)."""
    if not isinstance(item, dict):
        return False
    if kind == "blueprint":
        return False
    if bucket in ("sections", "positions"):
        return True
    if bucket.startswith("guide "):
        return key in ("aliases", "links")
    if bucket in ("map books", "map chapters", "map characters",
                  "map connections"):
        if bucket == "map chapters":
            return key == "summary"
        if bucket == "map characters":
            return key == "aliases"
        if bucket == "map connections":
            return key == "between"
    return False


def _record_has(rec, want):
    """Does `rec` (a parsed record dict) carry every field of `want` with the
    same value (a scalar both sides changed differently may be a list holding
    both values)?"""
    if not isinstance(rec, dict) or not isinstance(want, dict):
        return rec == want
    for k, v in want.items():
        if k in rec and rec.get(k) == v:
            continue
        # A list is never a stand-in for a scalar field: the writers'
        # readers filter such a record out silently, dropping a side.
        return False
    return True


def _reader_duplicates(name, doc):
    """The readers' own identity over the WHOLE resolved store: a guide entry
    id that appears twice anywhere (one section or two) or a map record id
    that appears in two collections is a record `read_guide`'s or
    `_filter_map`'s one global seen set keeps only the first of, silently
    dropping the other side. Any second record with the same identity is
    refused, identical or a superset included: the readers keep only the
    first, so the duplicate's fields are dropped. Returns a reason or None."""
    if not isinstance(doc, dict):
        return None
    seen = {}

    def note(label, item, ident):
        got = seen.get(ident)
        if got is None:
            seen[ident] = (label, item)
            return None
        other_label, first = got
        return ("%s: record %s appears twice (%s and %s); the reader keeps "
                "only the first, dropping a side"
                % (name, json.dumps(ident)[:80], other_label, label))

    if name == "guide.json":
        sections = doc.get("sections") or {}
        if not isinstance(sections, dict):
            return None
        for sec, items in sections.items():
            if not isinstance(items, list):
                continue
            for item in items:
                if _json_id(item) is None:
                    continue
                why = note("guide %s" % sec, item, _json_id(item))
                if why:
                    return why
        return None
    for key in ("books", "chapters", "characters", "connections"):
        items = doc.get(key)
        if not isinstance(items, list):
            continue
        for item in items:
            if _json_id(item) is None:
                continue
            why = note("map %s" % key, item, _json_id(item))
            if why:
                return why
    return None


def _list_side_survives(base_list, side_list, resolved_list, rel, bucket,
                        label):
    """Every item `side_list` holds must be in `resolved_list` exactly, or as
    a same-identity record keeping every field of it (a union of both sides'
    fields on one record). Two resolved records with the same identity is a
    duplicate: the writers' readers would silently drop one side's, so it
    never passes as a merge. Returns a reason or None."""
    resolved_list = resolved_list or []
    by_id = {}
    for x in resolved_list:
        ident = _json_id(x)
        if ident is not None:
            by_id.setdefault(ident, []).append(x)
    # Every identity in the resolved list must be unique: the writers'
    # readers filter duplicates silently, which would drop a side's record.
    for ident, got in by_id.items():
        if len(got) > 1:
            return "%s: %s has duplicate records %s (%s)" % (
                rel, bucket, ident[1], json.dumps(got[0])[:80])
    for item in side_list or []:
        ident = _json_id(item)
        if item in resolved_list:
            continue
        if ident is not None:
            got = by_id.get(ident) or []
            if not got:
                return "%s: %s record from %s is missing: %s" % (
                    rel, bucket, label, json.dumps(item)[:120])
            if _record_has(got[0], item):
                continue
            return "%s: %s record from %s was changed: %s" % (
                rel, bucket, label, json.dumps(item)[:120])
        return "%s: %s item from %s is missing: %s" % (
            rel, bucket, label, json.dumps(item)[:120])
    return None


def _progress_side_survives(base_doc, side_doc, resolved_doc, rel, label):
    def positions(doc):
        said = doc.get("positions") if isinstance(doc, dict) else None
        return said if isinstance(said, list) else []
    got = positions(resolved_doc)
    for pos in positions(side_doc):
        if pos not in got:
            return "%s: progress position %r from %s is missing" % (
                rel, pos, label)
    # The base's common positions must survive unless both sides dropped
    # them (append-only progress never drops one).
    for pos in positions(base_doc):
        if pos not in got:
            return "%s: progress position %r from the base is missing" % (
                rel, pos)
    return None


def _guide_side_survives(base_doc, side_doc, resolved_doc, rel, label):
    base_secs = (base_doc or {}).get("sections") or {}         if isinstance(base_doc, dict) else {}
    side_secs = (side_doc or {}).get("sections") or {}         if isinstance(side_doc, dict) else {}
    got_secs = (resolved_doc or {}).get("sections") or {}         if isinstance(resolved_doc, dict) else {}
    for sec, items in side_secs.items():
        if not isinstance(items, list):
            continue
        base_items = base_secs.get(sec) if isinstance(base_secs, dict) else None
        got_items = got_secs.get(sec) if isinstance(got_secs, dict) else None
        why = _list_side_survives(base_items or [], items, got_items or [],
                                  rel, "guide %s" % sec, label)
        if why:
            return why
    # Base entries: an entry the side changed must survive (above); an entry
    # neither side changed must still be in its section.
    for sec, items in base_secs.items() if isinstance(base_secs, dict) else ():
        if not isinstance(items, list):
            continue
        got_items = got_secs.get(sec) if isinstance(got_secs, dict) else None
        for item in items:
            ident = _json_id(item)
            if ident is not None:
                present = any(_json_id(x) == ident for x in (got_items or []))
            else:
                present = item in (got_items or [])
            if not present:
                return "%s: guide %s entry from the base is missing: %s" % (
                    rel, sec, json.dumps(item)[:100])
    return None


def _map_side_survives(base_doc, side_doc, resolved_doc, rel, label):
    for key in ("books", "chapters", "characters", "connections"):
        base_items = (base_doc or {}).get(key) if isinstance(base_doc, dict) else None
        side_items = (side_doc or {}).get(key) if isinstance(side_doc, dict) else None
        got_items = (resolved_doc or {}).get(key) if isinstance(resolved_doc, dict) else None
        why = _list_side_survives(base_items or [], side_items or [],
                                  got_items or [], rel, "map %s" % key, label)
        if why:
            return why
        for item in base_items or []:
            ident = _json_id(item)
            if ident is not None:
                present = any(_json_id(x) == ident for x in (got_items or []))
            else:
                present = item in (got_items or [])
            if not present:
                return "%s: map %s record from the base is missing: %s" % (
                    rel, key, json.dumps(item)[:100])
    return None


def _blueprint_side_survives(base_doc, side_doc, resolved_doc, rel, label):
    """Blueprint: `resolved_doc` (read through `read_blueprint`) must keep
    every component, relation, part, part relation and progress step of the
    side, plus next/current; a record identity must appear once (duplicates
    filtered by the reader lose a side)."""
    base_doc = base_doc if isinstance(base_doc, dict) else {}
    for key in ("components", "relations", "parts", "part_relations"):
        why = _list_side_survives(base_doc.get(key) or [],
                                  side_doc.get(key) or [],
                                  resolved_doc.get(key) or [],
                                  rel, "blueprint %s" % key, label)
        if why:
            return why
    # Progress steps: (seq, component, text) — a side's steps survive as
    # the same triple (a helper's step text must survive in full).
    got_steps = [(p.get("seq"), p.get("component"), p.get("text"))
                 for p in (resolved_doc.get("progress") or [])]
    for p in side_doc.get("progress") or []:
        triple = (p.get("seq"), p.get("component"), p.get("text"))
        if triple not in got_steps:
            # A step renumbered by the writer (seq reassigned when two sides'
            # steps collided) still survives as its (component, text).
            if any(c == p.get("component") and t == p.get("text")
                   for _s, c, t in got_steps):
                continue
            return "%s: blueprint progress step from %s is missing: %s" % (
                rel, label, json.dumps(p)[:120])
    # `next` and `current` (when the side set one) survive.
    for key in ("next", "current"):
        if side_doc.get(key) is not None and resolved_doc.get(key) != side_doc.get(key):
            return "%s: blueprint %s from %s is missing" % (rel, key, label)
    return None


def validate_json(kind, root, rel, sides, resolved):
    """Validate a resolved media store or blueprint: parses as a JSON object,
    no conflict markers, the subject's readers accept it, and every position,
    entry, component, relation, part and progress step that either side holds
    is still there (semantic, both sides, through the writers' parsed
    models)."""
    text = _text(resolved)
    if text is None:
        return False, "%s is not text" % rel
    if _has_markers(text):
        return False, "%s still has conflict markers" % rel
    try:
        doc = json.loads(text)
    except ValueError as exc:
        return False, "%s is not valid JSON: %s" % (rel, exc)
    if not isinstance(doc, dict):
        return False, "%s must be a JSON object" % rel
    # The subject root (the worktree's subject directory) to run readers on.
    parts = rel.split("/")
    sub_root = os.path.join(root, *parts[:2]) if len(parts) >= 2 else root
    dest = os.path.join(root, rel)
    if not os.path.isdir(sub_root):
        # No subject root on disk (a fixture, not a checkout): validate the
        # JSON without the writers' readers, which need the subject.
        ok_b, why_b = _json_side_both(kind, rel, sides, resolved, sub_root)
        if not ok_b:
            return False, why_b
        name = _basename(rel)
        if kind == "media" and name in ("guide.json", "map.json"):
            why_dup = _reader_duplicates(name, doc)
            if why_dup:
                return False, why_dup
        return True, "ok"
    old = _read_bytes(dest)
    try:
        _write_bytes(dest, resolved)
        if kind == "media":
            try:
                if _basename(rel) == "progress.json":
                    media.read_progress(sub_root)
                elif _basename(rel) == "guide.json":
                    media.read_progress(sub_root)
                    media.read_guide(sub_root)
                elif _basename(rel) == "map.json":
                    media.read_progress(sub_root)
                    media.read_map(sub_root)
            except media.Refused as exc:
                return False, "%s: %s" % (rel, exc)
        elif kind == "blueprint":
            try:
                blueprint.read_blueprint(sub_root)
            except blueprint.Refused as exc:
                return False, "%s: %s" % (rel, exc)
        # Semantic both-sides validation through the writers' parsed models.
        ok_b, why_b = _json_side_both(kind, rel, sides, resolved, sub_root)
        if not ok_b:
            return False, why_b
        # The writers' readers keep only what they normalize: every record
        # the resolved file holds must be one the readers actually return (a
        # record they silently drop would lose that side's content).
        return _reader_models_complete(kind, rel, doc, sub_root)
    finally:
        _write_bytes(dest, old)


def _reader_models_complete(kind, rel, doc, sub_root):
    """Every record the resolved store holds is one its writer's reader
    returns (same identity, same scalar fields), a guide entry not duplicated
    across sections and a map id not repeated across collections. Returns
    `(ok, reason)`."""
    name = _basename(rel)
    if kind == "media":
        if name not in ("progress.json", "guide.json", "map.json"):
            return False, "%s is not a media store" % rel
        model, why = _semantic_media(kind, sub_root, name)
        if model is None:
            return False, "%s: %s" % (rel, why)
        if name == "progress.json":
            pos = doc.get("positions")
            if not isinstance(pos, list):
                return False, "%s: progress.json positions must be a list" % rel
            got = model.get("positions") or []
            for item in pos:
                if item not in got:
                    return False, ("%s: the progress reader dropped position %r"
                                   % (rel, item))
            return True, "ok"
        if name == "guide.json":
            why_dup = _reader_duplicates(name, doc)
            if why_dup:
                return False, why_dup
            return _records_in_reader(rel, "guide %s",
                                      _guide_records(doc),
                                      _guide_records(model), "read_guide")
        why_dup = _reader_duplicates(name, doc)
        if why_dup:
            return False, why_dup
        return _records_in_reader(rel, "map %s", _map_records(doc),
                                  _map_records(model), "read_map")
    if kind == "blueprint":
        if name != "blueprint.json":
            return False, "%s is not a blueprint" % rel
        model, why = _semantic_blueprint(sub_root)
        if model is None:
            return False, "%s: %s" % (rel, why)
        ok, why = _records_in_reader(rel, "blueprint %s",
                                     _blueprint_records(doc),
                                     _blueprint_records(model),
                                     "read_blueprint")
        if not ok:
            return False, why
        for key in ("next", "current"):
            if doc.get(key) is not None and model.get(key) != doc.get(key):
                return False, ("%s: the blueprint reader dropped %s"
                               % (rel, key))
        return True, "ok"
    return True, "ok"


def _guide_records(doc):
    """`[(section, item)]` of a guide store (raw or normalized)."""
    out = []
    sections = doc.get("sections") if isinstance(doc, dict) else None
    if not isinstance(sections, dict):
        return out
    for sec, items in sections.items():
        if not isinstance(items, list):
            continue
        for item in items:
            out.append(("guide %s" % sec, item))
    return out


def _map_records(doc):
    out = []
    if not isinstance(doc, dict):
        return out
    for key in ("books", "chapters", "characters", "connections"):
        items = doc.get(key)
        if not isinstance(items, list):
            continue
        for item in items:
            out.append(("map %s" % key, item))
    return out


def _blueprint_records(doc):
    out = []
    if not isinstance(doc, dict):
        return out
    for key in ("components", "relations", "parts", "part_relations"):
        items = doc.get(key)
        if not isinstance(items, list):
            continue
        for item in items:
            out.append(("blueprint %s" % key, item))
    items = doc.get("progress")
    if isinstance(items, list):
        for item in items:
            out.append(("blueprint progress", item))
    return out


def _records_in_reader(rel, label_fmt, raw_records, model_records, reader):
    """Every record `raw_records` holds (`[(label, item)]`) must be one
    `model_records` (the reader's output) returns, by identity and scalar
    fields (progress steps by component and text); a record the reader drops
    or rewrites from its scalar fields is refused. Returns `(ok, reason)`."""
    by_ident = {}
    model_progress = []
    for label, item in model_records:
        if label == "blueprint progress" and isinstance(item, dict):
            model_progress.append(item)
            continue
        ident = _json_id(item)
        if ident is not None:
            by_ident.setdefault(ident, []).append((label, item))
    for label, item in raw_records:
        if label == "blueprint progress" and isinstance(item, dict):
            model_progress_has = any(
                p.get("component") == item.get("component")
                and p.get("text") == item.get("text")
                for p in model_progress)
            if not model_progress_has:
                return False, ("%s: the %s reader dropped a progress step: %s"
                               % (rel, reader, json.dumps(item)[:120]))
            continue
        ident = _json_id(item)
        if ident is None:
            return False, ("%s: the %s reader dropped a malformed record: %s"
                           % (rel, reader, json.dumps(item)[:120]))
        found = None
        for mlabel, m in by_ident.get(ident, []):
            if mlabel == label and _record_has(m, item):
                found = (mlabel, m)
                break
        if found is None:
            return False, ("%s: the %s reader dropped or changed a record: %s"
                           % (rel, reader, json.dumps(item)[:120]))
        if label.startswith("blueprint ") and label != "blueprint progress":
            if _has_list_value(item) or _has_list_value(found[1]):
                return False, ("%s: the %s reader dropped or changed a record: %s"
                               % (rel, reader, json.dumps(item)[:120]))
    return True, "ok"


def _has_list_value(item):
    return isinstance(item, dict) and any(
        isinstance(v, list) for v in item.values())


def validate_file(root, rel, sides, resolved):
    """Validate one resolved conflict by its class. `(ok, reason)`."""
    kind = classify(root, rel, unmerged_ok=True)
    if kind == "memo":
        return validate_memo(root, rel, sides, resolved)
    if kind in ("media", "blueprint"):
        return validate_json(kind, root, rel, sides, resolved)
    if kind == "document":
        return validate_document(root, rel, sides, resolved)
    if kind == "build":
        return True, "ok"
    return False, "%s is not a path a resolver may resolve" % rel


# ---------------------------------------------------------------------------
# the resolver turn, validation, staging and the merge commit
# ---------------------------------------------------------------------------
def _refs_snapshot(root):
    """`{refname: sha}` of every local ref in `root`'s repository (the branch
    worktree shares the main checkout's refs, so a resolver that makes or
    moves a ref anywhere is seen)."""
    code, out = _git(root, "for-each-ref", "--format=%(refname) %(objectname)",
                     timeout=10)
    if code != 0:
        return {}
    got = {}
    for line in out.splitlines():
        bits = line.split()
        if len(bits) == 2:
            got[bits[0]] = bits[1]
    return got


def _untracked_snapshot(root):
    """`{rel: sha256 or None}` of every untracked, non-ignored file in the
    worktree `root` now: on a conflict-free read of HEAD's tree nothing is
    there, so any the resolver makes is caught. A symlink or directory is
    recorded with its kind."""
    code, out = _git(root, "ls-files", "--others", "--exclude-standard", "-z",
                     timeout=30)
    if code != 0 or not out:
        return {}
    got = {}
    for rel in (p for p in out.split("\0") if p):
        full = os.path.join(root, rel)
        try:
            st = os.lstat(full)
            if stat.S_ISLNK(st.st_mode) or stat.S_ISDIR(st.st_mode):
                got[rel] = None
            elif stat.S_ISREG(st.st_mode):
                got[rel] = _sha_file(full)
        except OSError:
            continue
    return got


def _path_values(root, paths, skip_dirs=()):
    """`{rel: value}` of the paths `paths` as they stand under `root` right
    now: a symlink's `link:<target>` (and its link mode), a regular file's
    `<mode>:<sha256>` (the permission bits travel with the bytes, so a chmod
    is a change), a directory's `dir:<mode>`, or `missing`. Every parent
    between `root` and the path is a real directory under `root` (walked
    with lstat, never followed through a symlink); a path whose parent is a
    symlink or a file is `under:non-dir` because what stands at it is not
    what a plain stat would report. Directories under `skip_dirs` are not
    walked into."""
    got = {}
    skip = set(skip_dirs)
    dir_cache = {}

    def real_dir(acc):
        """`acc` is a real directory under `root` with no symlink in its
        chain (each part checked with lstat from `root` down)."""
        if acc in dir_cache:
            return dir_cache[acc]
        parent, _, _name = acc.rpartition("/")
        if parent and not real_dir(parent):
            dir_cache[acc] = False
            return False
        try:
            st = os.lstat(os.path.join(root, acc))
            ok = stat.S_ISDIR(st.st_mode)
        except OSError:
            ok = False
        dir_cache[acc] = ok
        return ok

    def parents_ok(rel):
        parts = rel.split("/")[:-1]
        if not parts:
            return True
        return all(real_dir("/".join(parts[:i + 1]))
                   for i in range(len(parts)))

    def walk_dir(rel):
        full = os.path.join(root, rel)
        try:
            st = os.lstat(full)
        except OSError:
            return
        if stat.S_ISLNK(st.st_mode):
            try:
                got[rel] = "link:" + os.readlink(full)
            except OSError:
                got[rel] = "link:"
            return
        if stat.S_ISDIR(st.st_mode):
            got[rel] = "dir:%04o" % stat.S_IMODE(st.st_mode)
            if rel in skip:
                return
            try:
                names = sorted(os.listdir(full))
            except OSError:
                names = []
            for name in names:
                walk_dir(rel + "/" + name)
            return
        if stat.S_ISREG(st.st_mode):
            got[rel] = "%04o:%s" % (stat.S_IMODE(st.st_mode), _sha_file(full))

    for rel in sorted(set(p for p in paths if p)):
        if not parents_ok(rel):
            got[rel] = "under:non-dir"
            continue
        walk_dir(rel)
        # An ignored directory `git ls-files --others` lists as a directory
        # is walked whole above; a path that is a directory gets its own
        # entry and its children.
    return got


def _ignored_snapshot(root):
    """`{rel: value}` of the ignored files and directories in the worktree
    `root` now (the files that never show in `git status`), with each
    entry's permission bits and kind."""
    code, out = _git(root, "ls-files", "--others", "--ignored",
                     "--exclude-standard", "-z", timeout=30)
    if code != 0 or not out:
        return {}
    names = [p for p in out.split("\0") if p]
    got = _path_values(root, names)
    # The session store is ignored as a whole: snapshot each of its entries
    # (one level, then files) so a file the resolver writes inside it is
    # detected as `sessions/<sid>/<name>`, not only as a change to `sessions`.
    sess = os.path.join(root, "sessions")
    try:
        is_real_dir = stat.S_ISDIR(os.lstat(sess).st_mode)
    except OSError:
        is_real_dir = False
    if is_real_dir:
        try:
            for name in sorted(os.listdir(sess)):
                k = "sessions/" + name
                if k in got:
                    continue
                try:
                    st = os.lstat(os.path.join(sess, name))
                except OSError:
                    continue
                if stat.S_ISLNK(st.st_mode):
                    try:
                        got[k] = "link:" + os.readlink(os.path.join(sess, name))
                    except OSError:
                        got[k] = "link:"
                elif stat.S_ISDIR(st.st_mode):
                    got[k] = "dir:%04o" % stat.S_IMODE(st.st_mode)
                    try:
                        for sub in sorted(os.listdir(os.path.join(sess, name))):
                            sk = k + "/" + sub
                            try:
                                sst = os.lstat(os.path.join(sess, name, sub))
                            except OSError:
                                continue
                            if stat.S_ISLNK(sst.st_mode):
                                try:
                                    got[sk] = "link:" + os.readlink(
                                        os.path.join(sess, name, sub))
                                except OSError:
                                    got[sk] = "link:"
                            elif stat.S_ISDIR(sst.st_mode):
                                got[sk] = "dir:%04o" % stat.S_IMODE(sst.st_mode)
                            elif stat.S_ISREG(sst.st_mode):
                                got[sk] = "%04o:%s" % (
                                    stat.S_IMODE(sst.st_mode),
                                    _sha_file(os.path.join(sess, name, sub)))
                    except OSError:
                        pass
                elif stat.S_ISREG(st.st_mode):
                    got[k] = "%04o:%s" % (stat.S_IMODE(st.st_mode),
                                          _sha_file(os.path.join(sess, name)))
        except OSError:
            pass
    return got


def _dirs_snapshot(root, cap=20000):
    """`{rel: mode}` of every real directory under `root` outside .git and
    sessions (a directory's permission bits included), never following a
    symlink."""
    got = {}
    try:
        top = sorted(os.listdir(root))
    except OSError:
        return got
    stack = [n for n in top if n != ".git"]
    while stack and len(got) < cap:
        rel = stack.pop()
        full = os.path.join(root, rel)
        try:
            st = os.lstat(full)
        except OSError:
            continue
        if not stat.S_ISDIR(st.st_mode):
            continue
        got[rel] = "dir:%04o" % stat.S_IMODE(st.st_mode)
        if rel == "sessions":
            continue
        try:
            names = sorted(os.listdir(full))
        except OSError:
            names = []
        for n in names:
            stack.append(rel + "/" + n)
    return got


def _head_tree(root):
    """`HEAD`'s tree line (`git ls-tree -r HEAD`): the tracked files and
    their blobs a clean merge staged into the index at `root`."""
    code, out = _git(root, "ls-tree", "-r", "HEAD", timeout=30)
    return out if code == 0 else None


def _index_snapshot(root):
    """`{rel: (mode, sha)}` of every stage-0 index entry (the staged tree of
    the merge): `git ls-files --stage` read as a dict. A conflicted path has
    no stage 0 (its entry is absent); a cleanly merged one has its blob id."""
    code, out = _git(root, "ls-files", "--stage", "-z", timeout=30)
    got = {}
    if code != 0 or not out:
        return got
    for rec in out.split("\0"):
        if not rec or "\t" not in rec:
            continue
        head, _, path = rec.partition("\t")
        bits = head.split()
        if len(bits) < 3:
            continue
        if bits[2] != "0":
            continue
        got[path] = (bits[0], bits[1])
    return got


def _cleanly_merged_paths(root, head0, conflicts, index0):
    """`{path: blob_sha}` of the paths the merge staged cleanly (not
    conflicted): every stage-0 index entry that differs from `head0`'s tree,
    with the blob sha the merge wrote. Their on-disk bytes are compared
    with `_git_path_hash(root, path)` (git's blob id of the file on disk)."""
    out = {}
    allow = set(conflicts)
    if not head0:
        return out
    code, out0 = _git(root, "ls-tree", "-r", "-z", head0, timeout=30)
    base = {}
    if code == 0 and out0:
        for rec in out0.split("\0"):
            if "\t" not in rec:
                continue
            head, _, path = rec.partition("\t")
            bits = head.split()
            if len(bits) >= 3:
                base[path] = bits[2]
    # The merge's whole delta against head0 is in the index: a new path, a
    # modified path, or a staged deletion. Any index entry that differs from
    # base came from the merge (`merge` wrote the index before the resolver
    # ran); a cleanly merged path is one that is NOT conflicted.
    for p, (mode, sha) in index0.items():
        if p in allow:
            continue
        if base.get(p) != sha:
            out[p] = sha
    # A merge deletion: a path in head0 that the index no longer holds; a
    # resolver staging its deletion would be an index entry change (`index0`
    # is the pre-turn state, so the comparison above never sees it).
    for p, sha in base.items():
        if p in allow or p in index0:
            continue
        out[p] = "deleted"
    return out


def _node(mode, sha):
    """The snapshot value of a path: a regular file's sha256, or its state
    (`dir`, `link:<target>`, `missing`)."""
    if mode == "dir":
        return "dir"
    if sha is None:
        return "missing"
    return "%s:%s" % (mode, sha)


def _tracked_snapshot(root):
    """`{rel: node}` of every path in the checkout `root` that is tracked
    (the index, HEAD's tree) or untracked-not-ignored: a write to any of
    them the resolver makes is caught, as is a replacement by a symlink or a
    directory and a mode change. `node` is "file:<sha256>", "link:<target>",
    "dir", or "missing". Paths relative to `root`."""
    got = {}
    code, out = _git(root, "ls-files", "-z", "--cached", timeout=30)
    names = [p for p in (out or "").split("\0") if p] if code == 0 else []
    code, out = _git(root, "ls-files", "--others", "--exclude-standard", "-z",
                     timeout=30)
    if code == 0 and out:
        names += [p for p in out.split("\0") if p]
    # Every tracked path's ancestor directory is checked too: replacing a
    # tracked directory with a symlink to an identical copy of it cannot
    # masquerade as an unchanged file. The walk is lstat-only and sets
    # `under:non-dir` for a path whose ancestor is a symlink or a file, so a
    # path is never resolved through a symlinked parent.
    tracked = set(p for p in names)
    extra = set()
    for rel in sorted(tracked):
        parts = rel.split("/")
        for i in range(1, len(parts)):
            p_anc = "/".join(parts[:i])
            if p_anc not in tracked:
                extra.add(p_anc)
    all_rels = sorted(tracked | extra)
    anc_state = {}
    for rel in all_rels:
        parts = rel.split("/")
        bad = False
        for i in range(1, len(parts)):
            anc = "/".join(parts[:i])
            st_a = anc_state.get(anc)
            if st_a is None:
                try:
                    st_a = "dir" if stat.S_ISDIR(
                        os.lstat(os.path.join(root, anc)).st_mode) else "non"
                except OSError:
                    st_a = "missing"
                anc_state[anc] = st_a
            if st_a != "dir":
                bad = True
                break
        if bad:
            got[rel] = "under:non-dir"
            continue
        full = os.path.join(root, rel)
        try:
            st = os.lstat(full)
        except OSError:
            got[rel] = "missing"
            continue
        if stat.S_ISLNK(st.st_mode):
            try:
                got[rel] = "link:" + os.readlink(full)
            except OSError:
                got[rel] = "link:"
        elif stat.S_ISDIR(st.st_mode):
            got[rel] = "dir"
        elif stat.S_ISREG(st.st_mode):
            got[rel] = "%s:%s" % ("x" if st.st_mode & 0o111 else "f",
                                  _sha_file(full))
        else:
            got[rel] = "other"
    return got


def _tree_entry(index, rel):
    """`(mode, sha)` of `rel` in the index snapshot `index`, or None: the
    executable bit git records (`100755` or `100644`)."""
    got = index.get(rel) if isinstance(index, dict) else None
    if isinstance(got, (tuple, list)) and len(got) >= 2:
        return got[0], got[1]
    return None


def _index_tracked_snapshot(root):
    """`{rel: (mode, sha)}` of every tracked path (`git ls-files --stage`):
    the mode git records for a regular file is `100644` or `100755`."""
    code, out = _git(root, "ls-files", "--stage", "-z", timeout=30)
    got = {}
    if code != 0 or not out:
        return got
    for rec in out.split("\0"):
        if "\t" not in rec:
            continue
        head, _, rel = rec.partition("\t")
        bits = head.split()
        if len(bits) >= 3:
            got[rel] = (bits[0], bits[1])
    return got


def _node_state(full):
    """`(exe, kind, sha)` of a path: kind is `file`, `link`, `dir`, `other`
    or `missing`; exe is the executable bit of a regular file."""
    try:
        st = os.lstat(full)
    except OSError:
        return False, "missing", None
    if stat.S_ISLNK(st.st_mode):
        try:
            return False, "link", os.readlink(full)
        except OSError:
            return False, "link", ""
    if stat.S_ISDIR(st.st_mode):
        return False, "dir", None
    if stat.S_ISREG(st.st_mode):
        return bool(st.st_mode & 0o111), "file", _sha_file(full)
    return False, "other", None


def _main_index_snapshot(base):
    """`(kind, mode, sha256)` of the main checkout's index (the staging area
    the resolver could stage into with `git add` run in the main checkout): a
    resolver staging a main path is caught even when no working-tree file
    shows it, and a symlink, directory or mode change on the index file is
    caught too (the old digest-only snapshot missed those)."""
    if not base:
        return None
    gd = _git_dir_path(base)
    if not gd:
        return None
    full = os.path.join(gd, "index")
    try:
        st = os.lstat(full)
    except OSError:
        return ("missing", None, None)
    if stat.S_ISLNK(st.st_mode):
        return ("link", None, _read_link(full))
    if stat.S_ISDIR(st.st_mode):
        return ("dir", stat.S_IMODE(st.st_mode), None)
    if not stat.S_ISREG(st.st_mode):
        return ("other", stat.S_IMODE(st.st_mode), None)
    import hashlib
    try:
        with open(full, "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return ("unreadable", stat.S_IMODE(st.st_mode), None)
    return ("file", stat.S_IMODE(st.st_mode), digest)


def _restore_main_index(base, was, mode=None):
    """Write the main checkout's index back to its `was` bytes as a real
    regular file with its recorded `mode` (a symlink or directory the
    resolver put there is removed first, never written through)."""
    if not base:
        return
    gd = _git_dir_path(base)
    if not gd:
        return
    full = os.path.join(gd, "index")
    try:
        if was is None:
            if os.path.lexists(full):
                _clear_path(full)
            return
        _write_restored(full, was, base=base)
        if mode is not None:
            os.chmod(full, mode)
    except OSError:
        pass


def _gitdir_tree_contents(gd, names=("objects", "logs", "worktrees")):
    """Exact pre-turn copy (in memory) of the regular files, symlinks and
    directory modes under the common git dir's `objects`, `logs` and
    `worktrees` trees. Used only when one of those trees is replaced as a
    whole (a symlink, file or deletion), so normal git churn there is never
    flagged while a replacement's contents are actually restored."""
    got = {}
    for top in names:
        root = os.path.join(gd, top)
        try:
            st = os.lstat(root)
        except OSError:
            continue
        if stat.S_ISLNK(st.st_mode):
            got[top] = ("link", _read_link(root), None)
            continue
        if stat.S_ISREG(st.st_mode):
            got[top] = ("file", stat.S_IMODE(st.st_mode), _read_bytes(root))
            continue
        if not stat.S_ISDIR(st.st_mode):
            continue
        got[top] = ("dir", stat.S_IMODE(st.st_mode), None)
        stack = [top]
        while stack:
            r = stack.pop()
            full = os.path.join(gd, *r.split("/"))
            try:
                names_here = sorted(os.listdir(full))
            except OSError:
                continue
            for name in names_here:
                rel = r + "/" + name
                ef = os.path.join(gd, *rel.split("/"))
                try:
                    est = os.lstat(ef)
                except OSError:
                    continue
                if stat.S_ISLNK(est.st_mode):
                    got[rel] = ("link", _read_link(ef), None)
                elif stat.S_ISDIR(est.st_mode):
                    got[rel] = ("dir", stat.S_IMODE(est.st_mode), None)
                    stack.append(rel)
                elif stat.S_ISREG(est.st_mode):
                    got[rel] = ("file", stat.S_IMODE(est.st_mode),
                                _read_bytes(ef))
    return got


def _gitdir_tree_missing(gd, content_before, top=None):
    """`[rel, ...]` entries recorded in `content_before` (a
    `_gitdir_tree_contents` snapshot of objects/logs/worktrees) that are
    gone or damaged now. Additions are ignored (normal git churn); a lost,
    replaced or truncated entry is reported. Loose objects are immutable and
    logs only grow, while worktrees' index and HEAD files change on any
    command, so byte equality is checked for objects and a stored prefix for
    logs and kind/presence for worktrees."""
    missing = []
    transient_wt = {"MERGE_HEAD", "MERGE_MSG", "MERGE_MODE", "MERGE_LABELS",
                    "AUTO_MERGE", "ORIG_HEAD"}
    for rel, val in (content_before or {}).items():
        if top is not None and rel != top and not rel.startswith(top + "/"):
            continue
        if rel.startswith("worktrees/") \
                and os.path.basename(rel) in transient_wt:
            # A merge commit in the branch worktree consumes/removes its
            # own merge state here; that is branch work, not damage to the
            # shared worktrees tree.
            continue
        kind, info, raw = val
        full = os.path.join(gd, *rel.split("/"))
        try:
            st = os.lstat(full)
        except OSError:
            missing.append(rel)
            continue
        if kind == "dir":
            if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
                missing.append(rel)
            continue
        if kind == "link":
            if not stat.S_ISLNK(st.st_mode) \
                    or _read_link(full) != info:
                missing.append(rel)
            continue
        if kind != "file":
            continue
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
            missing.append(rel)
            continue
        tree = rel.split("/", 1)[0]
        if tree not in ("objects", "logs"):
            continue
        try:
            with open(full, "rb") as fh:
                now = fh.read()
        except OSError:
            missing.append(rel)
            continue
        want = raw if isinstance(raw, bytes) else b""
        if tree == "objects":
            if now != want:
                missing.append(rel)
        elif not now.startswith(want):
            missing.append(rel)
    return missing


def _write_tree_contents(gd, content, top=None):
    """Write a `_gitdir_tree_contents` snapshot back as real directories,
    regular files (exact bytes) and symlinks with their recorded modes."""
    keys = sorted(content, key=lambda t: (t.count("/"), t))
    for rel in keys:
        if top is not None and rel != top and not rel.startswith(top + "/"):
            continue
        kind, val, raw = content[rel]
        full = os.path.join(gd, *rel.split("/"))
        try:
            if kind == "dir":
                if os.path.islink(full) or (os.path.exists(full)
                                            and not os.path.isdir(full)):
                    _clear_path(full)
                os.makedirs(full, exist_ok=True)
                os.chmod(full, val)
            elif kind == "link":
                _clear_path(full)
                os.makedirs(os.path.dirname(full) or gd, exist_ok=True)
                os.symlink(val, full)
            elif kind == "file":
                if os.path.islink(full) or (os.path.exists(full)
                                            and not os.path.isfile(full)):
                    _clear_path(full)
                os.makedirs(os.path.dirname(full) or gd, exist_ok=True)
                with open(full, "wb") as fh:
                    fh.write(raw or b"")
                os.chmod(full, val)
        except OSError:
            pass


def _copy_tree_into(gd, src, rel):
    """Copy the real directory `src`'s contents into `gd/rel` (a fresh real
    directory), without following symlinks inside it. Fallback used when the
    pre-turn content snapshot is unavailable (a direct structure restore)."""
    dst = os.path.join(gd, *rel.split("/"))
    stack = [(src, dst)]
    while stack:
        sdir, ddir = stack.pop()
        try:
            os.makedirs(ddir, exist_ok=True)
            os.chmod(ddir, stat.S_IMODE(os.lstat(sdir).st_mode))
        except OSError:
            continue
        try:
            entries = sorted(os.listdir(sdir))
        except OSError:
            continue
        for name in entries:
            sp = os.path.join(sdir, name)
            dp = os.path.join(ddir, name)
            try:
                st = os.lstat(sp)
            except OSError:
                continue
            if stat.S_ISLNK(st.st_mode):
                try:
                    os.symlink(_read_link(sp), dp)
                except OSError:
                    pass
            elif stat.S_ISDIR(st.st_mode):
                stack.append((sp, dp))
            elif stat.S_ISREG(st.st_mode):
                try:
                    with open(sp, "rb") as fh:
                        data = fh.read()
                    with open(dp, "wb") as fh:
                        fh.write(data)
                    os.chmod(dp, stat.S_IMODE(st.st_mode))
                except OSError:
                    pass


def _common_git_dir(root):
    """The repository's common git dir for `root`, with a filesystem
    fallback when the repository is temporarily damaged (an objects/index
    replacement) so a restore never bails out because git itself errors."""
    code, out = _git(root, "rev-parse", "--git-common-dir", timeout=10)
    if code == 0 and out:
        p = out.strip()
        return p if os.path.isabs(p) else os.path.abspath(
            os.path.join(root, p))
    cand = os.path.join(root, ".git")
    if os.path.isdir(cand):
        return os.path.abspath(cand)
    if os.path.isfile(cand):
        try:
            with open(cand, "r", encoding="utf-8") as fh:
                said = fh.read().strip()
            if said.startswith("gitdir:"):
                p = said[len("gitdir:"):].strip()
                return p if os.path.isabs(p) else os.path.abspath(
                    os.path.join(root, p))
        except OSError:
            pass
    return ""


def _git_dir_path(root):
    """The repository's own git dir for `root`, with the same fallback."""
    code, gd = _git(root, "rev-parse", "--git-dir", timeout=10)
    if code == 0 and gd:
        p = gd.strip()
        return p if os.path.isabs(p) else os.path.abspath(
            os.path.join(root, p))
    return _common_git_dir(root)


def _gitfiles_snapshot(root):
    """`{rel: sha256 or kind}` of the repository's shared git structure:
    `.git/config`, `.git/hooks/`, `.git/description`, `.git/info/`, the KIND
    and MODE of `.git/refs/`, `.git/objects/`, `.git/logs/`, `.git/worktrees/`
    and `.git/packed-refs`, the KIND and MODE of every entry under
    `.git/refs/` (a symlink or directory replaced by a symlink to an
    identical copy is a changed entry; the ref VALUES are compared by
    `_refs_snapshot`, while the ref files' permission bits are recorded as
    `kind:<ref>:mode` without hashing their changing contents). The trees of
    `.git/objects/`, `.git/logs/` and `.git/worktrees/` are NOT hashed or
    descended into: only the kind and mode of the root are recorded, so new
    loose objects a `git` command writes in the main checkout (a commit, a
    fetch) are not mistaken for tampering while a symlink, a replaced object
    or a directory made into a symlink, or a changed root mode, is caught.
    Keys relative to the common git dir."""
    gd = _common_git_dir(root)
    if not gd:
        return {}
    got = {}

    def kind_of(full):
        try:
            st = os.lstat(full)
        except OSError:
            return "missing"
        if stat.S_ISLNK(st.st_mode):
            return "link:" + _read_link(full)
        if stat.S_ISDIR(st.st_mode):
            return "dir"
        if stat.S_ISREG(st.st_mode):
            return "file"
        return "other"

    def mode_of(full):
        try:
            return stat.S_IMODE(os.lstat(full).st_mode)
        except OSError:
            return None

    def entry_of(full, rel, with_kind=True, with_value=True):
        """Record the entry `rel` (under `gd`) by its lstat kind and, for a
        regular file, its bytes digest and permission bits: `kind:<rel>` (a
        directory, link, file or missing) plus the file value
        `<sha256>:<mode>`."""
        try:
            st = os.lstat(full)
        except OSError:
            if with_kind:
                got["kind:" + rel] = "missing"
            return
        if with_kind:
            got["kind:" + rel] = kind_of(full)
        if stat.S_ISLNK(st.st_mode):
            return
        if stat.S_ISDIR(st.st_mode):
            if with_kind:
                got["kind:" + rel + ":mode"] = mode_of(full)
            return
        if stat.S_ISREG(st.st_mode):
            if with_value:
                got[rel] = "%s:%s" % (_path_hash(full), mode_of(full))
            else:
                got["kind:" + rel] = "file"
                # A ref file's contents change on any ordinary commit, so
                # only its permission bits are recorded here; the mode key
                # catches a chmod without mistaking a ref update for tamper.
                got["kind:" + rel + ":mode"] = mode_of(full)

    def walk_tree(top_rel, values=None):
        """Walk the real directory `gd/top_rel` with lstat only and record
        every entry. `values` is the list of sub-paths whose regular-file
        bytes and mode are hashed (`None`: every file; `[]`: kinds only, the
        objects/logs/worktrees trees); `mode_dirs` records every directory's
        mode."""
        root_dir = os.path.join(gd, *top_rel.split("/"))
        vals = top_rel != "refs"
        entry_of(root_dir, top_rel, with_value=vals)
        try:
            if os.path.islink(root_dir) or not os.path.isdir(root_dir):
                return
        except OSError:
            return
        stack = [top_rel]
        while stack:
            r = stack.pop()
            full = os.path.join(gd, *r.split("/"))
            try:
                names = sorted(os.listdir(full))
            except OSError:
                continue
            for name in names:
                k = r + "/" + name
                ef = os.path.join(gd, *k.split("/"))
                use_v = vals
                if values is not None and values == []:
                    use_v = False
                elif values is not None:
                    use_v = any(k == v or k.startswith(v + "/")
                                for v in (values or []))
                entry_of(ef, k, with_value=use_v)
                try:
                    if not os.path.islink(ef) and os.path.isdir(ef):
                        stack.append(k)
                except OSError:
                    pass

    for rel in ("config", "description", "HEAD", "packed-refs"):
        entry_of(os.path.join(gd, rel), rel)
    for sub in ("hooks", "info", "refs"):
        walk_tree(sub)
    # The trees git itself writes to during any command run in the main
    # checkout (a fetch adds loose objects and logs, a worktree add or reuse
    # edits .git/worktrees/<id>): only the ROOT kind and mode are recorded,
    # so a resolver replacing the whole `objects`/`logs`/`worktrees`
    # directory with a symlink or a file is caught and restored, while a
    # normal git write is not mistaken for tampering.
    for sub in ("objects", "logs", "worktrees"):
        entry_of(os.path.join(gd, sub), sub)
        # Additions under these trees are normal git churn; their contents
        # being emptied or all files deleted is not. The marker is stable
        # while git only adds entries and changes when the tree loses its
        # files (an empty real directory replacement included).
        got["kind:%s:files" % sub] = _tree_has_files(
            os.path.join(gd, sub))
    # Every OTHER entry of the common git dir (an index, a shallow file, a
    # resolver-invented file or directory under .git/): recorded so one the
    # resolver creates, deletes or alters is put back or removed, never left
    # behind.
    try:
        top_names = sorted(os.listdir(gd))
    except OSError:
        top_names = []
    for name in top_names:
        if name in ("config", "description", "HEAD", "packed-refs",
                    "hooks", "info", "refs", "objects", "logs", "index",
                    "COMMIT_EDITMSG", "ORIG_HEAD", "FETCH_HEAD",
                    "worktrees"):
            continue
        walk_tree(name)
    return got


def _read_link(full):
    try:
        return os.readlink(full)
    except OSError:
        return ""


def _tree_has_files(full):
    """Does `full` hold any regular file anywhere beneath it (a symlink or
    regular file at `full` itself counts)? Used by the git snapshot to catch
    an emptied `.git/objects`, `.git/logs` or `.git/worktrees` while ignoring
    normal git additions."""
    try:
        st = os.lstat(full)
    except OSError:
        return False
    if not stat.S_ISDIR(st.st_mode) or stat.S_ISLNK(st.st_mode):
        return stat.S_ISLNK(st.st_mode) or stat.S_ISREG(st.st_mode)
    for _dp, _dn, fns in os.walk(full):
        if fns:
            return True
    return False


def _path_hash(full):
    """sha256 of the file `full`, its link target for a symlink, None when
    it is not there (or is a directory)."""
    try:
        if os.path.islink(full):
            return "link:" + os.readlink(full)
        if os.path.isdir(full):
            return None
        with open(full, "rb") as fh:
            import hashlib
            return hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return None


def _ignored_mode(val):
    """The permission bits recorded in an ignored-snapshot value
    (`<mode>:<sha256>`, `dir:<mode>`, `link:<target>`, None)."""
    if isinstance(val, str):
        if val.startswith("dir:"):
            try:
                return int(val[4:], 8) & 0o7777
            except ValueError:
                return None
        if not val.startswith("link:") and ":" in val:
            try:
                return int(val.split(":", 1)[0], 8) & 0o7777
            except ValueError:
                return None
    return None


def _harness_ign_paths(sid, names=None):
    """The session store paths the runner itself writes while a resolver
    turn runs: `sessions/<sid>/agent.json`, `agent.log`, `cost.jsonl` and
    the harness's own lock files. Everything else in the store is checked."""
    out_h = set("sessions/%s/%s" % (sid, n) for n in (
        "agent.json", "agent.log", "cost.jsonl"))
    out_h.add("sessions/.tikz")
    return out_h


def _restore_ignored_paths(base, changed, before, bytes_was):
    """Put a main checkout's ignored paths `changed` back to their `before`
    state: an entry the resolver made is removed; a file gets its bytes and
    permission bits back; a directory its permission bits back; a symlink its
    target back."""
    for k in changed:
        full = os.path.join(base, k)
        was_v = before.get(k)
        if k not in before:
            _clear_path(full)
            continue
        if isinstance(was_v, str) and was_v.startswith("link:"):
            _clear_path(full)
            try:
                os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
                os.symlink(was_v[5:], full)
            except OSError:
                pass
            continue
        if isinstance(was_v, str) and was_v.startswith("dir:"):
            if os.path.islink(full) or (os.path.exists(full)
                                        and not os.path.isdir(full)):
                _clear_path(full)
            try:
                os.makedirs(full, exist_ok=True)
                mode = _ignored_mode(was_v)
                if mode is not None:
                    os.chmod(full, mode)
            except OSError:
                pass
            continue
        raw = bytes_was.get(k) if isinstance(bytes_was, dict) else None
        if raw is None:
            continue
        try:
            _write_restored(full, raw, base=base)
            mode = _ignored_mode(was_v)
            if mode is not None:
                os.chmod(full, mode)
        except OSError:
            pass


def _restore_dirs(base, before, after):
    """Put the main checkout's real directories outside .git/sessions back
    to their `before` modes: a directory the resolver made is removed
    (deepest-first), a changed mode is restored, and a directory the resolver
    removed is re-made with its mode."""
    changed = []
    for d in sorted(set(before) | set(after),
                    key=lambda p: (-p.count("/"), p)):
        was_v = before.get(d)
        now_v = after.get(d)
        if was_v == now_v:
            continue
        changed.append(d)
        full = os.path.join(base, d)
        if was_v is None:
            # a directory the resolver made: remove it if empty
            try:
                if os.path.isdir(full) and not os.path.islink(full):
                    os.rmdir(full)
            except OSError:
                pass
        elif not os.path.isdir(full) or os.path.islink(full):
            _clear_path(full)
            try:
                os.makedirs(full, exist_ok=True)
            except OSError:
                pass
            mode = _ignored_mode(was_v)
            if mode is not None:
                try:
                    os.chmod(full, mode)
                except OSError:
                    pass
        else:
            mode = _ignored_mode(was_v)
            if mode is not None:
                try:
                    if stat.S_IMODE(os.lstat(full).st_mode) != mode:
                        os.chmod(full, mode)
                except OSError:
                    pass
    return changed


def _restore_main_refs(base, refs0, sid=None):
    """Put the main repository's local refs back to the shas `refs0` held
    before the resolver turn: a moved or deleted ref is set back, a ref the
    resolver added is deleted (the session's own local code/<id> ref is kept
    when it did not exist before). Returns the ref names that differed."""
    if not base or refs0 is None:
        return []
    now = _refs_snapshot(base)
    own = "refs/heads/code/%s" % sid if sid else None
    changed = []
    for ref, sha in sorted(refs0.items()):
        if now.get(ref) != sha:
            changed.append(ref)
            _git(base, "update-ref", ref, sha)
    for ref in sorted(now):
        if ref not in refs0 and ref != own:
            changed.append(ref)
            _git(base, "update-ref", "-d", ref)
    return changed


def _main_refs_differ(base, refs0, sid=None, skip=()):
    """Names of local refs in `base` that differ from `refs0` (a moved,
    deleted or new ref), ignoring `skip` and the session's own code ref."""
    if not base or refs0 is None:
        return []
    now = _refs_snapshot(base)
    own = "refs/heads/code/%s" % sid if sid else None
    out = []
    for ref in set(now) | set(refs0):
        if ref in skip or ref == own:
            continue
        if now.get(ref) != refs0.get(ref):
            out.append(ref)
    return sorted(out)


def _restore_main_after_failed_turn(base, sid, main_tracked0, main_files_was,
                                    main_ignored0, ign_files_was, main_index0,
                                    main_index_bytes, main_git0, git_files_was,
                                    modes=None, main_dirs0=None,
                                    main_before0=None, main_refs0=None,
                                    main_git_content0=None):
    """Put the main checkout back after a resolver turn exited non-zero or
    timed out: tracked and untracked-not-ignored files (owner uncommitted
    edits included), ignored files and their modes, directory modes, the
    index, git config/hooks/.git entries and the repository's refs (a moved,
    deleted or added ref is put back). Returns the problems seen (empty when
    the turn left main untouched)."""
    where = []
    if not base:
        return where
    # Restore the shared git structure (objects/logs/worktrees, config/hooks
    # /index) BEFORE snapshotting the checkout or removing the untracked side
    # copies a resolver made: a damaged `.git/objects` makes every git read
    # fail, and stripping `.objects-copy` first would leave git unable to read
    # the repository and every later git-based restore would bail.
    now_git = _gitfiles_snapshot(base) if main_git0 else {}
    changed_git = sorted(k for k in set(now_git) | set(main_git0)
                         if now_git.get(k) != main_git0.get(k)) \
        if main_git0 else []
    if main_git0 and main_git_content0:
        gd_now = _common_git_dir(base)
        for damaged in _gitdir_tree_missing(gd_now, main_git_content0):
            key = "kind:" + damaged
            if key not in changed_git:
                changed_git.append(key)
        changed_git.sort()
    if main_git0 and changed_git:
        where.append("the main checkout's git config or hooks changed: %s"
                     % ", ".join(
                         k[5:] if k.startswith("kind:") else k
                         for k in changed_git[:4]))
        _restore_git_refs_struct(
            base, main_git0, now_git,
            content_before=main_git_content0,
            clean_refs=main_refs0)
        _restore_git_files(base, changed_git, git_files_was)
    now_tracked = _tracked_snapshot(base)
    changed = sorted(k for k in set(now_tracked) | set(main_tracked0)
                     if now_tracked.get(k) != main_tracked0.get(k))
    changed_ign = []
    _harness_ign = _harness_ign_paths(sid)
    if main_ignored0:
        now_ign = _ignored_snapshot(base)
        changed_ign = sorted(
            k for k in set(now_ign) | set(main_ignored0)
            if now_ign.get(k) != main_ignored0.get(k)
            and k not in _harness_ign)
    now_index0 = _main_index_snapshot(base) if main_index0 is not None \
        else None
    if main_index0 is not None and now_index0 != main_index0:
        where.append("the main checkout's index changed")
        idx_mode = main_index0[1] if (isinstance(main_index0, tuple)
                                      and len(main_index0) > 1) else None
        _restore_main_index(base, main_index_bytes, mode=idx_mode)
    changed_refs = _main_refs_differ(base, main_refs0, sid=sid) \
        if main_refs0 is not None else []
    if changed_refs:
        where.append("the main checkout's changed refs: %s"
                     % ", ".join(changed_refs[:4]))
        if main_git0 and not changed_git:
            _restore_git_refs_struct(
                base, main_git0, now_git,
                content_before=main_git_content0,
                clean_refs=main_refs0)
        _restore_main_refs(base, main_refs0, sid=sid)
    if changed:
        where.append("the main checkout's files changed: %s"
                     % ", ".join(changed[:4]))
        _restore_main_files(base, changed, main_tracked0, was=main_files_was,
                            modes=modes)
    if changed_ign:
        where.append("the main checkout's ignored files changed: %s"
                     % ", ".join(changed_ign[:4]))
        _restore_ignored_paths(base, changed_ign, main_ignored0,
                               ign_files_was)
    if main_ignored0 and main_dirs0 is not None:
        now_dirs = _dirs_snapshot(base)
        changed_dirs = _restore_dirs(base, main_dirs0, now_dirs)
        if changed_dirs:
            where.append("the main checkout's ignored directories "
                         "changed: %s" % ", ".join(changed_dirs[:4]))
    # The main checkout's HEAD/branch: a resolver that moved main's checkout
    # (a `git checkout` run in the main checkout) is put back too.
    if main_before0:
        main_now = _main_snapshot(base)
        if main_now.get("branch") != main_before0.get("branch") \
                or main_now.get("head") != main_before0.get("head"):
            where.append("the main checkout moved (HEAD %s -> %s)" % (
                str(main_before0.get("head"))[:12],
                str(main_now.get("head"))[:12]))
            want_branch = main_before0.get("branch")
            if want_branch:
                _git(base, "checkout", "-q", want_branch)
            elif main_before0.get("head"):
                _git(base, "checkout", "-q", "--detach",
                     main_before0["head"])
    return where


def _clear_path(full):
    """Remove whatever is at `full` (a file, a symlink, or a whole directory)
    so a restored file can be written there."""
    try:
        if os.path.islink(full) or os.path.isfile(full):
            os.remove(full)
        elif os.path.isdir(full):
            shutil.rmtree(full, ignore_errors=True)
    except OSError:
        pass


def _clear_parents(full, base):
    """Remove any symlink or file on the parent directories of `full` inside
    `base` (a tracked directory replaced by a symlink or a file)."""
    parent = os.path.dirname(full)
    real_base = os.path.realpath(base)
    stop = real_base if real_base else base
    while parent and parent != stop and parent != os.path.dirname(parent):
        if os.path.islink(parent) or (os.path.exists(parent)
                                      and not os.path.isdir(parent)):
            _clear_path(parent)
        parent = os.path.dirname(parent)


def _write_restored(full, data, exe=None, base=""):
    """Write `data` at `full` as a regular file: anything else at `full` (a
    symlink, a directory) or on its parent paths is removed first, never
    written through. `exe` restores the executable bit when given."""
    if base:
        _clear_parents(full, base)
    if os.path.islink(full) or (os.path.exists(full)
                                and not os.path.isfile(full)):
        _clear_path(full)
    os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
    with open(full, "wb") as fh:
        fh.write(data)
    if exe is not None:
        mode = os.stat(full).st_mode
        want = (mode | 0o111) if exe else (mode & ~0o111)
        if want != mode:
            os.chmod(full, want)


def _restore_main_files(base, changed, before, was=None, modes=None):
    """Put the main checkout's files `changed` back to their `before` state.
    `was` (from `_tracked_bytes`, taken before the turn) holds the exact
    bytes the file had, uncommitted owner edits included: a file with no
    entry in `was` was absent before (`before.get(rel) is None`) and is
    removed. `modes` (the index snapshot before the turn) restores the
    executable bit of a tracked regular file; without `was` the bytes come
    from the main checkout's git (its index copy, its HEAD). A symlink or a
    directory the resolver put at a tracked path is removed, never written
    through. A resolver write to the main checkout never stands. An ancestor
    of a changed path that is not a real directory any more is cleared and
    re-made as a directory before its child is written. A `dir` entry in
    `before` is a directory (with its recorded mode, `dir:<mode>` when the
    snapshot carries one): it is re-made as a real directory, not removed."""
    for rel in changed:
        parts = rel.split("/")
        for i in range(1, len(parts)):
            anc = "/".join(parts[:i])
            anc_full = os.path.join(base, anc)
            if os.path.islink(anc_full):
                _clear_path(anc_full)
            if not os.path.isdir(anc_full):
                try:
                    os.makedirs(anc_full, exist_ok=True)
                except OSError:
                    pass
    for rel in changed:
        parts = rel.split("/")
        for i in range(1, len(parts)):
            anc = "/".join(parts[:i])
            anc_full = os.path.join(base, anc)
            if os.path.islink(anc_full):
                _clear_path(anc_full)
            if not os.path.isdir(anc_full):
                try:
                    os.makedirs(anc_full, exist_ok=True)
                except OSError:
                    pass
    for rel in changed:
        full = os.path.join(base, rel)
        want = before.get(rel)
        if want in (None, "missing"):
            _clear_path(full)
            continue
        if isinstance(want, str) and want.startswith("link:"):
            if was is not None:
                data = was.get(rel)
                if isinstance(data, bytes) and data.startswith(b"link:"):
                    _clear_parents(full, base)
                    _clear_path(full)
                    try:
                        os.symlink(data[5:].decode("utf-8", "replace"), full)
                    except OSError:
                        pass
                    continue
            _clear_parents(full, base)
            _clear_path(full)
            try:
                os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
                os.symlink(want[5:], full)
            except OSError:
                pass
            continue
        if want == "other":
            _clear_path(full)
            continue
        if want == "dir" or (
                isinstance(want, str) and want.startswith("dir:")):
            if os.path.islink(full) or (os.path.exists(full)
                                        and not os.path.isdir(full)):
                _clear_path(full)
            try:
                os.makedirs(full, exist_ok=True)
                mode = _ignored_mode(want)
                if mode is not None:
                    os.chmod(full, mode)
            except OSError:
                pass
            continue
        exe = None
        if isinstance(want, str) and want[:2] in ("x:", "f:"):
            exe = want.startswith("x:")
        want_mode = _ignored_mode(want)
        if exe is None and isinstance(modes, dict):
            entry = modes.get(rel)
            if isinstance(entry, (tuple, list)) and entry:
                if entry[0] == "100755":
                    exe = True
                elif entry[0] == "100644":
                    exe = False
        if was is not None:
            data = was.get(rel)
            if data is None:
                continue
            if data.startswith(b"link:"):
                target = data[5:].decode("utf-8", "replace")
                try:
                    _clear_parents(full, base)
                    _clear_path(full)
                    os.symlink(target, full)
                except OSError:
                    pass
                continue
            try:
                _write_restored(full, data, exe=exe, base=base)
                if want_mode is not None:
                    os.chmod(full, want_mode)
            except OSError:
                pass
            continue
        code, data = _git_bytes(base, "show", ":%s" % rel)
        if code != 0:
            code, data = _git_bytes(base, "show", "HEAD:%s" % rel)
        if code == 0:
            try:
                _write_restored(full, data, exe=exe, base=base)
            except OSError:
                pass


def _restore_git_files(base, changed, before):
    """Undo a resolver's change to the repository's common git dir files
    `changed`: a file the resolver made is removed and a changed file is
    written back from the exact bytes taken before the turn (its permission
    bits restored), a ref file is put back holding its sha, and anything
    else (kind, directory mode) is handled by `_restore_git_refs_struct`."""
    gd = _common_git_dir(base)
    if not gd:
        return
    for rel in changed:
        if rel.startswith("kind:") or rel.endswith(":mode"):
            # Kinds and directory modes are put back by
            # `_restore_git_refs_struct`.
            continue
        kind_before = before.get("kind:" + rel)
        if kind_before == "dir" or kind_before == "other" or (
                isinstance(kind_before, str)
                and kind_before.startswith("link:")):
            # The resolver put a regular file where a directory or symlink
            # stood before: `_restore_git_refs_struct` already re-made it,
            # so this new value key must never clear the restored entry.
            continue
        full = os.path.join(gd, *rel.split("/"))
        was = before.get(rel)
        raw = before.get("bytes:" + rel)
        if was is None and raw is None and (
                os.path.islink(full)
                or (os.path.isdir(full) and not os.path.islink(full))):
            # No file bytes existed at this key before; what stands there
            # now is the directory or symlink `_restore_git_refs_struct`
            # re-made (a value key added for a replaced tree), never a file
            # to remove.
            continue
        if isinstance(raw, bytes):
            # The exact bytes taken before the turn (a hook, an info file,
            # config, HEAD, packed-refs, any file under .git/ other than a
            # ref): write them back as a regular file and restore the
            # permission bits the snapshot recorded (`<sha256>:<mode>`).
            mode = None
            if isinstance(was, str) and ":" in was and not was.startswith(
                    "link:") and was not in ("dir", "file", "missing",
                                             "other"):
                try:
                    mode = int(was.rsplit(":", 1)[1]) & 0o7777
                except ValueError:
                    mode = None
            if is_ref_rel(rel):
                # A ref file's content is the ref's sha, never the old
                # bytes: the value was put back by the ref restore above.
                continue
            try:
                _write_restored(full, raw, base=gd)
                os.chmod(full, mode if mode is not None else 0o644)
            except OSError:
                pass
            continue
        if isinstance(was, str) and was.startswith("link:"):
            _clear_path(full)
            try:
                os.makedirs(os.path.dirname(full) or gd, exist_ok=True)
                os.symlink(was[5:], full)
            except OSError:
                pass
            continue
        if was == "dir":
            # A real directory must be there again: a symlink to a directory
            # would pass `os.path.isdir` (it follows the link), so the path
            # is cleared and re-made as a real directory either way.
            _clear_path(full)
            try:
                os.makedirs(full, exist_ok=True)
            except OSError:
                pass
            continue
        if was == "file":
            if os.path.islink(full) or os.path.isdir(full):
                _clear_path(full)
            if not os.path.exists(full):
                try:
                    os.makedirs(os.path.dirname(full) or gd, exist_ok=True)
                    with open(full, "ab"):
                        pass
                except OSError:
                    pass
            continue
        if was is None or was == "missing":
            _clear_path(full)
            continue
        if isinstance(was, str):
            if is_ref_rel(rel):
                # The file was a ref: it is put back as a real ref file
                # holding the sha (`_put_back_git_ref_file` never writes
                # through a link).
                _put_back_git_ref_file(gd, rel)
            else:
                # An index or any other .git file without saved bytes: its
                # old bytes are gone (or the index is restored from its own
                # snapshot); remove what the resolver put there.
                _clear_path(full)


def is_ref_rel(rel):
    """`rel` (under the common git dir) is a ref file under refs/ (not a
    directory or a `kind:` key)."""
    return (isinstance(rel, str) and not rel.startswith("kind:")
            and rel.startswith("refs/") and not rel.endswith(":mode"))


def _put_back_git_ref_file(gd, rel, want=None, clean=None):
    """Write a ref's file under `gd` back as a real file holding the sha it
    should have: `want[ref]` when given, else `clean.get(ref)` (the refs'
    shas before the resolver turn), else the sha git reports for it. `rel`
    is the path relative to `gd` (or "kind:<rel>"); with `rel` None every
    ref in `clean` is checked. A file a resolver deleted, or a directory it
    made into a symlink, is put back."""
    if rel is None:
        refs = dict(clean or {})
    else:
        path_rel = rel[5:] if rel.startswith("kind:") else rel
        if not path_rel.startswith("refs/"):
            return
        refs = {path_rel: (want or {}).get(path_rel,
                                          (clean or {}).get(path_rel))}
    for path_rel, sha in sorted(refs.items()):
        full = os.path.join(gd, *path_rel.split("/"))
        if not sha:
            code, out = _git(gd, "rev-parse", "--verify", "--quiet",
                             path_rel)
            if code != 0 or not out or not _sha_re_any(out.strip()):
                continue
            sha = out.strip()
        if os.path.isfile(full) and not os.path.islink(full):
            try:
                with open(full) as fh:
                    if fh.read().strip() == sha:
                        continue
            except OSError:
                pass
        if os.path.isdir(full) and not os.path.islink(full):
            _clear_path(full)
        elif os.path.islink(full):
            try:
                os.remove(full)
            except OSError:
                pass
        try:
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w") as fh:
                fh.write(sha + "\n")
        except OSError:
            pass


def _sha_re_any(text):
    return bool(re.match(r"\A[0-9a-f]{40,64}\Z", text or ""))


def _restore_git_refs_struct(base, before, after=None, content_before=None,
                             clean_refs=None):
    """Put back the repository's shared git structure (`.git/refs` and every
    ref directory, `.git/objects`, `.git/packed-refs`, `.git/config`, HEAD,
    `.git/hooks/`, `.git/info/`, and any other entry under `.git/`) a
    resolver replaced, chmodded, created or deleted: each entry is re-made as
    its recorded kind (a real directory, a symlink, a regular file), its
    recorded permission bits are restored, and an entry the resolver added
    is removed. `after` is the snapshot taken after the turn: a new entry is
    removed deepest-first so nothing it created survives. `content_before`
    (from `_gitdir_tree_contents`) restores the contents of objects/logs/
    worktrees when such a tree is replaced as a whole; `clean_refs` holds the
    pre-turn ref shas so a ref file is written back with its old value rather
    than whatever git reports after the turn. The files' contents are also
    restored by `_restore_git_files` (bytes)."""
    gd = _common_git_dir(base)
    if not gd:
        return
    after = after or {}

    def mode_from(val):
        if isinstance(val, int):
            return val
        if isinstance(val, str) and ":" in val:
            try:
                return int(val.rsplit(":", 1)[1]) & 0o7777
            except ValueError:
                return None
        return None

    # Pass 1: directories (top-down), so a parent is a real directory before
    # its children are put back.
    dirs_before = [r[5:] for r in before
                   if r.startswith("kind:") and not r.endswith(":mode")
                   and before.get(r) == "dir"]
    for path_rel in sorted(dirs_before,
                           key=lambda t: (t.count("/"), t)):
        full = os.path.join(gd, *path_rel.split("/"))
        # `os.path.isdir` follows a symlink: a symlink to an existing
        # directory (inside main or outside) passes it, so compare the real
        # kind of what stands at `full`.
        restore_top = bool(
            content_before and path_rel in content_before
            and content_before[path_rel][0] == "dir")
        if os.path.islink(full) or not os.path.isdir(full):
            target_dir = None
            if os.path.islink(full):
                try:
                    real = os.path.realpath(full)
                    if os.path.isdir(real) and not os.path.islink(real):
                        target_dir = real
                except OSError:
                    target_dir = None
            if restore_top:
                _clear_path(full)
                _write_tree_contents(gd, content_before, top=path_rel)
                continue
            _clear_path(full)
            try:
                os.makedirs(full, exist_ok=True)
            except OSError:
                pass
            if target_dir:
                _copy_tree_into(gd, target_dir, path_rel)
        elif restore_top and _gitdir_tree_missing(
                gd, content_before, top=path_rel):
            # The tree is still a real directory of the recorded kind/mode,
            # but entries the snapshot held are missing or damaged (an empty
            # or gutted objects/logs/worktrees): put the recorded contents
            # back.
            _clear_path(full)
            _write_tree_contents(gd, content_before, top=path_rel)

    # Pass 2: links, files and missing entries (deepest-first for files).
    for rel in sorted(before, key=lambda r: (-r.count("/"), r)):
        if not rel.startswith("kind:") or rel.endswith(":mode"):
            continue
        was = before.get(rel)
        path_rel = rel[5:]
        full = os.path.join(gd, *path_rel.split("/"))
        if was == "dir":
            continue
        if isinstance(was, str) and was.startswith("link:"):
            if os.path.islink(full) and _read_link(full) == was[5:]:
                continue
            _clear_path(full)
            try:
                os.makedirs(os.path.dirname(full) or gd, exist_ok=True)
                os.symlink(was[5:], full)
            except OSError:
                pass
            continue
        if was == "file":
            if not (os.path.isfile(full) and not os.path.islink(full)):
                if os.path.lexists(full):
                    _clear_path(full)
                try:
                    os.makedirs(os.path.dirname(full) or gd, exist_ok=True)
                    with open(full, "ab"):
                        pass
                except OSError:
                    pass
        elif was == "missing":
            if os.path.lexists(full):
                _clear_path(full)

    # Pass 3: remove whatever the resolver added under .git/ (not a ref, not
    # an index change), deepest-first so a new directory is empty by then.
    new_rels = sorted((k[5:] for k in after
                       if k.startswith("kind:") and not k.endswith(":mode")
                       and k not in before),
                      key=lambda r: (-r.count("/"), r))
    for path_rel in new_rels:
        full = os.path.join(gd, *path_rel.split("/"))
        if os.path.islink(full):
            try:
                os.remove(full)
            except OSError:
                pass
        elif os.path.isdir(full):
            try:
                os.rmdir(full)
            except OSError:
                shutil.rmtree(full, ignore_errors=True)
        elif os.path.lexists(full):
            try:
                os.remove(full)
            except OSError:
                pass

    # Pass 4: permission bits on the .git directories and the regular ref
    # files (`kind:<path>:mode`), deepest-first so a parent chmod does not
    # block a child restore.
    for rel in sorted(before, key=lambda r: (-r.count("/"), r)):
        if not rel.startswith("kind:") or not rel.endswith(":mode"):
            continue
        mode = mode_from(before.get(rel))
        if mode is None:
            continue
        path_rel = rel[len("kind:"):-len(":mode")]
        full = os.path.join(gd, *path_rel.split("/"))
        try:
            st = os.lstat(full)
            if stat.S_ISLNK(st.st_mode):
                continue
            if stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode):
                if stat.S_IMODE(st.st_mode) != mode:
                    os.chmod(full, mode)
        except OSError:
            pass

    # Pass 5: every ref file under refs/ is a real file holding its sha and
    # its recorded permission bits (a file re-made here gets the bits back).
    ref_rels = sorted(
        k[5:] for k in before
        if k.startswith("kind:") and not k.endswith(":mode")
        and k[5:].startswith("refs/") and before.get(k) == "file")
    for path_rel in ref_rels:
        _put_back_git_ref_file(gd, "kind:" + path_rel, clean=clean_refs)
        mode = mode_from(before.get("kind:" + path_rel + ":mode"))
        if mode is not None:
            full = os.path.join(gd, *path_rel.split("/"))
            try:
                if os.path.isfile(full) and not os.path.islink(full):
                    if stat.S_IMODE(os.lstat(full).st_mode) != mode:
                        os.chmod(full, mode)
            except OSError:
                pass


def _refuse_resolver(ws, sid, base, conflicts, entries, entries_by_path):
    """Undo whatever the resolver changed in the branch worktree (it may have
    staged or edited any path and committed or made refs), then abort the
    merge and restore the branch tip: this checkout's main and branch refs as
    they were, the index and working tree as `HEAD`, every ignored and
    untracked path as the merge left it. The next End retries cleanly.

    `head0` (the branch tip the merge started from), `refs0` (every ref before
    the resolver turn) and `refs1` (every ref after it) are passed in
    `entries_by_path`; a writer commit on the branch is dropped -- the
    resolution was refused, so its commit must not survive either. Every ref
    changed beside HEAD and the branch is put back as `refs0` held it: a moved
    ref at its old sha, a deleted ref recreated, a new ref deleted. The
    session's own local `code/<id>` ref (made by its code steps while the
    resolver ran, never by the conflict's merge) is the session's, not a
    tampered ref, and stays."""
    root = ws["root"]
    name = ws["branch"]
    ep = entries_by_path or {}
    head0 = ep.get("__head0") or ""
    refs0 = ep.get("__refs0") or {}
    refs1 = ep.get("__refs1") or {}
    touches = []
    own_kept = set(r for r in ("refs/heads/code/%s" % sid,)
                   if r in refs1 and r not in refs0)
    for ref in sorted(set(refs0) | set(refs1)):
        if ref in ("HEAD", "refs/heads/" + name) or ref in own_kept:
            continue
        if refs0.get(ref) == refs1.get(ref):
            continue
        if ref in refs0:
            _git(root, "update-ref", ref, refs0[ref])
        else:
            _git(root, "update-ref", "-d", ref)
        touches.append(ref)
    if head0:
        code, cur = _git(root, "rev-parse", "--verify", "--quiet",
                         "refs/heads/%s" % name)
        if code == 0 and cur and cur != head0:
            _git(root, "update-ref", "-m", "resolver: refused",
                 "refs/heads/%s" % name, head0)
    # Ref files a resolver deleted or replaced (a directory made into a
    # symlink) are real files holding the ref's sha again; the ref values
    # were put back above (never a ref file left missing or a directory
    # where a file was).
    _code_gd, _out_gd = _git(root, "rev-parse", "--git-common-dir", timeout=10)
    if _code_gd == 0 and _out_gd:
        _gd = os.path.abspath(os.path.join(root, _out_gd.strip()))
        _clean_sha = dict((r, v) for r, v in refs0.items()
                          if r.startswith("refs/"))
        if head0:
            _clean_sha["refs/heads/" + name] = head0
        _put_back_git_ref_file(_gd, None, want={}, clean=_clean_sha)
    # Untracked and ignored files the resolver made: removed, so nothing it
    # wrote reaches main through a later End. The side copies and manifest
    # are written by the harness, not the resolver, and are untouched.
    for rel, was in (entries_by_path.get("__new_paths") or {}).items():
        full = os.path.join(root, rel)
        try:
            if was is None:
                if os.path.isdir(full) and not os.path.islink(full):
                    shutil.rmtree(full, ignore_errors=True)
                else:
                    os.remove(full)
            else:
                _write_in_place(full, was)
        except OSError:
            pass
    # Whatever the resolver staged, edited or committed in the worktree is
    # put back to the branch tip's tree (the conflicted files' main-side
    # baseline is written back by the caller): no side copy is trusted.
    for rel in unmerged(root):
        full = os.path.join(root, rel)
        try:
            if os.path.isfile(full):
                os.remove(full)
        except OSError:
            pass
    if head0:
        _git(root, "read-tree", "--reset", "-u", head0, timeout=60)
        _git(root, "update-ref", "-m", "resolver: refused", "HEAD", head0)
    return touches


def _resolver_raw_commits(root, head0, head1):
    """Commits in `head0..head1` the board did not ledger. A resolver
    running `git commit` itself (with `--no-verify`, or through a merge that
    consumes MERGE_HEAD) would otherwise land the merge without the
    pre-commit hook; a writer's own `gitops.commit` is ledgered so it is
    allowed."""
    if not head0 or not head1 or head0 == head1:
        return []
    code, out = _git(root, "rev-list", "--reverse",
                     "%s..%s" % (head0, head1))
    if code != 0:
        return []
    shas = [l.strip() for l in (out or "").splitlines() if l.strip()]
    if not shas:
        return []
    path = gitops._ledger(root)
    made = set()
    try:
        with open(path or "", "r", encoding="utf-8") as fh:
            made = set(l.strip() for l in fh if l.strip())
    except OSError:
        pass
    return [sha for sha in shas if sha not in made]


def resolve_conflicts(ws, sid, base, conflicts, say=None):
    """Run the resolver turn for `conflicts` in `ws`, validate what it wrote,
    stage it and commit the merge on the branch. On any failure abort the
    merge, restore the branch and the worktree exactly (no side copy
    trusted, no ref, ignored or untracked file the resolver made left behind)
    and return `(False, reason)`; `(ok, said, manifest)` on success."""
    root = ws["root"]
    head0 = ws.get("head0") or ""
    # The side copies' BYTES are held in memory here, before the turn: the
    # manifest starts writer files from main's bytes as they were, and the
    # validation compares against these bytes, never a re-read of the
    # mutable conflicts dir (a resolver could delete or alter a copy).
    side_bytes = {}
    for rel in conflicts:
        try:
            st = stages(root, rel)
        except Exception:                                    # noqa: BLE001
            st = {}
        for n, key in ((1, "base"), (2, "session"), (3, "main")):
            if n in st:
                side_bytes[(rel, key)] = st[n]
    mpath, entries = prepare_manifest(ws, sid, base, conflicts,
                                      side_bytes=side_bytes)
    # Everything the resolver must not touch, taken before the turn from the
    # harness's own state: the branch tip (`ws["head0"]`), the pre-merge
    # index, the unmerged entries, every ref, the ignored and untracked files,
    # and the main checkout (tracked, ignored, session store, git config and
    # hooks), never re-read from the turn's environment.
    refs0 = _refs_snapshot(root)
    ignored0 = _ignored_snapshot(root)
    untracked0 = _untracked_snapshot(root)
    index0 = _index_snapshot(root)
    main_tracked0 = _tracked_snapshot(base) if base else {}
    main_modes0 = _index_tracked_snapshot(base) if base else {}
    main_ignored0 = _ignored_snapshot(base) if base else {}
    main_dirs0 = _dirs_snapshot(base) if base else {}
    main_index0 = _main_index_snapshot(base) if base else None
    _code_gdi, _gdi = _git(base, "rev-parse", "--git-dir", timeout=10) if base else (1, "")
    main_index_bytes = None
    if _code_gdi == 0 and _gdi:
        try:
            with open(os.path.join(os.path.abspath(os.path.join(base, _gdi.strip())),
                                   "index"), "rb") as fh:
                main_index_bytes = fh.read()
        except OSError:
            main_index_bytes = None
    # Snapshot the git structure after reading the index (a git command
    # that refreshed the index's stat data would otherwise race the
    # snapshot and the bytes taken here).
    main_git0 = _gitfiles_snapshot(base) if base else {}
    main_refs0 = _refs_snapshot(base) if base else {}
    main_git_content0 = {}
    main_before0 = _main_snapshot(base) if base else {}
    code, main_pending = _git(base, "status", "--porcelain", "-uall", "-z") \
        if base else (1, "")
    main_pending0 = sorted(p for p in (main_pending or "").split("\0") if p) \
        if code == 0 else []
    import base64 as _b64
    main_files_was = dict(
        (rel, _b64.b64decode(enc)) for rel, enc in
        (_tracked_bytes(base) if base else {}).items())
    _code_gd, _gd = _git(base, "rev-parse", "--git-common-dir", timeout=10) \
        if base else (1, "")
    _gd = os.path.abspath(os.path.join(base, _gd.strip())) \
        if _code_gd == 0 and _gd else ""
    git_files_was = {}
    if _gd:
        main_git_content0 = _gitdir_tree_contents(_gd)
        for rel in main_git0:
            if rel.startswith("kind:") or rel.endswith(":mode"):
                # Kinds and directory modes are not file contents: their
                # bytes are put back by the ref structure helpers.
                continue
            raw = _read_bytes(os.path.join(_gd, *rel.split("/")))
            # The exact bytes before the turn, keyed `bytes:<rel>`, and the
            # snapshot value `<sha256>:<mode>` under `<rel>` so
            # `_restore_git_files` writes the bytes back AND restores the
            # recorded permission bits (config, hooks, info, other .git files).
            git_files_was[rel] = main_git0.get(rel)
            git_files_was["bytes:" + rel] = raw
    ign_files_was = dict((rel, _read_bytes(os.path.join(base, rel)))
                         for rel in main_ignored0) if base else {}
    cleanly0 = _cleanly_merged_paths(root, head0, conflicts, index0)
    prompt = _prompt(sid, ws, entries, mpath)
    turned_out = {}
    clean_ok = False
    main_restored = False
    try:
        try:
            ok, said = _run_resolver(sid, base, prompt, say=say)
        except Exception as exc:                             # noqa: BLE001
            # A resolver code path that raises is the same as a failed turn:
            # the branch and main must still be put back as they were.
            turned_out["ok"] = False
            turned_out["said"] = "the resolver turn raised: %s" % exc
            ok = False
        if turned_out or not ok:
            why_f = turned_out.get("said") if turned_out else (said or "no output")
            where_f = _restore_main_after_failed_turn(
                base, sid, main_tracked0, main_files_was, main_ignored0,
                ign_files_was, main_index0, main_index_bytes, main_git0,
                git_files_was, modes=main_modes0, main_dirs0=main_dirs0,
                main_before0=main_before0, main_refs0=main_refs0,
                main_git_content0=main_git_content0)
            main_restored = True
            refs1_f = _refs_snapshot(root)
            own_code = "refs/heads/code/%s" % sid
            refs0_f = dict((r, s) for r, s in refs0.items() if r != own_code)
            refs1_f = dict((r, s) for r, s in refs1_f.items() if r != own_code)
            if refs0_f != refs1_f:
                where_f.append("the resolver changed refs")
            _refuse_resolver(ws, sid, base, conflicts, entries,
                             {"__head0": head0, "__refs0": refs0, "__refs1": refs1_f,
                              "__new_paths": {}})
            _abort_restored(ws, conflicts, entries, sid, base, tip=head0)
            extra = ("; the resolver went outside the conflicted paths: " +
                     "; ".join(where_f)) if where_f else ""
            return False, "the resolver turn failed (%s)%s" % (
                why_f, extra), mpath
        allowed_paths = set(conflicts)
        problems = []
        # Only conflicted paths may differ from the pre-merge state. Every index
        # entry that differs from the pre-turn index (the merge's clean entries
        # included: staged or unstaged alike) is a stray, and the merge's cleanly
        # merged files must still be exactly their cleanly merged bytes.
        index1 = _index_snapshot(root)
        for p, sha in index0.items():
            if p in allowed_paths:
                continue
            if index1.get(p) != sha:
                problems.append("staged path changed: %s" % p)
        for p, sha in index1.items():
            if p in allowed_paths or p in index0 or p in cleanly0:
                continue
            problems.append("new staged path: %s" % p)
        for p, was in cleanly0.items():
            if was == "deleted":
                if os.path.lexists(os.path.join(root, p)):
                    problems.append("merge deletion recreated: %s" % p)
        for p in sorted(gitops.pending(root)):
            if p in allowed_paths or p in ignored0:
                continue
            if p in cleanly0:
                if cleanly0[p] == "deleted":
                    continue
                code_p, disk = _git_path_hash(root, p)
                if code_p != 0 or disk != cleanly0[p]:
                    problems.append("cleanly merged path changed: %s" % p)
            else:
                problems.append("new or changed path: %s" % p)
        untracked1 = _untracked_snapshot(root)
        for k in sorted(untracked1):
            if k not in untracked0 and k not in allowed_paths:
                problems.append("untracked path made: %s" % k)
        if problems:
            # A resolver that touched a path it must not is refused whether or
            # not it also wrote the main checkout: main and its refs are put
            # back (never left changed by a refused resolution).
            where_p = _restore_main_after_failed_turn(
                base, sid, main_tracked0, main_files_was, main_ignored0,
                ign_files_was, main_index0, main_index_bytes, main_git0,
                git_files_was, modes=main_modes0, main_dirs0=main_dirs0,
                main_before0=main_before0, main_refs0=main_refs0,
                main_git_content0=main_git_content0)
            main_restored = True
            refs1_p = _refs_snapshot(root)
            own_code = "refs/heads/code/%s" % sid
            refs0_p = dict((r, s) for r, s in refs0.items() if r != own_code)
            refs1_p = dict((r, s) for r, s in refs1_p.items() if r != own_code)
            if refs0_p != refs1_p:
                where_p.append("the resolver changed refs")
            if where_p:
                problems = problems + [
                    "the resolver went outside the conflicted paths: " + one
                    for one in where_p]
            _refuse_resolver(ws, sid, base, conflicts, entries,
                             {"__head0": head0, "__refs0": refs0,
                              "__refs1": refs1_p, "__new_paths": {}})
            _abort_restored(ws, conflicts, entries, sid, base, tip=head0)
            return False, ("the resolver touched paths it must not: %s"
                           % "; ".join(problems[:6])), mpath
        # What the resolver cannot touch: the main checkout (its branch, HEAD,
        # files, ignored store, session store, git config and hooks), every ref,
        # every ignored file, and the branch worktree's untracked paths.
        where = []
        if base:
            main_now = _main_snapshot(base)
            if main_before0 and (main_now.get("branch") != main_before0.get("branch")
                                 or main_now.get("head") != main_before0.get("head")):
                where.append("the main checkout moved (HEAD %s -> %s)" % (
                    str(main_before0.get("head"))[:12],
                    str(main_now.get("head"))[:12]))
            code, mp = _git(base, "status", "--porcelain", "-uall", "-z")
            mp_now = sorted(p for p in (mp or "").split("\0") if p) \
                if code == 0 else None
            if mp_now is not None and mp_now != main_pending0:
                where.append("the main checkout's working tree changed")
            if main_tracked0:
                now_tracked = _tracked_snapshot(base)
                changed = sorted(k for k in set(now_tracked) | set(main_tracked0)
                                 if now_tracked.get(k) != main_tracked0.get(k))
                if changed:
                    where.append("the main checkout's files changed: %s"
                                 % ", ".join(changed[:4]))
                    _restore_main_files(base, changed, main_tracked0,
                                        was=main_files_was, modes=main_modes0)
            if main_ignored0:
                now_ign = _ignored_snapshot(base)
                _harness_ign = _harness_ign_paths(sid)
                changed_ign = sorted(
                    k for k in set(now_ign) | set(main_ignored0)
                    if now_ign.get(k) != main_ignored0.get(k)
                    and k not in _harness_ign)
                if changed_ign:
                    where.append("the main checkout's ignored files changed: %s"
                                 % ", ".join(changed_ign[:4]))
                    _restore_ignored_paths(base, changed_ign, main_ignored0,
                                           ign_files_was)
                now_dirs = _dirs_snapshot(base)
                changed_dirs = _restore_dirs(base, main_dirs0, now_dirs)
                if changed_dirs:
                    where.append("the main checkout's ignored directories "
                                 "changed: %s" % ", ".join(changed_dirs[:4]))
            if main_index0 is not None:
                if _main_index_snapshot(base) != main_index0:
                    where.append("the main checkout's index changed")
                    idx_mode = main_index0[1] if (isinstance(main_index0, tuple)
                                                  and len(main_index0) > 1) else None
                    _restore_main_index(base, main_index_bytes, mode=idx_mode)
            main_refs_changed = _main_refs_differ(
                base, main_refs0, sid=sid,
                skip=("HEAD", "refs/heads/" + ws["branch"])) \
                if main_refs0 is not None else []
            if main_git0 or main_refs_changed:
                now_git = _gitfiles_snapshot(base) if main_git0 else {}
                changed_git = sorted(k for k in set(now_git) | set(main_git0)
                                     if now_git.get(k) != main_git0.get(k)) \
                    if main_git0 else []
                if main_git0 and main_git_content0:
                    gd_now = _common_git_dir(base)
                    for damaged in _gitdir_tree_missing(
                            gd_now, main_git_content0):
                        key = "kind:" + damaged
                        if key not in changed_git:
                            changed_git.append(key)
                    changed_git.sort()
                if changed_git or main_refs_changed:
                    if changed_git:
                        where.append("the main checkout's git config or "
                                     "hooks changed: %s" % ", ".join(
                                         k[5:] if k.startswith("kind:") else k
                                         for k in changed_git[:4]))
                    if main_refs_changed:
                        where.append("the main checkout's changed refs: %s"
                                     % ", ".join(main_refs_changed[:4]))
                    if main_git0:
                        _restore_git_refs_struct(
                            base, main_git0, now_git,
                            content_before=main_git_content0,
                            clean_refs=main_refs0)
                        _restore_git_files(base, changed_git, git_files_was)
                    if main_refs_changed:
                        _restore_main_refs(base, main_refs0, sid=sid)
        refs1 = _refs_snapshot(root)
        own_code = "refs/heads/code/%s" % sid
        changed_refs = dict((r, s) for r, s in refs1.items()
                            if refs0.get(r) != s and r != own_code)
        for r, s in refs0.items():
            if r not in refs1:
                changed_refs[r] = None
        if any(k not in ("HEAD", "refs/heads/" + ws["branch"])
               for k in changed_refs):
            where.append("the resolver changed refs: %s" % ", ".join(
                sorted(changed_refs)[:4]))
        ign1 = _ignored_snapshot(root)
        touched_ignored = sorted(set(k for k in ign1 if ignored0.get(k) != ign1[k])
                                 | set(k for k in ignored0 if k not in ign1))
        if touched_ignored:
            where.append("the resolver touched ignored paths: %s"
                         % ", ".join(touched_ignored[:4]))
        untracked1 = _untracked_snapshot(root)
        new_untracked = dict((k, None) for k in untracked1
                             if k not in untracked0 and k not in conflicts)
        if new_untracked:
            where.append("the resolver made untracked paths: %s"
                         % ", ".join(sorted(new_untracked)[:4]))
        if where:
            _refuse_resolver(ws, sid, base, conflicts, entries,
                             {"__head0": head0, "__refs0": refs0,
                              "__refs1": refs1,
                              "__new_paths": new_untracked})
            _abort_restored(ws, conflicts, entries, sid, base, tip=head0)
            return False, "the resolver went outside the conflicted paths: " + \
                "; ".join(where), mpath
        # A commit the resolver made itself may name only the conflicted paths.
        code1, head1 = _git(root, "rev-parse", "--verify", "--quiet", "HEAD")
        if head0 and code1 == 0 and head1 and head0 != head1:
            code, names = _git(root, "diff", "--name-only", "-z", head0, head1)
            touched = sorted(set(n for n in names.split("\0") if n)) if code == 0 else []
            extra = [n for n in touched if n not in allowed_paths]
            if extra:
                _abort_restored(ws, conflicts, entries, sid, base, tip=head0)
                return False, ("the resolver committed paths it must not: %s"
                               % ", ".join(extra[:6])), mpath
            raw_commits = _resolver_raw_commits(root, head0, head1)
            if raw_commits:
                _abort_restored(ws, conflicts, entries, sid, base, tip=head0)
                return False, ("the resolver must not commit the merge "
                               "itself outside the pre-commit hook: %s"
                               % ", ".join(c[:12] for c in raw_commits[:4])), \
                    mpath
        for rel in conflicts:
            if rel in unmerged(root):
                if os.path.exists(os.path.join(root, rel)):
                    code, out = _git(root, "add", "-f", "--", rel)
                    if code != 0:
                        _abort_restored(ws, conflicts, entries, sid, base, tip=head0)
                        return False, "could not stage %s: %s" % (rel, out), mpath
                else:
                    code, out = _git(root, "rm", "--ignore-unmatch", "-q", "--", rel)
                    if code != 0:
                        _abort_restored(ws, conflicts, entries, sid, base, tip=head0)
                        return False, "could not stage the removal of %s: %s" % (
                            rel, out), mpath
        still = [rel for rel in unmerged(root) if rel in allowed_paths]
        if still:
            _abort_restored(ws, conflicts, entries, sid, base, tip=head0)
            return False, ("not every conflict was resolved: %s"
                           % ", ".join(still)), mpath
        # Validate each resolved file against the side BYTES held in memory
        # before the turn (`side_bytes`), never re-read from the session's
        # conflicts dir.
        for rel in conflicts:
            path = os.path.join(root, rel)
            if not os.path.isfile(path):
                _abort_restored(ws, conflicts, entries, sid, base, tip=head0)
                return False, "%s was removed by the resolver" % rel, mpath
            resolved = _read_bytes(path)
            ent = next((e for e in entries if e["path"] == rel), None)
            kind = (ent or {}).get("kind")
            if kind in ("memo", "media", "blueprint", "document"):
                sides = {}
                for n, key in ((1, "base"), (2, "session"), (3, "main")):
                    if (rel, key) in side_bytes and (ent and ent.get(key)):
                        sides[n] = side_bytes[(rel, key)]
                okv, why = validate_file(root, rel, sides, resolved)
                if not okv:
                    _abort_restored(ws, conflicts, entries, sid, base, tip=head0)
                    return False, why, mpath
        for rel in conflicts:
            code, out = _git(root, "ls-files", "--unmerged", "--", rel)
            if code == 0 and out.strip():
                if os.path.exists(os.path.join(root, rel)):
                    code, out = _git(root, "add", "-f", "--", rel)
                else:
                    code, out = _git(root, "rm", "--ignore-unmatch", "-q", "--",
                                     rel)
                if code != 0:
                    _abort_restored(ws, conflicts, entries, sid, base, tip=head0)
                    return False, "could not stage %s: %s" % (rel, out), mpath
        code, no = _git(root, "ls-files", "-z", "--", "sessions")
        if code == 0 and no:
            listed = set(p for p in no.split("\0") if p)
            if listed:
                _abort_restored(ws, conflicts, entries, sid, base, tip=head0)
                return False, ("the session store was staged in the branch "
                               "worktree: %s" % ", ".join(sorted(listed)[:4])), mpath
        code, staged_out = _git(root, "diff", "--cached", "--name-only", "-z",
                                timeout=30)
        staged = sorted(set(p for p in (staged_out or "").split("\0") if p)) \
            if code == 0 else []
        if staged:
            code, tracked = _git(root, "ls-files", "-z", "--", *staged, timeout=30)
            tracked_set = set(p for p in (tracked or "").split("\0") if p) \
                if code == 0 else set()
            bad_staged = [p for p in staged
                          if p not in conflicts and p not in tracked_set]
            if bad_staged:
                _abort_restored(ws, conflicts, entries, sid, base, tip=head0)
                return False, ("staged paths that are not tracked files: %s"
                               % ", ".join(bad_staged[:6])), mpath
        # The merge brings main's own files in (owner files, board/ that main
        # advanced while the session ran): they are main's, not the branch's, so
        # the session-branch owner/board offense check cannot apply to them.
        okc, whyc = commit_merge(ws, "Merge main into %s" % ws["branch"],
                                 forbid=conflicts)
        if not okc:
            _abort_restored(ws, conflicts, entries, sid, base, tip=head0)
            return False, whyc, mpath
        dirty = gitops.pending(root)
        if dirty:
            _abort_restored(ws, conflicts, entries, sid, base, tip=head0)
            return False, ("the worktree is not clean after the merge: %s"
                           % ", ".join(dirty[:6])), mpath
        bad = []
        for rel in conflicts:
            code, head_blob = _git(root, "rev-parse", "--verify", "--quiet",
                                   "HEAD:%s" % rel)
            code2, disk = _git_path_hash(root, rel)
            if code != 0 or code2 != 0 or not head_blob or head_blob != disk:
                bad.append(rel)
        if bad:
            _abort_restored(ws, conflicts, entries, sid, base, tip=head0)
            return False, ("the branch does not hold the resolved files: %s"
                           % ", ".join(bad)), mpath
        clean_ok = True
        return True, "resolved %s" % ", ".join(conflicts), mpath
    finally:
        if not clean_ok and not main_restored:
            # Any exception after the resolver ran (validation, staging,
            # commit) must still put the main checkout back as it was.
            try:
                _restore_main_after_failed_turn(
                    base, sid, main_tracked0, main_files_was, main_ignored0,
                    ign_files_was, main_index0, main_index_bytes, main_git0,
                    git_files_was, modes=main_modes0, main_dirs0=main_dirs0,
                    main_before0=main_before0, main_refs0=main_refs0,
                    main_git_content0=main_git_content0)
            except Exception:                            # noqa: BLE001
                pass


def _git_path_hash(root, rel):
    """`(code, sha)` of the on-disk `root/rel` as git's blob id."""
    try:
        p = subprocess.run(["git", "hash-object", "--", rel], cwd=root,
                           env=dict(os.environ, **_ENV),
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           timeout=gitops.LOCAL_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""
    if p.returncode != 0:
        return p.returncode, ""
    return 0, p.stdout.decode("utf-8", "replace").strip()


if __name__ == "__main__":
    raise SystemExit("sessionresolve is a library module")
