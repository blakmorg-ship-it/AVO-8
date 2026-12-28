# AVO Lang v0.13 — string runtime milestone

## Firmware

- `build/v013_strings/firmware.hex`
- Programs: `STRINGS`, `HELLO`
- Program map: `build/v013_strings/programs.map`
- Monitor commands: `build/v013_strings/load_commands.txt`
- Generated assembly/listings: `build/v013_strings/asm/`

## Implemented string subset

- Two-byte mutable string descriptors pointing to NUL-terminated heap payloads.
- ASCII ROM literals; literal `print`/`println`, `strlen` and `strcmp` do not require a heap when used without mutable string objects.
- `strlen`, `strcmp`, content-copy assignment, `strcpy`, `strcat`, explicit `free(string)`, UART output, and checked 16-bit character indexing.
- Allocate-copy-free replacement semantics preserve the old value on OOM and support self-concatenation.

## Emulator results

The image runs directly from the `STRINGS` ROM entry and through Monitor Plus `DIR` / `RUN STRINGS` / `RUN HELLO`. `STRINGS` prints the expected literal and mutable string output and reports heap status `0`. The following `HELLO` program executes with `heap=OFF`. See `VALIDATION_REPORT_v0.13.md` and `tests/test_strings.py`.

No physical AVO-8 hardware validation is claimed.