# AVO Lang v0.13 — dead-code and peephole optimization

## Scope

This milestone adds source-level elimination of unreachable top-level user functions and a deliberately narrow set of machine-code peephole transformations. It builds on integer constant folding and feature-based optional-runtime linking from the previous optimization milestone.

The optimizer is conservative. It does not reorder memory operations, infer that absolute RAM/MMIO reads are pure, remove stores, or change the language ABI.

## 1. Reachability-based function elimination

The compiler builds a direct-call graph for top-level function definitions.

- Roots are calls found in top-level executable statements (the program entry code).
- A function is retained when it is a root or is called transitively by another retained function.
- Calls within retained functions are followed recursively through the graph.
- Top-level functions absent from the reachable set are omitted from generated program assembly and do not reserve function slots, recursion workspace, heap, or optional math/runtime sections solely because of their bodies.
- `programs.map` reports omitted definitions as `dce_removed=name1,name2,...`; `-` means no user function was removed.

The current language has direct statically named function calls and no function pointers/indirect calls. The reachability pass therefore models the call forms the language currently supports.

### Diagnostics are preserved

Dead-code removal must not hide source errors. Before constructing the final linked image, the compiler validates all function definitions, signatures, string ownership restrictions, literals, and function bodies in a throw-away validation backend. The validation image is never linked or executed. Only after validation succeeds is the reachable-function AST used for real code generation and runtime feature selection.

This means an undefined variable, invalid string operation, invalid function signature, or other compile-time error inside an otherwise unreachable function remains a compilation error. The validation backend does not reserve RAM/ROM in the final firmware.

## 2. Peephole transformations

The current `peephole_optimize()` pass applies only these local rules:

1. Remove an unconditional `JMP label` when `label` is the next emitted item.
2. Remove `JZ label` or `JN label` when the branch target is the next emitted item. The fall-through and taken paths are then identical.
3. After an unconditional `JMP`, remove straight-line executable instructions up to the next label. Labels and data declarations are retained as control-flow/data boundaries.
4. Remove a symbolic immutable-ROM `LDA`/`LDB` when the immediately following instruction loads the same register from another operand. The first value is overwritten before it can be observed.

The pass intentionally does **not** remove absolute numeric reads (including RAM and system/MMIO addresses), stores, or memory operations across a branch/call. It does not perform general register allocation, instruction scheduling, or broad control-flow graph simplification.

Per-program optimization counts are written to `programs.map` as `peephole=N`.

## 3. Demonstration and measured result

The optimized demonstration image is `build/v013_dce/optimized/firmware.hex`:

| Program | ROM entry | Size | Heap | DCE result |
|---|---:|---:|---|---|
| `DCEDEMO` | `0x3000` | `0x0420` (1,056 bytes) | OFF | `unused_heap`, `unused_math`, `unused_recursive` removed |
| `HELLO` | `0x3420` | `0x0137` (311 bytes) | OFF | no user functions removed |

`DCEDEMO` keeps `leaf()` and `calculate()` because the entry code calls `calculate()`, which in turn calls `leaf()`. The unused functions intentionally reference `sin()`, `alloc/free`, and recursion; none of those facilities is linked or reserved by the final `DCEDEMO` image.

A reference image `build/v013_dce/reference/firmware.hex` uses the companion source `examples/dce_demo_full_reference.prog`, which explicitly references the same optional-feature functions behind a runtime-false branch so they remain reachable to the compiler. This keeps the demonstration's observable result identical while forcing those code/runtime dependencies to remain linked.

| Measurement | Reference with functions kept reachable | DCE image |
|---|---:|---:|
| Program ROM bytes | 4,152 | 1,056 |
| Shared runtime payload bytes | 11,784 | 0 |
| Stack reservation | `0x0A00` | `0x0000` |
| Heap | `0x060D` bytes | OFF |
| DCE removed functions | none | 3 |

Program code shrinks by approximately 74.6% in this controlled example. The DCE image has no optional shared-runtime payload because the only remaining functions use simple integer operations. These are compiler/HEX measurements, not physical hardware benchmarks. The reference source has an extra false-branch reference block, so compare the figures as a feature-retention demonstration, not as a claim about every program.

Both images were executed in the instruction-level emulator through Monitor Plus. They both write the same value `43` to `0x9200` and return to the monitor. The optimized image then runs `HELLO` in the same ROM image; `HELLO` is mapped with `heap=OFF`.

## 4. Regression

`tests/test_dce_peephole.py` checks:

- transitive call-graph reachability;
- removal of unused math/heap/recursive functions;
- no heap or recursion-stack reservation caused by dead functions;
- no optional math/heap runtime caused by dead functions;
- actual result bytes after executing the optimized program;
- all supported peephole rewrites;
- preservation of absolute RAM/system reads and stores;
- diagnostics for errors inside dead acyclic and recursive functions.

All 30 standalone scripts in `tests/` pass in the instruction-level emulator. The four tests most directly affected by the final validation-order change (`test_dce_peephole.py`, `test_recursion.py`, `test_strings.py`, `test_functions.py`) were rerun after that change and passed. See `VALIDATION_REPORT_v0.13.md`.

## 5. Limitations

- Reachability covers direct top-level function calls. Indirect calls/function pointers are not part of the current language.
- The peephole pass is intentionally small; it is not a general optimizer and makes no timing-performance claim.
- General branch-condition propagation, unreachable labelled-block removal, loop optimization, user-function inlining and whole-program register allocation are not implemented.
- Multidimensional arrays and new monitor inspection commands remain separate work.
- Validation used the instruction-level emulator, not a physical AVO-8 board.