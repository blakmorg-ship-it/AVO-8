#!/usr/bin/env python3
"""Acceptance tests for the current AVO Lang runtime and Monitor Plus DIR/RUN."""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from comp import read_hex
from emu import CPU


def signed16(mem, addr):
    value = mem[addr] | (mem[addr + 1] << 8)
    return value - 0x10000 if value & 0x8000 else value


def parse_map():
    rows = {}
    for line in (ROOT / "build/compat_programs.map").read_text().splitlines():
        match = re.match(r"^([A-Z0-9_-]+)\s+entry=0x([0-9A-F]+) rom=0x([0-9A-F]+) size=0x([0-9A-F]+)", line)
        if match:
            name, entry, rom, size = match.groups()
            rows[name] = (int(entry, 16), int(rom, 16), int(size, 16))
    return rows


def verify_hex_checksums(path):
    for line_no, line in enumerate(path.read_text().splitlines(), 1):
        if not line.startswith(":"):
            continue
        record = bytes.fromhex(line[1:])
        if sum(record) & 0xFF:
            raise AssertionError(f"Intel HEX checksum error at line {line_no}")


def run_program(firmware, row):
    entry, rom, size = row
    assert entry == rom, "program must execute at its ROM address"
    cpu = CPU(dict(firmware))
    stop = cpu.run(entry, stop=0x1126, max_steps=100_000_000)
    assert stop == "STOP", f"program failed to return to Monitor Plus: {stop}"
    return cpu


def run_monitor(firmware, command, max_steps=150_000_000):
    cpu = CPU(firmware, command)
    status = cpu.run(0x1000, max_steps=max_steps, stop_on_idle=True)
    assert status == "IDLE", f"Monitor Plus did not return to input loop for {command!r}"
    assert cpu.pc == 0x1126
    assert not cpu.rx
    return cpu


def assert_loaded(cpu, firmware, row):
    entry, rom, size = row
    assert entry == rom
    expected = bytes(firmware.get(rom + i, 0) for i in range(size))
    actual = bytes(cpu.m[rom:rom + size])
    assert actual == expected, f"ROM program image mismatch at {rom:04X}, size {size:04X}"
    actual = bytes(cpu.m[0x8000:0x8000 + min(size, 0x1000)])
    assert actual != expected[:min(size, 0x1000)], "program image appears to have been copied to RAM"


def main():
    hex_path = ROOT / "build/compat_firmware.hex"
    verify_hex_checksums(hex_path)
    firmware = read_hex(hex_path)
    rows = parse_map()
    assert set(rows) == {"MATHDEMO", "MATHFUN", "HELLO", "DEVICE"}
    for name, (entry, rom, size) in rows.items():
        assert entry == rom
        assert 0 < size
        assert 0x3000 <= rom and rom + size - 1 <= 0x4FFF

    commands = (ROOT / "build/compat_load_commands.txt").read_text().splitlines()
    assert "DIR" in commands
    for name in rows:
        assert f"RUN {name}" in commands
    assert not any(line.startswith("C ") for line in commands)

    directory = run_monitor(firmware, b"DIR\r")
    directory_text = bytes(directory.output).decode("ascii", "replace")
    for name, (_, rom, size) in rows.items():
        assert f"{name}  ROM:{rom:04X} SIZE:{size:04X}" in directory_text

    help_cpu = run_monitor(firmware, b"H\r")
    help_text = bytes(help_cpu.output).decode("ascii", "replace")
    assert "DIR - list programs" in help_text
    assert "RUN NAME - execute from ROM" in help_text

    hello = run_monitor(firmware, b"RUN HELLO\r")
    assert_loaded(hello, firmware, rows["HELLO"])
    hello_text = bytes(hello.output).decode("ascii", "replace")
    assert "HELLO FROM AVO LANG" in hello_text
    assert "LOOP FINISHED" in hello_text
    assert hello_text.endswith("> ")

    # Program names are matched case-insensitively.
    hello_lower = run_monitor(firmware, b"RUN hello\r")
    assert "HELLO FROM AVO LANG" in bytes(hello_lower.output).decode("ascii", "replace")

    demo = run_monitor(firmware, b"RUN MATHDEMO\r")
    assert_loaded(demo, firmware, rows["MATHDEMO"])
    assert demo.m[0x9200] == 1 and demo.m[0x920D] == 3
    assert signed16(demo.m, 0x9201) == 256
    assert signed16(demo.m, 0x9203) == 0
    assert signed16(demo.m, 0x9205) == -256
    assert signed16(demo.m, 0x9220) == 256
    assert signed16(demo.m, 0x9222) == 0
    assert signed16(demo.m, 0x9224) == 0
    assert signed16(demo.m, 0x9207) == 128
    assert signed16(demo.m, 0x9209) == -500
    assert signed16(demo.m, 0x920B) == -1900
    assert signed16(demo.m, 0x920E) == -512
    assert signed16(demo.m, 0x9210) == -256
    assert signed16(demo.m, 0x9212) == 512
    assert signed16(demo.m, 0x9214) == -512
    assert signed16(demo.m, 0x9216) == 640
    assert signed16(demo.m, 0x9218) == 768
    assert signed16(demo.m, 0x921A) == -768
    assert signed16(demo.m, 0x921C) == 768
    assert signed16(demo.m, 0x921E) == 64

    mathfun = run_monitor(firmware, b"RUN MATHFUN\r")
    assert_loaded(mathfun, firmware, rows["MATHFUN"])
    assert signed16(mathfun.m, 0x9220) == 384
    assert signed16(mathfun.m, 0x9222) == -384
    assert signed16(mathfun.m, 0x9224) == 0
    assert mathfun.m[0x923C] == 1
    assert signed16(mathfun.m, 0x9226) == 256
    assert signed16(mathfun.m, 0x9238) == 0
    assert mathfun.m[0x923A] == 1
    assert signed16(mathfun.m, 0x9228) == 512
    assert signed16(mathfun.m, 0x922A) == 128
    assert signed16(mathfun.m, 0x922C) == 0
    assert signed16(mathfun.m, 0x922E) == 0
    assert mathfun.m[0x923B] == 2
    assert abs(signed16(mathfun.m, 0x9240) - 2885) <= 2
    assert abs(signed16(mathfun.m, 0x9242) - 16) <= 1
    assert signed16(mathfun.m, 0x9230) == 2304
    assert signed16(mathfun.m, 0x9232) == 64
    assert signed16(mathfun.m, 0x9234) == 402
    assert signed16(mathfun.m, 0x9236) == 23040

    device = run_monitor(firmware, b"RUN DEVICE\r")
    assert_loaded(device, firmware, rows["DEVICE"])
    assert "DEVICE NOT READY" in bytes(device.output).decode("ascii", "replace")

    missing = run_monitor(firmware, b"RUN unknown\r")
    assert "NOT FOUND" in bytes(missing.output).decode("ascii", "replace")

    # R still parses correctly even though R is also the first letter of RUN.
    read_cmd = run_monitor(firmware, b"R 3000 01\r")
    read_text = bytes(read_cmd.output).decode("ascii", "replace")
    assert "3000: 80" in read_text and "OK" in read_text

    # Multiple monitor commands can be entered in one Telnet stream.
    combined = run_monitor(firmware, b"DIR\rRUN HELLO\rDIR\r")
    combined_text = bytes(combined.output).decode("ascii", "replace")
    assert combined_text.count("PROGRAMS:") == 2
    assert "HELLO FROM AVO LANG" in combined_text

    # Direct execution retains the runtime's low-level numerical acceptance tests.
    direct_demo = run_program(firmware, rows["MATHDEMO"])
    direct_mathfun = run_program(firmware, rows["MATHFUN"])
    assert signed16(direct_demo.m, 0x9201) == 256
    assert signed16(direct_mathfun.m, 0x9220) == 384

    print("PASS: Intel HEX checksums, ROM layout, generated DIR catalog")
    print("PASS: DIR, H help, RUN direct from ROM, case-insensitive names")
    print("PASS: READ command R remains compatible with RUN disambiguation")
    print("PASS: all four programs execute directly from ROM; MATHDEMO/MATHFUN numerical tests pass")
    print("PASS: program exit returns to Monitor Plus prompt")
    print(f"MATHDEMO steps via RUN: {demo.steps}; MATHFUN steps via RUN: {mathfun.steps}")


if __name__ == "__main__":
    main()