# AVO-OS v0.1 — UART bootstrap

Experimental separate ROM source for AVO-8. This first milestone establishes startup, a prompt, bounded character echo, Enter handling, and Backspace compatibility. It does not replace Monitor Plus.

## Hardware assumptions
- UART RX: `0x9FFD`; zero means no character is waiting.
- UART TX: `0x9FFF`.
- CPU configuration constant: `CPU_FREQ_HZ EQU 50000`.

## Current scope
- Startup banner and prompt.
- Polling UART input.
- CR/LF line termination.
- Backspace handling for both `0x08` and `0x7F`.
- 40-character input limit.

## Next milestones
1. Add a real RAM-backed line buffer and command dispatcher.
2. Add cursor movement / ANSI editing after confirming terminal behavior.
3. Add date/time entry and status bar.
4. Add cooperative task scheduler and CLOCK task.

## Timing note
The CPU frequency constant is configuration metadata at this stage; it does not yet generate a clock. Without a confirmed hardware timer, software timekeeping will need calibration and will be approximate, especially during blocking commands.

## Validation status
Source-only development milestone. It has not yet been assembled or run on hardware. Do not flash as a production image; validate with the repository assembler/emulator first.
