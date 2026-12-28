"""Integration test for the combined extended-math ROM demonstration."""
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
        td = Path(td)
        output = td / "math_v013.hex"
        asm = td / "asm"
        proc = subprocess.run(
            [sys.executable, str(ROOT / "comp.py"), "--progfile",
             str(ROOT / "examples/math_v013_demo.prog"), "--output", str(output),
             "--asm-dir", str(asm)], capture_output=True, text=True, timeout=90)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        firmware = read_hex(output)
        map_text = (td / "programs.map").read_text(encoding="utf-8")
        assert "MATHV013" in map_text and "entry=0x3000 rom=0x3000" in map_text
        assert "atan/atan2" in proc.stdout and "log/exp" in proc.stdout and "POW_" in proc.stdout

        direct = CPU(firmware)
        assert direct.run(0x3000, stop=0x1126, max_steps=250_000_000) == "STOP"
        direct_text = bytes(direct.output).decode("ascii", "replace")
        for expected in (
            "AVO Lang v0.13 math demo",
            "atan(1) = 0.78",
            "atan2(1,-1) = 2.35",
            "tan(0.5) = 0.54",
            "log(2) = 0.69",
            "exp(1) = 2.71",
            "pow(1.5,2.5) = 2.71",
            "log(-1) = 0.00",
            "math status = 2",
        ):
            assert expected in direct_text, (expected, direct_text)

        monitor = CPU(firmware, b"DIR\rRUN MATHV013\r")
        assert monitor.run(0x1000, max_steps=250_000_000, stop_on_idle=True) == "IDLE"
        assert monitor.pc == 0x1126 and not monitor.rx
        monitor_text = bytes(monitor.output).decode("ascii", "replace")
        assert "MATHV013  ROM:3000" in monitor_text
        for expected in (
            "atan(1) = 0.78", "atan2(1,-1) = 2.35", "tan(0.5) = 0.54",
            "log(2) = 0.69", "exp(1) = 2.71", "pow(1.5,2.5) = 2.71",
            "math status = 2", "> ",
        ):
            assert expected in monitor_text, (expected, monitor_text)

    print("PASS: all six extended math functions linked into the MATHV013 ROM image")
    print("PASS: numeric results and log domain status validated through direct ROM execution")
    print("PASS: Monitor Plus DIR/RUN executes MATHV013 from ROM and returns to prompt")


if __name__ == "__main__":
    main()