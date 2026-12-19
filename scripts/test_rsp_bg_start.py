#!/usr/bin/env python3
"""Verify the first regular BG row against the source pixel at the scissor."""
import argparse
from pathlib import Path

from linked_cpu_regression import CPU, load_elf


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("elf", type=Path)
    args = parser.parse_args()
    memory, symbols = load_elf(args.elf)
    cpu = CPU(memory)
    stop = symbols["draw_row"]
    cases = 0
    for top in range(239):
        # k0 is the effective scissor after including any deferred lines.
        for scroll in (*range(8), *range(0x3F8, 0x400), 0xFFFF):
            cpu.pattern(cases)
            cpu.regs[26] = top
            cpu.regs[21] = scroll + 1
            before = cpu.regs[:]
            cpu.execute(stop - 20, stop=stop, max_steps=6)
            start = cpu.regs[17] & 0xFFFFFFFF
            if start >= 1 << 31:
                start -= 1 << 32

            # The first line maps to a source tile. Its top in screen
            # coordinates is the only permissible starting point.
            tile = (top + scroll + 1) // 8
            expected = 8 * tile - (scroll + 1)
            assert start == expected, (top, scroll, start, expected)
            assert start <= top < start + 8
            assert cpu.regs[3] == 0xFFFF
            for reg in range(32):
                if reg not in (3, 8, 9, 17):
                    assert cpu.regs[reg] == before[reg], reg
            cases += 1
    assert not cpu.memory_writes
    print(f"Regular BG first visible row passed {cases} linked cases")


if __name__ == "__main__":
    main()
