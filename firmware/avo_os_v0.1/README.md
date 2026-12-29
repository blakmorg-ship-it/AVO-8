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
- Commands: `HELP`, `VER`, `CLS`.

## Not implemented yet
- Full cursor navigation and ANSI line redraw.
- Date/time entry, clock display, and CLOCK task.
- Cooperative scheduler.
- Port of Monitor Plus memory commands (`R/W/P/F/C/S/K/G`).

## Timing
The CPU frequency constant is configuration metadata at this stage; it does not generate a timer. Without a confirmed hardware timer, software timekeeping will require calibration and will be approximate, especially during blocking commands.

## Validation status
The source has been edited against the documented AVO-8 assembler syntax, but has not yet been assembled or run on the emulator or physical hardware. Do not treat this as a flash-ready image. The next step is assembler/emulator validation, followed by hardware testing in a separate ROM slot or backup.
