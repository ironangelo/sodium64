#!/usr/bin/env python3
"""Verify both palette snapshots in the linked image for all CGRAM words."""
import sys
from pathlib import Path
from linked_cpu_regression import CPU, load_elf


def verify(elf):
    memory, symbols = load_elf(elf)
    cpu = CPU(memory)
    queues = []
    for slot in (0, 4):
        base = cpu.read(symbols['hcomp_cgram_base_queues'] + slot)
        raw = cpu.read(symbols['hcomp_raw_pal_queues'] + slot)
        assert raw >> 29 == base >> 29 == 5  # Uncached KSEG1 buffers.
        base &= 0x1fffffff
        raw &= 0x1fffffff
        assert raw % 8 == 0 and base % 2 == 0
        queues.append((base, raw))
        cpu.write(symbols['queue_id'], slot, 1)
        for start in range(0, 65536, 256):
            for i in range(256):
                cpu.write(symbols['cgram'] + 2 * i, start + i, 2)
            cpu.pattern()
            cpu.memory_writes.clear()
            cpu.execute(symbols['hcomp_cgram_begin_frame'], max_steps=7000)
            writes = [(a, size) for a, size, _ in cpu.memory_writes]
            assert writes[-512:] == [item for i in range(256) for item in
                                     [(base + 2*i, 2), (raw + 8*i, 8)]]
            for i in range(256):
                word = start + i
                rgb = word & 0x7fff
                assert cpu.read(base + i*2, 2) == rgb
                red, green, blue = rgb & 31, (rgb >> 5) & 31, rgb >> 10
                value = (red << 11) | (green << 6) | (blue << 1) | 1
                assert cpu.read(raw + i*8, 8) == value * 0x0001000100010001
    assert queues[1] == (queues[0][0] + 512, queues[0][1] + 2048)
    print('PASS all 65536 CGRAM words in both queue slots')


if __name__ == '__main__':
    verify(Path(sys.argv[1]))
