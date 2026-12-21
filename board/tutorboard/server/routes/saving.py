"""Committing the lesson, and building its write-up.

Every route here is a SESSION route, served under `/s/<id>/` by that
session's Repo (`handler.UNPREFIXED` lists none of them):

    POST /push          session   commit and push the session's subject
    POST /hw/build      session   build the session's write-up
"""

import json

from . import NOT_MINE
from ...lesson import git


def post(h, repo, path):
    if path == "/push":
        try:
            payload = json.loads(h.read_body().decode("utf-8") or "{}")
        except Exception:
            payload = {}
        record = git.run_push(
            repo, (payload.get("message") or "").strip() or None,
            commit_memo=payload.get("include_memo") is True)
        git.invalidate_dirty()          # ask again now, not in eight seconds
        # Clear the end-of-session offer either way; a failure shows as a
        # banner with the reason rather than as a standing prompt.
        st = repo.state()
        if st.pop("finished", None) is not None:
            with open(repo.state_path, "w", encoding="utf-8") as fh:
                json.dump(st, fh, indent=2)
        h.hub.worker.dirty.set()
        return h.send_json(record)

    if path == "/hw/build":
        # The write-up compile, the same one `board writeup build` runs.
        try:
            rec = git.run_hw_build(repo)
        except Exception as e:                       # noqa: BLE001
            rec = {"ok": False, "detail": "build failed: %s" % e}
        git.invalidate_dirty()          # a new PDF is uncommitted; say so
        h.hub.worker.dirty.set()
        return h.send_json(rec)

    return NOT_MINE
