#!/usr/bin/env python3
"""Host-side live variable/array viewer for AVO Lang v0.13 Monitor Plus.

The tool uses the existing Monitor Plus READ command; no monitor firmware or
AVO-8 SRAM changes are required. Python standard library only.
"""
from __future__ import annotations

import argparse
import json
import re
import socket
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

IAC = 255
WILL, WONT, DO, DONT, SB, SE = 251, 252, 253, 254, 250, 240


class DebuggerError(Exception):
    """Expected user-facing debugger error."""


class TelnetFilter:
    """Strip Telnet control sequences and decline remote option negotiation."""

    def __init__(self) -> None:
        self.state = "data"
        self.command: int | None = None

    def feed(self, data: bytes, sock: socket.socket) -> bytes:
        out = bytearray()
        for value in data:
            if self.state == "data":
                if value == IAC:
                    self.state = "iac"
                else:
                    out.append(value)
            elif self.state == "iac":
                if value == IAC:
                    out.append(IAC)
                    self.state = "data"
                elif value in (WILL, WONT, DO, DONT):
                    self.command = value
                    self.state = "option"
                elif value == SB:
                    self.state = "subnegotiation"
                else:
                    self.state = "data"
            elif self.state == "option":
                if self.command == WILL:
                    sock.sendall(bytes((IAC, DONT, value)))
                elif self.command == DO:
                    sock.sendall(bytes((IAC, WONT, value)))
                self.command = None
                self.state = "data"
            elif self.state == "subnegotiation":
                if value == IAC:
                    self.state = "subnegotiation_iac"
            elif self.state == "subnegotiation_iac":
                if value == SE:
                    self.state = "data"
                elif value != IAC:
                    self.state = "subnegotiation"
                else:
                    self.state = "subnegotiation"
        return bytes(out)


class MonitorConnection:
    """Synchronous one-command-at-a-time connection to Monitor Plus."""

    def __init__(self, host: str, port: int = 23, timeout: float = 4.0) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self.sock: socket.socket | None = None
        self.telnet = TelnetFilter()
        self.buffer = bytearray()

    def connect(self) -> str:
        try:
            self.sock = socket.create_connection((self.host, self.port), self.timeout)
            self.sock.settimeout(self.timeout)
            return self._receive_prompt()
        except OSError as exc:
            self.close()
            raise DebuggerError(f"Не удалось подключиться к {self.host}:{self.port}: {exc}") from exc

    def close(self) -> None:
        if self.sock is not None:
            try:
                self.sock.close()
            finally:
                self.sock = None

    def _receive_prompt(self) -> str:
        if self.sock is None:
            raise DebuggerError("Соединение с монитором не открыто")
        while True:
            if self.buffer.endswith(b"> "):
                result = bytes(self.buffer).decode("ascii", "replace")
                self.buffer.clear()
                return result
            try:
                raw = self.sock.recv(4096)
            except socket.timeout as exc:
                partial = bytes(self.buffer).decode("ascii", "replace")
                raise DebuggerError(
                    "Монитор не прислал приглашение '> '. "
                    f"Получено: {partial[-240:]!r}"
                ) from exc
            except OSError as exc:
                raise DebuggerError(f"Ошибка чтения соединения: {exc}") from exc
            if not raw:
                raise DebuggerError("Удалённая сторона закрыла соединение")
            self.buffer.extend(self.telnet.feed(raw, self.sock))
            if len(self.buffer) > 65536:
                raise DebuggerError("Ответ монитора слишком большой или приглашение не найдено")

    def command(self, command: str) -> str:
        if not command or "\r" in command or "\n" in command:
            raise DebuggerError("Команда должна быть одной непустой строкой")
        try:
            encoded = command.encode("ascii")
        except UnicodeEncodeError as exc:
            raise DebuggerError("Monitor Plus принимает только ASCII-команды") from exc
        if self.sock is None:
            raise DebuggerError("Соединение с монитором не открыто")
        try:
            self.sock.sendall(encoded + b"\r")
        except OSError as exc:
            raise DebuggerError(f"Ошибка отправки команды: {exc}") from exc
        return self._receive_prompt()

    def read_memory(self, address: int, count: int) -> bytes:
        """Read 1..99 bytes using Monitor Plus R (count is decimal)."""
        if not 0 <= address <= 0xFFFF:
            raise DebuggerError(f"Некорректный адрес SRAM: {address}")
        if not 1 <= count <= 99:
            raise DebuggerError("За один запрос R можно прочитать от 1 до 99 байтов")
        if address + count > 0x10000:
            raise DebuggerError("Запрос R выходит за пределы 16-битного адресного пространства")
        response = self.command(f"R {address:04X} {count:02d}")
        return parse_read_response(response, address, count)


def parse_read_response(response: str, address: int, count: int) -> bytes:
    """Extract the byte rows printed by Monitor Plus `R` (including 16-byte rows)."""
    values: list[int] = []
    expected = address
    end = address + count
    for line in response.splitlines():
        match = re.match(r"^\s*([0-9A-Fa-f]{4}):\s*(.*?)\s*$", line)
        if not match:
            continue
        row_address = int(match.group(1), 16)
        if not address <= row_address < end:
            continue
        row_values = re.findall(r"(?<![0-9A-Fa-f])[0-9A-Fa-f]{2}(?![0-9A-Fa-f])", match.group(2))
        if row_address != expected:
            raise DebuggerError(
                f"Неверный адрес строки R: получен {row_address:04X}, ожидался {expected:04X}"
            )
        for token in row_values:
            if expected >= end:
                break
            values.append(int(token, 16))
            expected += 1
    if len(values) != count:
        raise DebuggerError(
            f"Не удалось разобрать ответ R для {address:04X} ({count} байт). "
            f"Ответ монитора: {response.strip()!r}"
        )
    return bytes(values)


class AvoDebugger:
    def __init__(self, symbols_path: Path, program_name: str, monitor: MonitorConnection) -> None:
        try:
            payload = json.loads(symbols_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise DebuggerError(f"Не удалось прочитать {symbols_path}: {exc}") from exc
        if payload.get("format") != "avo-lang-debug-symbols" or payload.get("version") != 1:
            raise DebuggerError("Неподдерживаемый формат debug_symbols.json (ожидается версия 1)")
        programs = payload.get("programs")
        if not isinstance(programs, list) or not programs:
            raise DebuggerError("В debug_symbols.json нет программ")
        self.programs = programs
        self.monitor = monitor
        self.select_program(program_name)

    def select_program(self, program_name: str) -> None:
        matches = [p for p in self.programs if p.get("name", "").upper() == program_name.upper()]
        if len(matches) != 1:
            names = ", ".join(p.get("name", "?") for p in self.programs)
            raise DebuggerError(f"Программа {program_name!r} не найдена. Доступны: {names}")
        self.program = matches[0]
        self.globals = [
            s for s in self.program.get("symbols", [])
            if s.get("scope") == "global" and s.get("kind") in ("global", "field", "array")
        ]

    def find_global(self, name: str) -> dict[str, Any]:
        matches = [s for s in self.globals if s.get("name", "").casefold() == name.casefold()]
        if not matches:
            available = ", ".join(s.get("name", "?") for s in self.globals)
            raise DebuggerError(f"Глобальный символ {name!r} не найден. Доступны: {available}")
        if len(matches) > 1:
            raise DebuggerError(f"Имя {name!r} неоднозначно; используй полное имя поля")
        return matches[0]

    def _read_exact(self, address: int, count: int) -> bytes:
        result = bytearray()
        while len(result) < count:
            chunk_size = min(99, count - len(result))
            result.extend(self.monitor.read_memory(address + len(result), chunk_size))
        return bytes(result)

    @staticmethod
    def decode_value(vartype: str, raw: bytes) -> str:
        unsigned = int.from_bytes(raw, "little", signed=False)
        if vartype == "byte":
            return f"{unsigned} (0x{unsigned:02X})"
        if vartype == "uint16":
            return f"{unsigned} (0x{unsigned:04X})"
        if vartype == "int16":
            value = int.from_bytes(raw, "little", signed=True)
            return f"{value} (0x{unsigned:04X})"
        if vartype == "int32":
            value = int.from_bytes(raw, "little", signed=True)
            return f"{value} (0x{unsigned:08X})"
        if vartype == "q8_8":
            value = Decimal(int.from_bytes(raw, "little", signed=True)) / Decimal(256)
            rendered = format(value, ".8f").rstrip("0").rstrip(".")
            return f"{rendered} (raw=0x{unsigned:04X})"
        if vartype == "string":
            pointer = unsigned
            return "NULL (0x0000)" if pointer == 0 else f"descriptor -> 0x{pointer:04X}"
        return "0x" + raw[::-1].hex().upper()

    def view_variable(self, name: str) -> str:
        symbol = self.find_global(name)
        if symbol.get("kind") == "array":
            raise DebuggerError(f"{name} — массив; используй A {name}")
        size = int(symbol["size_bytes"])
        raw = self._read_exact(int(symbol["address"]), size)
        return (
            f"{symbol['name']} ({symbol['type']}) @0x{int(symbol['address']):04X} = "
            f"{self.decode_value(symbol['type'], raw)} [bytes: {raw.hex(' ').upper()}]"
        )

    def view_array(self, name: str, start: int = 0, count: int | None = None) -> str:
        symbol = self.find_global(name)
        if symbol.get("kind") != "array":
            raise DebuggerError(f"{name} не является массивом; используй V {name}")
        total = int(symbol["count"])
        element_size = int(symbol["element_size"])
        if count is None:
            count = min(16, max(0, total - start))
        if start < 0 or start >= total:
            raise DebuggerError(f"Начальный индекс должен быть в диапазоне 0..{total - 1}")
        if count < 1 or start + count > total:
            raise DebuggerError(f"Количество элементов выходит за границы массива ({total} элементов)")
        raw = self._read_exact(int(symbol["address"]) + start * element_size, count * element_size)
        lines = [
            f"{symbol['name']} ({symbol['type']}[{total}]) @0x{int(symbol['address']):04X}; "
            f"показаны [{start}..{start + count - 1}]"
        ]
        for offset in range(count):
            chunk = raw[offset * element_size:(offset + 1) * element_size]
            index = start + offset
            lines.append(f"  {symbol['name']}[{index}] = {self.decode_value(symbol['type'], chunk)}")
        return "\n".join(lines)

    def list_globals(self) -> str:
        lines = [f"Глобальные символы программы {self.program['name']}:"]
        for symbol in self.globals:
            extent = f"[{symbol['count']}]" if symbol.get("kind") == "array" else ""
            lines.append(
                f"  {symbol['name']}{extent:<6} {symbol['type']:<7} "
                f"0x{int(symbol['address']):04X} ({int(symbol['size_bytes'])} байт)"
            )
        return "\n".join(lines)


def _parse_index(value: str) -> int:
    try:
        return int(value, 0) if value.lower().startswith("0x") else int(value, 10)
    except ValueError as exc:
        raise DebuggerError(f"Некорректное число: {value!r} (используй десятичное или 0xHEX)") from exc


def run_repl(debugger: AvoDebugger, initial_text: str) -> int:
    if initial_text.strip():
        print(initial_text, end="" if initial_text.endswith("> ") else "\n")
    print(f"\nAVO Debugger подключён. Выбранная программа: {debugger.program['name']}.")
    print("Команды: V имя | A массив [начало [количество]] | LIST | USE программа | HELP | EXIT")
    print("Обычные команды монитора (например, RUN DBGDEMO, DIR, R ...) отправляются напрямую.")
    while True:
        try:
            line = input("avo> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not line:
            continue
        parts = line.split()
        command = parts[0].upper()
        try:
            if command in ("EXIT", "QUIT"):
                return 0
            if command == "HELP":
                print("V name                 — прочитать глобальную переменную/поле")
                print("A name [start [count]] — прочитать элементы массива (по умолчанию до 16)")
                print("LIST                   — список глобальных символов выбранной программы")
                print("USE NAME               — выбрать карту другой программы из этой сборки")
                print("RUN NAME / DIR / R ... — команды Monitor Plus передаются монитору")
                print("EXIT                   — отключиться")
                continue
            if command == "LIST":
                print(debugger.list_globals())
                continue
            if command == "USE":
                if len(parts) != 2:
                    raise DebuggerError("Использование: USE имя_программы")
                debugger.select_program(parts[1])
                print(f"Выбраны символы программы {debugger.program['name']}. "
                      "Убедись, что именно она последней запускалась командой RUN.")
                continue
            if command == "V":
                if len(parts) != 2:
                    raise DebuggerError("Использование: V имя")
                print(debugger.view_variable(parts[1]))
                continue
            if command == "A":
                if len(parts) not in (2, 3, 4):
                    raise DebuggerError("Использование: A имя_массива [начальный_индекс [количество]]")
                start = _parse_index(parts[2]) if len(parts) >= 3 else 0
                count = _parse_index(parts[3]) if len(parts) == 4 else None
                print(debugger.view_array(parts[1], start, count))
                continue
            response = debugger.monitor.command(line)
            print(response, end="" if response.endswith("> ") else "\n")
        except DebuggerError as exc:
            print(f"Ошибка: {exc}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Просмотр глобальных переменных и массивов AVO Lang через Monitor Plus R"
    )
    parser.add_argument("--host", required=True, help="IP-адрес или имя Telnet-сервера Monitor Plus")
    parser.add_argument("--port", type=int, default=23, help="TCP-порт (по умолчанию 23)")
    parser.add_argument("--symbols", type=Path, default=Path("debug_symbols.json"), help="путь к debug_symbols.json")
    parser.add_argument("--program", help="имя программы из sidecar-файла; по умолчанию первая программа")
    parser.add_argument("--timeout", type=float, default=4.0, help="таймаут чтения в секундах")
    args = parser.parse_args(argv)

    try:
        payload = json.loads(args.symbols.read_text(encoding="utf-8"))
        first_name = payload["programs"][0]["name"]
        selected = args.program or first_name
        monitor = MonitorConnection(args.host, args.port, args.timeout)
        try:
            initial = monitor.connect()
            debugger = AvoDebugger(args.symbols, selected, monitor)
            return run_repl(debugger, initial)
        finally:
            monitor.close()
    except (OSError, KeyError, IndexError, json.JSONDecodeError, DebuggerError) as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())