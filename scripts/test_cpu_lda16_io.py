#!/usr/bin/env python3
"""Compare linked absolute word loads with the original two TLB read exceptions."""
import argparse

from linked_cpu_regression import CPU, load_elf, sx32


class Bus(CPU):
    """Supply the missing guest I/O faults to the linked instruction runner."""

    watch = None

    def read(self, address, size=4):
        start = self.watch
        if start is None or size != 1 or address not in (start, start + 1):
            return super().read(address, size)
        # Run the real exception and handler. Nested reads are host accesses.
        self.watch = None
        self.faults.append(address)
        which = address - start
        epc = self.sym['cpu_lda16'] + 12 * which
        assert self.read(epc) == 0x92020000 + which  # lbu v0, which(s0)
        self.cp.update({8: address, 12: 0x403, 14: epc})
        assert self.execute(self.sym['tlbl_exception'], max_steps=64) == 'eret'
        target = self.cp[14]
        if target != epc + 4:
            self.execute(target, stop=epc + 4, max_steps=110)
        self.watch = start
        return self.regs[2] & 255


def cases():
    for addr in range(0x2100, 0x27ff):
        yield addr, 0x80 if addr & 1 else 0, 'io'
    for bank in range(256):
        for addr in (0x2137, 0x213d, 0x213f):
            yield addr, bank, 'mapped' if bank & 0x40 else 'io'
    for addr in range(0x2133, 0x2145):
        for _ in range(8):  # all address translations, increment sides and byte toggles
            yield addr, 0x80, 'io'
    for addr in (0x2100, 0x2137, 0x2139, 0x213d, 0x213f, 0x217f, 0x2180, 0x27fe):
        yield addr, 0, 'disabled'
        yield addr, 0x40, 'mapped'
    # $4200 is I/O on an unmapped page, ordinary memory on a mapped one.
    for kind in ('io', 'mapped', 'disabled'):
        yield 0x4200, 0xa0, kind
    for addr in (0, 0x1fff, 0x2000, 0x20ff, 0x27ff, 0x2800, 0xfffe, 0xffff):
        yield addr, 0xa0, 'ordinary'
    for addr in (0x20ff, 0x27ff, 0x3fff, 0x437f):
        yield addr, 0x80, 'boundary'


def run(cpu, ordinal, addr, bank, kind, direct):
    s, i = cpu.sym, ordinal
    absolute = bank << 16 | addr
    cpu.pattern(i)
    cpu.regs[20] = i & 0x1f  # M clear
    cpu.regs[21] = sx32(i * 173 % 1396 - 22)
    cpu.regs[23] = pc = 0x408000
    cpu.regs[28] = sx32(s['cpu_lda16_abs' if direct else 'cpu_lda16'])
    cpu.write(pc + 1, addr, 1)
    cpu.write(pc + 2, addr >> 8, 1)
    cpu.write(s['data_bank'], bank << 16)
    for key, val in [('cur_line', i % 262), ('opvct', i & 511), ('ophct', (i+17) % 341),
                     ('vram_fetch', i * 3937), ('vmadd', i * 71 & 0x7fff)]:
        cpu.write(s[key], val, 2)
    for key, val in [('oph_low', i & 1), ('opv_low', i >> 1 & 1), ('stat78', i & 255),
                     ('vram_incl', 1 - (i & 1)), ('vram_inch', i & 1),
                     ('io_disable', int(kind == 'disabled'))]:
        cpu.write(s[key], val, 1)
    cpu.write(s['vram_trans'], cpu.read(s['vram_funcs'] + 4 * ((i >> 1) & 3)))
    cpu.write(s['mpy'], 0x8c93512b ^ i)
    cpu.write(s['apu_outputs'], 0x90d18921 ^ i)
    cpu.write(s['wmadd'], 0x1ffff if i & 1 else i & 0x1ffff)
    cpu.write(s['memory_map'] + 4 * (absolute >> 13), 0x32 if kind == 'mapped' else 0)
    if kind in ('mapped', 'ordinary'):
        cpu.write(absolute, i * 333, 2)
    cpu.faults = []
    cpu.watch = absolute if kind in ('io', 'disabled', 'boundary') else None
    cpu.memory_writes.clear()
    cpu.execute(s['cpu_abs'], stop=s['cpu_execute'], max_steps=190)
    cpu.watch = None
    expect_faults = kind in ('disabled', 'boundary') or (kind == 'io' and not direct)
    assert cpu.faults == ([absolute, absolute + 1] if expect_faults else [])
    assert cpu.regs[23] == pc + 3
    return cpu.regs[2], cpu.regs[16], cpu.regs[19:24], cpu.regs[29:31], cpu.memory_writes[:]


def check(memory, symbols):
    slow, fast = Bus(memory.copy()), Bus(memory)
    slow.sym = fast.sym = symbols
    for mode in ('e', '8', 'r8', 'a8', '16'):
        for suffix in ('', 'd'):
            table = symbols['opcodes_' + mode + suffix]
            target = symbols['cpu_lda16_abs']
            expected = [0xad] if mode in ('r8', '16') else []
            assert [op for op in range(256) if fast.read(table + op*8 + 4) == target] == expected
            assert fast.read(table + 0xad*8) == symbols['cpu_abs']
    for count, (addr, bank, kind) in enumerate(cases(), 1):
        args = count, addr, bank, kind
        assert run(slow, *args, False) == run(fast, *args, True), args
    return count


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('elf')
    print('Absolute LDA cases passed', check(*load_elf(parser.parse_args().elf)))
