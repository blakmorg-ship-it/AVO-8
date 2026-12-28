# AVO Lang v0.13 — extended math build

## Image

- Intel HEX: `build/v013_math/firmware.hex`
- Program: `MATHV013`
- Entry / ROM base: `0x3000`
- Program image size: `0x0F57` bytes (`0x3000–0x3F56`)
- The image intentionally contains one program. The extended math runtime is placed in multiple relocated ROM intervals; adding more programs can enlarge the generated Monitor Plus catalogue and fragment the remaining intervals.
- Program SRAM: `ram_used=0x0036`, `ram_free=0x1EA4`, `ram_system_reserved=0x0126`, `stack_reserved=0`, `heap=OFF`.

## Run

Flash the complete `firmware.hex`, then use:

```text
DIR
RUN MATHV013
```

The program prints sample results for `atan`, `atan2`, `tan`, `log`, `exp`, and `pow`, then demonstrates the `log(-1)` domain status at `0x93EF`.

## Verification

The image was executed in the instruction-level emulator both by direct ROM entry and through Monitor Plus `DIR` / `RUN`. The physical AVO-8 board was not tested.