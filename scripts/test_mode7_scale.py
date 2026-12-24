#!/usr/bin/env python3
"""Check Mode 7 writes and texture origins in the linked CPU and RSP images."""
import itertools
import sys

from linked_cpu_regression import CPU, load_elf, signed


def registers(path):
    memory, symbols = load_elf(path)
    cpu = CPU(memory)
    for field, writer in (('m7hofs', 'bg1hofs'), ('m7vofs', 'bg1vofs'),
                          ('m7x', 'm7x'), ('m7y', 'm7y')):
        for raw in (0, 1023, 1024, 4095, 4096, 8191, 8192, 16383, 32768, 65535):
            cpu.pattern(raw)
            cpu.write(symbols['m7_old'], raw & 255, 1)
            cpu.regs[5] = raw >> 8
            cpu.execute(symbols['write_' + writer], stop=symbols['update_frame'], max_steps=32)
            assert cpu.read(symbols[field], 2) == (signed(raw, 13) & 65535), (field, raw)
            assert cpu.read(symbols['m7_old'], 1) == raw >> 8


def multiply(cpu):
    # Only the scalar setup is under test. Model the existing signed COP2 helper.
    product = signed(cpu.regs[4], 16) * signed(cpu.regs[5], 16)
    cpu.regs[2], cpu.regs[3] = product & 0xffffffff, product & 0xffff0000


def origins(path):
    memory, symbols = load_elf(path)
    cpu = CPU(memory)
    cpu.hooks[symbols['multiply']] = multiply
    # Stop at the first vector operation that sets up the RDP gradients.
    stop = next(pc for pc in range(symbols['mode7_origin'], symbols['mode7_width'], 4)
                if cpu.read(pc) >> 26 == 18)
    values = (-4096, -1025, -1024, -1, 0, 1, 1023, 1024, 4095)
    matrices = [(878, 0, 0, 257), (257, 0, 0, -878),
                (257, 0, 0, 271), (-877, 0, 0, 877), (0, 0, 0, 0),
                (32767, 0, 0, -32768), (110, 80, -80, 110), (0, -151, 151, 0)]
    count = 0
    for h, x, row, (a, b, c, d) in itertools.product(values, values, (0, 117, 223), matrices):
        v, y = x, h
        cpu.pattern(count)
        cpu.regs[9], cpu.regs[26] = 1, row
        for i, word in enumerate((h, v, a, b, c, d, x, y)):
            cpu.write(0xb94 + i * 2, word, 2)
        cpu.execute(symbols['draw_mode7_entry'], stop=stop, max_steps=96)
        if b or c or 7 * max(abs(a), abs(d)) > 24 * 256:
            u = a * (h - x) + b * (v - y + row + 1)
            w = c * (h - x) + d * (v - y + row + 1)
        else:
            def clip(delta):
                return delta % 1024 - (1024 if delta < 0 else 0)
            u = (a * clip(h - x)) // 64 * 64
            w = (d * clip(v - y)) // 64 * 64 + d * (row + 1)
        assert cpu.regs[24] & 0xffffffff == (u + 256 * x) & 0xffffffff
        assert cpu.regs[25] & 0xffffffff == (w + 256 * y) & 0xffffffff
        count += 1
    print('Mode 7 register writes and', count, 'linked origins passed')


if __name__ == '__main__':
    registers(sys.argv[1])
    origins(sys.argv[2])
