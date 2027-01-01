"""The Blueprint: a project subject's tracked blueprint data.

    GET  /blueprint                         the page (`board/web/blueprint.html`)
    GET  /blueprint.json?subject=<id>       one project subject's blueprint data
    POST /blueprint/enter                   make one component current
    POST /blueprint/ask                     a transient read-only helper question
    POST /blueprint/leave                   sync the notebook on leaving a component
    POST /blueprint/start-tutor             open a tutoring session for a component

Subjects are addressed by exact subject id, read from `subjects.all()`;
no bare slug or filesystem path is accepted, and no path ever goes into a reply.
Bodies, transcripts and model answers are never logged, stored or echoed.
"""

import json

from . import NOT_MINE, asked_subject
from .. import registry
from ... import blueprint, blueprint_helpers, memo, sessions, subjects


def _subject(h, repo):
    """The subject record this request names. Under `/s/<id>/` a session is
    always its own bound subject and `?subject=` cannot override it; an
    unprefixed sessionless Repo is addressed by exact subject id from
    `?subject=`, else by its root. A bare slug or filesystem path is never an
    address."""
    base = registry.base_of(repo)
    if not registry.is_sessionless(repo):
        return subjects.find(repo.root, base)
    raw = asked_subject(h)
    if raw:
        for one in subjects.all(base):
            if one.get("id") == raw:
                return one
        return None
    return subjects.find(repo.root, base)


def get(h, repo, path):
    if path == "/blueprint.json":
        found = _subject(h, repo)
        if not found:
            return h.send_json({"ok": False, "error": "no such subject"},
                               status=404)
        if found.get("kind") != "project":
            return h.send_json({"ok": False, "error": "%s is not a project "
                                "subject" % found["id"]}, status=404)
        try:
            data = blueprint.read_blueprint(found["root"])
        except (blueprint.Refused, OSError):
            return h.send_json({"ok": False,
                                "error": "the blueprint data could not be read"},
                               status=404)
        return h.send_json({
            "ok": True,
            "subject": {
                "id": found["id"],
                "name": found["name"],
                "slug": found["slug"],
            },
            "components": data["components"],
            "relations": data["relations"],
            "parts": data["parts"],
            "part_relations": data["part_relations"],
            "progress": data["progress"],
            "next": data["next"],
            "current": data["current"],
            "overview": data.get("overview") or None,
        })

    return NOT_MINE


# ---------------------------------------------------------------------------
# POST /blueprint/enter, /blueprint/ask, /blueprint/leave
# ---------------------------------------------------------------------------
def _project(h, repo):
    """The project subject record, or None after a 404 was sent. Any early
    return closes the connection because the body has not been read yet."""
    found = _subject(h, repo)
    if not found:
        h.close_connection = True
        h.send_json({"ok": False, "error": "no such subject"}, status=404)
        return None
    if found.get("kind") != "project":
        h.close_connection = True
        h.send_json({"ok": False, "error": "%s is not a project subject"
                     % found["id"]}, status=404)
        return None
    return found


def _read_json_body(h):
    """The request's JSON object, or None after an error reply was sent. The
    body is always read (or the connection closed) before any early return."""
    try:
        raw = h.read_body()
    except ValueError as exc:
        h.close_connection = True
        if "body too large" in str(exc):
            h.send_json({"ok": False, "error": "body too large"}, status=413)
        else:
            h.send_json({"ok": False, "error": "bad json"}, status=400)
        return None
    except OSError:
        h.close_connection = True
        h.send_json({"ok": False, "error": "bad json"}, status=400)
        return None
    if len(raw) > blueprint_helpers.MAX_BODY:
        h.close_connection = True
        h.send_json({"ok": False, "error": "body too large"}, status=413)
        return None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        h.send_json({"ok": False, "error": "bad json"}, status=400)
        return None
    if not text.strip():
        return {}
    try:
        payload = json.loads(text)
    except (ValueError, RecursionError):
        h.send_json({"ok": False, "error": "bad json"}, status=400)
        return None
    if not isinstance(payload, dict):
        h.send_json({"ok": False, "error": "bad json"}, status=400)
        return None
    return payload


def _readable(h, root):
    """True when the subject's blueprint reads; else 404 like GET."""
    try:
        blueprint.read_blueprint(root)
    except (blueprint.Refused, OSError):
        h.send_json({"ok": False,
                     "error": "the blueprint data could not be read"},
                    status=404)
        return False
    return True


def _internal_error(h):
    try:
        return h.send_json({"ok": False,
                            "error": "the helper request could not be completed"},
                           status=500)
    except Exception:                                         # noqa: BLE001
        return None


def _post_enter(h, repo):
    found = _project(h, repo)
    if not found:
        return None
    payload = _read_json_body(h)
    if payload is None:
        return None
    if not _readable(h, found["root"]):
        return None
    component = payload.get("component")
    try:
        doc = blueprint_helpers.enter_component(found["root"], component)
    except blueprint_helpers.Busy:
        return h.send_json({"ok": False,
                            "error": "a sync is already in progress for "
                                     "this project",
                            "retry": True}, status=409)
    except blueprint_helpers.Refused as exc:
        return h.send_json({"ok": False, "error": str(exc)}, status=400)
    except (blueprint.Refused, OSError):
        return h.send_json({"ok": False,
                            "error": "the blueprint data could not be read"},
                           status=404)
    return h.send_json({"ok": True, "current": doc.get("current"),
                        "blueprint": doc})


def _post_ask(h, repo):
    found = _project(h, repo)
    if not found:
        return None
    payload = _read_json_body(h)
    if payload is None:
        return None
    if not _readable(h, found["root"]):
        return None
    try:
        got = blueprint_helpers.run_ask(found["root"], found["id"],
                                        payload.get("component"),
                                        payload.get("messages"))
    except blueprint_helpers.Refused as exc:
        return h.send_json({"ok": False, "error": str(exc)}, status=400)
    except (blueprint.Refused, OSError):
        return h.send_json({"ok": False,
                            "error": "the blueprint data could not be read"},
                           status=404)
    if not got.get("ok"):
        return h.send_json({"ok": False,
                            "error": got.get("error")
                            or "the helper could not answer",
                            "retry": True}, status=502)
    return h.send_json({"ok": True, "answer": got.get("answer", "")})


def _post_leave(h, repo):
    found = _project(h, repo)
    if not found:
        return None
    payload = _read_json_body(h)
    if payload is None:
        return None
    if not _readable(h, found["root"]):
        return None
    try:
        got = blueprint_helpers.leave_sync(found["root"], found["id"],
                                           payload.get("component"),
                                           payload.get("transcript"))
    except blueprint_helpers.Busy:
        return h.send_json({"ok": False,
                            "error": "a sync is already in progress for "
                                     "this project",
                            "retry": True}, status=409)
    except (blueprint_helpers.Unprocessable, memo.Refused) as exc:
        return h.send_json({"ok": False, "error": str(exc), "retry": True},
                           status=422)
    except blueprint_helpers.Refused as exc:
        said = str(exc)
        status = 409 if said == "a different component is current" else 400
        return h.send_json({"ok": False, "error": said}, status=status)
    except (blueprint.Refused, OSError):
        return h.send_json({"ok": False,
                            "error": "the blueprint data could not be read"},
                           status=404)
    if not got.get("ok"):
        return h.send_json({"ok": False,
                            "error": got.get("error")
                            or "the helper could not answer",
                            "retry": True}, status=502)
    return h.send_json(got)


def _start_title(component_name, project_name):
    """A single-line session title from validated names, capped at 200."""
    bits = [x.strip() for x in (component_name, project_name)
            if isinstance(x, str) and x.strip()]
    text = " - ".join(bits)
    text = "".join(ch for ch in text if ch >= " " and ch != "\x7f")
    return " ".join(text.split())[:200].strip() or None


def _post_start_tutor(h, repo):
    """`POST /blueprint/start-tutor`: open a new board session bound to this
    project, focused on a component, and wake its first tutor turn. The
    blueprint's current is never changed."""
    found = _project(h, repo)
    if not found:
        return None
    payload = _read_json_body(h)
    if payload is None:
        return None
    component = payload.get("component")
    if not isinstance(component, str) or not blueprint.ID_RE.match(component):
        return h.send_json({
            "ok": False,
            "error": "component id must match [a-z0-9][a-z0-9-]* (at most 64 "
                     "characters)"}, status=400)
    try:
        doc = blueprint.read_blueprint(found["root"])
    except (blueprint.Refused, OSError):
        return h.send_json({"ok": False,
                            "error": "the blueprint data could not be read"},
                           status=404)
    comp = next((c for c in doc.get("components") or ()
                 if c.get("id") == component), None)
    if not comp:
        return h.send_json({"ok": False, "error": "no component %s in this "
                            "blueprint" % component}, status=400)
    base = registry.base_of(repo)
    title = _start_title(comp.get("name"), found.get("name"))
    try:
        rec = sessions.new(title, base=base, view="board")
        sid = rec["id"]
        sessions.bind(sid, found["id"], base=base, force=True)
        sessions.set_focus(sid, component, base=base)
    except (sessions.Refused, sessions.NoSession, blueprint.Refused) as exc:
        return h.send_json({"ok": False, "error": str(exc)}, status=400)
    try:
        from . import lesson as lesson_routes
        lesson_routes.begin_turn(sessions.repo(sid, base))
    except Exception:                                         # noqa: BLE001
        try:
            h.note("start-tutor: the first turn could not be woken for %s"
                   % sid)
        except Exception:                                     # noqa: BLE001
            pass
    try:
        h.hub.worker.dirty.set()
    except Exception:                                         # noqa: BLE001
        pass
    return h.send_json({"ok": True, "id": sid,
                        "url": "/s/%s/board" % sid,
                        "component": component})


def post(h, repo, path):
    if path == "/blueprint/enter":
        try:
            return _post_enter(h, repo)
        except Exception:                                     # noqa: BLE001
            return _internal_error(h)
    if path == "/blueprint/ask":
        try:
            return _post_ask(h, repo)
        except Exception:                                     # noqa: BLE001
            return _internal_error(h)
    if path == "/blueprint/leave":
        try:
            return _post_leave(h, repo)
        except Exception:                                     # noqa: BLE001
            return _internal_error(h)
    if path == "/blueprint/start-tutor":
        try:
            return _post_start_tutor(h, repo)
        except Exception:                                     # noqa: BLE001
            return _internal_error(h)
    return NOT_MINE
