from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from comp import read_hex
from emu import CPU


def build(sources, output, asm_dir):
    proc = subprocess.run(
        [sys.executable, str(ROOT / 'comp.py'), '--progfile', *map(str, sources),
         '--output', str(output), '--asm-dir', str(asm_dir)],
        capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def main():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        big = td / 'big.prog'
        small = td / 'small.prog'
        full = ROOT / 'examples/ram_full_test.prog'
        big.write_text('''PROGNAME = "BIGRAM"
a: array[byte, 200] = [10, 20]
b: array[byte, 200] = [30, 40]
result: byte = a[0] + b[0]
write8(0x9200, result)
write8(0x9201, a[199])
write8(0x9202, b[199])
exit()
''')
        small.write_text('''PROGNAME = "SMALLRAM"
data: array[byte, 256] = [77]
write8(0x9203, data[0])
exit()
''')
        out = td / 'firmware.hex'
        build([big, small, full], out, td / 'asm')
        firmware = read_hex(out)
        cpu = CPU(firmware, b'DIR\rRUN BIGRAM\rRUN SMALLRAM\r')
        assert cpu.run(0x1000, max_steps=150_000_000, stop_on_idle=True) == 'IDLE'
        assert cpu.m[0x9200:0x9204] == [40, 0, 0, 77]
        # Both independent programs reuse the same first RAM address; the second
        # RUN owns it after the first program has returned to the monitor.
        assert cpu.m[0x8000] == 77
        assert cpu.m[0x8000 + 200] == 0  # second array was cleared and remains independent

        # A separate program can consume all ordinary RAM, including ranges
        # normally used as math scratch, because it does not call math/print.
        map_text = (td / 'programs.map').read_text()
        commands=(b'DIR\rRUN RAMFULL\rR 8000 01\rR 8FFF 01\rR 902D 01\r'
                  b'R 99FF 01\rR 9A46 01\rR 9FFC 01\r')
        full_cpu = CPU(firmware, commands)
        assert full_cpu.run(0x1000, max_steps=100_000_000, stop_on_idle=True) == 'IDLE'
        assert [full_cpu.m[a] for a in (0x8000,0x8FFF,0x902D,0x99FF,0x9A46,0x9FFC)] == [0x11,0x1F,0x2A,0x36,0x41,0x4C]
        monitor_output=bytes(full_cpu.output).decode('ascii','replace')
        for expected in ('8000: 11','8FFF: 1F','902D: 2A','99FF: 36','9A46: 41','9FFC: 4C'):
            assert expected in monitor_output, expected
        rows = {name: line for line in map_text.splitlines()
                if (m := re.match(r'^([A-Z0-9_-]+)\s+', line)
                ) for name in [m.group(1)]}
        assert 'BIGRAM' in rows and 'SMALLRAM' in rows and 'RAMFULL' in rows
        assert 'ram_used=' in rows['BIGRAM'] and 'ram_blocks=8000-' in rows['BIGRAM']
        used = int(re.search(r'ram_used=([0-9A-F]+)', rows['BIGRAM']).group(1), 16)
        assert used > 0x100, f'expected more than 256 bytes allocated, got {used}'
        assert 'ram_blocks=8000-' in rows['SMALLRAM']
        assert 'ram_used=1F8A' in rows['RAMFULL'] and 'ram_free=0000' in rows['RAMFULL'] and 'ram_system_reserved=0076' in rows['RAMFULL']
        assert 'ram_blocks=8000-8FFF,902D-99FF,9A46-9FFC' in rows['RAMFULL']

    print('PASS: per-program RAM allocation exceeds the old 256-byte arena')
    print('PASS: sequential ROM programs reuse the same RAM without copying code')
    print('PASS: a non-math/non-print program can allocate all 8074 ordinary SRAM bytes')


if __name__ == '__main__':
    main()