; AVO-OS one-shot task demo.
; The task increments a counter once and then permanently exits.
; Current ROM build: TASK_EXIT = 162A. Refresh the final two bytes from
; TASK_EXIT in the matching AVO_OS_v0.1.lst after rebuilding the ROM.
;
; Load the task at 8120:
;   W 8120 0A 80 02 82 A0 60 02 82 C0 2A 16
;
; Register and inspect it:
;   TA 2 8120
;   TL
;   TI 2
;   R 8202
;
; Expected after the first scheduler dispatch:
;   2 DONE 8120 R=01
;   2 DONE 8120 R=01 Y=00
;   R 8202 -> 01
;
; The task remains DONE and is not dispatched again. TD changes it to OFF;
; TA 2 8120 registers it again and resets its R/Y counters.
