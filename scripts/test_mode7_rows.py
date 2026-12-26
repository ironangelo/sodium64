#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check linked Mode 7 row sampling, reuse and scalar RSP command submission."""
import random
import struct
import sys
from pathlib import Path

from linked_cpu_regression import CPU, load_elf, signed, sx32


PIXELS, COMMANDS = 0xa00b6200, 0xa00f0040
AFFINE_COUNT = 0x4000e8c
FIRST = 128


def sample(y, row, vram):
    h, v, a, _, _, d, cx, cy = row

    def clip(n):
        return n % 1024 - (1024 if n < 0 else 0)

    # Truncate each product separately before combining the vertical terms.
    u = 256 * cx + (clip(h - cx) * a // 64) * 64
    t = cy + (clip(v - cy) * d // 64 + (y + 1) * d // 64) // 4
    result = bytearray()
    for x in range(256):
        s = (u + a * x) // 256
        tile = 0
        if 0 <= s < 1024 and 0 <= t < 1024:
            tile = vram[2 * (128 * (t // 8) + s // 8) + 1]
        result.append(vram[2 * (64 * tile + 8 * (t % 8) + s % 8)])
    return result


def packet(y, n, pixels=PIXELS):
    return struct.pack('>16I', 0x27000000, 0, 0x35484000, 0x04000000, 0x32000000,
                       0x043fc01c, 0x3d500003, pixels + (y - FIRST) * 256, 0x26000000, 0,
                       0x33000000, 0x01000040 + ((128 * n - 1) << 12),
                       0x24430000 + 4 * (y + n + 16), 0x04030000 + 4 * (y + 16),
                       0, 0x04000400)


def color_packets(memory, s):
    """Only affine BG1 changes. Test packet ownership and arithmetic separately."""
    cpu = CPU(memory.copy())
    cpu.enforce_hilo_spacing = True
    # RGB uses +/- ENV * ENV_ALPHA + TEX0. Alpha still comes from TEX0.
    original = 0x3c080e10001c8241
    fields = [(52, 4), (28, 4), (47, 5), (15, 3),
              (37, 4), (24, 4), (32, 5), (6, 3)]
    def combine(subtract):
        word = original
        selectors = [8, 5, 12, 1] if subtract else [5, 8, 12, 1]
        for (pos, width), value in zip(fields, selectors * 2):
            word &= ~(((1 << width) - 1) << pos)
            word |= value << pos
        return word
    sync = 0x2700000000000000
    for tex in range(32):
        for fixed in range(16):
            tex8 = (tex << 3) | (tex >> 2)
            result = max(0, (tex8 * 256 - (fixed << 3) * 255 + 128) >> 8)
            assert result >> 3 == max(0, tex - fixed)
            result = min(255, (tex8 * 256 + (fixed << 3) * 255 + 128) >> 8)
            assert result >> 3 == min(31, tex + fixed)

    def exercise(slot, height, color, active, *, changes=(), light=16, static=False, space=0x4000):
        event = cpu.read(s['hcomp_cgram_event_queues'] + slot)
        base = cpu.read(s['sect_queues'] + slot)
        limit = event + 0x6000
        commands = limit - space
        pixels = PIXELS if static else event + 0x8000
        section = bytearray(64)
        red, green, blue = color
        struct.pack_into('>H', section, 38, red << 11 | green << 6 | blue << 1)
        section[47], section[52] = 255, 0x20
        section[55:59] = bytes((0x10, 0xa1, 0, 0x11))
        section[61], section[63] = 7, FIRST + height
        for pos, value in changes:
            section[pos] = value
        cpu.memory.update(enumerate(section, base & 0x1fffffff))
        cpu.write(s['brightness'], light, 1)
        cpu.pattern(slot + height)
        cpu.regs[12] = FIRST
        cpu.regs[16:24] = [FIRST, FIRST + height, sx32(base), sx32(commands), 16,
                           sx32(pixels), sx32(limit), sx32(base + 0x5000)]
        # This direct section-entry fixture bypasses m7_submit's register setup.
        cpu.regs[6], cpu.regs[3] = 0, 0  # a2=ordinary, v1=unclipped
        cpu.memory_writes.clear()
        cpu.execute(s['m7_section'], s['m7_advance'], 2200)
        expected = b''.join(packet(y, min(8, FIRST + height - y), pixels)
                            for y in range(FIRST, FIRST + height, 8))
        if active:
            env = int.from_bytes(bytes((red << 3, green << 3, blue << 3, 255)), 'big')
            expected = (struct.pack('>QIIQ', sync, 0x3b000000, env, combine(section[56] & 128)) + expected[8:]
                        + struct.pack('>QQ', sync, original))
        assert len(expected) <= min(0x440, space)
        assert cpu.blob(commands, len(expected)) == expected
        struct.pack_into('>IH', section, 0, commands, len(expected) - 1)
        assert cpu.blob(base, 64) == section
        assert cpu.regs[19] & 0xffffffff == commands + len(expected)
        for addr, size, _ in cpu.memory_writes:
            assert any(0 <= addr - (start & 0x1fffffff) <= length - size
                       for start, length in [(commands, len(expected)), (base, 6)])

    for slot in (0, 4):
        for height in (1, 2, 8, 9, 28, 112):
            for color in ((15, 15, 0), (1, 3, 5), (15, 0, 15), (0, 1, 0)):
                exercise(slot, height, color, True)
                exercise(slot, height, color, True, changes=[(56, 0x21)])
        color = (14, 8, 3)
        for pos, val in ((46, 1), (47, 254), (52, 0x30), (52, 0x60),
                         (55, 0x12), (55, 0x11), (55, 0x50), (56, 0xe1),
                         (56, 0x80), (56, 0x41), (56, 0), (57, 1), (58, 0x10), (60, 1)):
            exercise(slot, 8, color, False, changes=[(pos, val)])
        for bad in ((16, 0, 0), (0, 16, 0), (0, 0, 16), (0, 0, 0)):
            exercise(slot, 8, bad, False)
        exercise(slot, 8, color, False, light=15)
        exercise(slot, 8, color, False, static=True)
        # Either side of the last legal extra packet, aligned to 8 bytes.
        exercise(slot, 1, color, False, space=920)
        exercise(slot, 1, color, True, space=928)


def retirement(memory, s):
    # A stopped SP can still have DP reads in flight. Never write texture
    # data on a timeout, start a frozen DP or clear an older interrupt.
    class Device(CPU):
        sent = None

        def read(self, address, size=4):
            if address == 0xa410000c:
                if self.sent is not None:
                    return 0x21 if case == 'stuck' or self.steps - self.sent < 40 else 1
                return {'idle': 1, 'frozen': 0x23, 'busy': 0x741}.get(case, 0x21)
            if address == 0xa4100008:
                return 0xf60 if self.sent is not None else 0
            if address == 0xa430000c:
                return 32 if case == 'unmasked' else 8
            if address == 0xa4300008:
                return 32 if case == 'pending' or self.sent is not None else 0
            return super().read(address, size)

        def write(self, address, value, size=4):
            if address == 0xa4100004:
                self.sent = self.steps
            super().write(address, value, size)

    for case in ('idle', 'frozen', 'unmasked', 'busy', 'stuck', 'pending', 'retire'):
        cpu = Device(memory.copy())
        cpu.pattern()
        cpu.allow_rcp_writes = True
        cpu.write(s['m7_span'], (115 << 16) | 218)
        ok = case in ('idle', 'pending', 'retire')
        cpu.execute(s['m7_prepare'], s['m7_idle'] if ok else s['m7_continue'], 800000)
        expected = [(AFFINE_COUNT, 4, 0)]
        if case in ('pending', 'retire', 'stuck'):
            expected += [(0x4100000, 4, 0xf58), (0x4100004, 4, 0xf60)]
        if case == 'retire':
            expected.append((0x4300000, 4, 0x800))
        assert [w for w in cpu.memory_writes if w[0] >= 0x4000000] == expected
        assert not any(0xb6200 <= a < 0xbd200 or 0xf0000 <= a < 0xf2300
                       for a, _, _ in cpu.memory_writes)


def project(y, row, sel):
    h, v, a, b, c, d, cx, cy = row

    def origin(x, p, q):
        u, w = h - cx, v - cy
        u = u % 1024 - (1024 if u < 0 else 0)
        w = w % 1024 - (1024 if w < 0 else 0)
        return (4 * x + u * p // 64 + w * q // 64 + (y + 1) * q // 64) << 14

    return struct.pack('>iihhI', origin(cx, a, b), origin(cy, c, d), a, c,
                       0xfc000000 if sel else 0)


def affine_rows(cpu, s, latch):
    # Exercise the CPU producer up to the overlay DMA, including both queues.
    rows = [(1027 - i, -1025 + i, 255 + i, -117, 93 - i, 271, -3, 2) for i in range(9)]
    cpu.write(s['m7_span'], 0)
    assert s['rsp_zrows_text_size'] == 1000 and s['rsp_zrows_text_start'] % 8 == 0

    def frame(slot, result, sel=0, dirty=None, count=1023, overflow=0):
        for i, row in enumerate(rows):
            latch(FIRST + i, row, sel=sel)
        end = FIRST + len(rows)
        assert cpu.read(s['m7_affine']) == (FIRST << 16 | end)
        assert cpu.read(s['m7_affine_sel']) == sel and not cpu.read(s['m7_span'])
        event = cpu.read(s['hcomp_cgram_event_queues'] + slot)
        base = cpu.read(s['sect_queues'] + slot)
        flags = cpu.read(s['dirty_queues'] + slot)
        sections = b''.join(bytes(61) + bytes((7, 0, y)) for y in (FIRST, end, 240))
        cpu.memory.update(enumerate(sections, base & 0x1fffffff))
        cpu.write(s['hcomp_cgram_event_count'], count, 2)
        cpu.write(s['hcomp_cgram_event_overflow'], overflow, 1)
        if dirty is not None:
            cpu.write(flags + dirty, 1, 1)
        cpu.pattern(slot)
        cpu.regs[13] = slot
        regs, hi, lo = cpu.regs[:], cpu.hi, cpu.lo
        cpu.memory_writes.clear()
        cpu.execute(s['m7_prepare'], s['m7_continue'], 20000)
        assert (cpu.hi, cpu.lo) == (hi, lo)
        assert all(cpu.regs[i] == regs[i] for i in (7, 12, 13, 14, *range(16, 32)))
        assert not cpu.read(s['m7_affine'])
        io = [(AFFINE_COUNT, 4, 0)]
        if result == 'render':
            io += [(0x4040000, 4, 0x13a8), (0x4040004, 4, s['rsp_zrows_text_start']),
                   (0x4040008, 4, 999), (AFFINE_COUNT, 4, len(rows))]
        assert [w for w in cpu.memory_writes if w[0] >= 0x4000000] == io
        expected = bytearray(sections)
        commands = b''
        if result != 'fallback':
            headers = b''.join(project(FIRST + i, row, sel) for i, row in enumerate(rows))
            assert cpu.blob(event + 0x6000, len(headers)) == headers
            commands = b''.join(packet(y, min(8, end - y), event + 0x8000)
                                for y in range(FIRST, end, 8))
            assert cpu.blob(event + 0x2000, len(commands)) == commands
            struct.pack_into('>IH', expected, 64, event + 0x2000, len(commands) - 1)
        else:
            assert not cpu.read(s['m7_cached'])
        assert cpu.blob(base, len(sections)) == expected
        # Reject writes to palette events, the other queue, CI8 or reused headers.
        allowed = [(s['m7_cached'], 4), (s['m7_saved'], 144), (s['m7_affine'], 4),
                   (base + 64, 6 if commands else 0),
                   (event + 0x2000, len(commands)),
                   (event + 0x6000, 0 if result == 'reuse' else 16 * len(rows))]
        for addr, size, _ in cpu.memory_writes:
            if addr < 0x4000000:
                assert any(0 <= addr - (p & 0x1fffffff) <= n - size for p, n in allowed), hex(addr)
        if dirty is not None:
            cpu.write(flags + dirty, 0, 1)

    for slot in (0, 4):
        frame(slot, 'render')
    frame(0, 'reuse')
    frame(4, 'reuse', dirty=512)
    for slot, dirty in ((0, 511), (4, 0)):
        frame(slot, 'render', dirty=dirty)
        frame(slot ^ 4, 'render')
        frame(slot, 'reuse')
    # A change to any of the eight source halfwords invalidates both queues.
    for field in range(8):
        original = rows[3]
        rows[3] = tuple(x ^ (i == field) for i, x in enumerate(original))
        frame(0, 'render')
        rows[3] = original
        frame(4, 'render')
        frame(0, 'render')
        frame(4, 'reuse')
    frame(0, 'render', sel=0xc0)
    frame(4, 'render', sel=0xc0)
    frame(0, 'reuse', sel=0xc0)
    frame(4, 'fallback', sel=0xc0, count=1024)
    frame(0, 'render', sel=0xc0)
    frame(4, 'render', sel=0xc0)
    frame(0, 'fallback', sel=0xc0, overflow=1)
    frame(4, 'render', sel=0xc0)
    frame(0, 'render', sel=0xc0)
    frame(4, 'reuse', sel=0xc0)
    rows = rows[:7]
    frame(4, 'fallback')
    rows.append(rows[0])
    frame(4, 'fallback')
    rows[-1] = rows[1]
    frame(4, 'render')

    # Just inside and outside signed 16.16 at either endpoint, on each axis.
    for axis in (0, 1):
        for start in (False, True):
            for sign in (1, -1):
                for valid in (True, False):
                    center = -int(valid == (sign > 0))
                    row = [0] * 8
                    row[6 + axis] = center
                    row[0] = row[6] + (0 if start else 769)
                    row[1] = row[7] + (1024 - (FIRST + 4) if start else 0)
                    row[2 + axis * 2] = sign * (-2 if start else 8192)
                    row[3 + axis * 2] = sign * (8192 if start else 0)
                    rows[3] = row
                    frame(0, 'render' if valid else 'fallback')


def early_blank(memory, s):
    # The last call from rsp_frame still closes the current section.
    # A second dirty line must not write past the handed stream, or
    # behind the start of the next queue. HDMA must still be reached.
    cpu = CPU(memory.copy())
    for a, b in (('frame_done', 'cur_line'), ('cooldown', 'section_vals')):
        assert (s[a] + 0x8000) >> 16 == (s[b] + 0x8000) >> 16
    base = cpu.read(s['sect_queues'])
    other = cpu.read(s['sect_queues'] + 4)
    event = cpu.read(s['hcomp_cgram_event_queues'])
    cpu.write(s['section_ptr'], base + 64)
    cpu.write(s['bg_mode'], 7, 1)
    cpu.write(s['stat_flags'], 128, 1)
    cpu.write(s['frame_done'], 128, 1)
    cpu.write(s['hcomp_cgram_event_count'], 1022, 2)
    cpu.write(s['hcomp_cgram_event_ptr'], event + 4088)
    cpu.pattern()
    cpu.regs[4] = 211
    cpu.execute(s['make_section'], max_steps=180)
    assert cpu.read(base + 63, 1) == 210
    assert cpu.read(s['hcomp_cgram_event_count'], 2) == 1023
    assert cpu.read(event + 4088) & 0x8000
    cpu.write(s['section_ptr'], other)
    for y in range(212, 240):
        cpu.write(s['cur_line'], y, 2)
        cpu.write(s['sect_status'], 0x100, 2)
        cpu.memory_writes.clear()
        cpu.execute(s['m7_latched'], s['trigger_hdma'], 36)
        assert cpu.memory_writes == [(s['sect_status'] & 0x1fffffff, 2, 0x100)]
    # The normal raster still emits the dirty section, with the selected
    # precision's original cooldown increment and shift.
    cpu.write(s['frame_done'], 0, 1)
    cpu.write(s['precision_set'], 8, 1)
    cpu.write(s['cooldown'], 23, 1)
    cpu.write(s['section_ptr'], other + 64)
    cpu.write(s['cur_line'], 58, 2)
    cpu.execute(s['m7_latched'], s['trigger_hdma'], 220)
    assert cpu.read(other + 63, 1) == 57
    assert cpu.read(s['hcomp_cgram_event_count'], 2) == 1024
    assert cpu.read(s['cooldown'], 1) == (23 + cpu.read(s['section_vals'] + 11, 1)) & 255
    assert cpu.read(s['sect_status'], 2) == 23 >> cpu.read(s['section_vals'] + 9, 1)


def overlay(memory, s, rsp_path):
    # The prepass is linked at the start of IMEM but loaded into the
    # renderer slot. Check the resident jump ABI against both executables.
    cpu = CPU(memory)
    start = s['rsp_zrows_text_start']
    assert start % 8 == 0 and s['rsp_zrows_text_end'] - start == 0x3e8
    code = cpu.blob(start, 0x3e8)
    resident = None
    for name in ('rsp_main', 'rsp_mode7'):
        _, symbols = load_elf(Path(rsp_path).with_name(name + '.elf'))
        addresses = {k: v & 0x1fff for k, v in symbols.items()}
        assert addresses['draw_bg'] == 0x13a8 and addresses['draw_mode7_entry'] == 0x1788
        imem = cpu.blob(s[name + '_text_start'], 4096)
        fixed = imem[:0x3a8] + imem[0x790:]
        assert resident is None or fixed == resident
        resident = fixed
        assert struct.unpack_from('>I', code)[0] == 0x08000000 | addresses['overlay_load_main'] >> 2
        assert struct.unpack_from('>I', code, 0x3e0)[0] == 0x08000000 | addresses['overlay_load_mode7'] >> 2
        targets = {(op >> 26, (op & 0x3ffffff) << 2) for op, in struct.iter_unpack('>I', code)
                   if op >> 26 in (2, 3)}
        outside = {(op, addr) for op, addr in targets if not 0x13a8 <= addr < 0x1790}
        assert outside == {(2, addresses[k]) for k in ('overlay_load_main', 'overlay_load_mode7',
                                                        'resume_dirty')} | {
            (3, addresses['dma_read']), (3, addresses['dma_write'])}


def rows(main_path, rsp_path):
    memory, s = load_elf(main_path)
    overlay(memory, s, rsp_path)
    color_packets(memory, s)
    retirement(memory, s)
    early_blank(memory, s)
    handoff = CPU(memory.copy())
    handoff.allow_rcp_writes = True
    handoff.pattern()
    handoff.execute(s['menu_return'], s['frame_mask'] + 4, 32)
    assert handoff.memory_writes[-1] == (0x430000c, 4, 0x40)
    cpu = CPU(memory)
    cpu.allow_rcp_writes = True
    cpu.enforce_hilo_spacing = True
    assert s['__bss_end'] <= 0x800b5200 and s['m7a'] % 8 == s['m7_saved'] % 8 == 0
    imem, r = load_elf(rsp_path)
    rsp = CPU(imem)
    assert rsp.blob(0x4000f58, 8) == bytes.fromhex('2900000000000000')
    rng = random.Random(7)
    # Rotation and the existing tile renderer still share the resident helper.
    for i in range(2048):
        shift = 3 + i % 2
        step = rng.randrange(-32768, 32768)
        dy = rng.randrange(-32768, 32768) * (i // 2 % 8)
        dx = step * ((1 << shift) - 1)
        corners = (0, dx, dy, dx + dy)
        rsp.pattern(i)
        rsp.regs[2], rsp.regs[5], rsp.regs[15] = dy, step, shift
        rsp.execute(r['min_max'], max_steps=16)
        assert signed(rsp.regs[2], 32) == min(corners)
        assert signed(rsp.regs[3], 32) == max(corners)
        assert rsp.regs[15] == shift
    vram = bytearray(rng.randbytes(65536))
    vram[1], vram[32767] = 0, 255  # First two rows read bytes 0 and 32766.
    data = [(0, 0, 878, 0, 0, 0, 0, 0), (1023, 1023, 879, 0, 0, 0, 1023, 1023),
            (3073, -1026, 1021, 0, 0, -257, 0, 128), (-1021, -1025, 1127, 0, 0, -257, 12, 127),
            (1025, 2049, 1023, 0, 0, 257, 0, 0)]
    while len(data) < 112:
        h, v = rng.randrange(-4096, 4096), rng.randrange(-4096, 4096)
        cx, cy = rng.randrange(1024), rng.randrange(1024)
        data.append((h, v, rng.randrange(878, 4096), 0, 0, rng.randrange(-900, 901), cx, cy))
    cpu.write(s['fb_border'], 8, 1)
    cpu.write(s['tm'], 1, 1)
    assert s['hvbjoy'] % 2 == 0 and s['m7_gate'] == s['hvbjoy'] + 1

    def select(value, mode):
        cpu.pattern(value)
        cpu.regs[5] = mode
        cpu.execute(s['write_bgmode'], max_steps=48)
        expected = (mode & 0xf0) | 8 if mode & 15 == 9 else mode & 0xf7
        cpu.regs[5] = value
        cpu.execute(s['write_m7sel'], max_steps=24)
        assert cpu.read(s['m7_gate'], 1) == cpu.read(s['bg_mode'], 1) == expected
        assert cpu.read(s['m7sel'], 1) == value

    for mode, sel in ((7, 0xc0), (0, 0), (9, 0x80), (4, 0x41), (0xf9, 0xc0), (0xf7, 0xc0), (7, 0x7f)):
        for status in (0, 1, 128, 129):
            cpu.write(s['hvbjoy'], status, 1)
            select(sel, mode)
            cpu.regs[21] = 300
            cpu.execute(s['read_hvbjoy'], max_steps=12)
            assert cpu.regs[2] == status
            if status & 128:
                cpu.execute(s['run_line'], s['next_line'], 12)
    cpu.write(s['hvbjoy'], 0, 1)

    def latch(y, row, mode=7, sel=0xc0):
        select(sel, mode)
        cpu.pattern(y)
        cpu.regs[16] = 0xffee if y == FIRST + 3 else y + 1  # V-count IRQ replaced s0.
        cpu.write(s['cur_line'], y + 1, 2)
        memory.update(enumerate(struct.pack('>8h', *row), s['m7hofs'] & 0x1fffffff))
        cpu.memory_writes.clear()
        cached = cpu.read(s['m7_cached'])
        cpu.execute(s['m7_latch'], s['m7_latched'], 100)
        span, record = s['m7_span'] & 0x1fffffff, 0xb5200 + 16 * y
        ranges = [(s[k] & 0x1fffffff, 4) for k in ('m7_affine', 'm7_affine_sel', 'm7_flip', 'm7_flip_sel')]
        for addr, size, value in cpu.memory_writes:
            if addr == (s['m7_cached'] & 0x1fffffff):
                assert cached >> 31 and size == 4 and value == 0
                continue
            assert (span <= addr <= span + 4 - size or record <= addr <= record + 16 - size
                    or any(a <= addr <= a + n - size for a,n in ranges))

    def capture(count):
        for i, row in enumerate(data[:count]):
            latch(FIRST + i, row)

    # Prefix, eligible runs, other mode, flagged and trailing sections.
    ends = (127, 128, 138, 162, 187, 188, 189, 212, 239, 240, 240)
    sections = b''.join(bytes(range(61)) + bytes((1 if i == 5 else 7,
                                                  0x80 if i == 6 else (i % 2) * 0x40, end))
                        for i, end in enumerate(ends))

    def prepare(slot, count, changed):
        base = cpu.read(s['sect_queues'] + slot) & 0x1fffffff
        memory.update(enumerate(sections, base))
        memory.update(enumerate(vram, s['vram'] & 0x1fffffff))
        cpu.pattern(slot)
        cpu.regs[13] = slot
        regs, hi, lo = cpu.regs[:], cpu.hi, cpu.lo
        cpu.memory_writes.clear()
        cpu.execute(s['m7_prepare'], s['m7_continue'], 650000)
        assert cpu.memory_writes.pop(0) == (AFFINE_COUNT, 4, 0)
        assert (cpu.hi, cpu.lo) == (hi, lo)
        assert all(cpu.regs[i] == regs[i] for i in (7, 12, 13, 14, *range(16, 32)))
        assert cpu.read(s['m7_cached']) == ((FIRST << 16) | (FIRST + count) if count else 0)
        for i, row in enumerate(data[:count]):
            assert cpu.blob(PIXELS + 256 * i, 256) == sample(FIRST + i, row, vram), i

        expected, commands = bytearray(sections), bytearray()
        allowed = [(s['m7_cached'] & 0x1fffffff, 4), (s['m7_saved'] & 0x1fffffff, 144),
                   (0xbd200, count * 16)]
        for i in range(2, len(ends)):
            if ends[i] > FIRST + count:
                break
            if sections[64 * i + 61] != 7 or sections[64 * i + 62] & 0x80 or ends[i] <= ends[i - 1]:
                continue
            ptr = COMMANDS + len(commands)
            for y in range(ends[i - 1], ends[i], 8):
                commands.extend(packet(y, min(8, ends[i] - y)))
            size = COMMANDS + len(commands) - ptr
            struct.pack_into('>IH', expected, 64 * i, ptr, size - 1)
            allowed.append((base + 64 * i, 6))
            # Check the actual DMA and DP register writes at the RSP boundary.
            imem.update(enumerate(cpu.blob(base + 64 * i, 64), 0xb80))
            rsp.regs[9] = 1
            rsp.cp_writes.clear()
            rsp.execute(r['draw_mode7_entry'], r['next_layer'], 64)
            assert rsp.cp_writes == [(0, 0), (1, ptr), (2, size - 1), (8, 0), (9, size)]
        assert cpu.blob(base, len(sections)) == expected
        assert cpu.blob(COMMANDS, len(commands)) == commands
        allowed.append((COMMANDS & 0x1fffffff, len(commands)))
        stores = []
        for addr, size, _ in cpu.memory_writes:
            if 0xb6200 <= addr < 0xbd200:
                stores.append((addr - 0xb6200, size))
            else:
                assert any(p <= addr and addr + size <= p + n for p, n in allowed), hex(addr)
        assert stores == [(256 * i + j, 8) for i in changed for j in range(0, 256, 8)]

    for y, mode, sel in [(-1, 7, 0xc0), (240, 7, 0xc0), (0, 1, 0xc0), (0, 7, 0xc2),
                         (0, 7, 3), (0, 7, 0x80), (0, 6, 0)]:
        latch(y, data[0], mode, sel)
        assert not cpu.memory_writes
    for a, b, c in [(877, 0, 0), (878, 1, 0), (878, 0, -1)]:
        latch(0, (0, 0, a, b, c, 256, 0, 0))
        assert cpu.read(s['m7_span']) == 0 and cpu.read(s['m7_affine']) == 1
        assert cpu.read(s['m7_affine_sel']) == 0xc0
        cpu.write(s['m7_affine'], 0)

    cpu.write(s['tm'], 0, 1)
    latch(0, data[0])
    assert not cpu.memory_writes
    cpu.write(s['ts'], 1, 1)
    cpu.write(s['stat_flags'], 128, 1)
    latch(0, data[0])
    assert not cpu.memory_writes
    cpu.write(s['stat_flags'], 0, 1)
    for count in (112, 10):
        capture(count)
        prepare(0, count, range(count))
        prepare(4, count, [])
        if count == 112:
            # Exercise both the longest single DMA and maximum packet count.
            original = sections, ends
            for stride in (112, 1):
                ends = (127, FIRST, *range(FIRST + stride, 241, stride))
                sections = b''.join(bytes(61) + bytes((7, 0, y)) for y in ends)
                prepare(4, count, [])
            sections, ends = original
    # Change only the first half of one tag and only the second half of another.
    data[3] = (-1020, *data[3][1:])
    data[4] = (*data[4][:2], 1024, *data[4][3:])
    capture(10)
    prepare(4, 10, [3, 4])
    for slot, offset in [(0, 0), (4, 32766), (0, 32768)]:
        dirty = cpu.read(s['dirty_queues'] + slot) + offset // 64
        vram[offset] ^= 255
        cpu.write(dirty, 0x1f, 1)
        prepare(slot, 10, range(10) if offset < 32768 else [])
        cpu.write(dirty, 0, 1)
    # A 113-row run must invalidate the previous result and leave the queue intact.
    latch(FIRST - 1, data[0])
    capture(112)
    assert cpu.read(s['m7_span']) == ((FIRST - 1) << 16 | 240)
    prepare(0, 0, [])
    affine_rows(cpu, s, latch)
    print('Mode 7 linked rows, affine projection, cache invalidation and RSP submission passed')


if __name__ == '__main__':
    rows(sys.argv[1], sys.argv[2])
