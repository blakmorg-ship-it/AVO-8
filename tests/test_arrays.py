from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from comp import read_hex, CompileError, parse_program, Backend
from emu import CPU


def main():
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / 'arrays.hex'
        asm = Path(td) / 'asm'
        subprocess.run([
            sys.executable, str(ROOT / 'comp.py'),
            '--progfile', str(ROOT / 'examples/arrays.prog'),
            '--output', str(out), '--asm-dir', str(asm),
        ], check=True, capture_output=True, text=True)
        mem = read_hex(out)
        cpu = CPU(mem, b'RUN ARRTEST\r')
        status = cpu.run(0x1000, max_steps=150_000_000, stop_on_idle=True)
        assert status == 'IDLE' and cpu.pc == 0x1126
        assert bytes(cpu.m[0x9200:0x920A]) == bytes([10, 25, 30, 25, 0xD1, 0x0B, 0, 10, 0, 0xFE])
        # Program code remains in ROM; arrays and scalar variables live in RAM.
        assert cpu.m[0x3000] != 0
        assert cpu.m[0x8000] == 10  # per-program variables now occupy RAM from the first free address

    # Constant out-of-range indices are diagnosed at compile time.
    source = ROOT / 'examples/arrays.prog'
    name, tree = parse_program(source)
    backend = Backend(tree, name, 0x3000, 0x9400, {'AVO_ARRAY_ADDR': 0x7500}, 0x1126)
    backend.compile()

    bad = '''PROGNAME = "BADARR"\na: array[byte, 2]\nx: byte = a[2]\n'''
    import ast
    bad_tree = ast.parse(bad.split('\n', 1)[1])
    backend = Backend(bad_tree, 'BADARR', 0x3000, 0x9400, {'AVO_ARRAY_ADDR': 0x7500}, 0x1126)
    try:
        backend.compile()
    except CompileError as exc:
        assert 'вне границ массива' in str(exc)
    else:
        raise AssertionError('out-of-range constant index was not rejected')

    large = '''PROGNAME = "LARGEARR"\na: array[byte, 257]\ni: byte = 0\nx: byte = a[i]\n'''
    large_tree = ast.parse(large.split('\n', 1)[1])
    backend = Backend(large_tree, 'LARGEARR', 0x3000, 0x8000, {'AVO_ARRAY_ADDR': 0x7500}, 0x1126)
    backend.compile()
    assert backend.uses_indirect_array
    assert backend.array_lengths['a'] == 257

    print('PASS: byte and int16 arrays, zero initialization, dynamic indexing, arithmetic, ROM execution')
    print('PASS: constant array bounds are checked at compile time; dynamic arrays may exceed 256 elements')


if __name__ == '__main__':
    main()