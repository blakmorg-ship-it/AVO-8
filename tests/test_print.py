from pathlib import Path
import subprocess, sys, tempfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from comp import read_hex
from emu import CPU

def main():
    with tempfile.TemporaryDirectory() as td:
        td=Path(td); out=td/'print.hex'; asm=td/'asm'
        subprocess.run([sys.executable,str(ROOT/'comp.py'),'--progfile',
                        str(ROOT/'examples/print_test.prog'),'--output',str(out),
                        '--asm-dir',str(asm)],check=True,capture_output=True,text=True)
        fw=read_hex(out)
        cpu=CPU(fw)
        assert cpu.run(0x3000,stop=0x1126,max_steps=100_000_000)=='STOP'
        output=bytes(cpu.output).decode('ascii','replace')
        expected=('byte=255 int16=-12345 uint16=60000\r\n'
                  'int32+=1500000000\r\nint32-=-2147483648\r\nint32max=2147483647\r\n'
                  'zero=0\r\nq8.8=12.50,-0.50,0.03,-128.00,127.99\r\narray=-200000\r\n')
        assert expected in output, (expected,output)
        mon=CPU(fw,b'DIR\rRUN PRINTTEST\r')
        assert mon.run(0x1000,max_steps=150_000_000,stop_on_idle=True)=='IDLE'
        monout=bytes(mon.output).decode('ascii','replace')
        assert expected in monout
        bad=td/'bad.prog'; bad.write_text('PROGNAME = "BAD"\na: q8_8 = 12.0\nb: q8_8 = 3.0\nc: q8_8 = a % b\n')
        proc=subprocess.run([sys.executable,str(ROOT/'comp.py'),'--progfile',str(bad),
                             '--output',str(td/'bad.hex'),'--asm-dir',str(td/'bad_asm')],
                            capture_output=True,text=True)
        assert proc.returncode==2 and 'остаток поддерживается только для int32' in proc.stderr
    print('PASS: print/println strings and mixed arguments')
    print('PASS: decimal byte/int16/uint16/int32 output including INT32_MIN')
    print('PASS: Q8.8 signed decimal output to two places')
    print('PASS: array element output, direct ROM execution and Monitor Plus RUN')
    print('PASS: modulo is rejected for q8_8 while int32 division is supported')

if __name__=='__main__': main()