"""Execution tests for the extended Q8.8 math library and its ROM linker."""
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


def raw_q8(value):
    raw = round(value * 256)
    return max(-32768, min(32767, raw))


def compile_and_run(lines, temp_dir, stem, max_steps=250_000_000):
    source = temp_dir / f'{stem}.prog'
    output = temp_dir / f'{stem}.hex'
    source.write_text('\n'.join(lines + ['exit()']), encoding='utf-8')
    proc = subprocess.run(
        [sys.executable, str(ROOT / 'comp.py'), '--progfile', str(source),
         '--output', str(output), '--asm-dir', str(temp_dir / f'{stem}_asm')],
        capture_output=True, text=True, timeout=90)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    cpu = CPU(read_hex(output))
    assert cpu.run(0x3000, stop=0x1126, max_steps=max_steps) == 'STOP'
    return cpu, proc.stdout


def run_link_smoke(td):
    lines = [
        'PROGNAME = "MATHLINK"',
        'a: q8_8 = atan(-1.0)',
        'write16(0x9E00, a)',
        'b: q8_8 = atan2(-1.0, 1.0)',
        'write16(0x9E02, b)',
        'c: q8_8 = tan(0.5)',
        'write16(0x9E04, c)',
        'd: q8_8 = log(2.0)',
        'write16(0x9E06, d)',
        'e: q8_8 = exp(-1.0)',
        'write16(0x9E08, e)',
        'f: q8_8 = pow(2.0, 3.0)',
        'write16(0x9E0A, f)',
    ]
    cpu, build_log = compile_and_run(lines, td, 'math_link')
    expected = [round(math.atan(-1) * 256), round(math.atan2(-1, 1) * 256),
                round(math.tan(.5) * 256), round(math.log(2) * 256),
                round(math.exp(-1) * 256)]
    actual = [signed16(cpu.m, 0x9E00 + 2*i) for i in range(5)]
    assert all(abs(a-e) <= 3 for a, e in zip(actual, expected)), (actual, expected)
    assert abs(signed16(cpu.m, 0x9E0A) - 2048) <= 16
    assert 'atan/atan2' in build_log and ', log/exp' in build_log and 'POW_' in build_log
    return build_log


def run_log_exp_pow_grid(td):
    log_values = [1 / 256, 0.01, 0.1, 0.25, 0.5, 1, 1.5, 2, 3, 4, 10, 64, 127.99609375]
    exp_values = [-6, -5.5, -5, -4, -3, -2, -1, -0.5, -0.1, 0,
                  0.1, 0.5, 1, 2, 3, 4, 4.5, 4.75, 4.85]
    pow_cases = [(2, 3), (2, -1), (4, 0.5), (-2, 3), (-2, 2),
                 (-2, 0.5), (0, 0), (0, 3), (0, -1), (2, 8),
                 (1.5, 2.5), (0.5, -2.5), (3.0, 1.25), (10.0, -0.5),
                 (0.25, 1.5), (-2.0, -3.0), (-1.5, 3.0)]

    lines = ['PROGNAME = "LOGEXPOW"']
    for i, value in enumerate(log_values):
        lines += [f'log_in_{i}: q8_8 = {value}', f'log_out_{i}: q8_8 = log(log_in_{i})',
                  f'write16(0x{0x9E00 + 2*i:04X}, log_out_{i})']
    for i, value in enumerate((0.0, -1.0)):
        lines += [f'log_bad_in_{i}: q8_8 = {value}',
                  f'log_bad_out_{i}: q8_8 = log(log_bad_in_{i})',
                  f'write16(0x{0x9E20 + 2*i:04X}, log_bad_out_{i})',
                  f'write8(0x{0x9E24 + i:04X}, read8(0x93EF))']
    for i, value in enumerate(exp_values):
        lines += [f'exp_in_{i}: q8_8 = {value}', f'exp_out_{i}: q8_8 = exp(exp_in_{i})',
                  f'write16(0x{0x9E40 + 2*i:04X}, exp_out_{i})']
    lines += [
        'exp_over_in: q8_8 = 4.85546875', 'exp_over_out: q8_8 = exp(exp_over_in)',
        'write16(0x9E68, exp_over_out)', 'write8(0x9E6A, read8(0x93EF))',
        'exp_under_in: q8_8 = -6.25', 'exp_under_out: q8_8 = exp(exp_under_in)',
        'write16(0x9E6C, exp_under_out)', 'write8(0x9E6E, read8(0x93EF))',
    ]
    for i, (base, exponent) in enumerate(pow_cases):
        lines += [f'pow_base_{i}: q8_8 = {base}', f'pow_exp_{i}: q8_8 = {exponent}',
                  f'pow_out_{i}: q8_8 = pow(pow_base_{i}, pow_exp_{i})',
                  f'write16(0x{0x9E80 + 2*i:04X}, pow_out_{i})']
        if i in (5, 8, 9):
            lines += [f'write8(0x{0x9EC0 + (5, 8, 9).index(i):04X}, read8(0x93EF))']

    cpu, build_log = compile_and_run(lines, td, 'log_exp_pow')
    log_errors = []
    for i, value in enumerate(log_values):
        q = raw_q8(value) / 256.0
        expected = round(math.log(q) * 256)
        log_errors.append(abs(signed16(cpu.m, 0x9E00 + 2*i) - expected))
    assert max(log_errors) <= 3, f'log max error {max(log_errors)} LSB'
    assert signed16(cpu.m, 0x9E20) == 0 and signed16(cpu.m, 0x9E22) == 0
    assert cpu.m[0x9E24] == 2 and cpu.m[0x9E25] == 2

    exp_errors, exp_rel_errors = [], []
    for i, value in enumerate(exp_values):
        q = raw_q8(value) / 256.0
        expected = round(math.exp(q) * 256)
        got = signed16(cpu.m, 0x9E40 + 2*i)
        exp_errors.append(abs(got - expected))
        exp_rel_errors.append(abs(got - expected) / max(expected, 1))
    assert max(exp_errors) <= 22, f'exp max absolute error {max(exp_errors)} LSB'
    assert max(exp_rel_errors) < 0.0015, f'exp max relative error {max(exp_rel_errors):.4%}'
    assert signed16(cpu.m, 0x9E68) == 32767 and cpu.m[0x9E6A] == 3
    assert signed16(cpu.m, 0x9E6C) == 0 and cpu.m[0x9E6E] == 0

    pow_errors = []
    for i, (base, exponent) in enumerate(pow_cases):
        if i in (5, 8, 9):
            continue  # domain or overflow is checked explicitly below
        qbase, qexp = raw_q8(base) / 256.0, raw_q8(exponent) / 256.0
        expected = round(math.pow(qbase, qexp) * 256)
        pow_errors.append(abs(signed16(cpu.m, 0x9E80 + 2*i) - expected))
    assert max(pow_errors) <= 16, f'pow mixed-exponent max error {max(pow_errors)} LSB'
    assert signed16(cpu.m, 0x9E80 + 2*5) == 0 and cpu.m[0x9EC0] == 2
    assert signed16(cpu.m, 0x9E80 + 2*6) == 256
    assert signed16(cpu.m, 0x9E80 + 2*7) == 0
    assert signed16(cpu.m, 0x9E80 + 2*8) == 0 and cpu.m[0x9EC1] == 2
    assert signed16(cpu.m, 0x9E80 + 2*9) == 32767 and cpu.m[0x9EC2] == 3
    assert signed16(cpu.m, 0x9E80 + 2*14) == 32  # 0.25^1.5 = 0.125
    assert 'log/exp' in build_log and 'POW_' in build_log
    return max(log_errors), max(exp_errors), max(exp_rel_errors), max(pow_errors)


def main():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        link_log = run_link_smoke(td)
        log_err, exp_err, exp_rel, pow_err = run_log_exp_pow_grid(td)
    print('PASS: all six functions (atan, atan2, tan, log, exp, pow) linked and executed together')
    print(f'PASS: log positive domain max error {log_err} LSB; invalid inputs set domain status 2')
    print(f'PASS: exp max error {exp_err} LSB ({exp_rel:.4%} relative); overflow/underflow boundaries')
    print(f'PASS: pow mixed integer/fractional exponents max error {pow_err} LSB; negative-base domain, zero and overflow cases')
    print('PASS: fragmented ROM placement for inverse-trig, log/exp and pow sections')


if __name__ == '__main__':
    main()