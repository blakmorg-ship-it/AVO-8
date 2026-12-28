"""Four-program heap/runtime ROM placement and Monitor Plus integration test."""
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from comp import read_hex
from emu import CPU


def main():
    sources = {
        "heapalpha.prog": '''PROGNAME = "HEAPALPHA"
p: uint16 = 0
v: byte = 0
p = alloc(10)
write_ptr(p, 65)
v = read_ptr(p)
write8(0x9200, v)
free(p)
write8(0x9201, read8(0x93EC))
exit()
''',
        "beta.prog": '''PROGNAME = "BETA"
x: byte = 22
print(x)
exit()
''',
        "gamma.prog": '''PROGNAME = "GAMMA"
y: int32 = 123456
print(y)
exit()
''',
        "delta.prog": '''PROGNAME = "DELTA"
z: byte = 99
print(z)
exit()
''',
    }
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        prog_paths = []
        for filename, source in sources.items():
            path = root / filename
            path.write_text(source, encoding="utf-8")
            prog_paths.append(path)
        output = root / "firmware.hex"
        asm = root / "asm"
        proc = subprocess.run(
            [sys.executable, str(ROOT / "comp.py"), "--progfile",
             *map(str, prog_paths), "--output", str(output), "--asm-dir", str(asm)],
            capture_output=True, text=True,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        firmware = read_hex(output)
        map_text = (root / "programs.map").read_text(encoding="utf-8")
        assert "HEAPALPHA" in map_text and "heap_start=" in map_text
        for name in ("BETA", "GAMMA", "DELTA"):
            line = next(line for line in map_text.splitlines() if line.startswith(name))
            assert "heap=OFF" in line, line

        # All linked entries execute directly from their ROM addresses.
        entries = []
        for name in ("HEAPALPHA", "BETA", "GAMMA", "DELTA"):
            line = next(line for line in map_text.splitlines() if line.startswith(name))
            entries.append(int(line.split("entry=0x", 1)[1].split()[0], 16))
        for entry in entries:
            cpu = CPU(firmware)
            assert cpu.run(entry, stop=0x1126, max_steps=100_000_000) == "STOP"
        direct_heap = CPU(firmware)
        assert direct_heap.run(entries[0], stop=0x1126, max_steps=100_000_000) == "STOP"
        assert direct_heap.m[0x9200] == 65
        assert direct_heap.m[0x9201] == 0

        # Then execute all four through the real Monitor Plus DIR/RUN path.
        monitor = CPU(firmware, b"DIR\rRUN HEAPALPHA\rRUN BETA\rRUN GAMMA\rRUN DELTA\r")
        assert monitor.run(0x1000, max_steps=250_000_000, stop_on_idle=True) == "IDLE"
        output_text = bytes(monitor.output).decode("ascii", "replace")
        for name in ("HEAPALPHA", "BETA", "GAMMA", "DELTA"):
            assert name in output_text
        assert "22> RUN GAMMA" in output_text
        assert "123456> RUN DELTA" in output_text
        assert "99> " in output_text
        assert monitor.m[0x9200] == 65
        assert monitor.m[0x9201] == 0

    print("PASS: allocator runtime sections pack into fragmented ROM with four linked programs")
    print("PASS: one program uses per-program alloc/free heap; other programs reserve no heap RAM")
    print("PASS: all four programs run directly from ROM and through Monitor Plus DIR/RUN")


if __name__ == "__main__":
    main()