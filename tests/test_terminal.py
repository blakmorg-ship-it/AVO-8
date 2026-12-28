#!/usr/bin/env python3
"""Terminal-control and raw-key acceptance tests for AVO Lang v0.10."""
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from comp import read_hex
from emu import CPU


def main():
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "terminal.hex"
        subprocess.run([
            sys.executable, str(ROOT / "comp.py"),
            "--progfile", str(ROOT / "examples/terminal_demo.prog"),
            "--output", str(out),
        ], check=True, capture_output=True, text=True)
        firmware = read_hex(out)

    cpu = CPU(firmware, b"RUN TERMINAL\r12\x1b")
    status = cpu.run(0x1000, max_steps=100_000_000, stop_on_idle=True)
    assert status == "IDLE"
    output = bytes(cpu.output)
    run_pos = output.index(b"RUN TERMINAL\r")
    app_output = output[run_pos + len(b"RUN TERMINAL\r"):]
    assert app_output.startswith(b"\n\x1b[?1049h\x1b[2J\x1b[H")
    assert b"\x1b[1;1HAVO-8 TERMINAL DEMO" in output
    assert b"\x1b[8;10HHELLO" in output
    assert b"\x1b[8;10HAVO-8 OK" in output
    assert output.count(b"\x1b[?1049l") == 1, "exit() must restore the alternate screen"

    # The monitor CLS command emits ANSI clear-screen and cursor-home controls.
    cpu = CPU(firmware, b"CLS\r")
    status = cpu.run(0x1000, max_steps=100_000_000, stop_on_idle=True)
    assert status == "IDLE"
    assert b"\x1b[2J\x1b[H" in bytes(cpu.output)
    assert b"CLS" in bytes(cpu.output), "CLS command characters must be echoed"

    # Extra characters after CLS are drained silently until Enter; they must
    # not be echoed repeatedly or leave the monitor stuck in the C dispatcher.
    cpu = CPU(firmware, b"CLSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSSS\r")
    status = cpu.run(0x1000, max_steps=100_000, stop_on_idle=True)
    assert status == "IDLE"
    output = bytes(cpu.output)
    assert output.count(b"\x1b[2J\x1b[H") == 1
    assert output.endswith(b"> ")
    assert output.count(b"CLS") == 1

    # C remains the short COPY command when the next character is not L.
    cpu = CPU(firmware, b"C 3000 8000 01\r")
    status = cpu.run(0x1000, max_steps=100_000_000, stop_on_idle=True)
    assert status == "IDLE"
    assert cpu.m[0x8000] == firmware[0x3000]
    assert b"COPY OK" in bytes(cpu.output)

    print("PASS: ANSI screen enter/clear/home, cursor positioning and print_at")
    print("PASS: getkey() receives a raw byte without requiring Enter")
    print("PASS: exit() restores cursor and alternate screen automatically")
    print("PASS: Monitor Plus CLS command")


if __name__ == "__main__":
    main()