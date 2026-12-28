from pathlib import Path
import re, sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from comp import read_hex
from emu import CPU


def verify_hex(path):
    for no,line in enumerate(path.read_text().splitlines(),1):
        if line.startswith(':'):
            record=bytes.fromhex(line[1:])
            assert sum(record)&255==0, f"bad Intel HEX checksum line {no}"


def map_rows(path):
    rows={}
    for line in path.read_text().splitlines():
        m=re.match(r"^([A-Z0-9_-]+)\s+entry=0x([0-9A-F]+) rom=0x([0-9A-F]+) size=0x([0-9A-F]+)",line)
        if m:
            name,entry,rom,size=m.groups(); rows[name]=(int(entry,16),int(rom,16),int(size,16))
    return rows


def main():
    main_hex=ROOT/'build/firmware.hex'; ui_hex=ROOT/'build/terminal_ui_firmware.hex'
    verify_hex(main_hex); verify_hex(ui_hex)
    firmware=read_hex(main_hex); rows=map_rows(ROOT/'build/main_programs.map')
    assert set(rows)=={'FIBONACCI','STRUCTPTR','HELLO'}
    for name,(entry,rom,size) in rows.items():
        assert entry==rom and 0x3000<=rom and rom+size-1<=0x4FFF
    fib=CPU(firmware,b'DIR\rRUN FIBONACCI\r')
    assert fib.run(0x1000,max_steps=100_000_000,stop_on_idle=True)=='IDLE'
    assert 'fib(10)=55' in bytes(fib.output).decode('ascii','replace')
    assert 'stack status=0' in bytes(fib.output).decode('ascii','replace')
    ptr=CPU(firmware,b'RUN STRUCTPTR\r')
    assert ptr.run(0x1000,max_steps=100_000_000,stop_on_idle=True)=='IDLE'
    assert 'sensor=-1234, status=2' in bytes(ptr.output).decode('ascii','replace')
    hello=CPU(firmware,b'RUN HELLO\r')
    assert hello.run(0x1000,max_steps=100_000_000,stop_on_idle=True)=='IDLE'
    assert 'HELLO FROM AVO LANG' in bytes(hello.output).decode('ascii','replace')

    ui=CPU(read_hex(ui_hex),b'12\x1b')
    assert ui.run(0x3000,stop=0x1126,max_steps=100_000_000)=='STOP'
    ui_text=bytes(ui.output).decode('ascii','replace')
    assert 'AVO-8 TEXT UI' in ui_text and 'HELLO FROM AVO-8' in ui_text
    assert 'CPU: 8-BIT / RAM: 8 KB' in ui_text
    print('PASS: v0.11 main firmware checksums, ROM map, DIR/RUN and all three linked programs')
    print('PASS: standalone text UI firmware handles 1, 2 and ESC on the emulator')

if __name__=='__main__': main()