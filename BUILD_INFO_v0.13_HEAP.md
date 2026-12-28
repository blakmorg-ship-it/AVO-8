# AVO Lang v0.13 — heap milestone build

## Firmware

- `build/v013_heap/firmware.hex`
- Programs: `HEAPDEMO`, `HEAPFRAG`, `HEAPARRAY`, `HELLO`
- Generated program map: `build/v013_heap/programs.map`
- Load commands: `build/v013_heap/load_commands.txt`
- Generated assembly and listings: `build/v013_heap/asm/`

## Emulator result

The four-program image passes direct ROM execution and the Monitor Plus sequence:

```text
DIR
RUN HEAPDEMO
RUN HEAPFRAG
RUN HEAPARRAY
RUN HELLO
```

See `VALIDATION_REPORT_v0.13.md` for exact result checks and known limitations.

No physical AVO-8 hardware validation is claimed.