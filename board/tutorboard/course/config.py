"""What a subject's `tutorboard.json` says, and a session's mode.
"""

import json
import os
import re
import shlex

from .. import platforms, subjects


# A session's MODE, in `session.json`: who writes the code. `teach` withholds
# it; `do` writes it. A session opens in teach and changes only by `board mode`,
# `POST /mode`, or the tutor obeying "do it". Nothing infers `do`.
MODES = ("teach", "do")


def clean_mode(mode):
    """A mode from a request, or None if it is not one. Never raises."""
    mode = str(mode or "").strip().lower()
    return mode if mode in MODES else None


def mode_of(state):
    """The session's mode: `do` only where `session.json` says so, else teach."""
    return "do" if clean_mode((state or {}).get("mode")) == "do" else "teach"


def read_config(root):
    """What a subject's `tutorboard.json` says: `name`, `check`, `speech`,
    and a media subject's `medium`.

    All optional; other keys (`stance`, `aim`, `subtitle`, `mode`, `agent`)
    are ignored, and the raw file never reaches `check` or a shell. `name`
    defaults to the directory with dashes as spaces. `check` goes through
    `clean_check`, `speech` through `clean_speech`, and `medium` through
    `subjects.clean_medium` (invalid or missing is None, with the reason in
    `medium_problems`).
    """
    try:
        with open(os.path.join(root, "tutorboard.json"), "r", encoding="utf-8") as fh:
            said = json.load(fh) or {}
    except (OSError, ValueError):
        said = {}
    if not isinstance(said, dict):
        said = {}
    cfg = {
        "name": said.get("name")
        or os.path.basename(os.path.abspath(root)).replace("-", " "),
    }
    cfg["check"], cfg["check_problems"] = clean_check(said.get("check"))
    cfg["check_line"] = check_line(cfg["check"])
    cfg["speech"] = clean_speech(said.get("speech"))
    raw_medium = said.get("medium")
    medium = subjects.clean_medium(raw_medium)
    cfg["medium"] = medium
    medium_problems = []
    if raw_medium is not None and medium is None:
        medium_problems.append(
            "`medium` must be one of %s, not %r"
            % (", ".join(subjects.MEDIA_MEDIUMS), raw_medium))
    cfg["medium_problems"] = medium_problems
    return cfg


# ---------------------------------------------------------------------------
# a subject's SPEECH: the language it speaks and hears
# ---------------------------------------------------------------------------
#
#     "speech": {"lang": "zh-CN", "native": "en-US", "voice": "Tingting"}
#
# `lang` is what a `say` phrase and a take are in unless they say otherwise;
# `native` is what a card read aloud is in (en-US when unset); `voice` names
# a voice for `lang`. Every session can speak and listen; this only sets the
# defaults.
SPEECH_LANG = re.compile(r"\A[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8}){0,2}\Z")


def clean_speech(raw):
    """`{lang, native, voice}` from `tutorboard.json`'s `speech`, or
    None when it is absent or names no language. Never raises."""
    if not isinstance(raw, dict):
        return None
    lang = str(raw.get("lang") or "").strip()
    if not SPEECH_LANG.match(lang):
        return None
    native = str(raw.get("native") or "").strip()
    voice = raw.get("voice")
    return {"lang": lang.replace("_", "-"),
            "native": native.replace("_", "-") if SPEECH_LANG.match(native)
            else "en-US",
            "voice": str(voice).strip()[:80] if isinstance(voice, str)
            and voice.strip() else None}


# ---------------------------------------------------------------------------
# a workspace's CHECK: what `board check` and each `board code` step run
# ---------------------------------------------------------------------------
#
#     "check": "uv run --extra test python -m pytest tests -q"
#
# A string is one shell command for the whole workspace: it runs as `bash -c`
# and has no placeholders. The object form says the same without a shell, and
# can also check only what is held:
#
#     "check": {"all": ["go", "test", "./..."],
#               "one": ["go", "test", "./{dir}/..."],
#               "path": ["/usr/local/go/bin"]}
#
# `all` checks the whole workspace and `one` checks the held paths, through the
# placeholders `{dir}`, `{file}` and `{module}` (`code.check_spec` fills them).
# `argv[0]` is one of `CHECK_PROGRAMS` or a workspace script, which the check
# requires tracked and unchanged at HEAD. It runs without a shell, with `path`
# put in front of PATH.
CHECK_PROGRAMS = ("go", "lake", "uv", "python3", "python", "py", "bash",
                  "cmd", "make")
CHECK_HOLES = ("{dir}", "{file}", "{module}")
_HOLE_RE = re.compile(r"\{[^}]*\}")


def check_program(word):
    """Is this an allowed `argv[0]`: a `CHECK_PROGRAMS` name, or a workspace
    script (a path with a directory or extension)? A drive-qualified or
    drive-relative Windows path (`C:...`, `D:...`) is never a workspace
    script."""
    word = str(word or "")
    if word in CHECK_PROGRAMS:
        return True
    rel = word.replace("\\", "/")
    return (bool(rel) and ":" not in rel and not rel.startswith(("/", "~", "-"))
            and ".." not in rel.split("/") and "{" not in rel
            and ("/" in rel or "." in os.path.basename(rel)))


def _cmd_unescape(said):
    """What cmd.exe's caret escaping leaves of a word: `^x` is the literal `x`.
    A trailing caret vanishes."""
    out, i, n = [], 0, len(said)
    while i < n:
        if said[i] == "^":
            if i + 1 < n:
                out.append(said[i + 1])
                i += 2
            else:
                i += 1
            continue
        out.append(said[i])
        i += 1
    return "".join(out)


def _leaves_one(said):
    if any(ord(c) < 32 or ord(c) == 127 for c in said):
        return True
    if "%" in said:
        # cmd.exe expands %USERPROFILE%, %TEMP% and the like even without a
        # shell metacharacter; a check word never names outside its workspace.
        return True
    if _DRIVE_RE.search(said):
        # A Windows drive-qualified or drive-relative path (`C:...`, `D:...`)
        # would be resolved by ntpath outside the workspace.
        return True
    for part in _WORD_SPLIT.split(said.replace("\\", "/")):
        if part.startswith(("/", "~", "$")) or ".." in part.split("/"):
            return True
    return False


def _leaves(word):
    """Does this word of a check reach outside the workspace (absolute, home,
    environment expansion or `..`, anywhere in it; control characters too)? A
    check stays inside its own workspace. Both the word as written and what
    cmd.exe's caret escaping leaves of it are checked: `^..\\x.py`,
    `^\\abs\\x.py` and `C^:Users\\x.py` reach outside once cmd strips `^`."""
    said = str(word)
    if _leaves_one(said):
        return True
    return "^" in said and _leaves_one(_cmd_unescape(said))


_DRIVE_RE = re.compile(r"(?:\A|[^A-Za-z0-9_])[A-Za-z]:")


_WORD_SPLIT = re.compile(r"[\s;&|()<>'\"=`:,]+")


def check_line(chk):
    """The workspace check as one command line, for the brief. "" if none."""
    if not chk:
        return ""
    if chk.get("line"):
        return chk["line"]
    return " ".join(chk.get("all") or chk.get("one") or [])


def clean_check(raw):
    """`(check, problems)` for a `tutorboard.json` `check`. None if absent."""
    if raw is None or raw == "":
        return None, []
    if isinstance(raw, str):
        line = raw.strip()
        if not line or _HOLE_RE.search(line):
            return None, ["`check`, as a string, is one shell command with no "
                          "placeholders; `{dir}`, `{file}` and `{module}` need "
                          "the object form"]
        try:
            words = shlex.split(line)
        except ValueError:
            return None, ["`check` is not a command a shell can read"]
        # shlex (POSIX quoting) consumes backslashes, while Windows cmd runs
        # the raw line: `..\x.py` would arrive as `..x.py` and `\abs\x.py` as
        # `absx.py`. Check the raw words too, before any unescaping.
        raw = [w.strip("\"'") for w in re.split(r"[\s;&|()<>`]+", line)]
        out = [w for w in words + raw if w and _leaves(w)]
        if out:
            return None, ["`check` names %s, outside the workspace"
                          % ", ".join(out[:3])]
        return {"all": platforms.shell_command(line), "line": line}, []
    if not isinstance(raw, dict):
        return None, ["`check` must be a shell command, or an object with "
                      "`all` and/or `one`"]
    out, problems = {}, []
    for key in ("all", "one"):
        argv = raw.get(key)
        if argv is None:
            continue
        if (not isinstance(argv, list) or not argv
                or not all(isinstance(w, str) and w for w in argv)):
            problems.append("`check.%s` must be a list of words" % key)
            continue
        if not check_program(argv[0]):
            problems.append("`check.%s` starts with %r, which is neither one of "
                            "%s nor a workspace script"
                            % (key, argv[0], ", ".join(CHECK_PROGRAMS)))
            continue
        out_of = [w for w in argv if _leaves(w)]
        if out_of:
            problems.append("`check.%s` names %s, outside the workspace"
                            % (key, ", ".join(out_of[:3])))
            continue
        holes = [x for w in argv for x in _HOLE_RE.findall(w)]
        wrong = [x for x in holes if x not in CHECK_HOLES or key == "all"]
        if wrong:
            problems.append("`check.%s` has %s; only `one` may hold one, and "
                            "only %s" % (key, ", ".join(sorted(set(wrong))),
                                         ", ".join(CHECK_HOLES)))
            continue
        out[key] = list(argv)
    path = raw.get("path")
    if path is not None:
        if (not isinstance(path, list)
                or not all(isinstance(d, str) and os.path.isabs(d) for d in path)):
            problems.append("`check.path` must be a list of absolute directories")
        else:
            out["path"] = list(path)
    if not (out.get("all") or out.get("one")):
        return None, problems or ["`check` names neither `all` nor `one`"]
    return out, problems
