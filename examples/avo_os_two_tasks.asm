; AVO-OS cooperative multitasking demo — two independent counter tasks.
; This example targets the current AVO-OS ROM build where TASK_YIELD = 05D8.
; Load the two 10-byte RAM programs:
;   W 8100 0A 80 00 82 A0 60 00 82 C0 D8 05
;   W 8110 0A 80 01 82 A0 60 01 82 C0 D8 05
; Then register and inspect them:
;   TA 0 8100
;   TA 1 8110
;   TL
;   R 8200
;   R 8201
;   TD 0
;   TD 1
;
; Each program increments its own counter and jumps to TASK_YIELD.
; IMPORTANT: if the AVO-OS ROM changes, check TASK_YIELD in the matching
; AVO_OS_v0.1.lst and replace the final two bytes in both W commands.
