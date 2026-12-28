from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from comp import read_hex
from emu import CPU


def s32(mem, addr):
    value = int.from_bytes(bytes(mem[addr:addr+4]), 'little')
    return value - 0x100000000 if value & 0x80000000 else value


def main():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        out = td / 'int32.hex'
        asm = td / 'asm'
        subprocess.run([
            sys.executable, str(ROOT / 'comp.py'),
            '--progfile', str(ROOT / 'examples/int32_test.prog'),
            '--output', str(out), '--asm-dir', str(asm),
        ], check=True, capture_output=True, text=True)
        firmware = read_hex(out)
        cpu = CPU(firmware)
        assert cpu.run(0x3000, stop=0x1126, max_steps=100_000_000) == 'STOP'
        assert s32(cpu.m, 0x9200) == 334567
        assert s32(cpu.m, 0x9204) == 134567
        assert s32(cpu.m, 0x9208) == -123456
        assert s32(cpu.m, 0x920C) == 123456
        assert s32(cpu.m, 0x9210) == -2147483648
        assert s32(cpu.m, 0x9214) == 2147483647
        assert cpu.m[0x9218] == 31
        assert s32(cpu.m, 0x9228) == 16777216
        assert s32(cpu.m, 0x922C) == 123456
        assert s32(cpu.m, 0x9230) == -30000
        assert s32(cpu.m, 0x9219) == -187655
        assert s32(cpu.m, 0x9224) == 334567
        assert bytes(cpu.output[:4]) == bytes([0xE7, 0x1A, 0x05, 0x00])
        assert bytes(cpu.m[0x8000:0x8010]) != bytes(0x10)  # data workspace is allocated from low RAM

        # Verify the same program through the actual Monitor Plus RUN command.
        monitor = CPU(firmware, b'DIR\rRUN INT32TEST\r')
        assert monitor.run(0x1000, max_steps=150_000_000, stop_on_idle=True) == 'IDLE'
        assert monitor.pc == 0x1126
        assert s32(monitor.m, 0x9200) == 334567
        assert s32(monitor.m, 0x9214) == 2147483647
        assert 'INT32TEST' in bytes(monitor.output).decode('ascii', 'replace')

        bad = td / 'bad.prog'
        bad.write_text('PROGNAME = "BAD32"\nx: int32 = 2147483648\n', encoding='utf-8')
        proc = subprocess.run([
            sys.executable, str(ROOT / 'comp.py'), '--progfile', str(bad),
            '--output', str(td / 'bad.hex'), '--asm-dir', str(td / 'bad_asm'),
        ], capture_output=True, text=True)
        assert proc.returncode == 2 and 'вне диапазона int32' in proc.stderr

    print('PASS: int32 constants, signed values, addition/subtraction, carry/borrow propagation')
    print('PASS: int32 unary negation, signed comparisons, static/dynamic arrays')
    print('PASS: write32/read32/print_raw32, direct ROM execution, no program copy to RAM')
    print('PASS: signed int32 literal range diagnostics')
    print('PASS: Monitor Plus DIR/RUN executes INT32TEST directly from ROM')


if __name__ == '__main__':
    main()