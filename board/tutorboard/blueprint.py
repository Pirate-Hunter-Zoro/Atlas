"""A project subject's tracked blueprint: its components, parts and progress.

One subject under `projects/` carries one tracked file in its root, read live
from the working tree by the brief and written atomically (`indent=2` and a
trailing newline):

    blueprint.json  {
      "components": [{"id","name","kind","summary","status"}],
      "relations": [{"id","from","to","label","explanation"}],
      "parts": [{"id","component","name","kind","summary","status"}],
      "part_relations": [{"id","from","to","label","explanation"}],
      "progress": [{"seq","component","text"}],
      "next": {"component","text"} | null,
      "current": "<component-id>" | null,
      "overview": {"what","use","flow","output"} | null (optional)
    }

Components are a project's major pieces; relations label how two components
connect. Parts belong to one component, and part relations connect two parts
of the same component. Progress is append-only: the store assigns a strictly
ascending `seq` and no function edits or drops a valid progress entry.

Every function here refuses a directory that is not a project subject with a
valid `tutorboard.json`. All text is data: an id is matched against `ID_RE`
and is never joined onto a path or a shell, and every label, summary and
explanation is stored as a JSON string. Reads filter malformed rows out
defensively instead of raising; only a malformed top-level file is refused.
The writers are the `add_*`, `update_*`, `set_next`, `clear_next`, `enter` and
`leave` functions (`board blueprint`).
"""

import json
import os
import re
import threading

from . import subjects

# The tracked file this store owns.
BLUEPRINT_FILE = "blueprint.json"

# An id: lowercase letters, digits and dashes, starting with a letter or digit.
ID_RE = re.compile(r"\A[a-z0-9][a-z0-9-]{0,63}\Z")

STATUSES = ("planned", "active", "done")

# Field caps, in characters.
NAME_MAX = 80
KIND_MAX = 40
LABEL_MAX = 80
SUMMARY_MAX = 400
EXPLANATION_MAX = 800
NEXT_TEXT_MAX = 200
PROGRESS_TEXT_MAX = 400
OVERVIEW_MAX = 800
OVERVIEW_FIELDS = ("what", "use", "flow", "output")


class Refused(ValueError):
    """A blueprint store operation that cannot be done as asked; says why."""


# Sentinel for update functions: "this field was not passed".
_UNSET = object()

# Control characters a stored text field may never carry (newline and tab are
# handled separately: lines reject runs, text permits newline and tab).
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


def _check_text(value, what):
    """Refuse text that cannot be encoded as strict UTF-8 (a lone surrogate)
    or that carries a control character other than newline and tab."""
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise Refused("%s is not valid UTF-8 text" % what)
    if _CONTROL_RE.search(value):
        raise Refused("%s contains control characters that cannot be accepted"
                      % what)
    return value

# Per-project lock so enter and leave read-compare-write `current` atomically
# with respect to each other.
_CURRENT_LOCKS = {}
_CURRENT_LOCKS_GUARD = threading.Lock()


def _current_lock(real):
    with _CURRENT_LOCKS_GUARD:
        lock = _CURRENT_LOCKS.get(real)
        if lock is None:
            lock = threading.Lock()
            _CURRENT_LOCKS[real] = lock
        return lock


# ---------------------------------------------------------------------------
# the subject
# ---------------------------------------------------------------------------
_JSON_MAX_DEPTH = 64


def _check_json_depth(value, what):
    """Refuse JSON nested deeper than a bounded limit, without recursing."""
    stack = [(value, 0)]
    while stack:
        node, depth = stack.pop()
        if depth > _JSON_MAX_DEPTH:
            raise Refused("%s is not valid JSON: nesting is too deep" % what)
        if isinstance(node, dict):
            for one in node.values():
                if isinstance(one, (dict, list)):
                    stack.append((one, depth + 1))
        elif isinstance(node, list):
            for one in node:
                if isinstance(one, (dict, list)):
                    stack.append((one, depth + 1))


def identify(root):
    """The real root of a project subject, else `Refused`. The kind is read
    from the directory's own parent family, not from the process's Atlas root,
    so a fixture works the same as the real tree. `tutorboard.json` must exist,
    parse as a JSON object and hold a non-empty string `name`."""
    if not isinstance(root, (str, bytes, os.PathLike)):
        raise Refused("no project subject directory was named")
    real = os.path.realpath(root)
    if not os.path.isdir(real):
        raise Refused("%s is not a directory" % root)
    kind = subjects.kind_of(real, os.path.dirname(os.path.dirname(real)))
    if kind != "project":
        raise Refused("%s is not a project subject" % (root,))
    cfg_path = os.path.join(real, "tutorboard.json")
    try:
        with open(cfg_path, "r", encoding="utf-8") as fh:
            cfg = json.load(fh)
    except FileNotFoundError:
        raise Refused("%s has no tutorboard.json" % (root,))
    except OSError as exc:
        raise Refused("%s: tutorboard.json could not be read: %s" % (root, exc))
    except (ValueError, RecursionError) as exc:
        raise Refused("%s: tutorboard.json is not valid JSON: %s" % (root, exc))
    if not isinstance(cfg, dict):
        raise Refused("%s: tutorboard.json must be a JSON object" % (root,))
    _check_json_depth(cfg, "%s: tutorboard.json" % root)
    name = cfg.get("name")
    if not isinstance(name, str) or not name.strip():
        raise Refused("%s: tutorboard.json names no subject; expected a "
                      "non-empty `name` string" % (root,))
    return real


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
    except (ValueError, RecursionError) as exc:
        raise Refused("%s is not valid JSON: %s" % (what, exc))
    if not isinstance(said, dict):
        raise Refused("%s must be a JSON object" % what)
    _check_json_depth(said, what)
    return said


# ---------------------------------------------------------------------------
# validators (writers): normalize or raise Refused
# ---------------------------------------------------------------------------
def _clean_id(ident, what):
    if not isinstance(ident, str) or not ID_RE.match(ident):
        raise Refused("%s id %r must match [a-z0-9][a-z0-9-]* (at most 64 "
                      "characters)" % (what, ident))
    return ident


def _clean_line(value, what, cap):
    """A trimmed single-line non-empty string of at most `cap` characters."""
    if not isinstance(value, str):
        raise Refused("%s is text, not %r" % (what, type(value).__name__))
    _check_text(value, what)
    if "\n" in value or "\r" in value:
        raise Refused("%s is one line" % what)
    said = value.strip()
    if not said:
        raise Refused("%s cannot be empty" % what)
    if len(said) > cap:
        raise Refused("%s is at most %d characters" % (what, cap))
    return said


def _clean_text(value, what, cap):
    """A trimmed multi-line non-empty string of at most `cap` characters."""
    if not isinstance(value, str):
        raise Refused("%s is text, not %r" % (what, type(value).__name__))
    _check_text(value, what)
    said = value.strip()
    if not said:
        raise Refused("%s cannot be empty" % what)
    if len(said) > cap:
        raise Refused("%s is at most %d characters" % (what, cap))
    return said


def _clean_status(status):
    if status not in STATUSES:
        raise Refused("status %r is not one of: %s"
                      % (status, ", ".join(STATUSES)))
    return status


def _clean_overview_field(value, what):
    """An overview field: trimmed plain text of at most OVERVIEW_MAX
    characters; None or absent is the empty string. Control characters are
    refused."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise Refused("%s is text, not %r" % (what, type(value).__name__))
    _check_text(value, what)
    said = value.strip()
    if len(said) > OVERVIEW_MAX:
        raise Refused("%s is at most %d characters" % (what, OVERVIEW_MAX))
    return said


# ---------------------------------------------------------------------------
# defensive readers: return None instead of raising for malformed rows
# ---------------------------------------------------------------------------
def _row_safe_text(value, what):
    try:
        _check_text(value, what)
    except Refused:
        return False
    return True


def _row_line(raw, key, cap):
    value = raw.get(key)
    if not isinstance(value, str):
        return None
    if not _row_safe_text(value, key):
        return None
    if "\n" in value or "\r" in value:
        return None
    said = value.strip()
    if not said or len(said) > cap:
        return None
    return said


def _row_text(raw, key, cap):
    value = raw.get(key)
    if not isinstance(value, str):
        return None
    if not _row_safe_text(value, key):
        return None
    said = value.strip()
    if not said or len(said) > cap:
        return None
    return said


def _row_id(raw):
    ident = raw.get("id")
    if not isinstance(ident, str) or not ID_RE.match(ident):
        return None
    return ident


def _row_status(raw):
    status = raw.get("status")
    return status if status in STATUSES else None


def _raw_list(raw, key):
    said = raw.get(key, [])
    return said if isinstance(said, list) else []


def _filter_component(raw):
    if not isinstance(raw, dict):
        return None
    ident = _row_id(raw)
    if not ident:
        return None
    name = _row_line(raw, "name", NAME_MAX)
    kind = _row_line(raw, "kind", KIND_MAX)
    summary = _row_text(raw, "summary", SUMMARY_MAX)
    status = _row_status(raw)
    if not name or not kind or not summary or not status:
        return None
    return {"id": ident, "name": name, "kind": kind, "summary": summary,
            "status": status}


def _filter_relation(raw, component_ids, seen):
    if not isinstance(raw, dict):
        return None
    ident = _row_id(raw)
    if not ident or ident in seen:
        return None
    src = raw.get("from")
    to = raw.get("to")
    if not isinstance(src, str) or not isinstance(to, str):
        return None
    if src not in component_ids or to not in component_ids or src == to:
        return None
    label = _row_line(raw, "label", LABEL_MAX)
    explanation = _row_text(raw, "explanation", EXPLANATION_MAX)
    if not label or not explanation:
        return None
    return {"id": ident, "from": src, "to": to, "label": label,
            "explanation": explanation}


def _filter_part(raw, component_ids, seen):
    if not isinstance(raw, dict):
        return None
    ident = _row_id(raw)
    if not ident or ident in seen:
        return None
    component = raw.get("component")
    if not isinstance(component, str) or component not in component_ids:
        return None
    name = _row_line(raw, "name", NAME_MAX)
    kind = _row_line(raw, "kind", KIND_MAX)
    summary = _row_text(raw, "summary", SUMMARY_MAX)
    status = _row_status(raw)
    if not name or not kind or not summary or not status:
        return None
    return {"id": ident, "component": component, "name": name, "kind": kind,
            "summary": summary, "status": status}


def _filter_part_relation(raw, part_components, seen):
    if not isinstance(raw, dict):
        return None
    ident = _row_id(raw)
    if not ident or ident in seen:
        return None
    src = raw.get("from")
    to = raw.get("to")
    if not isinstance(src, str) or not isinstance(to, str):
        return None
    if src not in part_components or to not in part_components or src == to:
        return None
    if part_components[src] != part_components[to]:
        return None
    label = _row_line(raw, "label", LABEL_MAX)
    explanation = _row_text(raw, "explanation", EXPLANATION_MAX)
    if not label or not explanation:
        return None
    return {"id": ident, "from": src, "to": to, "label": label,
            "explanation": explanation}


def _filter_progress(raw, component_ids, last_seq):
    if not isinstance(raw, dict):
        return None, last_seq
    seq = raw.get("seq")
    if isinstance(seq, bool) or not isinstance(seq, int) or seq < 1:
        return None, last_seq
    if seq <= last_seq:
        return None, last_seq
    component = raw.get("component")
    if not isinstance(component, str) or component not in component_ids:
        return None, last_seq
    text = _row_text(raw, "text", PROGRESS_TEXT_MAX)
    if not text:
        return None, last_seq
    return {"seq": seq, "component": component, "text": text}, seq


def _raw_next(raw, component_ids):
    nxt = raw.get("next")
    if nxt is None:
        return None
    if not isinstance(nxt, dict):
        return None
    component = nxt.get("component")
    if not isinstance(component, str) or component not in component_ids:
        return None
    text = _row_line(nxt, "text", NEXT_TEXT_MAX)
    if not text:
        return None
    return {"component": component, "text": text}


def _raw_current(raw, component_ids):
    current = raw.get("current")
    if not isinstance(current, str) or current not in component_ids:
        return None
    return current


def _raw_overview(raw):
    """The filtered overview object, or None when absent, malformed or
    empty. Missing fields default to the empty string; any present field that
    is not a string, carries a control character or exceeds the cap drops the
    whole overview safely."""
    if not isinstance(raw, dict):
        return None
    out = {}
    for key in OVERVIEW_FIELDS:
        value = raw.get(key, "")
        if value is None:
            value = ""
        if not isinstance(value, str):
            return None
        if not _row_safe_text(value, "overview %s" % key):
            return None
        said = value.strip()
        if len(said) > OVERVIEW_MAX:
            return None
        out[key] = said
    if not any(out.values()):
        return None
    return out


def read_blueprint(root):
    """The filtered blueprint with all nine keys (overview is None when the
    file has none). Refuses a non-project
    subject or malformed top-level JSON; individual malformed rows are dropped
    silently and never raise. Never returns a filesystem path."""
    real = identify(root)
    raw = _read_json(os.path.join(real, BLUEPRINT_FILE), BLUEPRINT_FILE)
    components, seen = [], set()
    for item in _raw_list(raw, "components"):
        got = _filter_component(item)
        if not got or got["id"] in seen:
            continue
        seen.add(got["id"])
        components.append(got)
    component_ids = {c["id"] for c in components}

    relations, seen = [], set()
    for item in _raw_list(raw, "relations"):
        got = _filter_relation(item, component_ids, seen)
        if not got:
            continue
        seen.add(got["id"])
        relations.append(got)

    parts, seen = [], set()
    for item in _raw_list(raw, "parts"):
        got = _filter_part(item, component_ids, seen)
        if not got:
            continue
        seen.add(got["id"])
        parts.append(got)
    part_components = {p["id"]: p["component"] for p in parts}

    part_relations, seen = [], set()
    for item in _raw_list(raw, "part_relations"):
        got = _filter_part_relation(item, part_components, seen)
        if not got:
            continue
        seen.add(got["id"])
        part_relations.append(got)

    progress, last_seq = [], 0
    for item in _raw_list(raw, "progress"):
        got, last_seq = _filter_progress(item, component_ids, last_seq)
        if got:
            progress.append(got)

    return {
        "components": components,
        "relations": relations,
        "parts": parts,
        "part_relations": part_relations,
        "progress": progress,
        "next": _raw_next(raw, component_ids),
        "current": _raw_current(raw, component_ids),
        "overview": _raw_overview(raw.get("overview")),
    }


def validate(root):
    """Read-only validation for the conflict resolver: `read_blueprint(root)`
    runs and returns nothing fatal. `(ok, reason)`. Nothing is written."""
    try:
        read_blueprint(root)
    except Refused as exc:
        return False, str(exc)
    except OSError as exc:
        return False, "blueprint.json could not be read: %s" % exc
    return True, "ok"


def record_ids(doc):
    """The identities and text of a normalized blueprint (`read_blueprint`
    shape), so a resolver's output can be checked against both sides:
    `{components: {id: (name, kind, summary, status)}, relations: {id:
    (from, to, label, explanation)}, parts: {id: (...)},
    part_relations: {id: (...)}, progress: [(seq, component, text)]}`."""
    doc = doc if isinstance(doc, dict) else {}

    def rows(key, fields):
        out = {}
        for rec in doc.get(key) or ():
            if isinstance(rec, dict) and rec.get("id"):
                out[rec["id"]] = tuple(rec.get(f) for f in fields)
        return out

    return {
        "components": rows("components", ("name", "kind", "summary", "status")),
        "relations": rows("relations", ("from", "to", "label", "explanation")),
        "parts": rows("parts", ("component", "name", "kind", "summary", "status")),
        "part_relations": rows("part_relations",
                               ("from", "to", "label", "explanation")),
        "progress": [(p.get("seq"), p.get("component"), p.get("text"))
                     for p in (doc.get("progress") or ())
                     if isinstance(p, dict)],
        "next": doc.get("next"),
        "current": doc.get("current"),
        "overview": doc.get("overview") if isinstance(
            doc.get("overview"), dict) else None,
    }


def _out_overview(overview):
    """The overview object written to disk, or None when empty/absent."""
    if not isinstance(overview, dict):
        return None
    out = {}
    for key in OVERVIEW_FIELDS:
        value = overview.get(key)
        out[key] = value.strip() if isinstance(value, str) else ""
    return out if any(out.values()) else None


def _write_blueprint(real, doc):
    """Write the filtered blueprint in fixed key order."""
    nxt = doc.get("next")
    out = {
        "components": [
            {"id": c["id"], "name": c["name"], "kind": c["kind"],
             "summary": c["summary"], "status": c["status"]}
            for c in doc.get("components", [])],
        "relations": [
            {"id": r["id"], "from": r["from"], "to": r["to"],
             "label": r["label"], "explanation": r["explanation"]}
            for r in doc.get("relations", [])],
        "parts": [
            {"id": p["id"], "component": p["component"], "name": p["name"],
             "kind": p["kind"], "summary": p["summary"], "status": p["status"]}
            for p in doc.get("parts", [])],
        "part_relations": [
            {"id": r["id"], "from": r["from"], "to": r["to"],
             "label": r["label"], "explanation": r["explanation"]}
            for r in doc.get("part_relations", [])],
        "progress": [
            {"seq": p["seq"], "component": p["component"], "text": p["text"]}
            for p in doc.get("progress", [])],
        "next": ({"component": nxt["component"], "text": nxt["text"]}
                 if isinstance(nxt, dict) else None),
        "current": (doc["current"] if isinstance(doc.get("current"), str)
                    else None),
        "overview": _out_overview(doc.get("overview")),
    }
    _write_json(os.path.join(real, BLUEPRINT_FILE), out)


def _component_ids(doc):
    return {c["id"] for c in doc["components"]}


def _part_map(doc):
    return {p["id"]: p["component"] for p in doc["parts"]}


def _find(rows, ident, what):
    for i, row in enumerate(rows):
        if row["id"] == ident:
            return i, row
    raise Refused("no %s %r in this blueprint" % (what, ident))


def _check_component(doc, component, what):
    if component not in _component_ids(doc):
        raise Refused("%s names no component %r in this blueprint"
                      % (what, component))


# ---------------------------------------------------------------------------
# writers
# ---------------------------------------------------------------------------
def set_overview(root, what="", use="", flow="", output=""):
    """Set the project's plain-text overview (what it is, how you use it, what
    happens, what output you get) and return the new stored blueprint. Each
    field is trimmed plain text of at most OVERVIEW_MAX characters; control
    characters are refused and missing fields are the empty string. All four
    empty clears the overview (None)."""
    real = identify(root)
    said = {
        "what": _clean_overview_field(what, "overview what"),
        "use": _clean_overview_field(use, "overview use"),
        "flow": _clean_overview_field(flow, "overview flow"),
        "output": _clean_overview_field(output, "overview output"),
    }
    doc = read_blueprint(real)
    doc["overview"] = said if any(said.values()) else None
    _write_blueprint(real, doc)
    return doc


def add_component(root, cid, name, kind, summary, status="planned"):
    """Add one component and return the new stored blueprint."""
    real = identify(root)
    cid = _clean_id(cid, "component")
    name = _clean_line(name, "a component's name", NAME_MAX)
    kind = _clean_line(kind, "a component's kind", KIND_MAX)
    summary = _clean_text(summary, "a component's summary", SUMMARY_MAX)
    status = _clean_status(status)
    doc = read_blueprint(real)
    if any(c["id"] == cid for c in doc["components"]):
        raise Refused("component id %r already exists in this blueprint" % cid)
    doc["components"].append({"id": cid, "name": name, "kind": kind,
                              "summary": summary, "status": status})
    _write_blueprint(real, doc)
    return doc


def update_component(root, cid, name=_UNSET, kind=_UNSET, summary=_UNSET,
                     status=_UNSET):
    """Update the named component's given fields and return the new stored
    blueprint. Only fields passed are changed; at least one is required."""
    real = identify(root)
    cid = _clean_id(cid, "component")
    if all(v is _UNSET for v in (name, kind, summary, status)):
        raise Refused("name at least one field to change (name, kind, "
                      "summary, status)")
    doc = read_blueprint(real)
    index, got = _find(doc["components"], cid, "component")
    if name is not _UNSET:
        got["name"] = _clean_line(name, "a component's name", NAME_MAX)
    if kind is not _UNSET:
        got["kind"] = _clean_line(kind, "a component's kind", KIND_MAX)
    if summary is not _UNSET:
        got["summary"] = _clean_text(summary, "a component's summary",
                                     SUMMARY_MAX)
    if status is not _UNSET:
        got["status"] = _clean_status(status)
    doc["components"][index] = got
    _write_blueprint(real, doc)
    return doc


def add_relation(root, rid, src, to, label, explanation):
    """Add one component relation and return the new stored blueprint."""
    real = identify(root)
    rid = _clean_id(rid, "relation")
    src = _clean_id(src, "component")
    to = _clean_id(to, "component")
    label = _clean_line(label, "a relation's label", LABEL_MAX)
    explanation = _clean_text(explanation, "a relation's explanation",
                              EXPLANATION_MAX)
    doc = read_blueprint(real)
    if any(r["id"] == rid for r in doc["relations"]):
        raise Refused("relation id %r already exists in this blueprint" % rid)
    if src == to:
        raise Refused("a relation cannot link a component to itself (%s)" % src)
    _check_component(doc, src, "relation %r" % rid)
    _check_component(doc, to, "relation %r" % rid)
    doc["relations"].append({"id": rid, "from": src, "to": to,
                             "label": label, "explanation": explanation})
    _write_blueprint(real, doc)
    return doc


def update_relation(root, rid, src=_UNSET, to=_UNSET, label=_UNSET,
                    explanation=_UNSET):
    """Update the named component relation's given fields and return the new
    stored blueprint. Only fields passed are changed; at least one is
    required. Endpoints and the no-self-link rule are re-validated."""
    real = identify(root)
    rid = _clean_id(rid, "relation")
    if all(v is _UNSET for v in (src, to, label, explanation)):
        raise Refused("name at least one field to change (from, to, label, "
                      "explanation)")
    doc = read_blueprint(real)
    index, got = _find(doc["relations"], rid, "relation")
    new_from = got["from"]
    new_to = got["to"]
    if src is not _UNSET:
        new_from = _clean_id(src, "component")
    if to is not _UNSET:
        new_to = _clean_id(to, "component")
    if new_from == new_to:
        raise Refused("a relation cannot link a component to itself (%s)"
                      % new_from)
    _check_component(doc, new_from, "relation %r" % rid)
    _check_component(doc, new_to, "relation %r" % rid)
    got["from"] = new_from
    got["to"] = new_to
    if label is not _UNSET:
        got["label"] = _clean_line(label, "a relation's label", LABEL_MAX)
    if explanation is not _UNSET:
        got["explanation"] = _clean_text(explanation,
                                         "a relation's explanation",
                                         EXPLANATION_MAX)
    doc["relations"][index] = got
    _write_blueprint(real, doc)
    return doc


def add_part(root, pid, component, name, kind, summary, status="planned"):
    """Add one part inside a component and return the new stored blueprint."""
    real = identify(root)
    pid = _clean_id(pid, "part")
    component = _clean_id(component, "component")
    name = _clean_line(name, "a part's name", NAME_MAX)
    kind = _clean_line(kind, "a part's kind", KIND_MAX)
    summary = _clean_text(summary, "a part's summary", SUMMARY_MAX)
    status = _clean_status(status)
    doc = read_blueprint(real)
    if any(p["id"] == pid for p in doc["parts"]):
        raise Refused("part id %r already exists in this blueprint" % pid)
    _check_component(doc, component, "part %r" % pid)
    doc["parts"].append({"id": pid, "component": component, "name": name,
                         "kind": kind, "summary": summary, "status": status})
    _write_blueprint(real, doc)
    return doc


def update_part(root, pid, name=_UNSET, kind=_UNSET, summary=_UNSET,
                status=_UNSET):
    """Update the named part's given fields and return the new stored
    blueprint. Only fields passed are changed; at least one is required."""
    real = identify(root)
    pid = _clean_id(pid, "part")
    if all(v is _UNSET for v in (name, kind, summary, status)):
        raise Refused("name at least one field to change (name, kind, "
                      "summary, status)")
    doc = read_blueprint(real)
    index, got = _find(doc["parts"], pid, "part")
    if name is not _UNSET:
        got["name"] = _clean_line(name, "a part's name", NAME_MAX)
    if kind is not _UNSET:
        got["kind"] = _clean_line(kind, "a part's kind", KIND_MAX)
    if summary is not _UNSET:
        got["summary"] = _clean_text(summary, "a part's summary", SUMMARY_MAX)
    if status is not _UNSET:
        got["status"] = _clean_status(status)
    doc["parts"][index] = got
    _write_blueprint(real, doc)
    return doc


def add_part_relation(root, rid, src, to, label, explanation):
    """Add one relation between two parts of the same component and return the
    new stored blueprint."""
    real = identify(root)
    rid = _clean_id(rid, "part relation")
    src = _clean_id(src, "part")
    to = _clean_id(to, "part")
    label = _clean_line(label, "a part relation's label", LABEL_MAX)
    explanation = _clean_text(explanation, "a part relation's explanation",
                              EXPLANATION_MAX)
    doc = read_blueprint(real)
    if any(r["id"] == rid for r in doc["part_relations"]):
        raise Refused("part relation id %r already exists in this blueprint"
                      % rid)
    if src == to:
        raise Refused("a part relation cannot link a part to itself (%s)" % src)
    parts = _part_map(doc)
    if src not in parts:
        raise Refused("part relation %r names no part %r in this blueprint"
                      % (rid, src))
    if to not in parts:
        raise Refused("part relation %r names no part %r in this blueprint"
                      % (rid, to))
    if parts[src] != parts[to]:
        raise Refused("a part relation must join two parts of the same "
                      "component (%s is in %s, %s is in %s)"
                      % (src, parts[src], to, parts[to]))
    doc["part_relations"].append({"id": rid, "from": src, "to": to,
                                  "label": label, "explanation": explanation})
    _write_blueprint(real, doc)
    return doc


def update_part_relation(root, rid, src=_UNSET, to=_UNSET, label=_UNSET,
                         explanation=_UNSET):
    """Update the named part relation's given fields and return the new stored
    blueprint. Only fields passed are changed; at least one is required. Its
    endpoints and the same-component, no-self-link rules are re-validated, and
    progress is preserved."""
    real = identify(root)
    rid = _clean_id(rid, "part relation")
    if all(v is _UNSET for v in (src, to, label, explanation)):
        raise Refused("name at least one field to change (from, to, label, "
                      "explanation)")
    doc = read_blueprint(real)
    index, got = _find(doc["part_relations"], rid, "part relation")
    old_from = got["from"]
    old_to = got["to"]
    new_from = old_from
    new_to = old_to
    if src is not _UNSET:
        new_from = _clean_id(src, "part")
    if to is not _UNSET:
        new_to = _clean_id(to, "part")
    if new_from == new_to:
        raise Refused("a part relation cannot link a part to itself (%s)"
                      % new_from)
    parts = _part_map(doc)
    if new_from not in parts:
        raise Refused("part relation %r names no part %r in this blueprint"
                      % (rid, new_from))
    if new_to not in parts:
        raise Refused("part relation %r names no part %r in this blueprint"
                      % (rid, new_to))
    if parts[new_from] != parts[new_to]:
        raise Refused("a part relation must join two parts of the same "
                      "component (%s is in %s, %s is in %s)"
                      % (new_from, parts[new_from], new_to, parts[new_to]))
    old_component = parts.get(old_from)
    if old_component is None or old_component != parts.get(old_to):
        old_component = None
    if old_component is not None and old_component != parts[new_from]:
        raise Refused("a part relation cannot move to another component")
    got["from"] = new_from
    got["to"] = new_to
    if label is not _UNSET:
        got["label"] = _clean_line(label, "a part relation's label",
                                   LABEL_MAX)
    if explanation is not _UNSET:
        got["explanation"] = _clean_text(explanation,
                                         "a part relation's explanation",
                                         EXPLANATION_MAX)
    doc["part_relations"][index] = got
    _write_blueprint(real, doc)
    return doc


def add_progress(root, component, text):
    """Append one progress entry for `component`, assign the next `seq`
    (max existing seq + 1, starting at 1), and return the new stored
    blueprint. Append-only: an existing valid entry is never edited or
    dropped."""
    real = identify(root)
    component = _clean_id(component, "component")
    text = _clean_text(text, "progress text", PROGRESS_TEXT_MAX)
    doc = read_blueprint(real)
    _check_component(doc, component, "progress entry")
    last = max((p["seq"] for p in doc["progress"]), default=0)
    doc["progress"].append({"seq": last + 1, "component": component,
                            "text": text})
    _write_blueprint(real, doc)
    return doc


def set_next(root, component, text):
    """Set the master `next` recommendation and return the new stored
    blueprint."""
    real = identify(root)
    component = _clean_id(component, "component")
    text = _clean_line(text, "the next recommendation", NEXT_TEXT_MAX)
    doc = read_blueprint(real)
    _check_component(doc, component, "the next recommendation")
    doc["next"] = {"component": component, "text": text}
    _write_blueprint(real, doc)
    return doc


def clear_next(root):
    """Clear the master `next` recommendation and return the new stored
    blueprint."""
    real = identify(root)
    doc = read_blueprint(real)
    doc["next"] = None
    _write_blueprint(real, doc)
    return doc


def enter(root, component):
    """Set the current component and return the new stored blueprint."""
    real = identify(root)
    component = _clean_id(component, "component")
    with _current_lock(real):
        doc = read_blueprint(real)
        _check_component(doc, component, "enter")
        doc["current"] = component
        _write_blueprint(real, doc)
    return doc


def leave(root, expect=None):
    """Clear the current component and return the new stored blueprint.
    Refuses when no component is current. With `expect`, clears current only
    when it is still that component, atomically with `enter`; otherwise
    returns the blueprint unchanged."""
    real = identify(root)
    with _current_lock(real):
        doc = read_blueprint(real)
        if expect is not None:
            expect = _clean_id(expect, "component")
            if doc["current"] != expect:
                return doc
        elif doc["current"] is None:
            raise Refused("not inside any component: current is already unset")
        doc["current"] = None
        _write_blueprint(real, doc)
    return doc
