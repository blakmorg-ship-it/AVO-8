# AVO Lang v0.12 development preview

## Changes from v0.11

- Replaced the 1608-entry (3216-byte) Q8.8 sine table with an algorithmic sine/cosine routine at ROM `7000–74E9`. It performs angle reduction and uses Bhaskara's rational approximation. Selected emulator sweeps measured a maximum error of 2 Q8.8 LSB for sine and 1 LSB for cosine.
- Removed the old trig ROM-read trampoline at `93F3–93F8`; those RAM addresses are available to programs.
- Added a per-program RAM allocator. It assigns absolute addresses across free SRAM ranges and protects Monitor Plus, UART, recursion frames, and runtime scratch only when the corresponding feature is used. A non-recursive program without math/numeric-print/PRNG can allocate all 8074 ordinary SRAM bytes.
- Removed the fixed 256-byte user-variable arena at `9400–94FF`. Program data may use most of the available 8-KiB SRAM. Arrays can be up to 8192 elements when a contiguous range is available; dynamic indexing remains limited to arrays of 256 elements because indices are bytes. Large array zeroing uses a compact runtime trampoline loop.
- Programs still execute directly from ROM and run sequentially. Their RAM maps are independent and can reuse the same physical addresses on subsequent `RUN` commands.
- Scalar globals are cleared on entry; arrays retain declaration-time zero initialization.
- `programs.map` now reports RAM usage, free bytes, recursive-stack reservation, and allocated ranges.

## Important implementation detail

This is compile-time static allocation with per-program lifetime, not a general-purpose heap or `malloc` implementation. AVO-8 has no indirect LDA/STA, so variable addresses must be fixed in the ROM image. Since only one program executes at a time, each image can reuse the same RAM address ranges.

## Verification

- All existing v0.11 regression tests pass in the instruction-level emulator.
- Added tests verify allocations above 256 bytes and sequential reuse of RAM by different ROM programs.
- Added a trig sweep over positive, negative, and large angles; maximum observed error was 2 Q8.8 LSB.
- Intel HEX checksums, ROM placement, Monitor Plus `DIR`/`RUN`, int32, Q8.8, recursion, arrays, pointers, and terminal UI tests pass.
- This preview has not yet been validated on the physical AVO-8 hardware. Flash and test it on the actual processor before treating it as a hardware-verified release.