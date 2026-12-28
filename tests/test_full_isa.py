#!/usr/bin/env python3
"""Verify the complete documented AVO-8 opcode set in assembler and emulator."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from mycpu_assembler import ONE_BYTE, ADDRESS_OPS, assemble
from emu import CPU

# Canonical documented 74181 operation mnemonics. CLR uses A3 by default;
# CLR_LOGIC exposes the duplicate B3 encoding.
ALU = {
    "INC": 0xA0, "ADD1": 0xA1, "SUB_ALT": 0xA2, "CLR": 0xA3,
    "ALU_A4": 0xA4, "ALU_A5": 0xA5, "SUB": 0xA6, "ANDN": 0xA7,
    "ALU_A8": 0xA8, "ADD": 0xA9, "ALU_AA": 0xAA, "ALU_AB": 0xAB,
    "SHL": 0xAC, "ALU_AD": 0xAD, "ALU_AE": 0xAE, "DEC": 0xAF,
    "NOTA": 0xB0, "NAND": 0xB1, "ANB": 0xB2, "CLR_LOGIC": 0xB3,
    "NOR": 0xB4, "NOTB": 0xB5, "XOR": 0xB6, "ANDNB": 0xB7,
    "IMPL": 0xB8, "XNOR": 0xB9, "PASSB": 0xBA, "AND": 0xBB,
    "SET": 0xBC, "ORNB": 0xBD, "OR": 0xBE, "PASSA": 0xBF,
}


def expected(op, a, b):
    na, nb = (~a) & 0xFF, (~b) & 0xFF
    ab, anb = a & b, a & nb
    values = {
        0xA0: a + 1,
        0xA1: a + b + 1,
        0xA2: a + nb + 1,
        0xA3: 0,
        0xA4: a + anb + 1,
        0xA5: a + b + anb + 1,
        0xA6: a - b,
        0xA7: anb,
        0xA8: a + ab,
        0xA9: a + b,
        0xAA: a + nb + ab,
        0xAB: ab - 1,
        0xAC: a + a,
        0xAD: a + b + a,
        0xAE: a + nb + a,
        0xAF: a - 1,
        0xB0: na,
        0xB1: (~ab) & 0xFF,
        0xB2: na & b,
        0xB3: 0,
        0xB4: (~(a | b)) & 0xFF,
        0xB5: nb,
        0xB6: a ^ b,
        0xB7: anb,
        0xB8: na | b,
        0xB9: (~(a ^ b)) & 0xFF,
        0xBA: b,
        0xBB: ab,
        0xBC: 0xFF,
        0xBD: a | nb,
        0xBE: a | b,
        0xBF: a,
    }
    return values[op] & 0xFF


def test_assembler_encodings():
    assert len(ALU) == 32
    for mnemonic, opcode in ALU.items():
        image, *_ = assemble(f"ORG 3000\n{mnemonic}\n", "rom", 0x0000)
        assert image == {0x3000: opcode}, (mnemonic, image, opcode)

    # Documented convenience aliases for the duplicate logical CLR encoding.
    for mnemonic in ("CLR_LOGIC", "CLR_M1", "CLR_B3"):
        image, *_ = assemble(f"ORG 3000\n{mnemonic}\n", "rom", 0x0000)
        assert image == {0x3000: 0xB3}

    # Previously supported assembly mnemonics must retain their bytes.
    old = {"NOP": 0x00, "MOV A,B": 0x3A, "MOV B,A": 0x3F,
           "ADD": 0xA9, "SUB": 0xA6, "AND": 0xBB, "OR": 0xBE, "XOR": 0xB6}
    for mnemonic, opcode in old.items():
        image, *_ = assemble(f"ORG 3000\n{mnemonic}\n", "rom", 0x0000)
        assert image == {0x3000: opcode}, (mnemonic, image, opcode)

    # Address instructions remain three bytes and preserve little-endian order.
    for mnemonic, opcode in ADDRESS_OPS.items():
        image, *_ = assemble(f"ORG 3000\n{mnemonic} 1234\n", "rom", 0x0000)
        assert [image[0x3000 + i] for i in range(3)] == [opcode, 0x34, 0x12]


def test_emulator_all_alu_functions():
    # Exercise corner cases and mixed-bit patterns for every 74181 function.
    cases = [(0x00, 0x00), (0x00, 0xFF), (0xFF, 0x00), (0xFF, 0xFF),
             (0x7F, 0x01), (0x80, 0x01), (0x55, 0xAA), (0x96, 0x3C),
             (0x12, 0x34), (0x80, 0xFF)]
    for mnemonic, opcode in ALU.items():
        for a, b in cases:
            cpu = CPU({0x0000: opcode})
            cpu.a, cpu.b = a, b
            assert cpu.run(0x0000, stop=0x0001, max_steps=2) == "STOP"
            result = expected(opcode, a, b)
            assert cpu.a == result, (mnemonic, a, b, cpu.a, result)
            assert cpu.z == (result == 0), (mnemonic, "Z", result, cpu.z)
            assert cpu.n == bool(result & 0x80), (mnemonic, "N", result, cpu.n)


def test_assembled_smoke_program():
    source = (ROOT / "examples/alu_all_ops.asm").read_text(encoding="utf-8")
    image, *_ = assemble(source, "rom", 0x0000)
    cpu = CPU(image)
    assert cpu.run(0x3000, stop=0x1126, max_steps=10000) == "STOP"
    for index, (mnemonic, opcode) in enumerate(ALU.items()):
        got = cpu.m[0x9100 + index]
        want = expected(opcode, 0x5A, 0xA5)
        assert got == want, (mnemonic, got, want)


def main():
    # 9 base/control/data instructions plus the 32 one-byte ALU encodings.
    assert set(ADDRESS_OPS) == {"LDB", "STA", "LDA", "JMP", "JZ", "JN"}
    assert len(ALU) == 32
    assert len(set(ONE_BYTE.values()) | set(ADDRESS_OPS.values())) == 41
    test_assembler_encodings()
    test_emulator_all_alu_functions()
    test_assembled_smoke_program()
    print("PASS: assembler recognizes 41 distinct AVO-8 opcode bytes")
    print("PASS: assembler encodes every AVO-8 ALU opcode A0-BF")
    print("PASS: legacy opcodes and address-instruction layout are unchanged")
    print("PASS: emulator executes all 32 ALU functions and updates Z/N flags")
    print("PASS: assembled 32-operation smoke program writes expected results to 9100-911F")


if __name__ == "__main__":
    main()