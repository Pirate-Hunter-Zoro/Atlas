#!/usr/bin/env python3
"""A hostname change strands no live session: the record written by this
machine's server stays attached under any host, stale pids and foreign pids
stay stale, and attach/recover refresh the stored host without queueing a
turn."""

import json
import os
import shutil
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BOARD = os.path.dirname(HERE)
sys.path.insert(0, BOARD)

os.environ.setdefault("BOARD_STATE_DIR", tempfile.mkdtemp(prefix="hostrename-state-"))
os.environ.setdefault("BOARD_NO_TAILNET", "1")

from tutorboard import machine, sessions                            # noqa: E402
from tutorboard.course import repo as course_repo                  # noqa: E402
from tutorboard.lesson import state                                # noqa: E402
from tutorboard.runner import daemon, service                      # noqa: E402
from tutorboard.server import hub                                  # noqa: E402

fails = []


def check(name, cond):
    if cond:
        print("ok   " + name)
    else:
        fails.append(name)
        print("FAIL " + name)


box = tempfile.mkdtemp(prefix="tutor-hostrename-")
try:
    os.makedirs(os.path.join(box, "courses", "Demo"))
    with open(os.path.join(box, "courses", "Demo", "tutorboard.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"name": "Demo"}, fh)
    rec = sessions.new("rename", base=box)
    live = sessions.path(rec["id"], box)
    host = machine.node_name()

    daemon.agent_state(live, pid=os.getpid(), host=host, agent="deepseek",
                       state="listening")
    check("a record for this server is attached under its own host",
          daemon.attached(daemon.agent_record_at(live), host))

    old = daemon.agent_record_at(live)
    old["host"] = "an-old-hostname"
    with open(os.path.join(live, "agent.json"), "w", encoding="utf-8") as fh:
        json.dump(old, fh)
    before = os.path.getmtime(os.path.join(live, "agent.json"))
    seen = state.load_agent(course_repo.Repo(box, session=live))
    after = os.path.getmtime(os.path.join(live, "agent.json"))
    check("the same live pid stays listening after a hostname change",
          seen and seen["state"] == "listening")
    check("load_agent leaves agent.json untouched on read", before == after)

    dead = dict(old, pid=999999)
    with open(os.path.join(live, "agent.json"), "w", encoding="utf-8") as fh:
        json.dump(dead, fh)
    check("a dead pid under an old host is stale",
          not daemon.attached(daemon.agent_record_at(live), host))

    foreign = dict(old, pid=1, host="some-other-node", cmd="not-a-board-process")
    with open(os.path.join(live, "agent.json"), "w", encoding="utf-8") as fh:
        json.dump(foreign, fh)
    check("a foreign host with a pid that is not the board is not attached",
          not daemon.attached(daemon.agent_record_at(live), host))

    class Worker(object):
        dirty = threading.Event()

        def submit(self, jobs):
            pass

    repo = course_repo.Repo(box, session=live)
    board = hub.Hub(repo, Worker())
    with open(os.path.join(live, "agent.json"), "w", encoding="utf-8") as fh:
        json.dump(dict(old, host="an-old-hostname"), fh)
    board.tick()
    fresh = daemon.agent_record_at(live)
    check("a hub tick refreshes a live record's stale host",
          fresh.get("host") == host)

    with open(os.path.join(live, "agent.json"), "w", encoding="utf-8") as fh:
        json.dump(dict(old, host="an-old-hostname"), fh)
    runner = service.Runner(box, concurrency=1)
    runner.attach(live)
    fresh = daemon.agent_record_at(live)
    check("attach refreshes a live record's stale host",
          fresh.get("host") == host and fresh.get("pid") == os.getpid())
    check("attach queues no turn", not runner.busy(rec["id"]))

    with open(os.path.join(live, "agent.json"), "w", encoding="utf-8") as fh:
        json.dump(dict(old, host="an-old-hostname", state="listening"), fh)
    before = time.time()
    queued = runner.recover()
    fresh = daemon.agent_record_at(live)
    check("recover refreshes a live record's stale host without queueing",
          fresh.get("host") == host and not queued and not runner.busy(rec["id"]))
finally:
    shutil.rmtree(box, ignore_errors=True)

print("%d FAILURES" % len(fails) if fails
      else "host rename keeps the live tutor attached")
sys.exit(1 if fails else 0)
