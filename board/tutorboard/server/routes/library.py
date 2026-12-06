"""The library: every document this workspace has written, and feedback on one.

A surface, not a sitting: nothing here writes cards or session state, so a
correction to a course write-up never interrupts somebody mid-proof. A note
lands beside its document and wakes a turn that is not the lesson's.

    GET  /library.json              everything `course/library.py` found
    GET  /library/results.json      everything this workspace PRODUCED, grouped
                                    by the directory it came out of -- or a
                                    sentence saying why there is nothing
    GET  /library/table/<id>        one table, read back as rows or as text,
                                    because a page cannot open a file
    GET  /library/stamp             one hash of where every document is and
                                    when it last changed, cheap enough to ask
                                    every few seconds
    GET  /library/view/<id>         the pages of one, drawn by the renderer the
                                    board already has
    GET  /library/turnin/<id>       the pages of one's formal turn-in copy, the
                                    sibling `<stem>-formal.pdf`, when there is one
    GET  /library/download/<id>     that formal turn-in copy as an attachment
    GET  /library/marked/<id>/<name> a marked copy `POST /annotate/burn` kept
                                    beside one's PDF, as an attachment
    GET  /library/note/<id>/<name>  one round of feedback, read back -- which is
                                    where the turn wrote what it changed
    GET  /library/ledger/<id>       every round's requests, what was done about
                                    each, and where each sits on the pages now
    GET  /library/evidence/<id>/<note>/<file>
                                    one crop or page picture a request keeps
    POST /library/ledger/preview    how the panel's words and ink would split
                                    into requests, before anything is sent
    POST /library/ledger/state      one request accepted, or reopened with why
    POST /library/feedback          one round of feedback, written where the
                                    document is, and then acted on -- in words,
                                    in ink, or in both
    POST /doc/delete                one artifact `{subject, id}`, after a
                                    second tap: to the trash with its ink, and
                                    its tracked files out in one commit
    GET  /materials.json            the files under the subject's materials/
    POST /material/delete           one material `{subject, name}`, after a
                                    second tap: to the trash with its ink

Subject routes are served under `/s/<id>/` for the session's own subject, or
unprefixed with `?subject=<id>` from the library page (`handler.UNPREFIXED`).
An ask for another subject's tutor goes through `registry.runner_route`, which
picks the session.

The constraint: an id, never a path. Ids are matched against discovery
(`library.find`), note names against `library.notes`. Feedback is never just
filed: writing a note dispatches a `[revise]` turn in the same request.
"""

import json
import os
import re
import time
from urllib.parse import unquote

from . import NOT_MINE
from . import writing
from .. import registry
from ..registry import base_of
from ...runner import service as runner
from ... import artifacts, paths, sense, subjects
from ...course import burn
from ...course import ledger
from ...course import library
from ...lesson import turns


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

    # Stats only: polled every few seconds; `/library.json` is the expensive
    # answer, fetched when this changes.
    if path == "/library/stamp":
        try:
            return h.send_json(library.stamp(repo.root))
        except Exception as exc:                             # noqa: BLE001
            # A 500 would paint "the board is not answering" over a walk fault.
            return h.send_json({"ok": False, "error": str(exc)})

    # Its own fetch: a different tree and walk from `/library.json`.
    if path == "/library/results.json":
        try:
            return h.send_json(library.browse_results(repo))
        except Exception as exc:                             # noqa: BLE001
            # As for `/library/stamp`.
            return h.send_json({"ok": False, "error": str(exc)})

    # One table read back as rows, because a downloaded CSV is lost on an iPad.
    # An id, never a path (`library.result_table`).
    if path.startswith("/library/table/"):
        got = library.result_table(repo.root, unquote(path[len("/library/table/"):]))
        return h.send_json(got, status=200 if got.get("ok") else 404)

    # A marked copy as an attachment for Files; id and name matched on disk
    # (`burn.marked_file`).
    if path.startswith("/library/marked/"):
        rest = path[len("/library/marked/"):].split("/", 1)
        found = burn.marked_file(repo, rest[0] if rest else "",
                                 unquote(rest[1]) if len(rest) > 1 else "")
        if not found:
            return h.send_json({"ok": False, "error": "no such copy"},
                               status=404)
        return h.send_file(found, download=os.path.basename(found))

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

    # One round's text, including the turn's `## What was changed`.
    if path.startswith("/library/note/"):
        rest = path[len("/library/note/"):].split("/", 1)
        doc = library.find(repo.root, rest[0] if rest else "")
        if not doc:
            return h.send_json({"ok": False, "error": "no such document"},
                               status=404)
        got = library.note_text(repo.root, doc,
                                unquote(rest[1]) if len(rest) > 1 else "")
        return h.send_json(got, status=200 if got.get("ok") else 404)

    # Each request, its answer, and its place on the build on disk.
    if path.startswith("/library/ledger/"):
        # Either name: the board's document drawer asks by its own (`find_any`).
        doc = library.find_any(repo.root, unquote(path[len("/library/ledger/"):]))
        if not doc:
            return h.send_json({"ok": False, "error": "no such document"},
                               status=404)
        try:
            return h.send_json(ledger.view(repo, doc))
        except Exception as exc:                             # noqa: BLE001
            return h.send_json({"ok": False, "error": str(exc)[-300:]})

    # A request's picture: id, round and file name matched on disk
    # (`ledger.evidence`), never joined.
    if path.startswith("/library/evidence/"):
        rest = path[len("/library/evidence/"):].split("/")
        doc = library.find(repo.root, rest[0]) if len(rest) == 3 else None
        found = (ledger.evidence(repo.root, doc, unquote(rest[1]), unquote(rest[2]))
                 if doc else "")
        if not found:
            return h.send_json({"ok": False, "error": "no such picture"},
                               status=404)
        return h.send_file(found)

    return NOT_MINE


def post(h, repo, path):
    if path == "/library/feedback":
        try:
            payload = json.loads(h.read_body().decode("utf-8") or "{}")
        except Exception:
            return h.send_json({"ok": False, "error": "bad json"}, status=400)
        ident = str(payload.get("document") or "").strip()
        text = payload.get("text") or ""
        try:
            page = int(payload.get("page") or 0)
        except (TypeError, ValueError):
            page = 0
        merge = _pages(payload.get("merge"))
        doc = library.find(repo.root, ident)
        if not doc:
            return h.send_json({"ok": False, "error": "no such document"},
                               status=404)
        # A piece is corrected through its whole, by that document's machinery.
        whole = (library.find(repo.root, doc.get("whole") or "")
                 if doc.get("piece") else None)
        rec = library.write_note(repo, ident, text, page=page,
                                 hand_over=False, merge=merge)
        if not rec.get("ok"):
            return h.send_json(rec, status=400)
        keys = rec.pop("keys", [])
        carry = rec.pop("carry", [])
        rec.update(_revise(h, repo, whole or doc, rec["rel"],
                           ledger_rel=rec.get("ledger") or "",
                           ids=rec.get("ids") or []))
        # Ink (and reopened requests) count as delivered only once the
        # revision was asked, so a failed ask leaves them for the retry.
        if rec.get("asked"):
            library.hand_over(repo, keys)
            ledger.carry(repo.root, doc, carry, rec.get("note") or "")
        elif rec.get("path"):
            # Nothing answers this round: it counts nowhere, and the retry
            # files the same ink and requests again.
            ledger.mark_unsent(rec["path"], rec.get("detail") or "")
        return h.send_json(rec)

    # How words and ink would split into requests, before sending. Writes
    # nothing.
    if path == "/library/ledger/preview":
        try:
            payload = json.loads(h.read_body().decode("utf-8") or "{}")
        except Exception:
            return h.send_json({"ok": False, "error": "bad json"}, status=400)
        doc = library.find(repo.root, str(payload.get("document") or "").strip())
        if not doc:
            return h.send_json({"ok": False, "error": "no such document"},
                               status=404)
        try:
            page = int(payload.get("page") or 0)
        except (TypeError, ValueError):
            page = 0
        found = library.marks(repo, doc)
        items = ledger.preview(repo, found, payload.get("text") or "", page=page,
                               merge=_pages(payload.get("merge")),
                               round_no=ledger.next_round(repo.root, doc),
                               reopen=ledger.reopened(repo.root, doc))
        return h.send_json({"ok": True, "items": items})

    # A reopened request costs a line of why and rides the next round under
    # its id.
    if path == "/library/ledger/state":
        try:
            payload = json.loads(h.read_body().decode("utf-8") or "{}")
        except Exception:
            return h.send_json({"ok": False, "error": "bad json"}, status=400)
        doc = library.find(repo.root, str(payload.get("document") or "").strip())
        if not doc:
            return h.send_json({"ok": False, "error": "no such document"},
                               status=404)
        got = ledger.set_state(repo.root, doc, str(payload.get("note") or ""),
                               str(payload.get("id") or ""),
                               payload.get("state"), payload.get("why") or "")
        library.forget()
        return h.send_json(got, status=200 if got.get("ok") else 400)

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


SUBJECT_ID = re.compile(r"\A(?:courses|projects|research|practice)/[A-Za-z0-9._-]+\Z")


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


def delete_material(repo, subject, name):
    """`POST /material/delete`: `(payload, status)`. A subject id and a name
    `subjects.materials` listed. File and ink go to the trash; an ignored
    file makes no commit.
    """
    served = subjects.find(repo.root, registry.base_of(repo))
    if not subject or (served and subject == served["id"]):
        found = served
    elif SUBJECT_ID.match(subject):
        found = subjects.find(subject, registry.base_of(repo))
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


def _pages(got):
    """Page numbers off a request, or []. Anything that is not one is dropped."""
    if not isinstance(got, list):
        return []
    out = []
    for x in got[:200]:
        try:
            n = int(x)
        except (TypeError, ValueError):
            continue
        if n > 0:
            out.append(n)
    return out


def _strings(payload, key):
    """A list of strings off a request, or []. Nothing else from it is read."""
    got = payload.get(key)
    if not isinstance(got, list):
        return []
    return [str(x) for x in got if isinstance(x, (str, int))][:500]


def _asked_from(root, doc, session_repo):
    """Record the session a revision runs in on the document's doc.json, so
    that session's End commits the revised document, its built files and its
    feedback. A document with no doc.json records nothing; a failed write
    costs the commit at End, never the ask."""
    if not doc.get("artifact") or not getattr(session_repo, "stored", False):
        return
    try:
        artifacts.asked_by(os.path.join(root, *doc["artifact"].split("/")),
                           session_repo.live)
    except (OSError, ValueError):
        pass


def _revise(h, repo, doc, note_rel, ledger_rel="", ids=()):
    """Ask for the revision: a `[revise]` line and a turn woken on it. The turn
    runs fresh and writes no card (`HEADLESS_REVISE_PROMPT`). The line names
    the source; `ledger_rel` and `ids` are the requests to answer. The session
    it runs in goes on the document's doc.json (`_asked_from`).
    """
    line = "[revise] " + sense.revise_sense(doc["rel"], note_rel,
                                            ledger=ledger_rel,
                                            ids=ids,
                                            source=doc.get("source") or "")
    record = {
        "rev": 0, "kind": "text", "answers": None,
        "t": time.time(),
        "iso": time.strftime("%Y-%m-%d %H:%M:%S"),
        "from": "student", "text": line, "signal": "revise", "read": False,
    }
    if registry.is_sessionless(repo):
        # From the library page: `runner_route` picks the session.
        try:
            got = registry.runner_route(registry.subject_of(repo), record,
                                        base=registry.base_of(repo),
                                        ask="revise %s" % (doc.get("title") or ""),
                                        before=lambda chosen, _id: _asked_from(
                                            repo.root, doc, chosen))
        except (LookupError, OSError) as exc:
            return {"revise": "board", "asked": False,
                    "detail": "the note is written but nothing could be asked: %s"
                              % exc}
        h.hub.worker.dirty.set()
        return {"revise": "board", "asked": True, "session": got["session"],
                "detail": ("The tutor has been asked to revise it, in the newest "
                           "session on this subject.")}
    # An id from the lesson's turn series; not written into `turns.jsonl`,
    # which is the lesson's.
    record["id"] = turns.next_turn_id(repo)
    _asked_from(repo.root, doc, repo)
    try:
        with open(repo.messages_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
    except OSError as exc:
        return {"revise": "board", "asked": False,
                "detail": "the note is written but nothing could be asked: %s" % exc}
    runner.wake(repo)
    h.hub.worker.dirty.set()
    return {"revise": "board", "asked": True,
            "detail": ("The tutor has been asked to revise it. That turn is not "
                       "part of the lesson: it writes no card and leaves the "
                       "sitting on the board alone.")}
