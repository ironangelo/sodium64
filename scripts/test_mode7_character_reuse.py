#!/usr/bin/env python3
"""Linked Mode7 character-loop proof with independent original byte fixtures.

Reuse the existing scalar CPU interpreter. Only aligned LQV/SPV byte movement
and the unchanged synchronous DMA helpers are supplied here. This is not an
RSP timing, DMA arbitration, RDP rasterization or hardware fidelity model.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import random

from linked_cpu_regression import CPU, load_elf, signed, sx32


SCRN, CHAR, BOUNDS, VRAM = 0xA60, 0xAE0, 0xB60, 0x180000


def word(memory, address):
    address &= 0x1FFFFFFF
    return int.from_bytes(bytes(memory[address+i] for i in range(4)), 'big')


def put(memory, address, value):
    address &= 0x1FFFFFFF
    memory.update((address+i, b) for i, b in enumerate(value.to_bytes(4, 'big')))


def image(path):
    memory, symbols = load_elf(path)
    memory = {(a-0x04000000 if 0x04000000 <= a < 0x04001000 else a): b
              for a, b in memory.items()}
    return memory, symbols


class CopyCPU(CPU):
    def __init__(self, memory, symbols):
        super().__init__(memory.copy())
        self.symbols = symbols
        self.vectors = [bytearray([0xD3]*16) for _ in range(32)]
        self.loads, self.publications, self.commands = [], [], []
        self.vector_words = {}
        for pc in range(symbols['next_subtile'], symbols['finish_tile7'], 4):
            w = word(memory, pc)
            if w >> 26 in (50, 58):
                subtype, element = w >> 11 & 31, w >> 7 & 15
                assert (w >> 26, subtype, element) in ((50, 4, 0), (58, 6, 0))
                self.vector_words[pc & 0x1FFFFFFF] = w
        assert len(self.vector_words) == 16, 'exact eight LQV/eight SPV expected'
        self.hooks[symbols['dma_read']] = self.dma_read
        self.hooks[symbols['dma_write']] = self.dma_write
        self.hooks[symbols['rdp_send']] = self.rdp_send

    def read(self, address, size=4):
        pc = address & 0x1FFFFFFF
        if size == 4 and pc in self.vector_words:
            w = self.vector_words[pc]
            base, vector = w >> 21 & 31, w >> 16 & 31
            scale = 16 if w >> 26 == 50 else 8
            offset = signed(w & 127, 7)*scale
            at = (self.regs[base]+offset) & 0xFFF
            if w >> 26 == 50:
                assert at % 16 == 0 and CHAR <= at < CHAR+128
                self.vectors[vector][:] = self.blob(at, 16)
            else:
                assert at % 8 == 0 and at+8 <= 1024
                for i, value in enumerate(self.vectors[vector][::2]):
                    self.write(at+i, value, 1)
            return 0
        return super().read(address, size)

    def dma_read(self, cpu):
        target, source, length = (cpu.regs[i] & 0xFFFFFFFF for i in (4, 5, 6))
        assert target == CHAR and length == 127
        assert VRAM <= source < VRAM+32768 and (source-VRAM) % 128 == 0
        self.loads.append(source)
        payload = self.blob(source, 128)
        for i, value in enumerate(payload):
            self.write(target+i, value, 1)
        # t0 is dead in this caller. The inherited JR delay slot reads
        # DP_STATUS; neither that status nor DMA/RDP timing is modeled here.
        cpu.regs[8] = 0

    def dma_write(self, cpu):
        source, target, length = (cpu.regs[i] & 0xFFFFFFFF for i in (4, 5, 6))
        assert source == 0 and length in (255, 511, 767, 1023)
        self.publications.append((target, self.blob(source, length+1)))
        cpu.regs[8] = 0

    def rdp_send(self, cpu):
        first, last = (cpu.regs[i] & 0xFFFFFFFF for i in (4, 5))
        assert first < last < 4096
        self.commands.append(self.blob(first, last-first))
        cpu.regs[8] = 0


def texture(memory, symbols, width, height, offset, pattern, seed=0, mutant=None):
    cpu = CopyCPU(memory, symbols)
    cpu.pattern(seed)
    cpu.regs = [sx32(x) for x in cpu.regs]
    cpu.regs[2], cpu.regs[3], cpu.regs[11] = width, height, offset
    cpu.regs[16] = cpu.regs[29] = 0
    cpu.regs[14] = 5  # a coincident incoming tag must not admit stale vectors
    before = cpu.regs.copy()
    cpu.write(symbols['vram_addrs'] & 0xFFF, VRAM)
    for i in range(1024):
        cpu.write(i, 0xC7, 1)
    chars = []
    for y in range(height):
        row = []
        for x in range(width):
            index = y*width+x
            tile = {'same': 5, 'unique': index, 'alternating': index & 1,
                    'paired': index//2, 'rows': y, 'zero': 0, 'ff': 255}[pattern]
            row.append(tile)
            cpu.write(SCRN+1+16*y+2*x+offset, tile, 1)
        chars.append(row)
    for tile in {t for row in chars for t in row}:
        for i in range(64):
            cpu.write(VRAM+tile*128+i*2, (tile*13+i*7+seed*29) & 255, 1)
            cpu.write(VRAM+tile*128+i*2+1, (tile+i+0x51) & 255, 1)
    expected = bytearray([0xC7]*(height*256))
    for y in range(height):
        for x in range(width):
            tile = chars[y][x]
            for row in range(8):
                for column in range(8):
                    expected[(y*8+row)*32+x*8+column] = (
                        tile*13+(row*8+column)*7+seed*29) & 255
    cache = 'mode7_character_ready' in symbols
    entry = symbols['next_subrow']-(16 if cache else 12)
    if mutant == 'missing_invalidation':
        put(cpu.memory, symbols['next_subrow']-4, 0)
    elif mutant == 'always_hit':
        branches = [pc for pc in range(symbols['next_subtile'], symbols['mode7_character_ready'], 4)
                    if word(cpu.memory, pc) >> 26 == 4]
        assert len(branches) == 1
        pc = branches[0]
        put(cpu.memory, pc, (4 << 26) | (word(cpu.memory, pc) & 65535))
    cpu.memory_writes.clear()
    cpu.execute(entry, stop=symbols['finish_tile7'], max_steps=5000)
    assert len(cpu.publications) == len(cpu.commands) == 1
    assert cpu.publications[0][1] == expected, 'independent texture-byte oracle'
    for register in (19, 23, 26, 27, 29):
        assert cpu.regs[register] == before[register], ('live GPR', register)
    assert all(0 <= a < 1024 or CHAR <= a < CHAR+128 or
               a == (symbols['rdp_tile7'] & 0xFFF)+4
               for a, size, value in cpu.memory_writes), 'write ownership'
    order = [tile for row in chars[::-1] for tile in row[::-1]]
    expected_loads = ([tile for i, tile in enumerate(order) if not i or tile != order[i-1]]
                      if cache else order)
    assert cpu.loads == [VRAM+tile*128 for tile in expected_loads], 'ordered character DMAs'
    return cpu.publications, cpu.commands, len(cpu.loads), cpu.steps


def bounds(memory, symbols):
    # Execute the three shortened scalar expressions against independently
    # calculated endpoints, including signed coordinates and wrap boundaries.
    rng = random.Random(0x4D37)
    cases = 0
    for position in (-0x80000000, -32769, -2048, -1, 0, 2047, 32768, 0x7FFFFFFF):
        for _ in range(32):
            cpu = CPU(memory.copy())
            cpu.regs = [0]*32
            cpu.regs[23], cpu.regs[25] = 1, sx32(position)
            cpu.regs[24] = sx32(position)
            cpu.regs[15] = 3
            lo, hi = -rng.randrange(0, 8193), rng.randrange(0, 8193)
            base = BOUNDS
            for d, value in ((0, lo), (4, hi), (8, lo), (12, hi)):
                cpu.write(base+d, value)
            cpu.execute(symbols['next_tile7'], stop=symbols['set_texels'], max_steps=150)
            start = signed(position, 32) >> 11
            low = signed(position+lo, 32) >> 11
            high = signed(position+hi, 32) >> 11
            extent = min(high-low+1, 4)
            assert signed(cpu.regs[2], 32) == signed(extent, 32)
            assert signed(cpu.regs[3], 32) == signed(extent, 32)
            assert signed(cpu.regs[30], 32) == start-low
            assert signed(cpu.regs[28], 32) == start-low
            # The pixel test exercises lengths1..4. Cover all32-bit inputs
            # independently for the algebra used to form LoadBlock's word.
            value = rng.getrandbits(32)
            old = (((value << 7)-1) << 12) & 0xFFFFFFFF
            cpu.regs[3] = sx32(value)
            target = (symbols['rdp_tile7'] & 0xFFF)+20
            stores = [pc for pc in range(symbols['set_texels'], symbols['set_texels']+32, 4)
                      if word(memory, pc) >> 26 == 43 and word(memory, pc) & 65535 == target]
            assert len(stores) == 1
            cpu.execute(symbols['set_texels'], stop=stores[0]+4, max_steps=10)
            assert cpu.read(target) == old | 0x01000200
            cases += 1
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--baseline', type=Path)
    parser.add_argument('--json-output', type=Path)
    args = parser.parse_args()
    memory, symbols = image(args.candidate)
    assert 'mode7_character_ready' in symbols, 'candidate cache path required'
    baseline = image(args.baseline) if args.baseline else None
    cases, bytes_checked, totals = 0, 0, Counter()
    for width in range(1, 5):
        for height in range(1, 5):
            for offset in (0, 2, 4, 6):
                for pattern in ('same', 'unique', 'alternating', 'paired', 'rows', 'zero', 'ff'):
                    for seed in (0, 1):
                        result = texture(memory, symbols, width, height, offset, pattern, seed)
                        if baseline:
                            old = texture(*baseline, width, height, offset, pattern, seed)
                            assert result[:2] == old[:2], 'baseline output/commands'
                        totals[pattern+'_requests'] += width*height
                        totals[pattern+'_loads'] += result[2]
                        cases += 1
                        bytes_checked += height*256
    mutants = []
    for mutant, pattern in (('missing_invalidation', 'same'), ('always_hit', 'unique')):
        try:
            texture(memory, symbols, 4, 4, 6, pattern, mutant=mutant)
        except AssertionError as error:
            assert str(error) == 'independent texture-byte oracle', str(error)
            mutants.append(mutant)
        else:
            raise AssertionError('emitted mutation escaped: '+mutant)
    report = {'status': 'PASS', 'cases': cases, 'texture_bytes_checked': bytes_checked,
              'bounds_cases': bounds(memory, symbols), 'emitted_mutants_rejected': mutants,
              'character_requests_and_reads': dict(totals),
              'paired_baseline': bool(baseline), 'cache_scope': 'one output texture',
              'authority': 'linked scalar flow, aligned LQV/SPV bytes, ordered synchronous DMA calls, ownership; no RDP or timing model'}
    if args.json_output:
        args.json_output.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
