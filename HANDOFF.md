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
  it. Saying "I'm on ch 2" records the position and the turn answers only inside it. Home's
  Media row opens a Story page that looks right beside home and the library, and every
  section, entry and cross-link is comfortable to reach with a finger. An advance brings
  the guide forward, home search finds an entry by name, and a second medium of the same
  story stays separate.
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

## Items

1. **The Story map: books, chapters, character graph, chapter summary, transient ask bubble
   and progress widget.**
   - Re-inventory against the tree first, by name: the media store and methods
     (`board/tutorboard/media.py`, `board/bin/board` `progress`/`guide`, `brief.py`,
     `sense.py`, `board/COMPANION.md`), the Story payload and page (`server/routes/story.py`,
     `server/handler.py`, `server/hub.py`, `server/routes/pages.py`, `board/web/story.*`,
     `sw.js`), home's Media list/search (`board/web/home.*`), the media session header and
     board (`board/web/board.*`), the tracked/audit rules, the suite (`board/test/media.py`,
     `media_server.py`, `story.js`, `home.js`, `picker.js`, `link.js`, `offline.js`) and the
     docs (`README.md`, `board/README.md`, `board/TEACHING.md`, `board/COMPANION.md`). Line
     names are where things were, not where they must go.
   - **The map surface.** For a media subject the map is the primary surface, not the
     math-style lesson board: opening the subject from home's Media row, the story link, or
     a media-bound session lands on the Story map. Build it in the board's visual language
     (same typeface, colours, spacing, touch targets and safe areas as home and the library),
     finger-first for the iPad. The outer path shows every book in the series as spaces on a
     board-game path, distinguishing finished, current and future books; future books show
     no inner detail. Tapping a finished or current book opens its inner path of chapters as
     spaces. A finished book has all its chapters; the current book shows chapters only up
     to the revealed point, and a chapter still being read shows only what is known up to
     that point (the rest of that chapter appears on the next advance). Tapping a chapter
     opens the chapter view. The existing guide sections, entry search, cross-links and
     position trail stay reachable and keep working.
   - **Per-chapter character graph.** The chapter view shows a character graph of the
     characters known by that chapter and the connections between them that matter as of
     that point. No character introduced later and no connection that only becomes
     important later appears. Tapping a connection opens a clear explanation of why those
     two characters are connected as of that chapter, with no later reveal. Tapping a
     character may highlight its connections. Lay it out so nodes, edges and labels are
     readable by finger on the iPad (scroll/pan/zoom or a fitted deterministic layout).
     Render every character name, alias, edge label and explanation as text, never raw HTML.
   - **Chapter summary.** Beside or under the graph, show a visually appealing bullet-point
     summary of what happened in that chapter, only up to the chapter's revealed point.
   - **Transient ask bubble.** In the chapter view, a small floating chat bubble opens a
     compact chat for plot questions about that chapter. Every question and answer is
     scoped to what is known as of that chapter (not later chapters or books, even when the
     owner's current position is further ahead), and any web search is allowed only inside
     that scoped boundary as `COMPANION.md` states; the spoiler refusal shape still holds.
     The chat is ephemeral: it may keep context while open, but closing it discards the
     conversation at once. Nothing is written to disk: no session card, turn, transcript,
     guide or map entry, `TUTOR.md`, session memory, commit or chat log, and the server must
     not persist bodies; reopening starts empty. It uses the one AI rule (DeepSeek through
     OpenCode; `agents/oneshot.py` if a non-turn call is needed, never a new provider). It
     is not a lesson card like a math session; it must not wake a normal card turn or change
     the session's mode or history.
   - **Map store and commands.** The map is a tracked structured store in the subject:
     books in order, chapters within each book (titles/order and progression point),
     chapter summary bullets, characters (id, name/aliases, first known point), and
     connections (character ids, the as-of explanation, first known point). It is shaped
     for the Story map and avoids duplicating facts across chapters where a single
     as-of point can express them. Add `board map ...` commands (add/update/list as fit)
     as its only writers, listed by `board help` and checked by `truthful.py`; they refuse
     any book, chapter, character, connection, explanation or bullet beyond the current
     boundary, unknown or unresolved ids/links, duplicate ids, malformed input, and any
     edit that drops earlier progress. Only map data up to the current point exists on
     disk; reads filter defensively. End commits the map with the guide, progress and
     `TUTOR.md` and pushes. `COMPANION.md` and `TEACHING.md` are updated to tell the tutor
     how to build and advance the map inside the boundary, using web search only inside it.
   - **Progress widget and automatic map generation.** On the map surface add a clear
     widget: the owner names the book they are on and the most recent event they remember,
     with no chapter number asked. Submitting it wakes a media map-building process that,
     with web search inside the spoiler boundary, locates where that event falls (including
     partway through a chapter, without asking the owner for a chapter number), appends the
     new position through `board progress` (append-only; never edit or drop an earlier
     one), and builds or advances the map: every chapter, graph, connection and summary of
     each finished book in full, and the current book up to the stated point exactly. If
     the event is ambiguous, ask only enough about the event/book to locate it, never for a
     chapter number; never invent progress. Show building progress on the map, survive a
     reload or interrupted build without exposing anything past the boundary, and surface
     a failure with a retry. Later submissions advance the map to the new point without
     losing earlier chapters. A real paste-free test mode may stub web search; the live
     path uses the real search. The existing `board progress` CLI still works.
   - **Threat model.** Every model, user and web-search string (book/chapter titles,
     event text, character names, aliases, edge explanations, summary bullets, chat
     messages and answers) is data: render all of it with `textContent`/`createElement`,
     never `innerHTML`, raw `href`, CSS or selectors; address subjects, books, chapters,
     characters and entries only by validated ids looked up in discovery, never paths;
     validate every id/ref and the spoiler boundary on write and again on read; the chat
     endpoint clamps to the tapped chapter's point, refuses ahead-of-boundary questions
     and never writes request or answer bodies; no paths in public payloads; no
     cross-medium reads; web search queries stay inside the boundary.
   - **Tests and docs.** Cover on disposable fixtures: a multi-book series map with the
     outer book path and inner chapter path; finished, current and future states;
     partway-in-a-chapter visibility; chapter graph as-of (characters, connections and
     edge explanations with later ones absent) and tapping a connection; the bullet
     summary; the ask bubble staying inside the chapter boundary, refusing ahead, and
     leaving no file, session card/turn, guide/map change, `TUTOR.md` change, commit or
     chat log on disk, with a reopened bubble empty; the progress widget locating a stated
     book and event with stubbed search, appending progress, building a finished book's
     full map and the current book only to that point, advancing later; every `board map`
     refusal and spoiler filter; the map payload addressed by subject id; opening the map
     from home's Media row and a media session header; `sw.js` caching and jsdom
     interaction; HTML/script injection attempts in every map/chat field. Update
     `README.md`, `board/README.md`, `TEACHING.md` and `COMPANION.md`. Leave
     `python3 board/test/run.py` green.
   - **Done when:** on disposable fixtures, submitting a book and a most-recent-event (no
     chapter number) records the point and creates the complete map for the finished book
     and exactly the current book up to that point; tapping a chapter shows the as-of
     character graph, working connection explanations, chapter summary and chapter-scoped
     transient chat; closing the chat leaves no trace on disk or in the session; a later
     event advances the map append-only with nothing ahead of the boundary; the guide
     store still passes its suites. On the real `media/Malazan-Book-of-the-Fallen`,
     home's Media row and the media session header open the Story map in the house style,
     the existing guide and progress stay intact, and the progress widget is present and
     usable. Move the iPad feel checks into *On the glass* in the same commit.

## The work it is for

Each item's open tasks live in its subject's TUTOR.md.

1. **Probability:** final-exam review across queueing and reliability, then past homeworks.
2. **Math Explorations:** finish chapter 08 (24(e), 25, then Problems 26–31).
3. **Go-Algorithms:** dynamic-array tests, then the next topic.
4. **Skirmish:** First clash in Rust, then The sheet and Teams and synergies.
