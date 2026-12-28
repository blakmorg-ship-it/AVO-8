from pathlib import Path
import subprocess, sys, tempfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from comp import read_hex
from emu import CPU


def main():
    src='''PROGNAME = "PTRTEST"
class Cell:
    value: byte

cell: Cell
cell.value = 12
ptr: uint16 = 0
result: byte = 0
ptr = address_of(cell.value)
result = read_ptr(ptr)
write8(0x9200, result)
write_ptr(ptr, 99)
write8(0x9201, cell.value)
data: array[byte, 4] = [10, 20, 30, 40]
ptr = address_of(data[1])
ptr = ptr + 2
result = read_ptr(ptr)
write8(0x9202, result)
write_ptr(ptr, 77)
write8(0x9203, data[3])
ptr = 0x1234
result = read_ptr(ptr)
write8(0x9204, result)
exit()
'''
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); p=root/'ptr.prog'; out=root/'firmware.hex'; p.write_text(src)
        proc=subprocess.run([sys.executable,str(ROOT/'comp.py'),'--progfile',str(p),'--output',str(out),'--asm-dir',str(root/'asm')],capture_output=True,text=True)
        assert proc.returncode==0,proc.stdout+proc.stderr
        cpu=CPU(read_hex(out)); assert cpu.run(0x3000,stop=0x1126,max_steps=100_000_000)=='STOP'
        assert [cpu.m[a] for a in range(0x9200,0x9205)] == [12,99,40,77,0]
    bad='''PROGNAME = "BADPTR"
def f(x: byte) -> byte:
    local: byte = 1
    p: uint16 = 0
    p = address_of(local)
    return read_ptr(p)
a: byte = 0
b: byte = f(1)
exit()
'''
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); p=root/'bad.prog'; out=root/'bad.hex'; p.write_text(bad)
        proc=subprocess.run([sys.executable,str(ROOT/'comp.py'),'--progfile',str(p),'--output',str(out),'--asm-dir',str(root/'asm')],capture_output=True,text=True)
        assert proc.returncode!=0 and 'глобальные данные' in proc.stderr
    print('PASS: uint16 pointers, address_of, read_ptr/write_ptr, array pointer arithmetic')
    print('PASS: invalid/out-of-range pointer reads return zero; local-frame addresses are rejected')

if __name__=='__main__': main()