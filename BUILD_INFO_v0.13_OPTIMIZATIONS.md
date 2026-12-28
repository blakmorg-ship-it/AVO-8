# AVO Lang v0.13 — optimization milestone build info

## Optimized multi-program firmware

- HEX: `build/v013_optimized/firmware.hex`
- Programs: `MATHV013`, `HELLO`
- `MATHV013`: entry `0x3000`, size `0x0F57`, heap off
- `HELLO`: entry `0x3F57`, size `0x013A`, heap off
- Program map: `build/v013_optimized/math_hello_programs.map`
- Monitor commands: `build/v013_optimized/math_hello_load_commands.txt`
- Shared runtime payload is selected by referenced features.

Run in Monitor Plus:

```text
DIR
RUN MATHV013
RUN HELLO
```

The instruction-level emulator confirmed both programs execute sequentially and return to the monitor. The math demo output includes `atan(1)=0.78`, `atan2(1,-1)=2.35`, `tan(0.5)=0.54`, `log(2)=0.69`, `exp(1)=2.71`, `pow(1.5,2.5)=2.71`, and domain status `2` for `log(-1)`. `HELLO` then prints `HELLO FROM AVO LANG` and `LOOP FINISHED`.

## Constant-folding example firmware

- HEX: `build/v013_optimized/constant_folding_demo.hex`
- Program: `CFOLDDEMO`, entry `0x3000`, size `0x0114`
- Optional shared runtime: none
- Program map: `build/v013_optimized/constant_folding_programs.map`
- Monitor command file: `build/v013_optimized/constant_folding_load_commands.txt`
- Expected SRAM bytes at `0x9200–0x920D`: `00 AA 25 10 FC FF 00 00 00 80 FF FF FF FF`
- Verified in the instruction-level emulator.

## Additional optimized runtime profiles

| Profile | HEX | Entry / size | Heap | Selected shared runtime |
|---|---|---|---|---:|
| `HEAPDEMO` | `build/v013_optimized/profiles/heap_demo/firmware.hex` | `0x3000 / 0x0646` | `0x8026–0x8FFF` | 4,546 bytes |
| `STRINGS` | `build/v013_optimized/profiles/strings_demo/firmware.hex` | `0x3000 / 0x1659` | `0x8065–0x8FFF` | 4,546 bytes |

Both profiles were run in the emulator through Monitor Plus `DIR`/`RUN`; `HEAPDEMO` prints its expected payload and success status, and `STRINGS` prints the expected ROM/mutable string results and heap status `0`.

## Validation

- 30/30 executable test scripts pass when run separately or in bounded groups.
- `python -m py_compile comp.py math_runtime.py heap_runtime.py emu.py mycpu_assembler.py monitor_dir_run.py tests/*.py` passes.
- Optimized `MATHV013 + HELLO` sequence is separately replayed after final build.
- The standalone constant-folding demo writes the exact expected bytes.
- The mixed advanced-math + heap-enabled program set still has a documented possible ROM-fragmentation failure.
- No physical AVO-8 board test was performed.

## Dead-code / peephole image

- Optimized HEX: `build/v013_dce/optimized/firmware.hex`
- Programs: `DCEDEMO`, `HELLO`; both execute sequentially through Monitor Plus `DIR`/`RUN`.
- `DCEDEMO`: `0x3000`, size `0x0420`, no heap, no recursion stack; dead functions `unused_heap`, `unused_math`, and `unused_recursive` removed.
- Reference HEX: `build/v013_dce/reference/firmware.hex` (`DCEFULL`) retains references to those functions so their feature/runtime dependencies remain live.
- The optimized demo writes `43` (`0x002B`) to `0x9200`; reference demo writes the same value.
- See `DCE_PEEPHOLE_v0.13.md` for code/runtime size measurements and exact optimizer rules.