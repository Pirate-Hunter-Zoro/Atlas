# Atlas

Every course, project and media subject I work on, in one public repository. Courses get a
tutoring board that teaches them and writes the mathematics up; projects get a board that codes
with me and a Blueprint page of their components and progress; media subjects get a companion
whose guide is a Story page.

A friend on Windows, Linux or macOS can host their own copy of Atlas from their own fork, with
their own DeepSeek key and git credentials. The board, iPad and speech paths are a macOS-side
convenience; the repository works as a coding workspace without them.

The board is `board/`. Its own README, [board/README.md](board/README.md), covers processes,
sessions and the invariants. Courses and projects are taught by
[board/TEACHING.md](board/TEACHING.md); media subjects follow the companion method in
[board/COMPANION.md](board/COMPANION.md).

## Hard constraints

- **The repository is public.** Every commit is published the moment it is pushed, and git
  keeps it forever. A published manuscript's code link pins a commit here, so it stays public.
- **Nothing private in git.** Other people's work, keys, recordings and large binaries stay on
  disk. Ignore rules, `.githooks/pre-commit` and `board/test/tracked.py` each refuse them on
  their own, because any one guard can be deleted by accident.
- **DeepSeek through OpenCode is the AI.** Every turn, vision request and one-off prompt goes
  to DeepSeek through one recipe, `board/tutorboard/agents/recipes.py`. Nothing chooses another
  assistant. Speech is not AI: Azure Speech first, the host's local tools last.
- **One brain per host.** Whoever runs a board runs every model turn and compile for their own
  clone and their own host, with their own DeepSeek key and their own git identity. The owner's
  Mac is the owner's host; a friend runs their own on Windows, Linux or macOS, and no friend's
  work joins the owner's host unless the owner merges it.
- **Forks use `upstream`.** A friend's `origin` is their fork and `upstream` the owner's
  repository. Bringing `main` up to date includes `upstream` when that remote exists.
- **`ai-config` is optional.** A friend may place their own checkout there or none, and its
  absence is never a warning or setup problem. The repository's own `AGENTS.md`, `README.md` and
  `board/TEACHING.md` are enough for their assistant.
- **Session branches.** Each session works on a host-local branch `session/<id>`, named
  only from the validated session id. `main` stays checked out; End merges the branch,
  resolves conflicts, pushes `main` and deletes the branch. Session branches are never
  pushed.
- **Commits are authored by the person at the keyboard.** `.githooks/commit-msg` strips
  assistant trailers. The public-repository guards stay in force on every host and every fork.

## Layout

```
Atlas/
  README.md  LICENSE  NOTICE.md  HANDOFF.md  Brewfile
  Brewfile.taps          the only taps a Brewfile may name, one owner/repo a line
  scripts/setup-mac.sh   the owner Mac's host setup and update command; Mac-only
  scripts/setup.sh       builds every subject's Mac environment; setup-mac.sh runs it
  scripts/tools.sh       installs and updates the subjects' tool descriptors
  scripts/brew-upgrade.py  Atlas's upkeep hook (`atlas-brew`): repairs, toolchain, status
  upkeep/                the owner Mac's machine upkeep both repos carry (upkeep/README.md)
  upkeep.d/hook          what upkeep asks of Atlas
  .githooks/             pre-commit (the public-repo gate) and commit-msg
  board/                 the tutoring board: server, CLI, web client, tests
  board/COMPANION.md     the media companion method
  ai-config/             optional checkout of the owner's private assistant configuration,
                         ignored here; a friend may place their own checkout there or none
  sessions/<id>/         tutoring sessions; host-local, ignored; their work stays on
                         host-local branch session/<id> until End merges it into main
  courses/<Name>/        one directory per course
  projects/<Name>/       one directory per project
  media/<Name>/          one directory per media subject, one story in one medium
```

A **subject** is any directory directly under `courses/`, `projects/` or `media/`. Its kind is
its parent. Nothing lists the subjects: `mkdir projects/X` makes a project, because a registry
is a file somebody forgets to edit. `ls courses projects media` or the board's home screen
shows them. A media subject declares its medium in `tutorboard.json` (`{name, medium}`), one of
manga, anime, book, film, show, game or other; an adaptation is its own subject, and nothing is
shared between two media of the same story. Courses and projects keep `{name}` and the rest of
`tutorboard.json` as before.

Inside a subject:

| Path | What it is | Tracked |
| --- | --- | --- |
| `tutorboard.json` | `name`, `check`, `speech`; a media subject also carries `medium` | yes |
| `Brewfile`, `mise.toml`, `mise.lock`, `tools/<name>.sh` | the machine tools and toolchains it needs; a tap must be in the root `Brewfile.taps` | yes |
| `RULES.md` | the owner's standing rules; a tutor turn may not commit it | yes |
| `TUTOR.md` | the tutor's memory, written only with `board memo` and a validated Blueprint leave sync; End, real work and the board's save commit it, a terminal `board push` leaves a memo-only change alone, and a turn alone never commits it | yes |
| `progress.json` | a media subject's ordered declared positions; the last one is current, appended only with `board progress` | yes |
| `guide.json` | a media subject's structured guide: Cast, Places and factions, Terms, Timeline, Open questions, Previously; written only with `board guide` and holding only entries up to the current position | yes |
| `map.json` | a media subject's Story map: books, chapters, summary bullets, characters and connections, holding only data up to the current position; written only with `board map` | yes |
| `blueprint.json` | a project subject's tracked blueprint: components, relations, parts, append-only progress, next and current; written only by `board blueprint` commands and the Blueprint page's validated enter/leave helpers (enter sets current; a validated leave sync applies its delta), and read live | yes |
| `README.md` | the owner's own notes; never fed to a turn | yes |
| `docs/<slug>/` | an artifact: `doc.json` plus its source | yes |
| `materials/`, `.ink/` | uploaded and third-party files, and ink on documents | no |
| `projects/*/results/`, `.env` | a project's job output, and a machine's secrets | no |

Textbooks, lecture slides, assignment handouts, `materials/` and session uploads are ignored.
Worked solutions, write-ups and the owner's handwritten answers are tracked. A course's tracked
figure assets under `results/` stay tracked. A course write-up builds two PDFs -- an accessible
reading copy and a formal turn-in copy -- and the board serves both. A project or media subject
carries no write-up, no LaTeX and no PDF, and the library lists nothing under `projects/*/docs`
or `media/*/docs`. A project subject's blueprint is its own Blueprint page, written only by
`board blueprint` commands and the Blueprint page's validated enter/leave helpers; the brief
names `blueprint.json` and the read command, and End commits it with `TUTOR.md`. The
Blueprint page has two read-only helpers: an ask about the whole project or one component,
whose chat lives only in browser memory and closes empty, and a leave sync that runs when a
component is left, including when the back, home or project documents link is followed from
a component. Entering a component sets and returns the updated `current`. The sync applies
only a validated change to the store
(components, relations, parts, part relations, append-only progress, component status, next)
and to `TUTOR.md`'s Now and Where things are sections through the 800-word-capped memo writer;
model memo text cannot inject a heading into `TUTOR.md`. Helper prompts place all DATA
(project, blueprint, transcript and message strings) in delimited sections as JSON-escaped
untrusted data, never instructions. A failed sync keeps the transcript for a retry, and no
transcript, prompt, body or raw answer is ever logged or stored. A session-scoped helper
route uses the session's bound project and `?subject=` cannot override it. A media subject's
guide is its own Story page, written with `board guide`, and its primary surface is the Story
map: a board-game path of every book in the series, distinguishing finished, current and future
books, and inside each reached book a path of its chapters up to the current point. Tapping a
chapter opens its character graph, with connections that matter as of that chapter and an
explanation for each as of that point, beside a bullet summary of the chapter. A progress
widget takes the book the owner is on and the most recent event they remember, with no chapter
number; a map builder locates that point with web search only inside the spoiler boundary,
records it append-only with `board progress`, and builds every finished book in full and the
current book up to that point, including partway through a chapter. The widget shows building
progress, survives a reload and offers a retry on failure; later submissions advance the map.
A transient ask bubble answers chapter-scoped questions and keeps nothing on disk, using the
one DeepSeek-through-OpenCode rule. The Story map lives in `map.json`, written only with
`board map` inside the spoiler boundary and holding only data up to the current position
([board/COMPANION.md](board/COMPANION.md)); its routes are `GET /map.json`,
`GET /map/build.json`, `POST /map/build` and `POST /map/ask`. End commits the guide, progress
and map with `TUTOR.md`, then pushes.

## Friend hosts

One brain per host. Whoever runs a board runs every model turn and compile for their own clone
and their own host. The owner's Mac runs the owner's board, and the iPad reaches it over the
owner's tailnet. A friend on Windows, Linux or macOS runs their own copy from their own fork,
with their own DeepSeek key and own git credentials.

- **Fork or write access.** Fork the public repository, so `origin` is your fork and `upstream`
  the owner's repository, then clone your fork. A friend the owner has given write access may
  clone the owner's repository directly. Bringing `main` up to date includes `upstream` when
  that remote exists; `board pull` fast-forwards from it too.
- **Key and identity.** Each person uses their own git identity and their own DeepSeek key at
  the standard machine path (`DEEPSEEK_API_KEY` in the environment,
  `~/.config/tutor-board/keys.env`, or `~/.config/api-keys/deepseek_key`, kept at mode 600 on
  POSIX). Nothing keyed or shared enters git.
- **`ai-config` is optional.** A friend may place their own checkout at `ai-config/` or none.
  Its absence is never a warning or a setup problem.
- **Windows and Linux need no board server.** They need no iPad, Tailscale, LaunchAgent/launchd,
  Azure speech or Homebrew. The repository is a coding workspace there, and a friend on the owner's
  repository works on a session branch the same way. The board, iPad and speech path is a
  macOS-side convenience. With no Tailscale login the board stays loopback only; a friend who
  wants it on their own tailnet runs their own `tailscale serve` (never Funnel, never a new login
  of its own), and two boards on one tailnet use distinct `--name` values.
- **Session branches on a fork.** Opening a session brings `main` up to date, including
  `upstream` when present, and makes the host-local branch `session/<id>` from it. Session
  work stays on that branch and is never pushed. End merges it into `main`, resolves
  conflicts, pushes `main` and deletes the branch; `main` stays checked out throughout.
- **Platform-conditional checks.** `board doctor --dry` and `board status` pass on a fresh host
  with no `ai-config` and no Tailscale login, including a Windows-like host, and never require
  launchd, Homebrew, Tailscale or Azure on Windows/Linux.

## Terminal coaching

`board tutor [<subject>] [--session <id>]` teaches a lesson interactively in a terminal on
macOS, Linux or Windows, with no board server, browser, iPad, Tailscale, LaunchAgent, Azure
speech or `ai-config`. It resumes a stored session or creates one, binds or creates its subject
(with `--medium` for a new media subject), and uses the same subject `RULES.md` and `TUTOR.md`,
teach/do mode, course write-ups and host-local `session/<id>` branch as the board.

The terminal is the card surface: the opening turn poses the first exercise, each answer runs
one turn synchronously and prints its card, and the tutor grades and ladders one exercise and
question at a time. Inside the loop, `/mode teach|do` switches the stored mode, `/help` lists
the commands, and `/end` or end-of-input runs End: the wrap-up updates `TUTOR.md` with
`board memo`, the branch is merged into `main`, conflicts are resolved, `main` is pushed and
the branch is deleted. The same stored session can later be opened on a board.

## Setup

A friend on Windows, Linux or macOS sets their clone up with the standard-library Python
command, needing no bash-only step:

```
git clone <your-fork-or-owner-repo-url> Atlas
cd Atlas && python3 board/bin/board setup
```

Once the `board` CLI is on the PATH, the same setup runs as `board setup`. It works from a fresh
clone, installs nothing system-wide, and a second run changes nothing. Bring the clone up to
date with `board pull`, which includes `upstream` when present. `board doctor --dry` reports
what the machine has without spending a turn, and `board status` reports the local host's state.
On a terminal-only host with no `ai-config`, Tailscale login or Azure speech, both commands
finish with zero problems, and `board setup` run twice ends clean.

## Setting up the owner's Mac

The owner's host keeps its Mac conveniences. `setup-mac.sh` is the owner's one command on this
Mac; a friend on Windows/Linux/macOS runs `board setup` instead.

```
git clone https://github.com/Pirate-Hunter-Zoro/Atlas.git
cd Atlas && bash scripts/setup-mac.sh
```

`setup-mac.sh` is also how an existing Mac is brought up to date; a second run changes nothing.
It pulls main, runs `board/bootstrap.sh`, runs `upkeep/setup-mac.sh` and `scripts/setup.sh`, makes
sure Tailscale is running and serves the board, and checks that the board answers and is
reachable over the tailnet. Its header lists each step. On a Mac with no Homebrew it installs
Homebrew first, which asks for the password once.

- `bootstrap.sh` clones `ai-config/` only when `ATLAS_AI_CONFIG_URL` or `config.json`'s
  `ai_config_url` is set; `ai-config` is optional and its absence is never a warning or a setup
  problem. It sets `core.hooksPath` to `.githooks/` by absolute path, and runs
  `board/install.sh`. That links `board` into `~/.local/bin` and installs
  two LaunchAgents: `tutor-board`, which keeps `board/serve.py` up on port 8778, and the
  reachability guard `tutor-reachability` (every 60 s), which runs `board/scripts/reachability.py`
  to start Tailscale.app when the daemon is down, re-assert `tailscale serve` when the board's
  port is not published, and kickstart `tutor-board` when `/health` is down. It never runs
  `tailscale up` or logs in, and it writes only to `~/.local/state/tutor-board/reachability.log`.
- `upkeep/setup-mac.sh` registers this clone with upkeep and runs it once (see
  *Machine upkeep*), then prints the steps only the owner can take: install Xcode, run
  `sudo bash upkeep/root/install.sh` once, and put the DeepSeek key in
  `~/.config/api-keys/deepseek_key`.
- Step 4 puts the assistant on the Mac. upkeep's run in step 3 already installed Node,
  `opencode` (the npm global `opencode-ai`), the persistent `opencode-serve` LaunchAgent, `oc`
  and `ocrun`, the parity layer in `upkeep/opencode/`, and the DeepSeek key wherever it goes.
  Step 4 runs `upkeep/upkeep.py opencode` once more (the doctor, the key sync, the parity layer
  and its pinned packages), counts each problem it names, and restarts the OpenCode server only
  when a file the server reads changed or is newer than the server, so a second run restarts
  nothing. Then it checks that `opencode` runs and the server answers on port 4096. The one
  manual step for the assistant is the DeepSeek key in `~/.config/api-keys/deepseek_key`.
- `scripts/setup.sh` runs `brew bundle --no-upgrade` on the root Brewfile (Atlas's own tools;
  upkeep/Brewfile has the shared ones) joined with every subject's own (`~/.local/state/atlas-setup/Brewfile.all`), never `--cleanup`. It then builds
  each subject's environment from what it holds (`pyproject.toml`, `lean-toolchain`, `go.mod`).
  A `lean-toolchain` subject gets elan in `~/.elan` when it is missing, then `lake build`.
- A subject pins a toolchain in `mise.toml` and `mise.lock` (written by `mise lock`, which records
  each platform's download URL that `--locked` requires): setup runs `mise install --locked` on
  the tools that `mise.toml` names, so the owner's global mise tools never fail it. Atlas's own
  root `mise.toml` is installed the same way, before the subjects. Then, through
  `mise exec`, at the subject's root and one directory down: `cargo fetch --locked` for a
  `Cargo.toml`, `flutter pub get --enforce-lockfile` for a `pubspec.yaml`, and
  `zig build --fetch` for a `build.zig.zon`, which is its own lockfile, only when the nearest
  `mise.toml` pins zig. A pin moves only by a commit. mise runs in a directory only when every
  config it reads there holds plain `[tools]` versions, with no template character even in a
  comment, no `path:` pin and no miserc (toolplan's `mise_chain_problem`); a refused directory is
  skipped and named, never installed. Each marker needs its lockfile beside it
  and a check in `tutorboard.json`.
  `scripts/setup.sh` refuses any machine but a Mac.
- A tool neither brew nor mise keeps current is a descriptor, `<subject>/tools/<name>.sh`, read
  by `scripts/tools.sh` (its header lists the fields). Setup installs what is missing. One name
  in two subjects must be the same bytes. Nothing is uninstalled: a deleted subject's tools and
  Brewfile entries are named by `board doctor` while they stay installed.
- A tool requested on the iPad is declared with `board tools add brew|cask|mise <name>
  [--subject <id>] [--why ...]`. The name, the version and `--why` are checked first, and every
  mise config in the target directory and above it must hold only `[tools]` versions. It writes a
  line in the root or subject `Brewfile`, or an entry in its `mise.toml` (committing `mise.lock`
  with it), and commits and pushes the file. Then it installs narrowly: `brew bundle
  --no-upgrade` on `Brewfile.all`, or `mise install --locked` of that one tool. It never
  upgrades. Setup and the hourly upkeep hook install what the repository declares, so a
  declaration on one host reaches every clone through git. `board tools list` shows them, and
  nothing is uninstalled.
- A Brewfile line that is not a bare `tap`, `brew` or `cask` with a checked name never reaches
  `Brewfile.all`: it shows as `refused Brewfile line` in `board doctor` and `atlas-brew status`.
  A mise directory whose configs hold anything but `[tools]` versions is never installed by
  setup or the hook, and shows as refused.
- Turn on automatic login, so the LaunchAgents come back after a reboot.
- The DeepSeek key is `DEEPSEEK_API_KEY` in the environment, else in
  `~/.config/tutor-board/keys.env`, else the file `~/.config/api-keys/deepseek_key`. A file other
  accounts can read is refused, so keep both at mode 600. Azure's keys sit in keys.env too. `config.json` holds
  timeouts and the host, and picks no assistant. All of it stays off the tree.
- `board doctor --dry` reports what the machine has without spending a turn. On the owner's Mac
  it also reports tailnet reachability (`tailnet:` and a `reachable:` line) and exits nonzero
  when the board is not reachable over the tailnet; `board status` prints the `reachable:` line
  beside the server line and exits nonzero when the board is unreachable. The tailnet check is
  platform-conditional: on Windows or Linux, or any host with no Tailscale login, both commands
  pass without a tailnet and never require launchd, Homebrew, Tailscale or Azure; on a fresh
  host with no `ai-config` and no Tailscale login they pass unchanged.
- Step 4 links `ai-config` when present and installs `opencode`, the one assistant CLI (see
  *Assistant CLIs*). Step 5 starts Tailscale.app when it is installed and the daemon or backend is down,
  waits for BackendState Running, warns loudly if a person still has to log in (it never runs
  `tailscale up`), asserts `tailscale serve`, and confirms the guard is loaded. Step 6 runs the
  board's own readiness check: the board answers on 8778, is reachable over the tailnet, and
  opencode, the key, and the allowance are present.

## Machine upkeep

`upkeep/` is the owner Mac's host upkeep and is not required for friends on Windows or Linux, or
for terminal use; it is never part of the cross-platform `board setup` path. It keeps the Mac
current; `upkeep/README.md` has its commands, files and rules. Media-Orchestrator
carries the same bytes, so a Mac with either repo gets it. Hourly, gated to once a day in
03:00-07:59, it upgrades brew (never `--greedy`), installs the Brewfile union, updates brew's npm
globals, keeps opencode, the DeepSeek key, fonts, VS Code and Terminal in order. Android, Flutter
and Xcode are not installed and their upkeep phases skip.

A second LaunchAgent, `com.mikeyferguson.storage`, runs `upkeep/storage.py` daily at
13:20 and reclaims only allowlisted caches and old logs; `upkeep/README.md` (*Storage*)
has the list and the safety rules. `upkeep off` stops it too.

Atlas's part is `upkeep.d/hook`, which runs `scripts/brew-upgrade.py`:

- It holds tailscale while the host runs it as a brew service, because it carries the board's
  tailnet, and hands upkeep the Brewfile union (`~/.local/state/atlas-setup/Brewfile.all`).
- After brew moves, it re-syncs a subject's broken `.venv` and reinstalls the board's LaunchAgent
  whose interpreter is gone. It reports the tailscale daemon, its BackendState and whether
  `tailscale serve` exposes the board, and with repairs enabled it starts Tailscale.app and
  re-asserts serve (never `tailscale up`). TeX is reported, never touched.
- Its toolchain phase runs uv's Pythons, `mise install --locked` in Atlas's own root and every
  subject with a `mise.toml`, `mise prune --tools` of the tools those files name (never a bare prune,
  which reaches the owner's other projects), and `scripts/tools.sh update`. The pins it installs
  are the declarations committed on whichever Mac made them. It runs `mise lock` first only
  when `mise.lock` is missing, `mise.toml` or `mise.lock` differs from HEAD, or a pinned tool
  has no lock entry (`lock_stale`), so a clean clone is never re-locked.
- A failed tool shows as `tool:<name>`, and a mise pin behind (`mise outdated --json --bump
  --local` gives it a `bump`) as `pin behind`, in `atlas-brew status`, `board doctor` and on home.
  A pin behind is also in that subject's session brief, so the session proposes the bump: a
  commit of `mise.toml` and `mise.lock`.
- upkeep's problems and the hook's reach `atlas-brew status`, `board doctor` and home, and arrive
  as notifications on the owner's Mac. `upkeep off` stops it.

On the iPad, open the tailnet address in Safari and use Share, then Add to Home Screen.

## Assistant CLIs

The one assistant is OpenCode running DeepSeek. When `ai-config/` is present,
`ai-config/assistants/opencode.sh` describes where it keeps its config and how to install,
update and run it; `ai-config` is optional everywhere and a friend may place their own checkout
there or none. The board needs only `opencode`, the npm global `opencode-ai`; on the owner's
Mac upkeep's opencode doctor repairs it when it breaks. `setup-mac.sh` fast-forwards `ai-config`
first when present, since Atlas's pull never moves it. Then it runs these two, which a second
run leaves unchanged:

- `ai-config/scripts/install.sh` links the contract (`INSTRUCTIONS.md`) and each settings
  file, and loads the daily audit's LaunchAgent; it is optional and skipped when `ai-config` is
  absent.
- `upkeep/upkeep.py opencode` checks opencode, the key and the parity layer, and the OpenCode
  server restarts when what it reads changed (see *Setting up the owner's Mac*).

`ai-tools-update` updates each CLI the way that machine installed it: npm for a copy in
`node_modules`, the CLI's own `update` otherwise. Nothing schedules it; upkeep keeps opencode on
the owner's Mac.

## Working in here

- Commit named paths only, never `git add -A` at the root: one repository holds every
  subject, and a blanket add files somebody else's unfinished work. `board push "message" --
  <paths>` (or `bash board/scripts/save-and-push.sh "message" -- <paths>` where bash is
  available) commits and pushes named paths.
- On the owner's Mac, edit `board/` only in a git worktree under `~/Developer/Atlas-wt/`. The
  main checkout serves the iPad live, so a half-finished edit there breaks a lesson in progress.
  A friend works in their own clone, and may use a worktree the same way.
- Bring `main` up to date with `board pull`, which includes `upstream` when that remote exists.
- A session's work lives on its host-local `session/<id>` branch; End merges it into `main`,
  resolves conflicts, pushes `main` and deletes the branch. Session branches are never pushed.
- Run `python3 board/test/run.py` before shipping board code.
- `HANDOFF.md` holds only the work still to do.

Python standard library only; plain browser JavaScript; no package manager at run time.

## Licence

MIT, in `LICENSE`. Coursework and project documentation are mine; the files `NOTICE.md` lists
carry their own licences.
