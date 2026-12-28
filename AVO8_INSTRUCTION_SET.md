# AVO-8 complete instruction set

This document describes the existing AVO-8 hardware instruction encoding. The expanded assembler support does **not** require a schematic, wiring, decoder, or microcode change: every new mnemonic is a one-byte selection within the already defined 74181 ALU opcode range `A0`–`BF`.

## Instruction counts

- 9 existing non-ALU instructions.
- 16 arithmetic-mode ALU encodings (`M=0`).
- 16 logical-mode ALU encodings (`M=1`).
- 41 distinct opcode byte encodings in total.

All ALU operations are one byte. They take operands from registers `A` and `B`, place the 8-bit result in `A`, and update the existing `Z` and `N` flags from that result. `B` is not modified. Address instructions remain three bytes; their 16-bit address is encoded low byte first.

## Base instructions

| Opcode | Mnemonic | Operation | Bytes |
|---:|---|---|---:|
| `00` | `NOP` | No operation | 1 |
| `3A` | `MOV A,B` | `A ← B` | 1 |
| `3F` | `MOV B,A` | `B ← A` | 1 |
| `40` | `LDB address` | `B ← MEM[address]` | 3 |
| `60` | `STA address` | `MEM[address] ← A` | 3 |
| `80` | `LDA address` | `A ← MEM[address]` | 3 |
| `C0` | `JMP address` | Unconditional jump | 3 |
| `E1` | `JZ address` | Jump if `Z=1` | 3 |
| `E4` | `JN address` | Jump if `N=1` | 3 |

## Arithmetic ALU instructions (`M=0`)

| Opcode | Mnemonic | Function |
|---:|---|---|
| `A0` | `INC` | `A + 1` |
| `A1` | `ADD1` | `A + B + 1` |
| `A2` | `SUB_ALT` | `A + NOT B + 1` |
| `A3` | `CLR` | `0` |
| `A4` | `ALU_A4` | `A + (A AND NOT B) + 1` |
| `A5` | `ALU_A5` | `(A + B) + (A AND NOT B) + 1` |
| `A6` | `SUB` | `A − B` |
| `A7` | `ANDN` | `A AND NOT B` |
| `A8` | `ALU_A8` | `A + (A AND B)` |
| `A9` | `ADD` | `A + B` |
| `AA` | `ALU_AA` | `(A + NOT B) + (A AND B)` |
| `AB` | `ALU_AB` | `(A AND B) − 1` |
| `AC` | `SHL` | `A + A` |
| `AD` | `ALU_AD` | `(A + B) + A` |
| `AE` | `ALU_AE` | `(A + NOT B) + A` |
| `AF` | `DEC` | `A − 1` |

## Logical ALU instructions (`M=1`)

| Opcode | Mnemonic | Function |
|---:|---|---|
| `B0` | `NOTA` | `NOT A` |
| `B1` | `NAND` | `NOT (A AND B)` |
| `B2` | `ANB` | `NOT A AND B` |
| `B3` | `CLR_LOGIC` | `0` |
| `B4` | `NOR` | `NOT (A OR B)` |
| `B5` | `NOTB` | `NOT B` |
| `B6` | `XOR` | `A XOR B` |
| `B7` | `ANDNB` | `A AND NOT B` |
| `B8` | `IMPL` | `NOT A OR B` |
| `B9` | `XNOR` | `A XNOR B` |
| `BA` | `PASSB` | `B` |
| `BB` | `AND` | `A AND B` |
| `BC` | `SET` | `FF` |
| `BD` | `ORNB` | `A OR NOT B` |
| `BE` | `OR` | `A OR B` |
| `BF` | `PASSA` | `A` |

`CLR` appears in both source tables because both ALU modes can produce zero. In the assembler, bare `CLR` selects the arithmetic-mode byte `A3`. Use `CLR_LOGIC`, `CLR_M1`, or `CLR_B3` to select the logical-mode encoding `B3`. Both produce the same result; the aliases exist only to make the opcode choice explicit.

The original assembly mnemonics keep their original byte values: `ADD=A9`, `SUB=A6`, `AND=BB`, `OR=BE`, and `XOR=B6`.

## Assembler smoke test

`examples/alu_all_ops.asm` executes each of the 32 ALU encodings with `A=5A` and `B=A5`, writing results in opcode order to `9100`–`911F`. With the standard Monitor Plus image, run it from `3000` using `G 3000`. It returns to the monitor input loop at `1126` when finished. Read the result block with:

```text
R 9100 32
```

The byte count in the Monitor Plus `R` command is decimal; `32` means 32 bytes. With the fixed smoke-test operands, the expected block is:

```text
5B 00 B5 00 B5 5A B5 5A 5A FF B4 FF B4 59 0E 59
A5 FF A5 00 00 5A FF 5A A5 00 A5 00 FF 5A FF 5A
```

**ROM safety:** the sample source is assembled at `3000` and writes only its own code/data there. The produced HEX is not a full Monitor Plus firmware image. Flashing it over an existing working image will overwrite whatever currently occupies `3000`–`3144`; back up the ROM and verify that region is available before using it on hardware. The test itself is fully covered in the instruction-level emulator.

## Implementation boundary

The assembler and instruction-level emulator now recognize the full `A0`–`BF` range. The language compiler continues to emit the subset needed by its current code generator; direct assembly can use all of the documented ALU functions. No new hardware opcode, extra memory cycle, register, flag, or circuit block is introduced by this assembler update.