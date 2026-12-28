from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from comp import read_hex
from emu import CPU


def build(source_text):
    td = tempfile.TemporaryDirectory()
    root = Path(td.name)
    source = root / "recursive.prog"
    output = root / "firmware.hex"
    source.write_text(source_text, encoding="utf-8")
    proc = subprocess.run([
        sys.executable, str(ROOT / "comp.py"), "--progfile", str(source),
        "--output", str(output), "--asm-dir", str(root / "asm"),
    ], capture_output=True, text=True)
    if proc.returncode:
        td.cleanup()
        raise AssertionError(f"compiler failed:\n{proc.stdout}\n{proc.stderr}")
    return td, read_hex(output)


def run_case(n, expected_status, expected_result):
    source = f'''PROGNAME = "FIBTEST"
def fib(value: byte) -> byte:
    if value < 2:
        return value
    return fib(value - 1) + fib(value - 2)

result: byte = 0
status: byte = 0
result = fib({n})
status = read8(0x93EE)
write8(0x9200, result)
write8(0x9201, status)
exit()
'''
    td, firmware = build(source)
    try:
        cpu = CPU(firmware)
        assert cpu.run(0x3000, stop=0x1126, max_steps=100_000_000) == "STOP"
        assert cpu.m[0x9200] == expected_result
        assert cpu.m[0x9201] == expected_status
        assert cpu.m[0x93EE] == expected_status
        assert max(a for a in firmware if 0x3000 <= a <= 0x4FFF) <= 0x4FFF

        monitor = CPU(firmware, b"DIR\rRUN FIBTEST\r")
        assert monitor.run(0x1000, max_steps=100_000_000, stop_on_idle=True) == "IDLE"
        assert monitor.m[0x9200] == expected_result
        assert monitor.m[0x9201] == expected_status
    finally:
        td.cleanup()


def main():
    run_case(10, 0, 55)
    run_case(20, 1, 0)
    print("PASS: recursive Fibonacci with independent depth frames (fib(10)=55)")
    print("PASS: bounded 10-frame software stack reports overflow at 0x93EE")
    print("PASS: recursion works both by direct ROM entry and Monitor Plus RUN")


if __name__ == "__main__":
    main()