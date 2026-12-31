"""A media subject: progress positions, its structured guide and its story map.

One subject under `media/` is one story in one medium. Three tracked files in
its root are its state, all read live from the working tree by the brief and
all written atomically (`indent=2` and a trailing newline):

    progress.json   {"positions": [...]} -- the owner's declared positions in
                    order; the last one is current. Append-only; there is no
                    edit or drop.
    guide.json      {"sections": {<section>: [entry, ...]}} -- the Story
                    store. Sections are fixed (`SECTIONS`), entries carry
                    `id`, `title`, `aliases`, `body`, `revealed_at` and
                    `links`. Only entries revealed at or before the current
                    position exist on disk; reads filter anything ahead.
    map.json        {"books": [...], "chapters": [...], "characters": [...],
                    "connections": [...]} -- the Story map. Book and chapter
                    order is array order. Every revealed_at / first_known is
                    a recorded progress position; a future book has
                    revealed_at null and no chapters. Reads filter anything
                    malformed, ahead, unresolved or duplicated.

Every function here refuses a directory that is not a media subject with a
valid `tutorboard.json` medium. All text is data: an id is matched against
`ID_RE` and is never joined onto a path or a shell, and titles, aliases and
bodies are stored as JSON strings. The only writers of the guide are
`add_entry` and `update_entry` (`board guide add|update`); the only writers of
the map are the map store functions below (`board map ...`).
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
MAP_FILE = "map.json"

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
def validate(kind, root):
    """Read-only validation for the conflict resolver: `kind` is `progress`,
    `guide` or `map`. Runs the readers (`read_progress`, `read_guide`,
    `read_map`) and returns `(ok, reason)`: `(True, "ok")` or a refusal
    sentence. Nothing is written."""
    kind = str(kind or "").strip().lower()
    try:
        if kind == "progress":
            read_progress(root)
        elif kind == "guide":
            read_progress(root)
            read_guide(root)
        elif kind == "map":
            read_progress(root)
            read_map(root)
        else:
            return False, "%r is not progress, guide or map" % (kind,)
    except Refused as exc:
        return False, str(exc)
    except OSError as exc:
        return False, "%s.json could not be read: %s" % (kind, exc)
    return True, "ok"


def added_positions(base, side):
    """The positions `side` adds beyond `base`, each once, in `side`'s order
    (a `progress.json` parsed raw: {"positions": [...]})."""
    def positions(doc):
        if not isinstance(doc, dict):
            return []
        said = doc.get("positions")
        if not isinstance(said, list):
            return []
        out = []
        for one in said:
            if isinstance(one, str) and one.strip():
                out.append(one.strip())
        return out
    have = positions(base)
    out = []
    for pos in positions(side):
        if pos not in have and pos not in out:
            out.append(pos)
    return out


def entry_ids(guide):
    """Every entry id in a normalized guide (`read_guide` shape)."""
    out = set()
    if not isinstance(guide, dict):
        return out
    sections = guide.get("sections")
    if not isinstance(sections, dict):
        return out
    for section in sections.values():
        for entry in section or ():
            if isinstance(entry, dict) and isinstance(entry.get("id"), str):
                out.add(entry["id"])
    return out


def map_ids(mapd):
    """Every record id a normalized map (`read_map` shape) holds, by
    collection: `{books, chapters, characters, connections}` sets."""
    out = {}
    if not isinstance(mapd, dict):
        return dict((k, set()) for k in MAP_KEYS)
    for key in MAP_KEYS:
        out[key] = set(rec.get("id") for rec in (mapd.get(key) or [])
                       if isinstance(rec, dict) and rec.get("id"))
    return out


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
        raise Refused("revealed_at %r is not a recorded position (recorded: %s); "
                      "it is after the current position %r or unknown"
                      % (revealed_at, " -> ".join(positions), positions[-1]))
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


# ---------------------------------------------------------------------------
# the story map: books, chapters, summary bullets, characters, connections
# ---------------------------------------------------------------------------
MAP_KEYS = ("books", "chapters", "characters", "connections")


def _clean_map_text(value, what):
    """A non-empty text value, trimmed; else `Refused`."""
    if not isinstance(value, str):
        raise Refused("%s is text" % what)
    said = value.strip()
    if not said:
        raise Refused("%s cannot be empty" % what)
    return said


def _pos_index(positions, point):
    """Index of `point` in `positions`, or None when it is not recorded."""
    if not isinstance(point, str):
        return None
    said = point.strip()
    if said in positions:
        return positions.index(said)
    return None


def _raw_map(root):
    """The four map collections as read, unfiltered; [] lists for a missing
    file. Refuses malformed top-level JSON like `read_guide`."""
    raw = _read_json(os.path.join(root, MAP_FILE), "map.json")
    out = {}
    for key in MAP_KEYS:
        said = raw.get(key, [])
        if said is None:
            said = []
        if not isinstance(said, list):
            raise Refused("map.json `%s` must be a list" % key)
        out[key] = said
    return out


def _read_aliases(raw):
    """A list of non-empty strings, in order, de-duplicated; None when
    malformed."""
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        return None
    out = []
    for alias in raw:
        if not isinstance(alias, str) or not alias.strip():
            return None
        alias = alias.strip()
        if alias not in out:
            out.append(alias)
    return out


def _filter_map(raw, positions):
    """The normalized map from raw JSON, defensively filtered. Never raises on
    bad data: malformed entries, unknown refs, duplicate ids and unrecorded
    points are dropped. Reached books stay in non-decreasing progression order
    and future books before a reached one are dropped. Chapters belong to a
    reached book, start at or after it and in non-decreasing order within it,
    and do not start past the next reached book. Every bullet, character and
    connection lies within its chapter's inclusive as-of range; connections
    join two existing characters and do not predate either. Ordering of kept
    entries is preserved."""
    cand_books = []
    book_ids = set()
    for item in raw["books"]:
        if not isinstance(item, dict):
            continue
        ident = item.get("id")
        if not isinstance(ident, str) or not ID_RE.match(ident):
            continue
        if ident in book_ids:
            continue
        title = item.get("title")
        if not isinstance(title, str) or not title.strip():
            continue
        if "revealed_at" not in item:
            continue
        revealed_at = item.get("revealed_at")
        if revealed_at is None:
            rec = {"id": ident, "title": title.strip(), "revealed_at": None}
        else:
            if not isinstance(revealed_at, str):
                continue
            revealed_at = revealed_at.strip()
            if not positions or revealed_at not in positions:
                continue
            rec = {"id": ident, "title": title.strip(),
                   "revealed_at": revealed_at}
        cand_books.append(rec)
        book_ids.add(ident)
    ordered = []
    last_reached_idx = None
    for b in cand_books:
        if b["revealed_at"] is not None:
            idx = _pos_index(positions, b["revealed_at"])
            if idx is None:
                continue
            if last_reached_idx is not None and idx < last_reached_idx:
                continue
            last_reached_idx = idx
        ordered.append(b)
    last_reached = None
    for i, b in enumerate(ordered):
        if b["revealed_at"] is not None:
            last_reached = i
    books = []
    for i, b in enumerate(ordered):
        if b["revealed_at"] is None and last_reached is not None \
                and i < last_reached:
            continue
        books.append(b)
    book_by_id = {b["id"]: b for b in books}

    next_reached_start = {}
    for i, book in enumerate(books):
        next_start = None
        if book["revealed_at"] is not None:
            for nb in books[i + 1:]:
                if nb["revealed_at"] is None:
                    continue
                next_start = _pos_index(positions, nb["revealed_at"])
                break
        next_reached_start[book["id"]] = next_start

    seen_ids = {b["id"] for b in books}
    chapters = []
    last_start_by_book = {}
    for item in raw["chapters"]:
        if not isinstance(item, dict):
            continue
        ident = item.get("id")
        if not isinstance(ident, str) or not ID_RE.match(ident):
            continue
        if ident in seen_ids:
            continue
        book_id = item.get("book")
        if not isinstance(book_id, str):
            continue
        book = book_by_id.get(book_id)
        if not book or book["revealed_at"] is None:
            continue
        title = item.get("title")
        if not isinstance(title, str) or not title.strip():
            continue
        revealed_at = item.get("revealed_at")
        if not isinstance(revealed_at, str):
            continue
        revealed_at = revealed_at.strip()
        if not positions or revealed_at not in positions:
            continue
        summary_raw = item.get("summary", [])
        if summary_raw is None:
            summary_raw = []
        if not isinstance(summary_raw, list):
            continue
        summary = []
        for bullet in summary_raw:
            if not isinstance(bullet, dict):
                continue
            text = bullet.get("text")
            if not isinstance(text, str) or not text.strip():
                continue
            bra = bullet.get("revealed_at")
            if not isinstance(bra, str):
                continue
            bra = bra.strip()
            if not positions or bra not in positions:
                continue
            summary.append({"text": text.strip(), "revealed_at": bra})
        seen_ids.add(ident)
        start = _pos_index(positions, revealed_at)
        book_start = _pos_index(positions, book["revealed_at"])
        if start is None or book_start is None or start < book_start:
            continue
        prev_start = last_start_by_book.get(book_id)
        if prev_start is not None and start < prev_start:
            continue
        nxt_book = next_reached_start.get(book_id)
        if nxt_book is not None and start > nxt_book:
            continue
        rec = {"id": ident, "book": book_id, "title": title.strip(),
               "revealed_at": revealed_at, "summary": summary}
        chapters.append(rec)
        last_start_by_book[book_id] = start

    while True:
        _order, chapters_by_book = _story_order(
            {"books": books, "chapters": chapters})
        bounds = _chapter_bounds_ctx(books, positions, chapters_by_book)
        if all(c["id"] in bounds for c in chapters):
            break
        chapters = [c for c in chapters if c["id"] in bounds]
    order, chapters_by_book = _story_order(
        {"books": books, "chapters": chapters})
    bounds = _chapter_bounds_ctx(books, positions, chapters_by_book)
    for rec in chapters:
        start, bound = bounds[rec["id"]]
        kept = []
        for bullet in rec["summary"]:
            pidx = _pos_index(positions, bullet["revealed_at"])
            if pidx is not None and start <= pidx <= bound:
                kept.append(bullet)
        rec["summary"] = kept

    chapter_ids = {c["id"] for c in chapters}
    characters = []
    char_by_id = {}
    for item in raw["characters"]:
        if not isinstance(item, dict):
            continue
        ident = item.get("id")
        if not isinstance(ident, str) or not ID_RE.match(ident):
            continue
        if ident in seen_ids:
            continue
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        aliases = _read_aliases(item.get("aliases", []))
        if aliases is None:
            continue
        first_known = item.get("first_known")
        if not isinstance(first_known, str):
            continue
        first_known = first_known.strip()
        if not positions or first_known not in positions:
            continue
        chapter = item.get("chapter")
        if not isinstance(chapter, str) or chapter not in chapter_ids:
            continue
        pidx = _pos_index(positions, first_known)
        bnd = bounds.get(chapter)
        if pidx is None or bnd is None or not (bnd[0] <= pidx <= bnd[1]):
            continue
        rec = {"id": ident, "name": name.strip(), "aliases": aliases,
               "first_known": first_known, "chapter": chapter}
        characters.append(rec)
        seen_ids.add(ident)
        char_by_id[ident] = rec

    connections = []
    for item in raw["connections"]:
        if not isinstance(item, dict):
            continue
        ident = item.get("id")
        if not isinstance(ident, str) or not ID_RE.match(ident):
            continue
        if ident in seen_ids:
            continue
        between = item.get("between")
        if not isinstance(between, (list, tuple)) or len(between) != 2:
            continue
        a, b = between
        if not isinstance(a, str) or not isinstance(b, str):
            continue
        if not ID_RE.match(a) or not ID_RE.match(b) or a == b:
            continue
        if a not in char_by_id or b not in char_by_id:
            continue
        explanation = item.get("explanation")
        if not isinstance(explanation, str) or not explanation.strip():
            continue
        chapter = item.get("chapter")
        if not isinstance(chapter, str) or chapter not in chapter_ids:
            continue
        first_known = item.get("first_known")
        if not isinstance(first_known, str):
            continue
        first_known = first_known.strip()
        if not positions or first_known not in positions:
            continue
        pidx = _pos_index(positions, first_known)
        bnd = bounds.get(chapter)
        if pidx is None or bnd is None or not (bnd[0] <= pidx <= bnd[1]):
            continue
        ca = char_by_id.get(a)
        cb = char_by_id.get(b)
        a_idx = _pos_index(positions, ca["first_known"]) if ca else None
        b_idx = _pos_index(positions, cb["first_known"]) if cb else None
        if a_idx is None or b_idx is None or pidx < max(a_idx, b_idx):
            continue
        co = order.get(chapter)
        ao = order.get(ca["chapter"])
        bo = order.get(cb["chapter"])
        if co is None or ao is None or bo is None or co < ao or co < bo:
            continue
        rec = {"id": ident, "between": [a, b],
               "explanation": explanation.strip(),
               "first_known": first_known, "chapter": chapter}
        connections.append(rec)
        seen_ids.add(ident)

    return {"books": books, "chapters": chapters,
            "characters": characters, "connections": connections}


def _read_map_real(real):
    """`(positions, filtered map)` for an already identified media root."""
    positions = read_progress(real)
    raw = _raw_map(real)
    return positions, _filter_map(raw, positions)


def read_map(root):
    """The story map as `{"books", "chapters", "characters", "connections"}`,
    normalized and defensively filtered to recorded points and resolved
    references. Future books have `revealed_at` None. Empty lists when no map
    exists. Refuses a non-media subject or malformed top-level JSON."""
    real, _medium = identify(root)
    _positions, mapd = _read_map_real(real)
    return mapd


def _write_map(real, mapd):
    """Write the map in deterministic key and collection order."""
    doc = {
        "books": [
            {"id": b["id"], "title": b["title"],
             "revealed_at": b["revealed_at"]}
            for b in mapd["books"]],
        "chapters": [
            {"id": c["id"], "book": c["book"], "title": c["title"],
             "revealed_at": c["revealed_at"],
             "summary": [{"text": x["text"], "revealed_at": x["revealed_at"]}
                         for x in c["summary"]]}
            for c in mapd["chapters"]],
        "characters": [
            {"id": c["id"], "name": c["name"],
             "aliases": list(c["aliases"]),
             "first_known": c["first_known"], "chapter": c["chapter"]}
            for c in mapd["characters"]],
        "connections": [
            {"id": c["id"], "between": list(c["between"]),
             "explanation": c["explanation"],
             "first_known": c["first_known"], "chapter": c["chapter"]}
            for c in mapd["connections"]],
    }
    _write_json(os.path.join(real, MAP_FILE), doc)


def _map_presence(mapd):
    """Every record a normalized map holds, by the identity an append-only
    edit must preserve. A bullet's identity includes its relative order."""
    return {
        "books": {b["id"] for b in mapd["books"]},
        "chapters": {c["id"] for c in mapd["chapters"]},
        "bullets": {
            (c["id"], x["text"], x["revealed_at"], i)
            for c in mapd["chapters"]
            for i, x in enumerate(c["summary"])},
        "characters": {c["id"] for c in mapd["characters"]},
        "connections": {c["id"] for c in mapd["connections"]},
    }


def _save_map(real, positions, before, after):
    """Normalize the candidate map with the same defensive read the map uses;
    refuse an edit that drops any book, chapter, bullet (by identity and
    relative order), character or connection the map held before it, then
    write the normalized map. Moving a boundary (a book or chapter start) must
    not push earlier content outside its chapter's as-of range."""
    kept_map = _filter_map(after, positions)
    kept = _map_presence(kept_map)
    labels = (("books", "book"), ("chapters", "chapter"),
              ("bullets", "summary bullet"), ("characters", "character"),
              ("connections", "connection"))
    for key, label in labels:
        lost = before[key] - kept[key]
        if lost:
            what = sorted(lost, key=str)[0]
            if isinstance(what, tuple):
                what = what[1]
            raise Refused("this edit would drop earlier progress: %s %r "
                          "would fall outside the map boundary"
                          % (label, what))
    _write_map(real, kept_map)


def _all_map_ids(mapd):
    out = set()
    for key in MAP_KEYS:
        for rec in mapd[key]:
            out.add(rec["id"])
    return out


def _map_book(mapd, ident):
    for book in mapd["books"]:
        if book["id"] == ident:
            return book
    raise Refused("no book %r in this subject's map" % (ident,))


def _map_chapter(mapd, ident):
    for chapter in mapd["chapters"]:
        if chapter["id"] == ident:
            return chapter
    raise Refused("no chapter %r in this subject's map (unknown, in a future "
                  "book, or not revealed yet)" % (ident,))


def _map_character(mapd, ident):
    for char in mapd["characters"]:
        if char["id"] == ident:
            return char
    raise Refused("no character %r in this subject's map" % (ident,))


def _story_order(mapd):
    """`(chapter id -> story order, chapters by book in array order)`. Story
    order is books order, then chapters order within a book."""
    order = {}
    chapters_by_book = {}
    for chapter in mapd["chapters"]:
        chapters_by_book.setdefault(chapter["book"], []).append(chapter)
    for bi, book in enumerate(mapd["books"]):
        for ci, chapter in enumerate(chapters_by_book.get(book["id"], [])):
            order[chapter["id"]] = (bi, ci)
    return order, chapters_by_book


def _chapter_bounds_ctx(books, positions, chapters_by_book):
    """`chapter id -> (start index, inclusive as-of bound index)` for every
    chapter whose start is a recorded position. Candidates after the chapter
    in story order are the next chapter in the same book and the next reached
    book's start (even when that book has no chapters). With `n` the smallest
    candidate index: no candidate means the current index; `n > start` means
    the current index clamped to `n - 1`; `n == start` means the current index
    clamped to `start`; `n < start` is invalid and the chapter is omitted."""
    if not positions:
        return {}
    current = len(positions) - 1
    book_index = {b["id"]: i for i, b in enumerate(books)}
    out = {}
    for book in books:
        if book["revealed_at"] is None:
            continue
        bi = book_index[book["id"]]
        next_book_start = None
        for nb in books[bi + 1:]:
            if nb["revealed_at"] is None:
                continue
            next_book_start = _pos_index(positions, nb["revealed_at"])
            break
        chaps = chapters_by_book.get(book["id"], [])
        for ci, ch in enumerate(chaps):
            start = _pos_index(positions, ch["revealed_at"])
            if start is None:
                continue
            cands = []
            if ci + 1 < len(chaps):
                nxt = _pos_index(positions, chaps[ci + 1]["revealed_at"])
                if nxt is not None:
                    cands.append(nxt)
            if next_book_start is not None:
                cands.append(next_book_start)
            if cands:
                n = min(cands)
                if n < start:
                    continue
                if n == start:
                    bound = min(current, start)
                else:
                    bound = min(current, n - 1)
            else:
                bound = current
            out[ch["id"]] = (start, bound)
    return out


def _bounds_for(mapd, positions):
    _order, chapters_by_book = _story_order(mapd)
    return _chapter_bounds_ctx(mapd["books"], positions, chapters_by_book)


def _upper_bound(mapd, positions, chapter):
    bounds = _bounds_for(mapd, positions)
    bnd = bounds.get(chapter["id"])
    return bnd[1] if bnd is not None else (
        len(positions) - 1 if positions else 0)


def chapter_upper_bound(root, chapter_id):
    """The inclusive as-of progression index for a chapter: the current
    position index, clamped before the next chapter in the same book and the
    next reached book's start when strictly later, and clamped to the
    chapter's own start when one of those starts at the same point."""
    real, _medium = identify(root)
    positions, mapd = _read_map_real(real)
    chapter = _map_chapter(mapd, chapter_id)
    return _upper_bound(mapd, positions, chapter)


def _next_reached_book(mapd, book_id):
    books = mapd["books"]
    idx = next((i for i, b in enumerate(books) if b["id"] == book_id), None)
    if idx is None:
        return None
    for book in books[idx + 1:]:
        if book["revealed_at"] is not None:
            return book
    return None


def _graph_as_of(mapd, positions, chapter, order, bounds=None):
    """The character/connection graph scoped as-of `chapter`: characters whose
    chapter story order is at or before it, and connections whose chapter is
    at or before it, both endpoints included, one newest version per pair.
    Every record stays inside its own chapter's as-of boundary and the tapped
    chapter's boundary."""
    corder = order.get(chapter["id"])
    if corder is None:
        return {"characters": [], "connections": []}
    if bounds is None:
        bounds = _bounds_for(mapd, positions)
    cb = bounds.get(chapter["id"])
    if cb is None:
        return {"characters": [], "connections": []}
    chap_bound = cb[1]
    characters = []
    char_ids = set()
    for char in mapd["characters"]:
        co = order.get(char["chapter"])
        if co is None or co > corder:
            continue
        bnd = bounds.get(char["chapter"])
        if bnd is None:
            continue
        pidx = _pos_index(positions, char["first_known"])
        if pidx is None or not (bnd[0] <= pidx <= bnd[1]):
            continue
        if pidx > chap_bound:
            continue
        characters.append({
            "id": char["id"], "name": char["name"],
            "aliases": list(char["aliases"]),
            "first_known": char["first_known"]})
        char_ids.add(char["id"])
    winners = {}
    for idx, conn in enumerate(mapd["connections"]):
        co = order.get(conn["chapter"])
        if co is None or co > corder:
            continue
        a, b = conn["between"]
        if a not in char_ids or b not in char_ids:
            continue
        bnd = bounds.get(conn["chapter"])
        if bnd is None:
            continue
        pidx = _pos_index(positions, conn["first_known"])
        if pidx is None or not (bnd[0] <= pidx <= bnd[1]):
            continue
        if pidx > chap_bound:
            continue
        key = (co, pidx, idx)
        pair = frozenset((a, b))
        if pair not in winners or key > winners[pair][0]:
            winners[pair] = (key, conn, idx)
    picked = sorted(winners.values(), key=lambda w: w[2])
    connections = [{
        "id": rec["id"], "between": list(rec["between"]),
        "explanation": rec["explanation"], "first_known": rec["first_known"]}
        for _key, rec, _idx in picked]
    return {"characters": characters, "connections": connections}


def _summary_for(chapter, positions, bounds=None):
    out = []
    if bounds is not None:
        bnd = bounds.get(chapter["id"])
        if bnd is None:
            return out
        start, bound = bnd
        for b in chapter["summary"]:
            pidx = _pos_index(positions, b["revealed_at"])
            if pidx is not None and start <= pidx <= bound:
                out.append({"text": b["text"],
                            "revealed_at": b["revealed_at"]})
        return out
    return [{"text": b["text"], "revealed_at": b["revealed_at"]}
            for b in chapter["summary"]
            if b["revealed_at"] in positions]


def map_view(root):
    """The Story map view: every book in series order with its state
    (`future`, `current` or `finished`), and for each reached book its
    chapters in order, each carrying its recorded summary and its as-of
    character graph. A future book carries no chapters or inner detail."""
    real, _medium = identify(root)
    positions, mapd = _read_map_real(real)
    order, chapters_by_book = _story_order(mapd)
    bounds = _chapter_bounds_ctx(mapd["books"], positions, chapters_by_book)
    last_reached = None
    for i, book in enumerate(mapd["books"]):
        if book["revealed_at"] is not None:
            last_reached = i
    out_books = []
    for i, book in enumerate(mapd["books"]):
        if book["revealed_at"] is None:
            out_books.append({
                "id": book["id"], "title": book["title"],
                "state": "future", "revealed_at": None, "chapters": []})
            continue
        state = "current" if i == last_reached else "finished"
        chapters = []
        for chapter in chapters_by_book.get(book["id"], []):
            chapters.append({
                "id": chapter["id"], "title": chapter["title"],
                "revealed_at": chapter["revealed_at"],
                "summary": _summary_for(chapter, positions, bounds),
                "graph": _graph_as_of(mapd, positions, chapter, order,
                                      bounds)})
        out_books.append({
            "id": book["id"], "title": book["title"], "state": state,
            "revealed_at": book["revealed_at"], "chapters": chapters})
    return {"books": out_books}


def _boundary_index(mapd, positions, chapter, chapters_by_book):
    bounds = _chapter_bounds_ctx(mapd["books"], positions, chapters_by_book)
    bnd = bounds.get(chapter["id"])
    if bnd is not None:
        return bnd[1]
    return len(positions) - 1 if positions else 0


def chapter_view(root, chapter_id):
    """One chapter's view for a reached, visible chapter: its book, its own
    fields, its as-of graph, its recorded summary, and its progression
    `boundary` (`index` and `point`) for a chapter-scoped ask."""
    real, _medium = identify(root)
    if not isinstance(chapter_id, str) or not ID_RE.match(chapter_id):
        raise Refused("chapter id %r must match [a-z0-9][a-z0-9-]*"
                      % (chapter_id,))
    positions, mapd = _read_map_real(real)
    chapter = next((c for c in mapd["chapters"]
                    if c["id"] == chapter_id), None)
    if chapter is None:
        raise Refused("no chapter %r in this subject's map (unknown, in a "
                      "future book, or not revealed yet)" % (chapter_id,))
    book = next((b for b in mapd["books"]
                 if b["id"] == chapter["book"]), None)
    if book is None or book["revealed_at"] is None:
        raise Refused("chapter %r is not in a reached book" % (chapter_id,))
    order, chapters_by_book = _story_order(mapd)
    bounds = _chapter_bounds_ctx(mapd["books"], positions,
                                 chapters_by_book)
    boundary = _boundary_index(mapd, positions, chapter, chapters_by_book)
    point = positions[boundary] if positions else ""
    return {
        "book": {"id": book["id"], "title": book["title"]},
        "chapter": {"id": chapter["id"], "title": chapter["title"],
                    "revealed_at": chapter["revealed_at"]},
        "graph": _graph_as_of(mapd, positions, chapter, order, bounds),
        "summary": _summary_for(chapter, positions, bounds),
        "boundary": {"index": boundary, "point": point},
    }


def add_book(root, id, title, revealed_at=None, future=False):
    """Add a book to the map and return it. `future=True` requires no
    `revealed_at` and appends a future series placeholder with no chapters.
    A reached book defaults `revealed_at` to the current position and refuses
    an unreached point, any earlier future book, a point earlier than the last
    reached book's, a duplicate id, a bad id or an empty title."""
    real, _medium = identify(root)
    ident = _clean_id(id)
    title = _clean_map_text(title, "a book's title")
    positions = read_progress(real)
    _positions, mapd = _read_map_real(real)
    before = _map_presence(mapd)
    if ident in _all_map_ids(mapd):
        raise Refused("id %r already exists in this subject's map" % ident)
    if future:
        if revealed_at is not None:
            raise Refused("a future book takes no revealed_at; its revealed_at "
                          "is null")
        rec = {"id": ident, "title": title, "revealed_at": None}
        mapd["books"].append(rec)
        _save_map(real, positions, before, mapd)
        return rec
    point = _check_revealed(revealed_at, positions)
    idx = _pos_index(positions, point)
    if any(b["revealed_at"] is None for b in mapd["books"]):
        raise Refused("cannot add a reached book while an earlier book is a "
                      "future placeholder")
    last_reached = None
    for book in mapd["books"]:
        if book["revealed_at"] is not None:
            last_reached = book
    if last_reached is not None:
        last_idx = _pos_index(positions, last_reached["revealed_at"])
        if last_idx is not None and idx < last_idx:
            raise Refused("revealed_at %r is earlier than the last reached "
                          "book's point %r" % (point,
                                               last_reached["revealed_at"]))
    rec = {"id": ident, "title": title, "revealed_at": point}
    mapd["books"].append(rec)
    _save_map(real, positions, before, mapd)
    return rec


def update_book(root, id, title=_UNSET, revealed_at=_UNSET):
    """Update a book's title and/or revealed_at and return it. A revealed_at
    moves later-or-equal only, or marks a future book reached; setting it back
    to null is refused. Marking reached refuses an earlier future book, and
    any change refuses a point later than a later reached book's."""
    real, _medium = identify(root)
    ident = _clean_id(id)
    positions = read_progress(real)
    _positions, mapd = _read_map_real(real)
    before = _map_presence(mapd)
    book = _map_book(mapd, ident)
    if title is not _UNSET:
        book["title"] = _clean_map_text(title, "a book's title")
    if revealed_at is not _UNSET:
        if revealed_at is None:
            raise Refused("a book's revealed_at cannot be set back to null")
        point = _check_revealed(revealed_at, positions)
        idx = _pos_index(positions, point)
        old_idx = _pos_index(positions, book["revealed_at"])
        if book["revealed_at"] is None:
            bi = next(i for i, b in enumerate(mapd["books"])
                      if b["id"] == ident)
            for earlier in mapd["books"][:bi]:
                if earlier["revealed_at"] is None:
                    raise Refused("cannot mark book %r reached while earlier "
                                  "book %r is still future"
                                  % (ident, earlier["id"]))
                earlier_idx = _pos_index(positions,
                                         earlier["revealed_at"])
                if earlier_idx is not None and idx < earlier_idx:
                    raise Refused("revealed_at %r is earlier than earlier "
                                  "book %r's point %r"
                                  % (point, earlier["id"],
                                     earlier["revealed_at"]))
        else:
            if old_idx is not None and idx < old_idx:
                raise Refused("revealed_at %r is earlier than the book's "
                              "current point %r; an edit cannot drop earlier "
                              "progress" % (point, book["revealed_at"]))
        bi = next(i for i, b in enumerate(mapd["books"]) if b["id"] == ident)
        for later in mapd["books"][bi + 1:]:
            if later["revealed_at"] is None:
                continue
            later_idx = _pos_index(positions, later["revealed_at"])
            if later_idx is not None and later_idx < idx:
                raise Refused("later book %r is already reached at an earlier "
                              "point %r" % (later["id"],
                                            later["revealed_at"]))
        for chapter in mapd["chapters"]:
            if chapter["book"] != ident:
                continue
            ch_idx = _pos_index(positions, chapter["revealed_at"])
            if ch_idx is not None and ch_idx < idx:
                raise Refused("book revealed_at %r is after chapter %r's "
                              "point %r" % (point, chapter["id"],
                                            chapter["revealed_at"]))
        book["revealed_at"] = point
    _save_map(real, positions, before, mapd)
    return book


def add_chapter(root, id, book, title, revealed_at=None):
    """Add a chapter to a reached book and return it. Refuses an unknown or
    future book, a duplicate or bad id, an empty title, an unrecorded point,
    a point before the book start or the previous chapter in the same book,
    or after the next reached book's start."""
    real, _medium = identify(root)
    ident = _clean_id(id)
    book_id = _clean_id(book)
    title = _clean_map_text(title, "a chapter's title")
    positions = read_progress(real)
    _positions, mapd = _read_map_real(real)
    before = _map_presence(mapd)
    bk = _map_book(mapd, book_id)
    if bk["revealed_at"] is None:
        raise Refused("book %r is a future placeholder and takes no chapters"
                      % (book_id,))
    if ident in _all_map_ids(mapd):
        raise Refused("id %r already exists in this subject's map" % ident)
    point = _check_revealed(revealed_at, positions)
    idx = _pos_index(positions, point)
    book_start = _pos_index(positions, bk["revealed_at"])
    if book_start is not None and idx < book_start:
        raise Refused("chapter revealed_at %r is before the book's start %r"
                      % (point, bk["revealed_at"]))
    same = [c for c in mapd["chapters"] if c["book"] == book_id]
    if same:
        prev = same[-1]
        prev_idx = _pos_index(positions, prev["revealed_at"])
        if prev_idx is not None and idx < prev_idx:
            raise Refused("chapter revealed_at %r is before the previous "
                          "chapter's point %r" % (point, prev["revealed_at"]))
    nxt_book = _next_reached_book(mapd, book_id)
    if nxt_book is not None:
        nb_idx = _pos_index(positions, nxt_book["revealed_at"])
        if nb_idx is not None and idx > nb_idx:
            raise Refused("chapter revealed_at %r is after the next "
                          "reached book %r starts at %r"
                          % (point, nxt_book["id"],
                             nxt_book["revealed_at"]))
    rec = {"id": ident, "book": book_id, "title": title,
           "revealed_at": point, "summary": []}
    mapd["chapters"].append(rec)
    _save_map(real, positions, before, mapd)
    return rec


def update_chapter(root, id, title=_UNSET, revealed_at=_UNSET):
    """Update a chapter's title and/or revealed_at and return it. A revealed
    position moves later-or-equal only, staying at or after the book start and
    previous chapter and at or before its next chapter and the next reached
    book's start."""
    real, _medium = identify(root)
    ident = _clean_id(id)
    positions = read_progress(real)
    _positions, mapd = _read_map_real(real)
    before = _map_presence(mapd)
    chapter = _map_chapter(mapd, ident)
    if title is not _UNSET:
        chapter["title"] = _clean_map_text(title, "a chapter's title")
    if revealed_at is not _UNSET:
        point = _check_revealed(revealed_at, positions)
        idx = _pos_index(positions, point)
        old_idx = _pos_index(positions, chapter["revealed_at"])
        if old_idx is not None and idx < old_idx:
            raise Refused("revealed_at %r is earlier than the chapter's "
                          "current point %r; an edit cannot drop earlier "
                          "progress" % (point, chapter["revealed_at"]))
        book = _map_book(mapd, chapter["book"])
        book_start = _pos_index(positions, book["revealed_at"])
        if book_start is not None and idx < book_start:
            raise Refused("chapter revealed_at %r is before the book's start "
                          "%r" % (point, book["revealed_at"]))
        same = [c for c in mapd["chapters"]
                if c["book"] == chapter["book"]]
        pos = next((i for i, c in enumerate(same)
                    if c["id"] == chapter["id"]), None)
        if pos is not None and pos > 0:
            prev = same[pos - 1]
            prev_idx = _pos_index(positions, prev["revealed_at"])
            if prev_idx is not None and idx < prev_idx:
                raise Refused("chapter revealed_at %r is before the previous "
                              "chapter's point %r"
                              % (point, prev["revealed_at"]))
        if pos is not None and pos + 1 < len(same):
            nxt = same[pos + 1]
            nxt_idx = _pos_index(positions, nxt["revealed_at"])
            if nxt_idx is not None and idx > nxt_idx:
                raise Refused("chapter revealed_at %r is after the next "
                              "chapter's point %r"
                              % (point, nxt["revealed_at"]))
        nxt_book = _next_reached_book(mapd, chapter["book"])
        if nxt_book is not None:
            nb_idx = _pos_index(positions, nxt_book["revealed_at"])
            if nb_idx is not None and idx > nb_idx:
                raise Refused("chapter revealed_at %r is after the next "
                              "reached book %r starts at %r"
                              % (point, nxt_book["id"],
                                 nxt_book["revealed_at"]))
        for bullet in chapter["summary"]:
            bidx = _pos_index(positions, bullet["revealed_at"])
            if bidx is not None and bidx < idx:
                raise Refused("chapter revealed_at %r is after an existing "
                              "bullet's point %r"
                              % (point, bullet["revealed_at"]))
        for char in mapd["characters"]:
            if char["chapter"] != chapter["id"]:
                continue
            cidx = _pos_index(positions, char["first_known"])
            if cidx is not None and cidx < idx:
                raise Refused("chapter revealed_at %r is after character %r's "
                              "first_known point %r"
                              % (point, char["id"], char["first_known"]))
        for conn in mapd["connections"]:
            if conn["chapter"] != chapter["id"]:
                continue
            cidx = _pos_index(positions, conn["first_known"])
            if cidx is not None and cidx < idx:
                raise Refused("chapter revealed_at %r is after connection %r's "
                              "first_known point %r"
                              % (point, conn["id"], conn["first_known"]))
        chapter["revealed_at"] = point
    _save_map(real, positions, before, mapd)
    return chapter


def add_bullet(root, chapter, text, revealed_at=None):
    """Append a summary bullet to a chapter and return it. Refuses an unknown
    chapter, empty text, an unrecorded point, a point before the chapter start
    or the last bullet's point, or beyond the chapter's upper bound."""
    real, _medium = identify(root)
    chapter_id = _clean_id(chapter)
    text = _clean_map_text(text, "a bullet's text")
    positions = read_progress(real)
    _positions, mapd = _read_map_real(real)
    before = _map_presence(mapd)
    ch = _map_chapter(mapd, chapter_id)
    point = _check_revealed(revealed_at, positions)
    idx = _pos_index(positions, point)
    start = _pos_index(positions, ch["revealed_at"])
    if start is not None and idx < start:
        raise Refused("bullet revealed_at %r is before the chapter start %r"
                      % (point, ch["revealed_at"]))
    if ch["summary"]:
        last_idx = _pos_index(positions,
                              ch["summary"][-1]["revealed_at"])
        if last_idx is not None and idx < last_idx:
            raise Refused("bullet revealed_at %r is before the last bullet's "
                          "point %r" % (point, ch["summary"][-1]["revealed_at"]))
    upper = _upper_bound(mapd, positions, ch)
    if idx > upper:
        raise Refused("bullet revealed_at %r is beyond the chapter's upper "
                      "bound %r" % (point, positions[upper] if positions
                                    else ""))
    bullet = {"text": text, "revealed_at": point}
    ch["summary"].append(bullet)
    _save_map(real, positions, before, mapd)
    return bullet


def add_character(root, id, name, aliases=(), chapter=None, revealed_at=None):
    """Add a character to a chapter and return it. Refuses a missing/unknown
    chapter, a bad/duplicate id, empty name, bad aliases, an unrecorded point,
    a point before the chapter start or beyond its upper bound."""
    real, _medium = identify(root)
    ident = _clean_id(id)
    name = _clean_map_text(name, "a character's name")
    aliases = _clean_aliases(aliases)
    if chapter is None:
        raise Refused("a character needs a chapter")
    chapter_id = _clean_id(chapter)
    positions = read_progress(real)
    _positions, mapd = _read_map_real(real)
    before = _map_presence(mapd)
    ch = _map_chapter(mapd, chapter_id)
    if ident in _all_map_ids(mapd):
        raise Refused("id %r already exists in this subject's map" % ident)
    point = _check_revealed(revealed_at, positions)
    idx = _pos_index(positions, point)
    start = _pos_index(positions, ch["revealed_at"])
    if start is not None and idx < start:
        raise Refused("character first_known %r is before the chapter start %r"
                      % (point, ch["revealed_at"]))
    upper = _upper_bound(mapd, positions, ch)
    if idx > upper:
        raise Refused("character first_known %r is beyond the chapter's upper "
                      "bound %r" % (point, positions[upper] if positions
                                    else ""))
    rec = {"id": ident, "name": name, "aliases": aliases,
           "first_known": point, "chapter": chapter_id}
    mapd["characters"].append(rec)
    _save_map(real, positions, before, mapd)
    return rec


def update_character(root, id, name=_UNSET, aliases=_UNSET,
                     revealed_at=_UNSET):
    """Update a character's name, aliases and/or first_known and return it. A
    revealed position moves later-or-equal only and stays within the
    character's chapter bounds."""
    real, _medium = identify(root)
    ident = _clean_id(id)
    positions = read_progress(real)
    _positions, mapd = _read_map_real(real)
    before = _map_presence(mapd)
    char = _map_character(mapd, ident)
    if name is not _UNSET:
        char["name"] = _clean_map_text(name, "a character's name")
    if aliases is not _UNSET:
        char["aliases"] = _clean_aliases(aliases)
    if revealed_at is not _UNSET:
        point = _check_revealed(revealed_at, positions)
        idx = _pos_index(positions, point)
        old_idx = _pos_index(positions, char["first_known"])
        if old_idx is not None and idx < old_idx:
            raise Refused("first_known %r is earlier than the character's "
                          "current point %r; an edit cannot drop earlier "
                          "progress" % (point, char["first_known"]))
        ch = _map_chapter(mapd, char["chapter"])
        start = _pos_index(positions, ch["revealed_at"])
        if start is not None and idx < start:
            raise Refused("first_known %r is before the chapter start %r"
                          % (point, ch["revealed_at"]))
        upper = _upper_bound(mapd, positions, ch)
        if idx > upper:
            raise Refused("first_known %r is beyond the chapter's upper bound "
                          "%r" % (point, positions[upper] if positions else ""))
        for conn in mapd["connections"]:
            if ident not in conn["between"]:
                continue
            cidx = _pos_index(positions, conn["first_known"])
            if cidx is not None and cidx < idx:
                raise Refused("first_known %r is after connection %r's point "
                              "%r" % (point, conn["id"], conn["first_known"]))
        char["first_known"] = point
    _save_map(real, positions, before, mapd)
    return char


def add_connection(root, id, between, explanation, chapter=None,
                   revealed_at=None):
    """Add a connection record and return it. `between` is a list/tuple of
    exactly two distinct existing character ids; `explanation` is non-empty;
    the chapter must exist. `first_known` defaults to current, and must be at
    or after the chapter start and both characters' first_known, and at or
    before the chapter's upper bound. Multiple records for the same pair are
    versions; a later explanation is a new record with a new id."""
    real, _medium = identify(root)
    ident = _clean_id(id)
    if not isinstance(between, (list, tuple)) or len(between) != 2:
        raise Refused("between takes exactly two character ids")
    a = _clean_id(between[0])
    b = _clean_id(between[1])
    if a == b:
        raise Refused("a connection joins two distinct characters, not %r"
                      % (a,))
    explanation = _clean_map_text(explanation, "a connection's explanation")
    if chapter is None:
        raise Refused("a connection needs a chapter")
    chapter_id = _clean_id(chapter)
    positions = read_progress(real)
    _positions, mapd = _read_map_real(real)
    before = _map_presence(mapd)
    ch = _map_chapter(mapd, chapter_id)
    if ident in _all_map_ids(mapd):
        raise Refused("id %r already exists in this subject's map" % ident)
    char_a = _map_character(mapd, a)
    char_b = _map_character(mapd, b)
    order, _chapters_by_book = _story_order(mapd)
    ch_order = order.get(chapter_id)
    a_order = order.get(char_a["chapter"])
    b_order = order.get(char_b["chapter"])
    if ch_order is None or a_order is None or b_order is None \
            or ch_order < a_order or ch_order < b_order:
        raise Refused("connection chapter %r is before one of its characters' "
                      "chapters is known" % (chapter_id,))
    point = _check_revealed(revealed_at, positions)
    idx = _pos_index(positions, point)
    marks = [_pos_index(positions, ch["revealed_at"]),
             _pos_index(positions, char_a["first_known"]),
             _pos_index(positions, char_b["first_known"])]
    if any(x is None for x in marks) or idx < max(marks):
        raise Refused("connection first_known %r is before its chapter or one "
                      "of its characters is known" % (point,))
    upper = _upper_bound(mapd, positions, ch)
    if idx > upper:
        raise Refused("connection first_known %r is beyond the chapter's "
                      "upper bound %r" % (point, positions[upper]
                                          if positions else ""))
    rec = {"id": ident, "between": [a, b], "explanation": explanation,
           "first_known": point, "chapter": chapter_id}
    mapd["connections"].append(rec)
    _save_map(real, positions, before, mapd)
    return rec
