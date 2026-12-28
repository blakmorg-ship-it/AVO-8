from pathlib import Path
import subprocess, sys, tempfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from comp import read_hex
from emu import CPU


def main():
    src='''PROGNAME = "TEXTUI"
screen_enter()
cls()
draw_box(2, 2, 12, 5)
print_at(4, 3, "AVO-8 UI")
draw_hline(4, 8, 8, "=")
draw_vline(14, 2, 5)
clear_region(4, 4, 5, 1)
screen_exit()
exit()
'''
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); p=root/'ui.prog'; out=root/'firmware.hex'; p.write_text(src)
        proc=subprocess.run([sys.executable,str(ROOT/'comp.py'),'--progfile',str(p),'--output',str(out),'--asm-dir',str(root/'asm')],capture_output=True,text=True)
        assert proc.returncode==0,proc.stdout+proc.stderr
        cpu=CPU(read_hex(out)); assert cpu.run(0x3000,stop=0x1126,max_steps=100_000_000)=='STOP'
        text=bytes(cpu.output).decode('ascii','replace')
        assert '\x1b[2;2H' in text and '+----------+' in text
        assert '\x1b[3;4H' in text and 'AVO-8 UI' in text
        assert '=' in text and '\x1b[2;14H' in text
        assert '\x1b[4;4H' in text
    bad='''PROGNAME = "BADUI"
draw_box(1, 1, 1, 4)
exit()
'''
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); p=root/'bad.prog'; out=root/'bad.hex'; p.write_text(bad)
        proc=subprocess.run([sys.executable,str(ROOT/'comp.py'),'--progfile',str(p),'--output',str(out),'--asm-dir',str(root/'asm')],capture_output=True,text=True)
        assert proc.returncode!=0 and 'draw_box' in proc.stderr
    print('PASS: draw_box, clear_region, draw_hline and draw_vline emit ANSI text UI')
    print('PASS: invalid terminal geometry is rejected at compile time')

if __name__=='__main__': main()