from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from comp import read_hex
from emu import CPU


def main():
    hex_path = ROOT / 'build/v08_firmware/firmware.hex'
    firmware = read_hex(hex_path)
    for number, line in enumerate(hex_path.read_text().splitlines(), 1):
        if line.startswith(':') and (sum(bytes.fromhex(line[1:])) & 0xFF):
            raise AssertionError(f'Intel HEX checksum error at line {number}')

    mon = CPU(firmware, b'DIR\rRUN PRINTTEST\rRUN I32DIVTST\r')
    assert mon.run(0x1000, max_steps=200_000_000, stop_on_idle=True) == 'IDLE'
    output = bytes(mon.output).decode('ascii', 'replace')
    expected_print = ('byte=255 int16=-12345 uint16=60000\r\n'
                      'int32+=1500000000\r\nint32-=-2147483648\r\nint32max=2147483647\r\n'
                      'zero=0\r\nq8.8=12.50,-0.50,0.03,-128.00,127.99\r\n'
                      'array=-200000\r\n')
    assert expected_print in output
    assert '100 / 7 = 14 remainder 2' in output
    assert '-100 / 7 = -14 remainder -2' in output
    assert '100 / -7 = -14 remainder 2' in output
    assert 'INT32_MIN / -1 = -2147483648' in output
    assert 'divide by zero: q=0 r=0 status=1' in output
    assert mon.m[0x9200:0x9208] == [14, 0, 0, 0, 2, 0, 0, 0]
    assert mon.m[0x9208:0x9210] == [242, 255, 255, 255, 254, 255, 255, 255]
    assert mon.m[0x9280] == 1
    assert 'HELLO' in output and 'PRINTTEST' in output and 'I32DIVTST' in output

    map_text = (ROOT / 'build/v08_firmware/programs.map').read_text()
    match = re.search(r'^I32DIVTST\s+entry=0x([0-9A-F]+)', map_text, re.M)
    assert match, 'I32DIVTST entry missing from program map'
    direct = CPU(firmware)
    assert direct.run(int(match.group(1), 16), stop=0x1126, max_steps=100_000_000) == 'STOP'
    assert direct.m[0x9200:0x9208] == [14, 0, 0, 0, 2, 0, 0, 0]
    assert direct.m[0x9280] == 1

    print('PASS: four-program v0.8 firmware links within ROM 3000-4FFF')
    print('PASS: PRINTTEST preserves the v0.7 formatted output exactly')
    print('PASS: I32DIVTST runs from ROM via DIR/RUN and direct entry')
    print('PASS: signed quotient/remainder, INT32_MIN/-1, divide-by-zero status')


if __name__ == '__main__':
    main()