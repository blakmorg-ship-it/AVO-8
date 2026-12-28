#!/usr/bin/env python3
"""Socket-level tests for the host-side AVO debugger client."""
from __future__ import annotations

import json
import socket
import threading
import tempfile
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from avo_debugger import AvoDebugger, MonitorConnection, parse_read_response
from comp import read_hex
from emu import CPU


class FakeMonitor:
    def __init__(self, memory: dict[int, int]):
        self.memory = memory
        self.commands: list[str] = []
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(1)
        self.host, self.port = self.server.getsockname()
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        conn, _ = self.server.accept()
        with conn:
            # IAC WILL ECHO — client must decline the option, then consume banner.
            conn.sendall(bytes((255, 251, 1)) + b"TELNET MONITOR PLUS\r\n> ")
            pending = bytearray()
            while True:
                data = conn.recv(4096)
                if not data:
                    break
                pending.extend(data)
                while b"\r" in pending:
                    raw, _, rest = pending.partition(b"\r")
                    pending = bytearray(rest)
                    # Ignore the client's three-byte IAC DONT response.
                    raw = raw.replace(bytes((255, 254, 1)), b"")
                    command = raw.decode("ascii", "replace")
                    self.commands.append(command)
                    if command.upper().startswith("R "):
                        bits = command.split()
                        address = int(bits[1], 16)
                        count = int(bits[2], 10)
                        out = bytearray(command.encode("ascii") + b"\r\n")
                        read = 0
                        while read < count:
                            row_count = min(16, count - read)
                            out.extend(f"{address + read:04X}: ".encode("ascii"))
                            for offset in range(row_count):
                                out.extend(f"{self.memory.get(address + read + offset, 0):02X} ".encode("ascii"))
                            out.extend(b"\r\n")
                            read += row_count
                        out.extend(b"OK\r\n> ")
                    else:
                        out = command.encode("ascii") + b"\r\nOK\r\n> "
                    conn.sendall(out)
        self.server.close()


def main():
    sidecar = ROOT / "build/v013_debugger_demo/debug_symbols.json"
    payload = json.loads(sidecar.read_text(encoding="utf-8"))
    prog = payload["programs"][0]
    symbols = {item["name"]: item for item in prog["symbols"] if item["scope"] == "global"}
    memory: dict[int, int] = {}
    def put(address, data):
        for offset, value in enumerate(data):
            memory[address + offset] = value
    put(symbols["counter"]["address"], bytes([10]))
    put(symbols["result"]["address"], bytes([42, 0]))
    put(symbols["index"]["address"], bytes([3, 0]))
    put(symbols["samples"]["address"], bytes([0, 0, 0, 0, 0, 0, 0x34, 0x12, 0, 0, 0, 0, 0, 0, 0, 0]))
    put(symbols["meter.current"]["address"], bytes([42, 0]))
    put(symbols["meter.unit"]["address"], bytes([10]))
    put(0x8C00, bytes(range(120)))

    # Add a synthetic large byte array to verify >99-byte reads are split.
    payload["programs"][0]["symbols"].append({
        "scope": "global", "kind": "array", "name": "wide", "type": "byte",
        "address": 0x8C00, "element_size": 1, "count": 120, "size_bytes": 120,
    })
    temp_dir = tempfile.TemporaryDirectory()
    temp_sidecar = Path(temp_dir.name) / "debug_symbols.json"
    temp_sidecar.write_text(json.dumps(payload), encoding="utf-8")

    server = FakeMonitor(memory)
    monitor = MonitorConnection(server.host, server.port, timeout=2.0)
    banner = monitor.connect()
    assert banner.endswith("> ")
    debugger = AvoDebugger(temp_sidecar, "DBGDEMO", monitor)
    try:
        counter = debugger.view_variable("counter")
        assert "counter (byte)" in counter and "10 (0x0A)" in counter
        result = debugger.view_variable("result")
        assert "result (int16)" in result and "42 (0x002A)" in result
        field = debugger.view_variable("meter.current")
        assert "meter.current (int16)" in field and "42 (0x002A)" in field
        array = debugger.view_array("samples", 0, 8)
        assert "samples[3] = 4660 (0x1234)" in array
        assert "samples[7] = 0 (0x0000)" in array
        wide = debugger._read_exact(0x8C00, 120)
        assert wide == bytes(range(120))
        expected = [
            f"R {symbols['counter']['address']:04X} 01",
            f"R {symbols['result']['address']:04X} 02",
            f"R {symbols['meter.current']['address']:04X} 02",
            f"R {symbols['samples']['address']:04X} 16",
        ]
        assert server.commands[:4] == expected
        assert server.commands[4:6] == ["R 8C00 99", "R 8C63 21"]
        debugger.select_program("HELLO")
        assert debugger.program["name"] == "HELLO"
        debugger.select_program("DBGDEMO")
        assert monitor.command("DIR").endswith("> ")
    finally:
        monitor.close()
        temp_dir.cleanup()

    # Exercise the actual generated firmware and Monitor Plus READ handler.
    firmware = read_hex(ROOT / "build/v013_debugger_demo/firmware.hex")
    commands = (b"RUN DBGDEMO\rR 8A00 01\rR 8A01 02\r"
                b"R 8A05 16\rR 8A15 03\r")
    cpu = CPU(firmware, commands)
    assert cpu.run(0x1000, max_steps=150_000_000, stop_on_idle=True) == "IDLE"
    monitor_text = bytes(cpu.output).decode("ascii", "replace")
    assert "8A00: 0A" in monitor_text
    assert "8A01: 2A 00" in monitor_text
    assert "34 12" in monitor_text
    assert "8A15: 2A 00 0A" in monitor_text
    assert parse_read_response("\r\n8A05: 00 00 34 12 \r\nOK\r\n> ", 0x8A05, 4) == bytes([0, 0, 0x34, 0x12])
    assert AvoDebugger.decode_value("q8_8", bytes([0x01, 0x00])).startswith("0.00390625")
    assert AvoDebugger.decode_value("int32", bytes([0xFE, 0xFF, 0xFF, 0xFF])).startswith("-2 ")

    print("PASS: Telnet option negotiation and Monitor Plus prompt handling")
    print("PASS: V reads and decodes byte/int16/structure-field globals")
    print("PASS: A reads multi-row arrays through Monitor Plus R and splits reads above 99 bytes")
    print("PASS: monitor commands can be passed through by the host debugger")
    print("PASS: generated firmware RUN + Monitor Plus R output matches the debugger parser")
    print("PASS: Q8.8 and int32 values decode using AVO Lang widths")


if __name__ == "__main__":
    main()