#!/usr/bin/env python3
"""The first turn of a session has to be possible from the device.

A maths board with no cards asks no question, so no answer is owed, so the slate
never opens -- and in maths there is deliberately no text box. That left the iPad
with no way to say anything at all until somebody typed in a terminal, which is
the one ceremony the launcher exists to abolish. `begin` is that first turn: a
signal, not a composer.

This drives the real HTTP handler, because what is being guarded is the whole
round trip -- the endpoint accepting the signal, the turn landing in the
transcript, and the inbox line being something a turn woken on it can actually
act on. That line IS the prompt.
"""

import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tutorboard import machine
from tutorboard.course import repo as course_repo
from tutorboard.lesson import notes
from tutorboard.lesson import state
from tutorboard.lesson import turns
from tutorboard.server import handler
from tutorboard.server import hub
from tutorboard.server import tikz
from http.server import ThreadingHTTPServer

fails = []


def check(name, cond):
    if cond:
        print("ok   " + name)
    else:
        fails.append(name)
        print("FAIL " + name)


tmp = tempfile.mkdtemp(prefix="tutor-begin-")
with open(os.path.join(tmp, "tutorboard.json"), "w", encoding="utf-8") as fh:
    json.dump({"name": "Test Course"}, fh)
repo = course_repo.Repo(tmp, os.path.join(tmp, "live"))

worker = tikz.TikzWorker(repo)
worker.start()
board = hub.Hub(repo, worker)
board.payload = json.dumps(board.build())

sock = socket.socket()
sock.bind(("127.0.0.1", 0))
port = sock.getsockname()[1]
sock.close()

httpd = ThreadingHTTPServer(("127.0.0.1", port), handler.Handler)
httpd.daemon_threads = True
httpd.repo = repo
httpd.hub = board
threading.Thread(target=httpd.serve_forever, daemon=True).start()

BASE = "http://127.0.0.1:%d" % port


def post(path, body):
    req = urllib.request.Request(BASE + path, method="POST",
                                 data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


try:
    # Nothing on the board at all: the state this exists for.
    check("the board starts with no cards",
          not [n for n in os.listdir(repo.cards) if n.endswith(".md")])

    status, body = post("/say", {"signal": "begin"})
    check("a bare 'begin' is accepted", status == 200 and body.get("ok") is True)

    sent = turns.load_turns(repo)
    check("it lands in the transcript as a turn", len(sent) == 1)
    check("and keeps its signal", sent and sent[0].get("signal") == "begin")
    check("it answers no card, because there is none",
          sent and not sent[0].get("answers"))

    with open(repo.messages_path, "r", encoding="utf-8") as fh:
        lines = [json.loads(l) for l in fh if l.strip()]
    check("it reaches the inbox, which is what a turn is handed", len(lines) == 1)
    text = lines[0].get("text", "") if lines else ""
    # The failure this guards: the inbox line used to be the bare tag "[begin] ",
    # and a headless assistant woken with that string has been told nothing.
    check("the inbox line names the signal", "[begin]" in text)
    check("and carries its meaning, because a tap has no sentence in it",
          "nothing on the board" in text and "first card" in text)
    check("the line is not just the tag", len(text.strip()) > len("[begin]") + 8)
    # Where to begin, not merely that somebody is waiting. The first real cold
    # start opened a course at chapter four because nothing said otherwise.
    check("with no label set it says so, and says not to guess",
          "carries no label of its own" in text and "Do not guess" in text)
    check("a course that is not a book is not given a fictional chapter one",
          "follows a book" not in text)
    # And it is told where to look instead: TUTOR.md's "Now", never the README.
    check("and is pointed at TUTOR.md rather than left to survey",
          "TUTOR.md" in text and "manufacture a curriculum" in text
          and "README.md" not in text)

    # An unread message is what a turn takes.
    check("it arrives unread", lines and lines[0].get("read") is False)

    # The signal vocabulary is closed. A typo must not become a new kind of turn.
    status, body = post("/say", {"signal": "commence"})
    check("an unknown signal is refused", status == 400 and body.get("ok") is False)

    # A typed answer is unchanged by the Done tab: free text, no signal.
    status, body = post("/say", {"text": "the append test passes",
                                 "answers": "0003"})
    check("a typed answer is still accepted", status == 200 and body.get("ok") is True)
    typed = [t for t in turns.load_turns(repo) if t.get("id") == body.get("turn")]
    check("as a text turn carrying no signal",
          typed and typed[0].get("kind") == "text"
          and typed[0].get("signal") is None
          and typed[0].get("text") == "the append test passes")

    # The board's Done tab sends exactly this: no text, the signal, and the
    # question it answers. One tap is a whole turn.
    status, body = post("/say", {"text": "", "signal": "done",
                                 "answers": "0001", "turn": None})
    check("the Done tab's payload is accepted",
          status == 200 and body.get("ok") is True)
    check("and the route answers with the turn it made",
          bool(body.get("turn")) and isinstance(body.get("rev"), int))
    done_turn = [t for t in turns.load_turns(repo)
                 if t.get("id") == body.get("turn")]
    check("it lands in the transcript as a text turn",
          done_turn and done_turn[0].get("kind") == "text")
    check("carrying the done signal and no free text",
          done_turn and done_turn[0].get("signal") == "done"
          and done_turn[0].get("text") == "")
    check("and records which question it answers",
          done_turn and done_turn[0].get("answers") == "0001")
    with open(repo.messages_path, "r", encoding="utf-8") as fh:
        lines = [json.loads(l) for l in fh if l.strip()]
    done_line = lines[-1].get("text", "") if lines else ""
    check("it reaches the inbox unread, which is what wakes the turn",
          lines and lines[-1].get("read") is False)
    check("and the line says what the tap means, because a tap has no sentence",
          done_line.startswith("[done]") and "ready for you to check" in done_line)

    # A Done tap is not an answer given, so it must not consume a draft that was
    # typed and saved for that question: only a typed send clears its own draft.
    status, _ = post("/text/save", {"question": "0002",
                                    "text": "nearly the whole argument"})
    check("a typed draft saves for the open question", status == 200)
    draft = os.path.join(repo.text, "0002.txt")
    check("and its file is there", os.path.exists(draft))
    status, _ = post("/say", {"text": "", "signal": "done", "answers": "0002"})
    check("a Done tap on that question is accepted", status == 200)
    check("and the saved draft survives the tap", os.path.exists(draft))
    with open(draft, "r", encoding="utf-8") as fh:
        check("with its words intact", fh.read() == "nearly the whole argument")
    check("and still appears in the drafts the board lists",
          notes.load_text_drafts(repo).get("0002") == "nearly the whole argument")

    # `answers` names a card, never a path. A value that is not an id is
    # refused before it can be joined onto the session's text directory.
    outside = os.path.abspath(os.path.join(repo.text, "../../x.txt"))
    with open(outside, "w", encoding="utf-8") as fh:
        fh.write("keep me")
    before = turns.load_turns(repo)
    status, body = post("/say", {"text": "", "signal": "done",
                                 "answers": "../../x"})
    check("a path-like answers value is refused",
          status == 400 and body.get("ok") is False)
    check("and no turn lands for it", len(turns.load_turns(repo)) == len(before))
    check("and the file it pointed at is untouched", os.path.exists(outside))

    # And the old bare form still works, for a cached app shell that offers it.
    status, _ = post("/say", {"signal": "done"})
    check("'done' still works", status == 200)
    with open(repo.messages_path, "r", encoding="utf-8") as fh:
        lines = [json.loads(l) for l in fh if l.strip()]
    check("a signal with no sentence always carries its meaning",
          "ready for you to check" in lines[-1].get("text", ""))

    # A course that carries a textbook still starts from what they ask for.
    # The textbook is a resource, not a syllabus: uploading one must not narrow
    # the topics, mandate the book's order, or name a chapter as the opening.
    with open(os.path.join(tmp, "chapters.tsv"), "w", encoding="utf-8") as fh:
        fh.write("# num\tfrom\tto\tslug\ttitle\n")
        fh.write("01\t1\t20\tch01-groups\tGroups, fields and vector spaces\n")
        fh.write("02\t21\t40\tch02-zorn\tThe axiom of choice\n")
        fh.write("04\t61\t80\tch04-ext\tField extensions\n")
    post("/say", {"signal": "begin"})
    with open(repo.messages_path, "r", encoding="utf-8") as fh:
        lines = [json.loads(l) for l in fh if l.strip()]
    text = lines[-1].get("text", "")
    check("a course with a textbook still takes what they ask for first",
          "What they ask for comes first" in text)
    check("and the textbook is offered as a resource, not a syllabus",
          "carries a textbook" in text and "does not decide the topics" in text)
    check("and the course is not ordered by the book",
          "where the book starts" not in text and "follows a book" not in text)
    check("and no chapter is named as a mandatory opening",
          not any(name in text for name in (
              "Groups, fields and vector spaces", "The axiom of choice",
              "Field extensions")))
    check("and it is still pointed at TUTOR.md rather than left to survey",
          "TUTOR.md" in text)

    # A labelled sitting names its own starting point.
    with open(repo.state_path, "w", encoding="utf-8") as fh:
        json.dump({"course": "Test Course", "session": "lecture",
                   "chapter": "Ch 1 — groups, fields and vector spaces"}, fh)
    post("/say", {"signal": "begin"})
    with open(repo.messages_path, "r", encoding="utf-8") as fh:
        lines = [json.loads(l) for l in fh if l.strip()]
    check("a labelled sitting tells the assistant where to start",
          "Ch 1" in lines[-1].get("text", "") and "Start there" in lines[-1].get("text", ""))

    # Declining a prompt is a turn like any other: recorded, and carrying enough
    # for the tutor to know not to press the point.
    status, _ = post("/say", {"signal": "skip", "answers": "0001"})
    check("'skip' is accepted", status == 200)
    sent = turns.load_turns(repo)
    check("a skip is a turn in the transcript",
          any(t.get("signal") == "skip" for t in sent))
    check("and it records which question it declined",
          [t for t in sent if t.get("signal") == "skip"][0].get("answers") == "0001")
    with open(repo.messages_path, "r", encoding="utf-8") as fh:
        lines = [json.loads(l) for l in fh if l.strip()]
    check("and tells the tutor to carry on rather than re-ask",
          "not writing this one" in lines[-1].get("text", "")
          and "carry on" in lines[-1].get("text", ""))

    # ...but a HOMEWORK sitting means something else by the same tap, and reading
    # it the lecture way is expensive: the problems are assigned, an unanswered
    # one is a lost mark, and the student tapping past it is choosing an order
    # rather than shortening the sheet. So the skip defers, and the line says
    # what is still owed -- read off the document, so it survives the two hours,
    # the restart and the different tutor between the skip and the return.
    def hw_set(pairs):
        """A problem set where `pairs` is (label, written)."""
        body = ["\\documentclass{article}", "\\begin{document}"]
        for label, written in pairs:
            body += ["\\begin{problem}{%s}" % label, "  A statement.",
                     "\\end{problem}",
                     "%% ===== SOLUTION %s =====" % label,
                     ("The argument." if written
                      else "%% TODO(mferguson): your work goes here."),
                     "%% ===== END SOLUTION %s =====" % label]
        body.append("\\end{document}")
        path = os.path.join(tmp, "homework", "hw01", "hw01.tex")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(body) + "\n")

    def skip_line():
        post("/say", {"signal": "skip", "answers": "0002"})
        with open(repo.messages_path, "r", encoding="utf-8") as fh:
            rows = [json.loads(l) for l in fh if l.strip()]
        return rows[-1].get("text", "")

    with open(repo.state_path, "w", encoding="utf-8") as fh:
        json.dump({"course": "Test Course", "session": "homework",
                   "chapter": "Homework 1", "hw": "homework/hw01/hw01.tex"}, fh)

    hw_set([("1", True), ("2", False), ("3", False)])
    text = skip_line()
    check("a skipped homework problem is deferred, not dropped",
          "still assigned" in text and "come back to it" in text)
    check("and the tutor is told what is still owed, in the sheet's order",
          "2, 3" in text)
    check("and which region the next agreed answer goes in",
          "goes in 2" in text)
    check("and that the document is written in the sheet's order, not theirs",
          "any order" in text and "sheet's order regardless" in text)
    check("and it is not the lecture reading, which would drop the problem",
          "Do not re-ask it" not in text)

    # The degenerate case the person asked about out loud: skip the only one
    # left and it comes straight back, because there is nothing to go on with.
    hw_set([("1", True), ("2", True), ("3", False)])
    text = skip_line()
    check("skipping the only problem left has it asked again, and says why",
          "ONLY problem left" in text and "ask it again" in text)
    check("and says plainly that this is not pressing them",
          "not pressing them" in text)

    with open(repo.state_path, "w", encoding="utf-8") as fh:
        json.dump({"course": "Test Course", "session": "lecture",
                   "chapter": "Ch 1 — groups, fields and vector spaces"}, fh)

    # The board's own view of who is attached. An interactive assistant is idle
    # for as long as the person is thinking, so judging it by a heartbeat is why
    # this indicator was never once green outside headless.
    import time as _time
    agent_path = os.path.join(repo.live, "agent.json")

    def write_agent(**kw):
        with open(agent_path, "w", encoding="utf-8") as fh:
            json.dump(kw, fh)

    import atexit as _atexit
    import subprocess as _subprocess
    _board = _subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(120)", "serve.py"],
        stdout=_subprocess.DEVNULL, stderr=_subprocess.DEVNULL)
    _atexit.register(lambda: (_board.kill(), _board.wait()))
    board_pid = _board.pid
    _other = _subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(120)"],
        stdout=_subprocess.DEVNULL, stderr=_subprocess.DEVNULL)
    _atexit.register(lambda: (_other.kill(), _other.wait()))
    other_pid = _other.pid

    # Ask the board what this machine is called, exactly as the code does. This
    # line used to derive it here with `socket.gethostname()`, and that is the
    # whole bug in miniature: the machine renamed itself from the network, the
    # test went on writing records under the old name, and the mismatch it was
    # meant to catch was the one thing it could not see.
    host = machine.node_name()
    write_agent(host=host, pid=board_pid, agent="deepseek", state="attached",
                mode="interactive", cmd=sys.executable,
                last_seen=_time.time() - 6000)
    st = state.load_agent(repo)
    check("the board sees an interactive assistant that has been idle for an hour",
          st and st["state"] == "attached")

    write_agent(host=host, pid=999999, agent="deepseek", state="attached",
                mode="interactive", cmd=sys.executable, last_seen=_time.time())
    st = state.load_agent(repo)
    check("and marks it stale once its process is gone",
          st and st["state"] == "stale")

    # The defect a person found on the device: the heartbeat is written at turn
    # boundaries, so a turn longer than the window reported a daemon busy
    # teaching as dead. A turn that reads a chapter and writes a card routinely
    # runs longer than two minutes.
    write_agent(host=host, pid=board_pid, agent="deepseek", state="working",
                turns=3, last_seen=_time.time() - 600)
    st = state.load_agent(repo)
    check("a daemon mid-turn is not called dead for being slow",
          st and st["state"] == "working")

    write_agent(host=host, pid=999999, agent="deepseek", state="working",
                turns=3, last_seen=_time.time())
    st = state.load_agent(repo)
    check("but a daemon whose process is gone is stale even mid-turn",
          st and st["state"] == "stale")

    write_agent(host="a-node-that-is-not-this-one", pid=board_pid, agent="deepseek",
                state="attached", mode="interactive", cmd=sys.executable,
                last_seen=_time.time())
    st = state.load_agent(repo)
    check("a record from another node is stale whatever its pid says",
          st and st["state"] == "stale")

    write_agent(host="a-node-that-is-not-this-one", pid=os.getpid(),
                agent="deepseek", state="attached", mode="interactive",
                cmd=sys.executable, last_seen=_time.time())
    st = state.load_agent(repo)
    check("a record from another node naming this process is stale",
          st and st["state"] == "stale")

    write_agent(host="a-node-that-is-not-this-one", pid=other_pid,
                agent="deepseek", state="attached", mode="interactive",
                cmd=sys.executable, last_seen=_time.time())
    st = state.load_agent(repo)
    check("a record from another node naming a live stranger pid is stale",
          st and st["state"] == "stale")
    os.remove(agent_path)

    # A signal sent WITH a sentence keeps the person's own words and does not get
    # the canned gloss appended.
    status, _ = post("/say", {"signal": "help", "text": "the lattice makes no sense"})
    with open(repo.messages_path, "r", encoding="utf-8") as fh:
        lines = [json.loads(l) for l in fh if l.strip()]
    last = lines[-1].get("text", "")
    check("a sentence of their own is left alone",
          "the lattice makes no sense" in last and "they are stuck" not in last)

    # A turn takes what is ALREADY unread, not only what arrives later: a begin
    # signal sent before anything was ready to read it is the whole cold start
    # this file is about. `inbox.take` is what the runner hands a turn.
    from tutorboard.lesson import inbox  # noqa: E402

    check("something is sitting unread before the turn takes it",
          inbox.waiting(repo))
    text, _taken = inbox.take(repo)
    check("and the turn is handed it, not an empty inbox",
          "the lattice makes no sense" in text)
    # Taking is what consumes a message, so the next turn is handed nothing.
    check("a taken message is not handed over again",
          inbox.take(repo)[0] == "" and not inbox.waiting(repo))

    # ---- a picture rides with the next message ----------------------------
    #
    # D21: an upload lands in the session's uploads/ with a line that wakes
    # nothing. The next turn reads it with whatever the student says next, and
    # the line names the file and its size, with the path under it.
    boundary = "----tutorboardtest"
    payload = (
        "--%s\r\n"
        'Content-Disposition: form-data; name="f0"; filename="exercises.png"\r\n'
        "Content-Type: image/png\r\n\r\n" % boundary
    ).encode("utf-8") + b"\x89PNG\r\n\x1a\n" + ("\r\n--%s--\r\n" % boundary).encode("utf-8")
    req = urllib.request.Request(
        BASE + "/upload", method="POST", data=payload,
        headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
    with urllib.request.urlopen(req, timeout=10) as r:
        up = json.loads(r.read().decode("utf-8"))
    check("a photograph can be handed over", up.get("ok") and up.get("saved"))
    check("and is on disk where the tutor can open it",
          up.get("saved") and os.path.exists(os.path.join(repo.uploads, up["saved"][0])))

    with open(repo.messages_path, "r", encoding="utf-8") as fh:
        notes = [json.loads(l) for l in fh if l.strip()]
    shot = [m for m in notes if m.get("files")]
    check("it reaches the inbox", len(shot) == 1)
    check("unread, and waking nothing by itself",
          shot and shot[0].get("read") is False and shot[0].get("wake") is False
          and not inbox.waiting(repo))
    shot_text = shot[0].get("text", "") if shot else ""
    check("the line names the file and its size",
          shot_text == "[uploaded] exercises.png (8 B)")
    text, _taken = inbox.take(repo)
    check("the next turn is handed it, with the path to open",
          "exercises.png" in text and os.path.join(repo.uploads, "exercises.png") in text)

    # And the tutor is TOLD that any of this happens.
    with open(os.path.join(ROOT, "TEACHING.md"), "r", encoding="utf-8") as fh:
        method = fh.read().lower()
    check("the method tells the tutor pictures arrive and must be opened",
          "uploaded" in method and "board see" in method)
    check("and that one must never sit unremarked",
          "unremarked" in method or "never let one sit" in method)

    # An ORDINARY autosave must answer. Every save the slate makes while somebody
    # is writing is `send: false`, and the send-only tail of the handler had been
    # de-indented out of its `if` -- so every one of them ran code that builds a
    # turn record, hit `record` before it was ever assigned, and killed the
    # connection without a response. From the iPad: the strokes reached disk (the
    # page file is written before the crash) and the board said `offline` anyway,
    # for ever, because the answer never came back. Reported as "it also keeps
    # failing to save". The real "saved" return underneath was unreachable.
    code, doc = post("/slate/save", {"page": 1, "w": 800, "h": 600,
                                     "strokes": [{"c": "#eee", "w": 2,
                                                  "pts": [[1, 1], [2, 2]]}]})
    check("an autosave answers instead of dropping the connection",
          code == 200 and doc.get("ok") is True)
    check("and says which page it saved", doc.get("page") == 1)
    check("without inventing a turn nobody sent",
          "turn" not in doc and not os.path.isdir(os.path.join(tmp, "live", "answers"))
          or not os.listdir(os.path.join(tmp, "live", "answers")))
    # And a save that IS a send still does the whole thing.
    code, doc = post("/slate/save", {"page": 1, "w": 800, "h": 600, "send": True,
                                     "strokes": [{"c": "#eee", "w": 2,
                                                  "pts": [[1, 1], [2, 2]]}]})
    check("and a send still starts a turn", code == 200 and bool(doc.get("turn")))

    # ---------------------------------------------------------------------
    # OPENING A SITTING FROM THE MAP IS ALSO THE INSTRUCTION TO BEGIN
    # ---------------------------------------------------------------------
    # Choosing "write the code for me" on the map says what somebody wants as
    # plainly as they are going to. Making them then find a second button on the
    # lesson behind it -- "ask the tutor to begin" -- is the ceremony this whole
    # tool exists to remove, and it was found the worst way, as a question:
    # "do I ask the tutor to begin?"
    before = len(turns.load_turns(repo))
    status, body = post("/session", {"session": "lecture"})
    check("a sitting opened without asking to start does not start one",
          status == 200 and body.get("begun") is False
          and len(turns.load_turns(repo)) == before)

    status, body = post("/mode", {"mode": "do"})
    status, body = post("/session", {"session": "lecture", "begin": True})
    check("and one opened WITH the ask starts the turn itself",
          status == 200 and body.get("begun") is True)
    sent = turns.load_turns(repo)
    check("which lands in the transcript like any other begin",
          sent and sent[-1].get("signal") == "begin")
    with open(repo.messages_path, "r", encoding="utf-8") as fh:
        last = [json.loads(l) for l in fh if l.strip()][-1]
    check("and reaches the inbox, which is what wakes a headless turn",
          "[begin]" in last.get("text", "") and last.get("read") is False)
    # In a headless turn that line IS the prompt, so it has to describe the
    # sitting that was just opened rather than the one being left.
    check("carrying what the sitting it just opened is",
          "DOING TURN" in last.get("text", ""))
finally:
    httpd.shutdown()
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("%d FAILURES" % len(fails) if fails
      else "the first turn can come from the device")
sys.exit(1 if fails else 0)
