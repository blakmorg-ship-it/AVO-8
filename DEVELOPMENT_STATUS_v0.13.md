# AVO Lang v0.13 — development status

This status distinguishes implemented and validated features from requested work that remains. The current artifact is a development preview, not a final v0.13 release.

| Area | Status | Evidence / notes |
|---|---|---|
| Complete AVO-8 assembler ISA | **Implemented and tested in assembler/emulator** | All 9 base instructions and all 32 74181 ALU encodings (`A0`–`BF`); existing bytes remain unchanged; no hardware changes. See `AVO8_INSTRUCTION_SET.md` and `tests/test_full_isa.py`. |
| v0.12 compatibility baseline | **Validated in emulator** | Original v0.12 feature and firmware regression scripts pass |
| 16-bit dynamic array indexing | **Implemented and tested** | `byte`, `int16` and `uint16` indices; expression indices such as `index + 1` |
| Arrays larger than 256 elements | **Implemented and tested, with a contiguous-block limit** | Dynamic access tests include arrays of 700 elements; each individual array must fit one contiguous SRAM interval |
| Dynamic array element types | **Implemented and tested** | `byte`, `int16`, `uint16`, `q8_8`, `int32` |
| Runtime and compile-time array bounds checks | **Implemented and tested** | Negative/out-of-range indices are blocked; status `0x93ED` |
| `alloc(size)` / `free(pointer)` | **Implemented and tested** | Per-program first-fit allocator; split, coalesce, OOM, invalid-free and double-free handling; status `0x93EC` |
| Heap pointer access | **Implemented and tested** | `read_ptr` / `write_ptr` validate that addresses are within live payload bytes; invalid reads return zero and writes are ignored |
| Heap coexistence with static arrays | **Implemented and tested** | 700-byte dynamic-index array and heap execute in the same program without overlap |
| Four-program ROM image with one heap user | **Implemented and tested** | Runtime fragments are relocated into free ROM intervals; all four programs run directly and through Monitor Plus `DIR`/`RUN`; non-heap programs reserve no heap RAM |
| Heap diagnostics in Monitor | **Partially available** | Status byte `0x93EC` and generated `programs.map`; no new interactive monitor commands |
| Two-dimensional / multidimensional arrays | **Not implemented** | Current declaration/indexing model is one-dimensional |
| Strings and string functions | **Implemented and tested (ASCII subset)** | ROM literals, mutable heap-backed variables, `strlen`, `strcmp`, assignment by copy, `strcpy`, `strcat`, `free`, UART output and checked 16-bit character access; `tests/test_strings.py` |
| `atan`, `atan2`, `log`, `exp` | **Implemented and tested** | Table-free Q8.8 algorithms; `atan2(0,0)` and `log(x<=0)` report domain status `0x93EF=2` |
| General runtime `pow` | **Implemented and tested** | Q8.8 `exp(exponent * log(abs(base)))`; fractional exponents for positive bases; negative bases require integer exponents; bounded/saturating result and status checks |
| Compiler optimization | **Partially implemented and tested** | Integer-only constant folding; feature-based shared-runtime elimination; direct-call reachability DCE for top-level functions; conservative peephole rewrites. General CFG optimization, inlining and whole-program register allocation remain absent |
| Debug symbol export | **Implemented and tested (host-side metadata)** | Compiler emits `debug_symbols.json` and `debug_symbols.map` for globals, arrays, structure fields, function parameters/locals/return slots, and depth-specialized recursive frames; no firmware bytes or ABI changes. Demo: `build/v013_debugger_demo/` |
| Host-side live variable/array viewer | **Implemented and tested in emulator + socket test double** | `avo_debugger.py` connects over TCP/Telnet and implements local `V`, `A`, `LIST`, and `USE` using the existing Monitor Plus `R` command. Handles `byte`, `int16`, `uint16`, `int32`, `q8_8`, structure fields and arrays. |
| Selective shared-runtime linking | **Implemented and tested** | Programs include only the required feature sections; `HELLO` links zero shared runtime bytes, dynamic arrays link only address helper/constants, and unused math/heap modules are omitted |
| Integer constant folding | **Implemented and tested** | Literal-only `byte`, `int16`, `uint16`, `int32` operations fold with width-preserving wrap and arithmetic signed shifts |
| Dead-function elimination and peephole | **Implemented and tested (conservative subset)** | Direct-call graph DCE, diagnostics preserved in dead functions, branch-to-next/dead-fallthrough/overwritten-ROM-load rewrites; details in `DCE_PEEPHOLE_v0.13.md` |
| Optimized two-program image | **Built and emulator-tested** | `MATHV013` + `HELLO` execute sequentially from ROM via Monitor Plus `DIR`/`RUN` |
| Constant-folding demo image | **Built and emulator-tested** | `CFOLDDEMO` writes the exact expected byte sequence; no optional shared runtime is linked |
| Built-in Monitor Plus variable/array/string inspection | **Not implemented** | Monitor Plus itself does not load sidecars or implement native `V`, `A`, `S` commands. Host-side `avo_debugger.py` now provides global/field/array viewing through `R`; string payloads and active function frames are not yet decoded. |
| Emulator regression | **All 33 test scripts passed individually** | Every script in `tests/` completed successfully after the full-ISA extension. After a later semantics-preserving ALU emulator refactor, the full-ISA, Monitor Plus, DCE, heap, string, math, recursion and host-debugger checks were repeated successfully. No physical board test is claimed. |
| Integrated v0.13 heap test firmware | **Built and emulator-tested** | Four linked programs, one heap-enabled program, direct ROM and Monitor Plus `DIR`/`RUN` |
| Integrated v0.13 string test firmware | **Built and emulator-tested** | `STRINGS` plus `HELLO`; mutable string operations execute from ROM and the second program remains `heap=OFF` |
| Integrated v0.13 extended-math firmware | **Built and emulator-tested** | `MATHV013` exercises all six added functions and domain diagnostics through direct ROM execution and Monitor Plus `DIR`/`RUN` |
| Physical processor validation | **Not performed** | Requires physical AVO-8 hardware |

## Assembler ISA coverage

- The assembler supports nine base/control instructions, `LDI A` (`81`), `LDI B` (`41`), and all 32 74181 ALU opcode encodings (`A0`–`BF`), for 43 distinct opcode bytes total.
- The original five ALU mnemonics retain their original encodings (`ADD=A9`, `SUB=A6`, `AND=BB`, `OR=BE`, `XOR=B6`).
- The duplicate clear output is selectable as `CLR` (`A3`) or `CLR_LOGIC` / `CLR_M1` / `CLR_B3` (`B3`).
- `tests/test_full_isa.py` validates byte encoding, ALU semantics, and Z/N flags in the emulator. `examples/alu_all_ops.asm` is a full 32-opcode smoke program.
- No schematic, decoder, microcode, register, memory map, or hardware ISA change was made.

## Heap implementation constraints

- One heap arena is assigned per program, selected from the largest remaining contiguous free SRAM interval after static and conditional allocations.
- The allocator uses two-byte block headers, first-fit search, splitting and forward coalescing of adjacent free blocks. There is no compaction and no separate free-list table.
- `free` accepts only an exact payload-start pointer returned by `alloc`; `free(0)` is a no-op.
- `alloc(0)` is rejected. Allocation failure returns zero. The last allocator status is in `0x93EC`.
- The heap and its RAM scratch are reserved only for programs that call `alloc` or `free` or use mutable string variables. ROM-only literal output/inspection can remain `heap=OFF`.
- Heap runtime code is split into independently relocated ROM sections. The compiler models the Monitor Plus catalogue shape and math runtime before placement, and emits a compile error rather than permitting an overlap if a section cannot fit.


## String implementation constraints

- A mutable string variable is a two-byte pointer descriptor; its NUL-terminated ASCII payload belongs to the current program heap.
- ROM literals are stored in the program ROM image. Direct literal output and literal-only `strlen` / `strcmp` do not require a heap.
- `strlen` returns `uint16`; `strcmp` returns signed `int16` `-1`, `0`, or `+1`. String content comparison must use `strcmp`; `==` and `!=` string operators are rejected.
- `s = other` copies content instead of aliasing the descriptor. `strcpy`, `strcat`, explicit `free`, string output, and checked 16-bit character reads/writes are implemented.
- Replacements use allocate-copy-free order. This guarantees the original value survives OOM, but requires temporary room for both old and new buffers. There is no automatic scope cleanup; explicit `free` is available.
- UTF-8/non-ASCII and embedded NUL are rejected. String arrays, struct fields, string return values, writable string parameters, and ROM literal arguments to string parameters remain unsupported.
- String-index bounds failures share status byte `0x93ED` with dynamic arrays. Heap pointer/metadata errors remain at `0x93EC`.

## Extended mathematical runtime constraints

- All new functions use Q8.8 inputs and outputs; no large lookup tables are introduced.
- `atan()` and `atan2()` use range reduction and the shared Q8.8 multiply/divide runtime. `atan2(0,0)` returns zero and sets status `0x93EF=2`.
- `tan()` remains `sin(x)/cos(x)`; at a quantized cosine zero it returns zero and sets divide-by-zero status `0x93EF=1`.
- `log(x)` is defined for positive `x`; zero and negative arguments return zero with domain status `2`. On the tested grid its maximum absolute error is 3 Q8.8 LSB.
- `exp(x)` uses ln(2) range reduction, a short Taylor recurrence and binary scaling. On the tested grid its maximum absolute error is 22 LSB and maximum relative error is 0.1167%. Overflow saturates to `0x7FFF` with status `3`; values below the tested underflow threshold return zero.
- `pow(base, exponent)` supports fractional exponents for positive bases. Negative bases require an integral Q8.8 exponent. `0^0` is defined as `1`; `0` to a negative exponent reports domain status `2`. The extended test grid has maximum error 16 LSB.
- Math status is stored at `0x93EF`: `0` success, `1` divide by zero, `2` domain error, `3` overflow.
- `log`/`exp`/`pow` workspace at `0x9374–0x93AF` is reserved only when one of those functions is used; `atan2` has an additional `0x9355–0x935D` workspace reservation.
- Advanced math sections are split and packed into available ROM intervals. Compilation reports a placement error if the requested collection of program catalog and runtime sections cannot fit; it never silently overlaps ROM code.

## Host debugger limitations

- The host viewer requires the matching `debug_symbols.json` from the exact firmware build and the same TCP/Telnet endpoint used by Monitor Plus.
- Only globals, structure fields and fixed-size arrays are directly displayed. Function locals/parameters/recursive frames are present in metadata, but active function depth is not tracked.
- String variables are shown as heap descriptor pointers; payload decoding is not included yet.
- The host tool has been checked against the actual Monitor Plus READ handler in the instruction-level emulator and a socket-level test server. The physical AVO-8 plus the user's specific TCP/UART bridge has not been tested.

## Release decision

This package is a **v0.13 development preview**. Dynamic arrays, per-program heap, ASCII strings, and the added Q8.8 math functions are implemented and emulator-validated. The complete acceptance criteria are not yet met because general control-flow optimization, multidimensional arrays, UTF-8/advanced string features, whole-program register allocation, and new monitor inspection commands remain outstanding.