; Reusable AVO-8 macro library.
; Macro-local labels use %%NAME and become unique per invocation.
MACRO INC_VAR, TARGET
    LDA \TARGET
    INC
    STA \TARGET
ENDM

MACRO DEC_VAR, TARGET
    LDA \TARGET
    DEC
    STA \TARGET
ENDM