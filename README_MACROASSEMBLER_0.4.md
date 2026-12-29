# AVO MacroAssembler 0.4

Backward-compatible update to `mycpu_assembler.py`. The assembler now has
file inclusion and parameterized user macros. Existing instructions, `IFZ` /
`IFN`, `WHILEZ` / `WHILEN`, `FOR`, `VAR`, `ARRAY`, and compiler output remain
supported. No AVO-8 hardware instructions were changed in the MacroAssembler 0.4 milestone. A later ISA update added immediate `LDI A` / `LDI B` loads; indexed array access still requires indirect addressing, which remains a separate hardware limitation.

## INCLUDE

```asm
ORG 3000
INCLUDE "lib/io.asm"
INCLUDE "lib/math.asm"
START:
    ; use included macros / definitions
```

Paths are resolved relative to the file containing the `INCLUDE`. Additional
search paths can be supplied on the command line with repeatable `-I` options:

```sh
python mycpu_assembler.py src/main.asm -m rom -I lib -o build/main.hex
```

Nested includes are supported. Include cycles and missing files are errors.
The Python API accepts `source_path=` and `include_dirs=`; in-memory compiler
assembly without includes remains supported.

## MACRO / ENDM

```asm
MACRO INC_VAR, TARGET
    LDA \TARGET
    INC
    STA \TARGET
ENDM

VAR COUNTER = 00
INC_VAR COUNTER
```

Parameters can be written as `\PARAM` or `${PARAM}`. Arguments are
comma-separated and support quoted commas. A macro with no parameters is
written as `MACRO NAME` and invoked as `NAME`.

### Local labels

Use `%%label` inside a macro. Every invocation gets a distinct generated
symbol, for example:

```asm
MACRO SKIP_IF_ZERO, TARGET
    LDA \TARGET
    PASSA
    JZ %%DONE
    INC
%%DONE:
ENDM
```

Macros can invoke other macros. Recursive expansion, duplicate definitions,
wrong argument counts, and unclosed definitions are rejected. Expansion is
bounded to 32 nested levels and 10,000 macro calls to prevent runaway builds.
Nested macro *definitions* are not supported.

## Build and validation

```sh
python mycpu_assembler.py examples/macro_library_demo.asm -m rom \
  -o build/macro_library_demo.hex --listing build/macro_library_demo.lst
python -m pytest -q
```

The `comp.py` compiler uses the same assembler API, so generated compiler
assembly remains compatible and can use macro expansion if it emits macro
blocks. The compiler's current backend already emits fixed, optimized
instruction sequences and absolute addresses; mechanically wrapping those
sequences in macros would not reduce machine code or simplify the compiler's
semantic passes. Therefore this release improves the assembler and its library
workflow without risky changes to the AVO Lang compiler backend. The existing
compiler output is rebuilt and regression-tested against the updated assembler.