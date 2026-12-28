# AVO Lang v0.13 — string runtime notes

## Representation

- A mutable `string` variable occupies a two-byte pointer descriptor in the program's normal RAM allocation.
- Its payload is a NUL-terminated ASCII byte sequence allocated from the current program's heap. There is no separate length/capacity field; `strlen` scans to NUL.
- Literal bytes are embedded in the program ROM. Direct literal `print` / `println` emits bytes directly; literal-only `strlen` and `strcmp` use the program-private read trampoline but do not allocate a heap.
- UTF-8/non-ASCII and embedded NUL literals are compile-time errors.

## Syntax and operations

```python
PROGNAME = "STRINGS"
name: string = "AVO"
message: string = "Hello"
length: uint16 = 0

print("ROM: ")
println(message)
length = strlen(message)
message = strcat(message, ", ")
message = strcat(message, name)
println(message)

name[0] = 'a'
println(name)
if strcmp(name, "aVO") == 0:
    println("equal by contents")

message = strcpy(message, "Reset")
free(name)
exit()
```

| Operation | Result / behavior |
|---|---|
| `s: string = "text"` | Allocates and initializes a mutable string |
| `s: string` | Starts with a null/empty descriptor |
| `print("literal")`, `println("literal")` | Direct ROM output; no heap object |
| `print(s)`, `println(s)` | Sends mutable string bytes over UART |
| `strlen(s)` / `strlen("literal")` | Returns `uint16` byte length (does not include NUL) |
| `strcmp(a, b)` | Returns signed `int16`: `-1`, `0`, `+1` |
| `s = other` | Copies the contents; descriptor aliasing is not performed |
| `strcpy(s, source)` | Replaces `s` with a copy |
| `strcat(s, source)` | Replaces `s` with old content followed by source |
| `s[index]` / `s[index] = 'x'` | Checked 16-bit character read/write |
| `free(s)` | Releases the payload and clears the descriptor |

`strcpy` / `strcat` may be used as statement calls or in an assignment where the first argument is the destination on the left-hand side, e.g. `s = strcat(s, tail)`. The destination must be a mutable string variable. The source may be another mutable string variable or a ROM literal.

## Ownership and memory safety

- Each mutable string owns one heap allocation; `s = other` copies rather than sharing a pointer.
- Replacement follows allocate-copy-free ordering. If the new allocation fails, the old string remains intact. Self-concatenation (`s = strcat(s, s)`) is safe.
- Allocate-copy-free temporarily requires room for the old and new payloads together. A replacement can fail even if freeing the old payload first would make the final string fit.
- Call `free(s)` when the value is no longer needed. There is no automatic scope-based destruction.
- A freed or uninitialized string has a null descriptor; printing it produces an empty string.
- An invalid nonzero descriptor is checked before replacement; heap status `0x93EC` becomes `2` (unless metadata corruption status `4` is already active).
- An invalid character index returns zero on read, ignores write, and sets the shared bounds status `0x93ED` to `1`. This status is shared with dynamic array bounds diagnostics.

## Deliberate limitations

- ASCII only; no UTF-8 and no embedded NUL.
- String arrays and string fields in structs are rejected.
- String parameters are read-only and accept only mutable string variables. ROM literals cannot be passed as function string arguments.
- Functions cannot return `string`; writable string parameters are not supported.
- Content comparison with `==` / `!=` is rejected; use `strcmp`.
- No automatic free, capacity field, reserve operation, or in-place append.

## RAM/ROM behavior

- ROM-only literal output and literal-only `strlen` / `strcmp` leave `heap=OFF`.
- Each mutable string descriptor consumes two ordinary SRAM bytes. Mutable payloads and explicit `alloc()` requests share the program's one contiguous heap arena.
- String replacement workspace, when needed, is allocated from the program's ordinary RAM map. It is not a fixed global reservation.
- Per-program code and literal data are kept in ROM; `RUN` continues to execute directly from ROM. The string runtime adds code to a program image, so ROM-window fit is checked by the existing linker.

Test coverage: `tests/test_strings.py`; integrated demonstration: `examples/strings_demo.prog` and `build/v013_strings/firmware.hex`.