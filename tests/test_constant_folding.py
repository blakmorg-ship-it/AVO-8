from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from comp import read_hex
from emu import CPU


def compile_source(tmp: Path, name: str, source: str):
    tmp.mkdir(parents=True, exist_ok=True)
    src = tmp / f'{name}.prog'
    out = tmp / f'{name}.hex'
    asm = tmp / f'{name}_asm'
    src.write_text(source, encoding='utf-8')
    proc = subprocess.run(
        [sys.executable, str(ROOT / 'comp.py'), '--progfile', str(src),
         '--output', str(out), '--asm-dir', str(asm)],
        capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    map_text = (tmp / 'programs.map').read_text(encoding='utf-8')
    match = re.search(rf'^{name.upper()}\s+entry=.*?size=0x([0-9A-F]+)', map_text, re.M)
    assert match, map_text
    return out, asm, int(match.group(1), 16)


def main():
    folded = '''PROGNAME = "CFOLD"
b0: byte = 255 + 1
b1: byte = ~0x55
b2: byte = (0x0F << 2) | 3
u0: uint16 = 65535 + 1
u1: uint16 = (1 << 12) | 0x25
s0: int16 = 32767 + 1
s1: int16 = -8 >> 1
w0: int32 = 2147483647 + 1
w1: int32 = ~0
write8(0x9200,b0)
write8(0x9201,b1)
write8(0x9202,b2)
write16(0x9203,u0)
write16(0x9205,u1)
write16(0x9207,s0)
write16(0x9209,s1)
write32(0x920B,w0)
write32(0x920F,w1)
exit()
'''
    dynamic = '''PROGNAME = "DYNEXPR"
a: byte = 255
b: byte = 1
r: byte = 0
r = a + b
write8(0x9200,r)
exit()
'''
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        folded_hex, folded_asm_dir, _folded_size = compile_source(td / 'folded_values', 'cfold', folded)
        dynamic_hex, _dynamic_asm_dir, _dynamic_size = compile_source(td / 'dynamic_values', 'dynexpr', dynamic)

        folded_size_source = '''PROGNAME = "FOLDSIZE"\nr: byte = 255 + 1\nwrite8(0x9200,r)\nexit()\n'''
        dynamic_size_source = '''PROGNAME = "DYNSIZE"\na: byte = 255\nb: byte = 1\nr: byte = 0\nr = a + b\nwrite8(0x9200,r)\nexit()\n'''
        _fold_size_hex, _fold_size_asm, folded_size = compile_source(td / 'fold_size', 'foldsize', folded_size_source)
        _dyn_size_hex, _dyn_size_asm, dynamic_size = compile_source(td / 'dyn_size', 'dynsize', dynamic_size_source)
        cpu = CPU(read_hex(folded_hex))
        assert cpu.run(0x3000, stop=0x1126, max_steps=20_000_000) == 'STOP'
        assert cpu.m[0x9200:0x9213] == [
            0x00, 0xAA, 0x3F,
            0x00, 0x00, 0x25, 0x10,
            0x00, 0x80, 0xFC, 0xFF,
            0x00, 0x00, 0x00, 0x80,
            0xFF, 0xFF, 0xFF, 0xFF,
        ], cpu.m[0x9200:0x9213]
        assert folded_size < dynamic_size, (folded_size, dynamic_size)
        runtime_hex = read_hex(folded_asm_dir / 'shared_runtime_v013.hex')
        assert not runtime_hex, 'constant-only program unexpectedly linked optional runtime'

    print('PASS: byte/int16/uint16/int32 constant arithmetic folds with modulo-width overflow')
    print('PASS: bitwise NOT, shifts and arithmetic right shift preserve signed semantics')
    print(f'PASS: folded ROM code is smaller ({folded_size:#06x} vs runtime expression {dynamic_size:#06x})')
    print('PASS: constant-only expressions do not pull in optional shared runtime')


if __name__ == '__main__':
    main()