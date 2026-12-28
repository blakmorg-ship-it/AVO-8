"""Execution tests for the optional per-program AVO heap runtime."""
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from comp import read_hex
from emu import CPU


def build_and_run(source: str, name: str):
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        prog = root / f"{name.lower()}.prog"
        output = root / "firmware.hex"
        prog.write_text(source, encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(ROOT / "comp.py"), "--progfile", str(prog),
             "--output", str(output), "--asm-dir", str(root / "asm")],
            capture_output=True, text=True,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        cpu = CPU(read_hex(output))
        result = cpu.run(0x3000, stop=0x1126, max_steps=100_000_000)
        assert result == "STOP", result
        return cpu


def main():
    basic = '''PROGNAME = "HEAPBASIC"
p: uint16 = 0
v: byte = 0
s: byte = 0
p = alloc(10)
write_ptr(p, 42)
v = read_ptr(p)
write8(0x9200, v)
write16(0x9201, p)
free(p)
s = read8(0x93EC)
write8(0x9203, s)
exit()
'''
    cpu = build_and_run(basic, "HEAPBASIC")
    heap_start = cpu.m[0x93B0] | (cpu.m[0x93B1] << 8)
    assert cpu.m[0x9200] == 42
    assert (cpu.m[0x9201] | (cpu.m[0x9202] << 8)) == heap_start + 2
    assert cpu.m[0x9203] == 0
    assert (cpu.m[heap_start] | (cpu.m[heap_start + 1] << 8)) == (cpu.m[0x93B4] | (cpu.m[0x93B5] << 8))

    fragmentation = '''PROGNAME = "HEAPFRAG"
p1: uint16 = 0
p2: uint16 = 0
p3: uint16 = 0
p4: uint16 = 0
s: byte = 0
p1 = alloc(10)
p2 = alloc(20)
p3 = alloc(30)
free(p1)
s = read8(0x93EC)
write8(0x9200, s)
free(p3)
s = read8(0x93EC)
write8(0x9201, s)
free(p2)
s = read8(0x93EC)
write8(0x9202, s)
p4 = alloc(4000)
write16(0x9203, p4)
p1 = alloc(100)
write16(0x9205, p1)
s = read8(0x93EC)
write8(0x9207, s)
free(p4)
s = read8(0x93EC)
write8(0x9208, s)
exit()
'''
    cpu = build_and_run(fragmentation, "HEAPFRAG")
    heap_start = cpu.m[0x93B0] | (cpu.m[0x93B1] << 8)
    assert [cpu.m[a] for a in range(0x9200, 0x9203)] == [0, 0, 0]
    assert (cpu.m[0x9203] | (cpu.m[0x9204] << 8)) == heap_start + 2
    assert (cpu.m[0x9205] | (cpu.m[0x9206] << 8)) == 0  # no sufficiently large block
    assert cpu.m[0x9207] == 1  # out of memory
    assert cpu.m[0x9208] == 0  # valid free and coalescing
    assert (cpu.m[heap_start] | (cpu.m[heap_start + 1] << 8)) == (cpu.m[0x93B4] | (cpu.m[0x93B5] << 8))

    invalid = '''PROGNAME = "HEAPBADFREE"
p: uint16 = 0
s: byte = 0
p = alloc(8)
free(p)
free(p)
s = read8(0x93EC)
write8(0x9200, s)
p = 0x1234
free(p)
s = read8(0x93EC)
write8(0x9201, s)
free(0)
s = read8(0x93EC)
write8(0x9202, s)
exit()
'''
    cpu = build_and_run(invalid, "HEAPBADFREE")
    assert [cpu.m[a] for a in range(0x9200, 0x9203)] == [3, 2, 0]

    sizes = '''PROGNAME = "HEAPSIZE"
p: uint16 = 0
s: byte = 0
p = alloc(0)
s = read8(0x93EC)
write8(0x9200, s)
p = alloc(5000)
write16(0x9201, p)
s = read8(0x93EC)
write8(0x9203, s)
exit()
'''
    cpu = build_and_run(sizes, "HEAPSIZE")
    assert cpu.m[0x9200] == 5  # zero-size request
    assert (cpu.m[0x9201] | (cpu.m[0x9202] << 8)) == 0
    assert cpu.m[0x9203] == 1  # arena too small

    bounds = '''PROGNAME = "HEAPBOUND"
p: uint16 = 0
v: byte = 0
p = alloc(2)
write_ptr(p, 0x55)
write_ptr(p + 1, 0x66)
write_ptr(p + 2, 0x77)
v = read_ptr(p + 1)
write8(0x9200, v)
v = read_ptr(p + 2)
write8(0x9201, v)
free(p)
write8(0x9202, read8(0x93EC))
exit()
'''
    cpu = build_and_run(bounds, "HEAPBOUND")
    assert [cpu.m[a] for a in range(0x9200, 0x9203)] == [0x66, 0, 0]

    mixed = '''PROGNAME = "HEAPMIXED"
data: array[byte, 3000]
index: uint16 = 2999
p: uint16 = 0
v: byte = 0
data[0] = 77
data[index] = 88
p = alloc(128)
write_ptr(p, 42)
v = read_ptr(p)
write8(0x9200, v)
write8(0x9201, data[0])
write8(0x9202, data[index])
write16(0x9203, p)
free(p)
write8(0x9205, read8(0x93EC))
exit()
'''
    cpu = build_and_run(mixed, "HEAPMIXED")
    heap_start = cpu.m[0x93B0] | (cpu.m[0x93B1] << 8)
    assert [cpu.m[a] for a in range(0x9200, 0x9203)] == [42, 77, 88]
    mixed_ptr = cpu.m[0x9203] | (cpu.m[0x9204] << 8)
    assert mixed_ptr == heap_start + 2
    assert heap_start >= 0x8000 + 3000
    assert cpu.m[0x9205] == 0

    static_ptr = '''PROGNAME = "HEAPSTATIC"
cell: byte = 12
p: uint16 = 0
h: uint16 = 0
v: byte = 0
p = address_of(cell)
write_ptr(p, 99)
v = read_ptr(p)
write8(0x9200, v)
h = alloc(4)
write_ptr(h, 55)
v = read_ptr(h)
write8(0x9201, v)
free(h)
write8(0x9202, read8(0x93EC))
exit()
'''
    cpu = build_and_run(static_ptr, "HEAPSTATIC")
    assert [cpu.m[a] for a in range(0x9200, 0x9203)] == [99, 55, 0]

    recursive = '''PROGNAME = "HEAPRECURSE"
def countdown(n: byte) -> byte:
    if n == 0:
        return 0
    return countdown(n - 1) + 1
result: byte = 0
p: uint16 = 0
v: byte = 0
result = countdown(4)
p = alloc(32)
write_ptr(p, 88)
v = read_ptr(p)
write8(0x9200, result)
write8(0x9201, v)
write8(0x9202, read8(0x93EE))
write16(0x9203, p)
free(p)
write8(0x9205, read8(0x93EC))
exit()
'''
    cpu = build_and_run(recursive, "HEAPRECURSE")
    recursive_heap_start = cpu.m[0x93B0] | (cpu.m[0x93B1] << 8)
    recursive_heap_end = cpu.m[0x93B2] | (cpu.m[0x93B3] << 8)
    recursive_ptr = cpu.m[0x9203] | (cpu.m[0x9204] << 8)
    assert [cpu.m[a] for a in range(0x9200, 0x9203)] == [4, 88, 0]
    assert recursive_heap_start >= 0x8A00
    assert recursive_heap_end <= 0x9A00
    assert recursive_heap_start + 34 <= recursive_heap_end
    assert recursive_ptr == recursive_heap_start + 2
    assert cpu.m[0x9205] == 0
    assert cpu.m[0x93EE] == 0

    corrupt_template = '''PROGNAME = "HEAPCORRUPT"
p: uint16 = 0
status: byte = 0
p = alloc(8)
write8(0x0000, 1)         # replaced with this program's heap header address
p = alloc(1)
status = read8(0x93EC)
write8(0x9200, status)
exit()
'''
    # The heap base depends on this program's static RAM layout. Compile once
    # to read the map, then compile the exact same-size store with that address.
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        prog = root / "heapcorrupt.prog"
        output = root / "firmware.hex"
        asm = root / "asm"
        prog.write_text(corrupt_template, encoding="utf-8")
        command = [sys.executable, str(ROOT / "comp.py"), "--progfile", str(prog),
                   "--output", str(output), "--asm-dir", str(asm)]
        proc = subprocess.run(command, capture_output=True, text=True)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        map_text = (root / "programs.map").read_text(encoding="utf-8")
        map_line = next(line for line in map_text.splitlines() if line.startswith("HEAPCORRUPT"))
        heap_start_text = map_line.split("heap_start=0x", 1)[1].split()[0]
        heap_start_for_corruption = int(heap_start_text, 16)
        corrupt = corrupt_template.replace("0x0000", f"0x{heap_start_for_corruption:04X}")
        prog.write_text(corrupt, encoding="utf-8")
        proc = subprocess.run(command, capture_output=True, text=True)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        cpu = CPU(read_hex(output))
        result = cpu.run(0x3000, stop=0x1126, max_steps=100_000_000)
        assert result == "STOP", result
    assert cpu.m[0x9200] == 4  # malformed block size is rejected before traversal

    print("PASS: alloc/free, pointer read/write, and full-block coalescing")
    print("PASS: fragmented first-fit allocation, reuse, and out-of-memory status")
    print("PASS: invalid free, double free, null free, zero-size and oversized requests")
    print("PASS: heap pointer bounds checking prevents access beyond payload")
    print("PASS: heap coexists with >256-element dynamically indexed arrays")
    print("PASS: heap and legacy pointers to small static globals coexist")
    print("PASS: per-program heap coexists with recursion frames and stack status")
    print("PASS: corrupt block metadata is detected before trusting the size field")


if __name__ == "__main__":
    main()