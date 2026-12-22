#!/usr/bin/env python3
"""Run the linked VI and AI setup for every IPL3 TV type and a stalled VI."""
import argparse
from pathlib import Path

from linked_cpu_regression import CPU, load_elf


class BootCPU(CPU):
    def read(self, address, size=4):
        if (address & 0x1fffffff) == 0x04400010:
            assert size == 4
            self.polls += 1
            return self.line if self.polls <= self.hold else 4
        return super().read(address, size)


def check(path):
    memory, symbols = load_elf(path)
    cpu = BootCPU(memory)
    cpu.allow_rcp_writes = True
    cases = [(tv, 247, 1) for tv in range(256)]
    cases += [(1, line, 10) for line in (0, 1, 15, 16, 17, 35, 512, 524)]
    cases.append((1, 512, 65536))
    for tv, line, hold in cases:
        cpu.polls, cpu.line, cpu.hold = 0, line, hold
        cpu.pattern()
        cpu.write(0xa4000009, tv, 1)
        cpu.memory_writes.clear()
        cpu.execute(symbols['clock_init'], stop=symbols['clock_end'], max_steps=500000)
        polls = 1 if line < 16 else min(65536, hold + 1)
        assert cpu.polls == (polls if tv == 1 else 0), (tv, line, hold)

        # Only a known NTSC boot reaching vertical blank changes the pair.
        ntsc = tv == 1 and hold < 65536
        vi = [0x202, 0xa00f2300, 280, 512, 0, 0x03e52239, 523 if ntsc else 525,
              3093, 0x0c150c15, 0x006c02ec, 0x002501ff, 0xe0204, 448, 1024]
        expected = [(0x04400000 + 4 * i, 4, value) for i, value in enumerate(vi)]
        expected += [(0x04500008, 4, 1), (0x04500010, 4, 1523 if ntsc else 1526),
                     (0x04500014, 4, 15)]
        assert cpu.memory_writes == expected, (tv, line, hold, cpu.memory_writes)
    print(f'PASS {len(cases)} linked VI and AI initialization cases')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('elf', type=Path)
    check(parser.parse_args().elf)
