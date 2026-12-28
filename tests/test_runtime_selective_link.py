from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from comp import read_hex
from emu import CPU


def compile_program(tmp: Path, stem: str, source: Path):
    out = tmp / f'{stem}.hex'
    asm = tmp / f'{stem}_asm'
    proc = subprocess.run(
        [sys.executable, str(ROOT / 'comp.py'), '--progfile', str(source),
         '--output', str(out), '--asm-dir', str(asm)],
        capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    runtime_src = (asm / 'shared_runtime_v013.asm').read_text(encoding='utf-8')
    runtime_hex = read_hex(asm / 'shared_runtime_v013.hex')
    return out, asm, runtime_src, runtime_hex, proc.stdout


def compile_programs(tmp: Path, stem: str, sources):
    out = tmp / f'{stem}.hex'
    asm = tmp / f'{stem}_asm'
    proc = subprocess.run(
        [sys.executable, str(ROOT / 'comp.py'), '--progfile', *[str(p) for p in sources],
         '--output', str(out), '--asm-dir', str(asm)],
        capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return out, asm, proc.stdout


def main():
    examples = ROOT / 'examples'
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)

        hello_hex, _hello_asm, hello_src, hello_runtime, hello_log = compile_program(
            td, 'hello', examples / 'hello.prog')
        assert not hello_runtime
        assert not hello_src.strip()
        assert 'OPTIONAL_RUNTIME: none' in hello_log

        arrays_hex, arrays_asm, arrays_src, arrays_runtime, _ = compile_program(
            td, 'arrays', examples / 'dynamic_arrays_v013.prog')
        assert 'AVO_ARRAY_ADDR:' in arrays_src
        assert 'AVO_SIN:' not in arrays_src and 'AVO_COS:' not in arrays_src
        assert 'AVO_QMUL:' not in arrays_src and 'AVO_QDIV:' not in arrays_src
        assert 'AVO_I32_DIVMOD:' not in arrays_src and 'AVO_HEAP_ALLOC:' not in arrays_src
        assert any(0x7500 <= a < 0x7600 for a in arrays_runtime)
        assert not any(0x5000 <= a < 0x6000 for a in arrays_runtime)
        arr_cpu = CPU(read_hex(arrays_hex))
        assert arr_cpu.run(0x3000, stop=0x1126, max_steps=100_000_000) == 'STOP'
        assert arr_cpu.m[0x9200:0x9204] == [11, 123, 234, 77]

        heap_hex, _heap_asm, heap_src, heap_runtime, _ = compile_program(
            td, 'heap', examples / 'heap_demo.prog')
        assert 'AVO_HEAP_ALLOC' in heap_src
        assert 'AVO_QMUL:' not in heap_src and 'AVO_QDIV:' not in heap_src
        assert 'AVO_SIN:' not in heap_src and 'AVO_ATAN:' not in heap_src
        assert 'AVO_I32_DIVMOD:' not in heap_src
        assert heap_runtime

        math_hex, _math_asm, math_src, math_runtime, _ = compile_program(
            td, 'math', examples / 'math_v013_demo.prog')
        for required in ('AVO_SIN:', 'AVO_QMUL:', 'AVO_QDIV:', 'AVO_ATAN:',
                         'AVO_ATAN2:', 'AVO_LOG:', 'AVO_EXP:', 'AVO_POW:'):
            assert required in math_src, required
        assert 'AVO_SQRT:' not in math_src
        assert 'AVO_I32_DIVMOD:' not in math_src
        math_cpu = CPU(read_hex(math_hex), b'DIR\rRUN MATHV013\r')
        assert math_cpu.run(0x1000, max_steps=100_000_000, stop_on_idle=True) == 'IDLE'
        output = bytes(math_cpu.output).decode('ascii', 'replace')
        for expected in ('atan(1) = 0.78', 'atan2(1,-1) = 2.35',
                         'tan(0.5) = 0.54', 'log(2) = 0.69',
                         'exp(1) = 2.71', 'pow(1.5,2.5) = 2.71',
                         'math status = 2'):
            assert expected in output, output

        multi_hex, _multi_asm, _multi_log = compile_programs(
            td, 'math_hello', [examples / 'math_v013_demo.prog', examples / 'hello.prog'])
        multi_cpu = CPU(read_hex(multi_hex), b'DIR\rRUN MATHV013\rRUN HELLO\r')
        assert multi_cpu.run(0x1000, max_steps=150_000_000, stop_on_idle=True) == 'IDLE'
        multi_output = bytes(multi_cpu.output).decode('ascii', 'replace')
        assert 'atan(1) = 0.78' in multi_output and 'math status = 2' in multi_output
        assert 'HELLO FROM AVO LANG' in multi_output and 'LOOP FINISHED' in multi_output

    print('PASS: trivial program links no shared runtime')
    print('PASS: dynamic-array program links only constants and ARRAY_ADDR helper')
    print('PASS: heap program links allocator without unrelated math runtimes')
    print('PASS: math demo links requested math functions and omits unused sqrt/int32 division')
    print('PASS: selectively linked math program executes through Monitor Plus DIR/RUN')
    print('PASS: math + HELLO share one optimized ROM image and execute sequentially')


if __name__ == '__main__':
    main()