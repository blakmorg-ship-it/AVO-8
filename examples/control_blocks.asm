; AVO MacroAssembler 0.2 control-block demonstration
; Uses only existing AVO-8 instructions; no hardware changes.

ORG 3000

; IFZ / ELSE / ENDIF
CLR                 ; A=00, Z=1
IFZ
    INC             ; selected: A=01, Z=0
ELSE
    DEC             ; skipped
ENDIF

; WHILEZ: body executes while the latest ALU result is zero.
CLR
PASSA               ; refresh flags: Z=1
WHILEZ
    INC             ; A becomes 01, Z clears, loop exits
ENDW
JMP SECOND_SECTION

; WHILEN: demonstrates a negative byte becoming non-negative.
ORG 3040
SECOND_SECTION:
LDA NEGATIVE_VALUE  ; A=FE (LDA itself does not change Z/N)
PASSA               ; refresh flags: N=1
WHILEN
    INC             ; FE -> FF (N=1), then FF -> 00 (N=0)
ENDW

DONE:
JMP DONE            ; monitor can stop/inspect here

ORG 3100
NEGATIVE_VALUE:
DB FE