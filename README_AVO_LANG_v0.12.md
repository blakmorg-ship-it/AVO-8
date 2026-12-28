# AVO Lang v0.12 development preview — dynamic per-program RAM and table-free math

AVO Lang is a small Python-like compiled language for the custom AVO-8 CPU. This preview adds formatted decimal output through `print()` and `println()` for `byte`, `int16`, `uint16`, `int32`, and `q8_8`, while retaining the v0.6 integer/array/runtime features. `print` does not add a line break; `println` appends CRLF.
The compiler emits native AVO-8 instructions and links the Monitor Plus
firmware, a shared math runtime, a generated program catalog, and up to four
program images into one Intel HEX firmware.

This preview builds on v0.8 and adds typed user-defined functions plus a deterministic `rand()`/`srand()` generator. It retains the v0.8 math runtime and formatted output. The release also includes the `DIR` and `RUN NAME` commands directly in Monitor Plus.
The v0.11 language features remain: bounded recursive calls, typed scalar-field structures, restricted global-data pointers, multi-byte bitwise operations and shifts, and text UI drawing helpers (`draw_box`, `clear_region`, `draw_hline`, `draw_vline`). The v0.12 preview adds per-program RAM allocation across the available SRAM map and replaces the full sine lookup table with a table-free algorithm.
The monitor's catalog is generated from the actual `PROGNAME`, ROM address,
and image size during each build. `RUN` patches the existing RAM execution
trampoline (`9A20–9A22`) with the selected ROM entry address and jumps to it.
Program code is never copied to RAM; variables and runtime workspace remain
in RAM.

## Build

Requirements: Python 3.10+; no third-party packages are needed.

From this directory:

```bash
python comp.py --progfile examples/math_demo.prog examples/math_functions.prog examples/hello.prog examples/device.prog
```

Generated files are under `build/`:

- `firmware.hex` — complete image to flash: Monitor Plus with `DIR`/`RUN`, math runtime, catalog, and all program images.
- `programs.map` — program names, ROM execution addresses, image sizes, and per-program RAM usage/ranges.
- `load_commands.txt` — the short Telnet command sequence (`DIR`, then `RUN NAME`).
- `asm/monitor_plus_dir_run.asm` and `.hex` — generated monitor source and monitor-only HEX.
- `asm/` — generated program and runtime assembly, Intel HEX, and listings.

The compiler assembles the monitor from `telnet_monitor_plus_rom_wpfcskg.asm`.
Use `--monitor-asm path/to/compatible_monitor.asm` to specify another source
that preserves the Monitor Plus labels and memory layout expected by this
compiler.

## Flash and use

Flash **`build/firmware.hex`** to the ROM/EEPROM. Do not flash only
`build/asm/monitor_plus_dir_run.hex`: that file contains the monitor, but not
the program images or math runtime.

Connect to Monitor Plus over Telnet and enter:

```text
DIR
RUN MATHDEMO
RUN MATHFUN
RUN HELLO
RUN DEVICE
```

`DIR` lists each linked program and its ROM address and size. `RUN NAME`
executes the program directly at that ROM address. Program names are matched
case-insensitively; names may contain 1–16 characters from `A-Z`, `0-9`, `_`,
and `-`. `H` includes the new commands in its help output.

`R` remains the memory-read command. The monitor distinguishes `RUN` from
`READ` by checking the next character after `R`; if it is not `U`, that
character is pushed back into the existing parser. Both `R 3000 01` and
`R3000 01` remain valid.

Programs execute one at a time directly from ROM. When a program calls `exit()` or reaches the end of its code, it returns to the Monitor Plus prompt. Every program receives its own compile-time RAM map; the next `RUN` may reuse the same physical addresses. Global variables, arrays, compiler temporaries, and non-recursive function slots are allocated from the free RAM ranges rather than a fixed 256-byte arena. The generated `programs.map` reports `ram_used`, `ram_free`, `ram_system_reserved`, `stack_reserved`, and `ram_blocks` for each program.

This is static per-program allocation, not a general-purpose runtime heap: AVO-8 has no indirect LDA/STA, so the compiler must assign absolute addresses when building the ROM image. Since only one program runs at a time, those addresses can safely be reused by the next program. On program entry, scalar globals are cleared; arrays are zero-initialized by their declaration code. Recursive programs reserve the ten depth-specialized frames at `8000–89FF`; non-recursive programs may use that region for ordinary data. Runtime scratch areas are excluded from allocation only when the program actually uses the corresponding runtime feature.

## User-defined functions (v0.9 preview)

Functions use explicit parameter and return types:

```python
def square(x: int32) -> int32:
    result: int32 = 0
    result = x * x
    return result

def combine(a: int32, b: int32) -> int32:
    return square(a) + b

answer: int32 = combine(12, 5)
println(answer)
```

Parameters, return values, and local variables are stored in compiler-managed
RAM slots. Acyclic call graphs retain the compact v0.10 ABI. If a program has a
recursive call graph, v0.11 emits depth-specialized frames in `8000–89FF`, with
a maximum of ten active function calls. This is a bounded software stack, not a
hardware stack pointer: the ISA still has no indirect addressing or CALL/RET.
v0.12 supersedes the earlier 256-byte arena: globals and arrays are assigned across the available per-program RAM ranges.
Functions must be declared at top level and all parameters and return types
must be annotated (`byte`, `int16`, `uint16`, `q8_8`, or `int32`).

## Pseudorandom numbers (v0.9 preview)

```python
srand(12345)
a: int32 = rand()
b: int32 = rand()
println(a, ",", b)
```

`rand()` uses a 32-bit LCG: `state = (1664525 * state + 1013904223) mod 2^32`.
It returns the low 31 bits as a non-negative `int32`. `srand(seed)` sets the
32-bit state; the default seed at program start is `1`. The sequence is
deterministic and repeats when reseeded with the same value. This is suitable
for games, test data, and simple randomized choices, not cryptography or
security-sensitive use. The persistent state occupies `9370–9373`.

## Language subset

```python
PROGNAME = "MATH"

x: q8_8 = 1.5
z: q8_8 = (x * 2.0) / 3.0
s = sin(1.5703125)
c = cos(0.0)
t = tan(0.78515625)
r = sqrt(4.0)
p = pow(2.0, -2)
angle = radians(90.0)
print("HELLO"); println(value)
write16(0x9200, z)
exit()
```

Implemented:

- `byte`: 8-bit values; addition/subtraction and bitwise `& | ^`.
- `int32`: signed 32-bit two's-complement values, `+`, `-`, `*`, `/`, `%`, unary `-`, `abs()`, and signed `==`, `!=`, `<`, `>=` comparisons. Arithmetic wraps modulo 2^32. Multiplication retains the low 32 bits. Division truncates toward zero; remainder has the sign of the dividend.
- Static arrays: `data: array[byte, 16]`, `samples: array[int16, 8]`, and arrays of `uint16`, `q8_8`, or `int32`. Array length is a compile-time constant (1..256).
- Array initializers: `data: array[byte, 4] = [10, 20, 30]`; all elements are zero-initialized before the listed initializer values are applied.
- Constant and dynamic indexing: `data[0]`, `data[index]`. Dynamic index must be a scalar `byte` variable. Since the CPU has no indirect addressing, the compiler lowers dynamic accesses to generated compare-and-branch dispatch code. A dynamic out-of-range read returns zero; a dynamic out-of-range write is ignored. Constant out-of-range indices are compile-time errors.
- `int16`: signed 16-bit two's-complement values, `+`, `-`, unary `-`, signed comparisons, `abs()`.
- `uint16`: 16-bit storage and wrapping `+`/`-`; relational comparisons are not unsigned in this release.
- `q8_8`: signed 16-bit fixed-point, range `-128.0` to `127.99609375`, resolution `1/256`.
- Q8.8 arithmetic `+`, `-`, `*`, `/` and math functions `sin`, `cos`, `tan`, `sqrt`, `abs`, `floor`, `ceil`, `round`, `pow(base, integer_constant)`, `radians`, `degrees`.
- `if`/`else`, `while`, and `for i in range(CONSTANT)`.
- User-defined top-level functions with typed parameters, typed return values, local variables, nested calls, `return`, and bounded recursion (up to ten active frames, subject to ROM code size).
- `rand()`/`srand(seed)`: deterministic 32-bit LCG pseudorandom generator; `rand()` returns a non-negative `int32`.
- `print(...)` and `println(...)` accept ASCII string literals and numeric expressions/variables. Supported numeric types: `byte`, `int16`, `uint16`, `int32`, and `q8_8`. `print` has no line ending; `println` appends CRLF. Q8.8 is formatted with two decimal digits (truncated, not rounded). `putc(byte)`, `read8`, `write8`, `read16`, `write16`, `read32`, `write32`, `print_raw16`, `print_raw32`, `PEEK`, `POKE`, and `exit()`.

## int32 arithmetic

`int32` is a signed 32-bit two's-complement integer stored as four little-endian bytes.
The range is -2,147,483,648..2,147,483,647. Addition, subtraction and unary
negation are software-emulated byte by byte; overflow wraps modulo 2^32.
Signed comparisons `==`, `!=`, `<`, and `>=` are supported. `abs()` is also
available. Signed multiplication (`*`), division (`/`), and remainder (`%`) are
implemented in v0.8 using shared ROM routines. Multiplication keeps the low 32
bits, so overflow wraps modulo 2^32. Division truncates toward zero and `%`
returns a remainder whose sign follows the dividend. `INT32_MIN / -1` wraps to
`INT32_MIN`. Division by zero returns zero and sets the runtime status byte
`93EF` to `1`; successful math calls clear it to `0`.

Example:

```python
PROGNAME = "INT32"
a: int32 = 100000
b: int32 = 234567
sum_value: int32 = a + b
difference: int32 = b - a
values: array[int32, 4] = [100000, -200000, 300000]
index: byte = 1
values[index] = values[index] + 12345
write32(0x9200, sum_value)
write32(0x9204, values[index])
exit()
```

`read32(address)` loads four bytes from absolute memory into an `int32`.
`write32(address, variable)` writes an `int32` variable to four consecutive
addresses. `print_raw32(variable)` sends its four little-endian bytes to TX;
it does not format a decimal string.

The compiler still uses absolute addressing and statically allocated variables.
Dynamic array indexing is expanded into branch dispatch, not pointer arithmetic.
The physical machine has 32 KiB ROM (`0000–7FFF`) and 8 KiB RAM (`8000–9FFF`). The current linker reserves `3000–4FFF` (8 KiB) for packed program images; this is a layout reservation, not the physical ROM capacity. Per-program variables are allocated across available SRAM ranges; the former `9400–94FF` 256-byte cap is removed.

## Per-program RAM allocation

The linker gives each ROM program its own static RAM map. All images can reuse the same physical addresses because Monitor Plus runs one program at a time. The compiler protects monitor/UART memory and conditionally protects math, numeric-print, PRNG, and recursion workspaces only when needed. The map is shown in `programs.map`.

A non-recursive program that does not use math, numeric formatting, or the PRNG can allocate **8074 bytes** of the physical 8-KiB SRAM. The `RAMFULL` example demonstrates this exact layout:

```text
ram_used=1F8A ram_free=0000 ram_system_reserved=0076 stack_reserved=0000
ram_blocks=8000-8FFF,902D-99FF,9A46-9FFC
```

It reserves only the 45-byte Monitor Plus variable block, the 70-byte monitor/program trampoline block, and the 3 UART/reserved addresses. Large arrays are zeroed by a compact self-modifying `STA/JMP` loop in `9A30–9A3A`; the compiler does not emit one store instruction sequence per array byte. The example can be checked on the physical CPU with `RUN RAMFULL`, followed by `R 8000 01`, `R 8FFF 01`, `R 902D 01`, `R 99FF 01`, `R 9A46 01`, and `R 9FFC 01`; expected bytes are `11`, `1F`, `2A`, `36`, `41`, and `4C`.

The addresses are assigned at compile time, not obtained from a runtime heap. This is intentional: the current ISA has no indirect memory instruction, so absolute addresses are needed in the ROM code. Program RAM ownership is nevertheless per-run and is reusable by the next program.

## Numeric format and accuracy

`q8_8` is **fixed-point**, not IEEE-754 `float` or `double`. Every value is a
signed 16-bit integer scaled by 256. For example, `1.5` is stored as raw
`0x0180` (little-endian bytes `80 01`). This format has a limited range and
precision.

`sin` and `cos` are table-free. The runtime reduces the angle modulo one turn (1608 raw Q8.8 units), folds it into the first half-wave, and evaluates Bhaskara's rational approximation:

`sin(x) ≈ 16*x*(pi-x) / (5*pi*pi - 4*x*(pi-x))`

Cosine is evaluated as sine with a quarter-turn offset. Inputs are radians and results are Q8.8. This is an approximation, not an exact lookup: the emulator accuracy sweep over signed and large test angles stayed within 2 Q8.8 least-significant units. `tan(x)` is `sin(x)/cos(x)` and can fail near a zero of cosine. The 1608-entry, 3216-byte sine table is no longer linked.

`sqrt` uses fixed-point Newton iterations. For negative inputs it returns zero
and sets math status `2`. Division by zero returns zero and sets math status
`1`. Status is stored at RAM address `93EF`; inspect it immediately after an
operation that may fail.

`pow` is limited to a compile-time integer exponent from `-8` to `+8` and is
expanded into runtime multiply/divide calls. `radians` and `degrees` are Q8.8
conversions and are subject to Q8.8 rounding.

## Memory map and reservations

- `0000–7FFF`: 32-KiB physical ROM address space.
- `0100–02D6`: int32 division/remainder finalization, zero-divisor handling, and subtract helper.
- `0300–0FFF`: generated Monitor Plus `DIR`/`RUN` handlers through `0DE0`; the int32 DIVMOD entry/sign wrapper occupies `0E00–0FD4`.
- `1000–22E3`: Monitor Plus code and workspace data. `22E4–23F9` is used by the int32 division quotient-shift loop.
- `2400–29AD`: Q8.8 divide and square-root routines.
- `2A00–2AFF`: hexadecimal high-nibble display table.
- `2B00–2BFF`: hexadecimal low-nibble display table.
- `2C00–2D4E`: int32 division/remainder compare helper.
- `2F00–2FFF`: generated `DIR` catalog, names, and run metadata.
- `3000–4FFF`: current packed program-code allocation window (8 KiB of the 32-KiB physical ROM); all linked program images must fit here and execute in place.
- `5000–6827`: Q8.8 multiply routine and constants.
- `6828–6AD2`: signed int32 decimal-to-ASCII output routine (`print`/`println`).
- `6B00–6F74`: signed int32 multiply runtime and its local counter.
- `7000–74E9`: table-free Q8.8 sine/cosine reduction and rational-approximation routine.
- `74EA–7CFF`: currently unassigned ROM space; the old sine table is removed.
- `7D00–7F7E plus counter at 7FF0`: int32 division/remainder remainder-shift, subtraction, and loop-counter code/data.
- `8000–8FFF`: per-program data RAM. Recursive programs reserve `8000–89FF` for ten 256-byte depth-specialized frames; non-recursive programs may use the full range for variables and arrays.
- `9000–902C`: Monitor Plus variables and `RUN` working state; reserved.
- `902D–92FF`: per-program RAM unless occupied by the program allocator.
- `9300–9354`: arithmetic runtime input/output and scratch; reserved only when the program uses math/runtime arithmetic or numeric formatting.
- `9355–9369`: int32 decimal-output workspace; reserved only when numeric `print()`/`println()` is used.
- `9370–9373`: PRNG state; reserved only when `rand()`/`srand()` is used.
- `93EE`: recursion overflow status; reserved only for recursive programs.
- `93EF`: math status; reserved when math/runtime arithmetic is used.
- `93F0–93F2`: shared return trampoline; reserved when runtime calls or user functions are used.
- `93F3–93F8`: numeric print formatter trampoline; reserved only when numeric `print()`/`println()` is used.
- `93F9–99FF`: per-program RAM, except for the reserved `9A00–9A45` block.
- `9A00–9A45`: reserved Monitor Plus/program trampoline block. The large-array zeroing helper uses `9A30–9A3A` while a program runs; the general RAM allocator never assigns this block.
- `9A46–9FFC`: per-program RAM.
- `9FFD`: RX; `9FFE`: reserved; `9FFF`: TX.

Peripheral registers must be assigned to free addresses and decoded by the
external hardware. Do not map devices onto the reserved monitor/runtime areas.

## Limits and omissions

- Up to four source files in one firmware build.
- Current linker program-code window: `3000–4FFF` (8 KiB). This is not the total ROM size; the physical ROM is 32 KiB (`0000–7FFF`).
- Program variables, arrays, and compiler temporaries are allocated across available RAM ranges per image; the old 256-byte `9400–94FF` limit is removed. Arrays are contiguous and may be declared up to 8192 elements, subject to available contiguous RAM. Large arrays are zeroed with a small self-modifying `STA/JMP` loop in the reserved `9A30–9A3A` workspace instead of unrolling one store per byte. Dynamic array indexing remains limited to arrays of at most 256 elements because the index type is `byte`; larger arrays support constant indexing. Pointer dereference remains limited to 256 explicitly addressable bytes per program because the ISA has no indirect memory instruction.
- No IEEE-754 `float`/`double`, `uint32`, unbounded/dynamic stack frames, hardware `CALL`/`RET`, `log`, `log10`, `exp`, `asin`, `acos`, `atan`, or `atan2`. Recursive code is specialized by depth and may exceed the 8-KiB program ROM window. `rand()` is a deterministic PRNG, not a source of physical entropy.
- `print()`/`println()` support decimal output for `byte`, `int16`, `uint16`, `int32`, and `q8_8`. `print_raw16()` sends the low and high raw bytes of a 16-bit value to TX.

The CPU has no carry flag, indirect addressing, hardware multiply/divide, or floating-point unit. Multi-byte operations and math are implemented in software using the existing ISA. The v0.12 table-free trig routine trades some execution time for approximately 1.91 KiB of net ROM savings compared with the removed 3.2-KiB sine table (the algorithm occupies about 1.23 KiB).

## Arrays in v0.5 and v0.6

Example:

```python
PROGNAME = "ARRAYS"
values: array[byte, 8] = [10, 20, 30]
i: byte = 1
values[i] = values[i] + 5
result: byte = values[i]

wide: array[int16, 4] = [1000, -2000, 3000]
j: byte = 2
wide[j] = wide[j] + 25
answer: int16 = wide[j]
exit()
```

Arrays are allocated from the per-program RAM map in declaration order. The compiler reserves each complete contiguous array before emitting code. Allocation is static at build time; there is no general-purpose heap or dynamic resizing. Bounded `uint16` pointers exist for allocated global data only; dereferences are compiled into address dispatch because the CPU has no indirect load/store. Because dynamic array and pointer access expand into branches, very large data sets can increase ROM code size; the physical machine has 32 KiB ROM and 8 KiB RAM; the current linker reserves an 8-KiB program window (`3000–4FFF`) while variables may use most of the available SRAM.

## Verification

The package's instruction-level emulator tests verify per-program RAM allocation (including a test that uses all 8074 ordinary SRAM bytes when no runtime workspace is needed), sequential RAM reuse, table-free trig accuracy, int32 constants, signed arithmetic, carry/borrow propagation across four bytes, signed multiplication, division and remainder including boundary/random cases, truncation-toward-zero and divide-by-zero behavior, comparisons, int32 arrays, `read32`/`write32`, Intel HEX checksums,
ROM region layout, the generated `DIR` listing, direct `RUN` of all four
bundled programs without copying code to RAM, case-insensitive program names,
compatibility of the old `R` command, return to the monitor prompt, and the
Q8.8 numerical test cases.

Run the complete test suite from the source directory:

```bash
for t in tests/test_*.py; do python "$t" || exit 1; done
```

The default `build/firmware.hex` image is rebuilt from the bundled ROM examples and includes the updated runtime. `build/v0.12_test/firmware.hex` is the recommended combined on-device test image with `MATHDEMO`, `MATHFUN`, `RAMFULL`, and `HELLO`. `build/v08_firmware/firmware.hex` remains a compatibility image with `PRINTTEST` and `I32DIVTST`.

## Checking int32 on the physical CPU

Build the standalone test firmware (it includes Monitor Plus and the shared
math runtime):

```bash
python comp.py --progfile examples/int32_test.prog --output build/int32test/firmware.hex --asm-dir build/int32test/asm
```

Flash `build/int32test/firmware.hex`, connect to Monitor Plus, then run:

```text
DIR
RUN INT32TEST
R 9200 34
```

The test stores 32-bit little-endian results at `9200`, `9204`, `9208`,
`920C`, `9210`, `9214`, `9219`, `9224`, `9228`, `922C`, and `9230`;
`9218` contains the comparison marker `1F`. The test also sends the raw
little-endian bytes of `sum_value` to TX. Expected first results include
`334567`, `134567`, `-123456`, `123456`, wraparound to `-2147483648`,
and borrow wraparound to `2147483647`.

## Four-program v0.8 test firmware

The package includes a ready-made four-program image containing `HELLO`,
`DEVICE`, `PRINTTEST`, and `I32DIVTST`. It includes the current int32 runtime
and keeps every program inside the `3000–4FFF` ROM window. Rebuild it with:

```bash
python comp.py --progfile examples/hello.prog examples/device.prog examples/print_test.prog examples/int32_div_test.prog --output build/v08_firmware/firmware.hex --asm-dir build/v08_firmware/asm
```

Flash `build/v08_firmware/firmware.hex`, then use `DIR`, `RUN PRINTTEST`, and
`RUN I32DIVTST` from Monitor Plus. `PRINTTEST` confirms the unchanged v0.7
formatted output; `I32DIVTST` checks signed division, remainder, overflow, and
division by zero.

## Checking int32 division and remainder on the physical CPU

Build the standalone test firmware (it includes Monitor Plus and the shared
math runtime):

```bash
python comp.py --progfile examples/int32_div_test.prog --output build/int32div/firmware.hex --asm-dir build/int32div/asm
```

Flash the HEX, connect to Monitor Plus, then run:

```text
DIR
RUN I32DIVTST
R 9200 2C
R 9280 1
```

The result words are little-endian: `9200`/`9204` contain `100 / 7` and its
remainder; `9208`/`920C` contain `-100 / 7` and its remainder; `9210`/`9214`
contain `100 / -7` and its remainder; `9218`/`921C` contain
`INT32_MIN / -1` and its remainder; `9220`/`9224` contain the divide-by-zero
quotient and remainder. `9280` is the status byte (expected `01` after the
zero-divisor test). The program also prints the decimal results.

## Checking MATHDEMO and MATHFUN on the physical CPU

After flashing `build/firmware.hex`, connect to the monitor and run:

```text
RUN MATHDEMO
R 9200 26
RUN MATHFUN
R 9220 24
```

The `R` command prints raw bytes in hexadecimal. 16-bit values are little-
endian Q8.8 or signed integers as appropriate. For example, `00 01` means
Q8.8 `1.0`, `80 01` means Q8.8 `1.5`, and `00 FF` means signed `-1.0`.

MATHDEMO writes its checks to `9200–9225`: branch markers at `9200` and
`920D`; sine/cosine and signed-angle results at `9201–9206` and `9220–9225`;
integer add/subtract at `9209–920C`; Q8.8 add/subtract, rounding, absolute
value, and multiply results at `9207–921F`.

MATHFUN writes division results at `9220–9225`, tangent at `9226–9227` and
`9238–9239`, square roots at `9228–922F` and `9240–9243`, powers at
`9230–9233`, and angle conversions at `9234–9237`. Error status bytes are
`923C` (division by zero, expected `01`), `923A` (tangent singularity,
expected `01`), and `923B` (negative square root, expected `02`).

The math examples do not print decimal numbers themselves: they store raw
results at the addresses above. Use the monitor's `R` command to inspect them.

These are emulator tests, not a physical hardware test. The new firmware still
needs to be flashed and exercised on the actual AVO-8 hardware.

## Historical v0.9 function ABI

The original v0.9 implementation used a static ABI and rejected recursive call graphs. v0.11 retains that compact ABI for acyclic programs and adds a separate bounded, depth-specialized frame scheme for recursive programs; see the v0.11 section below.


## v0.7 preview: formatted output

```python
PROGNAME = "PRINTTEST"
count: byte = 255
temperature: int16 = -12345
total: int32 = -2147483648
voltage: q8_8 = 12.5

print("count=", count, " temperature=", temperature)
println("total=", total)
println("voltage=", voltage)
```

`print` and `println` share a ROM-resident signed-int32 decimal formatter. Q8.8 output is shown with two decimal places by truncating the fractional part. The formatter uses the RAM workspace `9355–9369` and the self-modifying trampoline `93F3–93F8`; both are reserved only for programs that use numeric formatting. It must not be re-entered recursively.

**v0.8 base status:** signed `int32` multiplication (`*`), division (`/`), and remainder (`%`) are implemented and covered by emulator tests. Division truncates toward zero; `%` follows the dividend's sign. Divide-by-zero returns zero and sets `93EF=1`; `INT32_MIN / -1` wraps to `INT32_MIN`. Q8.8 multiply/divide remain available. The formatted output behavior is unchanged from v0.7.


**v0.9 preview status:** typed user functions, nested non-recursive calls,
`rand()` and `srand(seed)` are implemented. The PRNG uses a 32-bit LCG and
returns a non-negative `int32`; its state is at `9370–9373`. Function and
PRNG tests pass in the instruction-level emulator. The new function ABI and
PRNG firmware still require validation on physical AVO-8 hardware.

## v0.10 preview — ANSI terminal controls

The v0.10 preview adds ANSI/VT100 terminal helpers. They send control bytes
through the existing UART TX register (`0x9FFF`); no CPU hardware changes are
required. A Telnet client with ANSI/VT100 support is required for cursor and
screen-control effects.

```python
screen_enter()             # alternate screen, clear, home, hide cursor
print_at(1, 1, "AVO-8")    # constant column/row and ASCII string
cursor(10, 5)              # cursor(column, row), coordinates 1..255
clear_line()               # erase current line
cls()                      # clear full screen and home cursor
home()                     # move cursor to top-left
hide_cursor()
show_cursor()
key: byte = 0
key = getkey()              # wait for one raw nonzero input byte; no Enter
screen_exit()              # restore cursor and previous terminal screen
```

`exit()` automatically restores the cursor and alternate screen if the
program uses `screen_enter()`. Reaching the end of the program does the same.
`print_at()` currently accepts a literal ASCII string and compile-time integer
coordinates. `cursor()` also currently requires compile-time integer
coordinates. `getkey()` is a blocking raw-byte read; whether keys arrive before
Enter depends on the Telnet client's input mode.

Monitor Plus adds the `CLS` command and emits CRLF before starting a program
with `RUN`, so the first application output begins on a fresh line. The
existing short `C` copy command remains supported.

Historical v0.10 note: at that release point, command-line editing and
recursion were not implemented. v0.11 now adds bounded recursive frames, but
the Monitor Plus Backspace/Delete line editor remains unfinished.


## v0.10.1 preview fixes

- `CLS` now echoes all three command characters before sending ANSI clear-screen and cursor-home sequences.
- The `TERMINAL` demo now stays in the alternate screen, reacts to `1` and `2`, and exits only on ESC.
- Full command-line editing with Backspace/Delete is not yet implemented. Monitor commands are still parsed as the serial bytes arrive; use Enter only after completing a command.


## v0.11 development preview — bounded recursive calls

Recursive call graphs now use depth-specialized software frames. Since AVO-8 has no indirect addressing and no hardware CALL/RET, the compiler emits one code specialization per reachable call depth. This gives independent parameter, return-value, local-variable, temporary, and saved-return slots without pretending that the CPU has indirect memory access.

- Maximum call depth: 10 active function frames (depth 0..9).
- Frame size: 256 bytes.
- Stack RAM: `8000–89FF`, one 256-byte frame per depth.
- Stack overflow status: `93EE` (`0` = no overflow, `1` = a call exceeded the configured depth). An overflowing call returns zero.
- The stack is only reserved for programs with a recursive call graph; acyclic programs retain the compact v0.10 ABI.
- Recursive code is duplicated by depth and therefore consumes more ROM. The linker still enforces the existing `3000–4FFF` program window; sufficiently large recursive functions can fail to fit.

The bundled `examples/fibonacci_recursive.prog` demonstrates `fib(10) == 55`. `tests/test_recursion.py` checks successful recursion, stack overflow reporting, direct ROM execution, and Monitor Plus `RUN`. Emulator validation is not a substitute for testing the generated firmware on the physical AVO-8.

## v0.11 language extensions now implemented

### Structures

Top-level structure declarations use typed scalar fields:

```python
class Point:
    x: byte
    y: int16

p: Point
p.x = 10
p.y = -250
```

Fields are laid out contiguously in the program's global variable arena. Local structure instances inside functions are also supported. Whole-structure initializers, nested structures, arrays of structures, methods, and structure-valued function parameters/returns are not supported in this preview.

### Bounded pointers

Pointers are stored as `uint16` addresses:

```python
value: byte = 42
ptr: uint16 = 0
ptr = address_of(value)
println(read_ptr(ptr))
write_ptr(ptr, 99)
```

`address_of()` accepts a global scalar, a global structure field, or a statically indexed element of a global array. `read_ptr()` and `write_ptr()` access one byte. Pointer arithmetic on `uint16` values is supported. Since the ISA has no indirect LDA/STA, dereferences are compiled into address-dispatch code. For safety, pointers are restricted to allocated global program data; pointers to function locals/stack frames, monitor state, runtime workspace, MMIO, and arbitrary RAM are rejected or return zero/no-op when the address is not in the allowed table. The current compiler limits pointer dispatch to 256 addressable bytes per program. Programs with many pointer targets or dereferences can consume substantial ROM.

### Bit operations

The compiler supports `&`, `|`, `^`, unary `~`, `<<`, and `>>` for byte and wider integer values. Right shift is arithmetic for signed `int16`/`int32` and logical for `byte`/`uint16`. Shift counts may be constants from 0 to 255 or `byte` variables. Multi-byte operations are synthesized from the existing 8-bit ALU; they do not require new CPU instructions.

### Text UI helpers

In addition to the v0.10 ANSI controls, v0.11 adds compile-time geometry helpers:

- `draw_box(column, row, width, height)`
- `clear_region(column, row, width, height)`
- `draw_hline(column, row, length [, character])`
- `draw_vline(column, row, length [, character])`

Coordinates and dimensions must be integer constants. These helpers emit ANSI cursor positioning and ASCII drawing characters. Interactive menus can be written with `getkey()` and a `while` loop.

## v0.11 remaining work

The full Telnet monitor line editor (complete-line buffering with Backspace/Delete) is still not implemented. The current monitor continues to parse commands as characters arrive, so editing a partially entered command can still fail. This remains a separate monitor input-path change; the existing `CLS`, `DIR`, `RUN`, and memory commands are retained. The bounded recursive ABI, structs, pointer dispatch, bit operations, and UI helpers are emulator-tested but still need physical AVO-8 validation.