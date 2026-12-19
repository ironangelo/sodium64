#!/usr/bin/env python3
"""Exercise the linked MDMA path. Mode 5 is the scalar 0,1,0,1 oracle."""
from itertools import product
import sys
from linked_cpu_regression import CPU, load_elf

SEM = 0x0404001c


class Bus(CPU):
    def read(self, address, size=4):
        addr = address & 0x1fffffff
        if addr == SEM:
            assert size == 4
            self.polls += 1
            if self.busy:
                self.busy -= 1
                return 1
            assert not self.held
            self.held = True
            return 0
        if 0x7e0000 <= addr < 0x800000:
            assert size == 1
            self.reads.append(addr)
        return super().read(address, size)

    def write(self, address, value, size=4):
        addr = address & 0x1fffffff
        if addr == SEM:
            assert not self.busy and self.held and size == 4 and value == 0
            self.held = False
        if self.vram <= addr < self.vram + 65536:
            assert self.polls and not self.busy and not self.held
            self.pairs += size == 2
        super().write(address, value, size)


def test(elf):
    mem, s = load_elf(elf)
    c = Bus(mem)
    c.vram = s['vram'] & 0x1fffffff
    c.allow_rcp_writes = True
    dirty = s['vram_table'] & 0x1fffffff
    for addr in range(0x7e0000, 0x800000):
        mem[addr] = (addr * 47 + (addr >> 8) + (addr >> 16)) & 255

    def setup(mode=1, channel=0, pos=31, source=0x7eff00, length=32,
              port=0x18, low=0, high=1, remap=0, busy=0):
        c.pattern()
        c.busy, c.polls, c.pairs, c.held, c.reads = busy, 0, 0, False, []
        c.regs[5] = 1 << channel
        c.regs[21] = 0x3000
        c.write(s['vmadd'], pos, 2)
        c.write(s['vram_incl'], low, 1)
        c.write(s['vram_inch'], high, 1)
        c.write(s['vram_trans'], remap)
        c.write(s['bbadx'] + channel, port, 1)
        c.write(s['dmapx'] + channel, mode, 1)
        c.write(s['a1tbx'] + 4 * channel, source)
        c.write(s['dastbx'] + 4 * channel, 0x5a0000 + length)
        c.memory_writes.clear()

    def run(mode, channel, pos, source, length, busy):
        setup(mode, channel, pos, source, length, busy=busy)
        c.execute(s['write_mdmaen'], max_steps=length * 120 + 500)
        assert c.reads == list(range(source, source + length))
        assert c.polls == busy + (1 if mode != 5 else length) and not c.held
        assert c.pairs == (0 if mode == 5 else length // 2)
        assert c.regs[21] & 0xffffffff == (0x3000 - 8 * length) & 0xffffffff
        assert c.read(s['vmadd'], 2) == (pos + length // 2) & 0x7fff
        final_source = (source & ~65535) | ((source + length) & 65535)
        assert c.read(s['a1tbx'] + 4 * channel) == final_source
        assert c.read(s['dastbx'] + 4 * channel) == 0x5a0000
        assert c.read(s['io_disable'], 1) == 0
        writes = {}
        for a, size, val in c.memory_writes:
            if c.vram <= a < c.vram + 65536 or dirty <= a < dirty + 1024:
                for i, byte in enumerate(val.to_bytes(size, 'big')):
                    writes[a + i] = byte
        expected = {}
        for byte in range(length):
            dst = (2 * pos + (byte ^ 1)) & 65535
            addr = source + byte
            expected[c.vram + dst] = (addr * 47 + (addr >> 8) + (addr >> 16)) & 255
            expected[dirty + (dst >> 6)] = 31
        assert writes == expected
        return writes, [c.regs[i] for i in (2, 4, 5, *range(16, 26), 28, 30)]

    cases = 0
    for ch, pos, (src, n) in product(range(8), (0, 31, 1023, 0x7fff),
                                     ((0x7e0000, 16), (0x7e1ffe, 20), (0x7eff80, 128), (0x7fffe0, 32))):
        args = (ch, pos, src, n, cases % 7)
        assert run(1, *args) == run(5, *args)
        cases += 1

    # The length counter and cycle budget cross zero independently.
    args = (3, 0x7ff0, 0x7e1ffe, 2048, 2)
    assert run(0x61, *args) == run(5, *args)
    cases += 1

    # A scalar channel follows a paired channel with intervening mask holes.
    setup(channel=0, pos=0x7ff8, source=0x7e1ff0, length=32, busy=3)
    c.regs[5] = 0x81
    c.write(s['dmapx'] + 7, 5, 1)
    c.write(s['bbadx'] + 7, 0x18, 1)
    c.write(s['a1tbx'] + 28, 0x7f00a0)
    c.write(s['dastbx'] + 28, 8)
    c.execute(s['write_mdmaen'], max_steps=4000)
    assert c.pairs == 16 and c.polls == 3 + 1 + 8
    assert c.reads == list(range(0x7e1ff0, 0x7e2010)) + list(range(0x7f00a0, 0x7f00a8))
    assert c.read(s['vmadd'], 2) == 12 and c.read(s['io_disable'], 1) == 0
    assert c.regs[5] == 0x81 and c.regs[21] == 0x3000 - 40 * 8

    for kw in [dict(port=0x19), dict(source=0x7fffff), dict(source=0x7ffff0),
               dict(source=0x7d0000), dict(source=0x800000), dict(source=0x7e0011),
               dict(high=32), dict(high=128), dict(low=1), dict(remap=s['vram_trans8']),
               *(dict(length=n) for n in (0, 1, 8, 12, 15, 17, 18, 19, 65535)),
               *(dict(mode=n) for n in (0, 2, 3, 4, 5, 6, 7, 9, 17, 25, 129))]:
        setup(**kw)
        goal = 'io_cpu' if kw.get('mode', 1) & 128 else 'cpu_io'
        c.execute(s['write_mdmaen'], stop=s[goal], max_steps=120)
        assert not c.reads and not c.polls and not c.pairs
    print('PASS', cases, 'paired/scalar comparisons and fallback guards')


if __name__ == '__main__':
    test(sys.argv[1])
