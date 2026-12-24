#!/usr/bin/env python3
"""Check Mode 1 layer deferral in the linked CPU and both RSP banks.

The RSP test intercepts the DP command at the send boundary. It checks
geometry and layer control, without modelling the rasterizer or timing.
"""
import argparse
from pathlib import Path

from linked_cpu_regression import CPU, load_elf


def vcount(elf):
    """The final IRQ flag store now occupies the jump's delay slot."""
    memory, symbols = load_elf(elf)
    cpu = CPU(memory)
    for mask in (0, 0x10, 0x20, 0x30):
        for disabled in (0, 4):
            calls = []
            cpu.pattern()
            cpu.write(symbols['nmitimen'], mask, 1)
            cpu.write(symbols['timeup'], 0, 1)
            cpu.regs[20] = 0x200 | disabled
            cpu.memory_writes.clear()
            cpu.hooks[symbols['trigger_nmi']] = lambda c: calls.append(c.regs[5])
            cpu.execute(symbols['vcount_irq'], stop=symbols['run_line'], max_steps=32)
            active = mask != 0 and disabled == 0
            assert calls == ([4] if active else [])
            assert cpu.read(symbols['timeup'], 1) == (128 if active else 0)
            assert len(cpu.memory_writes) == int(active)


def black_main(elf):
    """Only the submitted TM byte may change, with full addition proven."""
    memory, symbols = load_elf(elf)
    cpu = CPU(memory)
    cases = 0
    for slot in (0, 4):
        base = cpu.read(symbols['sect_queues'] + slot)
        obj = cpu.read(symbols['oam_queues'] + slot)
        last = base + 2 * 64
        # A zero-height OAM descriptor, an upper strip, then a lower strip.
        cpu.write(base + 62, 0x4000, 2)
        cpu.write(base + 64 + 63, 80, 1)
        cpu.write(last + 63, 224, 1)
        cpu.write(last + 61, 1, 1)
        cpu.write(last + 55, 2, 1)
        cpu.write(last + 56, 0x21021300)
        cpu.write(last + 42, 0x7c, 1)
        cpu.write(last + 16, 3, 2)
        cpu.write(symbols['section_ptr'], last + 128)
        cpu.write(symbols['oam_ptr'], obj + 544)
        cpu.write(symbols['vblank_line'], 225, 1)
        cpu.write(symbols['layer_set'], 0, 1)
        # Color in palette zero is allowed only through the empty tile.
        cpu.write(symbols['cgram'] + 2, 31, 2)
        cpu.write(symbols['vram'] + 0xf800, 0x0401, 2)
        for i in range(128):
            cpu.write(obj + 4 * i, 0x10003000)

        def run(accept, address, value, size=1):
            nonlocal cases
            previous = cpu.read(address, size)
            cpu.write(address, value, size)
            cpu.pattern()
            cpu.regs[13] = slot
            saved = cpu.regs.copy()
            cpu.memory_writes.clear()
            cpu.execute(symbols['fold_black_main'], max_steps=15000)
            changes = [((last + 58) & 0x1fffffff, 1, 0x12)] if accept else []
            assert cpu.memory_writes == changes, (slot, hex(address), value)
            assert cpu.regs[12:15] == saved[12:15]
            cpu.write(last + 58, 0x13, 1)
            cpu.write(address, previous, size)
            cases += 1

        for y in (0, 223, 224, 240, 241, 255):
            run(224 <= y <= 240, obj + 508, y << 24, 4)
        run(True, symbols['vram'] + 0xfffe, 0xffff, 2)
        run(False, symbols['vram'] + 0xfffe, 0xe001, 2)
        run(False, symbols['vram'] + 0x601f, 1)
        run(False, symbols['cgram'] + 254, 1, 2)
        run(False, symbols['oam_ptr'], obj + 1088, 4)
        run(False, symbols['layer_set'], 4)
        run(False, symbols['vblank_line'], 240)
        run(False, base + 62, 0)
        for offset in (38, 40, 42, 50, 55, 56, 57, 58, 59, 60, 61, 62, 63):
            run(False, last + offset, cpu.read(last + offset, 1) ^ 1)
        run(False, last + 52, 0x10)
    return cases


def producer(elf):
    memory, symbols = load_elf(elf)
    cpu = CPU(memory)
    cases = 0

    def run(accept, *, section=3, flip=40, flags=0, pending=0, events=(0,),
            overflow=0, height=1, end=23, mode=8, math=0, current=0, windows=0, live=8,
            start=20):
        nonlocal cases
        base = cpu.read(symbols['sect_queues'] + slot)
        stream = cpu.read(symbols['hcomp_cgram_event_queues'] + slot)
        record = base + section * 64
        cpu.write(symbols['queue_id'], slot, 1)
        cpu.write(symbols['bg_mode'], live, 1)
        cpu.write(symbols['section_ptr'], record + 64)
        for offset in range(-64, 64, 8):
            cpu.write(record + offset, 0, 8)
        if section >= 2:
            cpu.write(record - 65, start - height, 1)
        cpu.write(record - 1, start, 1)
        cpu.write(record - 2, flags, 1)
        for pointer in (record - 64, record):
            cpu.write(pointer + 61, mode, 1)
            cpu.write(pointer + 56, math, 1)
            cpu.write(pointer + 59, windows >> 8, 1)
            cpu.write(pointer + 60, windows & 255, 1)
        cpu.write(record + 62, current, 1)
        cpu.write(record + flip, cpu.read(record + flip, 1) ^ 1, 1)
        words = [0x12348000, 0x44558000]
        words.extend(0x23450000 | offset for offset in events)
        words += [0x77ff8000] + [0xaffe0038] * pending
        for index, word in enumerate(words):
            cpu.write(stream + index * 4, word)
        cpu.write(symbols['hcomp_cgram_event_ptr'], stream + 4 * len(words))
        cpu.write(symbols['hcomp_cgram_event_overflow'], overflow, 1)
        cpu.pattern()
        saved = cpu.regs.copy()
        cpu.regs[4] = end + 1
        cpu.memory_writes.clear()
        cpu.execute(symbols['make_section'], stop=symbols['section_init'], max_steps=1000)
        actual = cpu.read(record - 2, 1), cpu.read(record + 62, 1)
        expected = (flags | 32, flags + height) if accept else (flags, current)
        assert actual == expected, (slot, actual, expected, flip, events, flags)
        assert all(cpu.regs[i] == saved[i] for i in (*range(12, 32), 2, 3, 5, 6, 7))
        assert cpu.read(record + 63, 1) == end
        assert len(cpu.memory_writes) == (3 if accept else 1)
        cases += 1

    for slot in (0, 4):
        for index in range(62):
            run(index in (40, 41), flip=index)
        for flags in range(256):
            run(flags < 31, flags=flags)
        # Every typed event remains in the replay stream. Only the two
        # flag bytes and end line may be written, regardless of palette.
        for address in range(0, 2048, 8):
            run(True, events=(address,))
        for events in ((), (0, 0), (8, 0), (0, 8), (2040, 8, 728, 0, 8)):
            run(True, events=events)
            run(False, events=events, flip=14)
        for height in (-1, 0, 1, 2, 7, 8, 30, 31, 32, 33, 64, 110):
            for flags in range(33):
                run(height > 0 and flags + height <= 31, start=110, end=224,
                    height=height, flags=flags, events=(8, 0))
        for pending in (0, 1, 2, 5, 47):
            run(True, pending=pending)
        for section in (1, 2, 3, 8, 200):
            run(section >= 2, section=section)
        for flags in (64, 128, 192):
            run(False, current=flags)
        for mode in range(256):
            run(mode == 8, mode=mode)
            run(mode == 8, live=mode)
        for windows in (1, 256, 65535):
            run(False, windows=windows)
        run(False, overflow=1)
        run(False, math=32)
        run(False, height=0)
        run(True, height=2)
        run(False, end=19)
        run(False, end=20)
    return cases


def palette_replay(elf):
    """Run two sections, including one deferral, from frame setup to layers."""
    memory, symbols = load_elf(elf)
    for offset in range(4096):
        memory[offset] = memory.get(offset | 0x4000000, 0)
    frame = symbols['rdp_frame'] & 4095
    fill = symbols['rdp_fill'] & 4095
    for slot in (0, 4):
        cpu = CPU(memory.copy())
        cpu.regs[29] = slot
        palette = cpu.read((symbols['palette_ptr'] & 4095) + slot)
        queue = cpu.read((symbols['section_ptr'] & 4095) + slot)
        shadow, tape = 0x120000, 0x130000
        cpu.write(0xe98 + slot, shadow)
        cpu.write(0xea0, tape)
        cpu.write(0xbd0 + slot, 224)
        cpu.write(0xbc8 + slot, 8)
        for i, (color, flags, end) in enumerate(((0xf800, 32, 3), (0x07c0, 3, 8))):
            section = queue + i * 64
            cpu.write(section + 40, color, 2)
            cpu.write(section + 61, 8, 1)
            cpu.write(section + 62, flags, 1)
            cpu.write(section + 63, end, 1)
        words = (0x11110008, 0x22220000, 0x00018000, 0x33330008, 0x444407f8, 0x00018000)
        for i, word in enumerate(words):
            cpu.write(tape + 4 * i, word)
        seen = []

        def dma_read(c):
            dst, src, count = c.regs[4:7]
            c.write(dst, c.read(src, count + 1), count + 1)

        def dma_write(c):
            src, dst, count = c.regs[4:7]
            assert count == 7 and shadow <= dst < shadow + 2048
            seen.append(('shadow', dst - shadow, c.read(src, 8)))

        def send(c):
            start, end = c.regs[4:6]
            if start == frame:
                assert end == fill
                seen.append(('palette', c.read(start + 12)))
            else:
                assert start == fill and end == fill + 56
                seen.append(('fill', c.read(start + 20)))

        cpu.hooks[symbols['dma_read']] = dma_read
        cpu.hooks[symbols['dma_write']] = dma_write
        cpu.hooks[symbols['rdp_send']] = send
        # Start at the framebuffer load immediately before the frame command.
        cpu.execute(symbols['next_section'] - 9 * 4, stop=symbols['next_layer'], max_steps=500)
        assert seen == [
            ('palette', palette), ('shadow', 8, 0x1111111111111111),
            ('shadow', 0, 0x2222222222222222), ('fill', 0xf80000ff),
            ('shadow', 8, 0x3333333333333333), ('shadow', 2040, 0x4444444444444444),
            ('fill', 0x00f800ff),
        ], seen
        assert cpu.read(0xea0) == tape + 4 * len(words)
        assert cpu.regs[26:28] == [0, 8]


def renderer(elf):
    memory, symbols = load_elf(elf)
    # Map the scalar DMEM operands into the simulator's low address page.
    for offset in range(4096):
        memory[offset] = memory.get(offset | 0x4000000, 0)
    cpu = CPU(memory)
    dp = symbols['rdp_fill'] & 4095
    cases = 0
    for start in (0, 1, 2, 7, 8, 30, 31, 32, 109, 221):
        for border in (8, 16):
            for flags in (0, 32, 64, 128, 192):
                limit = min(start, 31) if flags in (0, 32) else 0
                for deferred in range(limit + 1):
                    cpu.pattern()
                    cpu.regs[26:28] = [start, start + 1]
                    cpu.regs[29] = 0
                    cpu.write(0xbbe, flags | deferred, 1)
                    cpu.write(0xbbd, 8, 1)
                    cpu.write(0xbc8, border)
                    cpu.write(0xba6, 0, 2)
                    cpu.write(0xba8, 0x932e, 2)
                    cpu.write(0xbb8, 0xc2, 1)
                    seen = []

                    def observe(c):
                        assert c.regs[4:6] == [dp, dp + 56]
                        seen.append(tuple(c.read(dp + i, 2) & 0xfff for i in (10, 14, 38, 34)))
                        assert c.read(dp + 20) == (255 if flags & 128 else 0x9060b8ff)
                        c.regs[8] = 0

                    cpu.hooks[symbols['rdp_send']] = observe
                    target = 'next_section' if flags & 0xa0 else 'next_layer'
                    cpu.execute(symbols['oam_skip'], stop=symbols[target], max_steps=200)
                    top = 4 * (border + start)
                    assert seen == [(top - 4 * deferred, top + 4, top, top + 4)]
                    assert cpu.regs[26:28] == [start - deferred, start + 1]
                    cases += 1
    return cases


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('elf', type=Path)
    args = parser.parse_args()
    vcount(args.elf)
    print('black_main_cases', black_main(args.elf))
    print('producer_cases', producer(args.elf))
    for bank in ('rsp_main', 'rsp_mode7'):
        palette_replay(args.elf.parent / 'src' / (bank + '.elf'))
        print(bank, renderer(args.elf.parent / 'src' / (bank + '.elf')))
