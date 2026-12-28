# AVO Lang v0.13 — compiler and ROM optimization report

## Scope

The compiler optimization work now comprises integer constant folding, feature-based shared-runtime elimination, direct-call reachability DCE for top-level user functions, and a conservative machine-code peephole pass. It does not claim complete compiler optimization: general control-flow graph optimization, loop transforms, inlining, broad peephole optimization, and whole-program register allocation remain future work.

## 1. Integer constant folding

The compiler evaluates literal-only integer expression trees for `byte`, `int16`, `uint16`, and `int32` at compile time. Supported operations are unary `+`/`-`, bitwise invert (`~`), addition, subtraction, bitwise AND/OR/XOR, and left/right shifts. Results are normalized to the declared integer width. Signed right shifts are arithmetic; unsigned shifts remain logical. This preserves the target-width wrap semantics exercised by the existing runtime. Q8.8 expressions and multiply/divide are intentionally excluded from this pass.

The dedicated test `tests/test_constant_folding.py` compiles and executes expressions, verifies the exact SRAM bytes, checks that the constant-only program has no shared optional runtime, and compares a literal-only example with its runtime-variable counterpart: the sample program shrinks from `0x4D` (77) to `0x1D` (29) ROM bytes.

The separately built example image is `build/v013_optimized/constant_folding_demo.hex` (`CFOLDDEMO`). Its verified result bytes at `0x9200–0x920D` are:

```text
00 AA 25 10 FC FF 00 00 00 80 FF FF FF FF
```

## 2. Feature-based optional-runtime elimination

Before linking, the compiler scans all input program ASTs and derives a union of required runtime features. Only referenced shared runtime sections are assembled and linked. Feature groups include table-free trigonometry, square root, inverse trigonometry, logarithm/exponential/power, Q8.8 multiply/divide, `int32` multiply/division, numeric formatting, dynamic array addressing, and heap support. The runtime set is the union across all programs in a shared firmware image.

Examples verified by `tests/test_runtime_selective_link.py`:

- A trivial `HELLO` program links zero optional shared-runtime bytes.
- A dynamic-array program receives the array address helper and required constants, but not trig, Q8.8 multiply/divide, heap or `int32` division.
- A heap program links allocator support without unrelated advanced math.
- `MATHV013` includes its requested functions but omits unused square root and `int32` division.
- `MATHV013` and `HELLO` coexist in one ROM image and execute sequentially using Monitor Plus `DIR`/`RUN`.

## 3. Measured shared-runtime payload

Measurements are decoded Intel HEX payload bytes from retained pre-optimization images and current optimized images; they describe linker output, not physical hardware timing or board measurements.

| Program profile | Previous shared runtime | Optimized shared runtime | Reduction |
|---|---:|---:|---:|
| `MATHV013` | 17,415 bytes | 13,566 bytes | 22.1% |
| `HEAPDEMO` | 16,318 bytes | 4,546 bytes | 72.1% |
| `STRINGS` | 16,318 bytes | 4,546 bytes | 72.1% |
| `HELLO` | Full common runtime | 0 bytes | All optional shared runtime omitted |

The retained `MATHV013 + HELLO` image maps `MATHV013` at `0x3000` (`0x0F57` bytes) and `HELLO` at `0x3F57` (`0x013A` bytes). The emulator executes `DIR`, `RUN MATHV013`, and `RUN HELLO` and verifies the visible math results and HELLO output.

## 4. Safety and compatibility

- Constant folding is limited to literal-only integer trees and uses explicit width normalization.
- Q8.8, multiplication and division stay on their pre-existing paths.
- Runtime selection is performed over the complete program set, so a runtime used by any linked program remains included.
- Missing features are omitted, not replaced with stubs.
- ROM placement errors remain errors; the linker does not emit overlapping sections.
- The full regression suite has 30 executable scripts, each run as an independent process in the instruction-level emulator. Source-level DCE and peephole details, measured images and limitations are documented in `DCE_PEEPHOLE_v0.13.md`. The DCE pass validates all function bodies before pruning unreachable definitions.

## 5. Known limitations

This is not a full optimizing compiler. General control-flow graph elimination, loop transformations, inlining, broad peephole optimization and whole-program register/allocation optimization are not implemented. A combined image containing advanced math and a heap-enabled string/allocator program may still fail if a required heap runtime section cannot fit into any remaining contiguous ROM interval after the monitor catalogue and math sections are placed. The compiler reports this placement failure instead of producing an overlapping image.

No physical AVO-8 hardware validation is claimed.