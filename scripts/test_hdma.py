#!/usr/bin/env python3
"""Replay linked HDMA against byte-at-a-time SNES register writes."""
from itertools import product
from pathlib import Path
import sys

from linked_cpu_regression import CPU, load_elf, signed


OFFSETS = ((0,), (0, 1), (0, 0), (0, 0, 1, 1), (0, 1, 2, 3),
           (0, 1, 0, 1), (0, 0), (0, 0, 1, 1))


class ChannelBus(CPU):
    def write(self, address, value, size=4):
        if 0x7E0000 <= address <= 0x800010:
            assert size == 1 and self.memory[self.disable] == 1
            self.writes.append((address, value & 255))
            return
        super().write(address, value, size)

    def read(self, address, size=4):
        if 0x7E0000 <= address <= 0x800010:
            assert size == 1 and self.memory[self.disable] == 1
            self.reads.append(address)
            # ROM refills and I/O exceptions may use a0 and t0-t3.
            for reg in (4, 8, 9, 10, 11):
                self.regs[reg] = 0x12340000 + reg
            return self.source[address]
        return super().read(address, size)


def check(elf):
    memory, s = load_elf(elf)
    cpu = ChannelBus(memory)
    cpu.disable = s['io_disable'] & 0x1FFFFFFF
    cpu.enforce_hilo_spacing = True
    total = 0

    def transfer(ch, mode, port, lines, reload, payload):
        nonlocal total
        bit = 1 << ch
        table, indirect = 0x7EFFFF, 0x7FFFFF
        cpu.pattern()
        cpu.regs[21] = 200
        cpu.reads = []
        cpu.source = {}
        cpu.write(s['io_disable'], 0, 1)
        cpu.write(s['hdma_mask'], bit, 1)
        cpu.write(s['end_mask'], 0, 1)
        cpu.write(s['dmapx'] + ch, mode, 1)
        cpu.write(s['bbadx'] + ch, port, 1)
        cpu.write(s['ntrlx'] + ch, lines, 1)
        cpu.write(s['a2abx'] + ch * 4, table)
        cpu.write(s['dastbx'] + ch * 4, indirect)
        matrix = [0x8010, 0x8101, 0x0203, 0x0405]
        for i, word in enumerate(matrix):
            cpu.write(s['m7a'] + 2 * i, word, 2)
        latch, mpy, dirty, wh0 = 0xB9, 0xABCDEF01, 0x42, 0xEA
        cpu.write(s['m7_old'], latch, 1)
        cpu.write(s['mpy'], mpy)
        cpu.write(s['sect_status'], dirty, 2)
        cpu.write(s['whx'], wh0, 1)

        # Model one line, including the different pointer update rules.
        counter = (lines - 1) & 255
        first = (counter & 127) == 0
        if first:
            counter = reload
            cpu.source[table] = reload
            table += 1
        enabled = not (first and not counter)
        if enabled and (first or counter & 128):
            offsets = OFFSETS[mode & 7]
            if mode & 64:
                if first:
                    cpu.source[table] = 0xFE
                    cpu.source[table + 1] = 0x3F
                    table += 2
                    indirect = 0x7F3FFE
                start = indirect
                indirect += len(offsets)
            else:
                start = table
                table = table & 0xFF0000 | (table + len(offsets)) & 0xFFFF
            for i, (offset, byte) in enumerate(zip(offsets, payload)):
                cpu.source[start + i] = byte
                if port == 0x26:
                    if byte != wh0:
                        dirty = 0x100
                    wh0 = byte
                    continue
                index = port - 0x1B + offset
                matrix[index] = (byte << 8) | latch
                latch = byte
                dirty |= 0x100
                if index <= 1:
                    mpy = signed(matrix[0], 16) * signed(matrix[1] >> 8, 8) & 0xFFFFFFFF

        cpu.memory_writes.clear()
        cpu.execute(s['trigger_hdma'], max_steps=480)
        assert cpu.reads == list(cpu.source)
        assert cpu.regs[21] == 200 - 8 * len(cpu.reads)
        assert cpu.read(s['io_disable'], 1) == 0
        assert cpu.read(s['hdma_mask'], 1) == (bit if enabled else 0)
        assert cpu.read(s['end_mask'], 1) == (0 if enabled else bit)
        assert cpu.read(s['ntrlx'] + ch, 1) == counter
        assert cpu.read(s['a2abx'] + ch * 4) == table
        assert cpu.read(s['dastbx'] + ch * 4) == indirect
        assert cpu.read(s['sect_status'], 2) == dirty
        assert cpu.read(s['whx'], 1) == wh0
        assert cpu.read(s['m7_old'], 1) == latch
        assert cpu.read(s['mpy']) == mpy
        assert [cpu.read(s['m7a'] + 2 * i, 2) for i in range(4)] == matrix
        total += 1

    states = [(1, 0), (1, 0x90), (0x81, 1), (2, 0), (0x82, 0), (0, 0)]
    for ch, mode, (lines, reload) in product(range(8), range(8), states):
        for flags in (0, 0x40):
            for port in ((0x1B, 0x1C, 0x1D, 0x1E, 0x26) if mode in (2, 6) else (0x1B,)):
                transfer(ch, flags | mode, port, lines, reload, (0x25, 0x80, 0xFE, 0x75))
    # Read the product back on another channel. A reversed transfer
    # with the same mode bits must still go through the read handlers.
    for mode in (2, 6):
        for port in range(0x1B, 0x1F):
            cpu.pattern()
            cpu.regs[21] = 128
            cpu.reads, cpu.writes = [], []
            cpu.source = {0x7E0020: 0x81, 0x7E0021: 0x7F}
            cpu.write(s['hdma_mask'], 0x81, 1)
            cpu.write(s['mpy'], 0xFAC3, 4)
            cpu.write(s['m7a'], 0x8000, 2)
            cpu.write(s['m7b'], 0xFF20, 2)
            for channel, flags, dest in ((0, mode, port), (7, mode | 0x80, 0x34)):
                cpu.write(s['ntrlx'] + channel, 0x82, 1)
                cpu.write(s['dmapx'] + channel, flags, 1)
                cpu.write(s['bbadx'] + channel, dest, 1)
                cpu.write(s['a2abx'] + 4 * channel, 0x7E0020 + channel * 16)
            cpu.execute(s['trigger_hdma'], max_steps=480)
            byte = {0x1B: 0x7F, 0x1C: 0}.get(port, 0xC3)
            assert cpu.reads == [0x7E0020, 0x7E0021]
            assert cpu.writes == [(0x7E0090, byte), (0x7E0091, byte)]
            assert cpu.regs[21] == 96 and cpu.read(s['io_disable'], 1) == 0
            total += 1
    print(f"HDMA PASS, {total} channel cases")


if __name__ == '__main__':
    check(Path(sys.argv[1]))
