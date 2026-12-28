from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from comp import read_hex
from emu import CPU


def u32(mem, addr):
    return int.from_bytes(bytes(mem[addr:addr + 4]), 'little')


def main():
    source_text = '''PROGNAME = "RANDTEST"
srand(12345)
a: int32 = 0
b: int32 = 0
c: int32 = 0
d: int32 = 0
a = rand()
b = rand()
c = rand()
srand(12345)
d = rand()
write32(0x9200, a)
write32(0x9204, b)
write32(0x9208, c)
write32(0x920C, d)
println("RAND: ", a)
println("RAND: ", b)
println("RAND: ", c)
exit()
'''
    expected = [87628868, 71072467, 185352726]
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        source = td / 'rand.prog'
        output = td / 'rand.hex'
        source.write_text(source_text, encoding='utf-8')
        subprocess.run([
            sys.executable, str(ROOT / 'comp.py'), '--progfile', str(source),
            '--output', str(output), '--asm-dir', str(td / 'asm'),
        ], check=True, capture_output=True, text=True)
        firmware = read_hex(output)

        direct = CPU(firmware)
        assert direct.run(0x3000, stop=0x1126, max_steps=100_000_000) == 'STOP'
        assert [u32(direct.m, 0x9200 + 4 * i) for i in range(3)] == expected
        assert u32(direct.m, 0x920C) == expected[0], 'srand must restart the sequence'
        output_text = bytes(direct.output).decode('ascii', 'replace')
        assert 'RAND: 87628868' in output_text
        assert 'RAND: 71072467' in output_text
        assert 'RAND: 185352726' in output_text

        monitor = CPU(firmware, b'DIR\rRUN RANDTEST\r')
        assert monitor.run(0x1000, max_steps=150_000_000, stop_on_idle=True) == 'IDLE'
        assert [u32(monitor.m, 0x9200 + 4 * i) for i in range(3)] == expected
        assert u32(monitor.m, 0x920C) == expected[0]

    print('PASS: srand(seed) and rand() implement 32-bit LCG')
    print('PASS: deterministic sequence, repeatable reseeding, non-negative int32 results')
    print('PASS: direct ROM execution and Monitor Plus DIR/RUN')


if __name__ == '__main__':
    main()