#!/usr/bin/env python3
"""Execute linked scalar window code with both RSP variants and an independent pixel oracle."""
import itertools
import sys
from pathlib import Path
from linked_cpu_regression import CPU, load_elf
from test_gate_c_window_span_runtime import ref, selected_pixel

WHX, BOUNDS, COUNT = 0xBAE, 0xE84, 0xE8A


def check(path):
    memory, symbols = load_elf(Path(path))
    cpu = CPU(memory)
    cases = 0
    edges = [(0, 255, 0, 255), (255, 255, 0, 0), (1, 0, 255, 254),
             (6, 180, 70, 225), (0, 0, 255, 255), (210, 250, 0, 40),
             (23, 23, 23, 23), (60, 59, 31, 180), (250, 100, 255, 255),
             (20, 220, 80, 140), (0, 254, 1, 255), (12, 139, 140, 254)]
    for sel, op, want, bounds in itertools.product(range(16), range(4), range(2), edges):
        cfg = ref.decode_select(sel, op)
        bits = [selected_pixel(x, cfg, bounds) == bool(want) for x in range(256)]
        expected = ref.encode_true_spans(bits)
        cpu.pattern(cases)
        cpu.regs[4:7] = sel, op, want
        before = cpu.regs.copy()
        for i, value in enumerate(bounds):
            cpu.write(WHX + i, value, 1)
        cpu.memory_writes.clear()
        assert cpu.execute(symbols['calc_window_spans'], max_steps=700) == 'return'
        for i in range(32):
            if i not in (8, 9, 10, 11, 12, 14, 15, 24):
                assert cpu.regs[i] == before[i], (path, i)
        assert all(size == 1 and (addr == COUNT or BOUNDS <= addr < BOUNDS + 2 * len(expected))
                   for addr, size, value in cpu.memory_writes)
        actual = tuple((cpu.read(BOUNDS + 2*i, 1), cpu.read(BOUNDS + 2*i + 1, 1))
                       for i in range(cpu.read(COUNT, 1)))
        assert actual == expected, (path, sel, op, want, bounds, expected, actual)
        cases += 1
    print(path, cases, 'linked window comparisons passed')


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit("Pass the main and Mode 7 RSP ELFs")
    for elf in sys.argv[1:]:
        check(elf)
