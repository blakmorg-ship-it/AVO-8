"""Numerical acceptance tests for Q8.8 atan(), atan2(), and tan()."""
from pathlib import Path
import math
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from comp import read_hex
from emu import CPU


def signed16(mem, address):
    value = mem[address] | (mem[address + 1] << 8)
    return value - 0x10000 if value & 0x8000 else value


def q8_raw(value):
    raw = round(value * 256)
    raw = max(-32768, min(32767, raw))
    return raw


def compile_and_run(lines, temp_dir):
    source = temp_dir / 'inverse_trig.prog'
    output = temp_dir / 'inverse_trig.hex'
    source.write_text('\n'.join(lines + ['exit()']), encoding='utf-8')
    proc = subprocess.run(
        [sys.executable, str(ROOT / 'comp.py'), '--progfile', str(source),
         '--output', str(output), '--asm-dir', str(temp_dir / 'asm')],
        capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    cpu = CPU(read_hex(output))
    assert cpu.run(0x3000, stop=0x1126, max_steps=200_000_000) == 'STOP'
    return cpu, proc.stdout


def main():
    atan_values = [-128, -10, -4, -2, -1, -0.5, -0.1, 0,
                   0.1, 0.5, 1, 2, 4, 10, 127.996]
    atan2_pairs = [
        (0, 1), (0, -1), (1, 0), (-1, 0),
        (1, 1), (1, -1), (-1, 1), (-1, -1),
        (2, 1), (2, -1), (-2, 1), (-2, -1),
        (1, 2), (1, -2), (-1, 2), (-1, -2),
        (127.996, -128), (-128, 127.996),
        (127.996, 127.996), (-128, -128),
    ]
    tan_values = [-1.0, -0.5, 0.0, 0.25, 0.5, 1.0]

    lines = ['PROGNAME = "INVTRIG"']
    for i, value in enumerate(atan_values):
        lines += [f'a{i}: q8_8 = {value}', f'r{i}: q8_8 = atan(a{i})',
                  f'write16(0x{0x9E00 + 2*i:04X}, r{i})']
    for i, (y, x) in enumerate(atan2_pairs):
        lines += [f'y{i}: q8_8 = {y}', f'x{i}: q8_8 = {x}',
                  f't{i}: q8_8 = atan2(y{i}, x{i})',
                  f'write16(0x{0x9E40 + 2*i:04X}, t{i})']
    for i, value in enumerate(tan_values):
        lines += [f'z{i}: q8_8 = {value}', f'u{i}: q8_8 = tan(z{i})',
                  f'write16(0x{0x9E80 + 2*i:04X}, u{i})']
    # The origin is a domain error for atan2 and is deliberately last so its
    # status can be inspected after the complete program has run.
    lines += ['oy: q8_8 = 0.0', 'ox: q8_8 = 0.0',
              'origin: q8_8 = atan2(oy, ox)',
              'write16(0x9E90, origin)']

    with tempfile.TemporaryDirectory() as td:
        cpu, build_log = compile_and_run(lines, Path(td))

    atan_errors = []
    for i, value in enumerate(atan_values):
        q = q8_raw(value) / 256.0
        expected = round(math.atan(q) * 256)
        got = signed16(cpu.m, 0x9E00 + 2*i)
        atan_errors.append(abs(got - expected))
    assert max(atan_errors) <= 2, f'atan max error {max(atan_errors)} LSB'

    atan2_errors = []
    for i, (y, x) in enumerate(atan2_pairs):
        qy = q8_raw(y) / 256.0
        qx = q8_raw(x) / 256.0
        expected = round(math.atan2(qy, qx) * 256)
        got = signed16(cpu.m, 0x9E40 + 2*i)
        atan2_errors.append(abs(got - expected))
    assert max(atan2_errors) <= 2, f'atan2 max error {max(atan2_errors)} LSB'

    tan_errors = []
    for i, value in enumerate(tan_values):
        q = q8_raw(value) / 256.0
        expected = round(math.tan(q) * 256)
        got = signed16(cpu.m, 0x9E80 + 2*i)
        tan_errors.append(abs(got - expected))
    assert max(tan_errors) <= 3, f'tan max error {max(tan_errors)} LSB'

    assert signed16(cpu.m, 0x9E90) == 0
    assert cpu.m[0x93EF] == 2, f'atan2(0,0) domain status expected 2, got {cpu.m[0x93EF]}'
    assert 'atan/atan2' in build_log

    print('PASS: atan() across signed Q8.8 range, including -128')
    print(f'PASS: atan2() quadrants, axes and extremes (max {max(atan2_errors)} LSB)')
    print(f'PASS: tan() finite test points (max {max(tan_errors)} LSB)')
    print('PASS: atan2(0,0) returns 0 and sets domain status 2')


if __name__ == '__main__':
    main()