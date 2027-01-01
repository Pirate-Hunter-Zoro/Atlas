"""The lesson: what is on the board, the session's mode, and the typed half
of the conversation.

Every route here is a SESSION route, served under `/s/<id>/` by that
session's Repo and nothing else (`handler.UNPREFIXED` lists none of them).

    GET  /events              session   the payload stream
    GET  /board.json          session   the payload, once
    GET  /cards?before=<n>    session   the 40 cards below card n, and their ink
    GET  /subject.json        session   the subject's sets
    POST /mode                session   teach or do, from now on
    POST /bind                session   bind the session to a subject, from its chip
    POST /problem             session   the write-up's problem on their screen
    POST /dismiss-finish      session   the end-of-session offer waved off
    POST /session             session   label the sitting: a lecture on a
                                        chapter, or a homework set
    POST /text/save           session   a typed answer's draft
    POST /say                 session   a typed turn, into the session's inbox
    POST /poke                session   rebuild the payload now; queue a turn
                                        when a line that wakes is waiting
    POST /send                session   send it to a subject: bind, and file its
                                        uploads; for an ended session, the
                                        wrap-up queued late
    POST /end                 session   End: `ended` set, and the wrap-up queued;
                                        with `subject`, sent there first; a
                                        canvas's only when it has cards
    POST /give                session   a canvas handed to the tutor whole: one
                                        waking `[canvas]` line, reopened first
                                        when it has ended
    GET  /canvas.pdf          session   a canvas's inked pages as a PDF
"""

import re
import time
import json
import os
import urllib.parse

from . import NOT_MINE
from ...course import homework
from .. import hub
from ... import gitops, sessionbranch
from ... import sessions
from ... import subjects
from ... import mode as session_mode
from ... import sense
from ...lesson import cards
from ...lesson import inbox
from ...lesson import state
from ...lesson import turns
from ...runner import service as runner


def get(h, repo, path):
    if path == "/events":
        return h.sse(h.hub)

    if path == "/board.json":
        return h.send_bytes(h.hub.payload.encode("utf-8"), "application/json")

    if path == "/cards":
        # Older cards on demand, below the payload's `hub.WINDOW`.
        want = urllib.parse.parse_qs(urllib.parse.urlparse(h.path or "").query)
        try:
            before = int((want.get("before") or [""])[0])
        except ValueError:
            return h.send_json({"ok": False, "error": "before=<card number>"},
                               status=400)
        return h.send_json(hub.older_cards(repo, getattr(h.hub, "worker", None),
                                           max(0, before)))

    if path == "/subject.json":
        return h.send_json(hub.subject_info(repo))

    if path == "/canvas.pdf":
        return _canvas_pdf(h, repo)

    return NOT_MINE


def _canvas_pdf(h, repo):
    """`GET /canvas.pdf`: the slate's inked pages as one PDF, vector ink on
    white pages (`burn.canvas_pdf`), as an attachment named for the session.
    404 when no page has ink."""
    import tempfile
    from ...course import burn
    from ...lesson import slate as lesson_slate
    if not getattr(repo, "stored", False):
        return h.send_json({"ok": False, "error": "a canvas is a session's"},
                           status=404)
    pages = lesson_slate.read_slate_pages(repo)
    fd, tmp = tempfile.mkstemp(prefix=".canvas-", suffix=".pdf", dir=repo.live)
    os.close(fd)
    try:
        if not burn.canvas_pdf(pages, tmp):
            return h.send_json({"ok": False, "error": "no page of this canvas "
                                "has ink yet"}, status=404)
        with open(tmp, "rb") as fh:
            data = fh.read()
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    title = (repo.state() or {}).get("title") or "canvas"
    name = (re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-") or "canvas") + ".pdf"
    return h.send_bytes(data, "application/pdf",
                        extra=("Content-Disposition", 'attachment; filename="%s"' % name))


def begin_turn(repo):
    """Ask the tutor to start: the tap was the instruction. Like `/say` for a
    begin signal: a transcript turn, an inbox line carrying `session_sense`
    (a bare "[begin]" tells a turn nothing), and a queued turn. Called only
    after the sitting is written."""
    tid = turns.next_turn_id(repo)
    record = {
        "id": tid, "rev": turns.turn_revision(repo, tid), "kind": "text",
        "answers": None,
        "t": time.time(),
        "iso": time.strftime("%Y-%m-%d %H:%M:%S"),
        "from": "student", "text": "", "signal": "begin", "read": False,
    }
    turns.write_turn(repo, record)
    line = "[begin] " + sense.SIGNAL_SENSE.get("begin", "") + " " \
        + sense.session_sense(repo)
    with open(repo.messages_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(dict(record, text=line)) + "\n")
    runner.wake(repo)
    return tid


def _begin(h, repo):
    """`POST /session {begin: true}`: write the begin turn and wake a turn."""
    return begin_turn(repo)


def _mode(h, repo):
    """`POST /mode {mode: teach|do}`: who writes the code, from now on.

    `mode.set_mode` writes session.json, one transcript turn and one inbox
    line, and archives nothing. The line is written read, so no turn is
    woken: the next turn's brief carries the new mode.
    """
    try:
        payload = json.loads(h.read_body().decode("utf-8") or "{}")
    except Exception:
        return h.send_json({"ok": False, "error": "bad json"}, status=400)
    try:
        mode, changed = session_mode.set_mode(repo, payload.get("mode"))
    except ValueError:
        return h.send_json({"ok": False, "error": "mode is teach or do"},
                           status=400)
    h.hub.worker.dirty.set()
    return h.send_json({"ok": True, "mode": mode, "changed": changed})


def _bind(h, repo):
    """`POST /bind {subject, force}`: bind this session from the header's
    chip. `sessions.bind` matches `subject` against existing subjects and
    appends a non-waking `[bind]` line. A move off a subject the session has
    left work in is a 409 with `confirm`, until `force` is true. The registry is asked again at once, so the
    next payload roots at the subject without a reload.
    """
    if not repo.stored:
        return h.send_json({"ok": False, "error": "not a session"}, status=404)
    try:
        payload = json.loads(h.read_body().decode("utf-8") or "{}")
    except Exception:
        return h.send_json({"ok": False, "error": "bad json"}, status=400)
    if not isinstance(payload, dict):
        return h.send_json({"ok": False, "error": "bad json"}, status=400)
    sid = os.path.basename(repo.live)
    base = repo.atlas
    try:
        rec, changed = sessions.bind(sid, str(payload.get("subject") or ""),
                                     base=base, force=payload.get("force") is True)
    except sessions.Unconfirmed as exc:
        # The chip asks the owner, then sends the same subject with `force`.
        return h.send_json({"ok": False, "error": str(exc), "confirm": True},
                           status=409)
    except sessions.Refused as exc:
        return h.send_json({"ok": False, "error": str(exc)}, status=400)
    except sessions.NoSession:
        return h.send_json({"ok": False, "error": "no such session"}, status=404)
    from ... import sessionbranch                       # local: a cycle
    ws = sessionbranch.workspace(sid, base)
    found = None
    if ws:
        found = subjects.find(rec["subject"], ws["root"])
    if not found:
        found = subjects.find(rec["subject"], base) or {}
    registry = getattr(h.server, "registry", None)
    if registry is not None:
        registry.get(sid)
    if changed:
        h.note("session %s bound to %s" % (sid, rec["subject"]))
    h.hub.worker.dirty.set()
    subject_out = {"id": rec["subject"],
                   "name": found.get("name") or rec["subject"],
                   "kind": found.get("kind") or ""}
    if found.get("kind") == "media":
        subject_out["medium"] = found.get("medium") or ""
    return h.send_json({"ok": True, "changed": changed, "subject": subject_out})


def _problem(h, repo):
    """`POST /problem {label}`: switch the problem on their screen to one of
    the pinned write-up's, or clear it with no label. session.json `problem`
    and a non-waking `[problem]` line; the next turn reads it. Setting the
    label already pinned writes nothing.
    """
    try:
        payload = json.loads(h.read_body().decode("utf-8") or "{}")
    except Exception:
        return h.send_json({"ok": False, "error": "bad json"}, status=400)
    if not isinstance(payload, dict):
        return h.send_json({"ok": False, "error": "bad json"}, status=400)
    label = str(payload.get("label") or "").strip() or None
    st = repo.state()
    found = homework.bound(repo.root, st)
    if label is not None:
        labels = [p["label"] for p in homework.problems(found["tex"])] if found else []
        if label not in labels:
            return h.send_json({"ok": False, "error": "no problem %s in the write-up"
                                % label}, status=400)
    if (st.get("problem") or None) == label:
        return h.send_json({"ok": True, "problem": label, "changed": False})
    repo.set_state(problem=label)
    text = ("[problem] They are now on problem %s of %s. Pose it if it is not "
            "posed yet." % (label, found["name"]) if label
            else "[problem] They cleared the problem on their screen.")
    sessions.quiet_line(repo.messages_path, text, "problem")
    h.hub.worker.dirty.set()
    return h.send_json({"ok": True, "problem": label, "changed": True})


def _session(h, repo):
    """`POST /session {session, chapter?, hw?, begin?}`: label the sitting, a
    lecture (optionally on a chapter) or a homework set, both looked up in
    what the subject has. Files nothing away and never changes the mode.
    """
    try:
        payload = json.loads(h.read_body().decode("utf-8") or "{}")
    except Exception:                                        # noqa: BLE001
        return h.send_json({"ok": False, "error": "bad json"}, status=400)
    kind = (payload.get("session") or "").strip().lower()
    if kind not in ("lecture", "homework"):
        return h.send_json({"ok": False, "error": "bad session"}, status=400)
    want = (payload.get("hw") or "").strip()
    chapter = (payload.get("chapter") or "").strip()
    if chapter and chapter not in [homework.chapter_label(c)
                                   for c in homework.chapters(repo.root)]:
        return h.send_json({"ok": False, "error": "no such chapter"},
                           status=400)
    chosen = None
    if kind == "homework" and want:
        chosen = dict((x["name"], x) for x in homework.sets(repo.root)).get(want)
        if not chosen:
            return h.send_json({"ok": False, "error": "no such set"}, status=400)
    change = {"session": kind, "finished": None, "hw": None, "problem": None,
              # Legacy sitting keys: a box, a thread, a rethink.
              "node": None, "thread": None, "rethink": None}
    if chapter:
        change["chapter"] = chapter
        change["opened"] = time.strftime("%Y-%m-%d %H:%M")
    if chosen:
        change["hw"] = chosen["rel"]
        change["chapter"] = chosen["name"]
    repo.set_state(**change)
    start = bool(payload.get("begin"))
    if start:
        _begin(h, repo)
    h.hub.worker.dirty.set()
    return h.send_json({"ok": True, "session": kind,
                        "hw": repo.state().get("hw"), "begun": start})


def post(h, repo, path):
    if path == "/mode":
        return _mode(h, repo)

    if path == "/bind":
        return _bind(h, repo)

    if path == "/problem":
        return _problem(h, repo)

    if path == "/dismiss-finish":
        st = repo.state()
        st.pop("finished", None)
        with open(repo.state_path, "w", encoding="utf-8") as fh:
            json.dump(st, fh, indent=2)
        h.hub.worker.dirty.set()
        return h.send_json({"ok": True})

    if path == "/session":
        return _session(h, repo)

    if path == "/text/save":
        # A typed draft per question, so writing and typing can alternate.
        try:
            payload = json.loads(h.read_body().decode("utf-8"))
        except Exception:
            return h.send_json({"ok": False, "error": "bad json"}, status=400)
        qid = str(payload.get("question") or "")
        if not re.match(r"^\d{1,4}$", qid):
            return h.send_json({"ok": False, "error": "bad question"}, status=400)
        text = payload.get("text") or ""
        stem = os.path.join(repo.text, qid + ".txt")
        if text.strip():
            with open(stem, "w", encoding="utf-8") as fh:
                fh.write(text)
        else:
            try:
                os.remove(stem)
            except OSError:
                pass
        h.hub.worker.dirty.set()
        return h.send_json({"ok": True, "question": qid})

    if path == "/say":
        try:
            payload = json.loads(h.read_body().decode("utf-8"))
        except Exception:
            return h.send_json({"ok": False, "error": "bad json"}, status=400)
        text = (payload.get("text") or "").strip()
        # Signals without a sentence: "begin" (the cold start, when there is
        # nothing to answer) and "skip". "done", "help" and "confused" are
        # still accepted, because a cached app shell may still offer them.
        signal = (payload.get("signal") or "").strip().lower() or None
        if signal not in (None, "done", "help", "confused", "begin", "skip"):
            return h.send_json({"ok": False, "error": "bad signal"}, status=400)
        if not text and not signal:
            return h.send_json({"ok": False, "error": "empty"}, status=400)

        # An answer id, never a path: matched against the same strict pattern
        # the typed drafts use, so '../../x' is refused rather than joined on.
        given = payload.get("answers")
        if given not in (None, ""):
            if not re.match(r"^\d{1,4}$", str(given)):
                return h.send_json({"ok": False, "error": "bad answers"}, status=400)
        else:
            given = None

        tid = payload.get("turn") or turns.next_turn_id(repo)
        rev = turns.turn_revision(repo, tid)
        record = {
            "id": tid, "rev": rev, "kind": "text",
            "answers": given or turns.newest_question(repo),
            "t": time.time(),
            "iso": time.strftime("%Y-%m-%d %H:%M:%S"),
            "from": payload.get("from") or "student",
            "text": text[:8000],
            "signal": signal,
            "read": False,
        }
        turns.write_turn(repo, record)
        # A typed draft became the answer, so it must not return to the next
        # prompt. A signal is a tap, not an answer: Done leaves the saved draft
        # where it was.
        a = record.get("answers")
        if a and not signal:
            try:
                os.remove(os.path.join(repo.text, str(a) + ".txt"))
            except OSError:
                pass
        # The inbox line is the turn's prompt, so a bare signal carries a
        # sentence.
        line = ("[%s] " % signal if signal else "") + text
        if signal and not text:
            line += (sense.skip_sense(repo) if signal == "skip"
                     else sense.SIGNAL_SENSE.get(signal, ""))
        if signal == "begin":
            # Where to begin, so the turn does not guess a chapter.
            line += " " + sense.session_sense(repo)
        with open(repo.messages_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(dict(record, text=line)) + "\n")
        # Queued on the runner, which answers it with a fresh turn.
        runner.wake(repo)
        h.hub.worker.dirty.set()
        return h.send_json({"ok": True, "turn": tid, "rev": rev})

    if path == "/poke":
        # Rebuild now; queue a waking line written outside this server.
        h.hub.worker.dirty.set()
        queued = bool(inbox.waiting(repo)) and runner.wake(repo)
        return h.send_json({"ok": True, "queued": bool(queued)})

    if path == "/send":
        return _send(h, repo)

    if path == "/end":
        return _end(h, repo)

    if path == "/give":
        return _give(h, repo)
    return NOT_MINE


def _give(h, repo):
    """`POST /give`: hand this canvas to the tutor whole (`sessions.give`):
    reopened first when it has ended -- so an ended session answers it --
    then one waking `[canvas]` line naming every inked page in order, and one
    turn queued. 400 for a session that is not a canvas or has no ink. The
    reply names the board to open."""
    if not repo.stored:
        return h.send_json({"ok": False, "error": "not a session"}, status=404)
    if _body(h) is None:
        return h.send_json({"ok": False, "error": "bad json"}, status=400)
    sid = os.path.basename(repo.live)
    base = repo.atlas
    if not (sessions.get(sid, base) or {}).get("ended"):
        # An open session with no branch gets one from local main before its
        # first write, so what the give call commits lands on session/<id>.
        # Outside git (a fixture or test Atlas root, no `main` branch): there
        # is no session branch to make, and `/give` answers as before.
        if gitops.git_here(base) and os.path.isdir(os.path.join(base, ".git")) \
                and gitops._git(base, "rev-parse", "--verify", "--quiet",
                                "refs/heads/main")[0] == 0:
            ws = sessionbranch.workspace(sid, base)
            if ws is None:
                try:
                    ws = sessionbranch.ensure(sid, base)
                except (OSError, ValueError):
                    ws = None
                if ws is None:
                    return h.send_json({"ok": False, "error": "session %s has "
                                        "no branch worktree, so its pages were "
                                        "not filed" % sid}, status=500)
    try:
        rec, pages = sessions.give(sid, base=base)
    except sessions.Refused as exc:
        return h.send_json({"ok": False, "error": str(exc)}, status=400)
    except sessions.NoSession:
        return h.send_json({"ok": False, "error": "no such session"}, status=404)
    queued = runner.wake(repo)
    h.note("canvas %s given to the tutor (%d pages)" % (sid, len(pages)))
    h.hub.worker.dirty.set()
    return h.send_json({"ok": True, "pages": len(pages), "queued": bool(queued),
                        "session": rec, "url": "/s/%s/board" % sid})


def _body(h):
    """The request's JSON object, `{}` for an empty body, or None."""
    try:
        payload = json.loads(h.read_body().decode("utf-8") or "{}")
    except Exception:                                        # noqa: BLE001
        return None
    return payload if isinstance(payload, dict) else None


def _sent(h, sid, base, subject, late):
    """Send session `sid` to `subject` (`sessions.send`, `late` as there),
    and ask the registry again so the hub roots at the subject. The reply
    keys, or None once the refusal is answered, with nothing changed."""
    try:
        rec, filed, refused = sessions.send(sid, subject, base=base, late=late)
    except sessions.Refused as exc:
        h.send_json({"ok": False, "error": str(exc)}, status=400)
        return None
    except sessions.NoSession:
        h.send_json({"ok": False, "error": "no such session"}, status=404)
        return None
    found = subjects.find(rec["subject"], base) or {}
    registry = getattr(h.server, "registry", None)
    if registry is not None:
        registry.get(sid)
    h.note("session %s sent to %s (%d filed, %d refused)"
           % (sid, rec["subject"], len(filed), len(refused)))
    sent = {"id": rec["subject"],
            "name": found.get("name") or rec["subject"],
            "kind": found.get("kind") or ""}
    if found.get("kind") == "media":
        sent["medium"] = found.get("medium") or ""
    return {"sent": sent, "filed": filed, "refused": refused}


def _elsewhere(h, rec, base, subject):
    """An ended session bound to a subject other than `subject`: True once
    the 409 that says where it went is answered, else False."""
    was = rec.get("subject")
    if not rec.get("ended") or not was:
        return False
    found = subjects.find(subject, base) if subject else None
    if found and found["id"] == was:
        return False
    h.send_json({"ok": False, "error": "this session has ended and was "
                 "sent to %s" % was}, status=409)
    return True


def _send(h, repo):
    """`POST /send {subject}`: send this session to a subject -- bound, and
    every upload left in `uploads/` filed into its `materials/`. Open, it
    stays open. Ended while bound to nothing, the wrap-up is queued late, so
    the session is written up there and `sessions.end` commits it. Filing,
    not talking to the tutor, so an ended session answers it
    (`handler.ENDED_REFUSES`); an ended one already sent elsewhere, or whose
    wrap-up is still queued or running (it may be choosing the subject
    itself), is 409."""
    if not repo.stored:
        return h.send_json({"ok": False, "error": "not a session"}, status=404)
    payload = _body(h)
    if payload is None:
        return h.send_json({"ok": False, "error": "bad json"}, status=400)
    sid = os.path.basename(repo.live)
    base = repo.atlas
    subject = str(payload.get("subject") or "")
    with sessions.held(sid, base):
        rec = sessions.get(sid, base) or {}
        if _elsewhere(h, rec, base, subject):
            return None
        ended = bool(rec.get("ended"))
        if ended and runner.RUNNER and runner.RUNNER.busy(sid):
            return h.send_json({"ok": False, "error": "this session's wrap-up "
                                "is running; send it once that is done"},
                               status=409)
        late = ended and not rec.get("subject")
        out = _sent(h, sid, base, subject, ended)
        if out is None:
            return None
        queued = late and bool(runner.RUNNER and runner.RUNNER.end(sid))
    h.hub.worker.dirty.set()
    out.update(ok=True, session=sessions.get(sid, base), wrapup=queued)
    return h.send_json(out)


def _end(h, repo):
    """`POST /end {subject?}`: End this session. With `subject`,
    it is sent there first (`_sent`): a refused send is 400 and the session
    stays open. `sessions.end` sets `ended` and commits the subject's
    TUTOR.md and the session's artifacts -- a canvas's filed pages among them
    (`sessions.file_canvas`); then the wrap-up turn is queued, the only thing
    that ever runs it. A canvas (`view: slate`) queues it only when a tutor
    has taught on it (it has cards): "End, keep the pages" and "keep it
    unfiled" end with no turn. A second End
    changes nothing but retries the commit; one naming another subject than
    an ended session's is 409."""
    if not repo.stored:
        return h.send_json({"ok": False, "error": "not a session"}, status=404)
    payload = _body(h)
    if payload is None:
        return h.send_json({"ok": False, "error": "bad json"}, status=400)
    sid = os.path.basename(repo.live)
    base = os.path.dirname(os.path.dirname(repo.live))
    subject = str(payload.get("subject") or "")
    sent = {}
    with sessions.held(sid, base):
        if subject:
            rec = sessions.get(sid, base) or {}
            if _elsewhere(h, rec, base, subject):
                return None
            sent = _sent(h, sid, base, subject, True)
            if sent is None:
                return None
        rec = sessions.get(sid, base) or {}
        canvas = rec.get("view") == "slate"
        already_wrapped = bool(rec.get("wrapped"))
        runner_here = runner.RUNNER
        busy = bool(runner_here and runner_here.busy(sid))
        queued = False
        committed, said = True, ""
        # The wrap-up that ran, or is running now, already ends the session:
        # a second End on an ended one changes nothing (no second commit, no
        # second turn). Otherwise End's first stage commits what the session
        # leaves on its branch (session/<id>); main receives nothing from it
        # until finish, after the wrap-up.
        first_stage = (not rec.get("ended")) or not already_wrapped
        try:
            if first_stage:
                rec, committed, said = sessions.end(sid, base=base, final=False)
            taught = canvas and bool(cards.newest(repo.cards)[0])
            if busy:
                # A turn of this session is running: the wrap-up after End
                # queues behind it (it finishes the branch itself), and a
                # wrapped session's finish waits for that queue to drain.
                # A card-less canvas has no wrap-up turn: `_wrap` finishes
                # its branch, so its End queues too (never dropped).
                if runner_here:
                    queued = bool(runner_here.end(
                        sid, force=bool(rec.get("sent_late"))))
                else:
                    # No runner here (CLI or a test): nothing will run the
                    # wrap-up, so finish the branch now (a card-less canvas or
                    # an unbound session has no wrap-up turn either way).
                    rec, _fin_ok, fin_said = sessions.finish(sid, base=base)
                    said = "\n".join(x for x in (said, fin_said) if x)
            elif rec.get("wrapped"):
                # The wrap-up ran (a clean End, or a failed merge, resolution
                # or push): finish again, retrying the merge and push.
                rec, _fin_ok, fin_said = sessions.finish(sid, base=base)
                said = "\n".join(x for x in (said, fin_said) if x)
            elif taught or not canvas:
                if runner_here:
                    queued = bool(runner_here.end(
                        sid, force=bool(rec.get("sent_late"))))
                else:
                    # No runner here (CLI or a test): End finalizes now.
                    rec, _fin_ok, fin_said = sessions.finish(sid, base=base)
                    said = "\n".join(x for x in (said, fin_said) if x)
            else:
                # A canvas with no cards: no wrap-up; merge and push now.
                rec, _fin_ok, fin_said = sessions.finish(sid, base=base)
                said = "\n".join(x for x in (said, fin_said) if x)
        except sessions.NoSession:
            return h.send_json({"ok": False, "error": "no such session"},
                               status=404)
    h.note("session %s ended (%s)" % (sid, said))
    h.hub.worker.dirty.set()
    # A failed merge, resolution or push is in push.json (`ok` False) and
    # reaches the board's health; End itself answered.
    out = {"ok": True, "session": rec, "committed": bool(committed),
           "detail": said, "wrapup": queued,
           "push": state.load_push(repo)}
    out.update(sent)
    return h.send_json(out)
