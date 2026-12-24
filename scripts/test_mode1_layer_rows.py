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


def window_submission(elf):
    """Prove queue ownership and reject non-uniform windows before the RSP sees them."""
    memory, symbols = load_elf(elf)
    cpu = CPU(memory)
    cpu.allow_rcp_writes = True
    chart = 0xa4000de8
    normal = bytes.fromhex('068081090882494883460000')
    clipped = bytes.fromhex('094980810882488340000000')
    palette = symbols['hcomp_cgram_event_count']
    cpu.write(symbols['vblank_line'], 225, 1)
    cpu.write(symbols['fb_border'], 8, 1)
    cpu.write(symbols['layer_set'], 0, 1)
    cpu.write(symbols['hcomp_cgram_event_overflow'], 0, 1)
    cpu.write(palette, 4, 2)
    for i in range(0, 29 * 64, 8):
        cpu.write(symbols['vram'] + i, 0x2000200020002000, 8)

    for slot in (0, 4):
        base = cpu.read(symbols['sect_queues'] + slot)
        for first in (0, 20):
            for i, end in enumerate((first, 82, 224)):
                p = base + 64 * i
                for offset in range(0, 64, 8):
                    cpu.write(p + offset, 0, 8)
                cpu.write(p + 36, 0x00331086)
                cpu.write(p + 46, 0x42fa if i else 0xff00, 2)
                cpu.write(p + 52, 0x23000012)
                cpu.write(p + 56, 0x20021502)
                cpu.write(p + 60, 0x15080000 | (0 if i else 0x4000) | end)
            original = cpu.blob(base, 192)
            expected = bytearray(original)
            expected[38:42] = b'\0\0\x10\x86'
            expected[57:61] = bytes([23, 0, 0, 0])
            expected[63] = 224
            cpu.pattern()
            cpu.regs[13:15] = [slot, slot ^ 4]
            framebuffer = cpu.regs[4]
            saved = cpu.regs[12:15]
            cpu.memory_writes.clear()
            cpu.cache_ops.clear()
            cpu.execute(symbols['clip_check'])
            assert base & 15 == 0 and base >> 29 == 5
            assert cpu.cache_ops == [(0x11, (base ^ 0x20000000) + off) for off in range(0, 192, 16)]
            assert cpu.regs[3] == 192 and not cpu.memory_writes
            cpu.execute(symbols['clip_submit'])
            assert cpu.regs[12:15] == saved
            assert cpu.read(0xa4000e94) == symbols['rsp_clip_text_start']
            assert cpu.read(0xa4000f44) == 192 and cpu.read(0xa4000f64) == first
            assert cpu.blob(chart, 12) == clipped
            assert cpu.blob(base, 192) == expected
            memory.update(enumerate(original, base & 0x1fffffff))
            for address in (base + 2, base + 52, base + 57, base + 61, base + 62,
                            base + 64 + 62, base + 191, symbols['vram'] + 1854,
                            symbols['layer_set'], symbols['hcomp_cgram_event_overflow'], palette + 1):
                old = cpu.read(address, 1)
                cpu.write(address, old ^ (32 if address == symbols['vram'] + 1854 else 1), 1)
                cpu.memory_writes.clear()
                cpu.execute(symbols['clip_check'])
                assert not cpu.memory_writes and not cpu.regs[3], hex(address)
                cpu.execute(symbols['clip_submit'])
                assert cpu.read(0xa4000e94) == symbols['rsp_mode7_text_start'] + 0x3a8
                assert cpu.blob(chart, 12) == normal and cpu.regs[12:15] == saved
                cpu.write(address, old, 1)
            assert cpu.blob(base, 192) == original
            cpu.execute(symbols['clip_frame'], stop=symbols['update_menu'])
            assert cpu.regs[4] == framebuffer and cpu.regs[12:15] == saved
            assert cpu.blob(base, 192) == expected


            cpu.pattern()
            cpu.regs[13:15] = [slot, slot ^ 4]
            for i in range(3):
                p = base + i * 64
                cpu.write(p + 36, 0x03330000)
                cpu.write(p + 40, 0, 2)
                cpu.write(p + 52, 0x33000002)
                cpu.write(p + 56, 0xb3001600)
                cpu.write(p + 60, 0x16, 1)
                cpu.write(p + 63, (first, 82, 224)[i], 1)
            for offset in (36, 39, 52, 55, 56, 57, 58, 60, 64 + 16):
                old = cpu.read(base + offset, 1)
                cpu.write(base + offset, old ^ 1, 1)
                cpu.execute(symbols['clip_check'])
                assert cpu.regs[3] == 0
                cpu.write(base + offset, old, 1)
            cpu.execute(symbols['clip_frame'], stop=symbols['update_menu'])
            assert cpu.blob(chart, 12) == bytes.fromhex('068081098249834640000000')
            assert cpu.blob(base + 57, 4) == bytes([22, 0, 0, 0])
            assert cpu.read(base + 63, 1) == 224
            assert cpu.regs[4] == framebuffer and cpu.regs[12:15] == saved
            cpu.pattern()
            cpu.regs[13:15] = [slot, slot ^ 4]
            cpu.regs[3] = 0
            cpu.execute(symbols['clip_submit'])
            assert cpu.blob(chart, 12) == normal
            assert cpu.read(0xa4000e94) == symbols['rsp_mode7_text_start'] + 0x3a8
            assert cpu.regs[4] == framebuffer and cpu.regs[12:15] == saved


def color_addition(elf):
    """Exercise both queues, including the pre-HALT proof and the next ordinary frame."""
    memory, s = load_elf(elf)
    cpu = CPU(memory)
    cpu.allow_rcp_writes = True
    chart = 0xa4000de8
    normal = bytes.fromhex('06808109088249488346000000000000')
    add = bytes.fromhex('06808109824983c0d8f00848ff002000')
    half = bytes.fromhex('06808109824983900848a84600002000')
    masked = bytes.fromhex('06808109824983900848a84640002000')
    for slot in (0, 4):
        rows = cpu.read(s['sect_queues'] + slot)
        obj = cpu.read(s['oam_queues'] + slot)
        for i in range(0, 512, 4):
            cpu.write(obj + i, 0xe0000000)  # Low palette, outside the visible area.
        for i in range(0, 29 * 64, 8):
            cpu.write(s['vram'] + i, 0, 8)
        for i in (0, 8):
            cpu.write(s['vram'] + 0x2000 + i, 0, 8)
        cpu.write(s['layer_set'], 0, 1)
        cpu.write(s['frame_done'], 0, 1)
        cpu.write(s['hcomp_cgram_event_overflow'], 0, 1)
        cpu.write(s['vblank_line'], 225, 1)
        cpu.write(s['fb_border'], 8, 1)
        cpu.write(chart + 12, 0)
        for target in (half, add, masked):
            ends = (0, 60, 224) if target == masked else (0, 224)
            length = 64 * len(ends)
            cpu.write(s['hcomp_cgram_event_count'], len(ends) + 1, 2)
            for i, end in enumerate(ends):
                p = rows + 64 * i
                for j in range(0, 64, 8):
                    cpu.write(p + j, 0, 8)
                cpu.write(p + 16, 0x0100, 2)
                cpu.write(p + 40, 0x4cd2, 2)
                cpu.write(p + 46, 0x40af if i == 1 else 0xff00, 2)
                cpu.write(p + 52, 0x82)
                cpu.write(p + 56, 0x32011600 if target == add else 0x72011600)
                cpu.write(p + 60, 0x00080000 | (0 if i else 0x4000) | end)
                if target == masked:
                    cpu.write(p + 36, 0x0333, 2)
                    cpu.write(p + 52, 0x33, 1)
                    cpu.write(p + 59, 0x0116, 2)
            original = cpu.blob(rows, length)
            for fault in (None, obj + 508, s['vram'] + 1855, s['vram'] + 0x200f,
                          rows + 4, rows + 50, rows + 55, rows + 61, rows + 64 + 62,
                          rows + length - 1, s['layer_set'], s['frame_done'], s['fb_border'],
                          s['hcomp_cgram_event_count'] + 1, s['hcomp_cgram_event_overflow']):
                memory.update(enumerate(original, rows & 0x1fffffff))
                if fault is not None:
                    prev = cpu.read(fault, 1)
                    cpu.write(fault, prev ^ (0x20 if fault in (obj + 508, rows + 50) else 1), 1)
                cpu.pattern()
                cpu.regs[13:15] = [slot, slot ^ 4]
                saved = cpu.regs[12:15]
                cpu.memory_writes.clear()
                cpu.cache_ops.clear()
                cpu.execute(s['half_screen'])
                assert not cpu.memory_writes and cpu.regs[12:15] == saved
                assert cpu.regs[8] & 0xffffffff == s['vram']
                assert cpu.regs[3] == (length if fault is None else 0), fault
                if fault is None:
                    assert cpu.cache_ops == [(0x11, (p ^ 0x20000000) + i)
                                             for p, size in ((rows, length), (obj, 512))
                                             for i in range(0, size, 16)]
                previous = cpu.read(chart + 12)
                cpu.regs[4] = 0x1234
                cpu.execute(s['half_install'], stop=s['update_menu'])
                assert cpu.regs[12:15] == saved and cpu.regs[4] == 0x1234
                assert cpu.blob(chart, 16) == (target if fault is None else normal)
                irq = [v for a, _, v in cpu.memory_writes if a == 0x4300000]
                assert irq == ([0x800] if previous >> 31 else [])
                if fault is not None:
                    cpu.write(fault, prev, 1)
                    assert cpu.blob(rows, length) == original
                elif target == masked:
                    assert cpu.read(0xa4000f44) == length and cpu.read(0xa4000f64) == 0
                    assert cpu.read(0xa4000e94) == s['rsp_clip_text_start']
                    assert cpu.blob(rows + 57, 4) == bytes([23, 0, 0, 0])
                    assert cpu.read(rows + 63, 1) == 224 and cpu.blob(rows + 64, 128) == original[64:]
                else:
                    if target == add:
                        assert cpu.read(0xa4000f40) == s['rsp_clip_text_start']
                    for p in (rows, rows + 64):
                        assert cpu.read(p + 57, 2) == (0x1700 if target == add else 0x17)


def covered_addition(elf):
    """Only opaque BG2 colors receive BG1, even when the tile itself is black."""
    memory, s = load_elf(elf)
    cpu = CPU(memory)
    cpu.allow_rcp_writes = True
    chart = 0xa4000de8
    ordinary = bytes.fromhex('06808109088249488346000000000000')
    covered = bytes.fromhex('0949c0d8f00c4cff00000000ff000000')
    settings = dict(vblank_line=225, fb_border=8, brightness=16, layer_set=0,
                    hcomp_cgram_event_overflow=0, frame_done=0)
    for slot in (0, 4):
        rows = cpu.read(s['sect_queues'] + slot)
        pal = cpu.read(s['pal_queues'] + slot)
        cpu.write(chart + 12, 0)
        for key, value in settings.items():
            cpu.write(s[key], value, 1)
        cpu.write(s['hcomp_cgram_event_count'], 2, 2)
        for i in range(128):
            cpu.write(pal + i*8, 1, 2)
        # Occupy each successive choice until every color is in use.
        for used, invalid in ((0, 59), (1, 56), (128, 63)):
            for i in range(used):
                cpu.write(pal + i*8, 0xf83f - i*2, 2)
            original = cpu.blob(pal, 1024)
            for fail in (False, True):
                for i in range(0, 64, 8):
                    cpu.write(rows + i, 0, 8)
                cpu.write(rows + 55, 2, 1)
                cpu.write(rows + 56, 0x02010200, 4)
                cpu.write(rows + 60, 0x000340e0, 4)
                if fail:
                    cpu.write(rows + invalid, 1, 1)
                before = bytearray(cpu.blob(rows, 64))
                cpu.pattern()
                cpu.regs[13:15] = [slot, slot ^ 4]
                saved = cpu.regs[12:15]
                cpu.execute(s['half_screen'])
                assert cpu.regs[3] == 0 and cpu.blob(rows, 64) == before
                cpu.regs[4] = 0x1234
                cpu.memory_writes.clear()
                cpu.execute(s['half_install'], stop=s['update_menu'])
                assert cpu.regs[12:15] == saved and cpu.regs[4] == 0x1234
                assert cpu.blob(pal, 1024) == original
                assert cpu.blob(chart, 16) == (ordinary if fail else covered)
                if fail:
                    assert (0x4300000, 4, 0x800) in cpu.memory_writes
                else:
                    assert cpu.read(0xa4000f40) == s['rsp_clip_text_start']
                    marker = cpu.read(rows + 40, 2)
                    assert marker & 1 and marker not in {cpu.read(pal + i*8, 2) for i in range(128)}
                    before[40:42] = marker.to_bytes(2, 'big')
                    before[57:59] = bytes([3, 0])
                    before[61] = 8
                assert cpu.blob(rows, 64) == before


def window_fill(build, blended=False):
    """Run the linked scalar overlay with synthetic DMA and check every exterior span."""
    text = CPU(load_elf(build / 'rsp_clip.elf')[0]).blob(0xa4001000, 1000)
    for bank, slot in (('rsp_main', 0), ('rsp_mode7', 4)):
        dmem = CPU(load_elf(build / (bank + '.elf'))[0]).blob(0xa4000000, 4096)
        c = CPU(dict(enumerate(dmem)))
        c.memory.update(enumerate(text, 0x13a8))
        c.pattern()
        c.regs[23] = 0x17 if blended else 0x16 if slot else 0x17
        if blended:
            c.write(0xdf4, 0x40002000)
        c.regs[25], c.regs[29] = 0x1f94, slot
        c.write(0xbf8 + slot, 0x10040)
        c.write(0xbc8 + slot, 16)
        c.write(0xf64, int(not slot))
        c.write(0xf44, (224 + int(bool(slot))) * 64)
        bounds = [(255, 0), (0, 255), (0, 0), (255, 255), (4, 213), (111, 111)]
        commands = []

        class Transfers(dict):
            row = 0

            def __setitem__(self, reg, value):
                super().__setitem__(reg, value)
                if reg == 2:
                    assert self[0] == 0x3c0 and value == 63
                    assert self[1] == 0x10000 + (self.row + int(bool(slot))) * 64
                    a, b = bounds[self.row % len(bounds)]
                    self.row += 1
                    c.memory[0x3ee], c.memory[0x3ef] = a, b
                    c.memory[0x3ff] = 224 if self.row == 1 and not slot else self.row
                if reg == 9:
                    assert self[8] == 64 and 64 < value <= 0x3c0 and value % 8 == 0
                    commands.extend(c.read(i, 8) for i in range(64, value, 8))

        c.cp = Transfers()
        c.execute(0x1788, stop=0x1f94, max_steps=30000)
        resume = 3 if blended else 0 if slot else 2
        assert c.cp.row == 224 and (c.regs[2], c.regs[11], c.regs[29]) == (0x46, resume, slot)
        assert c.read(0xe80, 2) == 0x2000
        assert commands[2] == 0x3a000000000000ff
        expected = []
        for y in range(224):
            a, b = bounds[y % len(bounds)]
            for left, right in ([(0, 256)] if a > b else [(0, a), (b + 1, 256)]):
                if left != right:
                    expected.append(0x3600000000000000 | ((right + 12) << 46) | ((y + 17) << 34)
                                    | ((left + 12) << 14) | ((y + 16) << 2))
        assert commands[4:-2] == expected


def blank_tail(elf):
    """Early INIDISP already has a blank marker. Finish it at the visible bound."""
    memory, symbols = load_elf(elf)
    c = CPU(memory)
    for slot in (0, 4):
        addr = c.read(symbols['sect_queues'] + slot)
        events = c.read(symbols['hcomp_cgram_event_queues'] + slot)
        for height in (225, 240):
            for line in (211, 216, height - 1, height):
                early = line < height
                for i in range(0, 192, 8):
                    c.write(addr + i, 0, 8)
                c.write(symbols['queue_id'], slot, 1)
                c.write(symbols['section_ptr'], addr + 64)
                c.write(symbols['hcomp_cgram_event_ptr'], events + 4)
                c.write(symbols['hcomp_cgram_event_count'], 1, 2)
                c.write(symbols['cur_line'], line, 2)
                c.write(symbols['vblank_line'], height, 1)
                for var in ('stat_flags', 'frame_done', 'skipped_set', 'hvbjoy', 'split_line'):
                    c.write(symbols[var], 0, 1)
                c.pattern()
                c.regs[5] = 0x80
                c.execute(symbols['write_inidisp' if early else 'rsp_frame'],
                          stop=symbols['palette_ready'])
                assert c.read(addr + 63, 1) == line - 1
                assert c.read(addr + 126, 1) == (128 if early else 0)
                assert c.read(addr + 127, 1) == (height - 1 if early else 0)
                assert c.read(symbols['hcomp_cgram_event_count'], 2) == 2
                assert c.read(events + 4) & 0x8000 and not any(c.blob(addr + 128, 64))
                c.pattern()
                saved = c.regs[12:15]
                c.execute(symbols['submitted_height'])
                assert c.regs[10] == height and c.regs[12:15] == saved
    c.write(symbols['frame_done'], 128, 1)
    c.write(symbols['cur_line'], 230, 2)
    c.write(symbols['vblank_line'], 225, 1)
    c.pattern()
    c.execute(symbols['submitted_height'])
    assert c.regs[10] == 230


def fixed_subtraction(elf):
    """Check disjoint palette ownership, clamping and the fallback in both queues."""
    memory, symbols = load_elf(elf)
    c = CPU(memory)
    c.write(symbols['vblank_line'], 225, 1)
    c.write(symbols['brightness'], 16, 1)
    c.write(symbols['hcomp_cgram_event_count'], 3, 2)
    c.write(symbols['hcomp_cgram_event_overflow'], 0, 1)
    for i in range(0, 2048, 8):
        c.write(symbols['vram'] + i, 0x0800080010001000, 8)
    colors = [(i & 31, (i * 7) & 31, (i * 13) & 31) for i in range(256)]
    for i, (r, g, b) in enumerate(colors):
        c.write(symbols['cgram'] + i * 2, r | g << 5 | b << 10, 2)

    for slot in (0, 4):
        src = c.read(symbols['sect_queues'] + slot)
        dest = c.read(symbols['pal_queues'] + slot)
        for i in (0, 64):
            for offset in range(0, 64, 8):
                c.write(src + i + offset, 0, 8)
            c.write(src + i + 38, (9 << 11) | (14 << 6) | (4 << 1), 2)
            c.write(src + i + 55, 2, 1)
            c.write(src + i + 56, 0xb3001600)
            c.write(src + i + 60, 0x16084070 if i == 0 else 0x160800e0)
        saved = c.blob(src, 128)
        for address, mask in [(src, 0), (src + 55, 16), (src + 56, 64), (src + 57, 1),
                              (src + 58, 1), (src + 64 + 38, 1), (src + 3, 1), (src + 11, 32),
                              (src + 66, 1), (src + 75, 1), (symbols['vblank_line'], 2), (src + 40, 1),
                              (src + 64 + 43, 1), (src + 61, 4), (symbols['vram'] + 2046, 16),
                              (symbols['hcomp_cgram_event_count'] + 1, 7),
                              (symbols['hcomp_cgram_event_overflow'], 1)]:
            memory.update(enumerate(saved, src & 0x1fffffff))
            prev = c.read(address, 1)
            c.write(address, prev ^ mask, 1)
            current = bytearray(c.blob(src, 128))
            if not mask:
                for i in (38, 102):
                    current[i:i+2] = bytes(2)
            c.pattern()
            c.regs[8], c.regs[13], c.regs[14] = 0, slot, slot ^ 4
            c.write(symbols['section_ptr'], src + 192)
            c.execute(symbols['skip_reset'], stop=symbols['palette_ready'])
            assert c.blob(src, 128) == current and c.regs[13] == slot
            for i, (r, g, b) in enumerate(colors[1:], 1):
                if not mask and (32 <= i < 128 or i >= 192):
                    r, g, b = max(0, r - 9), max(0, g - 14), max(0, b - 4)
                pixel = (r << 11) | (g << 6) | (b << 1) | 1
                assert c.read(dest + i * 8, 8) == pixel * 0x0001000100010001, (slot, address, i)
            c.write(address, prev, 1)

        # Only one page is safe. Select it via BG2SC and both scroll bits.
        # VOFS=31 fits exactly because the renderer adds one before drawing.
        for sc, x, y, page in [(0, 256, 287, 0), (1, 256, 31, 1),
                               (2, 0, 255, 1), (3, 0, 256, 2), (3, 256, 287, 3)]:
            for i in range(0, 8192, 8):
                value = 0x1800180018001800 if i // 2048 == page else 0
                c.write(symbols['vram'] + 8192 + i, value, 8)
            for bad in (False, True):
                memory.update(enumerate(saved, src & 0x1fffffff))
                for i in (0, 64):
                    c.write(src + i + 2, x, 2)
                    c.write(src + i + 10, y, 2)
                    c.write(src + i + 43, 0x10 | sc, 1)
                    c.write(src + i + 61, 1, 1)
                if bad:
                    c.write(symbols['vram'] + 8192 + page * 2048, 0x0400, 2)
                c.pattern()
                c.regs[8], c.regs[13], c.regs[14] = 0, slot, slot ^ 4
                c.write(symbols['section_ptr'], src + 192)
                c.execute(symbols['skip_reset'], stop=symbols['palette_ready'])
                assert bool(c.read(src + 38, 2)) == bad, (slot, sc, x, y, page)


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
    window_submission(args.elf)
    color_addition(args.elf)
    covered_addition(args.elf)
    blank_tail(args.elf)
    fixed_subtraction(args.elf)
    window_fill(args.elf.parent / 'src')
    window_fill(args.elf.parent / 'src', blended=True)
    print('black_main_cases', black_main(args.elf))
    print('producer_cases', producer(args.elf))
    for bank in ('rsp_main', 'rsp_mode7'):
        palette_replay(args.elf.parent / 'src' / (bank + '.elf'))
        print(bank, renderer(args.elf.parent / 'src' / (bank + '.elf')))
