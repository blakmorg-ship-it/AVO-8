from pathlib import Path
import subprocess, sys, tempfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from comp import read_hex
from emu import CPU


def main():
    src='''PROGNAME = "STRUCTS"
class Point:
    x: byte
    y: int16

p: Point
q: Point
p.x = 7
p.y = -1234
q.x = 9
q.y = 321
sum_value: int16 = 0

def add_point(base: int16) -> int16:
    local: Point
    local.x = 5
    local.y = base
    return local.y + local.x

sum_value = add_point(p.y)
write8(0x9200, p.x)
write16(0x9201, p.y)
write8(0x9203, q.x)
write16(0x9204, q.y)
write16(0x9206, sum_value)
println("p.y=", p.y)
exit()
'''
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); p=root/'structs.prog'; out=root/'firmware.hex'; p.write_text(src)
        proc=subprocess.run([sys.executable,str(ROOT/'comp.py'),'--progfile',str(p),'--output',str(out),'--asm-dir',str(root/'asm')],capture_output=True,text=True)
        assert proc.returncode==0,proc.stdout+proc.stderr
        cpu=CPU(read_hex(out)); assert cpu.run(0x3000,stop=0x1126,max_steps=100_000_000)=='STOP'
        assert cpu.m[0x9200]==7
        assert (cpu.m[0x9201] | cpu.m[0x9202]<<8)==0xFB2E
        assert cpu.m[0x9203]==9
        assert (cpu.m[0x9204] | cpu.m[0x9205]<<8)==321
        assert (cpu.m[0x9206] | cpu.m[0x9207]<<8)==0xFB33
        assert 'p.y=-1234' in bytes(cpu.output).decode('ascii','replace')
    print('PASS: typed struct fields, independent instances, local structs and signed field extension')

if __name__=='__main__': main()