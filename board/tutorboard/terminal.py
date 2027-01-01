"""`board tutor`: a lesson in the terminal, with the same session as the board.

The terminal is the card surface. A stored session (or a new one on its
host-local `session/<id>` branch) is opened, bound to its subject, and taught
one turn at a time: the opening turn poses the first exercise, each typed
answer is written to the transcript and the inbox, one turn runs synchronously
through the same runner loop as the board, and the new card's body is printed
under it. `/mode` changes the stored mode, `/help` lists the commands, and
`/end` or end-of-input runs End: the wrap-up updates `TUTOR.md`, the branch is
merged into `main`, `main` is pushed and the branch is deleted.

Standard library only. Needs no board server, browser, Tailscale, LaunchAgent,
Azure or ai-config; DeepSeek is reached through OpenCode by the one recipe.
"""

import json
import os
import sys
import time

from . import mode as session_mode
from . import reasoning, sense, sessionbranch, sessions, subjects
from .agents import recipes
from .course import config
from .lesson import cards as lesson_cards, inbox, state as lesson_state, turns
from .runner import daemon, loop, service

USAGE = ("usage: board tutor [<subject>] [--session <id>] "
         "[--medium <medium>]")
HELP_LINE = ("commands: /mode teach|do  /help  /end   "
             "(anything else is your answer to the tutor)")


class Usage(ValueError):
    """A bad command line: exit 2 with the usage line."""


class Refusal(ValueError):
    """A request the session store refuses: exit 1 with the reason."""


def _err(msg):
    print(_terminal_text(msg), file=sys.stderr)


# ---------------------------------------------------------------------------
# command line and subjects
# ---------------------------------------------------------------------------
def _parse(args):
    """`(subject, session id, medium)` from `args`; Usage for a bad flag."""
    subject, sid, medium = None, None, None
    i = 0
    while i < len(args):
        word = args[i]
        if word == "--session" or word.startswith("--session="):
            if word == "--session":
                if i + 1 >= len(args):
                    raise Usage("--session needs a session id")
                sid = args[i + 1]
                i += 2
            else:
                sid = word.split("=", 1)[1]
                i += 1
            if not sid:
                raise Usage("--session needs a session id")
        elif word == "--medium" or word.startswith("--medium="):
            if word == "--medium":
                if i + 1 >= len(args):
                    raise Usage("--medium needs one of: %s"
                                % ", ".join(subjects.MEDIA_MEDIUMS))
                medium = args[i + 1]
                i += 2
            else:
                medium = word.split("=", 1)[1]
                i += 1
            if not medium:
                raise Usage("--medium needs one of: %s"
                            % ", ".join(subjects.MEDIA_MEDIUMS))
        elif word.startswith("-"):
            raise Usage("unknown option: %s" % word)
        else:
            if subject is not None:
                raise Usage("name one subject, not %r and %r"
                            % (subject, word))
            subject = word
            i += 1
    if medium is not None:
        if subject is None:
            raise Usage("--medium is only for creating a media subject")
        if subjects.clean_medium(medium) is None:
            raise Usage("--medium must be one of: %s"
                        % ", ".join(subjects.MEDIA_MEDIUMS))
    return subject, sid, medium


def _validate_subject(raw):
    """A subject argument as typed, refusing paths and traversal. Returns the
    trimmed name; `subjects` alone decides which subject it names."""
    said = str(raw or "").strip()
    if not said or "\0" in said or "\\" in said:
        raise Refusal("%r is not a subject name" % raw)
    if said.startswith(("/", "~")) or os.path.isabs(said):
        raise Refusal("%r is a path, not a subject name: use courses/<name>, "
                      "projects/<name> or media/<name>" % raw)
    said = said.rstrip("/")
    parts = said.split("/")
    if any(not p or p in (".", "..") for p in parts):
        raise Refusal("%r is not a subject name: no `..`, `.` or empty part"
                      % raw)
    if len(parts) > 2:
        raise Refusal("%r is not a subject name: use courses/<name>, "
                      "projects/<name> or media/<name>" % raw)
    if len(parts) == 2 and parts[0] not in dict(subjects.DIRS):
        raise Refusal("%r is not a subject name: use courses/<name>, "
                      "projects/<name> or media/<name>" % raw)
    if len(parts) == 1 and parts[0].startswith("."):
        raise Refusal("%r is not a subject name" % raw)
    return said


def _prefixed(name):
    """The `<parent>/<name>` parts when `name` is a fully qualified subject
    that `subjects.create` can make; else None."""
    parts = name.split("/")
    if len(parts) == 2 and parts[0] in dict(subjects.DIRS):
        return parts
    return None


def _find_subject(name, tree):
    """The subject `name` names in `tree` (`subjects.all` records), or None.
    A bare slug is accepted only when exactly one subject has it."""
    records = subjects.all(tree)
    raw = name.strip().rstrip("/")
    canon = subjects.canonical(raw, tree)
    tried = [raw] + ([canon] if canon != raw else [])
    for want in tried:
        if "/" in want:
            hits = [r for r in records if r["id"] == want]
        else:
            hits = [r for r in records if r["slug"] == want]
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            raise Refusal("subject %r is ambiguous here; name it as %s"
                          % (name, " or ".join(sorted(r["id"] for r in hits))))
    return None


def _precheck_new_subject(subject, medium, base):
    """Validate a subject argument before a new session is made, so a refusal
    leaves no orphan session behind. Checks what can be seen in `base`; the
    session branch is checked again by `_found_or_made`."""
    name = _validate_subject(subject)
    found = _find_subject(name, base)
    if found is not None:
        if medium is not None:
            raise Usage("--medium is only for creating a media subject")
        return name
    pref = _prefixed(name)
    if not pref:
        raise Refusal("no subject called %r: name one of courses/<name>, "
                      "projects/<name> or media/<name>" % subject)
    if pref[0] != "media" and medium is not None:
        raise Usage("--medium is only for creating a media subject")
    if pref[0] == "media" and medium is None:
        raise Refusal("a media subject needs a medium from: %s"
                      % ", ".join(subjects.MEDIA_MEDIUMS))
    slug = subjects.slugify(pref[1])
    if not slug:
        raise Refusal("%s: the name has no letter or digit to name a "
                      "directory by" % name)
    for one in subjects.all(base):
        if one["slug"].lower() == slug.lower():
            raise Refusal("%s already exists: a slug names one subject"
                          % one["id"])
    if os.path.lexists(os.path.join(base, pref[0], slug)):
        raise Refusal("%s/%s already exists" % (pref[0], slug))
    return name


def _found_or_made(subject, tree, medium):
    """`(record, made)` for `subject` in `tree`, creating a missing
    `<courses|projects|media>/<name>` through `subjects.create`."""
    name = _validate_subject(subject)
    found = _find_subject(name, tree)
    if found is not None:
        if medium is not None:
            raise Usage("--medium is only for creating a media subject")
        return found, False
    pref = _prefixed(name)
    if not pref:
        raise Refusal("no subject called %r: name one of courses/<name>, "
                      "projects/<name> or media/<name>, or a prefixed name "
                      "with --create" % subject)
    if medium is not None and pref[0] != "media":
        raise Usage("--medium is only for creating a media subject")
    try:
        made, ok, said = subjects.create(name, base=tree, medium=medium)
    except subjects.Refused as exc:
        raise Refusal(str(exc))
    except OSError as exc:
        raise Refusal("could not make %s: %s" % (name, exc))
    if not ok:
        raise Refusal("%s was not made: %s" % (name, said))
    return made, True


def _bind(sid, found, bound, tree, base):
    """Bind `sid` to `found` in its branch tree, refusing a move from another
    subject without force (`board bind --force` is the owner's way)."""
    if bound and bound != found["id"]:
        raise Refusal("this session is bound to %s; refusing to move it to "
                      "%s. Use `board bind %s --force --session %s` to move it."
                      % (bound, found["id"], found["id"], sid))
    if bound == found["id"]:
        return
    try:
        _rec, _changed = sessions.bind(sid, found["id"], base=tree)
    except sessions.Unconfirmed as exc:
        raise Refusal(str(exc))
    except (sessions.NoSession, sessions.Refused) as exc:
        raise Refusal(str(exc))


# ---------------------------------------------------------------------------
# terminal output of cards
# ---------------------------------------------------------------------------
def _terminal_text(text):
    """Card body as plain terminal display text: control characters (other
    than newline and tab) are dropped, so model text is never a terminal
    escape sequence. It is only ever printed, never executed or rendered."""
    said = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    return "".join(ch for ch in said
                   if ch in "\n\t"
                   or (ord(ch) >= 32 and not (127 <= ord(ch) <= 159)))


def _card_snapshot(cards_dir):
    """`{name: bytes}` for every card file in `cards_dir`."""
    out = {}
    try:
        names = sorted(os.listdir(cards_dir))
    except OSError:
        return out
    for name in names:
        if lesson_cards.PART_RE.match(name) or not lesson_cards.CARD_RE.match(name):
            continue
        path = os.path.join(cards_dir, name)
        try:
            with open(path, "rb") as fh:
                out[name] = fh.read()
        except OSError:
            continue
    return out


def _print_changed_cards(repo, before):
    """Print the body of every card created or changed since `before`,
    stripped of front matter and model reasoning."""
    after = _card_snapshot(repo.cards)
    for name in sorted(after):
        if before.get(name) == after[name]:
            continue
        raw = after[name].decode("utf-8", "replace")
        _meta, body = lesson_cards.parse_front_matter(raw)
        clean = reasoning.strip_reasoning(body, leading_only=True)
        if not clean.strip():
            clean = reasoning.strip_reasoning(body)
        clean = reasoning.card_body(clean)
        text = _terminal_text(clean).strip("\n")
        if not text.strip():
            continue
        sys.stdout.write("\n" + text.rstrip() + "\n")
        sys.stdout.flush()


# ---------------------------------------------------------------------------
# one turn, synchronously
# ---------------------------------------------------------------------------
def _repo(sid, base):
    repo = sessions.repo(sid, base, create=True)
    repo.surface = "terminal"
    return repo


def _mark_idle(live):
    try:
        daemon.agent_state(live, state="listening", turn_pid=None,
                           turn_cmd=None)
    except OSError:
        pass


def _on_start(ctx, holder=None):
    def started(proc):
        exe = os.path.basename(str((proc.args or [""])[0]))
        if holder is not None:
            holder["pid"], holder["cmd"] = proc.pid, exe
        try:
            daemon.agent_state(ctx.live, turn_pid=proc.pid, turn_cmd=exe)
        except OSError:
            pass
    return started


def _kill_turn(holder):
    if not holder or not holder.get("pid"):
        return
    try:
        service.kill_group(holder["pid"], holder.get("cmd"))
    except Exception:                                        # noqa: BLE001
        pass


def _owe(repo, message):
    try:
        daemon.agent_state(repo.live, owed=message or None)
    except OSError:
        pass


def _run_turn(base, sid, repo, message):
    """Run one turn on `message` in the branch worktree and print its card.
    `turn_pid` is recorded while the process runs and always cleared in
    `finally` (error, timeout or interrupt)."""
    before = _card_snapshot(repo.cards)
    ctx = None
    holder = {}
    got = {"owed": None, "error": None}
    repo.surface = "terminal"
    try:
        ctx = service.build_ctx(
            base, sid, repo,
            extra_env={"TUTORBOARD_SURFACE": "terminal"})
        ctx.repo.surface = "terminal"
        ctx.on_start = _on_start(ctx, holder)
        try:
            daemon.agent_state(ctx.live, pid=os.getpid(),
                               host=recipes.this_host(), agent=recipes.NAME)
        except OSError:
            pass
        got = loop.take_turn(ctx, message) or {}
    except KeyboardInterrupt:
        _kill_turn(holder)
        _mark_idle(repo.live)
        raise
    except Exception as exc:                                 # noqa: BLE001
        _owe(repo, message)
        got = {"owed": message, "error": str(exc)}
    finally:
        _mark_idle(repo.live)
        if ctx is not None and getattr(ctx, "log", None) is not None:
            try:
                ctx.log.close()
            except OSError:
                pass
    if got.get("error"):
        _err("turn failed: %s" % got["error"])
    _print_changed_cards(repo, before)
    return got


def _drive_turns(base, sid, repo, message):
    """Run one message's turn, and the `[unfinished]` wake the turn returns
    when it left a do-mode placeholder pending, as the runner does. A failed
    turn's owed message is left in agent.json for the next turn or End."""
    got = _run_turn(base, sid, repo, message)
    while got.get("owed") and got.get("error") is None:
        got = _run_turn(base, sid, repo, got["owed"])
    return got


def _collect_message(repo, fallback=""):
    """The message a turn answers: whatever the last turn left owed before
    anything new in the inbox, like `service.Runner._run`."""
    owed = daemon.owed_message(repo.live)
    text = ""
    if inbox.waiting(repo):
        def before(said):
            _owe(repo, "\n\n".join(x for x in (owed, said) if x))
        text, _taken = inbox.take(repo, before)
    return "\n\n".join(x for x in (owed, text) if x) or fallback


def _seed_line(repo):
    return ("[begin] This terminal coaching lesson has started. Open the "
            "session and pose one exercise and one question at a time for the "
            "student to answer in this terminal, following board/TEACHING.md. "
            + sense.session_sense(repo))


def _opening_turn(base, sid, repo):
    """The first turn of an empty session: a seed inbox line asking the tutor
    to open the lesson."""
    tid = turns.next_turn_id(repo)
    record = {
        "id": tid, "rev": turns.turn_revision(repo, tid), "kind": "text",
        "answers": None, "t": time.time(),
        "iso": time.strftime("%Y-%m-%d %H:%M:%S"),
        "from": "student", "text": "", "signal": "begin", "read": False,
    }
    turns.write_turn(repo, record)
    line = _seed_line(repo)
    os.makedirs(os.path.dirname(repo.messages_path), exist_ok=True)
    with open(repo.messages_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(dict(record, text=line)) + "\n")
    message = _collect_message(repo, line)
    return _drive_turns(base, sid, repo, message)


def _answer_turn(base, sid, text):
    """One typed student answer: a transcript turn, an inbox line that wakes,
    and exactly one synchronous turn."""
    repo = _repo(sid, base)
    text = str(text or "")[:8000]
    tid = turns.next_turn_id(repo)
    record = {
        "id": tid, "rev": turns.turn_revision(repo, tid), "kind": "text",
        "answers": turns.newest_question(repo), "t": time.time(),
        "iso": time.strftime("%Y-%m-%d %H:%M:%S"),
        "from": "student", "text": text, "signal": None, "read": False,
    }
    turns.write_turn(repo, record)
    os.makedirs(os.path.dirname(repo.messages_path), exist_ok=True)
    with open(repo.messages_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(dict(record, text=text)) + "\n")
    message = _collect_message(repo, text)
    return _drive_turns(base, sid, repo, message)


# ---------------------------------------------------------------------------
# End: the wrap-up turn, then commit, mark and finish (merge, push, delete)
# ---------------------------------------------------------------------------
def _run_wrap_up(base, sid, repo):
    """Run the End wrap-up turn with the same context as a lesson turn.
    Returns `(wrote, why)`; `turn_pid` is always cleared afterwards."""
    repo.surface = "terminal"
    ctx = None
    holder = {}
    try:
        ctx = service.build_ctx(
            base, sid, repo,
            extra_env={"TUTORBOARD_SURFACE": "terminal"})
        ctx.repo.surface = "terminal"
        ctx.on_start = _on_start(ctx, holder)
        try:
            daemon.agent_state(ctx.live, pid=os.getpid(),
                               host=recipes.this_host(), agent=recipes.NAME)
        except OSError:
            pass
        return loop.wrap_up(ctx)
    except KeyboardInterrupt:
        _kill_turn(holder)
        return False, "interrupted"
    except Exception as exc:                                 # noqa: BLE001
        return False, str(exc)
    finally:
        _mark_idle(repo.live)
        if ctx is not None and getattr(ctx, "log", None) is not None:
            try:
                ctx.log.close()
            except OSError:
                pass


def _keep_branch(sid):
    """Say the End failed and the branch is kept for a retry; returns 1."""
    print("branch %s kept; run `board tutor --session %s` and End again "
          "to retry" % (sessionbranch.branch_name(sid), sid))
    return 1


def _end(base, sid):
    """End the terminal session. Prints what happened and returns 0 only when
    the branch was merged and pushed (or there was none); a failed wrap-up,
    commit or finish keeps the branch and names the retry."""
    repo = _repo(sid, base)
    rec = sessions.get(sid, base) or {}
    end_said = ""
    end_ok = True
    try:
        # An answer the last turn left owed is answered before End closes the
        # session, never dropped by it.
        owed = daemon.owed_message(repo.live)
        if owed:
            got = _drive_turns(base, sid, repo, owed)
            if got.get("error"):
                _err("End: the owed turn did not go through")
                return _keep_branch(sid)
        taught = bool(rec.get("subject")) and bool(
            lesson_cards.newest(repo.cards)[0])
        if taught and not rec.get("wrapped"):
            wrote, why = _run_wrap_up(base, sid, repo)
            if not wrote:
                _err("wrap-up: %s" % (why or "the wrap-up did not write "
                                      "TUTOR.md"))
                return _keep_branch(sid)
            try:
                _rec, end_ok, end_said = sessions.end(sid, base=base,
                                                      final=False)
            except (sessions.NoSession, sessions.Refused, OSError) as exc:
                end_ok, end_said = False, str(exc)
            if not end_ok:
                _err("session commit: %s" % _terminal_text(
                    end_said or "the session could not be committed"))
                return _keep_branch(sid)
            try:
                sessions.mark_wrapped(sid, base=base)
            except (sessions.NoSession, OSError) as exc:
                _err("mark wrapped: %s" % _terminal_text(str(exc)))
                return _keep_branch(sid)
        elif (not rec.get("ended")) or (not rec.get("wrapped")):
            # An unbound or card-less session, or a reopened one: stage the
            # End commit and set `ended` before finish.
            try:
                _rec, end_ok, end_said = sessions.end(sid, base=base,
                                                      final=False)
            except (sessions.NoSession, sessions.Refused, OSError) as exc:
                end_ok, end_said = False, str(exc)
            if not end_ok:
                _err("session commit: %s" % _terminal_text(
                    end_said or "the session could not be committed"))
                return _keep_branch(sid)
    finally:
        _mark_idle(repo.live)
    try:
        rec, ok, said = sessions.finish(sid, base=base)
    except (sessions.NoSession, OSError) as exc:
        print(_terminal_text("End failed: %s" % exc))
        return _keep_branch(sid)
    push = lesson_state.load_push(repo) or {}
    if ok:
        print(_terminal_text("End: %s" % (said or "session ended")))
        return 0
    print(_terminal_text("End failed: %s" % (said or "the merge or push failed")))
    detail = str(push.get("detail") or "").strip()
    if detail and detail not in str(said or ""):
        print(_terminal_text(detail))
    return _keep_branch(sid)


# ---------------------------------------------------------------------------
# the interactive loop
# ---------------------------------------------------------------------------
def _readline():
    if sys.stdin.isatty():
        try:
            sys.stdout.write("> ")
            sys.stdout.flush()
        except OSError:
            pass
    return sys.stdin.readline()


def _mode_line(base, sid, arg):
    if arg not in config.MODES:
        print("usage: /mode teach|do")
        return
    try:
        repo = _repo(sid, base)
        mode, changed = session_mode.set_mode(repo, arg)
    except (ValueError, OSError) as exc:
        _err("mode: %s" % exc)
        return
    print("mode: %s%s" % (mode, " (changed)" if changed else " (already)"))


def _loop(base, sid):
    while True:
        try:
            line = _readline()
        except KeyboardInterrupt:
            print()
            return
        if line == "":
            return
        text = line.rstrip("\r\n")
        if not text.strip():
            continue
        word = text.strip()
        if word in ("/end", "/quit", "/exit"):
            return
        if word == "/help":
            print(HELP_LINE)
            continue
        if word == "/mode" or word.startswith("/mode "):
            parts = word.split()
            _mode_line(base, sid, parts[1] if len(parts) == 2 else "")
            continue
        try:
            got = _answer_turn(base, sid, text)
        except KeyboardInterrupt:
            print()
            return
        if got.get("owed") and got.get("error"):
            print("still owed: your next message or End will answer it")


def run(args):
    """`board tutor [<subject>] [--session <id>] [--medium <medium>]`."""
    try:
        subject, sid_arg, medium = _parse(list(args or []))
    except Usage as exc:
        _err("board tutor: %s\n%s" % (exc, USAGE))
        return 2
    base = subjects.root()

    if sid_arg is not None:
        if not isinstance(sid_arg, str) or not sessions.ID_RE.match(sid_arg):
            _err("board tutor: %r is not a session id\n%s"
                 % (sid_arg, USAGE))
            return 2
        sid = sid_arg
        rec = sessions.get(sid, base)
        if not rec:
            _err("board tutor: no session %r in %s" % (sid, sessions.store(base)))
            return 1
        if rec.get("ended"):
            try:
                sessions.reopen(sid, base)
            except (sessions.NoSession, sessions.Refused, OSError) as exc:
                _err("board tutor: could not reopen %s: %s" % (sid, exc))
                return 1
            rec = sessions.get(sid, base) or rec
        said = []
        try:
            got = sessions.open_session(sid, base, refresh=True,
                                        say=said.append)
        except (OSError, ValueError) as exc:
            got = None
            said.append(str(exc))
        for line in said:
            if line:
                _err(line)
        if got and not got.get("ok"):
            for line in got.get("warnings") or []:
                _err(line)
    else:
        if subject is not None:
            try:
                _precheck_new_subject(subject, medium, base)
            except Usage as exc:
                _err("board tutor: %s\n%s" % (exc, USAGE))
                return 2
            except (Refusal, ValueError, OSError) as exc:
                _err("board tutor: %s" % exc)
                return 1
        try:
            rec = sessions.new(base=base)
        except (sessions.Refused, OSError, ValueError) as exc:
            _err("board tutor: no session was made: %s" % exc)
            return 1
        sid = rec["id"]

    try:
        tree = sessionbranch.tree_root(sid, base)
    except (sessionbranch.Refused, OSError, ValueError) as exc:
        _err("board tutor: %s" % exc)
        return 1

    if subject is not None:
        try:
            rec = sessions.get(sid, base) or rec
            bound = subjects.canonical(rec.get("subject"), base) \
                if rec.get("subject") else None
            if bound:
                name = _validate_subject(subject)
                found = _find_subject(name, tree)
                if found is not None and medium is not None:
                    raise Usage("--medium is only for creating a media subject")
                if found is not None:
                    _bind(sid, found, bound, tree, base)
                else:
                    raise Refusal("this session is bound to %s; refusing to "
                                  "move it to %r without --force" % (bound,
                                                                      subject))
            else:
                found, _made = _found_or_made(subject, tree, medium)
                _bind(sid, found, None, tree, base)
            rec = sessions.get(sid, base) or rec
        except Usage as exc:
            _err("board tutor: %s\n%s" % (exc, USAGE))
            return 2
        except (Refusal, subjects.Refused, sessions.Refused,
                sessions.NoSession, ValueError, OSError) as exc:
            _err("board tutor: %s" % exc)
            return 1

    rec = sessions.get(sid, base) or rec
    repo = _repo(sid, base)
    print("session: %s" % sid)
    print("subject: %s" % (rec.get("subject") or "(unbound)"))
    print("mode: %s" % config.mode_of(rec))
    print("branch: session/%s" % sid)
    sys.stdout.flush()

    try:
        daemon.agent_state(repo.live, pid=os.getpid(),
                           host=recipes.this_host(),
                           cmd=os.path.basename(daemon.__file__),
                           agent=recipes.NAME, state="listening")
    except OSError:
        pass

    try:
        has_cards = bool(lesson_cards.newest(repo.cards)[0])
        turn_recs = turns.load_turns(repo)
        has_turns = bool(turn_recs)
        unstarted = has_turns and not has_cards and all(
            (r.get("signal") == "begin") for r in turn_recs)
        if not has_cards and (not has_turns or unstarted):
            try:
                _opening_turn(base, sid, repo)
            except KeyboardInterrupt:
                print()
        _loop(base, sid)
    finally:
        _mark_idle(repo.live)
    return _end(base, sid)


def cmd_tutor(args, live=None):
    """board tutor [<subject>] [--session <id>] [--medium <medium>]

    Teach in the terminal with the same stored session, subject RULES.md and
    TUTOR.md, teach/do mode, write-ups and host-local session/<id> branch as
    the board. With --session <id> it resumes that session (reopening it when
    ended); without it, a new session is made. A subject may be
    courses/<name>, projects/<name> or media/<name>, or a bare slug that
    names exactly one subject; a missing prefixed subject is made on the
    session branch, and a new media subject needs --medium. Inside the loop,
    /mode teach|do changes the stored mode, /help lists the commands, and
    /end or end-of-input runs End: the wrap-up updates TUTOR.md, the branch
    merges into main, main is pushed and the branch is deleted. No board
    server, browser, Tailscale, LaunchAgent, Azure or ai-config is needed.
    """
    try:
        return run(args)
    except Usage as exc:
        _err("board tutor: %s\n%s" % (exc, USAGE))
        return 2
    except (Refusal, sessions.NoSession, sessions.Refused,
            sessionbranch.Refused, subjects.Refused, OSError) as exc:
        _err("board tutor: %s" % exc)
        return 1


def main(argv=None):
    return cmd_tutor(sys.argv[1:] if argv is None else argv)
