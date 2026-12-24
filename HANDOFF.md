# HANDOFF: what is left

This file lists the work still to do, in the order to do it. Delete an item when it lands.

## How to run this file

The owner starts a session with "read HANDOFF.md and get to work with ultracode". Then:

0. **Commit the plan.** If HANDOFF.md shows as modified, commit it from the main checkout
   before making any worktree, with
   `bash board/scripts/save-and-push.sh "HANDOFF: the plan" -- HANDOFF.md`. A worktree
   branches from HEAD.
1. **Do not ask; every decision is made.** They are under *Owner decisions*. The owner files
   under *Owner files* are pre-approved.
   - Write each owner file from its bullets, and commit it when its item runs, by pathspec in
     its own commit.
   - A new subject's RULES.md lands right after that item's `subjects.create`, which refuses a
     directory that already exists.
   - Stop for the owner only where an item says the owner acts: the iPad or a key.
     Ask only if the tree contradicts this file in a way it does not foresee.
2. **Then take the items in order.** Each item is one workflow chain:
   - Re-inventory against the tree. Line numbers drift, so find code by name.
   - Implement in a worktree under `~/Developer/Atlas-wt/<item>`.
   - Run `python3 board/test/run.py`.
   - Review adversarially, with independent verifiers that try to refute the change.
   - Merge.
   - Delete the item from this file in the same commit.

   When a Done-when needs the iPad or the owner, merge once everything machine-checkable
   passes. Move the on-device criteria into *On the glass* in the same commit, and name them in
   the report as the owner's.
3. **Between items, report in six lines or fewer.** Say what landed, what was skipped and why,
   and what the owner must do on the iPad.

Rules that hold throughout:
- **The main checkout serves the iPad live.** Merging board code restarts the board. Merge only
  when `sessions/*/agent.json` shows no `turn_pid` and the owner is not mid-lesson.
- **Commit named paths only**, with `bash board/scripts/save-and-push.sh "message" -- <paths>`.
  The main checkout carries uncommitted owner work.
- **Owner files are the owner's.** These are `RULES.md`, subject `README.md`s, and
  `TUTOR.md` outside `board memo`. A tutor turn may not commit them.
- **DeepSeek through OpenCode is the AI,** for turns and for vision. Nothing chooses another
  assistant. Speech is Azure first and local last.
- **Python is standard library only. The web client is plain JavaScript.** External tools arrive
  through Homebrew or a subject's declared toolchain, never at board run time.

## Owner decisions

- **Atlas stays public.**
- **A write-up is a course's.** Projects and media subjects carry no write-up, no LaTeX and
  no PDF, and the library shows no write-up for either; a media subject's guide is its own
  Story page.
- **A media companion.** A third subject kind lives under `media/`, beside `courses/` and
  `projects/`.
  - One subject is one story in one medium. `tutorboard.json` declares its medium, one of
    manga, anime, book, film, show, game or other, and the subject's display name carries
    it. An
    adaptation is its own subject: `media/Dorohedoro-Manga` and `media/Dorohedoro-Anime` have
    separate progress, guides and turns, and nothing from one medium reaches another's
    guide, position or answers.
  - Progress is an ordered list of the owner's declared positions ("ch 12", "s2e7",
    "Book 2"), the last one current. `board progress <subject> "<position>"` appends it;
    the tutor runs that only when the owner states where they are. A media-bound session's
    brief carries the medium, the positions, the current one, and the guide's path and read
    command; the turn reads the guide before answering.
  - The spoiler boundary is the current position. Nothing first revealed after it is said,
    confirmed, hinted or written to disk. A media turn may search the web only for facts at
    or before the current position, never for recaps beyond it, and never draws on another
    medium of the story. On an advance the tutor brings the guide forward
    through the newly covered units and may answer a catch-up.
  - Each piece of media is its own subject exactly as a course or project is: its own
    directory, `tutorboard.json`, `TUTOR.md`, `RULES.md`, sessions, memory, materials,
    rename and delete. Nothing media-specific is global.
  - The guide is a tracked structured store in the subject (sections Cast, Places and
    factions, Terms, Timeline, Open questions, Previously), every entry naming the position
    that revealed it and optionally linking related entries. It is written only through
    `board guide` commands, which refuse an entry revealed after the current position and
    validate sections, ids and links. Only entries up to the current position exist on
    disk.
  - **A Story page, not a document.** Each media subject opens its own Story surface in the
    board's visual language (same typeface, colours, touch targets and safe areas as home
    and the library): title with its medium badge, the current position with its trail,
    one-tap section switching, an entry list that searches and jumps by name or alias,
    cross-links between entries, and each entry's revealing position. Home's Media list
    sits beside Courses and Projects and its rows open the Story page; home's search finds
    an entry in any story and opens it there; a media session's header opens the same
    page. Navigation is spoiler-safe by construction, since the store holds nothing ahead
    of the current position. It is built for fingers on the iPad first.
  - **The Story map.** A story's primary surface is a board-game map, not a lesson
    board: a path of every book in the series, and inside each book a second path of its
    chapters up to the current point. Tapping a chapter opens its character graph (the
    important connections as of that chapter; tapping a connection explains why as of
    that point), a visually appealing bullet-point chapter summary, and a transient ask
    bubble scoped to that chapter. A progress widget lets the owner say which book they
    are on and the most recent event they remember, without giving a chapter number; with
    web search inside the spoiler boundary the tutor locates that point, records it, and
    builds the complete map for every finished book and the current book up to that
    point, including partway into a chapter. Later statements advance the map. Nothing
    past the boundary is shown, written or answered. The chapter ask bubble is never
    remembered and is discarded the moment it closes. The guide store and its Story page
    sections remain.
  - Materials stay ignored as a course's. v1 has no progress chip in the board header and
    no ink on the Story page; those come later.
- **No research displays.** Only the lesson board, course write-ups, media story pages,
  the reader's ink, the canvas, the textbook index, coding sessions and the machine upkeep
  stay.
- **Git and sync.**
  - TUTOR.md stays tracked; it commits with End, with real work, or on the
    board's own save, never by a tutor turn alone.
  - End's commit and the sync pass push to GitHub automatically.
- **Owner files are pre-approved:** the owner's RULES.md files, the subject READMEs and the
  ai-config `update-tools` fix.
- **Machine upkeep.** One system, `upkeep/`, byte-identical in Atlas and Media-Orchestrator,
  keeps every Mac installed and current; `flutter doctor` stays green. Atlas adds only its
  `upkeep.d/hook`.
- **Skirmish:** the verification language is Lean 4 without Mathlib. Rust, Zig, Kubernetes,
  Flutter and SQLite/SQL are the things the project exercises, each with a real job in the
  turn-based squad battler. The product is offline first and iPad first, with committed 2D
  sprite art; no IP restriction and no runtime AI dependency.
- **A blank canvas.** Home opens a canvas to write on with no tutor, for notes at a lecture. It
  saves to Random lessons, any subject or nowhere, and goes to a tutor at any time. Giving it
  to the tutor wakes one tutor turn.
- **Defaults:**
  - Home's "Annotate a PDF" preselects Random lessons.
  - A finished textbook ingest wakes one tutor turn.
- **Speech.**
  - Azure first, local last.
  - Narrates boxed text on a tap; nothing auto-plays and no voice is graded.

## Owner files

These are pre-approved. Write each from its bullets, and commit it when its item runs. None is
waiting.

## The owner's

- **The full keyboard.** The board's text fields are out of the Pencil's reach, so Scribble
  cannot take one, and a finger tap gives the full keyboard. Scribble can stay on. Once, after
  the board updates: force-quit the home-screen app and Safari, because the mini-keyboard state
  sticks to the running app. If the system keyboard itself is floating, pinch it out once.
- **Speech.** This Mac has `whisper.cpp`, `espeak-ng`, the whisper model and the Azure key.
  `setup-mac.sh` installs the first three.
- **Read `board/TEACHING.md` once.** Every turn is told to follow it.
- **Keep `~/.elan`.** Its 2.7 GB v4.34.1 toolchain is reused by every Lean subject.
- **Delete the ignored `projects/Lean-Theorem-Proving`** (about 14 GB of `.lake`) if this Mac
  has it. `subjects.walk` lists any directory under `projects/` as a subject.
- **Tools on this Mac.** Run `bash scripts/setup-mac.sh` twice here. The second run must
  end clean with `Brewfile.all unchanged`. The first installs mise, ghostscript and tesseract,
  re-renders the tutor-board plist with mise's shims on its PATH, and deletes the retired
  vendor checkouts and any retired project that holds only caches. One holding anything else
  is kept and named: move what is the owner's out of it, then delete it.

## On the glass

These are built but not yet used for real. Strike each one after an evening on the iPad.

- **Home:**
  - Continue rows, New session and New canvas side by side, the Courses and Projects lists,
    and "+ new".
  - Random lessons first in every picker, and preselected in Annotate's sheet.
  - A subject delete with its typed name.
  - Hiding an open session from Continue, and showing it again, without ending it.
  - Deletes of a material, a document and a session, each with a second tap.
- **Sessions:**
  - A new session starts unbound, and "this is for Topology" binds it.
  - A free lesson sent to Random lessons at End, leaving a TUTOR.md line and any write-up.
  - One that ended unsent, sent later from its chip.
  - A new course made from the send picker at End.
  - The session header: subject chip, teach and do, Make, End.
  - Teach and do persist until switched, and a do turn runs `board check`.
- **Documents:**
  - One course write-up all the way round: build, read, ink.
  - Pinch-zoom on a write-up in the reader. Safari's page zoom never starts, ink stays on its
    words, and one finger scrolls a zoomed page sideways.
  - A canvas shows no Send and no Live, and the menu's "this page as PNG" and "PDF" each save.
  - "Give to the tutor" from a canvas's Continue row and from its Past row.
  - A canvas at a lecture: "New canvas" in one tap, three pages with the tutor still
    listening, "Save to" Random lessons mid-canvas, "Give to the tutor" days later bringing one
    card that reads all three pages, the PDF in the share sheet, and "End, keep the pages"
    leaving them in the library with no turn.
  - Annotate from Files, from a URL and from `board open`; and the copy following the PDF into
    the chosen subject.
  - Sending selected annotations.
  - A code excerpt with `path#L`, opening the read-only source viewer.
  - The ink clipboard across pages: copy on the board, then in annotate, then paste on the
    board, and the annotate ink pastes. Then the reverse.
- **Media:** "+ new" makes a media subject with its medium chosen, and a session binds to
  it. Saying "I'm on ch 2" records the position and the turn answers only inside it. An
  advance brings the guide forward, home search finds an entry by name, and a second medium
  of the same story stays separate.
  - Opening the Story map from home's Media row and from a media session header lands on
    the map in the house style.
  - The outer book path shows finished, current and future states, and the inner chapter
    path shows a finished book's chapters and the current book only to the revealed point,
    including partway into a chapter.
  - The chapter graph, connection explanation on tap, character connection highlight and
    bullet summary are readable by finger.
  - The ask bubble is finger-sized, stays inside the tapped chapter even ahead of the
    owner's current position, refuses ahead, and reopens empty after closing.
  - The progress widget is present and usable with a book and the most recent event and no
    chapter number, showing building, failure and retry states.
  - The existing guide, entry search, cross-links and progress remain intact.
- **A textbook:** "+ new course" with a PDF ends in a `[textbook]` card, with the readings and
  chapter notes on disk and `chapters.tsv` committed. The library shows the book's line, or
  "Add the textbook".
- **The problem on screen:** in a hw04 session pinned to problem 5,
  - chips P and p show without scrolling, and the statement opens and closes in one tap;
  - P to the calculator, then `p*P^3`, shows fractions;
  - P onto the page moves with the lasso and appears in the sent PNG;
  - Galois ch07 shows problem 17 whole.
- **Typing:** a finger tap on the answer box gives the full keyboard every time, and the box sits
  on the keys. A Pencil tap on the box does nothing; any Pencil touch puts an open keyboard
  away. A card landing or a pinch-zoom while typing leaves the keyboard up. The ⤢ key makes the
  box tall.
- **Coding:**
  - In an iPad session bound to a subject with code, run the header's command on this Mac and
    edit one file. A `[code] step` card shows within a minute.
  - A do-mode `board push` lands here.
  - `board code <sid> --end` leaves one commit on main, no `code/*` ref, and this Mac pulled.
- **Teach and do on a computation:** in a fresh teach session on hw04, "tell me the (1,3)
  result" gets 169/432 and stops: no E[X₃], no write-up, no commit, the mode unchanged. In do
  mode it gets the same card and touches no file.
- **Answers:**
  - A response typing out, and the typed half of the answer panel.
  - Whether the verdict band and streak chip feel like information or like a scoreboard.
- **Speech:**
  - A card reads aloud from its speak button, and a `say` phrase plays on its own button.
  - A take on the speak tab shows "heard: ..." within about 5 s.
  - `board doctor --dry` names a working local TTS and STT.

## The work it is for

Each item's open tasks live in its subject's TUTOR.md.

1. **Probability:** final-exam review across queueing and reliability, then past homeworks.
2. **Math Explorations:** finish chapter 08 (24(e), 25, then Problems 26–31).
3. **Go-Algorithms:** dynamic-array tests, then the next topic.
4. **Skirmish:** First clash in Rust, then The sheet and Teams and synergies.
