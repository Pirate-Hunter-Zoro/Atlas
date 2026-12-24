"""The Blueprint: a project subject's tracked blueprint data.

    GET  /blueprint                     the page (`board/web/blueprint.html`)
    GET  /blueprint.json?subject=<id>   one project subject's blueprint data

Subjects are addressed by exact subject id, read from `subjects.all()`;
no bare slug or filesystem path is accepted, and no path ever goes into a reply.
"""

from . import NOT_MINE, asked_subject
from .. import registry
from ... import blueprint, subjects


def _subject(h, repo):
    """The subject record this request names, by exact subject id first, else
    by `repo`'s root (a session's bound subject, or a sessionless subject
    Repo). A bare slug or filesystem path is never an address."""
    base = registry.base_of(repo)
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
        })

    return NOT_MINE
