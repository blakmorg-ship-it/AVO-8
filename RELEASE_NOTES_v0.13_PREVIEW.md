# AVO Lang v0.13 — release notes (development preview)

## Included

- Replaced the old 8-bit/256-element dynamic array dispatch with a 16-bit index calculation path. Individual arrays remain contiguous allocations and cannot span system-reserved SRAM gaps.
- Added compile-time folding for literal index expressions (`+`, `-`, shifts) and compile-time range diagnostics.
- Added runtime bounds checks for signed and unsigned 16-bit index variables.
- Added dynamic load/store for `byte`, `int16`, `uint16`, `q8_8`, and `int32` array elements.
- Added a shared compact ROM effective-address routine at `0x7500` and per-program RAM byte-access trampolines at `0x9A46–0x9A58`.
- Added a per-run sticky array bounds status at `0x93ED`; invalid reads return zero and invalid writes are ignored.
- Added optional per-program `alloc(size)` / `free(pointer)` with first-fit allocation, block splitting, and coalescing of adjacent free blocks.
- Added two-byte heap block headers, exact-base free validation, double-free detection, metadata-size checks (including detection of deliberately corrupted headers), and out-of-memory reporting.
- Added heap-safe `read_ptr` / `write_ptr` checks for addresses into live heap payloads.
- Reserved heap scratch and an arena only for programs that use `alloc` or `free` or declare mutable string variables; ROM-only literal output and literal-only `strlen`/`strcmp` remain heap-free.
- Added dynamically relocated heap ROM sections so a four-program firmware image can include a heap-using program without conflicting with Monitor Plus or the existing math runtime.
- Preserved direct execution from ROM and the existing Monitor Plus program-entry/return flow.
- Added `string` variables as two-byte heap descriptors and NUL-terminated ASCII payloads; ROM literals are embedded into the program ROM image.
- Added `strlen()` (16-bit length), `strcmp()` (signed `-1/0/+1` result), string assignment by copy, `strcpy()`, `strcat()`, `free(string)`, `print()` / `println()`, and checked 16-bit character indexing.
- Made string replacement transactional: allocate and copy the new content before freeing the previous buffer, preserving the old value on OOM and making self-concatenation safe.
- Added rejection diagnostics for UTF-8/non-ASCII and embedded-NUL literals, string arrays/struct fields, content `==`/`!=`, string-returning functions, ROM literal arguments to string parameters, and mutation/free of read-only string parameters.

- Added algorithmic Q8.8 `atan()` and `atan2()` with quadrant reconstruction and no lookup tables.
- Added `log()` using binary range normalization and a compact atanh-style series.
- Reworked/added `exp()` with ln(2) range reduction, a short Taylor recurrence and binary scaling.
- Added general runtime `pow(base, exponent)`, including fractional exponents for positive bases and signed results for negative bases with integer exponents.
- Added domain, divide-by-zero and overflow reporting through `0x93EF`; the new math workspace is conditionally reserved.
- Split the advanced math routines into independently relocatable ROM sections so they can be placed around the monitor catalog and other runtime code.
- Added a combined `MATHV013` firmware example and execution coverage for all six extended functions.
- Added integer-only constant folding for literal `byte`, `int16`, `uint16`, and `int32` expressions using addition/subtraction, bitwise operations, unary invert, and shifts. Folded values preserve target-width wrap and signed right-shift semantics; Q8.8 and multiply/divide expressions remain on their existing runtime paths.
- Added feature-based link-time elimination of unused shared runtime sections. Trig, `sqrt`, inverse trig, `log/exp/pow`, Q8.8 multiply/divide, `int32` math, numeric formatting, dynamic array addressing, and heap sections are included only when the linked program set needs them.
- Added reachability-based dead-function elimination for top-level functions. The compiler retains functions reachable from program entry through direct calls, removes unreachable function code, and excludes their otherwise-unused heap/stack/math runtime requirements.
- Added a pre-DCE validation pass for all function bodies and signatures. Errors in dead functions remain compile-time errors and are not hidden by optimization.
- Added conservative peephole rewrites: jump/conditional branch to the immediately following label, straight-line code after unconditional jump up to the next label, and immediately overwritten immutable-ROM loads.
- Peephole deliberately preserves absolute RAM/system reads and stores; it does not reorder memory operations.
- Added `tests/test_dce_peephole.py`, `examples/dce_demo.prog`, and a reachable-reference example `examples/dce_demo_full_reference.prog`.
- Added an optimized `DCEDEMO` + `HELLO` ROM image and a reference image used to quantify eliminated code/runtime and RAM reservations.
- Added `tests/test_constant_folding.py` and `tests/test_runtime_selective_link.py`, plus `examples/constant_folding_demo.prog`.
- Added an optimized two-program `MATHV013` + `HELLO` firmware image; both programs execute sequentially through Monitor Plus `DIR`/`RUN`.
- Added a standalone `CFOLDDEMO` Intel HEX example; the emulator checks its exact SRAM result bytes.
- Measured shared-runtime payload reductions after selective linking: 22.1% for `MATHV013`, 72.1% for `HEAPDEMO`/`STRINGS`, and zero optional shared-runtime bytes for `HELLO`.
- Retained linker diagnostics for ROM fragmentation: a mixed advanced-math + heap image may still fail if a required contiguous runtime section cannot fit in any available ROM interval.
- Added the host-side `avo_debugger.py` TCP/Telnet utility. Its local `V`, `A`, `LIST`, and `USE` commands consume `debug_symbols.json` and use the existing Monitor Plus `R` command to inspect global variables, structure fields, and arrays without changing target firmware or SRAM usage.
- Added `HOST_DEBUGGER_v0.13.md` and `tests/test_debugger_client.py`; the test validates the Telnet stream, multi-row and chunked memory reads, value decoding, and actual Monitor Plus READ output in the CPU emulator.

## String constraints and status

- Strings are ASCII-only and NUL-terminated. UTF-8 and embedded NUL are rejected; there is no separate stored length/capacity in the two-byte descriptor.
- A mutable `string` variable owns a heap payload; a ROM literal used only by direct output or literal-only `strlen`/`strcmp` does not enable a heap.
- `strcmp` returns signed `int16` `-1`, `0` or `+1`; compare by content through `strcmp`, because `==` / `!=` string operators are rejected.
- `s = other` copies content and does not alias descriptors. `strcpy` / `strcat` accept a mutable destination variable and a string variable or ROM literal source. Self-concatenation is safe.
- Replacement allocates the new buffer before releasing the old one. This preserves the original value on OOM but temporarily requires enough heap for both values. Explicit `free(s)` is required when the buffer is no longer needed; there is no automatic scope cleanup.
- String parameters are read-only and accept only mutable string variables; ROM literal parameters, string return values, string arrays and string struct fields are unsupported.
- String character bounds errors use the shared status byte `0x93ED`; heap descriptor errors use heap status `0x93EC`.

## Heap constraints and status

- One heap arena is the largest remaining contiguous SRAM interval for the current program. The heap cannot span separated RAM intervals.
- There is no compaction. First-fit allocation and adjacent-free-block coalescing limit but do not eliminate external fragmentation.
- `free` accepts only the exact pointer returned by `alloc`; `free(0)` is harmless.
- `alloc(0)` returns zero and sets status `5`. Other status values are documented in `README_AVO_LANG_v0.13.md`; the status byte is `0x93EC`.
- The block header is two bytes: 15-bit total block size (including the header) plus an allocated flag in the high bit.

## Complete AVO-8 assembler ISA

The standalone assembler now supports 43 opcode encodings: nine base/control instructions, immediate `LDI A` (`81`) and `LDI B` (`41`), and all 32 74181 ALU opcode encodings (`A0`–`BF`). Existing mnemonic byte values are preserved. The instruction-level emulator models immediate loads and each ALU result, including the existing `Z`/`N` flag updates. See `AVO8_INSTRUCTION_SET.md`; the complete ALU opcode test is `tests/test_full_isa.py`, and `tests/test_ldi.py` covers the immediate loads. See `AVO8_INSTRUCTION_SET.md`; the complete opcode test is `tests/test_full_isa.py`.

## Compatibility and regression

The v0.12 language/runtime and Monitor Plus behavior remains the baseline. The original 30 standalone executable test scripts were reported passing in the instruction-level emulator. The debug-symbol and host-debugger continuations add `test_debug_symbols.py` and `test_debugger_client.py`; both pass. The host tool provides local `V`, `A`, `LIST`, and `USE` commands via existing Monitor Plus `R`, without changing firmware. The current targeted rerun also passed DCE/peephole, selective-link, Monitor Plus compatibility, dynamic arrays, strings, extended math, and integrated heap examples. The full 32-script suite was not rerun as one batch, and the heavy `test_heap_runtime.py` scenario was not newly reverified in this continuation. See `VALIDATION_REPORT_v0.13.md`.

## Not yet included

This is not the complete v0.13 feature set described in the development request. There is no UTF-8/advanced string support, no multidimensional array syntax, no general control-flow graph optimizer or broad peephole optimizer suite, and no new monitor commands for variable/array/string inspection. The monitor source remains unchanged. Advanced runtime sections may fail to fit if a large monitor catalog and program set fragment the available ROM into holes smaller than a required section; the compiler reports this instead of emitting an overlapping image.

## Build and verification

- Integrated heap image: `build/v013_heap/firmware.hex`.
- Generated program map: `build/v013_heap/programs.map`.
- Load commands: `build/v013_heap/load_commands.txt`.
- Generated monitor/program/runtime assembly and listings: `build/v013_heap/asm/`.
- Emulator: original 30-script baseline previously passed; the debug-symbol and host-debugger tests pass. Targeted continuation tests passed; the full 32-script suite was not rerun as one batch. See `VALIDATION_REPORT_v0.13.md`.
- String demo image: `build/v013_strings/firmware.hex` (`STRINGS`, `HELLO`), tested directly and through Monitor Plus `DIR`/`RUN`.
- Extended math image: `build/v013_math/firmware.hex` (`MATHV013`), all six new/extended math operations tested directly from ROM and through Monitor Plus `DIR`/`RUN`.
- Optimized multi-program image: `build/v013_optimized/firmware.hex` (`MATHV013`, `HELLO`) verified sequentially through Monitor Plus `DIR`/`RUN`.
- Constant-folding example image: `build/v013_optimized/constant_folding_demo.hex` (`CFOLDDEMO`), verified against the exact expected SRAM bytes.
- Optimization measurements and build details: `OPTIMIZATION_REPORT_v0.13.md`, `DCE_PEEPHOLE_v0.13.md`, `BUILD_INFO_v0.13_OPTIMIZATIONS.md`, `BUILD_INFO_v0.13_DCE.md`.
- Constant-folding example: `examples/constant_folding_demo.prog`.
- DCE/peephole example: `examples/dce_demo.prog`; comparison source: `examples/dce_demo_full_reference.prog`.
- Physical AVO-8: not tested as part of this preview.