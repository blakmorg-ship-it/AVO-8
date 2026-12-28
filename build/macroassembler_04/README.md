# Rebuilt AVO Lang v0.13 firmware profiles — MacroAssembler 0.4

- `arrays/firmware.hex` — recommended initial test image (`ARRV013`, `HELLO`).
- `heap/firmware.hex` — heap allocator / fragmentation / array coexistence tests.
- `strings/firmware.hex` — mutable string runtime tests.
- `math/firmware.hex` — extended math test program.

Each profile directory contains `programs.map`, `load_commands.txt`,
`debug_symbols.map`, `debug_symbols.json`, `build.log`, and an `asm/` directory
with source, HEX and listing files. See `../../BUILD_INFO_MACROASSEMBLER_0.4.md`
for the build and validation report.