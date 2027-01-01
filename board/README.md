# Tutor-Board

A live tutoring board. A tutor turn writes lesson cards as files, and `serve.py` pushes them to
every browser holding the session open, typeset. Handwriting, typed answers and uploads come
back into an inbox that wakes the next turn. One brain per host: whoever runs a board runs
every model turn and compile for their own clone and their own host. The owner's MacBook Air is
the owner's host; a friend can run their own on Windows, Linux or macOS.

[TEACHING.md](TEACHING.md) is the method every turn follows in a course or project;
[COMPANION.md](COMPANION.md) is the media companion method for subjects under `media/`. The
repository's own [README](../README.md) has the hard constraints and machine setup.

## Processes

### On the owner's Mac

- **The board LaunchAgent**, label `tutor-board`, rendered from `scripts/launchd/tutor-board.plist`
  by `install.sh`. KeepAlive, an absolute interpreter path, ThrottleInterval 10. It runs one
  `serve.py` on port 8778, loopback only. `tailscale serve` publishes it over HTTPS once.
  upkeep (`upkeep/`, with Atlas's `upkeep.d/hook`) is the machine's job, not the board's; its
  `upkeep:` and `atlas:` lines, and the `tools:` lines from `tools.json` (`brewcare.py`), appear
  in `/sync.json` and `board doctor`.
  The LaunchAgent's PATH is `install.sh`'s `AGENT_PATH`, which ends in mise's shims.
- **The reachability guard**, label `tutor-reachability`, rendered from
  `scripts/launchd/tutor-reachability.plist` by `install.sh`. It runs `scripts/reachability.py`
  every 60 s: if the Tailscale daemon or backend is down it starts Tailscale.app, if
  `tailscale serve` does not expose the board's port it re-asserts
  `tailscale serve --bg --https=443 http://127.0.0.1:<port>`, and if the local `/health` is
  down it kickstarts `gui/<uid>/tutor-board`. It never runs `tailscale up` or signs in, and
  logs to `~/.local/state/tutor-board/reachability.log`. `scripts/reachability.py --once` does
  one check by hand; `BOARD_NO_TAILNET=1` makes it a logged no-op.
- **`serve.py`** serves every session at `/s/<id>/`, plus the unprefixed home, library and
  subject routes. `tutorboard/server/app.py` is the start. A session's Repo and Hub are made on
  first use and dropped after 10 idle minutes (`server/registry.py`). Its listen backlog is
  at least 128, because Tailscale's proxy opens over 40 connections at once for a
  service-worker install and the kernel resets every one past the backlog into a 502.
- **The hub** (`server/hub.py`) builds one payload per viewed session and pushes it over
  server-sent events: in full on connect, then as deltas. It reacts to file changes in the
  session directory and to routes marking it dirty. Each tick refreshes a live session's
  `agent.json` host to this machine's `machine.node_name()` when the hostname differs and the
  record is attached.
- **Session liveness.** `_hosts_related` in `runner/daemon.py` compares hosts by their first
  label, lowercased and with a trailing `-N` stripped (`machine._normal_node` drops the
  domain), so `name`, `name.local`, `name.tailnet.ts.net` and `name-9` relate while a
  dissimilar label does not. A record whose host is dissimilar to this machine is stale before
  any pid check. A record whose pid is this process's is attached only when this process's
  argv is a board script (a python running `serve.py`, `board` or `daemon.py`, or
  `TUTORBOARD_TURN=1`) or the command line is unreadable. Another pid is attached when it is
  alive and its readable command line is a board argv; where `ps` cannot read it, the live pid
  is accepted. A record with no pid is attached on a related host while `last_seen` is at most
  120 s old. The record's `cmd` is informational; `owned` refuses a dissimilar given host and
  otherwise follows `attached`. `hub.mark_host`, `Runner.attach` and `Runner.recover` refresh
  an attached record's host (and `cmd`) without queueing a turn; `Runner.attach` claims any
  unattached record (dead pid, recycled unrelated pid, or dissimilar host) for this server as
  `listening`. `state.load_agent` never writes.
- **The runner** (`runner/service.py`) takes every turn inside the server: one FIFO per
  session, at most 2 turns at once. A turn is one fresh DeepSeek process (`opencode run`) with
  cwd at the Atlas root and `TUTORBOARD_SESSION=<session dir>` and `TUTORBOARD_TURN=1`. A message is recorded as owed before the turn runs
  and re-queued at startup, so a restart loses no message.
- **The sync thread** (`sync.Sync`, only with `TUTORBOARD_SYNC=1`). Every 20 s one
  `git ls-remote origin` asks for `main` and `refs/heads/code/*`; bringing main up to date
  includes `upstream` when that remote exists. When main moved: a
  fast-forward pull, or, where HEAD (main tracking origin/main) is ahead too, a merge and a push
  of the sha checked (`gitops.merge_in`). The merge is tested with `git
  merge-tree --write-tree` and lands as a fast-forward, so git refuses any overlap with
  uncommitted, untracked or ignored work and no merge is ever left standing. While anything is
  staged it waits, and `pull.json` and the health say `skipped: staged changes`. It merges and
  pushes only commits the board made (`gitops.commit` lists them in `board-commits` in the git
  common directory): origin is public, so an unpushed commit of the owner's stops it with
  `skipped: unpushed commits of your own`. Every 5 min, when `ai-config/` is present, it also
  fast-forwards `ai-config`, which Atlas's pull never moves, and reruns its `scripts/install.sh`
  when that moved it (`gitops.sync_private`); `ai-config` is optional and its absence is never a
  problem. `sync.health` reads
  `pull.json`: a failed or skipped pull is a "not synced" line, served with the `brew:` and
  `tools:` lines at `GET /sync.json` (home's health) and alone in the payload's `sync` (the
  board's health strip).
- **The freshness thread** (only with `TUTORBOARD_FRESH=1`). Once committed board code differs
  from what the process loaded (`stamp.py`), or a brew upgrade moved its python, and no turn
  runs or waits, the server exits 0 and launchd starts it on the new code.

A server started by hand or by a test sets neither variable, so it never pulls the real origin.

### On a friend host

- **Cross-platform setup.** `python3 board/bin/board setup` (or `board setup` once the CLI is on
  the PATH) is the standard-library Python setup path for Windows, Linux and macOS. It needs no
  bash-only step, installs no LaunchAgent and needs no Homebrew, Tailscale or Azure. A second
  run changes nothing.
- **Optional `ai-config`.** A friend may place their own checkout at `ai-config/` or none. Its
  absence is never a warning or a setup problem.
- **Terminal coaching.** `board tutor [<subject>] [--session <id>]` runs a lesson interactively
  in a terminal on macOS, Linux or Windows, with no board server, browser, iPad, Tailscale,
  LaunchAgent, Azure speech or `ai-config`. It uses the same stored sessions, subject `RULES.md`
  and `TUTOR.md`, teach/do mode, write-ups and host-local session branch as the board.
- **Terminal-only setup.** Running `board setup` twice on a terminal-only host ends clean, and
  `board doctor --dry` and `board status` finish with zero problems when `ai-config`, Tailscale
  and Azure are absent.
- **Windows and Linux need no board server.** There they need no iPad, Tailscale,
  LaunchAgent/launchd, Azure speech or Homebrew; the repository works as a coding workspace, and a friend on the
  owner's repository works on a session branch the same way. The board, iPad and speech path is
  a macOS-side convenience.
- **Platform-conditional checks.** `board doctor --dry` and `board status` pass on a fresh host
  with no `ai-config` and no Tailscale login, including a Windows-like host. On Windows/Linux
  they never require launchd, Homebrew, Tailscale or Azure, and the tailnet check is skipped
  when there is no Tailscale login.
- **Loopback and the friend's own tailnet.** A friend's board runs loopback only, plus their own
  `tailscale serve` when they want it on their own tailnet; never Funnel, never a new login of
  its own. Two boards on one tailnet use distinct `--name` values and both open at their own
  addresses. No Tailscale is needed for loopback or a coding workflow.
- **Forks.** `origin` is the friend's fork and `upstream` the owner's repository. Bringing
  `main` up to date includes `upstream` when present, through `board pull` and the sync thread.
- **The owner's Mac stays the owner's.** launchd LaunchAgents, the reachability guard, machine
  upkeep, Tailscale and Azure speech are the owner host's convenience, not universal steps.

## Layout

| Path | What it holds |
| --- | --- |
| `serve.py` | the server entry |
| `bin/board` | the CLI a tutor turn and the owner use; `board help` lists every command |
| `tutorboard/server/` | app, handler, hub, registry, TikZ worker, `routes/` by family |
| `tutorboard/runner/` | the runner, one turn, its prompts (`prompts/*.md`) |
| `tutorboard/lesson/` | cards, inbox, slate, turns, uploads, the save |
| `tutorboard/course/` | a subject on disk: config, Repo, homework, library, reader pages, burn, book (the textbook index) |
| `tutorboard/agents/` | the DeepSeek recipe, usage and cost, `board doctor`, speech |
| `tutorboard/` (top level) | sessions, subjects, media (progress, guide and Story map store), mapbuild (Story map builder and chapter ask), blueprint (a project's components, parts and progress), blueprint_helpers (the transient ask and leave-sync helpers), artifacts, memo, mode, brief, sense, build, sync, code, gitops, audit |
| `web/` | home, board, slate, library, story and blueprint pages; reader; ink; `sw.js`; vendored KaTeX and math.js |
| `COMPANION.md` | the media companion method, selected by subject kind media |
| `tex/` | `board-macros.tex` (generated from `web/macros.js` by `tools/sync-macros.py`) and the write-up template |
| `scripts/` | install, ship, save-and-push, reachability |
| `test/` | one suite per file, run by `test/run.py` |

## Sessions

A session is `sessions/<YYYYMMDD-HHMMSS>/` under the Atlas root. It is host-local and ignored,
and the audit refuses any path under it.

`session.json` holds `id`, `title`, `subject` (a subject id or null), `mode` (teach or do),
`opened`, `ended`, `writeup`, `seen`, `code` (a coding session, or null), `view`
(`board`, or `slate` for a canvas) and `doc` (the document on the glass,
`{id, page, name, subject?}`, or null). A canvas also keeps `canvas` (where its pages are
filed) and `given`.

`sessions.url(rec, base)` is where a session in the Atlas `base` opens, always inside the
session. The server passes its own Atlas (`registry.atlas`), never the code's tree, and
`GET /sessions.json` lists each session after `sessions.resumed`, so `doc` and `url` agree:

- a canvas not yet given at `/s/<id>/slate`;
- a `doc` at `/s/<id>/board#/s/<id>/doc/<ident>[/p<n>]`, whatever subject it is in.
  A `doc` whose `subject` is not the session's (bound elsewhere since) is read, inked and
  `/seen` in that subject (`sessions.reading`): the board names it as
  `?subject=` (`docSubject` in board.js), and a request naming none takes the stored
  `doc`'s when the id is that one's. The subject must be an existing `courses/<X>`,
  `projects/<X>` or `media/<X>` (`sessions.subject_dir`) whose library holds the id; anything else is
  refused, and a `doc` naming one that is not opens the bare `/s/<id>/board`. `bind` stamps
  the old subject on a `doc` that names none. A session's own upload (`uploads-<name>`) is
  in no subject's library, so it gets no subject and is always the session's.
- With no `doc`, the newest `[filed] uploads/X.pdf -> <S>/<path>.pdf` line whose PDF is still
  in `<S>`'s library becomes `doc`, on its newest inked page (`sessions.resumed`). It is saved
  with that line's time as `filed_seen`, and only a newer line backfills again, so a document
  closed afterwards stays closed. `file` sets `filed_seen` when a document is open. A
  session whose backfill raises is logged and listed without a `doc`.

Beside it: `cards/`, `slate/`, `answers/`,
`turns.jsonl`, `inbox/messages.jsonl`, `uploads/`, `annotations/`, `agent.json`,
`cost.jsonl`, `agent.log`.

Each open session works on the host-local branch `session/<id>`, named only from the validated
id (`sessions.ID_RE`). The main checkout stays on `main` and never checks out a session branch.
Opening a session brings `main` up to date, including `upstream` when present, then creates or
reuses its branch; every commit a session causes lands on that branch, and session branches are
never pushed. Reopening reuses or recreates the branch from current `main`, and an existing open
session with no branch gets one on its next session-caused commit. The sync thread keeps syncing
only `main`.

- **New.** Home's "New session" opens `/s/<id>/board`, unbound, in teach mode.
- **Bind.** `board bind courses/<Name>` or the subject chip sets `subject` and appends a
  non-waking `[bind]` line. Nothing moves or restarts. `--create` makes the subject first;
  a media subject is `board bind media/<Name> --create --medium <medium>`. An unbound session
  is a generic lecture: its brief lists the subjects there are, and Make binds it through the
  chip's picker before it makes anything.
- **Send.** End on an unbound session opens the picker to send it: every course, project and
  media subject in the one picker order every picker keeps (Random lessons, `subjects.SCRATCH`,
  then Recent, Courses, Projects, Media), a filter, `+ new`, and "end without sending".
  `POST /end {subject}`
  runs `sessions.send` (bind, then file every upload into `materials/`) and ends it, one
  request at a time per session (`sessions.held`). Sending an unbound session sets its
  `sent_late`, so the wrap-up writes up the agreed answers (`prompts/wrapup-sent.md`) and
  then clears it. `POST /send` sends a session that ended unbound, and runs that wrap-up
  late; while a wrap-up is queued or running it is 409, and `/sessions.json` marks the
  session `wrapping`. A session that has left files, artifacts or a write-up in one
  subject is not sent to another.
- **Mode.** `board mode teach|do`, `POST /mode`, the terminal's `/mode teach|do`, or the tutor
  obeying "do it". Nothing infers do mode. A change is a non-waking line, so the next turn reads
  it.
- **Persist.** A session stays open until the owner taps End, twice when it is bound. End sets
  `ended`, commits the subject's `TUTOR.md` and the session's artifacts on the session's
  `session/<id>` branch, and records the result in `push.json` for the board's banner. Then the
  wrap-up brings `TUTOR.md` up to date with `board memo`, and End merges `session/<id>` into
  `main`, resolves conflicts keeping both sides, pushes `main` only after the merge (never
  forced, never past an unpushed commit of the owner's) and deletes the branch. For a media
  subject End commits its `guide.json`, `progress.json` and `map.json` with `TUTOR.md`. For a
  project subject End commits its `blueprint.json` with `TUTOR.md`. Any failure leaves `main`
  unchanged, keeps the branch, records the failure in `push.json` and the board's health, and a
  second End retries it.
- **The tutor's chip** in the header says whether DeepSeek is listening, working or gone. It
  chooses nothing: there is one assistant.
- **Reopen.** A coding step for an ended session reopens it; the session branch is reused or
  recreated from current `main`.
- **Delete.** A second tap moves the directory to `~/.local/share/tutor-board/trash/<stamp>/`,
  kept 30 days.

### Terminal coaching

`board tutor [<subject>] [--session <id>]` is the terminal path with no board server, browser,
iPad, Tailscale, LaunchAgent, Azure speech or `ai-config`. It resumes the stored session named
by `--session` or creates one, binds or creates the subject (with `--medium` for a new media
subject), and runs DeepSeek through OpenCode interactively on the session's branch.

The terminal is the card surface. The opening turn poses the first exercise; each answer runs
one turn synchronously and prints its card; the tutor grades and ladders one exercise and
question at a time under the same brief, method, subject `RULES.md`, `TUTOR.md`, teach/do mode
and write-up rules as the board. Model card text prints as untrusted display text and is never
executed. Inside the loop, `/mode teach|do` switches the stored mode, `/help` lists the
commands, and `/end` or end-of-input runs End: the wrap-up updates `TUTOR.md` with `board memo`,
merges `session/<id>` into `main`, resolves conflicts, pushes `main` and deletes the branch. A
terminal session is an ordinary stored session, so it can later open on a board.

**The inbox wakes turns.** A line in `inbox/messages.jsonl` is unread until a turn takes it.
A line written `"wake": false` (bind, mode, filing, upload) queues nothing, and the next turn
takes it with the rest.

**Every turn is cold.** The prompt carries the brief and the recap (`brief.py`), above the
turn's own words. The brief is the method from `sense.py`, the subject's `RULES.md` at
HEAD, its `TUTOR.md`, and what the owner did away from the board. A subject's `README.md` never
enters it. Courses and projects are taught from `board/TEACHING.md`; a media subject's brief
names kind media, its medium, its ordered positions and current one, its guide's path and read
command, the map's path and read command, and `board/COMPANION.md`. A project subject's
brief names kind project, its `blueprint.json` path, its current and next state when either
is recorded, and the `board blueprint list` read command. `board brief` and `board recap`
print the same text.

**Uploads** land in the session's `uploads/` with a non-waking line. The tutor files them into
the bound subject with `board file`, `materials/` by default, and their ink follows.

## Subjects

A subject is a directory directly under `courses/`, `projects/` or `media/` (`subjects.py`). Its
kind is its parent: course, project or media. No registry, no marker file.

- **`tutorboard.json`** holds `name`, `check` and optionally `speech` (`{lang, native, voice,
  auto}`, see *Speech*). A media subject also holds `medium`, one of manga, anime, book, film,
  show, game or other; missing or invalid is listed with its reason and refused by the media
  commands. `board init` writes one.
- **Create.** "+ course", "+ project", "+ new media", `board bind <id> --create`, or
  `board bind media/<Name> --create --medium <medium>` (`--medium` is required and validated).
  One commit makes the directory, `tutorboard.json` and a `TUTOR.md` skeleton. A media subject's
  name carries its medium, and an adaptation is a second subject (`media/Story-Manga` and
  `media/Story-Anime` share nothing).
- **Memory.** `RULES.md` is the owner's; the brief reads it at HEAD and flags a working-tree
  edit, and the pre-commit hook refuses it in a turn. `TUTOR.md` is the tutor's: sections
  "Where things are", "Now", "Open decisions", "Done recently", at most 800 words, written
  only by `board memo <section>`. The cap refuses rather than trims, because the brief carries
  the whole file. `TUTOR.md` commits on the owner's explicit push: `board memo` never commits,
  and a terminal `board push` whose only change is `TUTOR.md` commits nothing, while the board's
  save button and End commit it. A save with no message says `save: <changed files>`;
  `gitops.is_save` reads
  a save back only bare or under the subject's own prefix, so `board: ...` is work.
- **Delete** from the iPad needs the name typed. It is refused while an open session is bound
  to it or a coding session holds it.
  `GET /subject/delete?subject=<id>` answers the same question read-only: `why`
  (`open-session`, `coding` or empty), one `blocker` sentence naming every
  reason, and the open `sessions`. Tracked files leave by `git rm` in one local commit; the
  directory goes to the trash, whose path the reply names.
- **Rename.** A git rename moves the tracked files; run
  `bash board/scripts/move-residue.sh` to move the ignored ones (`textbook/`, readings, built
  PDFs) and remove the old directory. `subjects.LEGACY` maps an old session id and write-up
  path forward, and a `LEGACY` directory with no `tutorboard.json` is residue, not a subject.
- **Check.** `board check [<path>]` runs the subject's `check` from its root.
- **Project blueprint.** `board blueprint` commands and the Blueprint page's validated
  enter/leave helpers (enter, and the validated leave-sync delta apply) are the only writers of
  a project subject's tracked `blueprint.json`. The file holds `components` (id, name, kind,
  summary, status planned,
  active or done), `relations` (id, from, to, label, explanation) between two different
  components, `parts` (id, component, name, kind, summary, status) inside one component,
  `part_relations` (id, from, to, label, explanation) between two parts of the same component,
  `progress` (seq, component, text), `next` (`{component, text}` or null) and `current` (a
  component id or null). Subcommands are `list` (plain, or `--json` for the filtered store),
  `add-component`, `update-component`, `add-relation`, `update-relation`, `add-part`,
  `update-part`, `add-part-relation`, `add-progress`, `set-next` (`--clear` clears it),
  `set-overview` (`--what`, `--use`, `--flow`, `--output`), `enter` and `leave`.
  The optional `overview` object holds those four plain-text fields (each at most 800
  characters); every writer preserves it and `read_blueprint` returns it or null.
  An update changes only the fields it names and needs at least one. Ids
  match `[a-z0-9][a-z0-9-]{0,63}` and are unique in their namespace. Text is trimmed: name
  (80), kind (40), label (80) and next text (200) are single-line; summary (400), explanation
  (800) and progress text (400) are bounded multi-line. An unknown id, duplicate, self-link,
  cross-component part relation, bad status, over-cap or multi-line single-line value, unknown
  option or option-shaped value (`--status --done`) is refused; usage errors exit 2 and
  refusals exit 1, and a course or media subject is refused. Progress is append-only: the store
  assigns its strictly ascending `seq` and no command edits or drops an entry. Reads filter
  malformed rows out without raising, malformed top-level JSON is refused, and no reply carries
  a path. End commits `blueprint.json` with `TUTOR.md` and pushes; the brief reads it live.
- **Project helpers.** `blueprint_helpers.py` holds the two transient helpers the Blueprint
  page calls. Both use `oneshot.run(..., readonly=True)`, which adds `edit`, `write`, `patch`,
  `bash` and `webfetch` denies (with `skill`) to the DeepSeek config for that call only; the
  default recipe keeps its `skill` deny alone. Prompts stay at or under 50000 characters,
  below `oneshot.ARGV_PROMPT` (60000), so no prompt file is spilled into the project, and
  every project, blueprint, transcript and message string sits inside a delimited `DATA`
  section as JSON-escaped untrusted data, never instructions. Three routes serve the page,
  under `/s/<id>/` for a bound project or unprefixed with an exact `?subject=<id>`:
  `POST /blueprint/enter` (`{component}`), `POST /blueprint/ask`
  (`{component: id|null, messages}`), `POST /blueprint/leave`
  (`{component, transcript}`) and `POST /blueprint/start-tutor`
  (`{component}`: opens a bound session focused on that component and wakes its begin turn). Under `/s/<id>/` a session always uses its own bound project
  and `?subject=` cannot override it. An unknown, bare-slug,
  path or non-project subject is 404; a body over 256 KiB is 413 with the connection closed;
  bad JSON is 400. Bodies, transcripts, prompts and answers are never logged, stored or
  echoed, and no reply or error carries a path.
  - **Ask.** A request holds at most 60 messages of 4000 characters each and 30000 in
    total, with roles user and assistant and the last role user. With a component it answers
    about that component; with `null` or absent it answers about the whole project. A good
    reply is `{ok: true, answer}`; a model failure is 502 `{ok: false, error, retry: true}`
    with a short public reason, never raw stderr or a path. An ask writes nothing anywhere.
  - **Leave sync.** The request's component and transcript are validated; the transcript may
    be empty and need not end with a user message. Another component being current is 409.
    One sync runs per project at a time, and an overlapping call is 409 `retry: true`. The
    master helper answers one strict JSON object: an unknown top-level or item key, bad id,
    duplicate, other-component or self relation, bad status, unknown next component, missing
    `memo.where` beside `files_moved`, over-cap, newline or empty text, a section-heading line
    (`#` or `##`) in `memo.now` or `memo.where` (so model memo text cannot inject a heading
    into `TUTOR.md`), duplicate progress, or malformed JSON rejects the whole delta with 422
    `retry: true` and writes nothing. A
    model failure is 502 `retry: true` and also writes nothing. A valid delta is applied
    through the `blueprint` writers only, in order: `components`, `relations`, `parts` of the
    leaving component, `part_relations`, append-only `progress` with the store's `seq`,
    the leaving component's status, `next`, then `memo.now` into `TUTOR.md` `Now` and
    `memo.where` into `Where things are` through `memo.write`. A candidate `TUTOR.md` over
    800 words is refused with 422 and never trimmed. `files_moved` is data only and writes no
    file. A successful sync clears `current` when it names the leaving component, returns
    the new blueprint with compact `applied` counts, and never saves the transcript or raw
    answer. No card, turn, inbox line, session file, mode or runner wake is touched.
  - **Entering and leaving.** Every way into a component (a box, the next card, a
    `?component=` deep link) posts `/blueprint/enter`, which validates the id, sets `current`
    and returns the filtered doc; the enter response updates `current`, and a failed enter
    shows a notice while the page still renders. The breadcrumb, the component's "save
    progress" button, browser back, and the header home and project documents links from a
    component all post `/blueprint/leave` with that component's chat as `transcript` (`[]`
    when none). The page shows "saving progress...", applies the returned blueprint and
    returns to the master (or follows the tapped link) on success; on failure it stays in the
    component with the transcript still in memory and a Retry button, and changes no state.
    Chat lives only in browser memory, is scoped to one component or the whole project, and
    closes empty. Closing it, switching component or leaving discards the conversation at once.
- **Media progress.** `board progress <subject> "<position>"` appends one position the owner
  declared to a media subject's tracked `progress.json`; the positions stay in order and the
  last is current. It is append-only, with no edit or drop, and refuses a non-media subject,
  an empty or multi-line position, and any option flag. The tutor runs it only when the owner
  states where they are.
- **Media guide.** `board guide add|update|list <subject>` is the only writer of a media
  subject's tracked `guide.json`. Sections are fixed: Cast, Places and factions, Terms,
  Timeline, Open questions, Previously. An entry has `id`, `title`, `aliases`, `body`,
  `revealed_at` and `links`; ids match `[a-z0-9][a-z0-9-]*` and are unique across the guide,
  links must name another existing entry (never itself), and `revealed_at` must be a recorded
  position at or before current (omitted on add means current). `list` prints the entries up to
  current (`--json` prints the store); reads filter any entry ahead of current. End commits
  `guide.json`, `progress.json` and `map.json` with `TUTOR.md` and pushes.
- **Media map.** A media subject's tracked `map.json` is its Story map, written only by
  `board map`: `list` (plain readable detail, or `--json` for the store),
  `add-book`, `update-book`, `add-chapter`, `update-chapter`, `add-bullet`,
  `add-character`, `update-character` and `add-connection`. The store in
  `tutorboard/media.py` holds `books` in series order (each with `revealed_at` or
  null for a future placeholder), `chapters` in story order (each with its summary
  bullets), `characters` (id, name, aliases, `first_known` and chapter) and
  `connections` (id, two character ids, the as-of explanation, `first_known` and
  chapter; a later explanation is a new version with a new id). Every
  `revealed_at` and `first_known` is a recorded `progress.json` position. Only
  data up to the current position exists on disk; reads filter malformed,
  ahead, unresolved, duplicated and out-of-range entries defensively. Each
  chapter's inclusive as-of bound stops before the next chapter or the next
  reached book's start when strictly later, and equal points are allowed. Every
  writer refuses anything before its prerequisites, any point outside the
  chapter bound, reached-book or chapter ordering violations, and any edit
  whose normalized result drops earlier books, chapters, bullets, characters
  or connections. The brief names the map path, book count and `board map list`
  command; `sense.py` carries the map rule to turns. End commits `map.json` with
  `guide.json`, `progress.json` and `TUTOR.md`.
  `tutorboard/mapbuild.py` runs the progress widget's build and the chapter ask.
  Its transient status is `<subject>/live/map-build.json`, under the ignored
  `live/`, with only HTTP-safe fields (`state`, `book`, `event`,
  `clarification`, `message`, `question`, `error`, `progress`, `position`,
  `pid`, `started_at`, `updated_at`). States are `idle`, `locating`, `building`,
  `building map`, `done`, `failed` and `needs_clarification`; an active state
  whose pid is gone reads as a retryable `failed`. `start_build` validates the
  media subject, root and inputs, claims the subject with a lock and busy set,
  and starts one daemon thread; it returns false when a build is live. Its one AI
  seam is `run_ai`, which calls `agents/oneshot.py` through OpenCode; the live
  path uses real OpenCode web search inside the spoiler boundary, and tests stub
  it by monkeypatching `run_ai` or a fake `TUTORBOARD_OPENCODE`. The prompt
  locates the stated book and event with web search only inside the boundary,
  never asks for a chapter number, and returns strict JSON. An ambiguous result
  becomes `needs_clarification` with one question about the event or book; a
  clarification submission resumes. A located position is appended with
  `board progress` only when it differs from current, then the plan is applied
  through `board map` commands run as a subprocess of this Python and the board
  CLI, never a shell, with option-like data neutralized. Existing ids are kept
  and a changed connection explanation gets a new version id. Failure records an
  error for retry, and a reload reads the persisted status. The chapter ask
  (`ask_chapter`) clamps to the tapped chapter's view: it refuses ahead-of-
  chapter terms deterministically with the refusal shape before any AI call,
  embeds only that chapter's graph, summary and scoped guide in a
  boundary-stating prompt, refuses an answer naming anything past the chapter,
  and writes nothing — no card, turn, guide, map, progress, session state or
  log — and wakes no runner.
- **Story routes.** `GET /map.json?subject=<id>` answers `{ok, subject{id, name,
  slug, medium, positions, current}, books}` with finished, current and future
  books; every reached book carries its chapters, summary bullets and as-of
  graph. `GET /map/build.json` answers `{ok, build}`. `POST /map/build` takes
  `{book, event, clarification?}` and answers `{ok, started}` or 409 when a
  build is already running. `POST /map/ask` takes `{chapter, question,
  history?}` and answers `{ok, refused, answer}`. Each resolves the subject by
  exact id, or the bound subject under `/s/<id>/` ignoring `?subject=`, and
  leaks no paths.
- **Media method and write-up.** A media subject's turns follow `board/COMPANION.md`, not
  `TEACHING.md`: the spoiler boundary is the current position, web search is allowed only for
  facts at or before the current position (never for recaps beyond it), cross-medium knowledge
  is banned, the guide is kept to the current position, and the Story map is built and advanced
  only with `board map`. A media subject refuses
  `board writeup` and `board build` as a project does, and builds no LaTeX or PDF; its guide is
  its own Story page.
- **Tools.** `board tools add brew|cask|mise <name>` writes one line to the subject's or the
  root's `Brewfile` or `mise.toml` (`toolplan.declare`), commits and pushes it, and installs
  only that: `brew bundle install --no-upgrade` on `Brewfile.all`, or
  `mise install --locked -- <name>` in its directory. It never runs `upkeep run`, because a
  brew upgrade can replace the board's python mid-lesson. brew bundle runs `Brewfile.all` as
  Ruby, and mise runs a `mise.toml`'s hooks, so the tutor's text is checked first:
  - a brew or cask name matches `^[a-z0-9][a-z0-9+._@-]*$`. A tap, or an
    `owner/repo/<name>`, needs its `owner/repo` in the root's `Brewfile.taps`;
  - `--why` becomes one comment line with no quote, backslash or line break;
  - a mise name is a bare key or `<backend>:<package>` (npm, pipx, cargo, go, gem, aqua,
    ubi, github, gitlab, spm, dotnet), written as a quoted key. Its version is plain;
  - every config mise reads in the target and above it up to the Atlas root (`mise.toml`,
    `.mise.toml`, `mise.local.toml`, `.tool-versions`, `.config/mise/conf.d/`, ...;
    `toolplan.mise_configs`) must be plain `[tools]` versions, line by line
    (`toolplan.mise_text_problem`, `toolplan.tool_versions_problem`). Another table
    (`[env]`, `[hooks]`, `[tasks]`), a top-level key, a tool option but `version` and `os`
    (a `postinstall`, an `install_env`), a dotted key, a multi-line value, or a string with
    a brace, `%`, `#`, `$`, a paren or a quote refuses the pin, and the owner edits it by
    hand. mise renders every string as a tera template, so `{{ exec(...) }}` would run;
  - mise runs in `toolplan.mise_env`: it trusts only those files, for that run, reads no
    config above the Atlas root (`MISE_CEILING_PATHS`), and has `MISE_YES=0`, because `yes`
    answers mise's trust prompt for a config nobody checked. Nothing runs `mise trust`:
    mise trusts a path, and upkeep's hourly pull changes what is behind it.

  Setup and the upkeep hook check the same chain (`toolplan.mise_chain_problem`) in every
  directory before any mise run there, through `toolplan mise-run` in setup. A refused
  directory is skipped and reported: a `REFUSED` line from setup, `tool:mise:<dir>` from the
  hook. The hook's `mise prune --yes` reads every config mise tracks, so it trusts the
  checked chains only and is skipped, as `tool:mise-prune`, while a refusal stands or mise
  tracks an Atlas config no check passed.

  `Brewfile.all` takes only bare `tap "x"`, `brew "x"` and `cask "x"` lines, rebuilt from the
  checked name (`toolplan.checked`). Any other line, hand-written or not, is left out, printed
  by `toolplan union`, and kept in `tools.json` `refused_brew`; so is a Brewfile that is not
  UTF-8, as one `(the whole file)` line.
- **Textbook.** A course's one PDF in `textbook/` is indexed by `board textbook ingest`
  (`course/book.py`) into the ignored `textbook/index.json`. Chapters and sections come from the
  PDF outline; printed page numbers, as runs of constant offset, and exercises come from the
  page text, with any page under 40 characters OCR'd by `gs`. `chapters.tsv` is written only
  where absent; otherwise it is diffed, and rewritten only with `--write`. `board textbook find`
  resolves a reference or says "not indexed". From the iPad, the course maker's textbook field
  or the library's "Add the textbook" posts `/s/<id>/textbook`, which indexes on one thread and
  wakes the session with a `[textbook]` line.

## Artifacts and documents

An **artifact** is a directory holding `doc.json` = {title, source, sessions, asked_at}
(`artifacts.py`). Its type comes from the source's extension: a `.tex` is an article (a course
write-up), a `.md` is Markdown (a canvas note or a project's documentation); its status
(writing, done, failed) comes from mtimes. New ones live at `<subject>/docs/<slug>/`. An
existing tree gets a `doc.json` written in place, so its ids hold.

- **Build.** `board build <file>` is the only compiler, and it takes a `.tex`: pdflatex
  beside the source, twice and a third time when the log asks. Markdown is never built.
  Built PDFs are ignored; one already tracked stays tracked, and End commits it rebuilt.
- **Write-ups.** In teach mode every agreed answer goes in with `board writeup add`, and the
  PDF is rebuilt. Every build writes two PDFs from the one source: an accessible reading copy
  (`hw.json` `pdf`) and a formal turn-in copy (`hw.json` `formal_pdf`). Both are always
  produced, and both are viewable and downloadable from the board banner (`homework` and
  `homework-formal`) and from the library (the turn-in copy is listed as an alternate of the
  same document). A course's assigned set is the same artifact, written in place
  (`board writeup use hw04`). `board writeup pose <label>` comes first: it writes a missing
  statement and pins session.json `problem`, the problem on their screen; the panel switches
  it with `POST /problem`. The payload's `problem` is that problem's statement as a card and
  its givens, the named matrices and tuples with math.js text (`tutorboard/course/givens.py`),
  read from the pinned set alone and cached on its mtime. On the board `web/problem.js` draws
  it as `#probbar` in the chrome: the label opens the whole statement (`#probpanel`, fixed,
  outside the sticky chrome), a picker switches problems, and each given's chip goes to the
  calculator (`Calc.enter`), into the typed answer, onto the clipboard as TeX, or onto the
  writing surface: a page's `objects` (`{id, kind: 'tex', tex, fig, x, y, w, h}`) are the
  given typeset as `server/tikz.py`'s kind-`latex` figure, drawn under the ink and in the
  sent PNG, moved by the lasso, rubbed out whole and undone like ink. Where an SVG would
  taint the canvas the slate draws the figure's dvipng PNG instead.
- **Project documentation is Markdown; media has its Story.** A project holds no write-up, no
  LaTeX and no PDF: it documents itself in `README.md` and its other `.md` files, and its
  components, parts and progress live in `blueprint.json`, drawn on its Blueprint page. A media
  subject likewise holds no write-up and builds no LaTeX or PDF. The library never lists
  anything under `projects/*/docs` or `media/*/docs`, and neither shows a current write-up.
- **Reader.** One reader (`web/reader.js`) shows every PDF as page pictures drawn on the host.
  Its pen draws on the page and saves the ink under `<subject>/.ink/`, keyed by the document.
  Ink drawn on an earlier build is flagged.
  One placed in a shared directory commits only its own files (`artifacts.kept`), never its
  neighbours.
- **Ink** is one kind. Card ink lives in the session; document ink lives in
  `<subject>/.ink/`, keyed `doc/<id>/p<n>`. Both are ignored.
- **Materials** are third-party or uploaded files in `<subject>/materials/`, ignored, readable
  and inkable.
- **Canvas.** A session in slate view, written on with no tutor: `api.sendable(false)` takes
  away Send and Live. Every bind ("Save to…", `/bind`) and every End files its inked pages
  (`sessions.file_canvas`) as `<subject>/docs/<slug>/handwritten/page-NN.png`, beside a
  `notes.md` with one image link per page and a `doc.json` naming the session; End commits the
  directory. End offers "End, keep the pages" (no turn) and, unbound, "Keep it unfiled" (no
  turn, nothing committed): `POST /end {subject?}`, and a taught canvas still gets its wrap-up.
  "Give to the tutor" (`POST /give`, on the canvas and its home rows) reopens an ended canvas
  and writes one waking `[canvas]` line naming every inked page: one turn. `GET
  /s/<id>/canvas.pdf` draws the pages as vector ink (`burn.canvas_pdf`); the menu also keeps
  the page in hand as a PNG.
- **Annotate a PDF.** From the iPad's Files, from an address (`POST /s/<id>/fetch {url}`: http
  or https only, a body starting `%PDF-`, at most 1 GB), or from a local path (`board open
  <file.pdf> [--subject <id>]`, which copies it into a new session and prints the URL). Home's
  sheet preselects Random lessons. Ink it; the ink is kept in the subject the document is in.
  Filing the upload re-keys its ink.

## The web client

- **Home** (`/`, `web/home.js`): open sessions, New session with New canvas beside it,
  notices, a search, courses, projects and media most recently used first (each row
  can be deleted), the newest ten past sessions (an unbound one can be sent to a subject, a
  canvas given to the tutor), the Annotate a PDF action,
  the sync health, settings. A media row shows its title, medium, current position and recent
  use and opens its Story page; the search also finds a guide entry by title or alias in any
  media subject and opens it at that entry. A project row shows its next step or current
  component when one is recorded (from `/subjects.json`) and opens its Blueprint page. An open
  session can be hidden from Continue, and shown again, without being ended or deleted. A
  script that did not load shows a Retry line, and what breaks is posted to `/client-error`.
- **Board** (`/s/<id>/board`): the session header (subject chip, mode, End, a media session's
  Story link and a project session's Blueprint link), the cards, the answer box, the slate.
  **Slate** (`/s/<id>/slate`) is the full-page writing surface.
- **Story** (`/story?subject=<id>`): a media subject's primary Story map in the house style:
  title and medium badge, the outer board-game book path (`#map-books`) with finished, current
  and future spaces (future books reveal no inner detail), the inner chapter path
  (`#map-chapters`), and the chapter view with the as-of character graph (`#map-graph`, SVG
  edges, character nodes, connection chips and explanation `#map-connection-explain`), summary
  bullets (`#map-summary`), the transient ask bubble (`#map-ask-bubble`, `#map-ask-panel`,
  `#map-ask-log`), and the advance-map widget (`#map-progress-form`, book, event, status,
  clarification and retry). Below it stay the current position with its full trail (a winding
  board-game path of numbered spaces and connecting arrows, with a pawn on the current
  position), the six section tabs, an entry list searching titles and aliases, entry detail
  with revealing position and working cross-links, and a story-to-story switcher. It reads
  `GET /story.json`, `GET /map.json` and `GET /map/build.json` by subject id, never a path;
  `GET /stories.json` is the index for home's search. Every guide, map, graph, summary, status
  and chat string is drawn as text with `textContent`/`createElement`/`createElementNS`, never
  as HTML. The ask conversation lives only in memory and the open panel, and closing discards
  it at once with no storage writes. `sw.js` precaches the story page, script and style.
- **Blueprint** (`/blueprint?subject=<id>`): a project subject's blueprint page in the house
  style. The master view draws the components as labelled boxes with their kind and status
  (planned, active or done, with the current one marked) and the relations as labelled SVG
  connectors. Tapping a relation shows its label and explanation. Tapping a component opens
  its inner graph of parts and part relations, with a breadcrumb back to the master. The page
  also shows the current component, the next recommendation (tapping it opens the named
  component), the progress list (project-wide on the master, the component's own inside it),
  and a link to the project's documents at `/library?subject=<id>`; `?component=<id>` opens a
  component directly. It reads `GET /blueprint.json?subject=<id>` (the exact subject id in
  `subjects.all()`, never a bare slug or path; a non-project or unknown id is 404), and a
  failed read shows a plain error. Every payload string is drawn as text or SVG text, never as
  HTML. An ask button on the master and one in a component open the transient chat panel,
  scoped to the whole project or that component; the conversation lives only in browser
  memory, closes empty, and a failed send shows a plain error with a Retry that resends the
  pending messages. Entering a component posts `/blueprint/enter`; the breadcrumb, save
  progress button, back navigation and the home and project documents links in a component
  post `/blueprint/leave`, show "saving progress...", apply the returned blueprint and return
  to the master (or follow the link), or stay with a Retry that keeps the transcript. The page stores nothing in local or session storage. The page is served at
  `/blueprint` and under `/s/<id>/blueprint`, the payload answers a session's bound project
  under `/s/<id>/blueprint.json`, and `sw.js` precaches the page and its script and style.
- **Library** (`/library?subject=<id>`): every document of a subject (never anything under
  `projects/*/docs` or `media/*/docs`), the reader, and delete.
- **Addresses** (`web/address.js`) have one grammar: `#/s/<session>`, then `/card/<nnnn>`,
  `/doc/<ident>[/p<n>]` or `/slate/<nnnn>`. Nothing else parses as an address.
- **`sw.js`** caches an allowlist of shell files, fonts and KaTeX, and nothing else, because
  a cached lesson is a stale one. A 5xx counts as a failed fetch, so a cached shell file
  answers instead. The install asks for 4 files at a time. The server writes its `VERSION` as
  a hash of the shell files, so a shell edit installs a new worker by itself. KaTeX and the
  fonts carry over from the old cache, so an update never leaves a page without them. An open
  board asks for a new worker every 5 minutes and shows it in the strip; it reloads by itself
  only while hidden.
- **Card TeX** (`renderMarkdown`, `protect` in `web/board.js`) sets what a tutor carries from
  a write-up: text commands, font declarations, accents, lists, proof and theorem heads,
  links, and display environments parked as math. A link goes only to http(s), mailto or a
  relative path (`safeHref`), since a card is model-written text. Its tables mirror
  `tutorboard/course/givens.py`, which makes a problem's statement card; change both.
  `givens` leaves `\url`, `\href`, `\verb` and `\ensuremath` as written for `protect` to set.
  KaTeX gets a copy of the macro table on every call, because it writes a `\gdef` into it.
- **Fingers type, the Pencil draws** (`web/keyguard.js`, before the page scripts on every
  page). On a touch device every text field is readonly while it does not have the focus,
  because Scribble skips a readonly field and its mini keyboard is what the Pencil would open.
  A finger unlocks every field within reach of it before the tap focuses one, because a field
  focused while still locked gets no keyboard at all; while one field has the focus, all are
  open. The Pencil on a field is refused, and anywhere else it blurs the focused one and locks
  them all. Only a field's own listener is non-passive, so a finger elsewhere scrolls freely.
  A field readonly in its markup is never unlocked. Every programmatic focus goes through `KeyGuard.focus`, which refuses after a
  Pencil contact.
- **`POST /client-error`** `{page, what, src, msg, stack, ua}` writes one `client:` line to
  the server's log, each field cut to 300 characters and at most 20 a minute. A request the
  proxy dropped never shows as a request line, so the page reports it.

### On the glass

On-device checks for the Blueprint page, tried on the iPad before the surface counts as used:

- Home's Projects row and a project-bound session header open the Blueprint page beside home
  and the library in the same typeface, colours, spacing and safe areas, with touch targets
  comfortable for a finger.
- On the master every component box and relation label is readable and tappable by finger,
  the current component stands out, and tapping a relation opens its explanation.
- Tapping a component opens its inner graph; the breadcrumb returns to the master in one tap,
  and that component's progress list and the next line sit clear of the graph.
- The next card opens the component it names, and the library link opens the project's
  documents.
- The ask button in a component and on the master opens a fixed chat panel inside the safe
  areas, with finger-sized send and close controls, a scrolling answer log and the compose
  row at the bottom; the keyboard opens through the page's key guard.
- Closing the chat empties it at once, reopening starts blank, and switching component
  discards the conversation without leaving its text on the glass.
- Tapping save progress or the breadcrumb shows "saving progress...", then returns to the
  master with any changed progress, parts, status and next step drawn; a failed save stays in
  the component with a plain error and a Retry that resends the same transcript.
- From a component, the home link, the project documents link and browser back run the same
  leave sync before leaving; the enter response updates the current card and marker.
- A failed ask shows a plain error and a Retry that resends the pending messages, with the
  chat still open; answers may be scrolled and never overflow the panel.
- Tapping the next card opens its component and marks it current; leaving a component clears
  that mark.
- A project-bound session header shows the Blueprint link beside the subject chip; a course
  or media session does not.
- The page loads with no network from the worker's cache, and a reload keeps the open
  component.

## Coding sessions

One git ref per coding session, `code/<session-id>` (`code.py`). A friend on their own fork
works on a session branch the same way as the owner on the owner's host; on Windows/Linux this
needs no board server, iPad, Tailscale, LaunchAgent, Azure speech or Homebrew.

- `board code <session> <path>...`, run by the owner in a terminal on the host,
  holds those paths. A new hold there fast-forwards main first; a refused pull is said and the
  hold goes on. Freshness is fetched from `upstream` when present. After 10 s of quiet it
  snapshots them through a temporary index, so HEAD,
  the index and main never move. The commit-time gate and the subject's check run over the
  snapshot, and it is pushed fast-forward to `code/<session>` with `Step N` in the message.
- The host's sync thread hears the ref, records it in `session.json` `code`, brings the held
  files in its working tree to the new tip, and wakes the session with `[code] step N`. The
  tutor answers on the board; on the owner's Mac that is the iPad.
- A vibe push from the host while the session is open goes to the same ref, and the loop applies
  it when its held paths are unchanged. Otherwise it prints "both sides changed".
- `--end` takes `board-code.lock` in the git common directory, so two never overlap,
  makes one commit of the held paths on main, pushes it, then deletes the ref. `--abandon` deletes the ref only.
- While a session is held, the host and the pre-commit hook refuse commits to its paths on
  main. `--end` alone lifts that, for its own session
  (`BOARD_CODE_END`).
- **Host-local**, where `sessions/<session>/session.json` exists (the board's own checkout): steps
  go to the local `refs/heads/code/<session>`, never pushed. The sync thread lists local refs
  every pass without the network, brings nothing and never releases one. Only the registration's
  `local` makes a ref local; a branch checked out from origin's `code/<session>` is not. The loop
  takes no step while a turn is answering the session (`agent.json` has `owed`, says `working`,
  and its heartbeat is fresh), because the tutor may be writing the held files. What that turn
  changed is one step marked `by: tutor`, taken as it ends; the sync thread records it with a non-waking
  `[stepped]` line, so a do-mode edit never wakes a turn about itself. `--end` commits on main,
  pushes, deletes the local ref and clears `code`. A linked worktree of that checkout, or a
  branch other than main, is refused. On a friend's fork, `main` advance includes `upstream`
  when present.

`board code` answers before anything else in `bin/board` is imported, so it loads no server,
runner or model module.

## DeepSeek

DeepSeek through OpenCode is the AI. Nothing chooses another assistant.

- `agents/recipes.py` holds the one recipe, `DEEPSEEK`: `opencode --pure run --auto -m
  deepseek/deepseek-flash --format json <prompt>`, its environment, its price table and its
  `vision` block. `recipes.ready()` says why a turn cannot run here now: no `opencode`, no key,
  or a spent allowance. `TUTORBOARD_OPENCODE` names another binary; tests use it for a fake.
- `~/.config/tutor-board/config.json` holds timeouts, `courses_dir`, `host` and the like. It
  picks no assistant: `provider`, `fallback`, `vision_agent` and `agents` in it are ignored.
- Who uses the recipe: every board turn, the wrap-up, `board see`, `board doctor`, and
  anything outside the board through `agents/oneshot.py`.
- Each person has their own DeepSeek key at the standard machine path: `DEEPSEEK_API_KEY` in
  the environment, `~/.config/tutor-board/keys.env`, or the file
  `~/.config/api-keys/deepseek_key` (`keys.py`), kept at mode 600 on POSIX. It never reaches a
  command line, because argv shows in `ps`.
- A spent balance or a rate limit is one record (`limits.py`); the message stays owed and the
  board says until when. A turn that goes through clears it.
- `board see` sends an image to deepseek-flash at the chat-completions endpoint with a witness
  strip whose six digits must come back, so an answer that did not look is refused.
- `board doctor` spends one real turn and sends the vision route one witness strip; `--dry`
  spends neither. On the owner's Mac its `tailnet:` line names the Tailscale state, the host's
  tailnet hostname and BackendState, and a `reachable:` line says yes only when Tailscale is
  Running and linked, serve exposes the board's port, and `/health` answers 200; otherwise it
  prints the reason and fix hint and `board doctor` exits 1. The tailnet check is
  platform-conditional: on Windows/Linux, or any host with no Tailscale login, no tailnet is
  required and `board doctor --dry` and `board status` never fail for its absence; neither ever
  requires launchd, Homebrew or Azure on Windows/Linux. A fresh host with no `ai-config` and no
  Tailscale login passes both unchanged. `BOARD_NO_TAILNET=1` skips the check. `board status`
  prints the `reachable:` line beside its `server:` line and exits 1 when the board is not
  reachable over the tailnet, or when the local server is down on a host that requires one.
  `board cost` adds up every session's `cost.jsonl`.

## Speech

Every session on the owner's Mac speaks and listens; a subject's `speech.lang` only sets the
default language. Speech is a macOS-side convenience: on Windows and Linux no Azure speech, key
or local speech tool is required, and `board doctor --dry` never fails for their absence. Azure
is optional with the local fallback.

- `agents/speech.py` is a table of its own, `azure` then `local`, with an `order` per kind
  (`tts`, `stt`). config.json's `speech` block is laid over it: `recipes` per name,
  `order` per kind. `chain` passes over a recipe that is unkeyed, missing
  its command, limited, stood down or without the language, and always ends with `local`,
  which the config may tune but never remove, key or narrow to a language:
  `say` (espeak-ng where macOS has no voice), and `whisper-cli` with the model
  `scripts/speech-model.sh` fetches. Azure takes `AZURE_SPEECH_KEY` and
  `AZURE_SPEECH_REGION` in keys.env.
- A card's fence opened with `say <lang>` becomes `@@SAY:<sha>:<status>:<lang>@@ <words>`,
  synthesised on the TikZ thread into the speech cache (`paths.SPEECH`) and served at
  `/speech/<sha>.m4a`. `POST /speech/card` speaks a card's prose without its math or code.
- `POST /s/<id>/speech/say` takes a recording and writes `sessions/<id>/speech/<base>.heard.json`
  beside it; the tutor gets a waking `[speech]` line naming that file, never the audio, and
  reads it with `board hear`. Each job writes one `cost.jsonl` line (a job with no session,
  such as a card's phrase, to the state directory's `speech-cost.jsonl`); `board cost` lists
  them apart from turns, the sessionless ones too. `board doctor` speaks one word and hears
  it back.
- `web/speak.js` is the speak tab (`#tab-speak`, `#speakbox`): `getUserMedia` on the record
  tap only, every track stopped after the take, `audio/mp4` else `audio/webm;codecs=opus`. It
  also adds each card's speak button and plays `say` phrases from a Blob, since nothing serves
  a Range. Nothing plays unasked.

## Invariants

- **Standard library only; add no runtime dependency.** Every dependency is one more thing to
  install on every machine.
- **Never weaken the public-repository guards:** `test/tracked.py`, `audit.py`, the root
  `.gitignore` and `.githooks/`. They stay in force on every host and every fork; each is the
  only thing between one mistake and a public commit.
- **Every commit is public.** Never commit a session, ink, an upload, a material, a third-party
  file, a log tail, a key or a machine's own path, because git keeps it forever.
  `.githooks/pre-commit` runs `audit.py` over the staged paths and refuses these.
- **A turn may not commit `RULES.md`, delete a `tutorboard.json`, or commit `board/` in the
  main worktree.** The pre-commit hook refuses each while
  `TUTORBOARD_TURN` is set, because those are the owner's decisions.
- **Commit named paths only, through `gitops.commit`.** A commit carries the index, and a
  terminal in the same checkout may have staged something else.
- **Edit `board/` only in a worktree under `~/Developer/Atlas-wt/` on the owner's Mac.** The
  owner's main checkout serves the iPad live, so a half-finished edit there is a broken lesson
  now. That is the owner host's workflow; a friend edits their own clone, and may use a worktree
  the same way.
- **Never `git stash`, never force-push.** A stash hides the owner's uncommitted work where
  nobody looks, and a force-push rewrites what another clone already pulled.
- **A name from a browser never reaches a filesystem.** Routes take ids and look them up in what
  discovery found; a session id is matched against `sessions.ID_RE` before any path is built.
- **Nothing on the home page may throw while painting**, because that page is the way into
  every lesson.

## Tests

```
python3 board/test/run.py              every suite, four at a time
python3 board/test/run.py --guards     the public-repository guards only
python3 board/test/run.py sync code    the suites named
```

A suite is any `*.py` or `*.js` file in `test/` that `run.py` does not list as a helper:
discovery, not a registry. The run also covers each subject's `tests/board/*.py`,
`tools/sync-macros.py --check`, and ai-config's own tests when `ai-config/` is present; absent,
that run prints `ai-config: not present (optional)` and is never a problem. The suite needs
`node`; it installs a pinned jsdom into `board/node_modules` on first run, for development
only.

- `tracked.py` audits every tracked path in Atlas for size, recordings, credentials and
  third-party work. It runs early, because a public commit cannot be taken back.
- `teaching.py` checks that `TEACHING.md` stays under 600 lines and that every command and
  section it names exists.
- `truthful.py` checks the documents against the tree: no moved address, no dropped config
  key, every relative link and anchor resolving, every `board` command named existing.
- `media.py` and `media_server.py` cover media creation and binding, progress, every `board
  guide` refusal, every `board map` refusal and as-of boundary, defensive map reads, hostile
  map/position strings, the brief and method selection, medium separation, write-up refusal,
  End's commit and push, and the Story payloads by subject id; `story.js` covers the Story page
  and guide.
- `map_server.py` covers `/map.json`, `/map/build.json`, `POST /map/build` and `POST /map/ask`
  over HTTP: exact-subject resolution, error shapes, partway visibility, as-of graphs,
  chapter-ask scoping, ahead refusal, ephemerality with no writes, build status, failure,
  retry and no path leaks.
  `mapbuild.py` covers the builder on disposable fixtures: locating, append-only progress,
  complete finished books, the current book to the stated point, advances, clarification,
  failure, retry, interruption, injection and prompt boundaries.
  `map.js` covers the Story map frontend on jsdom: book and chapter paths, chapter view,
  transient ask, progress-widget states and injection.
- `blueprint.py`, `blueprint_server.py` and `blueprint.js` cover the blueprint store and every
  `board blueprint` refusal, the brief block, End's commit and push, the payload and page
  routes by subject id, home's project rows, the session header link and the Blueprint page.
- `blueprint_helpers.py` and `blueprint_helpers_server.py` cover the read-only recipe,
  bounded prompts, delta validation and refusal matrix, the applied sync and memo writes,
  busy-lock rejection, and the ask, enter and leave routes with no-persistence snapshots.

Prove behaviour with fixtures: temp repositories, bare remotes, a fake `opencode` script
(`TUTORBOARD_OPENCODE`) that writes a card. A test server never binds 8778 and never sets
`TUTORBOARD_SYNC=1`. A failing suite means the change is wrong, not the test. Suites can
collide on ports when worktrees test at once, so re-run a failure alone before believing it.

## Shipping

1. On the owner's Mac, make a worktree under `~/Developer/Atlas-wt/` and change the board
   there. A friend changes the board in their own clone, or a worktree of it.
2. Run `python3 board/test/run.py` and leave it green.
3. Merge into main in the main checkout and push; on a fork, bringing `main` up to date
   includes `upstream` when present. A friend pushes their branch to their fork. Session branches
   are host-local: End merges `session/<id>` into `main`, resolves conflicts, pushes `main` and
   deletes the branch, and a session branch is never pushed.

On the owner's Mac, the freshness thread restarts the server on the new code once no turn runs.
`bash board/scripts/ship.sh "message"` commits only `board/` in the checkout it runs in,
pushes, and restarts the LaunchAgent at once; a turn in flight is cut and its message stays
owed. Changes outside `board/` go through `bash board/scripts/save-and-push.sh "message" --
<paths>`.

Commits are authored by the person at the keyboard with no assistant trailers;
`.githooks/commit-msg` strips them. `bootstrap.sh` points `core.hooksPath` at `.githooks/` by
absolute path, so every worktree runs the same hooks (`bootstrap.sh` clones `ai-config/` only
when `ATLAS_AI_CONFIG_URL` or `config.json`'s `ai_config_url` is set; its absence is never a
warning or a setup problem); on a cross-platform host `board setup` sets the same hooks.
