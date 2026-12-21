#!/usr/bin/env python3
"""Compare sequential OAM uploads with the scalar fixed-port mode on the linked CPU."""
import sys
from linked_cpu_regression import CPU, load_elf


def sample(address):
    return (address * 47 + (address >> 8) + (address >> 16)) & 255


class Bus(CPU):
    def read(self, address, size=4):
        if 0 <= address < 0x1000000:
            assert size == 1
            self.reads.append(address)
            return sample(address)
        return super().read(address, size)


def test(elf):
    mem, s = load_elf(elf)
    c = Bus(mem)
    fields = [('dmapx', 0), ('bbadx', 0), ('a1tbx', 3), ('a1tbx', 2),
              ('a1tbx', 1), ('dastbx', 3), ('dastbx', 2), ('dastbx', 1),
              ('a2abx', 3), ('a2abx', 2), ('ntrlx', 0), ('unusedx', 0)]
    names = 'dmapx bbadx a1txl a1txh a1bx dasxl dasxh dasbx a2axl a2axh ntrlx unusedx'.split()
    for channel in range(8):
        for i, (field, byte) in enumerate(fields):
            c.pattern()
            address = 0xbf4300 + channel * 16 + i
            target = s[field] + (channel * 4 + byte if byte else channel)
            value = i * 8 + channel + 125
            c.regs[4:6] = [address, value]
            c.memory_writes.clear()
            c.execute(s['write_' + names[i]])
            expected = [(target & 0x1fffffff, 1, value)]
            if i == 4:
                expected.append(((s['a2abx'] + channel * 4 + 1) & 0x1fffffff, 1, value))
            assert sorted(c.memory_writes) == sorted(expected)
            c.execute(s['read_' + names[i]])
            assert c.regs[2] == value and c.regs[4:6] == [address, value]

    for value in range(256):
        c.pattern()
        c.regs[5] = value
        for mask, end in ((0, 0), (255, 255), (0xa5, 0x33), (0x55, 0xca)):
            c.write(s['hdma_mask'], mask, 1)
            c.write(s['end_mask'], end, 1)
            c.execute(s['write_hdmaen'])
            assert c.read(s['hdmaen'], 1) == value
            assert c.read(s['hdma_mask'], 1) == (mask | value) & ~end
            assert c.read(s['end_mask'], 1) == end

    def setup(mode=0, channel=0, pos=0, source=0x200, length=544, port=4):
        c.pattern()
        c.reads = []
        c.regs[5] = 1 << channel
        c.regs[21] = 0x800
        c.write(s['oam_addr'], pos, 2)
        c.write(s['oam_lsb'], 0x55, 1)
        c.write(s['stat_flags'], 0x95 | ((channel & 2) << 5), 1)
        c.write(s['bbadx'] + channel, port, 1)
        c.write(s['dmapx'] + channel, mode, 1)
        c.write(s['a1tbx'] + 4 * channel, source)
        c.write(s['dastbx'] + 4 * channel, 0x5a0000 + length)
        c.memory_writes.clear()

    def run(mode, channel, pos, source, length=544):
        setup(mode, channel, pos, source, length)
        c.before_instruction.clear()
        visited = []
        c.before_instruction[s['dma_oam_pair']] = lambda bus: visited.append(True)
        c.execute(s['write_mdmaen'], max_steps=70000)
        assert bool(visited) == (mode != 6)
        assert c.reads == list(range(source, source + length))
        assert c.read(s['oam_addr'], 2) == pos + length and c.read(s['stat_flags'], 1) == 0xd5
        final = (source & ~65535) | ((source + length) & 65535)
        assert c.read(s['a1tbx'] + channel * 4) == final
        assert c.read(s['dastbx'] + channel * 4) == 0x5a0000 and c.read(s['io_disable'], 1) == 0
        assert c.regs[21] & 0xffffffff == (0x800 - length * 8) & 0xffffffff
        assert c.regs[5] == 1 << channel
        result = c.blob(s['oam'] + pos, length), c.read(s['oam_lsb'], 1)
        expected = bytes(sample(source + (i ^ 1 if pos + i < 512 else i)) for i in range(length))
        assert result == (expected, sample(source + min(512 - pos, length) - 2))
        assert c.regs[2] == sample(source + length - 1) and c.regs[4] == 4
        for i in range(544):
            c.write(s['oam'] + i, i, 1)
        return result, [c.regs[i] for i in (2, 4, 5, *range(16, 26), 28, 30)]

    for channel, source in enumerate((0x200, 0x3f1de0, 0x800001, 0xbf1de0,
                                      0x7e1fff, 0x7efde0, 0x7f0000, 0x7ffde0)):
        args = channel, 0, source
        assert run(0, *args) == run(0x62, *args) == run(6, *args)

    for length in (2, 4, 6, 16, 32, 80, 128, 254, 256, 258, 510, 512):
        args = 5, 0, 0x2000 - length, length
        assert run(0, *args) == run(2, *args) == run(6, *args)

    for pos, length in ((2, 2), (16, 16), (256, 16), (272, 32), (464, 80),
                        (510, 2), (510, 34), (128, 416), (384, 128)):
        args = 3, pos, 0x7e1fff, length
        assert run(0, *args) == run(2, *args) == run(6, *args)

    # A scalar channel after a complete upload wraps on its first byte.
    setup()
    c.regs[5] = 0x81
    c.write(s['dmapx'] + 7, 0, 1)
    c.write(s['bbadx'] + 7, 4, 1)
    c.write(s['a1tbx'] + 28, 0x7e1000)
    c.write(s['dastbx'] + 28, 3)
    c.execute(s['write_mdmaen'], max_steps=5000)
    assert c.reads == list(range(0x200, 0x420)) + [0x7e1000, 0x7e1001, 0x7e1002]
    assert c.blob(s['oam'], 4) == bytes(map(sample, (0x7e1001, 0x7e1000, 0x203, 0x202)))
    assert c.read(s['oam_lsb'], 1) == sample(0x7e1002) and c.read(s['oam_addr'], 2) == 3
    assert c.regs[5] == 0x81 and c.regs[21] & 0xffffffff == (0x800 - 547 * 8) & 0xffffffff
    assert c.read(s['io_disable'], 1) == 0

    for kw in [dict(port=5), dict(pos=544), dict(pos=1, length=2), dict(pos=3, length=4),
               dict(pos=512, length=32), dict(pos=510, length=4), dict(pos=510, length=65534), *(dict(pos=n) for n in (1, 2, 511, 512, 543, 545, 1023)),
               *(dict(source=n) for n in (0x1de1, 0xbf1de1, 0x400000, 0x7d0000, 0xc00000,
                                          0x7efde1, 0x7ffde1, 0xffffff)),
               *(dict(length=n) for n in (0, 1, 3, 511, 513, 514, 542, 543, 545, 65535)),
               *(dict(mode=n) for n in (1, 3, 4, 5, 6, 7, 8, 16, 24, 128))]:
        setup(**kw)
        goal = 'io_cpu' if kw.get('mode', 0) & 128 else 'cpu_io'
        c.execute(s['write_mdmaen'], stop=s[goal], max_steps=120)
        assert not c.reads
    print('PASS 96 DMA register pairs, 1024 HDMA masks, 29 OAM triples, mixed channels and fallback guards')


if __name__ == '__main__':
    test(sys.argv[1])
