from pathlib import Path
import subprocess
import sys
import tempfile
import re

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from comp import read_hex, peephole_optimize
from emu import CPU


def compile_source(tmp: Path, source: str, name='DCEOPT'):
    src = tmp / f'{name.lower()}.prog'
    out = tmp / f'{name.lower()}.hex'
    asm = tmp / f'{name.lower()}_asm'
    src.write_text(source, encoding='utf-8')
    proc = subprocess.run(
        [sys.executable, str(ROOT / 'comp.py'), '--progfile', str(src),
         '--output', str(out), '--asm-dir', str(asm)],
        capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return out, asm, (tmp / 'programs.map').read_text(encoding='utf-8'), proc.stdout


def main():
    source = '''PROGNAME = "DCEOPT"
def leaf(x: int16) -> int16:
    return x + 1

def used(x: int16) -> int16:
    return leaf(x) + 2

def unused_math(x: q8_8) -> q8_8:
    return sin(x)

def unused_heap(x: uint16) -> uint16:
    p: uint16 = 0
    p = alloc(x)
    free(p)
    return 0

def unused_recursive(n: byte) -> byte:
    return unused_recursive(n)

result: int16 = 0
result = used(40)
write16(0x9200, result)
exit()
'''
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        out, asm, map_text, log = compile_source(td, source)
        firmware = read_hex(out)
        cpu = CPU(firmware)
        assert cpu.run(0x3000, stop=0x1126, max_steps=30_000_000) == 'STOP'
        assert cpu.m[0x9200:0x9202] == [43, 0], cpu.m[0x9200:0x9202]

        program_asm = (asm / 'dceopt.asm').read_text(encoding='utf-8')
        assert 'USER_FUNC_LEAF:' in program_asm
        assert 'USER_FUNC_USED:' in program_asm
        assert 'USER_FUNC_UNUSED_MATH:' not in program_asm
        assert 'USER_FUNC_UNUSED_HEAP:' not in program_asm
        assert 'USER_FUNC_UNUSED_RECURSIVE:' not in program_asm
        runtime_src = (asm / 'shared_runtime_v013.asm').read_text(encoding='utf-8')
        assert 'AVO_SIN:' not in runtime_src
        assert 'AVO_HEAP_ALLOC:' not in runtime_src
        assert 'OPTIONAL_RUNTIME: none' in log
        assert 'stack_reserved=0000' in map_text
        assert 'heap=OFF' in map_text
        assert 'dce_removed=unused_heap,unused_math,unused_recursive' in map_text

    # Branch-to-next and overwritten-load rules. Absolute RAM/MMIO reads are
    # deliberately retained; only a preceding symbolic ROM load can be dropped.
    raw = [
        '    LDA ROM_A',
        '    LDA ROM_B',
        '    LDB ROM_C',
        '    LDB 8000',
        '    LDA 93EC',
        '    LDA ROM_D',
        '    JMP NEXT',
        'NEXT:',
        '    JMP FAR_TARGET',
        '    LDA DEAD_CONST',
        '    STA 8010',
        'FAR_TARGET:',
        '    JZ CONDITIONAL_NEXT',
        'CONDITIONAL_NEXT:',
        '    JN CONDITIONAL_NEXT2',
        'CONDITIONAL_NEXT2:',
        '    STA 9200',
    ]
    optimized, stats = peephole_optimize(raw)
    assert optimized == [
        '    LDA ROM_B',
        '    LDB 8000',
        '    LDA 93EC',
        '    LDA ROM_D',
        'NEXT:',
        '    JMP FAR_TARGET',
        'FAR_TARGET:',
        'CONDITIONAL_NEXT:',
        'CONDITIONAL_NEXT2:',
        '    STA 9200',
    ], optimized
    assert stats == {'jump_to_next': 1, 'conditional_to_next': 2,
                     'dead_fallthrough_instructions': 2, 'overwritten_load': 2}, stats

    # DCE must not hide semantic errors in unused acyclic or recursive bodies.
    bad_dead = '''PROGNAME = "BADDEAD"
def unused() -> byte:
    return missing_name
x: byte = 1
exit()
'''
    bad_dead_recursive = '''PROGNAME = "BADREC"
def unused(n: byte) -> byte:
    return unused(missing_name)
x: byte = 1
exit()
'''
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        src = td / 'bad_dead.prog'
        out = td / 'bad_dead.hex'
        src.write_text(bad_dead, encoding='utf-8')
        proc = subprocess.run(
            [sys.executable, str(ROOT / 'comp.py'), '--progfile', str(src),
             '--output', str(out), '--asm-dir', str(td / 'asm')],
            capture_output=True, text=True)
        assert proc.returncode != 0
        assert 'переменная' in proc.stderr and 'не объявлена' in proc.stderr, proc.stderr
        assert 'Traceback' not in proc.stderr, proc.stderr
        src.write_text(bad_dead_recursive, encoding='utf-8')
        proc = subprocess.run(
            [sys.executable, str(ROOT / 'comp.py'), '--progfile', str(src),
             '--output', str(out), '--asm-dir', str(td / 'asm_recursive')],
            capture_output=True, text=True)
        assert proc.returncode != 0
        assert 'переменная' in proc.stderr and 'не объявлена' in proc.stderr, proc.stderr
        assert 'Traceback' not in proc.stderr, proc.stderr

    print('PASS: unreachable user functions removed from ROM and RAM requirements')
    print('PASS: transitive reachable call graph preserves called functions and execution')
    print('PASS: dead recursive/heap/math functions do not reserve stack, heap, or optional runtime')
    print('PASS: peephole removes jump-to-next, dead fall-through blocks and overwritten immutable-ROM loads')
    print('PASS: unreachable acyclic and recursive function bodies are semantically validated before DCE')
    print('PASS: peephole retains absolute RAM/system reads and leaves stores intact')


if __name__ == '__main__':
    main()