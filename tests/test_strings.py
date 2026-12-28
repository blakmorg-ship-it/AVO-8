"""Execution tests for AVO Lang v0.13 ROM literals and mutable heap strings."""
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from comp import read_hex
from emu import CPU


def build(source: str, root: Path, filename='strings.prog', extra=()):
    prog = root / filename
    output = root / 'firmware.hex'
    asm = root / 'asm'
    prog.write_text(source, encoding='utf-8')
    proc = subprocess.run(
        [sys.executable, str(ROOT / 'comp.py'), '--progfile', *map(str, extra), str(prog),
         '--output', str(output), '--asm-dir', str(asm)],
        capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return read_hex(output), output, proc.stdout


def run_direct(firmware, max_steps=120_000_000):
    cpu = CPU(firmware)
    status = cpu.run(0x3000, stop=0x1126, max_steps=max_steps)
    assert status == 'STOP', status
    return cpu


def main():
    # ROM-only literals: no heap arena is reserved for strlen/strcmp/print.
    rom_only = '''PROGNAME = "STRROM"
less: int16 = 0
greater: int16 = 0
length: uint16 = 0
less = strcmp("ABC", "ABD")
greater = strcmp("ABD", "ABC")
length = strlen("HELLO")
println("ROM literal")
write16(0x9200, less)
write16(0x9202, greater)
write16(0x9204, length)
exit()
'''
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        firmware, _out, report = build(rom_only, td, 'rom.prog')
        cpu = run_direct(firmware)
        assert bytes(cpu.output) == b'ROM literal\r\n> ', bytes(cpu.output)
        assert cpu.m[0x9200:0x9206] == [0xFF, 0xFF, 1, 0, 5, 0]
        map_text = (td / 'programs.map').read_text(encoding='utf-8')
        assert 'heap=OFF' in map_text, map_text

    # Mutable strings: initial literals, append/copy/compare, self-aliasing,
    # explicit free and printing an empty descriptor.
    mutable = '''PROGNAME = "STRMUT"
name: string = "AVO"
message: string = "Hello"
length: uint16 = 0
cmp: int16 = 0
message = strcat(message, " ")
message = strcat(message, name)
length = strlen(message)
cmp = strcmp(message, "Hello AVO")
write16(0x9200, length)
write16(0x9202, cmp)
println(message)
message = strcpy(message, "Reset")
println(message)
message = strcat(message, message)
println(message)
free(name)
println(name)
write8(0x9204, read8(0x93EC))
exit()
'''
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        firmware, _out, report = build(mutable, td, 'mutable.prog')
        cpu = run_direct(firmware)
        assert bytes(cpu.output) == b'Hello AVO\r\nReset\r\nResetReset\r\n\r\n> ', bytes(cpu.output)
        assert cpu.m[0x9200:0x9205] == [9, 0, 0, 0, 0]
        assert cpu.m[0x93EC] == 0

    # Dynamic character indexing with a 16-bit index, write/read and bounds guard.
    indexed = '''PROGNAME = "STRIDX"
s: string = "ABC"
i: uint16 = 1
negative: int16 = -1
ch: byte = 0
ch = s[i]
write8(0x9200, ch)
s[i] = 'z'
ch = s[i]
write8(0x9201, ch)
ch = s[99]
write8(0x9202, ch)
write8(0x9203, read8(0x93ED))
ch = s[negative]
write8(0x9204, ch)
s[99] = 'q'
s[negative] = 'x'
write8(0x9205, read8(0x93ED))
println(s)
exit()
'''
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        firmware, _out, _report = build(indexed, td, 'index.prog')
        cpu = run_direct(firmware)
        assert cpu.m[0x9200:0x9206] == [ord('B'), ord('z'), 0, 1, 0, 1]
        assert bytes(cpu.output) == b'AzC\r\n> ', bytes(cpu.output)

    # Long literal is kept in ROM and copied with the shared runtime; 16-bit
    # length is checked beyond the old 255-element/index limit.
    long_literal = 'A' * 300
    long_source = ('PROGNAME = "STRLONG"\ns: string = "' + long_literal + '"\n'
                   'length: uint16 = 0\nlength = strlen(s)\nwrite16(0x9200, length)\nexit()\n')
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        firmware, _out, _report = build(long_source, td, 'long.prog')
        cpu = run_direct(firmware, max_steps=150_000_000)
        assert cpu.m[0x9200:0x9202] == [300 & 0xFF, 300 >> 8]
        assert cpu.m[0x93EC] == 0

    # Out-of-memory during strcat must preserve the previous string descriptor
    # and contents. The large raw allocation deliberately leaves <20 bytes.
    oom = '''PROGNAME = "STROOM"
s: string = "original"
p: uint16 = 0
status: byte = 0
p = alloc(4025)
status = read8(0x93EC)
write8(0x9200, status)
strcat(s, " appended")
status = read8(0x93EC)
write8(0x9201, status)
println(s)
exit()
'''
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        firmware, _out, _report = build(oom, td, 'oom.prog')
        cpu = run_direct(firmware)
        assert cpu.m[0x9200:0x9202] == [0, 1]
        assert bytes(cpu.output) == b'original\r\n> ', bytes(cpu.output)

    # Empty/uninitialized destination and read-only string parameters.
    func_source = '''PROGNAME = "STRFUNC"
def show_length(text: string) -> uint16:
    print(text)
    return strlen(text)
empty: string
empty = "AB"
strcat(empty, "CD")
length: uint16 = 0
length = show_length(empty)
write16(0x9200, length)
exit()
'''
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        firmware, _out, _report = build(func_source, td, 'func.prog')
        cpu = run_direct(firmware)
        assert cpu.m[0x9200:0x9202] == [4, 0]
        assert bytes(cpu.output) == b'ABCD> ', bytes(cpu.output)

    # Assigning another mutable string copies its contents rather than aliasing
    # the source descriptor; later mutation of the source must not affect target.
    assignment = '''PROGNAME = "STRASSIGN"
source: string = "source"
target: string = "target"
target = source
source[0] = 'S'
println(target)
println(source)
exit()
'''
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        firmware, _out, _report = build(assignment, td, 'assignment.prog')
        cpu = run_direct(firmware)
        assert bytes(cpu.output) == b'source\r\nSource\r\n> ', bytes(cpu.output)

    # A corrupted nonzero descriptor is checked before dereference/rebuild.
    # The operation reports invalid-pointer status 2 and does not execute data.
    invalid_descriptor = '''PROGNAME = "STRBADPTR"
s: string = "original"
desc: uint16 = 0
desc = address_of(s)
write_ptr(desc, 0x34)
write_ptr(desc + 1, 0x12)
strcat(s, "A")
write8(0x9200, read8(0x93EC))
exit()
'''
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        firmware, _out, _report = build(invalid_descriptor, td, 'badptr.prog')
        cpu = run_direct(firmware)
        assert cpu.m[0x9200] == 2, cpu.m[0x9200]

    # ROM-only strings do not silently become heap objects when passed to
    # functions; unsupported ownership transfer is rejected at compile time.
    bad_sources = [
        'PROGNAME = "STRBADUTF"\ns: string = "Привет"\n',
        r'PROGNAME = "STRBADNUL"\ns: string = "A\x00B"\n',
        'PROGNAME = "STRBADARG"\ndef f(s: string) -> uint16:\n    return strlen(s)\nx: uint16 = 0\nx = f("abc")\n',
        'PROGNAME = "STRBADRET"\ndef f() -> string:\n    return "abc"\n',
        'PROGNAME = "STRBADFIELD"\nclass Item:\n    name: string\nitem: Item\n',
        'PROGNAME = "STRBADARRAY"\nitems: array[string, 2]\n',
        'PROGNAME = "STRBADEQ"\ns: string = "a"\nif s == "a":\n    println(1)\n',
        'PROGNAME = "STRBADPARAMWRITE"\ndef f(s: string) -> byte:\n    s[0] = "x"\n    return 0\n',
        'PROGNAME = "STRBADPARAMFREE"\ndef f(s: string) -> byte:\n    free(s)\n    return 0\n',
    ]
    for i, bad in enumerate(bad_sources):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            src = td / f'bad{i}.prog'
            out = td / 'bad.hex'
            src.write_text(bad, encoding='utf-8')
            proc = subprocess.run(
                [sys.executable, str(ROOT / 'comp.py'), '--progfile', str(src),
                 '--output', str(out), '--asm-dir', str(td / 'asm')],
                capture_output=True, text=True,
            )
            assert proc.returncode != 0, proc.stdout

    # Verify a string-enabled program and a no-heap program coexist in one
    # firmware image and are independently RUN-able from the monitor.
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        string_prog = td / 'strings.prog'
        hello_prog = td / 'hello.prog'
        string_prog.write_text('''PROGNAME = "STRLINK"\ns: string = "linked"\nprintln(s)\nexit()\n''', encoding='utf-8')
        hello_prog.write_text('''PROGNAME = "HELLO"\nx: byte = 7\nprintln(x)\nexit()\n''', encoding='utf-8')
        output = td / 'firmware.hex'
        proc = subprocess.run(
            [sys.executable, str(ROOT / 'comp.py'), '--progfile', str(string_prog), str(hello_prog),
             '--output', str(output), '--asm-dir', str(td / 'asm')],
            capture_output=True, text=True,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        firmware = read_hex(output)
        map_text = (td / 'programs.map').read_text(encoding='utf-8')
        hello_row = next(line for line in map_text.splitlines() if line.startswith('HELLO '))
        assert 'heap=OFF' in hello_row, hello_row
        monitor = CPU(firmware, b'DIR\rRUN STRLINK\rRUN HELLO\r')
        assert monitor.run(0x1000, max_steps=120_000_000, stop_on_idle=True) == 'IDLE'
        text = bytes(monitor.output).decode('ascii', 'replace')
        assert 'linked' in text and '7' in text, text

    print('PASS: ROM string literals, strlen/strcmp and heap=OFF for ROM-only operations')
    print('PASS: mutable strings, strcpy/strcat, alias-safe copy, free and empty strings')
    print('PASS: 16-bit dynamic character indexing, mutation and out-of-range guards')
    print('PASS: 300-byte strings, OOM preservation, uninitialized strings and read-only function parameters')
    print('PASS: string assignment copies, corrupted descriptors are rejected, unsupported UTF-8/NUL/struct/array/ROM argument/string return are diagnosed')
    print('PASS: mixed string/no-heap programs link and run through Monitor Plus DIR/RUN')


if __name__ == '__main__':
    main()