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

## The purge (do these first)

Each item is one workflow chain: re-inventory against the tree, implement in
`~/Developer/Atlas-wt/<item>`, run `python3 board/test/run.py`, review adversarially, merge, and
delete the item in the same commit. Done-when is the owner's check. The audit found these
features built but unused: no `feedback/` round exists, no `*-marked.pdf`, no `export.json`, no
handover turn, no canvas transcription, and no `/result/` or `/doc/` card image in the only
session's 190 turns. Remove code, routes, UI, tests and docs together; leave the working
features named in each Done-when alone.

1. **Remove the results gallery ("What it has produced").**
   - Delete `projects/Go-Algorithms/docs/` (the ignored `writeup-.../writeup.pdf` left after
     commit 9272f66d removed the tracked project write-up). Keep
     `courses/Probability/results/hw06/rpt.png`: `hw06.tex` and `hw06-formal.tex` include it.
   - Remove the whole results feature: `#res` and `#shown` in `web/library.html`, their JS and
     CSS, `GET /library/results.json`, `GET /library/table/*`, `GET /result/*`, `library.py`'s
     results walk and functions, `state.load_results`, the `results` keys in `hub.subject_info`
     and the hub payload, `sense.results_sense`, `cards.embed_result_ids` / card `/result/`
     rewriting, and the results tests. Delete `test/showing.py` where it only covers this.
   - Update `README.md`, `board/README.md`, `TEACHING.md` and `.gitignore` wording about
     `results/` (a course's tracked figure asset stays; there is no results viewer).
   - Done when opening `projects/Go-Algorithms` shows no results section, `/library/results.json`
     and `/result/...` answer 404, `courses/Probability/homework/hw06` still builds, and the
     suite is green.

2. **Remove slides and pages in cards, and the library's project oddities.**
   - Remove `sense.reading_sense`, `state.load_reading`, `library.drawer_status`, the
     `/doc/<id>/<page>.png` route and card image handling for `/doc/`; keep `library.readable`,
     `drawer_pages` and `/view/doc/` working so the reader still opens uploads, materials and
     write-ups. Remove `library.drawer` only if nothing still needs it.
   - Remove the `(top level)` directory heading in `library.js`: root documents list first
     with no heading. A project has no write-up: the library never lists anything under
     `projects/*/docs`.
   - Remove `TEACHING.md`'s "Showing a page or a figure" section and the matching brief text;
     update documentation and tests (trim `test/showing.py`, `library.*` cases).
   - Done when a card can embed neither `/result/` nor `/doc/` pages, the Go-Algorithms library
     shows no write-up and no `(top level)` heading, the reader still opens a material, an
     upload and a write-up, and the suite is green.

3. **Remove document feedback rounds, the ledger and revision turns.**
   - Delete `tutorboard/course/ledger.py`, `web/ledger.js`, `web/ledger.css`, all
     `/library/ledger*`, `/library/feedback`, `/library/note/*`, `/library/evidence/*` and
     `/library/stamp` routes that exist only for rounds, `board round`, `REVISE_SENSE`,
     `prompts/revise.md`, the runner's revise routing, `library.py`'s notes/rounds/wiping
     functions and `sessions` round settling. Remove the library reader's "say what's wrong",
     "notes", round chips/pips and flight/poll code.
   - Keep the reader, its pen and document ink (existing `.ink/` files and `reader.js` save and
     draw paths), and keep the write-up's two PDFs and the library's document rows/delete.
   - Update `README.md` (drop the `feedback/` row and ledger prose), `board/README.md`,
     `TEACHING.md`, `.gitignore`, `test/feedback.js`, `test/revising.py`, `test/library.py`,
     `test/library.js` and `test/link.js` cases.
   - Done when no feedback/round/ledger route or UI remains, a document still opens and keeps
     ink, `board round` is gone, and the suite is green.

4. **Remove the lesson screenshot export.**
   - Remove `POST /export/shot`, `tutorboard/course/screenshot.py`, `web/shot.js` (and its
     `sw.js` allowlist entry), the menu's "export this lesson" button and `doExport`, the
     banner's export branch, `state.load_export`, the hub's `export`, and `export.json` from
     `paths.py`; delete `test/shot.js` and `test/shot.py`.
   - Keep `#btn-export-hw` / `POST /hw/build` and `doExportHomework` (that compiles the
     write-up), and keep `Slate.forPaper` / `test/export.js` where sent PNGs still use it.
   - Update `board/README.md` and `test/chrome.js` / `link.js` expectations.
   - Done when no lesson-export route, button or state remains, the write-up compile still
     works from the menu, and the suite is green.

5. **Remove marked-copy PDF burning.**
   - Remove `POST /annotate/burn`, `/library/marked/*`, `/marked/*`, the reader's "keep a
     marked copy" button and its burn plumbing in `reader.js`, `board.js`, `inkkeep.js`
     (`POST /annotate/burn` URLs), and the marked-copy half of `burn.py`; keep `burn.canvas_pdf`
     for a canvas's PDF.
   - Remove the `-marked` ignore rules if nothing writes them, and update `README.md`,
     `TEACHING.md`, `board/README.md`, `test/burn.py` (trim to canvas PDF) and the routing
     tests.
   - Done when the reader still opens a document and keeps its ink, a canvas PDF still saves,
     and no marked-copy route or button exists.

6. **Remove canvas transcription.**
   - Remove "End and transcribe" from `slate.html`/`slate.js`, the `transcribe` option from
     `POST /end` and `session.json`, the `notes.md` prompt and `runner` notes-up path, and
     `board writeup new --md` if nothing else uses it. Keep the canvas itself: pages filed on
     bind, `notes.md` with image lines, Save to, Give to the tutor, and End's keep/unfiled
     choices.
   - Update `README.md`, `board/README.md`, `TEACHING.md`, `test/canvas.py`, the suites that
     assert canvas End/transcribe behavior, and `bin/board` help.
   - Done when a canvas ends by keeping its pages or staying unfiled, a tutor turn on a given
     canvas still works, existing canvas docs still open, and the suite is green.

7. **Remove the handover tap.**
   - Remove `POST /handover` and `_handover`, the "you do this step" control in `board.js`,
     `handover_sense` / the `handover` signal / `SIGNAL_SENSE` entry and the runner/turn
     handling. Keep the Done tab, mode switching and doing turns.
   - Update `TEACHING.md` (the one-step-handed-over paragraph and doing-turn mention),
     `board/README.md`, `test/asking.py`, `test/handover.js`, `test/link.js`, `test/mode.py`
     and `test/teaching.py`.
   - Done when no handover route, UI or signal exists and the suite is green.

8. **Sweep stale references and finish the cull.**
   - Grep the tracked tree for `What it has produced`, `top level`, `library/results`,
     `/result/`, `feedback`, `ledger`, `Say what's wrong`, `marked`, `/annotate/burn`,
     `export/shot`, `TutorShot`, `export.json`, `transcribe`, `notes.md`, `handover`, and
     `Showing a page`; remove every leftover in code, tests and docs.
   - Confirm `README.md`'s layout table, `board/README.md`'s Artifacts/documents, Reader,
     Canvas and Export sections, and `TEACHING.md` describe only what remains.
   - Done when `python3 board/test/run.py` is green, `truthful.py` and `teaching.py` pass, and
     no removed feature is still promised in the docs.

## Owner decisions

- **Atlas stays public.**
- **A write-up is a course's.** Projects carry no write-up, no LaTeX and no PDF, and the
  library shows no write-up for a project.
- **No research displays.** Results galleries, slides or figures in cards, document feedback
  rounds, lesson screenshot exports, marked-copy PDFs, canvas transcription and the handover
  tap are gone. Only the lesson board, course write-ups, the reader's ink, the canvas, the
  textbook index, coding sessions and the machine upkeep stay.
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
  saves to Random lessons, any subject or nowhere, and goes to a tutor at any time. Handing it
  over wakes one tutor turn.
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
4. **Longtable:** First roll in Rust, then The sheet and The table.
