"""The Story: a media subject's guide, and every story's index.

    GET  /story                     the page (`board/web/story.html`)
    GET  /story.json?subject=<id>   one media subject's Story data
    GET  /stories.json              every media subject and the entries
                                    revealed up to its current position

Subjects are addressed by exact subject id, read from `subjects.all()`;
no bare slug or filesystem path is accepted, and no path ever goes into a reply.
"""

import json

from . import NOT_MINE, asked_subject
from .. import registry
from ... import mapbuild, media, subjects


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
    """The subject record this request is scoped to.

    Outside a session, `?subject=` must name an exact subject id; a bare slug
    or filesystem path is never an address. Under `/s/<id>/` a session's
    bound subject is resolved from `repo.root` alone, so a query string can
    never reach another subject."""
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


def _media(h, repo):
    """`(record, False)` for this request's media subject with a valid medium,
    else `(None, True)` after sending the 404 shape `/story.json` uses."""
    found = _subject(h, repo)
    if not found:
        h.send_json({"ok": False, "error": "no such subject"}, status=404)
        return None, True
    if found.get("kind") != "media":
        h.send_json({"ok": False, "error": "%s is not a media subject"
                     % found["id"]}, status=404)
        return None, True
    if not subjects.clean_medium(found.get("medium")):
        h.send_json({"ok": False, "error": "this media subject has no valid "
                     "medium"}, status=404)
        return None, True
    try:
        _real, medium = media.identify(found["root"])
    except (media.Refused, OSError):
        h.send_json({"ok": False, "error": "the map data could not be read"},
                    status=404)
        return None, True
    return dict(found, medium=medium), False


def _body(h):
    try:
        raw = h.read_body()
        payload = json.loads(raw.decode("utf-8")) if raw.strip() else {}
    except (ValueError, UnicodeDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _bad(h, error):
    return h.send_json({"ok": False, "error": error}, status=400)


def _text_field(payload, key, cap, single=True, required=True):
    value = payload.get(key)
    if value is None and not required:
        return None, None
    if not isinstance(value, str):
        return None, "%s must be text" % key
    said = value.strip()
    if not said:
        return None, "%s cannot be empty" % key
    if single and ("\n" in said or "\r" in said):
        return None, "%s must be one line" % key
    if len(said) > cap:
        return None, "%s is at most %d characters" % (key, cap)
    return said, None


def _clean_history(payload):
    raw = payload.get("history")
    if raw is None:
        return [], None
    if not isinstance(raw, list):
        return None, "history must be a list"
    if len(raw) > 20:
        return None, "history is at most 20 turns"
    out = []
    for item in raw:
        if not isinstance(item, dict):
            return None, "a history turn must be an object"
        role = item.get("role")
        text = item.get("text")
        if role not in ("user", "assistant"):
            return None, "a history role is user or assistant"
        if not isinstance(text, str):
            return None, "a history turn's text must be text"
        said = text.strip()
        if not said:
            return None, "a history turn's text cannot be empty"
        if len(said) > 2000:
            return None, "a history turn's text is at most 2000 characters"
        out.append({"role": role, "text": said})
    return out, None


def get(h, repo, path):
    if path == "/map.json":
        found, sent = _media(h, repo)
        if sent:
            return None
        try:
            positions = media.read_progress(found["root"])
            mapd = media.map_view(found["root"])
        except (media.Refused, OSError):
            return h.send_json({"ok": False,
                                "error": "the map data could not be read"},
                               status=404)
        return h.send_json({
            "ok": True,
            "subject": {
                "id": found["id"],
                "name": found["name"],
                "slug": found["slug"],
                "medium": found["medium"],
                "positions": positions,
                "current": positions[-1] if positions else "",
            },
            "books": mapd["books"],
        })

    if path == "/map/build.json":
        found, sent = _media(h, repo)
        if sent:
            return None
        try:
            status = mapbuild.build_status(found["root"])
        except (media.Refused, OSError):
            return h.send_json({"ok": False,
                                "error": "the map data could not be read"},
                               status=404)
        return h.send_json({"ok": True, "build": status})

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


def post(h, repo, path):
    if path == "/map/build":
        found, sent = _media(h, repo)
        if sent:
            return None
        payload = _body(h)
        if payload is None:
            return _bad(h, "bad json")
        book, err = _text_field(payload, "book", 200, single=True)
        if err:
            return _bad(h, err)
        event, err = _text_field(payload, "event", 2000, single=False)
        if err:
            return _bad(h, err)
        clarification = None
        if "clarification" in payload and payload.get("clarification") is not None:
            clarification, err = _text_field(payload, "clarification", 1000,
                                              single=False)
            if err:
                return _bad(h, err)
        base = registry.base_of(repo)
        try:
            started = mapbuild.start_build(found["root"], found["id"], book,
                                           event, clarification, base=base)
        except media.Refused as exc:
            return _bad(h, str(exc))
        if not started:
            return h.send_json({"ok": False,
                                "error": "a map build is already running"},
                               status=409)
        return h.send_json({"ok": True, "started": True})

    if path == "/map/ask":
        found, sent = _media(h, repo)
        if sent:
            return None
        payload = _body(h)
        if payload is None:
            return _bad(h, "bad json")
        chapter = payload.get("chapter")
        if not isinstance(chapter, str) or not media.ID_RE.match(chapter):
            return _bad(h, "chapter must be a valid chapter id")
        question, err = _text_field(payload, "question", 2000, single=False)
        if err:
            return _bad(h, err)
        history, err = _clean_history(payload)
        if err:
            return _bad(h, err)
        try:
            got = mapbuild.ask_chapter(found["root"], found["id"], chapter,
                                       question, history)
        except media.Refused:
            return h.send_json({"ok": False, "error": "no such chapter"},
                               status=404)
        if not got.get("ok"):
            return h.send_json({"ok": False,
                                "error": "the companion could not answer"},
                               status=502)
        return h.send_json({"ok": True,
                            "refused": bool(got.get("refused")),
                            "answer": got.get("answer", "")})

    return NOT_MINE
