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


def main():
    angles = [-12.5, -7.0, -6.28, -4.71, -3.14, -2.5, -1.57, -1.0,
              -0.5, 0.0, 0.25, 0.5, 0.78515625, 1.0, 1.25, 1.57,
              2.0, 2.5, 3.14, 4.0, 4.71, 5.5, 6.28, 7.0, 12.5, 31.0]
    lines = ['PROGNAME = "TRIGGRID"']
    for i, angle in enumerate(angles):
        lines += [f'x{i}: q8_8 = {angle}',
                  f's{i}: q8_8 = sin(x{i})',
                  f'c{i}: q8_8 = cos(x{i})',
                  f'write16(0x{0x9200 + i * 4:04X}, s{i})',
                  f'write16(0x{0x9202 + i * 4:04X}, c{i})']
    lines.append('exit()')

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        source = td / 'trig.prog'
        output = td / 'firmware.hex'
        source.write_text('\n'.join(lines), encoding='utf-8')
        proc = subprocess.run(
            [sys.executable, str(ROOT / 'comp.py'), '--progfile', str(source),
             '--output', str(output), '--asm-dir', str(td / 'asm')],
            capture_output=True, text=True)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        firmware = read_hex(output)
        cpu = CPU(firmware)
        assert cpu.run(0x3000, stop=0x1126, max_steps=100_000_000) == 'STOP'
        max_sin_error = 0
        max_cos_error = 0
        for i, angle in enumerate(angles):
            raw_input = round(angle * 256) & 0xFFFF
            signed_input = raw_input - 0x10000 if raw_input & 0x8000 else raw_input
            quantized_angle = signed_input / 256.0
            sin_expected = round(math.sin(quantized_angle) * 256)
            cos_expected = round(math.cos(quantized_angle) * 256)
            max_sin_error = max(max_sin_error, abs(signed16(cpu.m, 0x9200 + i * 4) - sin_expected))
            max_cos_error = max(max_cos_error, abs(signed16(cpu.m, 0x9202 + i * 4) - cos_expected))
        assert max_sin_error <= 2, max_sin_error
        assert max_cos_error <= 2, max_cos_error
        # Trig code is linked at 7000-74E9. Unused dynamic-array helpers
        # are omitted, so a trig-only program must not populate the 7500 region.
        assert 0x7000 in firmware
        assert max(a for a in firmware if 0x7000 <= a < 0x7500) == 0x74E9
        assert not any(0x7500 <= address < 0x7D00 for address in firmware)
        assert not any(0x757B <= address <= 0x7C8F for address in firmware)

    print(f'PASS: table-free sin/cos across signed and large angles (max errors {max_sin_error}/{max_cos_error} Q8.8 LSB)')
    print('PASS: removed the 1608-entry ROM sine table')


if __name__ == '__main__':
    main()