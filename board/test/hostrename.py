#!/usr/bin/env python3
"""A hostname change strands no live session: records under the same or a
related host stay attached while their board process is live, stale pids and
foreign hosts stay stale, and tick/attach/recover refresh the stored host
without queueing a turn."""

import atexit
import json
import os
import re
import shutil
import subprocess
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


_procs = []


def _spawn(argv):
    p = subprocess.Popen(argv, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    _procs.append(p)
    return p


atexit.register(lambda: [(p.kill(), p.wait()) for p in _procs])

board_pid = _spawn([sys.executable, "-c", "import time; time.sleep(120)",
                    "serve.py"]).pid
stranger_pid = _spawn([sys.executable, "-c",
                       "import time; time.sleep(120)"]).pid

box = tempfile.mkdtemp(prefix="tutor-hostrename-")
try:
    os.makedirs(os.path.join(box, "courses", "Demo"))
    with open(os.path.join(box, "courses", "Demo", "tutorboard.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"name": "Demo"}, fh)
    rec = sessions.new("rename", base=box)
    live = sessions.path(rec["id"], box)
    host = machine.node_name()
    host_base = re.sub(r"-\d+$", "", host)
    related = host + "-9" if host_base == host else host_base

    def write(rec_dict):
        with open(os.path.join(live, "agent.json"), "w", encoding="utf-8") as fh:
            json.dump(rec_dict, fh)

    daemon.agent_state(live, pid=board_pid, host=host, agent="deepseek",
                       state="listening", cmd="daemon.py")
    check("a record for the live board is attached under its own host",
          daemon.attached(daemon.agent_record_at(live), host))

    # Legacy real-shape record: no cmd, related old host, live board pid.
    write({"pid": board_pid, "host": related, "state": "listening"})
    before = os.path.getmtime(os.path.join(live, "agent.json"))
    seen = state.load_agent(course_repo.Repo(box, session=live))
    after = os.path.getmtime(os.path.join(live, "agent.json"))
    check("a legacy no-cmd record on a related old host is attached",
          daemon.attached(daemon.agent_record_at(live), host))
    check("load_agent reads a related-old-host record as listening",
          seen and seen["state"] == "listening")
    check("load_agent leaves agent.json untouched on read", before == after)

    old = {"pid": board_pid, "host": related, "state": "listening",
           "cmd": "daemon.py", "agent": "deepseek"}
    write(old)
    seen = state.load_agent(course_repo.Repo(box, session=live))
    check("the live board stays listening after a related host rename",
          seen and seen["state"] == "listening")

    write(dict(old, pid=999999))
    check("a dead pid under a related old host is stale",
          not daemon.attached(daemon.agent_record_at(live), host))

    write(dict(old, host=host, pid=stranger_pid))
    check("a same-host recycled unrelated live pid is stale",
          not daemon.attached(daemon.agent_record_at(live), host))

    write(dict(old, host="some-other-node"))
    check("a foreign dissimilar host with a live board pid is stale",
          not daemon.attached(daemon.agent_record_at(live), host))

    class Worker(object):
        dirty = threading.Event()

        def submit(self, jobs):
            pass

    repo = course_repo.Repo(box, session=live)
    board = hub.Hub(repo, Worker())

    write(dict(old, host="some-other-node"))
    board.tick()
    fresh = daemon.agent_record_at(live)
    check("a hub tick does not rewrite a foreign dissimilar host",
          fresh.get("host") == "some-other-node")

    write(dict(old, host=related))
    board.tick()
    fresh = daemon.agent_record_at(live)
    check("a hub tick refreshes a related old host to this machine",
          fresh.get("host") == host)
    check("a hub tick leaves the session with no turn queued",
          not (fresh.get("owed") or fresh.get("turn_pid")))

    write(dict(old, host=related))
    runner = service.Runner(box, concurrency=1)
    attached = runner.attach(live)
    fresh = daemon.agent_record_at(live)
    check("attach refreshes a related old host to this machine",
          fresh.get("host") == host and fresh.get("pid") == board_pid
          and attached is False)
    check("attach queues no turn", not runner.busy(rec["id"]))

    write(dict(old, host=related))
    before = time.time()
    queued = runner.recover()
    fresh = daemon.agent_record_at(live)
    check("recover refreshes a related old host without queueing",
          fresh.get("host") == host and not queued and not runner.busy(rec["id"]))

    # Attach claims a stale related-host record whose pid is a live unrelated
    # process: the board server itself takes the record over.
    write({"pid": stranger_pid, "host": related, "state": "listening"})
    claimed = runner.attach(live)
    fresh = daemon.agent_record_at(live)
    check("attach claims a related-host record with a live unrelated pid",
          claimed is True and fresh.get("pid") == os.getpid()
          and fresh.get("host") == host and fresh.get("state") == "listening")
finally:
    shutil.rmtree(box, ignore_errors=True)

print("%d FAILURES" % len(fails) if fails
      else "host rename keeps the live tutor attached")
sys.exit(1 if fails else 0)
