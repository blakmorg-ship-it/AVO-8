# AVO-OS v0.1 — shell foundation

Experimental separate ROM source for AVO-8. Monitor Plus is not modified.

## Hardware assumptions
- UART RX: `0x9FFD`; zero means no character is waiting.
- UART TX: `0x9FFF`.
- RAM line buffer: `0x9002–0x9029` (40 bytes).
- RAM write trampoline: `0x9A10–0x9A15`.
- CPU configuration constant: `CPU_FREQ_HZ EQU 50000d` (decimal 50,000).

## Implemented in this source
- Startup banner and prompt.
- Polling UART input.
- RAM-backed 40-byte line buffer.
- CR/LF line termination.
- Backspace handling for both `0x08` and `0x7F`.
- Commands: `HELP`/`H`/`?`, `VER`, `CLS`, `P` (write one byte, e.g. `P 8000 FF`), `R` (read one byte, e.g. `R 8000`), `F` (fill a range, e.g. `F 8000 10 FF`), `C` (copy a range, e.g. `C 8000 9000 10`), `K` (8-bit range checksum, e.g. `K 8000 10`),  `S` (search a range, e.g. `S 8000 10 FF`), and `G` (execute a RAM program, e.g. `G 8000`).
- POKE accepts four hexadecimal address digits and two hexadecimal data digits, uppercase `0-9`/`A-F`.

## Not implemented yet
- Full cursor navigation and ANSI line redraw.
- Date/time entry, clock display, and CLOCK task.
- Cooperative scheduler.
- Remaining Monitor Plus memory commands (`R/W/F/C/S/K/G`).

## Timing
The CPU frequency constant is configuration metadata at this stage; it does not generate a timer. Without a confirmed hardware timer, software timekeeping will require calibration and will be approximate, especially during blocking commands.

## Validation status
The base shell (`HELP`, `VER`, `CLS`, input editing) has passed the repository emulator smoke tests and was confirmed working on physical AVO-8 by the user. The `P` command has passed emulator checks, including invalid-digit rejection. `R` passes emulator checks for `00`, `7F`, `80`, and `FF`. `S` is under emulator validation. The new memory commands are not hardware-verified until separately tested on the board.
