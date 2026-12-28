# AVO Lang v0.13 — DCE / peephole milestone build info

## Optimized test firmware

- HEX: `build/v013_dce/optimized/firmware.hex`
- Programs: `DCEDEMO`, `HELLO`
- `DCEDEMO`: entry `0x3000`, size `0x0420` (1,056 bytes), heap OFF, recursion stack reservation `0x0000`.
- `HELLO`: entry `0x3420`, size `0x0137` (311 bytes), heap OFF.
- Map: `build/v013_dce/optimized/programs.map`
- Monitor commands: `build/v013_dce/optimized/load_commands.txt`
- `DCEDEMO` removes `unused_heap`, `unused_math`, and `unused_recursive`; `peephole=17`.
- Optional shared runtime payload: 0 bytes.

Monitor test:

```text
DIR
RUN DCEDEMO
R 9200 02
RUN HELLO
```

Expected little-endian bytes at `0x9200`: `2B 00` (decimal 43). The emulator run returned to the Monitor Plus prompt after both programs.

## Feature-retained reference firmware

- HEX: `build/v013_dce/reference/firmware.hex`
- Program: `DCEFULL`, entry `0x3000`, size `0x1038` (4,152 bytes).
- Shared runtime payload: 11,784 bytes.
- Heap: `0x93F3–0x99FF`, 1,549 bytes.
- Recursion stack reservation: `0x0A00`.
- Map: `build/v013_dce/reference/programs.map`.
- The comparison source explicitly references the same optional-feature functions behind a runtime-false branch so their code and runtime dependencies remain reachable. It produces the same result `43` at `0x9200`.

## Comparison

| Metric | Feature-retained reference | Optimized DCE image |
|---|---:|---:|
| Program ROM bytes | 4,152 | 1,056 |
| Shared runtime payload bytes | 11,784 | 0 |
| Heap | 1,549 bytes | OFF |
| Stack reservation | 2,560 bytes | 0 |

Program ROM code is approximately 74.6% smaller in this controlled demonstration. Measurements are from generated Intel HEX / map files and the instruction-level emulator, not physical hardware benchmarks.

## Debugger groundwork continuation

Every build now writes two additional sidecars next to `firmware.hex`:

- `debug_symbols.json` — versioned machine-readable symbol records.
- `debug_symbols.map` — human-readable symbols and SRAM address map.

They cover global data, typed arrays, structure fields, function parameters/locals/return slots, and recursive frame slots. They are not embedded into firmware and do not enable interactive monitor inspection yet. The new regression is `tests/test_debug_symbols.py`.