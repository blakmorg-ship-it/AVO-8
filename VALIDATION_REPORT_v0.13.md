# AVO Lang v0.13 — validation report

## Environment and scope

Validation used the repository's instruction-level Python CPU emulator (`emu.py`) on generated Intel HEX images. It did **not** use a physical AVO-8 board. Each `tests/test_*.py` script is a self-running scenario; this repository does not use pytest discovery for these checks.

## Regression suite

The current tree contains **33 standalone test scripts**. All 33 were run individually or in bounded groups after the complete-ISA changes, and all emitted their `PASS` result. After a subsequent refactor that moved ALU evaluation into a module-level helper without changing its truth-table expressions, the full-ISA, Monitor Plus compatibility, DCE/peephole, heap runtime, strings, extended math, recursion and host-debugger tests were repeated successfully. In particular, the new/continued layers (`test_debug_symbols.py`, `test_debugger_client.py`, and `test_full_isa.py`) pass alongside the legacy compiler/runtime suite.

| Test | Result |
|---|---|
| `test_arrays.py` | PASS |
| `test_avo_runtime.py` | PASS |
| `test_bitwise.py` | PASS |
| `test_constant_folding.py` | PASS |
| `test_dce_peephole.py` | PASS |
| `test_debug_symbols.py` | PASS |
| `test_debugger_client.py` | PASS |
| `test_dynamic_ram.py` | PASS |
| `test_extended_math.py` | PASS |
| `test_full_isa.py` | PASS |
| `test_functions.py` | PASS |
| `test_heap_firmware_examples.py` | PASS |
| `test_heap_multilink.py` | PASS |
| `test_heap_runtime.py` | PASS |
| `test_int32.py` | PASS |
| `test_int32_div.py` | PASS |
| `test_int32_mul.py` | PASS |
| `test_inverse_trig.py` | PASS |
| `test_math_firmware.py` | PASS |
| `test_pointers.py` | PASS |
| `test_print.py` | PASS |
| `test_ram_workspace_reservations.py` | PASS |
| `test_rand.py` | PASS |
| `test_recursion.py` | PASS |
| `test_runtime_selective_link.py` | PASS |
| `test_strings.py` | PASS |
| `test_structs.py` | PASS |
| `test_table_free_trig.py` | PASS |
| `test_terminal.py` | PASS |
| `test_terminal_ui.py` | PASS |
| `test_v011_firmware.py` | PASS |
| `test_v013_dynamic_arrays.py` | PASS |
| `test_v08_firmware.py` | PASS |

One orchestration that attempted to run every script in one long shell command exceeded the outer execution budget. This is why the scripts were also run individually or in bounded groups; the final status above reflects their individual successful exits, not that timed-out orchestration. Tests use the instruction-level emulator. No physical AVO-8 hardware validation is claimed.

## Complete assembler instruction set

`tests/test_full_isa.py` (PASS) verifies all 32 one-byte ALU opcodes from `A0` through `BF`: assembler byte emission for every mnemonic, preservation of the original `ADD`/`SUB`/`AND`/`OR`/`XOR` encodings, the three-byte little-endian address instruction format, all ALU result functions for representative boundary/mixed-bit operands, and `Z`/`N` flag updates. It also assembles and executes `examples/alu_all_ops.asm`, checking the result bytes written to `9100`–`911F`.

The complete encoding reference is `AVO8_INSTRUCTION_SET.md`. The assembler now exposes all 41 opcode byte encodings (nine base instructions plus 32 ALU functions). This is an assembler/emulator update for the existing ISA and does not change the hardware schematic. The compiler code generator intentionally continues to emit only the ALU subset needed by the language implementation.

## Debug symbol export

`tests/test_debug_symbols.py` (PASS) verifies that each build emits `debug_symbols.json` and `debug_symbols.map` beside the firmware. The metadata includes global scalars, arrays with element counts and byte sizes, structure fields, non-recursive function parameters/locals/return slots, and recursive variables in each depth-specialized frame. It also checks a parameter that shares a name with a global variable, confirming that scoped records retain distinct SRAM addresses.

The symbol files are host-side sidecars only: they are not merged into Intel HEX, do not consume ROM/SRAM, and do not change instruction or function-call ABI. They are consumed by the separate host-side `avo_debugger.py` utility documented in `HOST_DEBUGGER_v0.13.md`; no native `V`/`A`/`S` commands are added to Monitor Plus itself.

## Host-side variable and array viewer

`tests/test_debugger_client.py` (PASS) validates Telnet option negotiation, prompt detection, parsing of Monitor Plus `R` output, typed scalar decoding, structure-field access, multi-row array reads, and splitting requests larger than the monitor's 99-byte per-command count. It also runs the generated `DBGDEMO` firmware through the instruction-level emulator, issues actual Monitor Plus commands `RUN DBGDEMO` and `R`, and checks that the returned bytes match the source symbol map.

The host tool implements local `V`, `A`, `LIST`, and `USE` commands over TCP/Telnet. Monitor commands are passed through. It supports `byte`, `int16`, `uint16`, `int32`, `q8_8`, global scalars, structure fields, and fixed-size arrays. It displays string descriptors as pointers, but does not yet read string payloads or infer live function/recursive frames. The test uses a socket-level Monitor Plus test double as well as the actual emulator firmware; no physical TCP/UART bridge is claimed.

## Compiler and ROM optimization tests

`tests/test_constant_folding.py` executes literal-only integer expressions for `byte`, `int16`, `uint16`, and `int32`, including width wrap, bitwise NOT, shifts, and signed arithmetic right shift. The test checks the actual result bytes in SRAM, confirms that no shared optional runtime is linked for the constant-only program, and compares a folded sample (`0x1D` bytes) with its runtime-variable counterpart (`0x4D` bytes).

`tests/test_runtime_selective_link.py` builds several feature profiles and inspects the generated shared-runtime assembly/HEX: a trivial `HELLO` image has no shared-runtime bytes; a dynamic-array image gets only constants and the array-address helper; a heap program links the allocator without unrelated math; the math demo links the functions it calls but omits unused `sqrt` and `int32` division. It also executes `MATHV013` and `HELLO` sequentially in one optimized ROM image through Monitor Plus `DIR`/`RUN`.

Measured shared-runtime payloads from the retained pre-optimization images and the current optimized builds:

| Program | Previous runtime bytes | Optimized runtime bytes | Reduction |
|---|---:|---:|---:|
| `MATHV013` | 17,415 | 13,566 | 22.1% |
| `HEAPDEMO` | 16,318 | 4,546 | 72.1% |
| `STRINGS` | 16,318 | 4,546 | 72.1% |
| `HELLO` | Full common runtime | 0 | All optional shared runtime omitted |

These are linker/emulator image measurements, not physical AVO-8 benchmarks.

## Heap tests

`tests/test_heap_runtime.py` compiles and executes dedicated programs to check:

- allocation and returned payload address;
- payload `read_ptr` / `write_ptr` access;
- free and reuse of a fully coalesced arena;
- fragmented allocations and first-fit behavior;
- out-of-memory (`alloc` returns zero, status `1`);
- zero-size allocation (status `5`);
- invalid free pointer (status `2`), double free (status `3`) and null free;
- rejection of reads/writes at or beyond payload bounds;
- detection of deliberately corrupted block-size metadata (status `4`);
- coexistence of heap with a dynamically indexed array larger than 256 elements;
- coexistence of heap pointers with the existing static-global pointer path;
- coexistence with recursion frames and the existing recursion-overflow status byte.

`tests/test_heap_multilink.py` builds four programs in one ROM image. Only the first uses `alloc/free`; the other three are mapped with `heap=OFF`. All four are executed directly from their ROM entries and then sequentially through Monitor Plus `DIR`/`RUN`. This verifies the sectioned heap runtime fits fragmented ROM without overwriting the monitor or math runtime.

`tests/test_heap_firmware_examples.py` rebuilds the shipped example image and checks the observable results of `HEAPDEMO`, `HEAPFRAG`, `HEAPARRAY` and `HELLO`, both individually and as one sequential monitor session.

## Array regression

`tests/test_v013_dynamic_arrays.py` verifies arrays larger than 256 elements, `uint16` indices, index expressions, all five existing array element types (`byte`, `int16`, `uint16`, `q8_8`, `int32`), negative and out-of-range indices, compile-time bounds diagnostics, adjacent-array canaries, and direct ROM execution.

## String runtime tests

`tests/test_strings.py` compiles and executes the following scenarios in the instruction-level emulator:

- ROM-only literal printing, `strlen` and `strcmp`; confirms `heap=OFF` when no mutable string object is used.
- Mutable string initialization, UART output, `strlen`, `strcmp`, `strcpy`, `strcat`, self-concatenation, assignment by copy, explicit `free`, and printing an empty descriptor.
- 16-bit dynamic character indexing, mutation, negative/out-of-range reads and writes; invalid accesses return zero / are ignored and set the shared status byte `0x93ED`.
- A 300-byte string literal and a 16-bit length result.
- OOM during concatenation; the original descriptor and content are preserved and heap status is `1`.
- Uninitialized string descriptors, read-only string function parameters, and invalid nonzero descriptor detection (heap status `2`).
- Compile-time diagnostics for non-ASCII and embedded-NUL literals, ROM literals passed to string parameters, string-returning functions, string arrays/struct fields, content `==`, writable string parameters and freeing string parameters.
- A multi-program ROM image in which a string-enabled program and a regular `heap=OFF` program are both launched through Monitor Plus `DIR`/`RUN`.

The demonstration image `build/v013_strings/firmware.hex` contains `STRINGS` and `HELLO`. It was tested both directly from its ROM entry and through the monitor. Expected visible output includes `Hello, AVO`, `aVO`, `match`, `Reset`, and the final heap status `0`; the companion `HELLO` runs normally after the string program returns.

String implementation limitations are intentional and documented: ASCII only, NUL-terminated, no string arrays/struct fields/return values, read-only string function parameters, no content `==`/`!=`, explicit `free`, and allocate-copy-free replacement which temporarily requires space for both old and new buffers.

## Integrated heap firmware

Built: `build/v013_heap/firmware.hex`

Four linked programs:

| Program | ROM entry | Size | Heap |
|---|---:|---:|---|
| `HEAPDEMO` | `0x3000` | `0x0646` | `0x8026–0x8FFF` |
| `HEAPFRAG` | `0x3646` | `0x0353` | `0x801C–0x8FFF` |
| `HEAPARRAY` | `0x3999` | `0x0519` | `0x82D9–0x8FFF` |
| `HELLO` | `0x3EB2` | `0x0138` | Off |

The image was executed through the emulator using `DIR`, `RUN HEAPDEMO`, `RUN HEAPFRAG`, `RUN HEAPARRAY`, and `RUN HELLO`. Results were checked per program before the next `RUN` reused SRAM:

- `HEAPDEMO` prints payload value `66` and success status `0`.
- `HEAPFRAG` successfully allocates a 4000-byte payload after adjacent blocks are freed/coalesced, fails a subsequent 100-byte request with status `1`, then frees the large block and returns status `0`.
- `HEAPARRAY` checks array elements `77` and `88` while simultaneously using a heap payload (`42`); its final status is `0`.
- `HELLO` prints its expected message and exits normally with heap disabled.

The monitor returns to the prompt after all four programs run in sequence. Program code remains in ROM; no program copy to SRAM is performed.

## Integrated string firmware

Built: `build/v013_strings/firmware.hex`

| Program | ROM entry | Size | Heap |
|---|---:|---:|---|
| `STRINGS` | `0x3000` | `0x1659` | `0x8065–0x8FFF` |
| `HELLO` | `0x4659` | `0x013A` | Off |

The `STRINGS` program was executed directly from its ROM entry and through the monitor. Its output included:

```text
ROM literal: no heap needed for this literal
Hello, AVO
10
aVO
match
Reset

0
```

The monitor then ran `HELLO`, which printed its usual greeting and returned to the prompt. The second program is mapped with `heap=OFF` and successfully reuses the RAM after `STRINGS` returns. The test image ends well before the `0x4FFF` program-window limit.

## Prior v0.13 array firmware

The array-focused image `build/v013/firmware.hex` remains in the project. Its `ARRV013` stress-test and `HELLO` companion have the original v0.13 dynamic-array test coverage.


## Extended mathematical runtime tests

`tests/test_inverse_trig.py` validates `atan()` across the signed Q8.8 range, `atan2()` across quadrants/axes/extreme inputs, finite `tan()` points, and the `(0,0)` domain case. The committed grid observes at most 1 LSB error for `atan2` and finite `tan` values.

`tests/test_extended_math.py` links all six functions (`atan`, `atan2`, `tan`, `log`, `exp`, `pow`) into one ROM program, then executes precision and status grids:

- `log`: positive values from the smallest positive raw Q8.8 value through large values; maximum observed error 3 LSB. `log(0)` and `log(negative)` return zero/status `2`.
- `exp`: negative/positive values, underflow and overflow; maximum observed error 22 LSB and maximum relative error 0.1167% on the committed grid. Positive overflow saturates/status `3`.
- `pow`: integer and fractional exponents, positive and negative bases, negative exponents, zero special cases, domain errors and overflow; maximum observed error 16 LSB on the committed mixed grid. The regression includes `0.25^1.5 = 0.125` to cover the negative-log/positive-exponent boundary.
- `tan`: a quantized cosine zero reports divide-by-zero status `1`.

`tests/test_math_firmware.py` rebuilds `examples/math_v013_demo.prog`, verifies all six functions in one program, and checks both direct execution from the ROM entry and the Monitor Plus `DIR` / `RUN MATHV013` path. Its visible output includes `atan(1)=0.78`, `atan2(1,-1)=2.35`, `tan(0.5)=0.54`, `log(2)=0.69`, `exp(1)=2.71`, `pow(1.5,2.5)=2.71`, and the `log(-1)` domain status `2`.

The extended-math demo is built in `build/v013_math/firmware.hex` as a standalone image, and its optimized two-program variant with `HELLO` is built in `build/v013_optimized/firmware.hex`. A mixed image that combines the full advanced-math runtime with a heap-enabled string/allocator program can still fail placement: the remaining free intervals may be smaller than the current largest heap runtime section (1606 bytes). The linker reports this condition instead of emitting an overlapping image.

## Limitations

The tests validate only implemented behavior. They do not validate features that remain absent: UTF-8/advanced string features, multidimensional arrays, general control-flow graph optimization, broader peephole optimizer passes, native monitor inspection commands, string-payload viewing, or active function-frame selection. Heap allocation is limited to one contiguous arena per program and does not compact live blocks. No physical AVO-8 hardware validation is claimed.

## Compiler optimization milestone images

The optimized two-program build `build/v013_optimized/firmware.hex` was rebuilt after the final compiler changes and run through the emulator with the command sequence `DIR`, `RUN MATHV013`, `RUN HELLO`. It printed the expected values for all six math functions, reported the expected `log(-1)` domain status, then printed the normal HELLO output and returned to the Monitor Plus prompt. Its map places `MATHV013` at `0x3000` (size `0x0F57`) and `HELLO` at `0x3F57` (size `0x013A`).

The constant-folding example `build/v013_optimized/constant_folding_demo.hex` was executed directly from ROM. The byte sequence written at `0x9200–0x920D` matched the expected result exactly: `00 AA 25 10 FC FF 00 00 00 80 FF FF FF FF`. Its map reports size `0x0114`, and the selected shared-runtime HEX contains no payload.

Additional optimized standalone profiles were linked and executed: `HEAPDEMO` (shared runtime 4,546 bytes) and `STRINGS` (shared runtime 4,546 bytes). Both retain the existing heap behavior and produce their expected output under Monitor Plus `DIR`/`RUN`.

## Dead-code elimination and peephole validation

The regression suite now contains **30** standalone executable scripts. The new `tests/test_dce_peephole.py` covers direct-call graph reachability, transitive calls, dead math/heap/recursive functions, resource/runtime omission, actual machine execution, conservative peephole transformations, and diagnostics in unreachable function bodies. The final validation-order change was followed by reruns of `test_dce_peephole.py`, `test_recursion.py`, `test_strings.py`, and `test_functions.py`; all passed.

### Demonstration firmware

Optimized image: `build/v013_dce/optimized/firmware.hex`.

| Program | ROM entry | Size | Heap | Stack reservation |
|---|---:|---:|---|---:|
| `DCEDEMO` | `0x3000` | `0x0420` | OFF | `0x0000` |
| `HELLO` | `0x3420` | `0x0137` | OFF | `0x0000` |

`DCEDEMO` retains `leaf()` and `calculate()` through the transitive call graph and removes `unused_math`, `unused_heap`, and `unused_recursive`. Its image has no optional shared-runtime payload. The emulator ran `DIR`, `RUN DCEDEMO`, `RUN HELLO`, and returned to the monitor. `DCEDEMO` wrote `[0x2B, 0x00]` to `0x9200–0x9201`; `HELLO` then printed its expected greeting and loop-complete output.

Reference image: `build/v013_dce/reference/firmware.hex`. The comparison source explicitly references the otherwise unused functions behind a runtime-false branch. The emulator executed `DCEFULL`, and it wrote the same `[0x2B, 0x00]` result to `0x9200–0x9201`.

| Measurement | Reference | Optimized |
|---|---:|---:|
| Program ROM code | 4,152 bytes | 1,056 bytes |
| Shared runtime payload | 11,784 bytes | 0 bytes |
| Heap arena | 1,549 bytes | OFF |
| Recursion stack reservation | 2,560 bytes | 0 bytes |

Program code shrank by approximately 74.6% in this demonstration. It is a controlled comparison showing the cost of retaining those optional feature users, not a universal program-size guarantee.

### Peephole rules exercised

- Unconditional and conditional jump to the immediately following label.
- Straight-line instructions after an unconditional jump, up to the next label.
- A symbolic immutable-ROM load immediately overwritten in the same register.
- Preservation of absolute RAM/system reads and stores.
- Errors inside unreachable acyclic and recursive functions remain compile-time diagnostics.

The final 30-script regression pass was run in bounded groups/individual processes. The four tests most affected by the final diagnostics-validation adjustment were rerun afterwards and passed. All generated demo firmware was executed in the instruction-level emulator; no physical AVO-8 board test was performed.