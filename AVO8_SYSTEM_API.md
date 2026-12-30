# AVO-OS system API v0.1

**Status:** first callable services are implemented in the AVO-OS ROM and covered by emulator tests. This API is separate from the monitor command parser. It is intended for small assembly programs and cooperative tasks running under AVO-OS.

## ABI

The AVO-8 has no hardware CALL/RET instruction or hardware stack. Returning system services therefore use one shared software return trampoline:

| Symbol | Address | Meaning |
|---|---:|---|
| `SYS_RETURN` | `0x9AD0` | RAM instruction `JMP [SYS_RET_LO:SYS_RET_HI]` |
| `SYS_RET_LO` | `0x9AD1` | Low byte of caller continuation address |
| `SYS_RET_HI` | `0x9AD2` | High byte of caller continuation address |

Before calling a returning service, the caller must write the address of its continuation to `SYS_RET_LO` and `SYS_RET_HI`, then jump to the service entry point. The service returns by jumping to `SYS_RETURN`.

This is a **single-level, non-reentrant ABI**. A service call must not be nested before its caller resumes. The return pointer is shared with the scheduler's dispatch trampoline: the scheduler rewrites it before every task dispatch, and a task may temporarily use it for a system call. The pointer must not be assumed to retain a value across a yield or exit.

The API does not automatically save A, B, or flags. Each service documents its register effects. User tasks must keep persistent state in their own RAM and must not expect registers to survive `SYS_YIELD`.

## Services

### `SYS_PUTC` — transmit one byte

- Input: `A = byte`
- Output: byte written to UART TX (`0x9FFF`)
- Return: normal return through `SYS_RETURN`
- Register effects: A and B are unchanged by the service.
- Blocking: no software wait is performed; the current UART hardware interface is assumed to accept the write.

### `SYS_TASK_ID` — current task slot

- Input: none
- Output: `A = 0x00–0x03`, the currently dispatched slot number
- Return: normal return through `SYS_RETURN`
- Register effects: A is replaced; B is unchanged. Flags reflect the loaded slot value.

### `SYS_YIELD` — voluntarily return to the scheduler

- Input: none
- Output: none
- Return: does not return to the instruction after the call. Control enters the scheduler.
- Effect: increments the current slot's yield counter and advances round-robin scheduling.

### `SYS_EXIT` — finish the current task

- Input: none
- Output: none
- Return: does not return.
- Effect: marks the current slot `DONE`, preserves its entry address and counters, and advances the scheduler. It does not increment the yield counter.

## Example call sequence

A returning call must install its continuation address before entering the service. In assembly, a word containing the continuation address can be read as two bytes:

```asm
    ; SYS_PUTC example. SYS_PUTC_RETURN is a ROM word containing
    ; the address of AFTER_PUTC (little-endian).
    LDA SYS_PUTC_RETURN
    STA SYS_RET_LO
    LDA SYS_PUTC_RETURN+1
    STA SYS_RET_HI
    LDI A, 41             ; ASCII 'A'
    JMP SYS_PUTC

AFTER_PUTC:
    ; Continue here after the byte has been transmitted.
    JMP SYS_YIELD

SYS_PUTC_RETURN:
    DW AFTER_PUTC
```

For code copied to RAM, ensure the stored continuation word contains the **runtime RAM address** of the continuation, not the ROM address of the source template. A loader or assembler/linker must relocate that word accordingly.

## Memory and compatibility

- `0x9AD0–0x9AD2` are OS-reserved trampoline bytes; applications must not modify them except through the documented call protocol.
- User task entry points remain restricted to `0x8000–0x8FFF`.
- `0x9FFD` and `0x9FFF` remain UART RX/TX. `0x9FFE` remains reserved for the optional watchdog.
- No timer, delay, keyboard-input, memory-allocation, or preemptive scheduling service is exposed yet. In particular, `CPU_FREQ_HZ` is metadata, not a timer.
- `SYS_YIELD` and `SYS_EXIT` are task-context services. Calling them from the monitor's foreground command handler is not a supported use.

## Versioning

This is API v0.1. New services should be added without changing existing service semantics or the trampoline ABI. The first implemented set is deliberately small: UART byte output, current task ID, cooperative yield, and task exit.


## ABI v0.2 — service dispatcher

ABI v0.2 is additive: the v0.1 direct entry points remain available. A caller
sets the shared return pointer exactly as in v0.1, writes arguments to the
system parameter bytes, places a service ID in A, and jumps to `SYS_CALL`.

| Symbol | Meaning |
|---|---|
| `SYS_CALL` | Common service dispatcher entry |
| `SYS_ARG0`, `SYS_ARG1` | One-byte argument slots |
| `SYS_RESULT` | One-byte result slot |
| `SYS_ERROR` | Error status; zero means success |
| `SYS_SERVICE` | Internal dispatcher scratch byte |

Service IDs:

| ID | Service | Arguments | Result |
|---:|---|---|---|
| `0x01` | PUTC | `SYS_ARG0 = byte` | `SYS_RESULT = 0` |
| `0x02` | TASK_ID | none | `SYS_RESULT = slot 0–3` |
| `0x03` | YIELD | none | Does not return |
| `0x04` | EXIT | none | Does not return |

Unknown service IDs return normally with `SYS_ERROR = 1` and
`SYS_RESULT = 1`. Every recognized returning service clears
`SYS_ERROR` to zero before execution. The dispatcher is non-reentrant and
uses the same single return trampoline as v0.1. The parameter bytes are
OS-reserved; applications must not use them as general-purpose storage.


## ABI v0.3 — counted string output

Two services extend the v0.2 dispatcher:

| ID | Service | Inputs | Result |
|---:|---|---|---|
| `0x05` | `SYS_PRINT` | `SYS_ARG0:SYS_ARG1` = 16-bit source address (low:high); `SYS_LENGTH` = byte count | `SYS_RESULT = 0` |
| `0x06` | `SYS_PRINTLN` | Same as `SYS_PRINT` | Prints the bytes followed by CRLF; `SYS_RESULT = 0` |

The services are length-counted, not NUL-terminated. A length of zero prints
nothing for `SYS_PRINT` and only CRLF for `SYS_PRINTLN`. The source pointer
is advanced as bytes are transmitted, including carry from the low to high
byte; therefore the caller's `SYS_ARG0/1` values and `SYS_LENGTH` are
consumed/updated. A/B and flags are clobbered. The services are synchronous
and do not yield. They use a dedicated RAM indirect-read trampoline at
`0x9AE0–0x9AE5`, separate from the shared caller-return trampoline.


## ABI v0.4 — non-blocking UART input

Service ID `0x07` is `SYS_GETC`.

- Input: none.
- Output when data is available: `SYS_RESULT` contains one received byte and
  `SYS_ERROR = 0`.
- Output when no data is available: `SYS_RESULT = 0` and `SYS_ERROR = 2`.
- The service reads `UART_RX` (`0x9FFD`) exactly once and returns immediately;
  it never waits for input. A caller can poll it and perform other work between
  calls.
- The current UART interface uses byte value `0x00` as its empty-queue
  sentinel (the monitor itself follows this convention). Consequently a NUL
  byte cannot be distinguished from no data and is not supported by this
  interface. This is a hardware-interface limitation, not a limitation added
  by the dispatcher.
- A/B and flags are clobbered. The service is synchronous and returns through
  the normal shared `SYS_RETURN` trampoline.

