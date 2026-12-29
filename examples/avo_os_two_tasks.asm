; AVO-OS cooperative multitasking demo — two independent counter tasks.
; Load each 10-byte program into SRAM, then register both slots:
;   W 8100 0A 80 00 82 A0 60 00 82 C0 <TASK_YIELD_LO> <TASK_YIELD_HI>
;   W 8110 0A 80 01 82 A0 60 01 82 C0 <TASK_YIELD_LO> <TASK_YIELD_HI>
; Replace the final two bytes with the address of TASK_YIELD shown by the
; assembler listing for the matching AVO-OS ROM build.
;   TA 0 8100
;   TA 1 8110
;   TL
;   R 8200
;   R 8201
;   TD 0
;   TD 1
;
; Task 0: counter at 8200 = counter + 1; yield.
ORG 8100
TASK0:
    LDA 8200
    INC
    STA 8200
    JMP TASK_YIELD
;
; Task 1: counter at 8201 = counter + 1; yield.
ORG 8110
TASK1:
    LDA 8201
    INC
    STA 8201
    JMP TASK_YIELD
