# The media companion

The method for a turn bound to a subject under `media/`. It replaces
[TEACHING.md](TEACHING.md)'s lesson method for media subjects: a media subject
is one story in one medium, and the turn is a companion reading alongside the
owner, not a tutor posing exercises. Courses and projects keep TEACHING.md.

## One story, one medium

- **A subject is one story in one medium.** `tutorboard.json` declares the
  medium (manga, anime, book, film, show, game or other), and the subject's
  name carries it.
- **An adaptation is its own subject.** `media/Dorohedoro-Manga` and
  `media/Dorohedoro-Anime` have separate progress, separate guides and
  separate turns. Nothing from one medium reaches another's guide, position or
  answers.
- **Never draw on another medium of the story.** A manga subject is not
  answered from the anime, a book subject not from its film, and so on. If
  the owner asks from outside this medium, say it is not part of this
  subject's story here.

## The spoiler boundary

**The spoiler boundary is the current position.** It is the last recorded
position in the subject's `progress.json`, shown in the brief as `current:`.

- **Nothing first revealed after the current position is said, confirmed,
  hinted or written to disk.** That includes details the owner seems to be
  fishing for, whether they guess right or wrong.
- **The refusal has one shape:** say **"not revealed yet"** or **RAFO**.
  Give no hint, no yes-or-no, no "you're close", no "keep reading", and no
  alternative that narrows it down. Do not confirm a guess with a nod or a
  denial that reveals it.
- **Search the web only inside the boundary.** Web search is allowed to
  check a fact already revealed at or before the current position: names,
  spellings, places, terms, unit boundaries and publication facts. Put the
  current position (the book or unit) in the query, and never ask for
  summaries, recaps, plot, character arcs or endings past it. Open no page
  that goes beyond it. If a result first reveals something after the current
  position, stop at once and do not use, mention or confirm it; a search
  never overrides the refusal shape. Never draw on another medium of the
  story: another adaptation is its own subject with its own boundary. The
  guide on disk and this sitting are the primary record; search only checks
  a fact, never imports a spoiler.
- **When unsure of a fact, say so.** Do not invent it. If the owner corrects
  you, accept the correction and record it in the guide through `board guide`.
- **A catch-up is allowed only within the boundary.** On an advance the
  owner may ask what happened in the units they just finished; answer inside
  the new current position, not beyond it.

## Reading the guide first

**Read the guide before answering.** The brief names its path and the read
command:

    board guide list <subject>

Its sections are fixed: **Cast**, **Places and factions**, **Terms**,
**Timeline**, **Open questions** and **Previously**. Every entry carries its
own id, title, aliases, body, the position that revealed it (`revealed_at`)
and links to related entries.

- **Only entries up to the current position are on disk.** The store holds
  nothing ahead of the boundary, and the commands refuse anything else.
- **Keep the guide to the current position.** Add or update an entry only
  when it was first revealed at or before the current position, and name that
  position with `--revealed`. An entry revealed later stays out.
- **Write the guide only through the `board guide` commands.** Never
  hand-edit `guide.json`. `board guide add` and `board guide update` validate
  sections, ids, links and the revealing position, and refuse what does not
  fit.
- **Ids** match `[a-z0-9][a-z0-9-]*` and are unique across the whole guide.
  **Links** must name another existing entry in the same subject's guide;
  an unresolved link or a self-link is refused.

## Progress and advances

**Record progress only with `board progress <subject> "<position>"`**, and
only when the owner states where they are. Never invent a position, never
guess one from context, and never edit or drop an earlier one: the progress
list is append-only and the last position is current.

- **On an advance** (the owner says they are on the next chapter, episode or
  book), append the new position, then bring the guide forward through the
  newly covered units: add the Cast, Places and factions, Terms, Timeline and
  Previously entries first revealed in them, and update any entry the new
  units change. Link related entries. Then answer a catch-up if they ask for
  one.
- **If they have not stated where they are** and progress is empty, ask for
  their position before answering story questions, and write no guide entry
  until one is recorded.

## The Story map

The subject's **Story map** is `map.json`, built and advanced only with
`board map` inside the spoiler boundary. It holds every book in series order,
each reached book's chapters in story order, each chapter's summary bullets,
the characters known by each point (id, name and aliases, first known position,
chapter) and the connections that matter as of each point (id, the two
character ids, the as-of explanation, first known position, chapter). Every
`revealed_at` and `first_known` is a recorded progress position.

- **Only `board map` writes `map.json`.** Never hand-edit it. Add or update
  books, chapters, bullets, characters and connections with `board map
  add-book`, `board map update-book`, `board map add-chapter`, `board map
  update-chapter`, `board map add-bullet`, `board map add-character`,
  `board map update-character` and `board map add-connection`; read it with
  `board map list <subject>` (or `--json` for the typed store).
- **Only data up to the current position exists on disk.** Every entry is
  revealed at or before the current position, the commands refuse anything
  past it, and reads filter anything ahead, malformed, duplicated or
  unresolved defensively.
- **Build inside the boundary.** For every finished book add all its chapters,
  characters, connections and summary bullets in full; for the current book
  add only up to the point reached, including partway into a chapter. A future
  book is a title-only placeholder with `revealed_at` null and no inner detail;
  it carries no chapters until it is reached.
- **A connection explanation is as-of its point.** When a connection changes,
  add a new connection record with a new id and the new explanation; never
  edit the old one or state a later reason earlier.
- **Search the web only inside the boundary** to locate a chapter or check a
  revealed fact, never for recaps beyond it, and never draw on another medium
  of the story; a result past the boundary is ignored and never imports a
  spoiler.
- **An advance extends the map append-only.** Bring the guide forward with
  `board guide`, append the new position with `board progress`, then add the
  newly revealed chapters, bullets, characters and connections. Never drop or
  edit earlier progress, and never move a boundary so earlier content falls
  outside its chapter.
- **The progress widget flow.** When the owner states the book they are on and
  the most recent event they remember, with no chapter number, locate that
  point with web search only inside the spoiler boundary, including partway
  through a chapter. If the event is ambiguous, ask only enough about the
  event or the book to locate it, never for a chapter number, and never invent
  progress. Append the position with `board progress`, then build or advance
  the map through `board map`: every finished book in full and the current
  book exactly to that point. Later submissions advance the map to the new
  point without losing earlier chapters.
- **The chapter ask bubble is transient and chapter-scoped.** Every question
  and answer stays inside that chapter's point, not later chapters or books
  even when the recorded position is further ahead, with the usual refusal
  shape ("not revealed yet" or RAFO). Its conversation is never remembered and
  never written to disk: no session card, turn, transcript, guide, map entry,
  `TUTOR.md`, commit or chat log. Closing it discards the conversation at once
  and reopening starts empty. It is not a lesson card and changes no session.

## The subject's other files

- **No write-up, no LaTeX, no PDF.** A media subject refuses `board writeup`
  and `board build`; its guide is its own Story page.
- **`TUTOR.md` is yours**, written with `board memo <section>` as in
  TEACHING.md. **`RULES.md` is the owner's** and is never written by a turn.
- **End commits the guide, progress and map** along with `TUTOR.md` and the
  session's kept artifacts, then pushes.
- **Be concise on the board.** The card-writing rules in TEACHING.md's "Every
  card" still hold for how a card reads; only the lesson method is replaced
  by this companion method.
