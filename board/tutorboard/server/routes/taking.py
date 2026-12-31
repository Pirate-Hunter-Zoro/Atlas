"""Taking a document off the board, and reading one ON the board.

A download puts a built document on the iPad (Files, mail); `/view/<kind>`
reads one on the board as PNG pages, because iOS shows a PDF in a frame as
one unscrollable page (`course/paper.py`).

The constraint: the client never names a path. It names a kind (the
written-up homework) or an id, resolved through what discovery found:
`hw.json` for built documents, `library.readable` for the rest. A session
reads a document in the subject the board names (`?subject=`) or its stored
`doc` names, when that is not its own (`routes.doc_repo`).

WHERE EACH IS SERVED (`handler.UNPREFIXED` is the table that serves them):

    session   under `/s/<id>/` only: GET /download/homework
              /download/homework-formal  /view/homework
              /view/homework-formal  /view/doc/<id>
    both      GET /paper/<digest>-<n>.png: one page cache for every session
              and subject (`paths.PAGES`), so it is answered here under
              `/s/<id>/` and by the handler's `paper` class unprefixed
"""

import os

from . import NOT_MINE, doc_repo
from ...course import paper
from ...course import library
from ...lesson import notes


def _inked(repo, got, ident):
    """A page manifest with the document's ink beside it, `doc/<ident>/p<n>`:
    the board payload carries card ink only, so a document brings its own."""
    if isinstance(got, dict) and got.get("ok"):
        got["ink"], got["ink_sent"] = notes.doc_ink(repo, ident)
    return got


def _ink_home(repo, ident):
    """The Repo whose document ink is read with `ident`: `repo` itself when
    it is a session's branch worktree or main's subject; for a page opened
    from outside its open session (the library, the start screen) the branch
    worktree of the open session that holds the subject, when it does (the
    session's ink is kept in its branch's subject `.ink/` until End)."""
    try:
        from ... import sessionbranch                   # local: a cycle
        from ...course import library as _lib           # local: a cycle
        from ...course import repo as _crepo            # local: a cycle
        from ... import subjects as _subjects           # local: a cycle
        from ... import sessions as _sess               # local: a cycle
        base = getattr(repo, "atlas", None) or None
        if base and not sessionbranch.base_for_path(repo.root):
            found = None
            for one in _subjects.all(base):
                if _paths_same(one["root"], repo.root):
                    found = one
                    break
            if found:
                for rec in _sess.all(base):
                    if rec.get("ended") or rec.get("subject") != found["id"]:
                        continue
                    ws = sessionbranch.workspace(rec["id"], base)
                    if not ws:
                        continue
                    rel = os.path.relpath(found["root"], base)
                    sub = os.path.join(ws["root"], rel)
                    if not os.path.isdir(sub):
                        continue
                    cand = _crepo.Repo(sub, repo.session, create=False)
                    target, _name = _lib.readable(cand, ident)
                    if target:
                        from ..registry import _unify_ink
                        _unify_ink(cand)
                        return cand
    except (OSError, ValueError, ImportError):
        pass
    return repo


def _paths_same(a, b):
    return bool(a and b) and os.path.realpath(a) == os.path.realpath(b)


def _sessions(base):
    from ... import sessions as _sessions_mod           # local: a cycle
    return _sessions_mod.all(base)


def _repo(root, like):
    from ...course import repo as _crepo                # local: a cycle
    return _crepo.Repo(root, like.session, create=False)

def get(h, repo, path):
    if path in ("/download/homework", "/download/homework-formal"):
        kind = path.rsplit("/", 1)[1]
        target, filename = paper.resolve(repo, kind)
        if not target:
            return h.send_bytes(_nothing_yet(kind), "text/plain", status=404)
        return h.send_file(target, download=filename)

    if path in ("/view/homework", "/view/homework-formal"):
        # Rendering behind a GET: idempotent, and cached on the PDF's mtime.
        kind = path.rsplit("/", 1)[1]
        return h.send_json(_inked(repo, paper.pages(repo, kind), kind))

    if path.startswith("/view/doc/"):
        # A document the course points at, an upload or a material: same
        # rasteriser and cache; `library.readable` is the check.
        ident = path[len("/view/doc/"):]
        home = doc_repo(h, repo, ident)
        if home is None:
            return h.send_json({"ok": False, "why": "none", "detail":
                                "That subject does not offer a document by "
                                "that name."})
        return h.send_json(_inked(_ink_home(home, ident),
                                  library.drawer_pages(home, ident), ident))

    if path.startswith("/paper/"):
        name = os.path.basename(path[len("/paper/"):])
        # Content-addressed by the digest (which carries the mtime): cached
        # hard.
        target = paper.page_file(name)
        if not target:
            return h.send_bytes(b"not found", "text/plain", status=404)
        return h.send_file(target, cache=True)

    return NOT_MINE


def _nothing_yet(kind):
    if kind == "homework-formal":
        return (b"There is no turn-in PDF yet. Compiling the write-up builds "
                b"both copies (the menu: export the written-up homework).")
    return (b"There is no compiled homework PDF yet. Build it first "
            b"(the menu: export the written-up homework).")
