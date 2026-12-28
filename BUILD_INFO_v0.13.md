# AVO Lang v0.13 preview build information

- Base source: AVO Lang v0.12 preview archive supplied for this task.
- Compiler: `comp.py` (v0.13 development preview).
- Runtime: `math_runtime.py` (v0.12 math algorithms retained; 16-bit array-address helper added at ROM `0x7500`).
- Monitor: Monitor Plus source unmodified.
- Firmware: `build/v013/firmware.hex`.
- Program names: `ARRV013`, `HELLO`.
- ROM execution window: `0x3000–0x4FFF`.
- SRAM: 8 KiB; the ARRV013 memory map and optional reservations are in `MEMORY_MAP_v0.13.md` and `build/v013/programs.map`.
- Verification: 20/20 emulator scripts passed; integrated `DIR`/`RUN` image passed emulator execution.
- Physical hardware verification: not performed.
- Release status: partial development preview; not a complete v0.13 release.