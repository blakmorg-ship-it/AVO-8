# AVO Lang v0.12 preview build

Base: v0.11 development preview.

Implemented: table-free Q8.8 sine/cosine, per-program RAM allocation across free physical SRAM ranges, conditional reservation of runtime workspaces, removal of the fixed 256-byte global variable arena, compact zeroing for large arrays, and RAM usage/range reporting in `programs.map`. A program with no runtime workspace needs can allocate all 8074 ordinary SRAM bytes (`8000–8FFF`, `902D–99FF`, `9A46–9FFC`).

The programs continue to execute directly from ROM. Since the ISA has no indirect load/store, allocation is static at compile time; the RAM lifetime is per program because the monitor runs one program at a time.

Emulator regression suite: all tests pass, including the new dynamic RAM and table-free trig tests. Physical hardware validation remains outstanding.