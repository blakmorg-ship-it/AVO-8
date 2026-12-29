# Build and validation — AVO MacroAssembler 0.4 / AVO Lang v0.13

## Changes

- `mycpu_assembler.py` now expands nested `INCLUDE` files and user-defined
  `MACRO` / `ENDM` blocks with parameters and invocation-local labels.
- `comp.py` continues to use the same `assemble()` API. The new macro pass is
  therefore part of the existing compiler assembly stage; no compiler language
  semantics or machine-code generation rules were changed.
- The MacroAssembler 0.4 milestone itself did not add indexed array operations
  or an indirect-addressing shim. The later ISA update adds `LDI A` (`81`) and
  `LDI B` (`41`); see `AVO8_INSTRUCTION_SET.md` for the current encoding.

## Rebuilt firmware profiles

All profiles below were rebuilt from the included `.prog` sources using the
updated assembler. The full firmware, per-program maps, debug symbol files,
load commands, and generated assembly/listings are in each profile directory.

| Profile | Programs | Purpose |
|---|---|---|
| `build/macroassembler_04/arrays/` | `ARRV013`, `HELLO` | Dynamic 16-bit array indexing and bounds checks |
| `build/macroassembler_04/heap/` | `HEAPDEMO`, `HEAPFRAG`, `HEAPARRAY`, `HELLO` | Allocator, fragmentation, coalescing and heap/array coexistence |
| `build/macroassembler_04/strings/` | `STRINGS`, `HELLO` | Mutable strings and heap-backed string runtime |
| `build/macroassembler_04/math/` | `MATHV013` | `atan`, `atan2`, `tan`, `log`, `exp`, `pow` |

Recommended first hardware image for this update is
`build/macroassembler_04/arrays/firmware.hex`; use its adjacent
`load_commands.txt` after programming. Physical AVO-8 testing has not been
performed by this build process.

## Validation performed

- `python -m pytest -q`: **29 passed**.
- Standalone emulator suites passed:
  - `tests/test_v013_dynamic_arrays.py`
  - `tests/test_heap_firmware_examples.py`
  - `tests/test_heap_multilink.py`
  - `tests/test_heap_runtime.py`
  - `tests/test_strings.py`
  - `tests/test_math_firmware.py`
  - `tests/test_runtime_selective_link.py`
  - `tests/test_dce_peephole.py`
- `tests/test_macro_include.py`: 11 macro/include tests passed.
- `tests/test_macroassembler.py`: 15 structured-control tests passed.
- `examples/macro_library_demo.asm` assembled and executed in the emulator;
  the expected `COUNTER=01` result was confirmed.
- CLI `-I` include-directory search was exercised with a separate source file.
- The rebuilt `ARRV013 + HELLO` image was run through Monitor Plus `DIR`,
  `RUN ARRV013`, and `RUN HELLO`; both programs returned to the monitor prompt.

## Existing compatibility-artifact discrepancy

The bundled historical `build/compat_firmware.hex` still passes its existing
`tests/test_avo_runtime.py` acceptance script. Rebuilding the older four-program
`math_demo` / `math_functions` / `hello` / `device` set from the sources in this
archive produces a different `MATHFUN` result at `0x9230` (`0x08D8` instead of
the old binary's expected `0x0900`). This was reproduced using the original
pre-0.4 assembler from the preceding archive as well, so it is a pre-existing
source-versus-retained-binary mismatch, not a regression from INCLUDE/MACRO.
That legacy rebuild was not included as a recommended image, and the known-good
retained compatibility firmware was left untouched.