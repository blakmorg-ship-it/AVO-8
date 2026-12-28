from pathlib import Path
import random
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from comp import read_hex
from emu import CPU


def s32(mem, addr):
    value = int.from_bytes(bytes(mem[addr:addr + 4]), 'little')
    return value - 0x100000000 if value & 0x80000000 else value


def wrap32(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value & 0x80000000 else value


def main():
    rng = random.Random(0xA708)
    cases = [
        (123456, 789, 0),
        (-123456, 789, 0),
        (-123456, -789, 0),
        (0, -2147483648, 0),
        (2147483647, 2, 0),
        (-2147483648, -1, 0),
        (0x40000000, 4, 0),
        (-1, -1, 0),
        (0x12345678, 0x10203040, 0),
        (7654321, -98765, 99),
    ]
    for _ in range(6):
        a = rng.randint(-2147483648, 2147483647)
        b = rng.randint(-2147483648, 2147483647)
        cases.append((a, b, rng.randint(-1000, 1000)))

    lines = ['PROGNAME = "I32MULTEST"', 'a: int32 = 0', 'b: int32 = 0', 'result: int32 = 0']
    for index, (a, b, addend) in enumerate(cases):
        lines.extend([
            f'a = {a}',
            f'b = {b}',
            f'result = a * b' + (f' + {addend}' if addend else ''),
            f'write32(0x{0x9200 + 4 * index:04X}, result)',
        ])
    lines.extend(['print("I32MULTEST OK")', 'exit()'])

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        source = td / 'int32_mul.prog'
        output = td / 'int32_mul.hex'
        asm = td / 'asm'
        source.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        subprocess.run([
            sys.executable, str(ROOT / 'comp.py'), '--progfile', str(source),
            '--output', str(output), '--asm-dir', str(asm),
        ], check=True, capture_output=True, text=True)
        firmware = read_hex(output)

        cpu = CPU(firmware)
        assert cpu.run(0x3000, stop=0x1126, max_steps=100_000_000) == 'STOP'
        for index, (a, b, addend) in enumerate(cases):
            expected = wrap32(a * b + addend)
            actual = s32(cpu.m, 0x9200 + 4 * index)
            assert actual == expected, (index, a, b, addend, expected, actual)
        assert b'I32MULTEST OK' in bytes(cpu.output)

        monitor = CPU(firmware, b'DIR\rRUN I32MULTEST\r')
        assert monitor.run(0x1000, max_steps=150_000_000, stop_on_idle=True) == 'IDLE'
        for index, (a, b, addend) in enumerate(cases):
            expected = wrap32(a * b + addend)
            actual = s32(monitor.m, 0x9200 + 4 * index)
            assert actual == expected, ('monitor', index, expected, actual)
        assert 'I32MULTEST' in bytes(monitor.output).decode('ascii', 'replace')

    print(f'PASS: int32 signed multiplication, {len(cases)} deterministic boundary/random cases')
    print('PASS: modulo-2^32 overflow, negative operands, nested multiply-plus-add')
    print('PASS: direct ROM execution and Monitor Plus DIR/RUN')


if __name__ == '__main__':
    main()