from __future__ import annotations
from collections import deque

def alu_result(op: int, a: int, b: int) -> int:
    """Return the 8-bit result for one of the AVO-8 74181 ALU opcodes."""
    a &= 0xFF
    b &= 0xFF
    not_a = (~a) & 0xFF
    not_b = (~b) & 0xFF
    and_ab = a & b
    and_a_not_b = a & not_b

    if op == 0xA0: return (a + 1) & 0xFF          # INC
    if op == 0xA1: return (a + b + 1) & 0xFF      # ADD1
    if op == 0xA2: return (a + not_b + 1) & 0xFF # SUB_ALT
    if op == 0xA3: return 0                       # CLR, M=0
    if op == 0xA4: return (a + and_a_not_b + 1) & 0xFF
    if op == 0xA5: return (a + b + and_a_not_b + 1) & 0xFF
    if op == 0xA6: return (a - b) & 0xFF         # SUB
    if op == 0xA7: return and_a_not_b            # ANDN
    if op == 0xA8: return (a + and_ab) & 0xFF
    if op == 0xA9: return (a + b) & 0xFF         # ADD
    if op == 0xAA: return (a + not_b + and_ab) & 0xFF
    if op == 0xAB: return (and_ab - 1) & 0xFF
    if op == 0xAC: return (a + a) & 0xFF         # SHL
    if op == 0xAD: return (a + b + a) & 0xFF
    if op == 0xAE: return (a + not_b + a) & 0xFF
    if op == 0xAF: return (a - 1) & 0xFF         # DEC

    if op == 0xB0: return not_a                  # NOTA
    if op == 0xB1: return (~and_ab) & 0xFF       # NAND
    if op == 0xB2: return not_a & b              # ANB
    if op == 0xB3: return 0                       # CLR, M=1
    if op == 0xB4: return (~(a | b)) & 0xFF      # NOR
    if op == 0xB5: return not_b                  # NOTB
    if op == 0xB6: return a ^ b                   # XOR
    if op == 0xB7: return and_a_not_b            # ANDNB
    if op == 0xB8: return not_a | b               # IMPL
    if op == 0xB9: return (~(a ^ b)) & 0xFF      # XNOR
    if op == 0xBA: return b                       # PASSB
    if op == 0xBB: return and_ab                 # AND
    if op == 0xBC: return 0xFF                    # SET
    if op == 0xBD: return a | not_b              # ORNB
    if op == 0xBE: return a | b                   # OR
    if op == 0xBF: return a                       # PASSA
    raise ValueError(f"not an AVO-8 ALU opcode: {op:02X}")


class CPU:
    def __init__(self, mem, input_bytes=b"", watchdog_timeout_steps: int | None = None):
        if watchdog_timeout_steps is not None and watchdog_timeout_steps <= 0:
            raise ValueError("watchdog_timeout_steps must be a positive integer")
        self.watchdog_timeout_steps = watchdog_timeout_steps
        self.watchdog_armed = False
        self.watchdog_remaining = 0
        self.watchdog_reset_cause = False
        self.watchdog_resets = 0
        self.m = [0] * 65536
        for a, v in mem.items():
            self.m[a & 0xFFFF] = v & 255
        self.a = 0
        self.b = 0
        self.pc = 0
        self.z = False
        self.n = False
        self.steps = 0
        self.output = []
        self.rx = deque(input_bytes)

    def byte(self):
        v = self.m[self.pc]
        self.pc = (self.pc + 1) & 0xFFFF
        return v

    def word(self):
        lo = self.byte()
        hi = self.byte()
        return lo | (hi << 8)

    def read_mem(self, addr):
        addr &= 0xFFFF
        if addr == 0x9FFD:
            return self.rx.popleft() if self.rx else 0
        if addr == 0x9FFE and self.watchdog_timeout_steps is not None:
            return (
                0xA0
                | (0x02 if self.watchdog_armed else 0)
                | (0x01 if self.watchdog_reset_cause else 0)
            )
        return self.m[addr]

    def write_mem(self, addr, value):
        addr &= 0xFFFF
        value &= 0xFF
        if addr == 0x9FFE and self.watchdog_timeout_steps is not None:
            if value == 0xA5:  # ARM and reload the external watchdog.
                self.watchdog_armed = True
                self.watchdog_remaining = self.watchdog_timeout_steps
            elif value == 0x5A:  # DISARM and clear the countdown.
                self.watchdog_armed = False
                self.watchdog_remaining = 0
            elif value == 0xC3:  # Clear the sticky watchdog-reset cause.
                self.watchdog_reset_cause = False
            return
        self.m[addr] = value
        if addr == 0x9FFF:
            self.output.append(value)

    def _tick_watchdog(self):
        """Advance the deterministic emulator watchdog by one CPU instruction."""
        if not self.watchdog_armed:
            return False
        self.watchdog_remaining -= 1
        if self.watchdog_remaining > 0:
            return False

        # Model a hardware CPU reset. SRAM and the watchdog cause latch survive.
        self.watchdog_armed = False
        self.watchdog_remaining = 0
        self.watchdog_reset_cause = True
        self.watchdog_resets += 1
        self.pc = 0
        self.a = 0
        self.b = 0
        self.z = False
        self.n = False
        return True

    def run(self, start, stop=None, max_steps=20000000, stop_on_idle=False, idle_pc=0x1126):
        self.pc = start
        while self.steps < max_steps:
            if stop is not None and self.pc == stop:
                return 'STOP'
            if stop_on_idle and self.pc == idle_pc and not self.rx and self.steps:
                return 'IDLE'
            if self._tick_watchdog():
                return 'WATCHDOG_RESET'
            op = self.byte()
            self.steps += 1
            if op == 0x00:
                continue
            if op == 0x3A:
                self.a = self.b
                continue
            if op == 0x3F:
                self.b = self.a
                continue
            if op in (0x41, 0x81):
                immediate = self.byte()
                if op == 0x41:
                    self.b = immediate
                else:
                    self.a = immediate
                continue
            if op in (0x40, 0x60, 0x80, 0xC0, 0xE1, 0xE4):
                addr = self.word()
                if op == 0x40:
                    self.b = self.read_mem(addr)
                elif op == 0x60:
                    self.write_mem(addr, self.a)
                elif op == 0x80:
                    self.a = self.read_mem(addr)
                elif op == 0xC0:
                    self.pc = addr
                elif op == 0xE1 and self.z:
                    self.pc = addr
                elif op == 0xE4 and self.n:
                    self.pc = addr
                continue
            if 0xA0 <= op <= 0xBF:
                # All ALU results are 8-bit and update the existing Z/N latches.
                self.a = alu_result(op, self.a, self.b)
                self.z = self.a == 0
                self.n = bool(self.a & 0x80)
                continue
            raise RuntimeError(f'unknown opcode {op:02X} at {self.pc-1:04X}')
        raise TimeoutError(f'step limit at PC={self.pc:04X}')