# Mini CI

## Where things are

`RULES.md` is the coaching contract. `QUESTS.md` holds the quest order. Only Markdown and Atlas
metadata exist. Rust is declared in this subject's `Brewfile` for Homebrew; no code is verified.

## Now

No lesson has occurred. First quest: One command, one run. Begin by asking about Rust experience
and agreeing the first job shape.

## Open decisions

- HTTP stack: axum on tokio is the default candidate; the owner names why.
- Container runtime for local runs and the cluster: k3s in Lima or kind.
- Whether SQLite access uses rusqlite directly or a query helper crate.
- Scope of the first playable loop: CLI only until it works.

## Done recently
