# AVO MacroAssembler 0.2 — structured control blocks

This is a backward-compatible update to `mycpu_assembler.py`. It adds a small
preprocessing pass for structured control flow. The resulting program still
contains only native AVO-8 instructions; the CPU instruction set and hardware
are unchanged.

## New syntax

```asm
IFZ
    ; executes when Z=1
ELSE
    ; executes when Z=0
ENDIF

IFN
    ; executes when N=1
ENDIF

WHILEZ
    ; body executes while Z=1
    ; update Z before ENDW
ENDW

WHILEN
    ; body executes while N=1
    ; update N before ENDW
ENDW
```

Blocks can be nested. `ELSE` is allowed once per `IFZ`/`IFN` block. The
assembler reports unmatched, duplicated, or unclosed block directives.

## Important flag semantics

`IFZ` and `IFN` do not compare values. They branch according to the flags that
were last latched by an ALU instruction. Loads, stores, and jumps are not a
substitute for a flag-setting ALU operation. For example:

```asm
LDA VALUE
PASSA       ; updates Z and N based on A
IFZ
    ; VALUE was zero
ENDIF
```

`WHILEZ`/`WHILEN` test the flags once on entry and then test them again at
`ENDW`. The loop body must execute an ALU instruction that refreshes the
relevant flag before `ENDW`; otherwise the condition may never change. The
assembler expands the loop tail to a conditional branch directly to the body,
so the condition is checked once per iteration.

The current ISA exposes Z and N only. This release intentionally does not
pretend to provide general comparisons such as `>`, `<`, `>=`, or `<=`;
those require more careful signed/unsigned semantics and, for full correctness,
additional overflow/carry handling.

## Build

```sh
python mycpu_assembler.py examples/control_blocks.asm -m rom \
  -o build/control_blocks.hex --listing build/control_blocks.lst
```

For RAM-targeted programs, retain the existing `-m ram` workflow. All previous
assembler directives, opcode encodings, and command-line options remain
available.

## Validation

- `tests/test_macroassembler.py`: structured block expansion, nesting, error
  handling, and execution of representative branches/loops in the included
  AVO-8 emulator.
- `tests/test_full_isa.py`: all 41 distinct opcode bytes and all 32 ALU
  operations remain supported and unchanged.