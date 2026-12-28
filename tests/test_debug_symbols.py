#!/usr/bin/env python3
"""Compiler-generated source symbol maps for future AVO-8 debugger commands."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from comp import read_hex
from emu import CPU


def compile_sources(tmp: Path, sources):
    paths = []
    for index, (filename, source) in enumerate(sources):
        path = tmp / filename
        path.write_text(source, encoding='utf-8')
        paths.append(str(path))
    output = tmp / 'firmware.hex'
    asm_dir = tmp / 'asm'
    proc = subprocess.run(
        [sys.executable, str(ROOT / 'comp.py'), '--progfile', *paths,
         '--output', str(output), '--asm-dir', str(asm_dir)],
        capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return output, tmp / 'debug_symbols.json', tmp / 'debug_symbols.map', proc.stdout


def symbol(program, scope, name):
    found = [item for item in program['symbols']
             if item['scope'] == scope and item['name'] == name]
    assert len(found) == 1, (scope, name, found)
    return found[0]


def main():
    source = '''PROGNAME = "SYMBOLS"
class Pair:
    left: byte
    right: int16

counter: byte = 0
result: int16 = 0
samples: array[uint16, 4]
pair: Pair

def twice(result: int16) -> int16:
    local_value: int16 = 0
    local_value = result + result
    return local_value

counter = 7
result = twice(21)
samples[2] = 0x1234
pair.left = counter
pair.right = result
write16(0x9200, result)
exit()
'''
    hello = '''PROGNAME = "HELLO2"
flag: byte = 1
println("hello")
exit()
'''
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        output, symbols_json, symbols_map, log = compile_sources(
            td, [('symbols.prog', source), ('hello.prog', hello)])
        payload = json.loads(symbols_json.read_text(encoding='utf-8'))
        assert payload['format'] == 'avo-lang-debug-symbols'
        assert payload['version'] == 1
        assert [p['name'] for p in payload['programs']] == ['SYMBOLS', 'HELLO2']
        prog = payload['programs'][0]

        result = symbol(prog, 'global', 'result')
        assert result['type'] == 'int16' and result['address'] == 0x8001
        assert result['size_bytes'] == 2
        array = symbol(prog, 'global', 'samples')
        assert array['kind'] == 'array'
        assert array['type'] == 'uint16'
        assert array['count'] == 4 and array['element_size'] == 2
        assert array['size_bytes'] == 8
        assert symbol(prog, 'global', 'pair.left')['type'] == 'byte'
        assert symbol(prog, 'global', 'pair.right')['type'] == 'int16'
        assert symbol(prog, 'twice', 'result')['kind'] == 'parameter'
        assert symbol(prog, 'global', 'result')['address'] != symbol(prog, 'twice', 'result')['address']
        assert symbol(prog, 'twice', 'local_value')['kind'] == 'local'
        assert symbol(prog, 'twice', '$return')['kind'] == 'return'
        assert payload['programs'][1]['rom'] > prog['rom']
        assert symbol(payload['programs'][1], 'global', 'flag')['address'] == 0x8000

        text_map = symbols_map.read_text(encoding='utf-8')
        assert 'PROGRAM SYMBOLS' in text_map
        assert 'samples' in text_map and '[4]' in text_map
        assert 'twice' in text_map and 'local_value' in text_map
        assert 'PROGRAM HELLO2' in text_map

        cpu = CPU(read_hex(output))
        assert cpu.run(0x3000, stop=0x1126, max_steps=20_000_000) == 'STOP'
        assert cpu.m[0x9200:0x9202] == [42, 0]

    recursive = '''PROGNAME = "RECURSYM"
def fib(n: byte) -> byte:
    local_value: byte = 0
    if n < 2:
        return n
    return fib(n - 1) + fib(n - 2)

result: byte = 0
result = fib(6)
exit()
'''
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        _output, symbols_json, _symbols_map, _log = compile_sources(
            td, [('recursive.prog', recursive)])
        payload = json.loads(symbols_json.read_text(encoding='utf-8'))
        prog = payload['programs'][0]
        scopes = {item['scope'] for item in prog['symbols'] if item['name'] == 'local_value'}
        assert 'fib@depth0' in scopes
        assert any(scope.startswith('fib@depth') for scope in scopes)
        addresses = {item['address'] for item in prog['symbols']
                     if item['name'] == 'local_value'}
        assert len(addresses) == len(scopes), (addresses, scopes)

    print('PASS: symbol JSON/map includes globals, typed arrays, and structure fields')
    print('PASS: non-recursive function parameters, locals, and return slots are mapped')
    print('PASS: recursive symbols are mapped per depth-specialized SRAM frame')
    print('PASS: symbol generation does not change compiled program execution')


if __name__ == '__main__':
    main()