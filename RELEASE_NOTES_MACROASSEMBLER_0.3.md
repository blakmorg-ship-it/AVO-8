# AVO MacroAssembler 0.3

## Added

- `FOR counter, start, end ... ENDFOR` for inclusive ascending 8-bit ranges.
- Nested FOR loops using independent counter variables.
- Compile-time validation of byte bounds and descending ranges.
- Automatically generated helper variables initialized by the existing startup mechanism.
- Emulator-backed tests for iteration count, final counter value, single-value ranges, nested loops, and invalid syntax.

## Semantics

- `counter` must be a previously declared one-byte `VAR`.
- Both bounds are byte constants in the assembler's numeric syntax (hex by default; decimal with `d`).
- The range includes both endpoints. For example, `FOR I, 02, 04` runs for I=02, 03, 04.
- `start` must be less than or equal to `end`; descending ranges are rejected.
- On exit, the counter equals `end`.
- Generated code uses `LDA`, `LDB`, `SUB`, `JZ`, and `INC`; it clobbers A and B and updates Z/N.
- The CPU hardware and opcode set are unchanged.

## Validation

- 15 macroassembler tests and 3 full-ISA tests pass together (18 total).
- `examples/for_loop.asm` assembles through the command-line interface and executes in the included emulator; verified final values are I=04 and COUNT=03.