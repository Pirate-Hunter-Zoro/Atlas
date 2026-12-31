# Mini CI

A small continuous-integration runner, written in Rust and shipped to a local Kubernetes cluster.
It accepts job submissions over HTTP, queues them, runs each command in an isolated container,
streams the log, and stores every result in SQLite.

Only coaching documents and Atlas metadata exist. There is no code yet. Rust comes from Homebrew,
declared in this subject's `Brewfile`; `scripts/setup.sh` installs it and upkeep keeps it current.

- `RULES.md`: the coaching contract.
- `QUESTS.md`: the ordered build, from one command to a cluster deployment.
- `TUTOR.md`: current lesson state, maintained through `board memo`.
- `AGENTS.md`: entry point for assistants outside the board.

Start a teach session on this subject: “Coach me through Mini CI. Read the rules and current
memory. Begin with the first unfinished quest, one step at a time.”

## Shape

- Rust owns the runner: job queue, command execution, HTTP API, SQLite store, log streaming.
- SQLite with SQL is the durable store; it ships no server and needs no account.
- Jobs run in containers, and the runner itself is containerised and deployed to a local
  Kubernetes cluster (k3s in Lima, or kind). No paid container desktop and no cloud account.
- The owner writes the Containerfile, the manifests, and every Rust component. The coach writes
  the shipping script and the harness.
- Nothing here is meant to be useful to anyone else. It exists to teach systems engineering.
