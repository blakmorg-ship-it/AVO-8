# AVO-OS v0.1 — shell foundation

Experimental separate ROM source for AVO-8. Monitor Plus is not modified.

## Hardware assumptions
- UART RX: `0x9FFD`; zero means no character is waiting.
- UART TX: `0x9FFF`.
- RAM line buffer: `0x9002–0x9029` (40 bytes).
- RAM write trampoline: `0x9A10–0x9A15`.
- CPU configuration constant: `CPU_FREQ_HZ EQU 50000d` (decimal 50,000).

## Implemented in this source
- Startup banner and prompt. RAM programs can return to the shell through the `PROMPT` label; it starts a fresh terminal line before displaying `> `.
- Polling UART input.
- RAM-backed 40-byte line buffer.
- CR/LF line termination.
- Backspace handling for both `0x08` and `0x7F`.
- ANSI cursor navigation: left/right arrows and Home/End; cursor position is tracked in RAM.
- Four-entry circular command history: Up walks from the newest command toward older entries; Down walks back toward newer entries and clears the line after the newest entry. Each entry stores up to 40 characters. The history is volatile and is cleared on reboot.
- Line editing: printable characters can be inserted at the cursor; the tail is shifted and redrawn. ANSI Delete (`CSI 3~`) removes the character at the cursor; Backspace removes the character before the cursor.
- Commands: `HELP`/`H`/`?`, `VER`, `CLS`, `D` (dump a byte range as hexadecimal, e.g. `D 8000 10`), `P` (write one byte, e.g. `P 8000 FF`), `W` (write 1–10 bytes in one line, e.g. `W 8000 04 AA BB CC DD`), `R` (read one byte, e.g. `R 8000`), `F` (fill a range, e.g. `F 8000 10 FF`), `C` (copy a range, e.g. `C 8000 9000 10`), `K` (8-bit range checksum, e.g. `K 8000 10`), `S` (search a range, e.g. `S 8000 10 FF`), `G` (execute a RAM program, e.g. `G 8000`), `TA` (register a cooperative task, e.g. `TA 0 8100`), `TD` (disable a task, e.g. `TD 0`), `TP` (pause an ON task), `TR` (resume a PAUSE task), `TL` (list all four task slots, states, entry addresses and dispatch counts), `TI <slot>` (show detailed information for one slot, including dispatch and yield counts), and `TC` (clear all four task slots, addresses, counters and the scheduler cursor). A running task can terminate permanently with `JMP TASK_EXIT`; its slot is marked `DONE` and is no longer dispatched.
- POKE accepts four hexadecimal address digits and two hexadecimal data digits, uppercase `0-9`/`A-F`.
- First callable system API v0.1: `SYS_PUTC` (UART byte output), `SYS_TASK_ID` (current slot), `SYS_YIELD` and `SYS_EXIT`. Returning services use the shared `0x9AD0–0x9AD2` software trampoline; see [AVO8_SYSTEM_API.md](../../AVO8_SYSTEM_API.md) for the ABI, register effects and calling example. The ABI is single-level/non-reentrant because the CPU has no hardware CALL/RET stack.
- Four-slot cooperative task scheduler. While UART input is idle, the scheduler checks one slot per poll and dispatches only `ON` tasks in round-robin order. Slot states are `OFF=0`, `ON=1`, `DONE=2` and `PAUSE=3`. `TP 0` changes only an `ON` slot to `PAUSE`; the scheduler skips paused slots. `TR 0` changes only a `PAUSE` slot back to `ON`. Invalid transitions (including resuming `OFF` or `DONE`) are rejected. Pause/resume preserves the task address and both counters; it does not save a CPU continuation or register context. `TA 0 8100` registers or replaces slot 0 with a task entry in SRAM, marks it `ON` and resets that slot's dispatch/yield counters; `TD 0` changes the state to `OFF` but preserves the address and counters; `TP 0` pauses an `ON` slot and `TR 0` resumes a `PAUSE` slot without resetting either counter; `TC` disables all slots, clears their entry addresses and counters, and resets the round-robin cursor. A task that has finished permanently jumps to `TASK_EXIT`; the OS marks its current slot `DONE`, preserves its entry address and counters, and advances to the next slot without incrementing the yield count. Re-registering a `DONE` slot with `TA` starts it afresh. Valid task entry points are restricted to user SRAM `0x8000–0x8FFF`. The OS-reserved region `0x9000–0x9FFF` (including state, trampolines and UART/MMIO) is rejected to prevent a task from starting inside monitor data or control code.
- `TL` prints one row per slot in the form `0 ON 8100 R=2A`, `1 PAUSE 8110 R=01`, `2 DONE 8120 R=01` or `3 OFF 0000 R=00`. `R` is the number of times that slot has been dispatched. `TI 0` prints the selected slot in the expanded form `0 ON 8100 R=2A Y=19`, where `Y` counts actual jumps through `TASK_YIELD`. Both values are two-digit hexadecimal bytes and wrap from `FF` to `00`. `TD` preserves both counters; re-registering with `TA` resets both; `TC` clears both for every slot.
- Each active slot's dispatch counter increments immediately before the scheduler jumps to its entry point. The yield counter increments only when execution reaches `TASK_YIELD`; scheduler skips over inactive slots do not increment it. Comparing `R` and `Y` helps reveal tasks that were launched but did not yield. A task that never yields can still block the shell and all other tasks.
- A task that will continue later must perform one short unit of work and finish with `JMP TASK_YIELD`. A task that has completed all its work uses `JMP TASK_EXIT` instead. The scheduler then advances to the next slot and returns to the UART input loop. Tasks are restarted at their entry address on each dispatch, so persistent progress belongs in the task’s own RAM variables.
- Optional external task watchdog. With `WATCHDOG_HW EQU 1`, the scheduler arms the watchdog before each task dispatch and disarms it only at `TASK_YIELD`. On timeout the external circuit resets the CPU; the boot banner reports `WDT RESET SLOT=00` using the SRAM-preserved scheduler cursor. The default `WATCHDOG_HW EQU 0` keeps existing boards compatible until the circuit is installed.
- The scheduler is cooperative, not preemptive: no timer interrupt, stack, or register-context save/restore is used. A task that fails to yield can block the shell until the optional external watchdog resets the CPU. A/B and flags are not preserved across yields; tasks must not rely on their values after yielding.

## Not implemented yet
- Full terminal compatibility beyond the supported ANSI sequences; behavior can vary between terminal emulators.
- Preemptive timer scheduling is not implemented. The optional watchdog interface is emulator-tested, but the external circuit at `0x9FFE` is not wired or hardware-verified; leave `WATCHDOG_HW EQU 0` until the circuit is installed.
- `W` block write is implemented; it accepts 1–10 data bytes per command because the input line buffer is 40 bytes. The hexadecimal byte count must match the supplied data exactly.
- `D` memory dump reads the requested number of bytes from the supplied 16-bit address and prints each byte as two hexadecimal digits followed by a space. The count is an 8-bit hexadecimal value.

The ROM reset vector occupies `0x0000–0x0002`; the monitor body now starts immediately at `ORG 0003`, with no unused 4-KiB gap. In the current build, `TASK_YIELD` is at `0x05D8` and `TASK_EXIT` at `0x062D`. The checked-in RAM examples use these addresses; emulator tests verify them against the assembled labels.

## Timing
The CPU frequency constant is configuration metadata; it does not generate a timer. The cooperative scheduler is driven by idle UART polling, not elapsed time, so it provides no fixed task periods or real-time guarantees. The optional watchdog uses its own independent clock and is intended only to recover from a task that fails to yield; it does not provide preemptive scheduling.

A proposed independent system timer and cooperative delayed-task design is documented in [AVO8_SYSTEM_TIMER_DESIGN.md](../../AVO8_SYSTEM_TIMER_DESIGN.md). The proposed `0x9FFC` timer register and 8 Hz CD4060/74HC4040 time base are not implemented or hardware-verified. The current firmware does not reserve or access that address.

## Validation status
The base shell (`HELP`, `VER`, `CLS`, input editing) was confirmed working on physical AVO-8 by the user. The newer cursor navigation, insertion and Delete behavior have also been confirmed working on physical AVO-8 by the user. The four-entry Up/Down command history has been confirmed working on physical AVO-8 by the user. The memory commands `P`, `W`, `R`, `F`, `C`, `K`, `S`, `D`, and `G`, plus cooperative task registration/dispatch, pass the repository emulator smoke tests, including invalid hex rejection, byte-boundary formatting, bounded fill/copy, checksum, search, block writes of 1 and 10 bytes, rejection of malformed/oversized block writes, `TL` slot/state/address output, rejection of OS-reserved task entry points, and round-robin execution of two independent RAM tasks with separate counters. The memory dump command, cooperative task scheduler, and optional watchdog protocol are emulator-tested but not yet hardware-verified. The watchdog hardware design is specified in [AVO8_WATCHDOG_DESIGN.md](../../AVO8_WATCHDOG_DESIGN.md); the feature remains disabled by default.
