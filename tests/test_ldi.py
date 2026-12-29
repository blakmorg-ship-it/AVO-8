"""Tests for the AVO-8 immediate-load instructions and AVO Lang codegen."""
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from mycpu_assembler import assemble, IMMEDIATE_OPS
from emu import CPU
from comp import read_hex


def test_assembler_and_label_layout():
    source = '''ORG 3000
START:
    LDI A, 2A
    LDI B 10
    ADD
    JZ DONE
    NOP
DONE:
    STA 9200
'''
    image, labels, *_ = assemble(source, 'rom', 0x0000)
    assert isinstance(image, dict)
    assert [image[0x3000 + i] for i in range(5)] == [0x81, 0x2A, 0x41, 0x10, 0xA9]
    assert labels['DONE'] == 0x3009, hex(labels['DONE'])
    assert [image[labels['DONE'] + i] for i in range(3)] == [0x60, 0x00, 0x92]
    assert IMMEDIATE_OPS == {'LDI A': 0x81, 'LDI B': 0x41}


def test_emulator_immediate_loads():
    cpu = CPU({0x3000: 0x81, 0x3001: 0x2A, 0x3002: 0x41, 0x3003: 0x10})
    cpu.z = True
    cpu.n = True
    assert cpu.run(0x3000, stop=0x3004, max_steps=10) == 'STOP'
    assert (cpu.a, cpu.b, cpu.pc) == (0x2A, 0x10, 0x3004)
    # Immediate loads, like the existing memory loads, do not alter flags.
    assert cpu.z is True and cpu.n is True


def test_compiler_emits_ldi_and_runs():
    source = '''PROGNAME = "LDILANG"
x: byte = 42
y: byte = 10
result: byte = 0
result = x + y
write8(0x9200, result)
exit()
'''
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        src = td / 'ldi_lang.prog'
        out = td / 'ldi_lang.hex'
        asm_dir = td / 'asm'
        src.write_text(source, encoding='utf-8')
        proc = subprocess.run(
            [sys.executable, str(ROOT / 'comp.py'), '--progfile', str(src),
             '--output', str(out), '--asm-dir', str(asm_dir)],
            capture_output=True, text=True)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        asm_text = (asm_dir / 'ldilang.asm').read_text(encoding='utf-8')
        assert 'LDI A, 2A' in asm_text, asm_text[:5000]
        assert 'LDI A, 0A' in asm_text, asm_text[:5000]
        cpu = CPU(read_hex(out))
        assert cpu.run(0x3000, stop=0x1126, max_steps=5_000_000) == 'STOP'
        assert cpu.m[0x9200] == 52, cpu.m[0x9200]


def main():
    test_assembler_and_label_layout()
    test_emulator_immediate_loads()
    test_compiler_emits_ldi_and_runs()
    print('PASS: LDI A/B assemble as two-byte instructions')
    print('PASS: labels and absolute branch targets account for LDI instruction length')
    print('PASS: emulator executes immediate loads without changing Z/N')
    print('PASS: AVO Lang emits LDI for compiler constants and program output is correct')


if __name__ == '__main__':
    main()