# AVO-8 optional task watchdog

Status: firmware protocol and emulator model implemented; the external circuit is a design target and has **not** been built or hardware-verified.

## Purpose and limits

The AVO-8 scheduler is cooperative. A task that loops forever without reaching `TASK_YIELD` prevents the monitor and every other task from executing. Software alone cannot detect that state because the monitor is not running.

This watchdog is an external, independent timer. It is armed immediately before a task is dispatched and disarmed only when the task reaches `TASK_YIELD`. If the task fails to yield before the timeout, the circuit pulses CPU RESET. SRAM remains powered, so the boot code can read the watchdog cause latch and recover the task slot from the still-preserved `TASK_CURSOR`.

This is a recovery reset, not preemptive multitasking. It does not save A/B, flags, or an instruction continuation. It does not protect arbitrary programs launched with `G`, shell commands, or the monitor itself.

## MMIO contract

The watchdog uses the previously reserved MMIO address `0x9FFE`. The base firmware keeps it disabled until the external hardware is installed.

| Operation | Value | Meaning |
|---|---:|---|
| Write | `0xA5` | ARM watchdog and restart its countdown |
| Write | `0x5A` | DISARM watchdog and clear its countdown |
| Write | `0xC3` | Clear the sticky watchdog-reset cause |
| Read | `0xA0` | Disarmed, no latched watchdog reset |
| Read | `0xA1` | Disarmed, watchdog reset cause latched |
| Read | `0xA2` | Armed, no latched watchdog reset |
| Read | `0xA3` | Armed, watchdog reset cause latched |

Read format:

- Bits 7..4 are the fixed device signature `1010`.
- Bits 3..2 are zero.
- Bit 1 is the armed state.
- Bit 0 is the sticky watchdog-reset cause.

The firmware only needs bit 0 during boot. It saves the pre-reset `TASK_CURSOR`, clears the cause latch with `0xC3`, and prints a line such as:

```text
WDT RESET SLOT=00
```

The cursor value is valid because a CPU reset must not clear SRAM. After printing the report, normal boot initialization clears the old task registrations and counters.

## Firmware switch

In `firmware/avo_os_v0.1/AVO_OS_v0.1.asm`:

```asm
WATCHDOG_HW EQU 0
```

Keep it at `0` on the existing board. Once the watchdog circuit is wired and its MMIO decode is verified, change it to `1` and rebuild the ROM.

With the switch enabled:

1. Each active task's dispatch path writes `0xA5` to `0x9FFE` immediately before jumping to its entry address.
2. `TASK_YIELD` writes `0x5A` before updating the yield counter and returning to the input loop.
3. On reset, the firmware reads bit 0 of `0x9FFE`. If set, it captures `TASK_CURSOR`, clears the cause latch, and reports the slot after the boot banner.

The default-disabled build performs no reads or writes to `0x9FFE`, so boards without the added circuit remain unaffected.

## Proposed discrete-logic circuit

The target timeout is approximately 2 seconds. Use a timebase independent of the AVO-8 CPU clock; otherwise a stopped CPU clock could also stop the watchdog.

### Timebase

- CD4060 with a 32.768 kHz watch crystal as its oscillator.
- Use the CD4060 `Q14` output (nominally 2 Hz).
- Feed that into a 74HC4040 binary counter. Reset the 4040 when the watchdog is armed or disarmed.
- Use the 74HC4040 `Q3` output (divide-by-8) as the timeout indication. Its first rising transition occurs on the fourth incoming clock edge, giving approximately 1.5–2 seconds from ARM depending on the phase of the free-running CD4060 output.

The CD4060 oscillator should remain running continuously. ARM resets only the 4040 countdown, not the crystal oscillator.

### Control and reset

Use discrete logic to implement:

- An `ARMED` latch. Set it on a decoded write of `0xA5`; clear it on `0x5A` or timeout.
- A clock gate so the 4040 counts CD4060 pulses only while `ARMED=1`.
- A reset path from the 4040 timeout edge that clears `ARMED`, sets a separate sticky `CAUSE` latch, and triggers a 74HC123 monostable.
- The 74HC123 output drives the AVO-8 CPU RESET input. Select Q or /Q to match the actual reset polarity on the board; verify the pulse width against the CPU reset circuitry.
- A separate clear path from a decoded write of `0xC3` to reset the `CAUSE` latch. The watchdog-generated CPU RESET pulse must **not** clear this latch. A true power-on reset may clear it.

For the read path, drive `0xA0 | (ARMED << 1) | CAUSE` onto the data bus only when the CPU reads `0x9FFE`.

### Address and bus safety

Decode the full 16-bit address `0x9FFE`, together with the CPU's read/write strobes. When this address is selected:

- inhibit SRAM chip select so SRAM and watchdog logic never drive the data bus simultaneously;
- on a read, enable the watchdog status byte onto the data bus;
- on a write, latch the data byte and decode only `A5`, `5A`, or `C3`.

Do not decode only A15 or a loose upper-address range: `0x9FFE` must not alias ordinary SRAM, UART RX `0x9FFD`, or UART TX `0x9FFF`.

The exact gate polarities and RESET pin connection depend on the existing AVO-8 memory-decode and reset wiring. This document fixes the logical interface, not a pin-for-pin schematic; check those signals on the actual board before wiring the output stage.

## Emulator model and tests

The instruction-level emulator accepts `CPU(..., watchdog_timeout_steps=N)`. In this mode, `0x9FFE` behaves as the status/control register and the watchdog timeout is modeled in executed instructions. This is deterministic test instrumentation, not a conversion of the physical timeout into CPU instruction counts.

The AVO-OS test suite builds a second image with `WATCHDOG_HW EQU 1` and verifies:

- normal yielding task arms and then disarms the watchdog without a reset;
- a task that loops at its entry address triggers a CPU reset;
- the reset cause survives the CPU reset;
- SRAM retains the active slot number;
- the next boot prints `WDT RESET SLOT=00` and clears the sticky cause.

The hardware timeout, reset polarity, actual SRAM retention during CPU reset, and bus decode still require physical validation.
