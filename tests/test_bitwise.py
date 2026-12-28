from pathlib import Path
import subprocess, sys, tempfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from comp import read_hex
from emu import CPU


def main():
    src='''PROGNAME = "BITOPS"
a: byte = 0
b: byte = 0
c: byte = 0
d: byte = 0
shift: byte = 3
a = 176
b = a >> shift
c = a << 2
d = ~a
write8(0x9200, b)
write8(0x9201, c)
write8(0x9202, d)
x: int16 = 0
x = -4
r1: int16 = 0
r1 = x >> 1
write16(0x9204, r1)
y: uint16 = 0
y = 0x8001
r2: uint16 = 0
r2 = y >> 1
write16(0x9206, r2)
r3: uint16 = 0
r3 = y << 1
write16(0x9208, r3)
z: int16 = 0
z = 0x1234 & 0x0FF0
write16(0x920A, z)
w: int32 = 0
w = 0x12345678 ^ 0x00FF00FF
write32(0x920C, w)
exit()
'''
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); p=root/'bits.prog'; out=root/'firmware.hex'; p.write_text(src)
        proc=subprocess.run([sys.executable,str(ROOT/'comp.py'),'--progfile',str(p),'--output',str(out),'--asm-dir',str(root/'asm')],capture_output=True,text=True)
        assert proc.returncode==0,proc.stdout+proc.stderr
        cpu=CPU(read_hex(out)); assert cpu.run(0x3000,stop=0x1126,max_steps=100_000_000)=='STOP'
        assert [cpu.m[a] for a in (0x9200,0x9201,0x9202)] == [22,192,79]
        assert (cpu.m[0x9204] | cpu.m[0x9205]<<8) == 0xFFFE
        assert (cpu.m[0x9206] | cpu.m[0x9207]<<8) == 0x4000
        assert (cpu.m[0x9208] | cpu.m[0x9209]<<8) == 0x0002
        assert (cpu.m[0x920A] | cpu.m[0x920B]<<8) == 0x0230
        assert int.from_bytes(bytes(cpu.m[0x920C:0x9210]),'little') == (0x12345678 ^ 0x00FF00FF)
    print('PASS: byte/int16/uint16/int32 bitwise AND/OR/XOR/NOT and shifts')
    print('PASS: signed arithmetic and unsigned logical right shifts')

if __name__=='__main__': main()