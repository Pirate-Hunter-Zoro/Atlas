"""The library: every document this workspace has written, and its reader.

A surface, not a sitting: nothing here writes cards or session state, so
opening a document never interrupts somebody mid-proof.

    GET  /library.json              everything `course/library.py` found
    GET  /library/view/<id>         the pages of one, drawn by the renderer the
                                    board already has
    GET  /library/turnin/<id>       the pages of one's formal turn-in copy, the
                                    sibling `<stem>-formal.pdf`, when there is one
    GET  /library/download/<id>     that formal turn-in copy as an attachment
    POST /doc/delete                one artifact `{subject, id}`, after a
                                    second tap: to the trash with its ink, and
                                    its tracked files out in one commit
    GET  /materials.json            the files under the subject's materials/
    POST /material/delete           one material `{subject, name}`, after a
                                    second tap: to the trash with its ink

Subject routes are served under `/s/<id>/` for the session's own subject, or
unprefixed with `?subject=<id>` from the library page (`handler.UNPREFIXED`).

The constraint: an id, never a path. Ids are matched against discovery
(`library.find`).
"""

import json
import os
import re
from urllib.parse import unquote

from . import NOT_MINE
from . import writing
from .. import registry
from ..registry import base_of
from ... import artifacts, paths, subjects
from ...course import library


def get(h, repo, path):
    if path == "/library.json":
        return h.send_json(library.status(repo))

    if path == "/materials.json":
        found = subjects.find(repo.root, registry.base_of(repo))
        if not found:
            return h.send_json({"ok": False, "error": "this session is bound to "
                                "no subject, so it has no materials"}, status=404)
        # A library PDF carries its id `doc` for the drawer's reader.
        ids = library.ident_map(found["root"])
        listed = subjects.materials(found["root"])
        for m in listed:
            ident = ids.get(os.path.realpath(os.path.join(
                found["root"], subjects.MATERIALS, *m["name"].split("/"))))
            if ident and m["name"].lower().endswith(".pdf"):
                m["doc"] = ident
        return h.send_json({"ok": True, "subject": found["id"],
                            "materials": listed})

    if path.startswith("/library/view/"):
        # The lesson's own rasteriser, cache and page addresses.
        return h.send_json(library.pages(repo, path[len("/library/view/"):]))

    # A formal turn-in copy is an alternate of the same document: its pages are
    # drawn by the same renderer, and the file is served as an attachment. The
    # sibling is recomputed from the discovered document, never a path.
    if path.startswith("/library/turnin/"):
        return h.send_json(library.turnin_pages(repo, path[len("/library/turnin/"):]))

    if path.startswith("/library/download/"):
        target, name = library.turnin(repo.root,
                                      unquote(path[len("/library/download/"):]))
        if not target:
            return h.send_json({"ok": False, "error": "no such turn-in copy"},
                               status=404)
        return h.send_file(target, download=name)

    return NOT_MINE


def post(h, repo, path):
    if path == "/material/delete":
        try:
            payload = json.loads(h.read_body().decode("utf-8") or "{}")
        except Exception:
            return h.send_json({"ok": False, "error": "bad json"}, status=400)
        if not isinstance(payload, dict):
            payload = {}
        got, code = delete_material(repo, str(payload.get("subject") or "").strip(),
                                    str(payload.get("name") or ""))
        if got.get("ok"):
            h.hub.worker.dirty.set()
        return h.send_json(got, status=code)

    if path == "/doc/delete":
        try:
            payload = json.loads(h.read_body().decode("utf-8") or "{}")
        except Exception:
            return h.send_json({"ok": False, "error": "bad json"}, status=400)
        if not isinstance(payload, dict):
            payload = {}
        got, code = delete_doc(repo, str(payload.get("subject") or "").strip(),
                               str(payload.get("id") or "").strip().lower())
        if got.get("ok"):
            h.hub.worker.dirty.set()
        return h.send_json(got, status=code)

    return NOT_MINE


SUBJECT_ID = re.compile(
    r"\A(?:%s)/[A-Za-z0-9._-]+\Z"
    % "|".join(re.escape(parent) for parent, _kind in subjects.DIRS))


def delete_doc(repo, subject, ident):
    """`POST /doc/delete`: `(payload, status)`. An id and a subject id, never
    a path: the subject is this board's or matches `subjects.find`, the
    document matches the library.
    """
    served = (subjects.find(repo.root) or {}).get("id") or ""
    if not subject or subject == served:
        root, target = repo.root, subject or served
    elif SUBJECT_ID.match(subject):
        found = subjects.find(subject)
        if not found or found["id"] != subject:
            return {"ok": False, "error": "no such subject"}, 404
        root, target = found["root"], found["id"]
    else:
        return {"ok": False, "error": "no such subject"}, 404
    if not ident or not writing.ANN_DOC.match("doc/%s/p1" % ident):
        return {"ok": False, "error": "no such document"}, 404
    library.forget()
    doc = library.find(root, ident)
    if not doc or not doc.get("artifact"):
        return {"ok": False, "error": (
            "no such document" if not doc else
            "%s has no doc.json, so it is not the board's to delete"
            % doc["title"])}, 404
    from ... import sessions                        # local: a cycle through artifacts
    ink = [os.path.join(root, sessions.INK)]
    if paths.same_dir(root, repo.root):
        ink.append(repo.notes)
    got = artifacts.delete(root, os.path.join(root, *doc["artifact"].split("/")),
                           idents=library.mark_idents(root, doc), ink_dirs=ink)
    library.forget()
    if got.get("ok"):
        forget_doc(repo, target, doc["id"])
    got.pop("trash", None)
    return dict(got, id=doc["id"], title=doc["title"]), (200 if got["ok"] else 500)


def _subject_in_tree(tree, subject):
    """The subject record `subject` names in the tree `tree` (a session's
    branch worktree included), or None."""
    if not tree or not os.path.isdir(tree):
        return None
    parent, _, slug = str(subject or "").partition("/")
    if parent in dict(subjects.DIRS) and slug and "/" not in slug \
            and not slug.startswith(".") and slug not in (".", ".."):
        where = os.path.join(tree, parent, slug)
        if os.path.isdir(where) and not subjects._residue(parent, slug, where):
            return {"id": "%s/%s" % (parent, slug), "root": where,
                    "kind": dict(subjects.DIRS).get(parent) or "",
                    "slug": slug}
    return None


def delete_material(repo, subject, name):
    """`POST /material/delete`: `(payload, status)`. A subject id and a name
    `subjects.materials` listed. File and ink go to the trash; an ignored
    file makes no commit. For a session (stored Repo), the subject is the one
    in the session's own tree (its branch worktree while it is open), so a
    material the session filed is deleted there and a tracked delete commits
    on the session's branch, never on main.
    """
    tree = repo.root
    if getattr(repo, "stored", False) and getattr(repo, "atlas", None):
        sid = os.path.basename(os.path.abspath(repo.live))
        try:
            from ... import sessionbranch              # local: a cycle
            tree = sessionbranch.chain_root(sid, repo.atlas)
        except sessionbranch.Refused:
            # A session whose branch worktree cannot be made (no git repo)
            # deletes nothing, quietly with 404 when the subject is unknown:
            # never falling back to the main checkout for a session delete.
            return {"ok": False, "error": "no such subject"}, 404
        except (ImportError, OSError, ValueError):
            tree = repo.root
        tree = tree or repo.root
    main_base = registry.base_of(repo)
    served = _subject_in_tree(tree, getattr(repo, "subject", None))
    if not subject or (served and subject == served["id"]):
        found = served
    elif SUBJECT_ID.match(subject):
        # The subject in the session's own tree (its branch worktree's copy
        # is where the session filed its material), else main's.
        found = _subject_in_tree(tree, subject) \
            or subjects.find(subject, main_base)
        if found and found["id"] != subject:
            found = None
    else:
        found = None
    if not found:
        return {"ok": False, "error": "no such subject"}, 404
    library.forget()
    rel = "%s/%s" % (subjects.MATERIALS, name)
    doc = next((d for d in library.documents(found["root"])
                if d.get("group") == "material" and d.get("rel") == rel), None)
    idents = library.mark_idents(found["root"], doc) if doc else []
    try:
        _where, said = subjects.delete_material(found["root"], name, idents)
    except subjects.Refused as exc:
        status = 404 if str(exc).startswith("no material") else 500
        return {"ok": False, "error": str(exc)}, status
    library.forget()
    forget_doc(repo, found["id"], (doc or {}).get("id"))
    return {"ok": True, "subject": found["id"], "name": name, "said": said}, 200


def forget_doc(repo, subject, ident):
    """Clear the document a session was reading in `subject`, when it is
    `ident`: the document it named has gone. A `doc` naming its own subject
    is in that one, whatever the session is bound to now."""
    if not subject or not ident:
        return
    from ... import sessions                         # local: a cycle through artifacts
    base = registry.base_of(repo)
    for rec in sessions.all(base):
        doc = rec.get("doc")
        if isinstance(doc, dict) and doc.get("id") == ident \
                and (doc.get("subject") or rec.get("subject")) == subject:
            try:
                sessions.repo(rec.get("id"), base).set_state(doc=None)
            except (LookupError, OSError):
                pass
