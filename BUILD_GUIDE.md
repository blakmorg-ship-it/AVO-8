# AVO Lang v0.12 / v0.13 preview firmware images

## Main v0.12 firmware

- `firmware.hex`
- Programs: `FIBONACCI`, `STRUCTPTR`, `HELLO`
- Use `DIR`, then `RUN FIBONACCI`, `RUN STRUCTPTR`, or `RUN HELLO`.
- `FIBONACCI` demonstrates bounded recursion and reports the stack status byte at `93EE`.
- `STRUCTPTR` demonstrates typed structures and global-data pointer access.

## Recommended v0.12 on-device test image

- `v0.12_test/firmware.hex`
- Programs: `MATHDEMO`, `MATHFUN`, `RAMFULL`, `HELLO`
- Use `DIR`, then `RUN MATHDEMO`, `RUN MATHFUN`, `RUN RAMFULL`, and `RUN HELLO`.
- `MATHDEMO`/`MATHFUN` exercise the table-free Q8.8 trig runtime.
- `RAMFULL` allocates all 8074 ordinary SRAM bytes available to a non-recursive program without math, numeric print, or PRNG workspace. After `RUN RAMFULL`, check:

```text
R 8000 01  -> 11
R 8FFF 01  -> 1F
R 902D 01  -> 2A
R 99FF 01  -> 36
R 9A46 01  -> 41
R 9FFC 01  -> 4C
```

The `programs.map` file reports each image's RAM usage, free RAM, system reservations, recursion-frame reservation, and allocated ranges.

## Terminal UI demonstration firmware

- `terminal_ui_firmware.hex`
- Program: `TERMINALUI`
- Use `RUN TERMINALUI` or start at its ROM entry after flashing.
- Press `1` for the greeting, `2` for system status, and `ESC` to return to Monitor Plus.

## Compatibility regression firmware

- `compat_firmware.hex`
- Programs: `MATHDEMO`, `MATHFUN`, `HELLO`, `DEVICE`

## v0.8 compatibility image

- `v08_firmware/firmware.hex`
- Programs: `HELLO`, `DEVICE`, `PRINTTEST`, `I32DIVTST`

All images pass the instruction-level emulator regression suite, including ROM placement and Intel HEX checksums. No physical AVO-8 validation has been performed for this preview. Flash the recommended test image only after backing up the current ROM image.

## v0.13 extended-math image

- `build/v013_math/firmware.hex`
- Program: `MATHV013` (single-program image)
- Use `DIR`, then `RUN MATHV013`.
- Demonstrates `atan`, `atan2`, `tan`, `log`, `exp`, fractional `pow`, and the `0x93EF` domain status.
- The compiler may reject larger multi-program catalogues if a required relocated math section cannot fit into a remaining contiguous ROM interval.

All preview images were checked in the instruction-level emulator. No physical AVO-8 validation is claimed.

## v0.13 compiler optimization images

Optimized two-program image (`MATHV013` followed by `HELLO`):

```bash
python comp.py --progfile examples/math_v013_demo.prog examples/hello.prog \
  --output build/v013_optimized/firmware.hex --asm-dir build/v013_optimized/asm
```

Monitor sequence: `DIR`, `RUN MATHV013`, `RUN HELLO`. The linker includes only runtime features referenced by the program set. The current verified image maps `MATHV013` at `0x3000` and `HELLO` at `0x3F57`.

Constant-folding demo (no optional shared runtime):

```bash
python comp.py --progfile examples/constant_folding_demo.prog \
  --output build/v013_optimized/constant_folding_demo.hex \
  --asm-dir build/v013_optimized/constant_folding_asm
```

See `OPTIMIZATION_REPORT_v0.13.md` for measured code-size changes and the known ROM-fragmentation limitation.

## Build the dead-code / peephole demonstration

The optimized demonstration contains `DCEDEMO` and a regular `HELLO` companion:

```bash
python comp.py --progfile examples/dce_demo.prog examples/hello.prog \
  --output build/v013_dce/firmware.hex --asm-dir build/v013_dce/asm
```

The `DCEDEMO` entry program calls `calculate()`, which calls `leaf()`. The compiler retains both transitively reachable functions and removes the unused `unused_math`, `unused_heap`, and `unused_recursive` definitions after validating their source bodies. The result `43` is written little-endian to `0x9200`.

Use the monitor:

```text
DIR
RUN DCEDEMO
R 9200 02
RUN HELLO
```

Expected memory bytes at `0x9200–0x9201`: `2B 00`. The build map reports `dce_removed=unused_heap,unused_math,unused_recursive`, `heap=OFF`, and `stack_reserved=0000` for `DCEDEMO`.

For a comparison build that deliberately makes those feature users reachable through a runtime-false branch:

```bash
python comp.py --progfile examples/dce_demo_full_reference.prog \
  --output build/v013_dce/reference/firmware.hex \
  --asm-dir build/v013_dce/reference/asm
```

The comparison source keeps math, heap and recursion dependencies linked; it writes the same observable result (`43`) but reserves the related workspace. This image is for controlled size/resource comparison, not for normal use. Detailed size and optimization data are in `DCE_PEEPHOLE_v0.13.md`.


## v0.13 debugger-symbol demonstration

Build the sample with a companion program:

```bash
python comp.py --progfile examples/debug_symbols_demo.prog examples/hello.prog \
  --output build/v013_debugger_demo/firmware.hex \
  --asm-dir build/v013_debugger_demo/asm
```

The image contains `DBGDEMO` and `HELLO`. Use `DIR`, `RUN DBGDEMO`, and `RUN HELLO` in Monitor Plus. After compilation, inspect:

- `build/v013_debugger_demo/debug_symbols.map` — human-readable symbol addresses and types.
- `build/v013_debugger_demo/debug_symbols.json` — machine-readable symbol records.
- `build/v013_debugger_demo/programs.map` — per-program RAM/ROM allocation.

The demo includes global scalars, an indexed array, structure fields, a normal function, and recursive depth frames. The sidecar maps are host-side metadata; they are not loaded by Monitor Plus. To inspect global variables and arrays live through the existing `R` command, start the host utility (use the same TCP endpoint as your Telnet terminal):

```bash
python avo_debugger.py --host 192.168.1.50 --port 23 \
  --symbols build/v013_debugger_demo/debug_symbols.json --program DBGDEMO
```

At the `avo>` prompt, use `RUN DBGDEMO`, then `V counter`, `V result`, `V meter.current`, or `A samples`. `LIST` lists global symbols; `USE NAME` switches the symbol table for a different program in the same build. See `HOST_DEBUGGER_v0.13.md` for the full command reference and limitations. The host utility owns its TCP connection, so do not type into a second terminal session at the same time.


## Complete AVO-8 assembler instruction set

The assembler supports all 43 opcode byte encodings: nine base/control instructions, two immediate loads (`LDI A` / `LDI B`), and all 32 74181 ALU functions (`A0`–`BF`). Build the 32-operation smoke image and listing with:

```bash
python mycpu_assembler.py examples/alu_all_ops.asm --mode rom \
  --output build/isa/alu_all_ops.hex --listing build/isa/alu_all_ops.lst
```

The program executes each ALU opcode with fixed test operands and stores its result in `9100`–`911F`. Run `python tests/test_full_isa.py` to verify every encoding, operation and Z/N flag in the emulator. `build/isa/alu_all_ops.hex` is an assembly test image only, not a full Monitor Plus firmware; do not program it over a working ROM without first preserving the existing image and checking the target ROM range. See `AVO8_INSTRUCTION_SET.md` for the opcode table.