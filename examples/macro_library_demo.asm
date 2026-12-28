; Build from the project root:
; python mycpu_assembler.py examples/macro_library_demo.asm -m rom \
;   -o build/macro_library_demo.hex --listing build/macro_library_demo.lst
ORG 3000
VAR COUNTER = 00
INCLUDE "lib/counter_macros.asm"

START:
    INC_VAR COUNTER
    INC_VAR COUNTER
    DEC_VAR COUNTER
DONE:
    JMP DONE