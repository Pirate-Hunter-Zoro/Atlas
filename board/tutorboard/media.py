"""A media subject: progress positions and its structured guide.

One subject under `media/` is one story in one medium. Two tracked files in
its root are its state, both read live from the working tree by the brief and
both written atomically (`indent=2` and a trailing newline):

    progress.json   {"positions": [...]} -- the owner's declared positions in
                    order; the last one is current. Append-only; there is no
                    edit or drop.
    guide.json      {"sections": {<section>: [entry, ...]}} -- the Story
                    store. Sections are fixed (`SECTIONS`), entries carry
                    `id`, `title`, `aliases`, `body`, `revealed_at` and
                    `links`. Only entries revealed at or before the current
                    position exist on disk; reads filter anything ahead.

Every function here refuses a directory that is not a media subject with a
valid `tutorboard.json` medium. All text is data: an id is matched against
`ID_RE` and is never joined onto a path or a shell, and titles, aliases and
bodies are stored as JSON strings. The only writers of the guide are
`add_entry` and `update_entry` (`board guide add|update`).
"""

import json
import os
import re
import threading

from . import subjects
from .course import config

# The fixed guide sections, in display order.
SECTIONS = ("Cast", "Places and factions", "Terms", "Timeline",
            "Open questions", "Previously")

# An entry id: lowercase letters, digits and dashes, starting with a letter or
# digit. Same id rule the board's documents use (`sessions.DOC_ID`, widened
# for dashes at any length up to this cap).
ID_RE = re.compile(r"\A[a-z0-9][a-z0-9-]{0,79}\Z")

PROGRESS_FILE = "progress.json"
GUIDE_FILE = "guide.json"

# How long one recorded position may be, in characters. Positions ride in
# the brief and the Story trail, so they stay short.
POSITION_MAX = 120


class Refused(ValueError):
    """A media store operation that cannot be done as asked; says why."""


# ---------------------------------------------------------------------------
# the subject and its medium
# ---------------------------------------------------------------------------
def identify(root):
    """`(real root, validated medium)` for a media subject, else `Refused`.
    The kind is read from the directory's own parent family, not from the
    process's Atlas root, so a fixture works the same as the real tree."""
    if not isinstance(root, (str, bytes, os.PathLike)):
        raise Refused("no media subject directory was named")
    real = os.path.realpath(root)
    if not os.path.isdir(real):
        raise Refused("%s is not a directory" % root)
    kind = subjects.kind_of(real, os.path.dirname(os.path.dirname(real)))
    if kind != "media":
        raise Refused("%s is not a media subject" % (root,))
    cfg = config.read_config(real)
    medium = cfg.get("medium")
    if not medium:
        why = ("; ".join(cfg.get("medium_problems") or [])
               or "tutorboard.json names no medium; expected one of %s"
               % ", ".join(subjects.MEDIA_MEDIUMS))
        raise Refused("%s: %s" % (root, why))
    return real, medium


def _write_json(path, data):
    """Whole or not at all: a pid/thread temp file in the same directory,
    then `os.replace`. `indent=2` and a trailing newline."""
    tmp = "%s.tmp-%d-%d" % (path, os.getpid(), threading.get_ident())
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _read_json(path, what):
    """The JSON object in `path`; {} when the file is absent; `Refused` for
    unreadable or non-object content."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            said = json.load(fh)
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise Refused("%s could not be read: %s" % (what, exc))
    except ValueError as exc:
        raise Refused("%s is not valid JSON: %s" % (what, exc))
    if not isinstance(said, dict):
        raise Refused("%s must be a JSON object" % what)
    return said


# ---------------------------------------------------------------------------
# progress: the ordered declared positions, last one current
# ---------------------------------------------------------------------------
def _clean_position(position):
    """A non-empty single-line position string, trimmed; else `Refused`."""
    if not isinstance(position, str):
        raise Refused("a position is text, not %r" % (type(position).__name__,))
    if "\n" in position or "\r" in position:
        raise Refused("a position is one line")
    said = position.strip()
    if not said:
        raise Refused("a position cannot be empty")
    if len(said) > POSITION_MAX:
        raise Refused("a position is at most %d characters" % POSITION_MAX)
    return said


def read_progress(root):
    """The recorded positions in order (the last is current), as strings.
    [] when no position is recorded yet. Refuses a non-media subject or a
    malformed progress.json."""
    real, _medium = identify(root)
    raw = _read_json(os.path.join(real, PROGRESS_FILE), "progress.json")
    said = raw.get("positions", [])
    if not isinstance(said, list):
        raise Refused("progress.json `positions` must be a list")
    out = []
    for pos in said:
        out.append(_clean_position(pos))
    return out


def current_position(root):
    """The current (last) position, or "" when none is recorded."""
    positions = read_progress(root)
    return positions[-1] if positions else ""


def append_position(root, position):
    """Append `position` to the subject's progress and return the new list.
    Append-only: there is no edit or drop. Refuses a non-media subject, an
    empty or multi-line position, or a malformed progress.json."""
    real, _medium = identify(root)
    said = _clean_position(position)
    positions = read_progress(real)
    positions.append(said)
    _write_json(os.path.join(real, PROGRESS_FILE), {"positions": positions})
    return positions


# ---------------------------------------------------------------------------
# the guide: fixed sections, entries revealed up to the current position
# ---------------------------------------------------------------------------
def _blank_guide():
    return {"sections": {s: [] for s in SECTIONS}}


def _clean_title(title):
    if not isinstance(title, str):
        raise Refused("an entry's title is text")
    said = title.strip()
    if not said:
        raise Refused("an entry's title cannot be empty")
    return said


def _clean_body(body):
    if not isinstance(body, str):
        raise Refused("an entry's body is text")
    return body


def _clean_aliases(aliases):
    """A list of non-empty strings, in order, de-duplicated."""
    if aliases is None:
        aliases = ()
    if not isinstance(aliases, (list, tuple)):
        raise Refused("an entry's aliases are a list of strings")
    out = []
    for alias in aliases:
        if not isinstance(alias, str) or not alias.strip():
            raise Refused("every alias must be a non-empty string")
        alias = alias.strip()
        if alias not in out:
            out.append(alias)
    return out


def _clean_links(links, known, own_id):
    """A list of entry ids that exist in this guide, never itself."""
    if links is None:
        links = ()
    if not isinstance(links, (list, tuple)):
        raise Refused("an entry's links are a list of ids")
    out = []
    for link in links:
        if not isinstance(link, str) or not ID_RE.match(link):
            raise Refused("link %r is not an entry id ([a-z0-9][a-z0-9-]*)"
                          % (link,))
        if link == own_id:
            raise Refused("an entry cannot link to itself (%s)" % own_id)
        if link not in known:
            raise Refused("link %r names no entry in this guide" % link)
        if link not in out:
            out.append(link)
    return out


def _clean_section(section):
    if section not in SECTIONS:
        raise Refused("section %r is not one of: %s"
                      % (section, ", ".join(SECTIONS)))
    return section


def _clean_id(ident):
    if not isinstance(ident, str) or not ID_RE.match(ident):
        raise Refused("entry id %r must match [a-z0-9][a-z0-9-]*" % (ident,))
    return ident


def _check_revealed(revealed_at, positions):
    """A revealing position that is one of the recorded positions and never
    after current (the last one)."""
    if not positions:
        raise Refused("no position is recorded yet: append one with "
                      "`board progress <subject> \"<position>\"` first")
    if revealed_at is None:
        return positions[-1]
    if not isinstance(revealed_at, str):
        raise Refused("revealed_at is a position string")
    said = revealed_at.strip()
    if said not in positions:
        raise Refused("revealed_at %r is not a recorded position (recorded: %s)"
                      % (revealed_at, " -> ".join(positions)))
    if positions.index(said) > len(positions) - 1:
        raise Refused("revealed_at %r is after the current position %r"
                      % (said, positions[-1]))
    return said


def _entry(raw, positions):
    """One normalized entry from on-disk JSON, or None when malformed or
    revealed after the current position. Never raises on bad data."""
    if not isinstance(raw, dict):
        return None
    ident = raw.get("id")
    if not isinstance(ident, str) or not ID_RE.match(ident):
        return None
    title = raw.get("title")
    if not isinstance(title, str) or not title.strip():
        return None
    aliases = raw.get("aliases", [])
    if not isinstance(aliases, list) or not all(
            isinstance(a, str) and a.strip() for a in aliases):
        return None
    body = raw.get("body", "")
    if not isinstance(body, str):
        return None
    revealed_at = raw.get("revealed_at")
    if not isinstance(revealed_at, str):
        return None
    revealed_at = revealed_at.strip()
    if not positions:
        return None
    if revealed_at not in positions:
        return None
    if positions.index(revealed_at) > len(positions) - 1:
        return None
    links = raw.get("links", [])
    if not isinstance(links, list) or not all(
            isinstance(x, str) and ID_RE.match(x) for x in links):
        return None
    return {"id": ident, "title": title.strip(),
            "aliases": [a.strip() for a in aliases],
            "body": body, "revealed_at": revealed_at,
            "links": list(dict.fromkeys(x for x in links if x != ident))}


def _raw_sections(root):
    """Sections of guide.json as read, unfiltered; empty sections for a
    missing file. Unknown sections and malformed entries are not surfaced."""
    raw = _read_json(os.path.join(root, GUIDE_FILE), "guide.json")
    said = raw.get("sections", {})
    if not isinstance(said, dict):
        raise Refused("guide.json `sections` must be an object")
    out = {}
    for section in SECTIONS:
        entries = said.get(section, [])
        if entries is None:
            entries = []
        if not isinstance(entries, list):
            raise Refused("guide.json section %r must be a list" % section)
        out[section] = entries
    return out


def read_guide(root):
    """The guide up to the current position, as `{"sections": {section:
    [entry, ...]}}`. An entry ahead of current, malformed, or with an
    unresolved link is filtered out defensively. Refuses a non-media subject
    or malformed JSON."""
    real, _medium = identify(root)
    positions = read_progress(real)
    raw = _raw_sections(real)
    guide = _blank_guide()
    seen = {}
    for section in SECTIONS:
        for item in raw[section]:
            got = _entry(item, positions)
            if not got or got["id"] in seen:
                continue
            seen[got["id"]] = got
            guide["sections"][section].append(got)
    ids = set(seen)
    for section in SECTIONS:
        for got in guide["sections"][section]:
            got["links"] = [x for x in got["links"]
                            if x in ids and x != got["id"]]
    return guide


def list_guide(root):
    """Every entry up to current, in section order then insertion order,
    each with its `section` alongside its fields."""
    guide = read_guide(root)
    out = []
    for section in SECTIONS:
        for got in guide["sections"][section]:
            out.append(dict(got, section=section))
    return out


def entries(root):
    """Alias of `list_guide(root)`."""
    return list_guide(root)


def _write_guide(real, guide):
    """Write the guide in fixed section order, with only entries up to the
    current position and deterministic key order."""
    doc = {"sections": {}}
    for section in SECTIONS:
        doc["sections"][section] = [
            {"id": e["id"], "title": e["title"], "aliases": list(e["aliases"]),
             "body": e["body"], "revealed_at": e["revealed_at"],
             "links": list(e["links"])}
            for e in guide["sections"].get(section, [])]
    _write_json(os.path.join(real, GUIDE_FILE), doc)


def _known_ids(guide):
    return {e["id"] for s in SECTIONS for e in guide["sections"][s]}


def _find(guide, section, ident):
    """`(index, entry)` for `ident` in `section`, else `Refused`."""
    for i, got in enumerate(guide["sections"][section]):
        if got["id"] == ident:
            return i, got
    where = [s for s in SECTIONS
             if any(e["id"] == ident for e in guide["sections"][s])]
    if where:
        raise Refused("entry %r is in section %r, not %r"
                      % (ident, where[0], section))
    raise Refused("no entry %r in section %r" % (ident, section))


def add_entry(root, section, id, title, aliases=(), body="",
              revealed_at=None, links=()):
    """Add one entry to the guide and return it. Refuses a non-media subject,
    an unknown section or invalid id, a duplicate id across the whole guide,
    an empty title, bad aliases/body/links, an unresolved or self link, and
    any revealing position not recorded or after current. `revealed_at=None`
    means the current (last) position."""
    real, _medium = identify(root)
    section = _clean_section(section)
    ident = _clean_id(id)
    title = _clean_title(title)
    aliases = _clean_aliases(aliases)
    body = _clean_body(body)
    positions = read_progress(real)
    revealed_at = _check_revealed(revealed_at, positions)
    guide = read_guide(real)
    if ident in _known_ids(guide):
        raise Refused("entry id %r already exists in this guide" % ident)
    known = _known_ids(guide)
    links = _clean_links(links, known, ident)
    got = {"id": ident, "title": title, "aliases": aliases, "body": body,
           "revealed_at": revealed_at, "links": links}
    guide["sections"][section].append(got)
    _write_guide(real, guide)
    return got


_UNSET = object()


def update_entry(root, section, id, title=_UNSET, aliases=_UNSET, body=_UNSET,
                 revealed_at=_UNSET, links=_UNSET):
    """Update the named entry's given fields and return it. Only fields passed
    are changed; every provided value is validated as `add_entry` validates
    it. Refuses an unknown entry or section, and any revealing position or
    link that does not validate."""
    real, _medium = identify(root)
    section = _clean_section(section)
    ident = _clean_id(id)
    positions = read_progress(real)
    guide = read_guide(real)
    index, got = _find(guide, section, ident)
    if title is not _UNSET:
        got["title"] = _clean_title(title)
    if aliases is not _UNSET:
        got["aliases"] = _clean_aliases(aliases)
    if body is not _UNSET:
        got["body"] = _clean_body(body)
    if revealed_at is not _UNSET:
        got["revealed_at"] = _check_revealed(revealed_at, positions)
    if links is not _UNSET:
        known = _known_ids(guide)
        got["links"] = _clean_links(links, known, ident)
    guide["sections"][section][index] = got
    _write_guide(real, guide)
    return got
