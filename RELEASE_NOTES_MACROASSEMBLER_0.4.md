# Release notes — AVO MacroAssembler 0.4

- Added `INCLUDE "file.asm"`, nested relative includes, and repeatable CLI `-I` search paths.
- Added `MACRO` / `ENDM` definitions with comma-separated parameters.
- Added `\\PARAM` and `${PARAM}` parameter substitution.
- Added per-invocation `%%local_label` symbols.
- Added nested macro calls and recursion / expansion limits.
- Added diagnostics for missing includes, include cycles, duplicate definitions, wrong argument counts, and unterminated macros.
- Preserved existing ISA, structured control blocks, FOR loops, and compiler interface.
- This MacroAssembler 0.4 release did not add indexed array operations. Immediate-load instructions were added in a later AVO-8 ISA update; indirect addressing remains a separate hardware limitation.
- AVO Lang source-language semantics and code generator were left unchanged: macro expansion occurs in the assembler stage, and the current compiler backend does not contain a repeated boilerplate pattern whose macroization would materially simplify or shrink the generated machine code.