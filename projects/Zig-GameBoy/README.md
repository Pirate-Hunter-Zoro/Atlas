# Zig Game Boy

An original Game Boy (DMG) emulator written from scratch in Zig, as the owner's low-level systems
project. It is disjoint from Go Algorithms in code and paired with it in ideas: each data
structure built and proved in Go is rebuilt in Zig where the emulator needs it.

Only coaching documents and Atlas metadata exist. There is no code yet. Zig comes from Homebrew,
declared in this subject's `Brewfile`; `scripts/setup.sh` installs it and upkeep keeps it current.

- `RULES.md`: the coaching contract.
- `QUESTS.md`: the ordered build, from cartridge header to a playable frame.
- `TUTOR.md`: current lesson state, maintained through `board memo`.
- `AGENTS.md`: entry point for assistants outside the board.

Start a teach session on this subject: “Coach me through Zig Game Boy. Read the rules and
current memory. Begin with the first unfinished quest, one step at a time.”

## Shape

- Target: the original DMG Game Boy first. Game Boy Color is out of scope until DMG runs
  correctly.
- ROMs are legal only: homebrew, open test ROMs (mooneye, blargg, dmg-acid2), and small test
  ROMs the owner assembles by hand. Commercial ROMs are never downloaded, shared, or committed.
- Zig compiles native binaries for the owner's Mac. A windowed frontend arrives after the CPU
  and PPU run headless.
- No third-party dependencies. The Zig standard library is the toolchain until a real need is
  written down.

## Pairing with Go Algorithms

Go Algorithms builds dynamic arrays, stacks, ring buffers, heaps, hash tables and allocators in
Go, with proofs and tests. The emulator needs the same pieces in Zig: a growable array for the
ROM image, a ring buffer for audio samples, a hash map for disassembly labels, an indexed min-heap
for timed events, and a free-list allocator for sprite buffers. Each is designed on paper from the
Go-Algorithms topic, then written in Zig. A Go reference can later serve as a differential oracle
for the Zig core on generated instruction streams.
