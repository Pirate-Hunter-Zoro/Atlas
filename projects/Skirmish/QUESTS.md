# Skirmish quests

Choose the next quest from what the owner wants to play and needs to learn. These are
expansion directions, not folders to generate now. Keep only one quest active in `TUTOR.md`.
May 2027 is a readiness checkpoint, not a finish line or a promise to finish every branch.

The order to May 2027: First clash, The sheet, Teams and synergies, The arena, The vault,
Warden and the compendium, The art pipeline, The stage, Prove the rules, Forge a static
build, Ship the arena, then Make it survive trouble. What slips first: Lean's optional
proofs, the amd64 run, then `warden check`. The sections below group quests by theme; this
line sets the order.

## First playable loop

**First clash.** One character, one attack, one target, and a terminal result. The owner
chooses what the attack does, describes valid states, and builds a deterministic transition
in Rust. Learn basic types, functions, ownership, errors, and a focused test through that
behavior. Finish with a playable hit or miss and rejection of an invalid action. Keep every
roll reproducible from a seed, and make damage an integer function of the sheet's stats.

**The sheet.** Give the fighter the numbers a real combat unit has: health, attack, defence,
speed, energy, ability cooldowns, tags, and status effects. Rust structs, enums, traits, and
ordered maps now have jobs. Explain which values are derived and which are stored, and why a
status effect is a set rather than a counter. Finish when a status effect, energy gain, and
a cooldown all change the state correctly, with tests.

**Teams and synergies.** Any number against any number. Turn order comes from speed with
explicit tie-breaking. A team has a leader whose leader ability is always on, and shared
tags activate synergies. Learn arrays, queues, a heap, stable ordering, dependency graphs,
topological ordering, and union-find through these rules. Finish when a three-against-two
clash runs to a winner and the same seed replays identically.

## Grow the software around the arena

**The arena.** Build the minimal v1 server and the first Flutter client. One device hosts a
battle and shows a join code; a second device joins from the browser and sees the same
battle log. Use a versioned HTTP/JSON boundary and a WebSocket for live events. The Rust
server owns the state and rejects an action it did not authorise. Learn Dart classes,
widgets, state and input. From the first screen, target the iPad in Safari: safe-area insets,
both orientations, fingertip-sized controls, no hover-only state, and a reconnect after the
device sleeps. Deliver one turn from one screen to the other through the server.

**The vault.** Put content and battle history in SQLite through `rusqlite` with its bundled
C source. Design the schema for characters, abilities, tags, synergies, leader skills and
battle history. SQL is the declarative layer: views and queries declare derived facts such as
a team's total stats, which synergies activate, and whether a team is legal. Learn schema
design, keys, joins, aggregates, transactions, migrations, an interrupted-save recovery, and
reading a query plan. Add an export the owner can inspect and restore. The content store the
compendium reads is the database written here.

**Warden and the compendium.** Write warden in Zig: a small static tool that backs up,
restores and checks a save while the server is stopped or hung, and probes the server's
health. In the same language, write the content compiler: it reads the SQLite content store,
rejects missing references, and emits one compact binary the Rust server and the Flutter
client both load. Learn slices, allocators, error unions, `defer`, and the C ABI through
tools the arena depends on. Declare the few SQLite C functions by hand and compile SQLite's
source with `build.zig`. Finish with a drill: delete the save, restore it, and battle on.

**The art pipeline.** Stand up the offline art workflow. A hosted image model generates a
reference portrait for a character from one prompt template and a fixed seed, with the token
read from the environment. Then generate the animation frames the stage needs: idle, attack,
hit, and defeat. The coach reviews each file against the reference portrait and records
agreed results in the manifest; rejected frames are regenerated with a changed prompt or seed.
Finish when two characters have full reviewed frame sets and the game loads them with no
network call.

**The stage.** Render a battle in Flutter: sprites on a stage, animation rigs driven by the
frame sets, hit sparks and damage numbers, a turn-order bar, team selection, and a result
screen. Learn canvas drawing, animation controllers, gesture handling, hit-testing, and
asset layout. Keep it at 60 frames per second on the iPad and test a crowded stage with many
tokens, not a toy one. Test on the real iPad in Safari before claiming a screen works.

## Prove the rules

**The oracle.** Write the step function as a pure Lean definition. A rejected action leaves
the state unchanged, and health, energy and cooldowns stay in bounds. The Lean package
reads the rolls from a versioned trace and never re-implements the PRNG.

**Replay judge.** `lake exe oracle` replays Rust's traces and stops at the first divergence.

**Every battle ends.** A decreasing measure shows that no battle runs forever. After the May
2027 checkpoint unless time remains.

**Proven optimizations.** Synergy resolution equals a naive grouping on tiny cases, turn
order matches a stable sorting reference, and the team-legality check agrees with brute force
over all small teams. Plausible falsifies first, if it needs no Mathlib; proptest mirrors
each. After the May 2027 checkpoint unless time remains.

## Mechanics that earn algorithms

- **Turn order:** heaps, stable ordering, and tie-breaking rules the owner can explain and
  reproduce.
- **Synergies and leader skills:** dependency graphs, union-find tag grouping, and
  topological ordering for effects that stack, expire, or depend on one another.
- **Team legality and the team builder:** constrained selection over tags and sizes; derive
  dynamic programming states and recurrences by hand, and compare against exhaustive search
  on tiny cases.
- **Damage probability:** probability, expected value, combinatorics, and simulation for
  damage and crit risk. Distinguish a calculated guarantee from an empirical estimate.
- **Battle-log analysis:** prefix sums and range aggregates over stored battles when the
  history creates a measurable need. Benchmark before replacing a simple query.

Every algorithm quest includes a tiny hand trace, the owner's implementation, meaningful edge
cases, a complexity explanation, and an observable effect in a battle. Optimisations must
preserve behavior against a simple reference where feasible, stated, and preferably proved in
Lean.

## Keep it personal

Possible branches include a team-builder draft, tournament brackets, a seeded roguelike run
deciding a squad, a replay theatre that narrates archived battles, an asynchronous league
between sessions, or an accessible story mode. Choose one at a time. Do not build
microservices, orchestration clusters, or an account system merely to name tools; the cluster
exists because an arena has to ship.

At the May 2027 checkpoint, have the owner demo a playable slice, explain one algorithm and
one design tradeoff, diagnose a seeded bug, and describe how it is tested and packaged.
Diagnose the seeded bug from the first diverging step of its trace.
The coach writes the resulting project explanation from demonstrated work. Future quests
follow curiosity and gaps revealed in real engineering work.
