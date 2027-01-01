# AGENTS.md

Rules for any assistant working in Atlas. The rest is in [README.md](README.md),
[HANDOFF.md](HANDOFF.md) and [board/README.md](board/README.md). A board tutor turn follows
[board/TEACHING.md](board/TEACHING.md).

- **The repository is public.** A pushed commit is published and kept forever. Never commit a
  key, a session, a material or a machine's own path.
- **The public-repository guards stay in force on every host and fork.**
  `board/test/tracked.py`, `board/tutorboard/audit.py`, `.gitignore` and `.githooks/` are never
  weakened.
- **One brain per host.** Whoever runs a board runs every model turn and compile for their own
  clone and their own host, with their own git identity and their own DeepSeek key at the
  standard machine path (mode 600 on POSIX).
- **Friend hosts and forks.** A friend uses their own fork (`origin` is their fork and
  `upstream` the owner's repository) or the owner's repository when given write access, and
  works on a session branch the same way. Bringing `main` up to date includes `upstream` when
  present. Set up with
  `python3 board/bin/board setup` (stdlib Python, no bash-only step) or `board setup` once the
  CLI is linked. On Windows and Linux a friend needs no board server, iPad, Tailscale,
  LaunchAgent/launchd, Azure speech or Homebrew. The owner's Mac keeps `setup-mac.sh`, Homebrew,
  launchd, Tailscale and Azure as the owner host's convenience.
- **`ai-config` is optional everywhere.** A friend may place their own checkout there or none,
  and its absence is never a warning or a setup problem. The repository's own `AGENTS.md`,
  `README.md` and `board/TEACHING.md` are enough for their assistant.
- **Session branches.** A session is `sessions/<id>/` on the host-local branch
  `session/<id>`, named only from the validated id (`sessions.ID_RE`). `main` stays
  checked out and serves the live board. Opening a session brings `main` up to date,
  including `upstream` when present, and makes its branch; a session's commits stay on
  its branch and are never pushed. End runs the wrap-up, merges the branch into `main`,
  resolves conflicts keeping both sides, pushes `main`, and deletes the branch. Never
  stash, reset or force-push.
- **Terminal coaching.** `board tutor [<subject>] [--session <id>]` uses the same stored
  sessions, subject `RULES.md` and `TUTOR.md`, teach/do mode, write-ups and session branch
  as the board. The terminal is the card surface: one exercise and question at a time, the
  student types the answer, and the tutor grades and ladders. It needs no board server,
  browser, Tailscale, LaunchAgent, Azure or `ai-config`. Ending merges and pushes the
  branch as End does.
- **Commit named paths only,** with `bash board/scripts/save-and-push.sh "message" -- <paths>`
  or `board push "message" -- <paths>` (a tutor turn uses `board push`). Never `git add -A`,
  `git add .` or `git commit -a`, because the owner's main checkout carries uncommitted work.
  Never `git stash` or force-push.
- **Edit `board/` only in a worktree under `~/Developer/Atlas-wt/<item>` on the owner's Mac.**
  The owner's main checkout, `~/Developer/Atlas`, serves the iPad live, so a half-finished edit
  there breaks a lesson in progress. That is the owner host's workflow; a friend edits their own
  clone and may use a worktree the same way.
- **Remove a worktree as soon as it is merged or abandoned,** in any repository:
  `git worktree remove <path>`, delete its branch, and remove the parent directory
  (`~/Developer/Atlas-wt`) once it is empty. On the owner's Mac, upkeep also removes merged,
  clean worktrees idle for 24 hours; remove yours at once rather than leave them for it.
  Delete the scratch files and directories you made (clones, copies, test data, logs) as soon
  as the work is done with them.
- **Run `python3 board/test/run.py` and leave it green before merging board code.** On the
  owner's Mac, merge only when every `sessions/*/agent.json` has `turn_pid` null or absent and
  the owner is not mid-lesson.
- **Write up in the actual homework document.** An agreed answer is typeset into the sitting's
  real homework document, its chapter set or worksheet, in the turn it is agreed. Bind the
  sitting with `board writeup use <set>` first. Never leave the write-up in a
  `docs/<session>/writeup.tex` or a summary card.
- **Never read a credential,** not even to check that it exists:
  `~/.local/share/opencode/auth.json`, `keys.env` and any `*.env`, `~/.config/api-keys/`,
  `rclone.conf` and `~/.config/rclone`, `~/.config/media-syncer`, `backup-private/`, SSH keys,
  and plists that hold keys. upkeep's `key_sync` places the DeepSeek key; nothing else needs
  to see it.
- **DeepSeek through OpenCode is the AI.** Its one spec is `board/tutorboard/agents/recipes.py`.
  Add no provider, no fallback chain and no other assistant.
- **Take a repository root from `git rev-parse --show-toplevel`.** Never count `dirname`s.
