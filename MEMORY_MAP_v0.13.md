# AVO Lang v0.13 — memory map

This map reflects the actual compiler reservations in `comp.py`, the dynamic-array address calculator in `math_runtime.py`, the optional heap runtime in `heap_runtime.py`, and the per-program string runtime. All addresses are hexadecimal. A range written `A–B` includes both endpoints.

## Hardware limits

| Resource | Range | Capacity |
|---|---|---:|
| ROM | `0000–7FFF` | 32 KiB |
| SRAM | `8000–9FFF` | 8 KiB |
| Program execution window | `3000–4FFF` | 8 KiB |

Programs execute directly from ROM. Monitor Plus `RUN` does not copy program code to SRAM. Shared runtime sections are selected from the features used by the linked programs. The dynamic array address calculator at `7500` is present only when a non-constant array index is used; optional heap runtime functions are relocated into free ROM intervals after accounting for the monitor catalogue and selected math runtime.

## User-allocation ranges before optional workspace reservations

| Range | Bytes | Notes |
|---|---:|---|
| `8000–8FFF` | 4096 | Also used for ten depth-specialized recursion frames when recursion is present (`8000–89FF`) |
| `902D–99FF` | 2515 | Available after monitor/system reservation |
| `9A46–9FFC` | 1463 | Available after Monitor Plus RAM trampoline reservation |
| **Total** | **8074** | Maximum ordinary data capacity for a program that needs no optional workspaces |

Fixed ranges omitted from user allocation:

- `9000–902C`: monitor/system RAM (45 bytes).
- `9A00–9A45`: Monitor Plus RAM trampolines and support (70 bytes).
- `9FFD–9FFF`: UART/system I/O (3 bytes); `0x9FFE` is reserved for the optional external task watchdog and is not ordinary RAM when that hardware is fitted.

These ranges total 118 bytes of the 8192-byte SRAM; 8074 bytes remain before optional per-feature reservations.

## Optional per-program reservations

| Range | Bytes | Purpose | Allocation condition |
|---|---:|---|---|
| `9300–9354` | 85 | Arithmetic and math runtime scratch | Math/runtime arithmetic present |
| `9355–9369` | 21 | Numeric formatting/output workspace | Numeric `print` / `println` used |
| `9355–935D` | 9 | `atan2` magnitude/quadrant scratch (overlaps numeric-print workspace when both are needed) | `atan2` used |
| `9370–9373` | 4 | PRNG state | `rand()` or `srand()` used |
| `9374–93AF` | 60 | `log`/`exp`/`pow` intermediate values, saved operands and return state | Any of `log`, `exp`, `pow` is used |
| `93B0–93CF` | 32 | Heap start/end/size and allocator scan/header scratch | `alloc`, `free`, or mutable string storage used |
| `93D0–93D7` | 8 | Array base/index/stride/effective-address scratch | Dynamic array indexing used |
| `93D8–93EB` | 20 | Heap pointer validation, block scan, pending free-run and nested-return scratch | `alloc`, `free`, or mutable string storage used |
| `93EC` | 1 | Heap status | `alloc`, `free`, or mutable string storage used |
| `93ED` | 1 | Shared dynamic array/string character bounds status | Dynamic array indexing or string character indexing used |
| `93EE` | 1 | Recursion status | Recursive call graph present |
| `93EF` | 1 | Math/division status | Math/runtime arithmetic present |
| `93F0–93F2` | 3 | Common call/return trampoline | Runtime call or dynamic arrays used |
| `93F3–93F8` | 6 | Numeric-output trampoline | Numeric print used |
| `8000–89FF` | 2560 | Depth-specialized frames | Recursive call graph present |
| `9A46–9A58` | 19 | Program-private indirect byte read/write trampoline and data slot | Dynamic array indexing, heap-backed strings, heap, or ROM string scans using indirect reads used |

The allocator subtracts reservations from the normal SRAM ranges before placing variables, arrays, function parameters/locals, and compiler temporaries. The reservations are conditional: programs that do not use a feature do not pay its RAM cost. String descriptors (two bytes per mutable variable) and the shared replacement workspace when required are ordinary per-program allocations, not fixed system reservations. Heap areas are assigned only after static allocations; a program without mutable strings and without `alloc/free` has no heap arena and shows `heap=OFF` in `programs.map`. ROM-only literal output/inspection can use the indirect ROM-read trampoline while keeping `heap=OFF`.

## Dynamic array addressing

The compiler checks a 16-bit index against the declared array length. On a valid index it passes the array base, index and element stride to `AVO_ARRAY_ADDR` at `7500`. The routine returns the byte address in `93D5–93D6`. A program-private self-modifying trampoline at `9A46–9A58` provides one-byte memory reads and writes using the computed absolute operand; multi-byte types use consecutive byte accesses.

- `93D0–93D1`: array base address.
- `93D2–93D3`: 16-bit index/countdown.
- `93D4`: element stride in bytes.
- `93D5–93D6`: calculated effective address.
- `93D7`: stride-loop scratch.
- `93ED`: sticky bounds error flag (`0` clear, `1` at least one invalid dynamic access in this run).
- `9A46–9A4E`: read trampoline.
- `9A4F–9A58`: write trampoline and data scratch.

At program entry the compiler clears `93ED` and initializes the program-private trampoline. Invalid dynamic reads produce zero; invalid writes are ignored. The check is emitted before any indirect memory operation.

## Dynamic heap

The compiler enables heap support when a program calls `alloc` or `free`, or declares mutable string variables. ROM-only literal output and literal-only `strlen` / `strcmp` do not enable a heap. Heap metadata/status scratch is therefore shared infrastructure for explicit allocations and mutable string objects.

- `93B0–93B1`: heap start address.
- `93B2–93B3`: heap end address (exclusive).
- `93B4–93B5`: heap arena size.
- `93B6–93B7`: current allocation request size.
- `93B8–93B9`: indirect I/O target address.
- `93BA`: indirect I/O byte value.
- `93BC–93BD`: heap scan cursor.
- `93BE–93BF`: current block size.
- `93C0–93C1`: requested block size including header.
- `93C2–93C3`: next block cursor.
- `93C4–93C9`: 16-bit arithmetic operands/results.
- `93CA–93D9`: 16-bit comparison and flag scratch.
- `93DA–93DB`: raw header high byte and allocated-bit flag.
- `93DC–93DD`: pointer passed to `free`, `read_ptr`, or `write_ptr`.
- `93DE–93DF`: nested runtime continuation preservation.
- `93E0–93E3`: pending adjacent-free-block run start and total size.
- `93E4`: pending free-run flag.
- `93E6`: checked-pointer validity flag.
- `93E7`: pending byte to write through `write_ptr`.
- `93E8–93EA`: saved outer return trampoline bytes.
- `93EC`: heap status (`0` success, `1` OOM, `2` invalid free, `3` double free, `4` corrupt metadata, `5` zero-size request).

Each block has a two-byte little-endian header. The lower 15 bits contain the total block size, including the header; the high bit of the high byte marks an allocated block. Payload starts two bytes after the header. The allocator is first-fit, splits only when the remainder can hold another header and at least one payload byte, and coalesces adjacent free blocks in a forward scan. `free` accepts only an exact payload-start pointer. There is no compaction.

The compiler selects the largest remaining contiguous free SRAM interval for the heap after static allocation. The heap cannot span separated intervals. This ensures that a program using arrays plus heap does not overlap those arrays, but the heap can be smaller than the sum of all free SRAM intervals. Each program owns a separate heap while running; later programs may reuse the same physical SRAM.

## String storage

- Each mutable `string` variable is a two-byte pointer descriptor in the program's ordinary RAM allocation.
- String payloads are NUL-terminated ASCII byte sequences stored in that program's heap. The descriptor contains no separate length or capacity field.
- String literals are NUL-terminated byte sequences embedded in that program's ROM image. Direct `print("literal")` / `println("literal")` emits ROM bytes inline; `strlen` and `strcmp` can scan ROM literals through the program-private read trampoline without enabling the heap.
- Mutable string initializers, `strcpy`, `strcat`, and string variable reads use the current program's heap. The shared replacement routine's workspace is allocated from ordinary per-program RAM only when the program needs replacement/copy operations.
- `0x93ED` is shared with dynamic array bounds diagnostics. Invalid string character reads return zero; invalid writes are ignored, and the status byte is set to `1`.
- Invalid nonzero string descriptors are checked before replacement; heap status `0x93EC` is set to `2` unless a corrupt-heap status `4` is already active. The implementation is ASCII-only; UTF-8 and embedded NUL are not supported.
- A program with only ROM literal operations does not reserve a heap arena. A program with mutable string variables does reserve a heap arena even if it does not explicitly call `alloc`.

## Extended math scratch

- `9346–9352`: saved return address, absolute argument, sign and reduction scratch for `atan`. This is within the general `9300–9354` arithmetic/math workspace.
- `9355–935D`: `atan2` absolute `x`/`y` magnitudes, quadrant flags and angle scratch. The range is reserved when `atan2` is referenced; it can share the numeric-print reservation because the runtime call completes before the next formatted print.
- `9374–93AB`: `log` normalization/series state, `exp` range-reduction/Taylor state and `pow` saved operands, bound and sign scratch. The compiler reserves the complete `9374–93AF` region only when `log`, `exp` or `pow` is referenced.
- `93EF`: shared math/division status (`0` success, `1` divide by zero, `2` domain error, `3` overflow).

## ROM placement

The linker accounts for the actual Monitor Plus catalogue shape and the selected base runtime, omits unused runtime features, then best-fit packs each advanced math and heap runtime section into available ROM holes. Advanced math is split at safe return/jump boundaries (`ATAN_*`, `ATAN2_*`, `LOG`, `EXP`, `POW_*`) so larger programs can use fragmented ROM where possible. If a required section cannot fit in any one free interval, compilation stops with an explicit ROM-placement error rather than emitting an overlapping image.

## Reference images and validation

- Array-focused image: `build/v013/firmware.hex` (programs `ARRV013`, `HELLO`).
- Heap image: `build/v013_heap/firmware.hex` (programs `HEAPDEMO`, `HEAPFRAG`, `HEAPARRAY`, `HELLO`).
- String image: `build/v013_strings/firmware.hex` (programs `STRINGS`, `HELLO`).
- Four-program heap runtime integration is covered by `tests/test_heap_multilink.py`.
- Feature-selected ROM runtime and integer folding are covered by `tests/test_runtime_selective_link.py` and `tests/test_constant_folding.py`.
- The optimized two-program `MATHV013` + `HELLO` firmware is in `build/v013_optimized/firmware.hex`.
- String operations, checked character access, OOM preservation, descriptor validation and multi-program `DIR`/`RUN` are covered by `tests/test_strings.py`.
- Extended math precision, domain/overflow behavior and six-function combined linking are covered by `tests/test_inverse_trig.py` and `tests/test_extended_math.py`.
- The full `MATHV013` demonstration image is built and exercised through Monitor Plus `DIR`/`RUN` by `tests/test_math_firmware.py`.

The per-program addresses and actual reserved RAM ranges are written to each generated `programs.map`.


## Dead-code / peephole compilation behavior

DCE is a ROM/code-generation optimization; it does not allocate new fixed SRAM addresses. The compiler builds a direct-call reachability graph from program entry, retains all transitively reachable top-level user functions, and removes unreachable function bodies before final RAM/runtime planning. All function bodies are still type/semantically validated in a separate throw-away pass, so DCE cannot mask errors in dead functions.

Consequences for the final per-program RAM map:

- A dead recursive function does not by itself reserve recursion frames.
- Heap use found only inside a dead function does not enable a heap arena.
- Math/runtime helpers referenced only by dead functions are not included in the shared runtime set.
- The final `programs.map` records removed functions in `dce_removed=` and the number of local peephole rewrites in `peephole=`.

The conservative peephole pass changes generated ROM assembly only. It never removes absolute RAM/system reads or stores and never reorders memory accesses. The supported patterns and limitations are documented in `DCE_PEEPHOLE_v0.13.md`.