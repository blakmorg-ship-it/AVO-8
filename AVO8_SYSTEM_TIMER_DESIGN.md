# AVO-8 system timer — hardware and scheduler proposal

**Status: design proposal only.** No timer hardware or timer MMIO behavior is implemented in the current AVO-OS firmware or emulator. The address and circuit below must be checked against the actual AVO-8 decode and bus wiring before construction.

## 1. Goals and boundaries

The first timer revision should provide a monotonic, CPU-independent tick counter that software can read through memory-mapped I/O.

It is intended to support:
- elapsed-time measurements;
- bounded delays;
- delayed wake-up of cooperative AVO-OS tasks;
- periodic cooperative task execution.

It is not an interrupt controller. It does not preempt a task, interrupt a tight loop, save CPU registers, or replace the optional external watchdog. The existing cooperative model remains: a task must explicitly yield or sleep before another task can run.

## 2. Proposed MMIO contract

| Address | Proposed function | Access |
|---|---|---|
| `0x9FFC` | Low 8 bits of the free-running timer counter | Read-only |
| `0x9FFD` | UART RX | Existing |
| `0x9FFE` | Reserved for the optional watchdog; unchanged | Not used by this proposal |
| `0x9FFF` | UART TX | Existing |

The proposed timer read returns the current 8-bit counter value. Writes to `0x9FFC` have no effect.

**Memory-map impact:** `0x9FFC` is currently the last byte in the ordinary program-allocation range `0x9A46–0x9FFC`. Before enabling the timer, the compiler's allocatable end must move down by one byte so that the range ends at `0x9FFB`. The timer address must also be listed as reserved MMIO in the memory-map documentation and CPU configuration. Do not make this allocation change until the hardware address decode is confirmed.

The hardware decoder must compare the complete 16-bit address `0x9FFC`. During a timer read it must:
1. inhibit SRAM output for the selected address;
2. enable the timer's tri-state bus buffer only for a CPU read of `0x9FFC`;
3. leave the data bus high-impedance at all other addresses and during writes.

A partial address decode is not acceptable: the timer must not alias ordinary SRAM, UART RX, UART TX, or the optional watchdog address.

## 3. Proposed time base

Use a separate 32.768 kHz watch crystal and CD4060 oscillator/divider. The CD4060 output at divide-by-4096 is nominally:

`32768 / 4096 = 8 Hz`

That output clocks a 74HC4040 binary counter. Its lowest eight counter outputs form the timer byte. Connect those outputs, in bit order, to a tri-state buffer such as a 74HC244; enable the buffer only when the CPU reads `0x9FFC`.

Nominal timing:
- one timer tick: 125 ms;
- 8-bit counter wrap: 256 ticks, or 32 seconds;
- half-range: 127 ticks, or 15.875 seconds.

The timer runs independently of the AVO-8 CPU clock. The counter need not be reset to zero at CPU boot: software should use differences between two readings, not assume a particular initial value.

This is a functional block proposal, not a pin-by-pin schematic. Confirm the CD4060 output frequency and polarity, 74HC4040 clock edge, bus-buffer polarity, SRAM chip-select polarity, and CPU read strobe against the actual board before wiring it.

The separate watchdog proposal in [AVO8_WATCHDOG_DESIGN.md](AVO8_WATCHDOG_DESIGN.md) also uses a CD4060 and a 74HC4040, but its 4040 is reset whenever the watchdog is armed or disarmed. Do not share that 4040 with this free-running system timer. If both circuits are ever installed, they may share the 32.768 kHz crystal and CD4060 oscillator/divider only: route the appropriate CD4060 outputs to two separate 4040 counters, with separate control and bus interfaces. The watchdog remains disabled by default.

## 4. Safe software time arithmetic

The counter wraps from `0xFF` to `0x00`. Compute elapsed ticks modulo 256:

`elapsed = (now - start) & 0xFF`

For deadline checks, use an 8-bit signed difference:

`difference = now - deadline`

A negative result (`N=1`) means the deadline is still in the future; zero (`Z=1`) or a positive result (`N=0`, `Z=0`) means it has been reached. This is unambiguous only when every requested delay is in the range 0–127 ticks and software checks the deadline before the counter can advance another 128 ticks beyond it.

At 8 Hz, the safe single-delay range is therefore up to 15.875 seconds. Longer waits should be split into smaller intervals. Do not use absolute tick values as wall-clock time.

The CPU currently exposes Z and N flags but no general-purpose carry flag. The proposed one-byte deadline comparison can use the existing 8-bit subtraction and N/Z flags; it does not require an ISA change.

## 5. Cooperative scheduler extension

After the hardware counter and emulator model are verified, the scheduler can gain a `WAIT` task state and a one-byte wake deadline per slot.

Proposed task API:

```asm
    LDI A, 08       ; wait eight ticks (about one second)
    JMP TASK_SLEEP
```

`TASK_SLEEP` would:
1. read the current timer byte;
2. add the requested delay modulo 256;
3. store the resulting deadline for the currently dispatched slot;
4. mark that slot `WAIT`;
5. return to the scheduler.

When the scheduler examines a `WAIT` slot, it compares the timer with that slot's deadline. A due slot is changed back to `ON` and becomes eligible for dispatch. A slot whose deadline has not arrived is skipped.

This keeps the existing restart-at-entry task model: task progress and application state remain in user RAM. The sleep API does not save A, B, flags, or an instruction continuation. The existing `TASK_YIELD` behavior and `R`/ `Y` diagnostics must remain documented and tested; the meaning of the yield counter should be settled before counting `TASK_SLEEP` calls.

The WAIT state must also be integrated deliberately with `TA`, `TD`, `TP`, `TR`, `TI`, `TL`, and `TC`. In particular, pause/resume semantics for a sleeping task should not be inferred accidentally from the current ON/PAUSE transitions.

## 6. Implementation sequence

1. Confirm the actual 16-bit address decoder, SRAM inhibit, read/write strobes, and data-bus buffer path on the physical AVO-8.
2. Build the crystal/CD4060/74HC4040 timer block and verify an approximately 8 Hz counter increment independently with an oscilloscope or logic probe.
3. Add the `0x9FFC` MMIO model to the emulator with a configurable deterministic tick period.
4. Reserve `0x9FFC` in the compiler allocator and document the one-byte reduction in ordinary SRAM capacity.
5. Add timer read tests, including monotonic increments and `0xFF → 0x00` wraparound.
6. Add the `WAIT` state and `TASK_SLEEP` only after the hardware interface and emulator model agree.
7. Validate timer reads and sleep/wake behavior on the physical AVO-8.

## 7. Current implementation status

- AVO-OS v0.1 currently has no system timer.
- `CPU_FREQ_HZ EQU 50000d` is metadata; it does not create elapsed-time ticks.
- The scheduler is currently UART-poll-driven and cooperative.
- No interrupt or preemptive task switching is proposed in this first timer revision.
- The optional watchdog remains a separate, disabled feature at `0x9FFE`.
- The 8 Hz time base and `0x9FFC` MMIO address are proposals, not hardware-verified facts.
