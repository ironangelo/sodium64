#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check linked Mode 7 row sampling, reuse and scalar RSP command submission."""
import random
import struct
import sys

from linked_cpu_regression import CPU, load_elf, signed


PIXELS, COMMANDS = 0xa00b6000, 0xa00f0040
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


def packet(y, n):
    return struct.pack('>16I', 0x27000000, 0, 0x35484000, 0x04000000, 0x32000000,
                       0x043fc01c, 0x3d500003, PIXELS + (y - FIRST) * 256, 0x26000000, 0,
                       0x33000000, 0x01000040 + ((128 * n - 1) << 12),
                       0x24430000 + 4 * (y + n + 16), 0x04030000 + 4 * (y + 16),
                       0, 0x04000400)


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
        expected = []
        if case in ('pending', 'retire', 'stuck'):
            expected = [(0x4100000, 4, 0xf58), (0x4100004, 4, 0xf60)]
        if case == 'retire':
            expected.append((0x4300000, 4, 0x800))
        assert [w for w in cpu.memory_writes if w[0] >= 0x4000000] == expected
        assert not any(0xb6000 <= a < 0xbd000 or 0xf0000 <= a < 0xf2300
                       for a, _, _ in cpu.memory_writes)


def rows(main_path, rsp_path):
    memory, s = load_elf(main_path)
    retirement(memory, s)
    handoff = CPU(memory.copy())
    handoff.allow_rcp_writes = True
    handoff.pattern()
    handoff.execute(s['menu_return'], s['frame_mask'] + 4, 32)
    assert handoff.memory_writes[-1] == (0x430000c, 4, 0x40)
    cpu = CPU(memory)
    cpu.enforce_hilo_spacing = True
    assert s['__bss_end'] <= 0x800b5000 and s['m7a'] % 8 == s['m7_saved'] % 8 == 0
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

    def select(value):
        cpu.pattern(value)
        cpu.regs[5] = value
        cpu.execute(s['write_m7sel'], max_steps=24)
        assert cpu.read(s['m7_gate'], 1) == cpu.read(s['m7sel'], 1) == value

    for mode in (0xc0, 0, 0x80, 0x41, 0xc0, 0xc0, 0x7f):
        for status in (0, 1, 128, 129):
            cpu.write(s['hvbjoy'], status, 1)
            select(mode)
            cpu.regs[21] = 300
            cpu.execute(s['read_hvbjoy'], max_steps=12)
            assert cpu.regs[2] == status
            if status & 128:
                cpu.execute(s['run_line'], s['next_line'], 12)
    cpu.write(s['hvbjoy'], 0, 1)

    def latch(y, row, mode=7, sel=0xc0):
        select(sel)
        cpu.pattern(y)
        cpu.regs[16] = 0xffee if y == FIRST + 3 else y + 1  # V-count IRQ replaced s0.
        cpu.write(s['cur_line'], y + 1, 2)
        cpu.write(s['bg_mode'], mode, 1)
        memory.update(enumerate(struct.pack('>8h', *row), s['m7hofs'] & 0x1fffffff))
        cpu.memory_writes.clear()
        cpu.execute(s['m7_latch'], s['m7_latched'], 80)
        span, record = s['m7_span'] & 0x1fffffff, 0xb5000 + 16 * y
        for addr, size, _ in cpu.memory_writes:
            assert span <= addr <= span + 4 - size or record <= addr <= record + 16 - size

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
        assert (cpu.hi, cpu.lo) == (hi, lo)
        assert all(cpu.regs[i] == regs[i] for i in (7, 12, 13, 14, *range(16, 32)))
        assert cpu.read(s['m7_cached']) == ((FIRST << 16) | (FIRST + count) if count else 0)
        for i, row in enumerate(data[:count]):
            assert cpu.blob(PIXELS + 256 * i, 256) == sample(FIRST + i, row, vram), i

        expected, commands = bytearray(sections), bytearray()
        allowed = [(s['m7_cached'] & 0x1fffffff, 4), (s['m7_saved'] & 0x1fffffff, 144),
                   (0xbd000, count * 16)]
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
            if 0xb6000 <= addr < 0xbd000:
                stores.append((addr - 0xb6000, size))
            else:
                assert any(p <= addr and addr + size <= p + n for p, n in allowed), hex(addr)
        assert stores == [(256 * i + j, 8) for i in changed for j in range(0, 256, 8)]

    for y, mode, sel in [(-1, 7, 0xc0), (240, 7, 0xc0), (0, 1, 0xc0), (0, 7, 0xc1)]:
        latch(y, data[0], mode, sel)
        assert not cpu.memory_writes
    for a, b, c in [(877, 0, 0), (878, 1, 0), (878, 0, -1)]:
        latch(0, (0, 0, a, b, c, 256, 0, 0))
        assert not cpu.memory_writes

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
    print('Mode 7 linked rows, cache invalidation and RSP submission passed')


if __name__ == '__main__':
    rows(sys.argv[1], sys.argv[2])
