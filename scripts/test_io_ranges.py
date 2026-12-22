#!/usr/bin/env python3
"""Check both I/O dispatch entries through ERET, including the DSP-1 fallback."""
import argparse
from linked_cpu_regression import CPU, load_elf


def exercise(memory, symbols):
    cpu = CPU(memory.copy())
    cases = 0
    for op, table, dsp in (('tlbl_io', 'read_iomap', 'dsp1_reads'),
                           ('tlbs_io', 'write_iomap', 'dsp1_writes')):
        low, high = symbols[table], symbols[table + '_high']
        assert high - low == 4 * (0x2800 - 0x2100)
        unknown = cpu.read(low + 4*0x84)
        assert [cpu.read(high + 4*i) for i in range(0x16)] == [unknown]*0x16
        # Give each register a unique target so aliasing is observable even for
        # the many addresses that normally share a common handler.
        for addr in range(0x2100, 0x2800):
            cpu.write(low + (addr - 0x2100)*4, 0x80000000 + addr*4)
        for addr in range(0x4000, 0x4380):
            cpu.write(high + (addr - 0x4000)*4, 0x80000000 + addr*4)
        for addr in range(0x10000):
            cpu.regs[4] = 0x800000 | addr
            cpu.regs[21] = 320
            cpu.cp[14], cpu.cp[12] = 0x80001234, 0x403
            cpu.cp_writes.clear()
            cpu.memory_writes.clear()
            assert cpu.execute(symbols[op], max_steps=80) == 'eret'
            target = unknown
            if 0x2100 <= addr < 0x2800 or 0x4000 <= addr < 0x4380:
                target = 0x80000000 + addr*4
            elif addr >= 0x6000:
                # Existing fallback selects the second handler in these ranges.
                second = 0x7000 <= addr < 0x8000 or 0xa000 <= addr < 0xe000
                target = cpu.read(symbols[dsp] + (4 if second else 0))
            assert cpu.cp[14] == target, (op, hex(addr), hex(cpu.cp[14]), hex(target))
            assert not cpu.memory_writes and cpu.regs[4] == addr
            assert cpu.regs[21] == 322 and cpu.regs[31] & 0xffffffff == 0x80001238
            cases += 1
    return cases


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('elf')
    print('I/O dispatch cases passed', exercise(*load_elf(p.parse_args().elf)))
