from pathlib import Path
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


def build_and_run(source_text, command=b'DIR\rRUN FUNCTEST\r'):
    td = tempfile.TemporaryDirectory()
    root = Path(td.name)
    source = root / 'functions.prog'
    output = root / 'functions.hex'
    source.write_text(source_text, encoding='utf-8')
    proc = subprocess.run([
        sys.executable, str(ROOT / 'comp.py'), '--progfile', str(source),
        '--output', str(output), '--asm-dir', str(root / 'asm'),
    ], capture_output=True, text=True)
    if proc.returncode:
        td.cleanup()
        raise AssertionError(f'compiler failed:\n{proc.stdout}\n{proc.stderr}')
    firmware = read_hex(output)
    return td, firmware


def main():
    source = '''PROGNAME = "FUNCTEST"
def square(x: int32) -> int32:
    y: int32 = 0
    y = x * x
    println("square=", y)
    return y

def combine(a: int32, b: int32) -> int32:
    part: int32 = 0
    part = square(a) + b
    if 10000 < part:
        return part
    return -part

def scaled(x: int32) -> int32:
    q: int32 = 0
    q = combine(x, 3) / 3
    return q

def random_value() -> int32:
    return rand()

srand(12345)
first: int32 = 0
second: int32 = 0
third: int32 = 0
rnd: int32 = 0
first = combine(123, 456)
second = combine(2, 3)
third = scaled(6)
rnd = random_value()
write32(0x9200, first)
write32(0x9204, second)
write32(0x9208, third)
write32(0x920C, rnd)
println("results=", first, ",", second, ",", third)
exit()
'''
    td, firmware = build_and_run(source)
    try:
        direct = CPU(firmware)
        assert direct.run(0x3000, stop=0x1126, max_steps=150_000_000) == 'STOP'
        assert [s32(direct.m, 0x9200 + 4 * i) for i in range(4)] == [15585, -7, -13, 87628868]
        text = bytes(direct.output).decode('ascii', 'replace')
        assert 'square=15129' in text
        assert 'results=15585,-7,-13' in text

        monitor = CPU(firmware, b'DIR\rRUN FUNCTEST\r')
        assert monitor.run(0x1000, max_steps=150_000_000, stop_on_idle=True) == 'IDLE'
        assert [s32(monitor.m, 0x9200 + 4 * i) for i in range(4)] == [15585, -7, -13, 87628868]
        assert 'results=15585,-7,-13' in bytes(monitor.output).decode('ascii', 'replace')
    finally:
        td.cleanup()

    byte_source = '''PROGNAME = "BYTEFUNC"
def low_byte(x: int32) -> byte:
    value: byte = 0
    value = x
    return value
small: byte = 0
small = low_byte(0x1234)
write8(0x9210, small)
println("byte return=", small, ",direct=", low_byte(0x1234))
exit()
'''
    td_byte, byte_firmware = build_and_run(byte_source)
    try:
        byte_cpu = CPU(byte_firmware)
        assert byte_cpu.run(0x3000, stop=0x1126, max_steps=100_000_000) == 'STOP'
        assert byte_cpu.m[0x9210] == 0x34
        assert 'byte return=52,direct=52' in bytes(byte_cpu.output).decode('ascii', 'replace')
    finally:
        td_byte.cleanup()

    q8_source = '''PROGNAME = "Q8FUNC"
def twice(value: q8_8) -> q8_8:
    return value * 2.0
result: q8_8 = 0.0
result = twice(1.5)
println("q8 function=", result)
exit()
'''
    td_q8, q8_firmware = build_and_run(q8_source)
    try:
        q8_cpu = CPU(q8_firmware)
        assert q8_cpu.run(0x3000, stop=0x1126, max_steps=100_000_000) == 'STOP'
        assert 'q8 function=3.00' in bytes(q8_cpu.output).decode('ascii', 'replace')
    finally:
        td_q8.cleanup()

    print('PASS: typed user functions, byte/Q8.8/int32 return values, parameters and locals')
    print('PASS: nested function calls, branches, rand/runtime calls and print inside functions')
    print('PASS: direct ROM execution and Monitor Plus DIR/RUN')
    print('PASS: legacy acyclic function ABI remains compatible')


if __name__ == '__main__':
    main()