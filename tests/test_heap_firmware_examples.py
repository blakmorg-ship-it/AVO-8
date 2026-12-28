"""Build and execute the shipped four-program heap demonstration image."""
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from comp import read_hex
from emu import CPU


def run_monitor(firmware, command: bytes):
    cpu = CPU(firmware, b"DIR\r" + command + b"\r")
    assert cpu.run(0x1000, max_steps=220_000_000, stop_on_idle=True) == "IDLE"
    return cpu


def main():
    programs = [
        ROOT / "examples/heap_demo.prog",
        ROOT / "examples/heap_fragmentation.prog",
        ROOT / "examples/heap_array_demo.prog",
        ROOT / "examples/hello.prog",
    ]
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        output = td / "firmware.hex"
        asm = td / "asm"
        proc = subprocess.run(
            [sys.executable, str(ROOT / "comp.py"), "--progfile",
             *map(str, programs), "--output", str(output), "--asm-dir", str(asm)],
            capture_output=True, text=True,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        firmware = read_hex(output)

    demo = run_monitor(firmware, b"RUN HEAPDEMO")
    assert b"66\r\n0\r\n" in bytes(demo.output)

    frag = run_monitor(firmware, b"RUN HEAPFRAG")
    p4 = frag.m[0x9200] | (frag.m[0x9201] << 8)
    p5 = frag.m[0x9202] | (frag.m[0x9203] << 8)
    assert p4 != 0 and p5 == 0
    assert frag.m[0x9204] == 1  # OOM after allocating a 4000-byte payload
    assert frag.m[0x9205] == 0  # valid free clears the status

    array = run_monitor(firmware, b"RUN HEAPARRAY")
    assert [array.m[a] for a in range(0x9200, 0x9204)] == [42, 77, 88, 0]

    hello = run_monitor(firmware, b"RUN HELLO")
    assert b"HELLO FROM AVO LANG" in bytes(hello.output)
    assert b"LOOP FINISHED" in bytes(hello.output)

    all_programs = CPU(
        firmware,
        b"DIR\rRUN HEAPDEMO\rRUN HEAPFRAG\rRUN HEAPARRAY\rRUN HELLO\r",
    )
    assert all_programs.run(0x1000, max_steps=300_000_000, stop_on_idle=True) == "IDLE"
    out = bytes(all_programs.output)
    for name in (b"HEAPDEMO", b"HEAPFRAG", b"HEAPARRAY", b"HELLO"):
        assert name in out
    assert out.endswith(b"> ")

    print("PASS: shipped heap examples compile and execute through Monitor Plus DIR/RUN")
    print("PASS: heap coalescing and OOM behavior produce expected memory/status values")
    print("PASS: heap and 700-element dynamically indexed array coexist")
    print("PASS: all four example programs return to the monitor in one session")


if __name__ == "__main__":
    main()