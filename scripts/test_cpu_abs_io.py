#!/usr/bin/env python3
"""Compare absolute I/O accesses with the linked TLB handlers."""
import argparse

from linked_cpu_regression import CPU, load_elf, sx32


OPS = {
    'sta8': (0x8d, 0x4000, 0x380),
    'stz8': (0x9c, 0x4000, 0x380),
    'lda8': (0xad, 0x4000, 0x380),
    'lda16': (0xad, 0x4000, 0x37f),
}


class Bus(CPU):
    """Supply guest faults and track the live handlers and VRAM semaphore."""

    watch = None
    events = None
    held = False

    def trap(self, address, store):
        # Keep accesses inside the exception handler out of the guest trap.
        self.watch = None
        self.faults.append(address)
        if store:
            epc = self.sym['store8']
            assert self.read(epc) == 0xa2050000
        else:
            offset = address - self.start
            epc = self.sym['cpu_' + self.op] + 12 * offset
            assert self.read(epc) == 0x92020000 + offset
        self.cp.update({8: address, 12: 0x403, 14: epc})
        target = self.sym['tlbs_exception' if store else 'tlbl_exception']
        assert self.execute(target, max_steps=72) == 'eret'
        handler = self.cp[14]
        if handler != epc + 4:
            self.execute(handler, stop=epc + 4, max_steps=14000)
        self.watch = self.start

    def read(self, address, size=4):
        if address & 0x1fffffff == 0x0404001c:
            assert not self.held and size == 4
            self.held = True
            self.polls += 1
            return 0
        if self.events is not None and size == 4 and address in self.handlers:
            # Include the remaining guest cycles at entry to each handler.
            value = self.regs[5] if self.op.startswith('st') else None
            self.events.append((address, self.regs[4], self.regs[21], value))
        if self.watch is not None and size == 1 and address in (self.start, self.start+1):
            self.trap(address, False)
            return self.regs[2] & 255
        return super().read(address, size)

    def write(self, address, value, size=4):
        if address & 0x1fffffff == 0x0404001c:
            assert self.held and size == 4 and value == 0
            self.held = False
            return
        if self.watch is not None and size == 1 and address == self.start:
            self.trap(address, True)
        else:
            super().write(address, value, size)


def run(cpu, case, direct):
    op, bank, addr, byte, kind = case
    s = cpu.sym
    cpu.pattern(byte)
    cpu.op = op
    cpu.start = absolute = (bank << 16) | addr
    cpu.regs[20] = (byte & 0x1f) | (0 if op == 'lda16' else 0x20)
    cpu.regs[21] = sx32(byte * 43 % 1336 - 22)
    cpu.regs[23] = pc = 0x408000
    cpu.regs[28] = sx32(s['cpu_' + op + ('_abs' if direct else '')])
    cpu.hi, cpu.lo = 123, 456
    cpu.write(pc+1, addr, 1)
    cpu.write(pc+2, addr >> 8, 1)
    cpu.write(s['data_bank'], bank << 16)
    cpu.write(s['accumulator'], 0x5500 | byte, 2)
    cpu.write(s['wrmpya'], 0xf7, 1)
    for i, key in enumerate(('wrdiva', 'rddiv', 'rdmpy')):
        cpu.write(s[key], 0xffff ^ (byte * 137 + i * 0x3741), 2)
    cpu.write(s['io_disable'], int(kind == 'disabled'), 1)
    cpu.write(s['memory_map'] + 4 * (absolute >> 13), 0x32 if kind == 'mapped' else 0)
    cpu.write(absolute, 0x375f, 2)
    cpu.write(s['vram_trans'], cpu.read(s['vram_funcs']))
    cpu.write(s['wmadd'], 0x12345)
    if addr == 0x420b and byte and op == 'sta8':
        for j in range(8):
            cpu.write(s['dmapx']+j, 0, 1)
            cpu.write(s['bbadx']+j, 0x32, 1)
            cpu.write(s['a1tbx']+4*j, 0x7e0400+4*j)
            cpu.write(s['dastbx']+4*j, 4)
            cpu.write(0x7e0400+4*j, j*0x11020304)
    cpu.watch = absolute if kind != 'mapped' else None
    cpu.faults, cpu.events = [], []
    cpu.polls = 0
    cpu.memory_writes.clear()
    cpu.execute(s['cpu_abs'], stop=s['cpu_execute'], max_steps=14000)
    events, cpu.events = cpu.events, None
    cpu.watch = None
    assert not cpu.held
    width = 2 if op == 'lda16' else 1
    _, base, count = OPS[op]
    low_store = op.startswith('st') and 0x2100 <= addr < 0x2800
    bypass = direct and kind == 'io' and (base <= addr < base + count or low_store)
    assert len(cpu.faults) == (0 if bypass or kind == 'mapped' else width), case
    assert cpu.regs[23] == pc+3
    if bypass:
        assert [e[1] for e in events[:width]] == list(range(addr, addr+width)), (case, events)
    return (cpu.regs[2], cpu.regs[16], cpu.regs[19:24], cpu.regs[29:31],
            cpu.memory_writes[:], cpu.hi, cpu.lo, cpu.polls, events)


def cases():
    for op, (_, start, size) in OPS.items():
        if op.startswith('st'):
            for addr in range(0x2100, 0x2800):
                yield op, 0x80, addr, addr & 255, 'io'
            for addr in (0x20ff, 0x2800, 0x3fff):
                yield op, 0x80, addr, 0x42, 'io'
            for addr in (0x2100, 0x2104, 0x2122, 0x2140, 0x2180, 0x27ff):
                yield op, 0, addr, 0xf3, 'disabled'
                yield op, 0x40, addr, 0x9f, 'mapped'
        if op == 'sta8':
            for mask in (1, 2, 4, 8, 16, 32, 64, 128, 0x55, 0xff):
                yield op, 0x80, 0x420b, mask, 'io'
        for addr in range(start, start+size):
            yield op, 0x80, addr, (addr * 37) & 255 if addr != 0x420b else 0, 'io'
        math = range(0x4202, 0x4207) if op.startswith('st') else range(0x4214, 0x4218)
        for addr in math:
            for bank in range(256):
                yield op, bank, addr, bank, 'mapped' if bank & 0x40 else 'io'
            for b in (0, 1, 0x7f, 0x80, 0xff):
                yield op, 0x80, addr, b, 'io'
                yield op, 0, addr, b, 'disabled'
        for addr in (start-1, start+size):
            yield op, 0x80, addr, 0x42, 'io'
        for addr in (0, 0x1ffe, 0x6000, 0xffff):
            yield op, 0x40, addr, 0x81, 'mapped'


def check_stores(cpu, s):
    # Ordinary STA and STZ also share the final one- and two-byte stores.
    for name in ('sta8', 'stz8', 'sta16', 'stz16'):
        for value in (0, 1, 0x80, 0x1234, 0xffff):
            cpu.pattern()
            cpu.regs[16] = address = 0x7e1201
            cpu.regs[21] = 112
            cpu.write(s['accumulator'], value, 2)
            cpu.memory_writes.clear()
            cpu.execute(s['cpu_' + name], stop=s['cpu_execute'], max_steps=24)
            width = 1 if name.endswith('8') else 2
            expected = value if name.startswith('sta') else 0
            assert cpu.memory_writes == [
                (address + i, 1, (expected >> (8*i)) & 255) for i in range(width)]
            assert cpu.regs[21] == 112 - 8*width


def check(memory, symbols):
    slow, fast = Bus(memory.copy()), Bus(memory)
    slow.sym = fast.sym = symbols
    for c in (slow, fast):
        c.handlers = {c.read(c.sym[k + '_iomap_high'] + 4*i) for k in ('read', 'write') for i in range(0x380)}
        c.handlers.update(c.read(c.sym['write_iomap']+4*i) for i in range(0x700))
    for mode in ('e', '8', 'r8', 'a8', '16'):
        for suffix in ('', 'd'):
            table = symbols['opcodes_' + mode + suffix]
            for op, (opcode, _, _) in OPS.items():
                entry = symbols['cpu_' + op + '_abs']
                enabled = (op == 'lda16') == (mode in ('r8', '16'))
                assert [i for i in range(256) if fast.read(table+8*i+4) == entry] == ([opcode] if enabled else [])
                assert fast.read(table+8*opcode) == symbols['cpu_abs']
    for count, case in enumerate(cases(), 1):
        a, b = run(slow, case, False), run(fast, case, True)
        assert a == b, (case, [(x, y) for x, y in zip(a, b) if x != y])
    check_stores(fast, symbols)
    return count


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('elf')
    print('Absolute I/O cases passed', check(*load_elf(parser.parse_args().elf)))
