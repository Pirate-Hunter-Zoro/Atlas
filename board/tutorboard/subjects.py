"""Subjects: every directory directly under `courses/`, `projects/` or `media/`.

The kind is the parent directory. `create(ident, medium=None)` makes the
directory, tutorboard.json and a TUTOR.md skeleton in one gitops commit;
`delete` moves one to the trash. A media subject declares its medium in
tutorboard.json (one of MEDIA_MEDIUMS) and names it on its record.

The constraint: no registry and no marker file, so `mkdir projects/X` is a
project; a file that must be edited when a directory is made is the registry
this system refuses.
"""

import json
import os
import re
import shutil

from . import paths, platforms


# Parent directory -> kind, in the order subjects are listed.
DIRS = (
    ("courses", "course"),
    ("projects", "project"),
    ("media", "media"),
)
KINDS = ("course", "project", "media")

# A media subject's medium, exactly these and nothing else (`tutorboard.json`
# `medium`). An adaptation is its own subject in its own medium.
MEDIA_MEDIUMS = ("manga", "anime", "book", "film", "show", "game", "other")

# Where `create` makes a subject.
CREATE = DIRS


def clean_medium(medium):
    """A valid media medium from a request, or None. Strict: one of
    MEDIA_MEDIUMS exactly, with surrounding whitespace allowed. Never raises."""
    if not isinstance(medium, str):
        return None
    said = medium.strip()
    return said if said in MEDIA_MEDIUMS else None


def medium_of(where):
    """The validated medium of the subject directory `where`, or "" when it is
    not a de facto media subject with a valid medium. Never raises."""
    from .course import config                               # local: a cycle
    try:
        said = config.read_config(where)
    except Exception:                                        # noqa: BLE001
        return ""
    return said.get("medium") or ""


def kind_at(where):
    """`course`, `project` or `media` for a subject directory, reading its own
    parent family rather than the process's Atlas root; else ""."""
    real = os.path.realpath(where).rstrip(os.sep)
    base = os.path.dirname(os.path.dirname(real))
    return kind_of(real, base)


# The catch-all, "Random lessons": where a free lesson, a canvas or a PDF goes
# when it belongs to no other subject. Every picker offers it first. Never
# named for the board's uploads drawer, which `board.js` calls Scratch.
SCRATCH = "courses/Random"

# A subject whose directory was renamed after sessions were stored against the
# old id. A session keeps the id it was bound to, so every lookup maps it
# forward here. Compatibility shim for pre-rename sessions only: a renaming
# moves its entry, and a new subject needs none.
LEGACY = {
    "courses/Galois-Theory": "courses/Math-Explorations",
}

# TUTOR.md's sections, in order. `board memo <section>` writes one of them.
TUTOR_SECTIONS = ("Where things are", "Now", "Open decisions", "Done recently")


class Refused(ValueError):
    """A subject that cannot be made as asked; the message says why."""


def root():
    """The Atlas root, the parent of `board/`; `TUTORBOARD_COURSES` overrides
    it for tests when it is a safe absolute path (no control characters, no
    `..` traversal). Anything else falls back to this checkout's root."""
    said = os.environ.get("TUTORBOARD_COURSES")
    if said:
        safe = platforms.safe_abs_path(platforms.expanduser(said))
        if safe:
            return os.path.realpath(safe)
    return os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.realpath(__file__))))


def _base(base):
    return os.path.realpath(platforms.expanduser(base)) if base else root()


def tree_base(base):
    """The tree a write for a subject lookup at `base` lands in: `base`
    itself (a session's branch worktree included), never folded to main."""
    return os.path.realpath(platforms.expanduser(base)) if base else root()


def _name(where, slug):
    """`name` from tutorboard.json, else the slug with dashes as spaces."""
    from .course import config                               # local: a cycle
    try:
        said = config.read_config(where).get("name")
    except Exception:                                        # noqa: BLE001
        said = None
    return str(said) if said else slug.replace("-", " ")


def _residue(parent, slug, where):
    """Is this directory only what a rename left behind? A `LEGACY` id whose
    tracked files moved away, keeping ignored files (`textbook/`, readings,
    built PDFs), has no `tutorboard.json`. It is not a subject, or every
    rename would leave a ghost course beside the real one."""
    return ("%s/%s" % (parent, slug) in LEGACY
            and not os.path.isfile(os.path.join(where, "tutorboard.json")))


def walk(base=None):
    """`(parent, kind, slug, root)` for every subject. Reads no file except a
    `LEGACY` id's marker, to tell a husk from a real directory."""
    base = _base(base)
    tree = tree_base(base)
    out = []
    for parent, kind in DIRS:
        here = os.path.join(tree, parent)
        try:
            names = sorted(os.listdir(here))
        except OSError:
            continue
        for slug in names:
            if slug.startswith("."):
                continue
            where = os.path.join(here, slug)
            if os.path.isdir(where) and not _residue(parent, slug, where):
                out.append((parent, kind, slug, os.path.join(base, parent, slug)))
    return out


def _walk_tree(base):
    """`walk` over `base` itself (a session's branch worktree included)."""
    tree = tree_base(base)
    out = []
    for parent, kind in DIRS:
        here = os.path.join(tree, parent)
        try:
            names = sorted(os.listdir(here))
        except OSError:
            continue
        for slug in names:
            if slug.startswith("."):
                continue
            where = os.path.join(here, slug)
            if os.path.isdir(where) and not _residue(parent, slug, where):
                out.append((parent, kind, slug, where))
    return out


def _in_session_tree(base):
    """Is `base` a session's branch worktree?"""
    try:
        from . import sessionbranch                      # local: a cycle
        return bool(sessionbranch.base_for_path(base))
    except (ImportError, OSError, ValueError):
        return False


def all(base=None):                                          # noqa: A001
    """Every subject, as `{id, kind, slug, name, root}`.

    `id` is `<parent>/<slug>`, `kind` is `course`, `project` or `media`, `slug`
    is the directory name, `root` its path. A media subject also carries its
    validated `medium` (and `medium_problem` when a hand edit left it invalid
    or missing). Ordered by `DIRS`, then by name.
    """
    return [_record(*one) for one in walk(base)]


def _record(parent, kind, slug, where):
    rec = {"id": "%s/%s" % (parent, slug), "kind": kind, "slug": slug,
           "name": _name(where, slug), "root": where}
    if kind == "media":
        from .course import config                           # local: a cycle
        cfg = config.read_config(where)
        rec["medium"] = cfg.get("medium") or ""
        if not rec["medium"]:
            rec["medium_problem"] = (
                "; ".join(cfg.get("medium_problems") or [])
                or "tutorboard.json names no medium; expected one of %s"
                % ", ".join(MEDIA_MEDIUMS))
    return rec


def _exists(ident, base):
    """Is `ident`, a `<parent>/<slug>` id, a directory in this tree?"""
    for parent, _, slug, _ in walk(base):
        if "%s/%s" % (parent, slug) == ident:
            return True
    return False


def canonical(ident, base=None):
    """`ident` with a pre-rename subject id mapped to its current id; every
    other id is returned unchanged. The map applies once the old id is no
    longer a subject: its directory is gone, or only ignored residue
    (`_residue`). A tree that still has a real old subject (a fixture) keeps
    using it. See `LEGACY`."""
    said = str(ident or "").strip().rstrip("/")
    new = LEGACY.get(said)
    if not new or _exists(said, base):
        return said
    return new


def canonical_path(path, base=None):
    """`path`, relative to the Atlas root, with a pre-rename subject prefix
    mapped forward; every other path is returned unchanged. Safe to call on
    session.json's `writeup` before that path is resolved. As with
    `canonical`, the map applies once the old id is not a subject, residue
    included."""
    said = str(path or "")
    for old, new in LEGACY.items():
        if said == old or said.startswith(old + "/"):
            if _exists(old, base):
                return said
            return new + said[len(old):]
    return said


def find(ident, base=None):
    """One subject by qualified id, slug or root, else None. Matched only
    against `walk()`; `<parent>/<slug>` under any other parent finds nothing.
    A pre-rename id (`canonical`) finds its renamed subject. A path named
    inside a session's branch worktree finds its subject there (the same
    subject, in the tree the session writes in)."""
    if not ident:
        return None
    raw = str(ident).strip().rstrip("/")
    from . import sessionbranch                          # local: a cycle
    ident = canonical(raw, base)

    def _in_tree(tree, ident_, raw_):
        """A subject of `tree`'s own subjects (a session worktree included)
        by id, slug or path, or None."""
        if not tree or not os.path.isdir(tree):
            return None
        for parent, kind in DIRS:
            here = os.path.join(tree, parent)
            try:
                names = sorted(os.listdir(here))
            except OSError:
                continue
            for slug in names:
                if slug.startswith("."):
                    continue
                where = os.path.join(here, slug)
                if not os.path.isdir(where) or _residue(parent, slug, where):
                    continue
                if "%s/%s" % (parent, slug) == ident_ or slug == ident_ \
                        or paths.same_dir(where, raw_):
                    return _record(parent, kind, slug, where)
        return None

    # The session's branch worktree holds the same subjects as its main
    # checkout (a subject made there is not on main yet): try it first for an
    # id as well as a path, so a subject the session made resolves there.
    if base:
        try:
            inner = sessionbranch.base_for_path(os.path.realpath(str(base)))
        except (OSError, ValueError):
            inner = None
        if inner:
            hit = _in_tree(inner, ident, raw)
            if hit:
                return hit

    # A path inside a session's branch worktree names its subject in that
    # worktree; the worktree's own subjects come first, then the main
    # checkout's. Any other base asks the main checkout's discovery.
    if "/" in raw or os.sep in raw:
        full_ = platforms.expanduser(raw)
        if not os.path.isabs(full_):
            full_ = os.path.join(tree_base(base), full_)
        inner = sessionbranch.base_for_path(full_)
        if inner:
            hit = _in_tree(inner, ident, raw)
            if hit:
                return hit
            if base and paths.same_dir(tree_base(base), inner):
                return None
            return _in_tree(sessionbranch._main_of(inner),
                            canonical(raw, sessionbranch._main_of(inner)), raw)
    every = walk(base)
    for one in every:
        if "%s/%s" % (one[0], one[2]) == ident.lstrip("/"):
            return _record(*one)
    for one in every:
        if one[2] == ident or paths.same_dir(one[3], raw):
            return _record(*one)
    # An absolute path to a subject directory matched above (`paths.same_dir`);
    # an id that is not exact finds nothing, and a relative id like
    # `courses/../projects/X` or `vendor/POLL-KIT` never names a subject. The
    # one other path that names a subject is its root in a session's branch
    # worktree (a session's own tree).
    if not os.path.isabs(raw):
        return None
    real = os.path.realpath(platforms.expanduser(raw))
    from . import sessionbranch                          # local: a cycle
    inner = sessionbranch.base_for_path(real)
    if inner:
        parts = real.split(os.sep)
        if len(parts) >= 3 and parts[-3] in [p for p, _k in DIRS] \
                and not _residue(parts[-3], parts[-2], real):
            for parent, kind in DIRS:
                if parts[-3] == parent:
                    return _record(parent, kind, parts[-2], real)
    return None


def scratch(base=None):
    """`SCRATCH` when this tree has it, else None."""
    parent, slug = SCRATCH.split("/")
    for one in walk(base):
        if one[0] == parent and one[2] == slug:
            return SCRATCH
    return None


def roots(base=None):
    """Every subject's directory, in `walk` order."""
    return [one[3] for one in walk(base)]


def identify(path, base=None):
    """`<parent>/<slug>` for a directory directly under `courses/`, `projects/`
    or `media/`, whether or not it still exists; else its bare name. A
    session's branch worktree holds its own copy of the tree: a path there is
    named by its own parent family."""
    real = os.path.realpath(path).rstrip(os.sep)
    parent = os.path.dirname(real)
    name = os.path.basename(real)
    fam = os.path.basename(parent)
    if fam in dict(DIRS) and paths.same_dir(os.path.dirname(parent),
                                            _base(base)):
        return "%s/%s" % (fam, name)
    try:
        from . import sessionbranch                      # local: a cycle
        if sessionbranch.base_for_path(real) and fam in dict(DIRS):
            return "%s/%s" % (fam, name)
    except (ImportError, OSError, ValueError):
        pass
    return name


def prefix(path, base=None):
    """What leads a commit message made from `path`: the subject's slug (the
    directory's name) for a subject, else the bare name `identify` gives."""
    return identify(path, base).split("/")[-1]


def kind_of(path, base=None):
    """`course`, `project` or `media` for a path inside a subject, else ""."""
    base = _base(base)
    real = os.path.realpath(path)
    # A subject in a session's branch worktree is the same kind as on main.
    try:
        from . import sessionbranch                      # local: a cycle
        inner = sessionbranch.base_for_path(real)
    except (ImportError, OSError, ValueError):
        inner = None
    if inner:
        # (a session branch worktree: the family is the directory above the slug)
        parts = real.split(os.sep)
        if len(parts) >= 3:
            p2 = parts[-2]
            p3 = parts[-3]
            p4 = parts[-4] if len(parts) >= 4 else ''
            if p4 == 'courses':
                return 'course'
            if p4 == 'projects':
                return 'project'
            if p4 == 'media':
                return 'media'
            if p3 == 'courses':
                return 'course'
            if p3 == 'projects':
                return 'project'
            if p3 == 'media':
                return 'media'
            if p2 == 'courses':
                return 'course'
            if p2 == 'projects':
                return 'project'
            if p2 == 'media':
                return 'media'
    try:
        rel = os.path.relpath(real, base)
    except ValueError:
        return ""
    parts = rel.replace(os.sep, "/").split("/")
    if len(parts) < 2 or parts[0] == ".." or not parts[1] \
            or parts[1].startswith("."):
        return ""
    return dict(DIRS).get(parts[0], "")


def slugify(name):
    """A directory name from a subject's name: letters and digits, with one
    dash for every run of anything else. Case is kept (`Math-Explorations`)."""
    return re.sub(r"[^A-Za-z0-9]+", "-", str(name or "")).strip("-")


def _tutor_md(name):
    out = ["# %s" % name, ""]
    for section in TUTOR_SECTIONS:
        out += ["## %s" % section, ""]
    return "\n".join(out)


def create(ident, base=None, medium=None):
    """Make the subject `ident` (`courses/<name>`, `projects/<name>` or
    `media/<name>`) and commit it. `(record, ok, said)`, `record` as `all()`
    gives it.

    Refused: an absolute path, `.` or `..`, anything but exactly
    `<courses|projects|media>/<name>`, a taken slug, or a media subject whose
    `medium` is missing or not one of MEDIA_MEDIUMS. tutorboard.json holds
    {name}, and for a media subject also {"medium": medium}. A failed commit
    removes the directory, so asking twice is safe.
    """
    from . import gitops                                     # local: light here
    base = tree_base(base)
    raw = str(ident or "").strip()
    if not raw:
        raise Refused("name the subject: courses/<name>, projects/<name> or "
                      "media/<name>")
    if os.path.isabs(raw) or raw.startswith("~"):
        raise Refused("%s: a subject is courses/<name>, projects/<name> or "
                      "media/<name>, never an absolute path" % raw)
    parts = raw.replace("\\", "/").rstrip("/").split("/")
    if any(p in ("..", ".") for p in parts):
        raise Refused("%s: no `..` or `.` in a subject's name" % raw)
    if len(parts) != 2 or not parts[1].strip():
        raise Refused("%s: a subject is courses/<name>, projects/<name> or "
                      "media/<name>" % raw)
    kinds = dict(CREATE)
    if parts[0] not in kinds:
        raise Refused("%s: subjects are made only under courses/, projects/ "
                      "or media/" % raw)
    kind = kinds[parts[0]]
    if kind == "media":
        clean = clean_medium(medium)
        if not clean:
            raise Refused("a media subject needs a medium from: %s"
                          % ", ".join(MEDIA_MEDIUMS))
        medium = clean
    elif medium is not None:
        raise Refused("a medium belongs to a media subject, not a %s" % kind)
    name = parts[1].strip()
    slug = slugify(name)
    if not slug:
        raise Refused("%s: the name has no letter or digit to name a "
                      "directory by" % raw)
    for one in _walk_tree(base):
        if one[2].lower() == slug.lower():
            raise Refused("%s/%s already exists: a slug names one subject"
                          % (one[0], one[2]))

    rel = "%s/%s" % (parts[0], slug)
    where = os.path.join(base, parts[0], slug)
    if os.path.lexists(where):
        raise Refused("%s already exists" % rel)
    os.makedirs(os.path.join(base, parts[0]), exist_ok=True)
    os.mkdir(where)
    made = []

    def put(fname, text):
        with open(os.path.join(where, fname), "w", encoding="utf-8") as fh:
            fh.write(text)
        made.append("%s/%s" % (rel, fname))

    try:
        card = {"name": name}
        if kind == "media":
            card["medium"] = medium
        put("tutorboard.json", json.dumps(card, indent=2) + "\n")
        put("TUTOR.md", _tutor_md(name))
    except OSError:
        shutil.rmtree(where, ignore_errors=True)
        raise
    in_branch = _in_session_tree(base)
    if in_branch:
        from . import sessionbranch                  # local: a cycle
        ok, said = gitops.commit(base, made, "%s: a new %s" % (rel, kind),
                                 exempt=gitops._WRITER)
    else:
        ok, said = gitops.commit(base, made, "%s: a new %s" % (rel, kind))
    if not ok:
        # Nothing was committed (the commit refused or failed): undo the
        # directory. A commit that landed is never rolled back here (an
        # ok False with a commit in the branch is never from `commit`).
        if "nothing to commit" not in said:
            gitops._git(base, "reset", "-q", "--", *made)
            shutil.rmtree(where, ignore_errors=True)
            return None, False, said
    else:
        if not in_branch:
            # On main: a board push, never past an unpushed commit of the
            # owner's and no session branch is ever pushed.
            _pushed, pushed = gitops.push(base, board=True)
            said = "%s\n%s" % (said, pushed)
        else:
            said = "%s\nnot pushed: session branches are host-local and " \
                "merge at End" % said
    return _record(parts[0], kind, slug, where), True, said


# ---------------------------------------------------------------------------
# delete, from the iPad
# ---------------------------------------------------------------------------
class Busy(Refused):
    """A delete refused for what the subject is or holds now (409, not 400)."""


def _plural(items, one, many):
    """`one` or `many`, with the items named and joined in English."""
    names = list(items)
    said = names[0] if len(names) == 1 else "%s and %s" % (
        ", ".join(names[:-1]), names[-1])
    return (one if len(names) == 1 else many) % said


def delete_check(found, base=None):
    """Whether the subject `found` (an `all()` record) may be deleted now:
    `{why, blocker, sessions}`, read-only.

    `why` names the first thing in the way: "open-session" or "coding", else
    "". `blocker` is one sentence naming every one of them, else "".
    `sessions` the open sessions bound to it.
    """
    from . import sessions                                   # local: a cycle
    base = _base(base)
    ident = found["id"]
    kinds, parts = [], []
    open_ids, coding_ids = [], []
    for rec in sessions.all(base):
        code = rec.get("code")
        held = isinstance(code, dict) and code.get("subject") == ident
        if rec.get("subject") == ident and not rec.get("ended"):
            open_ids.append(rec["id"])
        elif code and (held or rec.get("subject") == ident):
            coding_ids.append(rec["id"])
    if open_ids:
        kinds.append("open-session")
        parts.append(_plural(open_ids, "session %s is open on it; end it first",
                             "sessions %s are open on it; end them first"))
    if coding_ids:
        kinds.append("coding")
        parts.append(_plural(coding_ids, "session %s holds a coding session on "
                             "it; end that first (board code --end)",
                             "sessions %s hold coding sessions on it; end "
                             "those first (board code --end)"))
    return {"why": kinds[0] if kinds else "",
            "blocker": "%s: %s" % (ident, "; ".join(parts)) if parts else "",
            "sessions": open_ids}


def delete_blocker(found, base=None):
    """Why the subject `found` may not be deleted now, every reason in one
    sentence, or "" (`delete_check`)."""
    return delete_check(found, base)["blocker"]


def deletable(ident, base=None):
    """The subject `ident`, matched exactly as `<parent>/<slug>` against
    `walk()`, else None. Delete names a subject by nothing looser."""
    raw = str(ident or "").strip()
    found = None
    for one in walk(_base(base)):
        if "%s/%s" % (one[0], one[2]) == raw:
            found = _record(*one)
    return found


def delete(ident, typed, base=None, now=None):
    """Delete the subject `ident` from the iPad: `typed` must equal its slug,
    and `delete_blocker` must allow it. The directory moves to the trash and
    its tracked files leave in one commit; a failed commit puts it back.
    `(trash path, said)`.
    """
    from . import gitops, sessions                           # local: a cycle
    base = tree_base(base)
    raw = str(ident or "").strip()
    found = _deletable_in(raw, base)
    if not found:
        raise Refused("no subject %r: name it as courses/<name>, "
                      "projects/<name> or media/<name>" % raw)
    if str(typed or "") != found["slug"]:
        raise Refused("type %s exactly to delete it" % found["slug"])
    why = delete_blocker(found, base)
    if why:
        raise Busy(why)
    rel = found["id"]
    code, out = gitops._git(base, "ls-files", "--", rel)
    tracked = code == 0 and bool(out.strip())
    dest = sessions.trash(rel.replace("/", "-"), now)
    shutil.move(found["root"], dest)
    if not tracked:
        return dest, "moved %s to the trash; nothing of it was tracked" % rel
    in_branch = _in_session_tree(base)
    if in_branch:
        from . import sessionbranch                  # local: a cycle
        ok, said = sessionbranch.save(
            base, [rel], "%s: deleted from the iPad" % rel)
    else:
        ok, said = gitops.commit(base, [rel], "%s: deleted from the iPad" % rel)
    if not ok:
        # A commit that could not be made: the subject is put back. (A push
        # after the commit is reported below, never rolled back.)
        gitops._git(base, "reset", "-q", "--", rel)
        shutil.move(dest, found["root"])
        raise Refused("not committed, so not deleted: %s" % said)
    if not in_branch:
        _pushed, pushed = gitops.push(base, board=True)
        said = "%s\n%s" % (said, pushed)
    else:
        said = "%s\nnot pushed: session branches are host-local and merge " \
            "at End" % said
    return dest, said


def _deletable_in(raw, base):
    """`deletable` over `base` itself (a session's branch worktree too)."""
    found = None
    for one in _walk_tree(base):
        if "%s/%s" % (one[0], one[2]) == str(raw or "").strip():
            found = _record(*one)
    return found


# A material: any file under `<subject>/materials/` (ignored, D1).
MATERIALS = "materials"


def materials(root):
    """`[{name, size, at}]` for every file under `<root>/materials/`, newest
    first; `name` is its path below `materials/`. Dot files and anything
    reached through a link that leaves the directory are not listed."""
    top = os.path.join(root, MATERIALS)
    real = os.path.realpath(top)
    out = []
    for here, dirs, files in os.walk(top):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for f in files:
            if f.startswith("."):
                continue
            p = os.path.join(here, f)
            if not os.path.realpath(p).startswith(real + os.sep):
                continue
            try:
                st = os.stat(p)
            except OSError:
                continue
            out.append({"name": os.path.relpath(p, top).replace(os.sep, "/"),
                        "size": st.st_size, "at": st.st_mtime})
    out.sort(key=lambda m: (-m["at"], m["name"]))
    return out


def delete_material(root, name, idents=(), now=None):
    """Move the material `name` (one of `materials(root)`'s names) and its
    ink to the trash. Its ink is every `.ink/` file keyed on its ink id
    (`sessions.ink_ident`) or on one of `idents`. Nothing is committed for an
    ignored file; one tracked anyway leaves in one commit. `(trash path,
    said)`, or `Refused` for a name that is not one."""
    from . import gitops, sessions                           # local: a cycle
    from .artifacts import ink_files                          # local: a cycle
    name = str(name or "")
    if name not in [m["name"] for m in materials(root)]:
        raise Refused("no material %r here" % name)
    rel = "%s/%s" % (MATERIALS, name)
    full = os.path.join(root, *rel.split("/"))
    dest = sessions.trash(os.path.basename(full), now)
    keys = set(idents or ()) | {sessions.ink_ident(rel)}
    ink = ink_files(os.path.join(root, sessions.INK), keys)
    top = gitops._git(root, "rev-parse", "--show-toplevel")
    top = os.path.realpath(top[1]) if top[0] == 0 and top[1] else ""
    tracked = False
    if top:
        code, out = gitops._git(top, "ls-files", "--", os.path.relpath(full, top))
        tracked = code == 0 and bool(out.strip())
    shutil.move(full, dest)
    if ink:
        keep = os.path.join(os.path.dirname(dest), ".ink")
        os.makedirs(keep, exist_ok=True)
        for p in ink:
            shutil.move(p, os.path.join(keep, os.path.basename(p)))
    said = "moved %s to the trash%s" % (rel, " with %d ink file%s" % (
        len(ink), "" if len(ink) == 1 else "s") if ink else "")
    if tracked:
        if _in_session_tree(top):
            from . import sessionbranch                  # local: a cycle
            ok, out = sessionbranch.save(
                top, [os.path.relpath(full, top)],
                "%s: delete %s" % (prefix(root, top), rel))
        else:
            ok, out = gitops.commit(top, [os.path.relpath(full, top)],
                                    "%s: delete %s" % (prefix(root, top), rel))
        said += "\n" + out
        if not ok:
            raise Refused(said)
    return dest, said
