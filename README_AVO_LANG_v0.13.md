# AVO Lang v0.13 — development preview

> **Scope:** this is a working v0.13 development preview, not the complete feature set requested for a final v0.13 release. It extends v0.12 with checked 16-bit dynamic array indexing, an optional per-program `alloc(size)` / `free(pointer)` heap, an ASCII string runtime, table-free Q8.8 math functions, integer constant folding, and feature-based optional-runtime elimination. Reachability-based elimination of unused top-level functions and a conservative machine-code peephole pass are implemented and tested. This continuation adds compiler-generated debug symbol sidecars and a host-side viewer for global variables and arrays; native Monitor Plus inspection commands and multidimensional arrays are still **not implemented**.

AVO Lang is a small Python-like compiled language for the custom 8-bit AVO-8 CPU. Programs are compiled to native AVO-8 machine code, stored in ROM, and run directly from ROM using Monitor Plus `DIR`/`RUN`. Global variables, arrays, function slots and runtime workspace are assigned absolute SRAM addresses by the compiler for each program. Since the monitor executes one program at a time, subsequent programs can reuse those physical SRAM addresses.

## v0.13 preview changes

- Dynamic array indices are 16-bit and accept `byte`, `int16` and `uint16` values.
- Index expressions are supported where the existing expression backend supports them, including `index + 1`.
- Dynamic accesses work with `byte`, `int16`, `uint16`, `q8_8` and `int32` elements.
- Arrays are no longer limited to 256 elements for dynamic indexing. Each array must still occupy one contiguous free SRAM interval; its maximum length is therefore the largest contiguous per-program RAM block after system/runtime reservations, not the sum of all disjoint free ranges.
- Literal and constant-folded out-of-range indices are compile-time errors.
- A dynamic out-of-range read returns zero; a dynamic out-of-range write is ignored. Both set the shared sticky per-run array/string bounds diagnostic byte at `0x93ED` to `1`. Program entry clears this status byte.
- When at least one array uses a non-constant index, a shared ROM routine at `0x7500` calculates `base + index * element_size`. It is not linked into programs that do not need dynamic array addressing. The program uses a small private RAM read/write trampoline at `0x9A46–0x9A58` only when indirect byte access is required; no dedicated indexed-memory ISA instruction was needed for that helper.
- Dynamic-array address scratch is reserved only for dynamic array indexing; the byte trampoline is reserved only when array, heap, or indirect ROM-string byte access requires it.
- Added optional `alloc(size)` / `free(pointer)` for programs that call either function. The allocator operates only inside the current program's largest remaining contiguous SRAM interval. It uses two-byte block headers, first-fit allocation, splitting, and coalescing of adjacent free blocks. Programs that do not use the heap reserve no heap scratch or arena.
- Added `string` variables as two-byte heap pointers, NUL-terminated ASCII content, ROM string literals, `strlen`, `strcmp`, `strcpy`, `strcat`, `free(string)`, UART output and checked 16-bit character indexing. ROM-only literal printing/comparison/length operations do not enable a heap.
- The compiler emits `debug_symbols.json` and `debug_symbols.map` beside each firmware build. These sidecars describe global variables, structure fields, arrays, function parameters/locals/return slots, and depth-specific recursive frames without adding data to ROM or changing the program ABI. The host-side `avo_debugger.py` utility consumes the JSON sidecar and provides live global/field/array inspection through the existing Monitor Plus `R` command.

The runtime address calculation is iterative, so access time increases with the numerical index. It is intentionally compact in ROM and does not use a large lookup table.

## Complete AVO-8 assembler instruction set

The bundled assembler now supports 43 opcode encodings: nine base/control instructions, `LDI A` (`81`), `LDI B` (`41`), and all 32 74181 ALU functions (`A0`–`BF`). `LDI` is two bytes total and loads its following byte directly into A or B; absolute `LDA` / `LDB` remain three bytes. The assembler and emulator account for the immediate operand when resolving labels and branches. See [AVO8_INSTRUCTION_SET.md](AVO8_INSTRUCTION_SET.md) for the full table and the `examples/alu_all_ops.asm` smoke test.

The compiler emits `LDI A` / `LDI B` for compiler-generated one-byte constants where applicable, reducing ROM constant-pool reads. The full instruction set is also available when writing assembly directly with `mycpu_assembler.py`.

## Build the v0.13 test firmware

Requirements: Python 3.10+; no third-party Python packages.

```bash
python comp.py --progfile examples/dynamic_arrays_v013.prog examples/hello.prog \
  --output build/v013/firmware.hex --asm-dir build/v013/asm
```

The tested image contains two programs:

| Program | ROM entry | Size | Description |
|---|---:|---:|---|
| `ARRV013` | `0x3000` | `0x1C51` | Large arrays, 16-bit index expressions, supported element types and bounds checks |
| `HELLO` | `0x4C51` | `0x0138` | Basic `println`, loop and return to the monitor |

Use the generated `build/v013/load_commands.txt` after flashing the image:

```text
DIR
RUN ARRV013
RUN HELLO
```

Do not flash only `build/v013/asm/monitor_plus_dir_run.hex`; it does not contain the program images and the shared runtime. The complete image is `build/v013/firmware.hex`.

To build the heap milestone image (the one covered by the heap validation report):

```bash
python comp.py --progfile examples/heap_demo.prog examples/heap_fragmentation.prog \
  examples/heap_array_demo.prog examples/hello.prog \
  --output build/v013_heap/firmware.hex --asm-dir build/v013_heap/asm
```

This produces `HEAPDEMO`, `HEAPFRAG`, `HEAPARRAY`, and `HELLO`, plus `programs.map` and `load_commands.txt`. The recommended monitor sequence is:

```text
DIR
RUN HEAPDEMO
RUN HEAPFRAG
RUN HEAPARRAY
RUN HELLO
```

To build the string-runtime demonstration image (mutable strings plus a normal no-heap companion):

```bash
python comp.py --progfile examples/strings_demo.prog examples/hello.prog \
  --output build/v013_strings/firmware.hex --asm-dir build/v013_strings/asm
```

The image contains `STRINGS` followed by `HELLO`. Use `DIR`, `RUN STRINGS`, then `RUN HELLO`. The first program uses heap-backed mutable strings; `HELLO` remains `heap=OFF` and reuses the same physical SRAM after the first program returns.

To build the extended-math image:

```bash
python comp.py --progfile examples/math_v013_demo.prog \
  --output build/v013_math/firmware.hex --asm-dir build/v013_math/asm
```

The image contains `MATHV013`; use `DIR` and `RUN MATHV013`. It prints results for `atan`, `atan2`, `tan`, `log`, `exp`, `pow`, and a `log` domain-error status example.

The optimized linker also supports a verified two-program image in which the math demo is followed by a small no-heap companion:

```bash
python comp.py --progfile examples/math_v013_demo.prog examples/hello.prog \
  --output build/v013_optimized/firmware.hex --asm-dir build/v013_optimized/asm
```

This produces `MATHV013` at `0x3000` (`0x0F57` bytes) and `HELLO` at `0x3F57` (`0x013A` bytes). Both execute sequentially through `DIR`, `RUN MATHV013`, and `RUN HELLO`. A math program combined with a heap-enabled string/allocator program can still fail placement because the remaining ROM holes may be smaller than one required heap runtime section; this is a documented linker limitation, not a silently overlapping image.

To build the integer constant-folding demonstration (which intentionally has no optional shared runtime):

```bash
python comp.py --progfile examples/constant_folding_demo.prog \
  --output build/v013_optimized/constant_folding_demo.hex \
  --asm-dir build/v013_optimized/constant_folding_asm
```

The optimized two-program image and the constant-folding demo are also included under `build/v013_optimized/`. See `OPTIMIZATION_REPORT_v0.13.md` for measured runtime-payload sizes, supported fold semantics, test coverage, and limitations.

The full `ARRV013` stress-test program is large. It does not fit in the same 8 KiB program window together with all of the historical math demos; it is therefore built as a separate test image with `HELLO`. Existing compatibility images in `build/` are retained in the archive.

Every compiler build also writes `debug_symbols.json` (machine-readable) and `debug_symbols.map` (human-readable) next to `firmware.hex`. Global addresses are absolute SRAM locations. Function parameters and locals are labelled by function; recursive symbols are listed separately for each depth-specialized frame. Function-slot values are only meaningful while the corresponding function invocation is active. The files are build-time metadata and do not alter the firmware image. See `HOST_DEBUGGER_v0.13.md` for the TCP/Telnet host viewer. It implements local `V`, `A`, `LIST`, and `USE` commands without changing Monitor Plus firmware.

## Array example

```python
PROGNAME = "ARRV013"

items: array[byte, 700]
index: uint16 = 257
value: byte = 0

items[index] = 123
items[index + 1] = 234
value = items[index + 1]
println(value)

# An invalid access is safe and sets 0x93ED.
index = 700
value = items[index]       # value becomes zero
status: byte = read8(0x93ED)
println(status)
exit()
```

All arrays are still statically allocated in SRAM at compile time. Each individual array is contiguous and cannot cross protected/system gaps in the RAM map. “Dynamic index” means that the array element is selected at run time; it does **not** mean that the array itself is dynamically allocated.

## Dynamic memory: `alloc()` and `free()`

```python
PROGNAME = "HEAPDEMO"

p: uint16 = 0
value: byte = 0

p = alloc(16)              # request 16 payload bytes
if p != 0:
    write_ptr(p, 65)
    write_ptr(p + 1, 66)
    value = read_ptr(p + 1)
    println(value)         # 66
    free(p)                # pass the exact pointer returned by alloc()

status: byte = read8(0x93EC)
println(status)            # 0 means the last heap operation succeeded
exit()
```

`alloc(size)` returns a `uint16` pointer to the payload, or zero on failure. `free(pointer)` accepts only the exact payload-start pointer returned by `alloc`; `free(0)` is a no-op. `read_ptr` and `write_ptr` validate that a heap pointer addresses a live payload byte; an invalid heap read returns zero and an invalid heap write is ignored. The previous static-global pointer behavior remains available through the existing v0.12 compatibility path.

The heap uses a two-byte little-endian header per block. The low 15 bits encode the total block size, including the header; the high bit of the high byte marks an allocated block. A block must be at least three bytes (header plus one payload byte). First-fit search is used. A free block is split only when the remainder can hold another header and at least one payload byte. `free` coalesces adjacent free blocks in a forward scan. There is no compaction: free blocks separated by live allocations remain fragmented.

The heap error/status byte is `0x93EC` and is reset at program entry. Status values are:

| Value | Meaning |
|---:|---|
| `0` | Success / no heap error |
| `1` | Out of memory / no sufficiently large free block |
| `2` | Invalid/non-owned heap pointer (including stale string descriptor or invalid heap access) |
| `3` | Double free |
| `4` | Heap block metadata is corrupt |
| `5` | Zero-sized allocation request |

A heap is created for a program that calls `alloc` or `free`, or declares mutable `string` variables. ROM-only literal output and literal-only `strlen`/`strcmp` do not require a heap. After static globals, arrays, function slots, recursion frames, string descriptors/workspace, and conditional runtime reservations are assigned, the compiler gives the heap the **largest remaining contiguous free interval** in that program's SRAM map. It does not combine disjoint intervals. This compact design avoids a separate free-list table; each block costs two bytes of metadata. It is not a process-wide or shared heap: each program gets its own arena when run, and the next program can reuse those physical SRAM addresses.

## Strings

String variables use a two-byte descriptor containing a pointer to a NUL-terminated payload in the current program heap. The descriptor does not store a separate length or capacity. The current implementation is ASCII-only; UTF-8 and embedded NUL bytes are rejected at compile time. String arrays and string fields inside structs are not supported.

```python
PROGNAME = "STRINGS"

name: string = "AVO"          # mutable copy in heap; literal bytes are in ROM
message: string = "Hello"
length: uint16 = 0

print("ROM literal: ")         # emitted directly from ROM; no heap needed
println(message)              # reads the mutable heap string
length = strlen(message)      # uint16 length, excluding NUL

message = strcat(message, ", ")
message = strcat(message, name)
println(message)              # Hello, AVO

name[0] = 'a'                  # checked 16-bit dynamic character access
println(name)                  # aVO

if strcmp(name, "aVO") == 0:
    println("match")

message = strcpy(message, "Reset")
free(name)                     # clears the descriptor; later print is empty
exit()
```

Supported operations:

| Form | Behavior |
|---|---|
| `s: string = "text"` | Allocate mutable heap storage and copy the literal; an uninitialized `s: string` has a null/empty descriptor |
| `print("literal")`, `println("literal")` | Emit literal bytes directly from ROM without allocating a string object |
| `print(s)`, `println(s)` | Emit a mutable string from heap over UART |
| `strlen(s)` / `strlen("literal")` | Return a `uint16` byte length, excluding NUL |
| `strcmp(a, b)` | Return signed `int16`: `-1`, `0` or `+1`, comparing ASCII byte sequences |
| `s = other` | Copy the contents into a new allocation; does not alias the other descriptor |
| `strcpy(s, source)` | Replace `s` with a copy of a string variable or ROM literal |
| `strcat(s, source)` | Replace `s` with old contents followed by source |
| `s[index]` / `s[index] = 'x'` | Read/write one byte with a 16-bit bounds check |
| `free(s)` | Release the heap payload and clear the descriptor |

Use `strcmp(left, right)` for content comparison. String `==` and `!=` operators are deliberately rejected because descriptors are pointers, not content values. String function parameters are read-only and accept only a mutable string variable; passing a ROM literal as a function argument, mutating/freeing a string parameter, and returning a string from a function are not supported in this preview.

The shared string replacement routine uses allocate-copy-free ordering: it allocates and fills the new buffer before freeing the previous one. Thus self-concatenation is safe and an out-of-memory failure leaves the old string unchanged. The trade-off is temporary peak memory: a replacement can fail when there is not enough room for both the old and new buffers at once, even though freeing the old buffer first would make the final result fit. Strings must be explicitly freed when no longer needed; there is no automatic scope-based destruction. Repeated changes to different strings may fragment the heap, subject to the allocator's adjacent-block coalescing.

String bounds failures set the same sticky per-run diagnostic byte `0x93ED` used by dynamic arrays. An invalid read returns zero and an invalid write is ignored. The heap allocator's status remains at `0x93EC`; invalid/stale string descriptors are checked before rebuild operations and set heap status `2` (unless heap metadata corruption status `4` was already detected). ROM-only `strlen`/`strcmp` and literal output do not reserve a heap arena; mutable `string` objects do.

## Memory map relevant to this preview

### Physical SRAM

- SRAM: `0x8000–0x9FFF` (8 KiB).
- Fixed monitor/UART areas excluded from user allocation: `0x9000–0x902C`, `0x9A00–0x9A45`, and `0x9FFD–0x9FFF`.
- Ordinary user allocation ranges before optional runtime workspaces: `0x8000–0x8FFF`, `0x902D–0x99FF`, and `0x9A46–0x9FFC` (8074 bytes total).
- Recursive programs reserve the depth-specialized stack frames at `0x8000–0x89FF` and use the stack status byte at `0x93EE`.

### Conditional runtime reservations

| Address range | Purpose | Reserved when |
|---|---|---|
| `0x9300–0x9354` | Arithmetic / math runtime scratch | Arithmetic or math runtime needed |
| `0x9355–0x9369` | Numeric print workspace | Numeric `print` / `println` used |
| `0x9355–0x935D` | `atan2` magnitude and quadrant scratch (overlaps numeric-print workspace when both are used) | `atan2()` used |
| `0x9374–0x93AF` | `log` / `exp` / `pow` work state | Any of `log()`, `exp()`, `pow()` is used |
| `0x9370–0x9373` | PRNG state | `rand` / `srand` used |
| `0x93B0–0x93CF` | Heap arena start/end/size and allocator scan/header scratch | `alloc` or `free` is used |
| `0x93D0–0x93D7` | Dynamic array address scratch (`base`, `index`, `stride`, effective address) | A non-constant array index is used |
| `0x93D8–0x93EB` | Heap pointer-validation, nested-return and free-run scratch | `alloc` or `free` is used |
| `0x93EC` | Heap status | `alloc` or `free` is used |
| `0x93ED` | Shared dynamic array/string bounds status | A non-constant array index or string character index is used |
| `0x93EE` | Recursion overflow status | Recursive call graph exists |
| `0x93EF` | Math / division status | Relevant runtime is used |
| `0x93F0–0x93F2` | Common call/return trampoline | Runtime calls or dynamic arrays used |
| `0x93F3–0x93F8` | Numeric output trampoline | Numeric output used |
| `0x9A46–0x9A58` | Per-program indirect byte read/write trampoline and data scratch | Dynamic array indexing, heap, or ROM string scans using indirect reads is used |

The fixed system ranges and conditional ranges are subtracted from the physical SRAM map before variables, arrays and function slots are allocated. String descriptors and the shared string-runtime workspace (when needed) are ordinary per-program allocations, not fixed system reservations. When heap is enabled, the compiler selects the largest remaining contiguous interval after static allocation and reports `heap_start`, `heap_size`, and `heap_end` in `programs.map`. Programs that only print or inspect ROM literals show `heap=OFF`; mutable string variables require a heap arena.

### ROM

- Program images execute directly from the `0x3000–0x4FFF` program window.
- Shared runtime sections remain in ROM and are linked only when referenced by the program set. The dynamic array address calculator is placed at `0x7500` only when dynamic array indexing is used; constants-only programs do not pull it in.
- Optional heap runtime sections are independently placed into free ROM intervals after accounting for the actual Monitor Plus catalog and math runtime. The linker fails with a clear error if a required contiguous section cannot be placed.
- Per-program string replacement code and literal pools are emitted in that program's ROM image; long literal copies use the shared routine to avoid unrolling large byte-copy loops.
- No program code is copied into SRAM by `RUN`.

## Existing functionality retained

This preview keeps the v0.12 compiler/runtime architecture and prior capabilities exercised by the regression suite: `byte`, `int16`, `uint16`, `q8_8`, `int32`; typed arrays and structs; functions and bounded recursion; pointers supported by the v0.12 subset; bitwise operations and shifts; Q8.8 arithmetic; table-free `sin`/`cos`; `tan`, `sqrt`, `atan`, `atan2`, `log`, `exp`, general Q8.8 `pow`, radians/degrees; formatted output; PRNG; UART/terminal helpers; Monitor Plus `DIR` and `RUN`; direct ROM execution.

`sin`/`cos` remain the compact table-free Q8.8 implementation. No new large trigonometric tables are introduced.

## Compiler and ROM optimizations

The compiler now performs several safe, tested size optimizations:

- Integer-only constant folding for `byte`, `int16`, `uint16`, and `int32` expressions made entirely of literals and `+`, `-`, `&`, `|`, `^`, `~`, `<<`, and `>>`. Results are normalized to the declared width; signed right shifts remain arithmetic. Q8.8 expressions and multiply/divide are intentionally not folded by this pass.
- Feature-based runtime elimination at link time. The compiler scans all input program ASTs and includes only required runtime sections such as trig, `sqrt`, inverse trig, `log/exp/pow`, Q8.8 multiply/divide, `int32` multiply/division, numeric formatting, dynamic-array addressing, and heap support. Programs sharing a firmware image use the union of the features they need.

Measured examples from the retained v0.12/v0.13 build artifacts:

| Program | Previous shared runtime | Optimized shared runtime | Reduction |
|---|---:|---:|---:|
| `MATHV013` | 17,415 bytes | 13,566 bytes | 22.1% |
| `HEAPDEMO` | 16,318 bytes | 4,546 bytes | 72.1% |
| `STRINGS` | 16,318 bytes | 4,546 bytes | 72.1% |
| `HELLO` | Full runtime was previously linked | 0 bytes | All optional shared runtime omitted |

A small constant-expression comparison also shrank from `0x4D` to `0x1D` program ROM bytes (77 to 29 bytes). These measurements are for generated emulator/linker images, not physical hardware benchmarks.

The compiler also performs source-level elimination of unreachable top-level user functions and a conservative peephole pass. The reachability graph follows direct named function calls from program entry and their transitive callees. Function bodies are validated in a separate throw-away compilation pass before DCE, so errors inside unused functions are still diagnosed. The peephole pass removes branch-to-next-label instructions, straight-line code after unconditional jumps up to the next label, and overwritten immutable-ROM loads; it deliberately retains absolute RAM/system reads and stores. See `DCE_PEEPHOLE_v0.13.md` for exact rules and measured results.

The following requested v0.13 items are not complete and must not be assumed to work:

- Multidimensional arrays.
- General control-flow graph optimization, loop transformations, inlining, whole-program register allocation, and indirect-call reachability (function pointers are not part of the current language).
- Native Monitor Plus commands for variable/array/string inspection, live heap metrics, and new memory diagnostics. The monitor source is unchanged in this preview. A separate host-side viewer now provides global/field/array inspection using the existing `R` command; see `HOST_DEBUGGER_v0.13.md`.

The heap implementation is intentionally compact and has documented constraints: a single contiguous arena per program, no compaction, first-fit search, exact-base `free`, and a two-byte header per block. Hardware still has no indirect `LDA/STA`; the runtime uses the program-private RAM trampoline to perform checked byte accesses. The remaining language/library and tooling features require separate stages.

## Validation

The original 30-script v0.13 regression suite was reported passing in the included instruction-level emulator. The debug-symbol continuation added `tests/test_debug_symbols.py`; this host-debugger continuation adds `tests/test_debugger_client.py`. In the current targeted rerun, both debugger tests and the DCE, selective-link, Monitor Plus, dynamic-array, string, math, and heap-firmware scenarios passed. The full 32-script suite was not rerun as one batch; the separate heavy `test_heap_runtime.py` stress test was not newly reverified in this continuation. See `VALIDATION_REPORT_v0.13.md`. No physical AVO-8 validation is claimed.

No physical AVO-8 hardware validation is claimed. See `VALIDATION_REPORT_v0.13.md`.

## Source tree

- `comp.py` — AVO Lang compiler and ROM linker.
- `history/comp_v013_heap_pre_string.py` — archived compiler snapshot from the heap-only milestone (reference/rollback only).
- `math_runtime.py` — shared ROM math/runtime generator and the array address calculator.
- `heap_runtime.py` — optional first-fit heap runtime, block validation, split/coalesce and checked pointer wrappers.
- `emu.py` — instruction-level CPU emulator used by the tests.
- `monitor_dir_run.py`, `telnet_monitor_plus_rom_wpfcskg.asm` — Monitor Plus integration (unchanged for this preview).
- `debug_symbols.json`, `debug_symbols.map` — generated per-build symbol sidecars for host-side debugger tooling; not embedded in firmware.
- `avo_debugger.py` — host-side TCP/Telnet viewer for global variables and arrays.
- `HOST_DEBUGGER_v0.13.md` — setup and command reference for the host-side viewer.
- `tests/` — legacy and new executable test programs, including debug-symbol and host-debugger tests.
- `examples/dynamic_arrays_v013.prog` — v0.13 array stress example.
- `examples/constant_folding_demo.prog` — integer literal folding and target-width wrap demonstration.
- `examples/dce_demo.prog`, `examples/dce_demo_full_reference.prog` — dead-function elimination and reference-size comparison examples.
- `OPTIMIZATION_REPORT_v0.13.md`, `DCE_PEEPHOLE_v0.13.md`, `DEBUG_SYMBOLS_v0.13.md`, `BUILD_INFO_v0.13_OPTIMIZATIONS.md`, `BUILD_INFO_v0.13_DCE.md` — compiler/runtime optimization measurements, debug-symbol format, and build details.
- `examples/heap_demo.prog`, `examples/heap_fragmentation.prog`, `examples/heap_array_demo.prog` — heap API examples.
- `examples/strings_demo.prog` — ROM literals, mutable strings, `strlen`/`strcmp`, copy/concatenate, character indexing and `free`.
- `examples/math_v013_demo.prog` — integrated output example for `atan`, `atan2`, `tan`, `log`, `exp`, and `pow`.
- `examples/debug_symbols_demo.prog` — debugger-symbol demonstration with arrays, structure fields, function locals, and recursive frames.
- `build/v013/` — built test firmware, program map, load commands and assembly/listings.
- `build/v013_math/` — extended-math demo HEX, program map, monitor commands and assembly/listings.
- `build/v013_optimized/` — optimized `MATHV013` + `HELLO` image, standalone constant-folding demo, and heap/string feature-profile builds with maps and listings.
- `build/v013_dce/` — optimized `DCEDEMO` + `HELLO` image and the feature-retained `DCEFULL` reference image, with maps, commands, assembly and listings.
- `build/v013_debugger_demo/` — `DBGDEMO` + `HELLO` image with generated symbol JSON/map and assembly/listings.
- `MEMORY_MAP_v0.13.md`, `STRING_RUNTIME_v0.13.md`, `MATH_RUNTIME_v0.13.md`, `RELEASE_NOTES_v0.13_PREVIEW.md`, `DEVELOPMENT_STATUS_v0.13.md`, `VALIDATION_REPORT_v0.13.md` — release documentation.

## MacroAssembler 0.4 update

The assembler now supports nested `INCLUDE "file.asm"` directives and
parameterized `MACRO` / `ENDM` blocks. Macro parameters use `\NAME` or
`${NAME}`; `%%label` creates a unique local label per invocation. Nested macro
calls are supported, while recursive expansion, duplicate definitions,
incorrect argument counts, missing include files and include cycles are
reported as errors. Use repeatable `-I directory` options for additional
include search paths. See `README_MACROASSEMBLER_0.4.md` and
`examples/macro_library_demo.asm`.

The AVO Lang compiler continues to call the same assembler API, so generated
assembly is processed by the new assembler without changing the language
backend. The current backend already emits optimized instruction sequences;
wrapping those sequences in macros would not reduce machine code, so no
unnecessary compiler rewrite was made. The later ISA update adds immediate `LDI A` / `LDI B` loads. These do not provide indirect addressing, so indexed-memory operations remain compiler-generated helper sequences rather than a single assembler instruction.
Updated emulator-tested firmware profiles are in `build/macroassembler_04/`.