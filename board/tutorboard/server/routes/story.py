"""The Story: a media subject's guide, and every story's index.

    GET  /story                     the page (`board/web/story.html`)
    GET  /story.json?subject=<id>   one media subject's Story data
    GET  /stories.json              every media subject and the entries
                                    revealed up to its current position

Subjects are addressed by exact subject id, read from `subjects.all()`;
no bare slug or filesystem path is accepted, and no path ever goes into a reply.
"""

from . import NOT_MINE, asked_subject
from .. import registry
from ... import media, subjects


def _positions(root):
    try:
        return media.read_progress(root)
    except (media.Refused, OSError):
        return []


def _entries(root):
    try:
        return media.list_guide(root)
    except (media.Refused, OSError):
        return []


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
    if path == "/story.json":
        found = _subject(h, repo)
        if not found:
            return h.send_json({"ok": False, "error": "no such subject"},
                               status=404)
        if found.get("kind") != "media":
            return h.send_json({"ok": False, "error": "%s is not a media subject"
                                % found["id"]}, status=404)
        if not subjects.clean_medium(found.get("medium")):
            return h.send_json({"ok": False,
                                "error": "this media subject has no valid medium"},
                               status=404)
        try:
            _real, medium = media.identify(found["root"])
            positions = media.read_progress(found["root"])
            guide = media.read_guide(found["root"])
            entries = media.list_guide(found["root"])
        except (media.Refused, OSError):
            return h.send_json({"ok": False,
                                "error": "the story data could not be read"},
                               status=404)
        return h.send_json({
            "ok": True,
            "subject": {
                "id": found["id"],
                "name": found["name"],
                "slug": found["slug"],
                "medium": medium,
                "positions": positions,
                "current": positions[-1] if positions else "",
            },
            "sections": list(media.SECTIONS),
            "guide": guide,
            "entries": entries,
        })

    if path == "/stories.json":
        base = registry.base_of(repo)
        listed = []
        every = []
        for one in subjects.all(base):
            if one.get("kind") != "media":
                continue
            positions = _positions(one["root"])
            medium = one.get("medium") or ""
            listed.append({
                "id": one["id"],
                "name": one["name"],
                "medium": medium,
                "current": positions[-1] if positions else "",
                "positions": positions,
            })
            for entry in _entries(one["root"]):
                every.append({
                    "subject": one["id"],
                    "subject_name": one["name"],
                    "medium": medium,
                    "id": entry["id"],
                    "title": entry["title"],
                    "aliases": entry.get("aliases", []),
                    "section": entry.get("section", ""),
                    "revealed_at": entry.get("revealed_at", ""),
                })
        return h.send_json({"ok": True, "subjects": listed, "entries": every})

    return NOT_MINE
