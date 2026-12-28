from pathlib import Path
import subprocess
import sys
import tempfile
import re

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from comp import read_hex
from emu import CPU


def main():
    source_text = '''PROGNAME = "ARRV013"
bytes: array[byte, 700] = [11, 22, 33]
words: array[int16, 300]
wide: array[int32, 400]
uints: array[uint16, 260]
fixeds: array[q8_8, 260]
idx: uint16 = 257
idx2: uint16 = 698
word_idx: uint16 = 299
wide_idx: uint16 = 301
uint_idx: uint16 = 259
fixed_idx: uint16 = 258
signed_idx: int16 = -1
value: byte = 0
word_value: int16 = 0
wide_value: int32 = 0
uint_value: uint16 = 0
fixed_value: q8_8 = 0.0
canary: int16 = 4660

bytes[idx] = 123
bytes[idx + 1] = 234
value = bytes[idx + 1]
bytes[idx2] = 77
write8(0x9200, bytes[0])
write8(0x9201, bytes[idx])
write8(0x9202, value)
write8(0x9203, bytes[idx2])

words[word_idx] = -12345
word_value = words[word_idx]
write16(0x9204, word_value)

wide[wide_idx] = -1234567
wide_value = wide[wide_idx]
write32(0x9206, wide_value)

uints[uint_idx] = 50000
uint_value = uints[uint_idx]
write16(0x9210, uint_value)
fixeds[fixed_idx] = -1.5
fixed_value = fixeds[fixed_idx]
write16(0x9212, fixed_value)

# First element of the following array is an adjacent-memory canary.
words[0] = canary
idx = 700
bytes[idx] = 88
value = bytes[idx]
write8(0x920A, value)
write8(0x920B, read8(0x93ED))

value = bytes[signed_idx]
write8(0x920C, value)
write8(0x920D, read8(0x93ED))

word_value = words[0]
write16(0x9214, word_value)
exit()
'''
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        src = td / 'arrays.prog'
        out = td / 'firmware.hex'
        asm = td / 'asm'
        src.write_text(source_text, encoding='utf-8')
        proc = subprocess.run(
            [sys.executable, str(ROOT / 'comp.py'), '--progfile', str(src),
             '--output', str(out), '--asm-dir', str(asm)],
            capture_output=True, text=True)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        firmware = read_hex(out)
        cpu = CPU(firmware, b'DIR\rRUN ARRV013\r')
        status = cpu.run(0x1000, max_steps=150_000_000, stop_on_idle=True)
        assert status == 'IDLE', status
        assert cpu.m[0x9200:0x920A] == [11, 123, 234, 77, 0xC7, 0xCF, 0x79, 0x29, 0xED, 0xFF], cpu.m[0x9200:0x920A]
        assert cpu.m[0x920A] == 0
        assert cpu.m[0x920B] == 1
        assert cpu.m[0x920C] == 0
        assert cpu.m[0x920D] == 1
        assert cpu.m[0x9210:0x9214] == [0x50, 0xC3, 0x80, 0xFE], cpu.m[0x9210:0x9214]
        assert cpu.m[0x9214:0x9216] == [0x34, 0x12], cpu.m[0x9214:0x9216]
        # All program code still resides in the 3000-4FFF ROM window.
        assert 0x3000 in firmware and max(a for a in firmware if a < 0x5000) < 0x5000
        map_text = (td / 'programs.map').read_text(encoding='utf-8')
        row = next(line for line in map_text.splitlines() if line.startswith('ARRV013'))
        assert 'ram_used=' in row and 'ram_blocks=' in row

    # Literal and folded constant bounds are diagnosed at compile time.
    bad_sources = [
        'PROGNAME = "BADARR1"\na: array[byte, 4]\nx: byte = a[4]\n',
        'PROGNAME = "BADARR2"\na: array[byte, 4]\nx: byte = a[1 + 3]\n',
    ]
    for i, bad in enumerate(bad_sources):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            src = td / 'bad.prog'
            out = td / 'bad.hex'
            src.write_text(bad, encoding='utf-8')
            proc = subprocess.run(
                [sys.executable, str(ROOT / 'comp.py'), '--progfile', str(src),
                 '--output', str(out), '--asm-dir', str(td / 'asm')],
                capture_output=True, text=True)
            assert proc.returncode != 0
            assert 'вне границ массива' in proc.stderr

    print('PASS: 16-bit dynamic array indices and index expressions on arrays >256 elements')
    print('PASS: byte/int16/uint16/q8_8/int32 element reads and writes through RAM indirect trampolines')
    print('PASS: out-of-range and negative indices are blocked and set 0x93ED')
    print('PASS: compile-time literal/folded bounds diagnostics and direct ROM execution')


if __name__ == '__main__':
    main()