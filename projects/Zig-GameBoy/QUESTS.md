# Zig Game Boy quests

Choose the next quest from what the owner wants to see and what the next quest needs. These
are directions, not folders to generate now. Keep one quest active in `TUTOR.md`.

Default order: cartridge and memory, the CPU, the memory map and timers, mappers, the PPU,
input and interrupts, sound, the frontend, then performance and polish.

## First light

**Cartridge and memory map.** Parse the 0x100-0x14F header: title, cartridge type, ROM size,
declared checksums. Load a 32KB MBC0 ROM into a growable array. Define the 16-bit address map
with fixed areas and open bus for unmapped reads. Finish when a hand-assembled ROM's entry point
and header values print correctly from a headless load, and the header checksum check is
implemented both ways.

**The CPU.** First the register file and flags, then fetch-decode-execute one group at a time:
8-bit loads, 16-bit loads, ALU, jumps and calls, rotates and bit ops, misc. Track cycles per
instruction in a table the owner builds. Finish when the CPU passes a legal instruction test ROM
or a recorded golden trace, with a failing case printing registers, instruction, and memory.

## Whole machine

**Memory map and timers.** Echo RAM, the 0xFE00-0xFE9F area, I/O registers, interrupt flags and
enable. Implement DIV and TIMA/TMA/TAC with their real tick rates and the overflow interrupt.
Finish when timer behaviour matches a test ROM or hand trace.

**Mappers.** MBC1 first, then MBC3 (with battery RAM), then MBC5. Banking is a pure function of
bank register and address; test it exhaustively. Finish when a legal MBC1 homebrew ROM boots.

**The PPU.** Background layer first: tile data, scroll registers, line timing. Then the window,
then sprites with priority and per-line limits. Implement the LCD mode progression and
VBlank/STAT interrupts. Finish on dmg-acid2 and one legal homebrew scene, with a frame rendered
to a buffer and saved as an image.

**Input and interrupts.** The joypad register, the VBlank and STAT interrupt paths, and halt.
Finish when a legal ROM reacts to input and pauses correctly on halt.

## Living room

**Sound.** The four DMG channels, envelopes, sweeps, wave RAM, mixers, then a ring buffer of
samples from Go Algorithms' queue topic. Optional until the rest is fun; prove one channel first.

**The frontend.** A window showing the framebuffer at 59.7 frames per second, keyboard input
mapped to the joypad, and a pause key. Compare frame timing against a simple drawing cost.

**Performance and polish.** Measure per-frame cost with doubling tables, cut the hot path,
then save states and battery RAM files. Optional: a small disassembler tool after the first
manual one works.

## Readiness

At the May 2027 checkpoint, the owner demonstrates any quest by tracing its mechanism by hand,
naming the failing test ROM case that guards it, and diagnosing a seeded fault in one instruction
or register path. The coach writes the summary from demonstrated work.
