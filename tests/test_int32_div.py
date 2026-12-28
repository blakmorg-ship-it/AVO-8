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


def trunc_div(a, b):
    magnitude = abs(a) // abs(b)
    return -magnitude if (a < 0) != (b < 0) else magnitude


def wrap32(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value & 0x80000000 else value


def main():
    rng = random.Random(0xD1A1)
    cases = [
        (100, 7),
        (-100, 7),
        (100, -7),
        (-100, -7),
        (-7, 3),
        (7, -3),
        (-2147483648, 3),
        (2147483647, -1),
        (-2147483648, -1),
        (rng.randint(-2147483648, 2147483647), rng.choice([-1234567, 9876543])),
        (-2147483648, -2147483648),
        (2147483647, -2147483648),
        (-1, -2147483648),
        (123456789, 0),
    ]

    lines = [
        'PROGNAME = "I32DIVTEST"',
        'a: int32 = 0', 'b: int32 = 0',
        'quotient: int32 = 0', 'remainder: int32 = 0',
        'status: byte = 0',
    ]
    for index, (a, b) in enumerate(cases):
        lines.extend([f'a = {a}', f'b = {b}', 'quotient = a / b'])
        if index == 0:
            lines.append('write8(0x9281, read8(0x93EF))')
        if b == 0:
            lines.append('status = read8(0x93EF)')
        lines.extend([
            'remainder = a % b',
            f'write32(0x{0x9200 + 8 * index:04X}, quotient)',
            f'write32(0x{0x9204 + 8 * index:04X}, remainder)',
        ])
    lines.extend(['write8(0x9280, status)', 'println("I32 DIVMOD OK")', 'exit()'])

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        source = td / 'int32_div.prog'
        output = td / 'int32_div.hex'
        asm = td / 'asm'
        source.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        proc = subprocess.run([
            sys.executable, str(ROOT / 'comp.py'), '--progfile', str(source),
            '--output', str(output), '--asm-dir', str(asm),
        ], capture_output=True, text=True)
        if proc.returncode:
            raise AssertionError(f'compiler failed:\n{proc.stdout}\n{proc.stderr}')
        firmware = read_hex(output)

        cpu = CPU(firmware)
        assert cpu.run(0x3000, stop=0x1126, max_steps=100_000_000) == 'STOP'
        for index, (a, b) in enumerate(cases):
            qaddr = 0x9200 + 8 * index
            raddr = qaddr + 4
            if b == 0:
                expected_q = expected_r = 0
            else:
                expected_q = wrap32(trunc_div(a, b))
                expected_r = a - trunc_div(a, b) * b
            assert s32(cpu.m, qaddr) == expected_q, ('quotient', index, a, b, expected_q, s32(cpu.m, qaddr))
            assert s32(cpu.m, raddr) == expected_r, ('remainder', index, a, b, expected_r, s32(cpu.m, raddr))
        assert cpu.m[0x9280] == 1, ('divide-by-zero status', cpu.m[0x9280])
        assert cpu.m[0x9281] == 0, ('successful division status', cpu.m[0x9281])
        assert b'I32 DIVMOD OK' in bytes(cpu.output)

        monitor = CPU(firmware, b'DIR\rRUN I32DIVTEST\r')
        assert monitor.run(0x1000, max_steps=150_000_000, stop_on_idle=True) == 'IDLE'
        for index, (a, b) in enumerate(cases):
            qaddr = 0x9200 + 8 * index
            raddr = qaddr + 4
            if b == 0:
                expected_q = expected_r = 0
            else:
                expected_q = wrap32(trunc_div(a, b))
                expected_r = a - trunc_div(a, b) * b
            assert s32(monitor.m, qaddr) == expected_q
            assert s32(monitor.m, raddr) == expected_r
        assert monitor.m[0x9280] == 1
        assert monitor.m[0x9281] == 0
        assert 'I32DIVTEST' in bytes(monitor.output).decode('ascii', 'replace')

        # Verify that several math-runtime calls can coexist inside compound
        # expressions without corrupting one another's shared work area.
        expr_source = td / 'int32_div_expr.prog'
        expr_hex = td / 'int32_div_expr.hex'
        expr_asm = td / 'expr_asm'
        expr_source.write_text('''PROGNAME = "I32DIVEXPR"

a: int32 = 100
b: int32 = 7
x: int32 = 0
y: int32 = 0
z: int32 = 0
w: int32 = 0
x = (a / b) + (a % b)
y = (a % b) * (a / b)
z = (a / b) * 3 - (a % b)
w = (-a / b) + (-a % b)
write32(0x9290, x)
write32(0x9294, y)
write32(0x9298, z)
write32(0x929C, w)
exit()
''', encoding='utf-8')
        expr_proc = subprocess.run([
            sys.executable, str(ROOT / 'comp.py'), '--progfile', str(expr_source),
            '--output', str(expr_hex), '--asm-dir', str(expr_asm),
        ], capture_output=True, text=True)
        if expr_proc.returncode:
            raise AssertionError(f'compound-expression compiler failed: {expr_proc.stdout!r} {expr_proc.stderr!r}')
        expr_firmware = read_hex(expr_hex)
        expr_cpu = CPU(expr_firmware)
        assert expr_cpu.run(0x3000, stop=0x1126, max_steps=100_000_000) == 'STOP'
        assert s32(expr_cpu.m, 0x9290) == 16
        assert s32(expr_cpu.m, 0x9294) == 28
        assert s32(expr_cpu.m, 0x9298) == 40
        assert s32(expr_cpu.m, 0x929C) == -16

    print(f'PASS: int32 / and %, {len(cases)} signed boundary/random cases')
    print('PASS: truncation toward zero, remainder sign follows dividend')
    print('PASS: INT32_MIN / -1 wraps to INT32_MIN; divide-by-zero sets 93EF=1 and returns zero; successful division clears 93EF')
    print('PASS: compound expressions with multiple /, %, and * operations')
    print('PASS: direct ROM execution and Monitor Plus DIR/RUN')


if __name__ == '__main__':
    main()