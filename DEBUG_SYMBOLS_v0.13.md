# AVO Lang v0.13 — debug symbol sidecars

## Purpose

Every compiler build writes two host-side files beside the requested firmware image:

- `debug_symbols.json` — versioned machine-readable symbol records.
- `debug_symbols.map` — a compact text listing for people and scripts.

These files are the first debugger-support milestone. They are **not embedded in Intel HEX**, do not reserve ROM or SRAM, and do not change instruction generation, function-call layout, or the AVO-8 ABI.

## Symbol records

Each program entry contains its program name, ROM address, entry address, image size, source filename, and a `symbols` array. A symbol record contains:

| Field | Meaning |
|---|---|
| `scope` | `global`, a function name, or a recursive frame such as `fib@depth3` |
| `kind` | `global`, `field`, `array`, `parameter`, `local`, or `return` |
| `name` | Source name; return storage uses `$return` |
| `type` | AVO Lang type (`byte`, `int16`, `uint16`, `q8_8`, `int32`, or `string`) |
| `address` | Absolute 16-bit SRAM address, as a JSON integer |
| `element_size` | Bytes per element / value slot |
| `count` | Element count; scalar and field slots use 1 |
| `size_bytes` | Total size occupied by the symbol |

Global arrays are represented by their base address and element count. A `string` variable is represented by its two-byte pointer descriptor; the heap payload is not expanded into a separate source symbol.

## Scope and lifetime

Global symbols are assigned for the whole run of their program. Because programs execute sequentially and reuse the per-program SRAM window, addresses must always be interpreted together with the program name.

For non-recursive functions, parameters, locals, and return storage use the compiler's existing static function slots. Their contents are meaningful only while the corresponding function is active. For recursive code, each depth-specialized frame is recorded separately, for example `fib@depth0`, `fib@depth1`, and so on. The map describes where a frame is located; it does not determine which frame is currently active.

Functions removed by DCE are not emitted as linked symbol scopes. Their source bodies are still semantically validated by the compiler as before.

## Current limitations

- The files describe names, types, addresses, and extents; they do not contain live variable values.
- Monitor Plus still has no built-in `V`, `A`, or `S` command. The new host-side `avo_debugger.py` tool provides `V` and `A` by issuing existing `R` memory-read commands over the Telnet connection.
- The first host viewer handles global scalars, structure fields and fixed-size arrays. It displays string descriptors as pointers, but does not yet read string payloads.
- Function parameters, locals, return slots and recursive frames are recorded but are not yet selected by live call-frame state.
- Source line mappings, call-stack inspection, and live heap block/fragmentation statistics are not included.
- Recursive-frame entries describe all generated depth slots, not the current runtime call depth.

See `HOST_DEBUGGER_v0.13.md` for setup, commands, supported value types and limitations.