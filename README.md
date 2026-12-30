# AVO-8 / AVO Lang

This repository contains the AVO Lang v0.13 development preview and AVO MacroAssembler 0.4 for the custom AVO-8 8-bit CPU.

## Start here

- [AVO Lang v0.13 guide](README_AVO_LANG_v0.13.md)
- [MacroAssembler 0.4](README_MACROASSEMBLER_0.4.md)
- [Build guide](BUILD_GUIDE.md)
- [AVO-8 instruction set](AVO8_INSTRUCTION_SET.md)
- [Memory map](MEMORY_MAP_v0.13.md)
- [Development status](DEVELOPMENT_STATUS_v0.13.md)
- [Validation report](VALIDATION_REPORT_v0.13.md)
- [AVO-8 optional task watchdog design](AVO8_WATCHDOG_DESIGN.md)
- [AVO-8 system timer design proposal](AVO8_SYSTEM_TIMER_DESIGN.md)

## Build

Requires Python 3.10+. The project uses the bundled assembler and instruction-level emulator. From the repository root, build a firmware image with:

```bash
python comp.py --progfile examples/math_v013_demo.prog examples/hello.prog --output build/firmware.hex --asm-dir build/asm
```

Run the test suite with:

```bash
python -m pytest -q
```

Prebuilt MacroAssembler 0.4 firmware profiles, maps, and Monitor Plus load commands are kept under `build/macroassembler_04/`. Other generated intermediates are intentionally excluded from version control.

## Hardware status

The current software targets the existing AVO-8 instruction set. It does not add assembler-level indexed array access or assume future `LDI` / indirect-addressing hardware. Physical hardware validation must be performed on the actual AVO-8 board; the included validation report distinguishes emulator tests from hardware tests. The optional task watchdog uses the reserved MMIO address `0x9FFE` and remains disabled until its external circuit is installed; see [AVO8_WATCHDOG_DESIGN.md](AVO8_WATCHDOG_DESIGN.md).


## Recent ISA update: immediate loads

The AVO-8 ISA includes `LDI A, byte` (`81`) and `LDI B, byte` (`41`). Each instruction is two bytes total (opcode followed by the immediate byte), unlike the three-byte absolute-memory `LDA` and `LDB`. The assembler, instruction-level emulator, and AVO Lang constant-load code generation support these instructions. See [AVO8_INSTRUCTION_SET.md](AVO8_INSTRUCTION_SET.md) for the encoding table and examples.