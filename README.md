# Atlas

Every course, project and media subject I work on, in one public repository. Courses get a
tutoring board that teaches them and writes the mathematics up; projects get a board that codes
with me and a Blueprint page of their components and progress; media subjects get a companion
whose guide is a Story page.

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
  assistant. Speech is not AI: Azure Speech first, this Mac's local tools last.
- **This MacBook Air is the only brain.** Every model turn and compile runs here.
- **Commits are authored by the owner.** `.githooks/commit-msg` strips assistant trailers.

## Layout

```
Atlas/
  README.md  LICENSE  NOTICE.md  HANDOFF.md  Brewfile
  Brewfile.taps          the only taps a Brewfile may name, one owner/repo a line
  scripts/setup-mac.sh   sets the Mac up, or brings it up to date: the one command there
  scripts/setup.sh       builds every subject's environment; setup-mac.sh runs it
  scripts/tools.sh       installs and updates the subjects' tool descriptors
  scripts/brew-upgrade.py  Atlas's upkeep hook (`atlas-brew`): repairs, toolchain, status
  upkeep/                the machine upkeep both repos carry (upkeep/README.md)
  upkeep.d/hook          what upkeep asks of Atlas
  .githooks/             pre-commit (the public-repo gate) and commit-msg
  board/                 the tutoring board: server, CLI, web client, tests
  board/COMPANION.md     the media companion method
  ai-config/             the AI assistant configuration; a private repository, ignored here
  sessions/<id>/         tutoring sessions; Mac only, ignored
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

## The one Mac

The board runs on this MacBook Air, and the iPad reaches it over the owner's tailnet. GitHub
holds the history and publishes it. A coding session runs `board code <session> <paths>` in a
terminal on this Mac; each pause becomes a step on the session's local ref, and the tutor answers
on the iPad.

## Setting up this Mac

```
git clone https://github.com/Pirate-Hunter-Zoro/Atlas.git
cd Atlas && bash scripts/setup-mac.sh
```

`setup-mac.sh` is also how an existing Mac is brought up to date; a second run changes nothing.
It pulls main, runs `board/bootstrap.sh`, runs `upkeep/setup-mac.sh` and `scripts/setup.sh`, makes
sure Tailscale is running and serves the board, and checks that the board answers and is
reachable over the tailnet. Its header lists each step. On a Mac with no Homebrew it installs
Homebrew first, which asks for the password once.

- `bootstrap.sh` clones `ai-config/`, sets `core.hooksPath` to `.githooks/` by
  absolute path, and runs `board/install.sh`. That links `board` into `~/.local/bin` and installs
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
  declaration on one Mac reaches every clone through git. `board tools list` shows them, and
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
- `board doctor --dry` reports what the machine has without spending a turn. It also reports
  tailnet reachability (`tailnet:` and a `reachable:` line) and exits nonzero when the board is
  not reachable over the tailnet; `board status` prints the `reachable:` line beside the server
  line and exits nonzero when the board is unreachable.
- Step 4 links `ai-config` and installs `opencode`, the one assistant CLI (see *Assistant
  CLIs*). Step 5 starts Tailscale.app when it is installed and the daemon or backend is down,
  waits for BackendState Running, warns loudly if a person still has to log in (it never runs
  `tailscale up`), asserts `tailscale serve`, and confirms the guard is loaded. Step 6 runs the
  board's own readiness check: the board answers on 8778, is reachable over the tailnet, and
  opencode, the key, and the allowance are present.

## Machine upkeep

`upkeep/` keeps the Mac current; `upkeep/README.md` has its commands, files and rules. Media-Orchestrator
carries the same bytes, so a Mac with either repo gets it. Hourly, gated to once a day in
03:00-07:59, it upgrades brew (never `--greedy`, except flutter and android-studio), installs the
Brewfile union, updates brew's npm globals, keeps opencode, the DeepSeek key, the Android SDK,
Flutter, Xcode's checks, fonts, VS Code and Terminal in order, and makes `flutter doctor` green.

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
  as notifications on this Mac. `upkeep off` stops it.

On the iPad, open the tailnet address in Safari and use Share, then Add to Home Screen.

## Assistant CLIs

The one assistant is OpenCode running DeepSeek, described in `ai-config/assistants/opencode.sh`:
where it keeps its config and how to install, update and run it. The board needs only
`opencode`, the npm global `opencode-ai`; upkeep's opencode doctor repairs it when it breaks.
`setup-mac.sh` fast-forwards `ai-config` first, since Atlas's pull never moves it. Then it
runs these two, which a second run leaves unchanged:

- `ai-config/scripts/install.sh` links the contract (`INSTRUCTIONS.md`) and each settings
  file, and loads the daily audit's LaunchAgent.
- `upkeep/upkeep.py opencode` checks opencode, the key and the parity layer, and the OpenCode
  server restarts when what it reads changed (see *Setting up this Mac*).

`ai-tools-update` updates each CLI the way that machine installed it: npm for a copy in
`node_modules`, the CLI's own `update` otherwise. Nothing schedules it; upkeep keeps opencode.

## Working in here

- Commit named paths only, never `git add -A` at the root: one repository holds every
  subject, and a blanket add files somebody else's unfinished work.
  `bash board/scripts/save-and-push.sh "message" -- <paths>` commits and pushes named paths.
- Edit `board/` only in a git worktree under `~/Developer/Atlas-wt/`. The main checkout serves
  the iPad live, so a half-finished edit there breaks a lesson in progress.
- Run `python3 board/test/run.py` before shipping board code.
- `HANDOFF.md` holds only the work still to do.

Python standard library only; plain browser JavaScript; no package manager at run time.

## Licence

MIT, in `LICENSE`. Coursework and project documentation are mine; the files `NOTICE.md` lists
carry their own licences.
