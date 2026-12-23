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
    confirmed, hinted or written to disk. A media turn never searches the web and never
    draws on another medium of the story. On an advance the tutor brings the guide forward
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
  - Materials stay ignored as a course's. v1 has no progress chip in the board header, no
    maps or diagrams, and no ink on the Story page; those come later.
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
- **Longtable:** the verification language is Lean 4 without Mathlib. Rust, Zig, Kubernetes
  and Flutter are the things the project exercises, each with a real job in the table. The
  product is offline first and iPad first, uses SRD 5.1 plus the owner's homebrew, and replaces
  the physical materials of a D&D table.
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

1. **Add the media companion: a third subject kind under `media/`.**
   - Re-inventory against the tree first, by name: subject discovery and creation
     (`tutorboard/subjects.py`), every picker and list a subject appears in (home's lists,
     New session's subject chip, End's send picker, `+ new`, the library), `.gitignore`,
     `tracked.py`, `audit.py`, the docs, and every hardcoded parent list in the tree
     (`grep` for `courses` and `projects` in `board/tutorboard` and `board/web`, including
     route id regexes such as `SUBJECT_ID` and test fixtures) so no check refuses or hides
     a media subject. Line names below are where things were, not where they must go.
   - **Discovery and creation.** Add `media` as a third parent with kind media, in
     discovery, creation, binding, the pickers, the unbound brief's subject list, home's
     lists, and `TEACHING.md`'s binding text or the companion method. Creating a media
     subject sets its medium: `board bind media/<Name> --create --medium <medium>`, and the
     iPad's create flow asks which medium (the six values above; anything else refused).
     `tutorboard.json` holds `{name, medium}` for a media subject, and every list shows it
     (for example "Dorohedoro — manga"). A second medium of the same story is a second
     subject whose slug names the medium; nothing is shared between them. Courses and
     projects are unchanged.
   - **Progress.** A media subject carries a tracked progress file holding the ordered
     declared positions, the last one current. `board progress <subject> "<position>"`
     appends one position and refuses to edit or drop an earlier one; `board help` lists
     it and `truthful.py` checks it. A media-bound session's brief carries its kind, its
     medium, the ordered positions, the current one, and the guide's path and read command,
     read live from the working tree so a just-recorded advance is read at once. The tutor
     runs `board progress` only when the owner states where they are.
   - **Method.** Write the media turn's method apart from `TEACHING.md`'s lesson method: a
     new `board/COMPANION.md` (with a pointer from `TEACHING.md`; `teaching.py` and
     `truthful.py` must pass) or a clearly delimited section if that reads better. It
     states the spoiler boundary and the refusal shape ("not revealed yet" / RAFO, with no
     hint and no yes-or-no), bans web search and cross-medium knowledge, tells the turn to
     keep the guide to the current position, and on an advance to bring the guide forward
     through the newly covered units and answer a catch-up. When the turn is unsure of a
     fact it says so and records the owner's correction. The brief selects the method by
     subject kind: courses and projects keep `TEACHING.md`, media gets the companion method.
   - **Guide store and commands.** A media subject holds a tracked structured guide (one
     file per subject, shaped for the Story page: sections, entries with id, title, aliases,
     body text, revealing position and links to related entry ids). `board guide add`,
     `board guide update` and `board guide list` are its only writers; they refuse a
     section outside the fixed set, an id or link that does not resolve, and any entry
     whose revealing position is after the current one. `board help` lists them and
     `truthful.py` checks them. Entries form the sections Cast, Places and factions,
     Terms, Timeline, Open questions and Previously. The tutor writes the guide through
     these commands and End commits it with `TUTOR.md` and pushes. A media subject refuses
     `board writeup` as a project does and builds no LaTeX or PDF.
   - **Story page.** Build the media subject's Story surface as a first-class page beside
     home and the library, with its own JS and CSS in their house style, and a server
     payload addressed by subject id (ids looked up in discovery, never paths). A home
     Media list sits beside Courses and Projects, each row showing title, medium, current
     position and recent use, and opens the Story page. The Story page shows the title and
     medium badge, the current position and its full trail, section tabs, an entry list
     with search over titles and aliases, entry detail with its revealing position and
     working cross-links, and a story-to-story switcher. Home's search finds guide entries
     in any media subject and opens that entry in its Story page. A media-bound session's
     header links to the same page. Match home's typography, colour, spacing, touch targets
     and safe areas; test it in jsdom and leave it working with scripts cached by `sw.js`.
   - **Tests and docs.** Cover media creation and binding (a subject behaves as a course
     does for TUTOR.md, remember, rename, delete and materials), progress append and brief,
     every `board guide` refusal, the Story page's sections, search, cross-links and
     position trail, home search finding an entry, method selection by kind, and medium
     separation. Update `README.md` (layout and the subject paragraph), `board/README.md`
     (subjects, library, sessions, method, Story page) and `TEACHING.md`. Leave
     `python3 board/test/run.py` green.
   - **Done when:** `media/Dorohedoro-Manga` exists with medium manga, made through
     `board bind media/Dorohedoro-Manga --create --medium manga`, and a session bound to it
     has a brief naming manga and the companion method; its progress is left for the owner,
     never invented. On disposable subjects (the suite's fixtures), `board progress ... "ch 1"`
     then `"ch 2"` records both and the brief names current `ch 2`; a guide entry revealed
     at `ch 3` is refused while current is `ch 2`, and one revealed at `ch 1` lands with its
     section and links; the Story page and home's search open that entry, and the home
     Media row shows manga and `ch 2`; a second subject for another medium of the same
     story shares neither progress nor guide; the suite is green.

## The work it is for

Each item's open tasks live in its subject's TUTOR.md.

1. **Probability:** final-exam review across queueing and reliability, then past homeworks.
2. **Math Explorations:** finish chapter 08 (24(e), 25, then Problems 26–31).
3. **Go-Algorithms:** dynamic-array tests, then the next topic.
4. **Longtable:** First roll in Rust, then The sheet and The table.
