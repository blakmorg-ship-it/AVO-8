from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from comp import read_hex
from emu import CPU


def main():
    source_text = '''PROGNAME = "PRINTBIG"
a: array[byte, 4096]
b: array[byte, 723]
c: array[byte, 123]
d: array[byte, 7]
r: int32 = rand()
println(r)
exit()
'''
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        source = td / 'printbig.prog'
        output = td / 'firmware.hex'
        source.write_text(source_text)
        proc = subprocess.run(
            [sys.executable, str(ROOT / 'comp.py'), '--progfile', str(source),
             '--output', str(output), '--asm-dir', str(td / 'asm')],
            capture_output=True, text=True)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        map_text = (td / 'programs.map').read_text()
        row = next(line for line in map_text.splitlines() if line.startswith('PRINTBIG '))
        assert '8000-8FFF' in row and '902D-92FF' in row and '9374-93EE' in row, row
        assert '93F3-93F8' not in row, row
        assert '93F9-' in row, row

        cpu = CPU(read_hex(output), b'RUN PRINTBIG\r')
        assert cpu.run(0x1000, max_steps=100_000_000, stop_on_idle=True) == 'IDLE'
        output_text = bytes(cpu.output).decode('ascii', 'replace')
        assert 'RUN PRINTBIG' in output_text
        # 93F3-93F8 must remain a writable executable print trampoline, not user data.
        assert cpu.m[0x93F3] == 0x80 or cpu.m[0x93F3] == 0x60

    print('PASS: math, PRNG, numeric-print workspace and trampolines are protected from large arrays')


if __name__ == '__main__':
    main()