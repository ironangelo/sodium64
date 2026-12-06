#!/usr/bin/env python3
"""Compare linked MDMA VRAM dispatch with its linked generic fallback.

Executes the real CPU instructions and complete VRAM writers. A bounded guest
bus adapter supplies deterministic reads and stresses the existing TLB-handler
clobber contract; it does not emulate TLB refill, PI, RSP or native timing.
All source accesses, byte bookkeeping, VRAM writes and semaphore accesses are
compared in order. Admitted cases also have an independent byte-level oracle.
"""
import argparse
from collections import ChainMap, Counter
import json

from linked_cpu_regression import CPU, RETURN, load_elf, signed, sx32


SP_SEMAPHORE = 0x0404001c
INITIAL_CYCLES = 0x40000000
PRESERVED = (5, 6, 7, 16, 17, 19, 20, 22, 23, 30)


def source_byte(address, kind):
    return 0 if kind == 'io' else ((address * 37) ^ (address >> 8) ^ 0x5a) & 255


def instruction_jump(target, link=False):
    return ((3 if link else 2) << 26) | ((target & 0x0fffffff) >> 2)


def translated_word(address, shift):
    if not shift:
        return address
    # Rotate the bottom 8/9/10 word-address bits left by three.
    mask = (1 << shift) - 1
    low = address & mask
    return (address & ~mask) | ((low << 3) & mask) | (low >> (shift - 3))


def admitted(channel):
    return channel['dmap'] & 0x83 == 1 and channel['bbad'] == 0x18


class DMA(CPU):
    def __init__(self, original, symbols, *, generic=False, kind='wram', busy=None):
        super().__init__(ChainMap({}, original))
        self.s = symbols
        self.kind = kind
        self.busy = busy or {}
        self.sem = 0
        self.sem_completed = 0
        self.sem_attempts = Counter()
        self.pages = set()
        self.guest = {}
        self.events = []
        self.active = False
        self.store_caller = False
        self.last_instruction = 0
        self.allow_rcp_writes = True
        if generic:
            # Host-only control: bypass admission and execute the original
            # generic loop from this very ELF, with identical data addresses.
            guard = [pc for pc in range(symbols['dma_next'], symbols['dma_generic'], 4)
                     if self.read(pc) == 0x31090083]  # andi t1,t0,0x83
            assert len(guard) == 1, 'admission instruction not found'
            self.write(guard[0], instruction_jump(symbols['dma_generic']))
            self.write(guard[0] + 4, 0)

    def event(self, *args):
        self.events.append((*args, signed(self.regs[21], 32)))

    def read(self, address, size=4):
        raw = address & 0xffffffff
        physical = raw & 0x1fffffff
        if physical == SP_SEMAPHORE:
            assert size == 4 and self.active
            ordinal = self.sem_completed
            attempt = self.sem_attempts[ordinal]
            self.sem_attempts[ordinal] += 1
            # The scripted release is independent of interpreter steps.
            # Thereafter read-set/CPU-clear semantics apply normally.
            if attempt == self.busy.get(ordinal, 0):
                self.sem = 0
            elif attempt < self.busy.get(ordinal, 0):
                self.sem = 1
            old, self.sem = self.sem, 1
            self.event('semaphore_read', old)
            return old
        if self.active and raw < 0x01000000:
            assert size == 1, 'changed guest access width'
            value = self.guest.get(raw, source_byte(raw, self.kind))
            self.event('source_read', raw, value)
            # Deliberately poison only the registers the existing source-read
            # handlers may clobber. This is ABI stress, not a refill simulator.
            self.regs[4] = raw
            if self.kind == 'rom' and raw >> 13 not in self.pages:
                self.pages.add(raw >> 13)
                for index in range(8, 12):
                    self.regs[index] = sx32(0xc1000000 + index * 0x101 + raw)
            elif self.kind == 'sram':
                self.regs[8] = raw & 0x7fff
            elif self.kind == 'io':
                assert super().read(self.s['io_disable'], 1) == 1
                self.regs[8] = 1
                self.regs[31] = sx32(self.last_instruction + 4)
            return value
        if self.active and size == 4:
            self.last_instruction = raw
        return super().read(address, size)

    def write(self, address, value, size=4):
        raw = address & 0xffffffff
        physical = raw & 0x1fffffff
        truncated = value & ((1 << (8 * size)) - 1)
        if self.active and raw < 0x01000000:
            assert size == 1, 'changed guest write width'
            self.event('guest_write', raw, truncated)
            if self.store_caller and raw in (0x420a, 0x420b, 0x420c):
                entry = {0x420a: 'write_vtimeh', 0x420b: 'write_mdmaen',
                         0x420c: 'write_hdmaen'}[raw]
                resume = (self.last_instruction + 4) & 0xffffffff
                self.regs[4] = raw  # BadVAddr delivered by tlbs_exception.
                self.regs[31] = sx32(resume)
                self.regs[21] += 8 - 6  # tlbs_ret RAM-to-I/O debit adjustment.
                self.execute(self.s[entry], stop=resume, max_steps=12000000)
                return
            self.guest[raw] = truncated
            return
        if self.active:
            self.event('write', physical, size, truncated)
        if physical == SP_SEMAPHORE:
            assert size == 4 and truncated == 0
            self.sem = 0
            self.sem_completed += 1
        return super().write(address, value, size)


def setup(cpu, channels, mask, vmain, vmadd):
    s = cpu.s
    for index, channel in enumerate(channels):
        cpu.write(s['a1tbx'] + 4 * index, channel['address'])
        cpu.write(s['dastbx'] + 4 * index, 0x00340000 | channel['count'])
        cpu.write(s['dmapx'] + index, channel['dmap'], 1)
        cpu.write(s['bbadx'] + index, channel['bbad'], 1)
    shift, high, increment = vmain
    cpu.write(s['vram_trans'], s['vram_trans' + str(shift)] if shift else 0)
    cpu.write(s['vram_incl'], 0 if high else increment, 1)
    cpu.write(s['vram_inch'], increment if high else 0, 1)
    cpu.write(s['vmadd'], vmadd, 2)
    cpu.pattern()
    cpu.regs[5] = mask
    cpu.regs[21] = INITIAL_CYCLES
    cpu.memory_writes.clear()


def oracle(s, channels, mask, vmain, vmadd, kind, busy):
    shift, high, increment = vmain
    cycles, ordinal = INITIAL_CYCLES, 0
    events = []

    def write(address, size, value):
        events.append(('write', address & 0x1fffffff, size,
                       value & ((1 << (8 * size)) - 1), cycles))

    write(s['dma_stack'], 2, mask)
    write(s['io_disable'], 1, 1)
    for index, channel in enumerate(channels):
        if not mask & (1 << index):
            continue
        assert admitted(channel)
        address = channel['address']
        remaining = channel['count'] or 65536
        step = (1, 0, -1, 0)[channel['dmap'] >> 3 & 3]
        for byte_index in range(remaining):
            value = source_byte(address, kind)
            events.append(('source_read', address, value, cycles))
            cycles -= 8
            address = (address & 0xff0000) | ((address + step) & 0xffff)
            write(s['a1tbx'] + 4 * index + 2, 2, address)
            for _ in range(busy.get(ordinal, 0)):
                events.append(('semaphore_read', 1, cycles))
            events.append(('semaphore_read', 0, cycles))
            write(SP_SEMAPHORE, 4, 0)
            low = not byte_index & 1
            offset = 2 * translated_word(vmadd, shift)
            write(s['vram'] + offset + int(low), 1, value)
            write(s['vram_table'] + (offset >> 6), 1, 0x1f)
            if bool(high) != bool(low):
                vmadd = (vmadd + increment) & 0x7fff
            write(s['vmadd'], 2, vmadd)
            write(s['dastbx'] + 4 * index + 2, 2, remaining - byte_index - 1)
            ordinal += 1
    write(s['io_disable'], 1, 0)
    return events, cycles


def compare_events(left, right, label):
    if left != right:
        first = next((i for i, (a, b) in enumerate(zip(left, right)) if a != b),
                     min(len(left), len(right)))
        raise AssertionError((label, first, left[first:first + 2], right[first:first + 2]))


def run_pair(original, s, channels, *, mask=1, vmain=(0, True, 1), vmadd=0,
             kind='wram', busy=None, independent=True, mutate=None, caller=None):
    pair = []
    for generic in (True, False):
        cpu = DMA(original, s, generic=generic, kind=kind, busy=busy)
        setup(cpu, channels, mask, vmain, vmadd)
        if mutate and not generic:
            mutate(cpu)
        before = [cpu.regs[i] for i in PRESERVED]
        cpu.active = True
        if caller:
            cpu.store_caller = True
            cpu.regs[16] = caller
            cpu.regs[6] = 0
            CPU.write(cpu, s['accumulator'], mask, 2)
            cpu.events.clear()
            cpu.execute(s['cpu_sta16'], stop=s['cpu_execute'], max_steps=12000000)
        else:
            cpu.execute(s['write_mdmaen'], max_steps=12000000)
            assert [cpu.regs[i] for i in PRESERVED] == before, 'caller register changed'
        cpu.active = False
        pair.append(cpu)
    reference, candidate = pair
    compare_events(reference.events, candidate.events, 'ordered event mismatch')
    # s2 is an existing MDMA clobber (the last channel's source step), not a
    # caller-preserved register; its final value must still match the control.
    assert [reference.regs[i] for i in (*PRESERVED, 18, 21)] == [candidate.regs[i] for i in (*PRESERVED, 18, 21)]
    assert reference.guest == candidate.guest
    assert reference.sem == candidate.sem == 0
    if independent and not caller:
        expected, cycles = oracle(s, channels, mask & 0xffff, vmain, vmadd, kind, busy or {})
        compare_events(expected, candidate.events, 'independent oracle mismatch')
        assert candidate.regs[21] == cycles
    if caller:
        assert candidate.regs[6] == mask and candidate.regs[5] == mask
        assert candidate.regs[16] == caller
        if caller == 0x420b:
            assert candidate.read(s['hdmaen'], 1) == (mask >> 8)
    return sum(1 for event in candidate.events if event[0] == 'source_read'), (reference.steps, candidate.steps)


def channel(dmap=1, bbad=0x18, count=3, address=0x7effff):
    return dict(dmap=dmap, bbad=bbad, count=count, address=address)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('elf')
    args = p.parse_args()
    original, s = load_elf(args.elf)
    assert s['DMA_DAS_COUNT_OFFSET'] == s['dastbx'] - s['a1tbx'] + 2 == 34
    cases = byte_count = 0
    kinds = ('wram', 'rom', 'sram', 'io')
    bases = (0x7e0000, 0xc00000, 0x700000, 0x002100)
    for mode in (1, 5):
        for step_bits in (0, 8, 16, 24):
            for ignored_bits in (0, 32, 64, 96):
                for shift in (0, 8, 9, 10):
                    for high in (False, True):
                        for increment in (1, 32, 128):
                            kind_index = cases % 4
                            address = bases[kind_index]
                            if kind_index != 3:
                                address |= (0, 0x1fff, 0x7fff, 0xfffe, 0xffff)[cases // 4 % 5]
                            count = (1, 2, 3, 17, 65)[cases % 5]
                            ch = channel(mode | step_bits | ignored_bits, count=count, address=address)
                            n, _ = run_pair(original, s, [ch], kind=kinds[kind_index],
                                            vmain=(shift, high, increment),
                                            vmadd=(0, 31, 32, 127, 0x7ffe, 0x7fff)[cases % 6],
                                            busy={0: 2, 2: 1} if cases % 17 == 0 else {})
                            byte_count += n
                            cases += 1

    # All DMAP bit patterns traverse either the special route or its fallback.
    for dmap in range(256):
        n, _ = run_pair(original, s, [channel(dmap=dmap, count=7)], independent=admitted(channel(dmap=dmap)))
        byte_count += n
        cases += 1
    for bbad in (0x17, 0x19):
        for dmap in (1, 5, 9, 0x11, 0x61, 0x65):
            n, _ = run_pair(original, s, [channel(dmap=dmap, bbad=bbad)], independent=False)
            byte_count += n
            cases += 1

    many = [channel(dmap=(1, 5)[i % 2] | ((i % 4) << 3), count=1 + i * 3,
                    address=0x7e0000 + i * 0x1000 + 0xfff) for i in range(8)]
    for mask in (0, 1, 2, 0x80, 0x55, 0xaa, 0xff, 0x100):
        n, _ = run_pair(original, s, many, mask=mask, vmadd=0x7fff)
        byte_count += n
        cases += 1
    mixed = [dict(ch, bbad=0x17 if i % 2 else 0x18) for i, ch in enumerate(many)]
    n, _ = run_pair(original, s, mixed, mask=0xff, independent=False)
    byte_count += n
    cases += 1

    # A zero 16-bit count is one complete bank, including decrement/wrap.
    n, zero_steps = run_pair(original, s, [channel(dmap=0x15, count=0)],
                            vmain=(10, False, 128), vmadd=0x7fff)
    assert n == 65536
    byte_count += n
    cases += 1

    # Execute actual MEM_WRITE16 callers on either byte position of $420B.
    for at, value in ((0x420b, 0x1201), (0x420a, 0x0107)):
        n, _ = run_pair(original, s, [channel()], mask=value, caller=at, independent=False)
        byte_count += n
        cases += 1

    low_jal = [pc for pc in range(s['cpu_vram_low'], s['cpu_vram_high'], 4)
               if original.get(pc & 0x1fffffff, 0) >> 2 == 3]
    high_jal = [pc for pc in range(s['cpu_vram_high'], s['io_cpu'], 4)
                if (int.from_bytes(bytes(original.get((pc & 0x1fffffff) + j, 0) for j in range(4)), 'big') >> 26) == 3]
    assert len(low_jal) == len(high_jal) == 1
    low_store = s['cpu_vram_low'] + 16
    assert int.from_bytes(bytes(original[(low_store & 0x1fffffff) + j] for j in range(4)), 'big') == 0xa7a40002
    mutants = {
        'high_calls_low': lambda cpu: cpu.write(high_jal[0], instruction_jump(s['write_vmdatal'], True)),
        'source_bank_carry': lambda cpu: cpu.write(low_store, 0xafa40000),  # sw a0,0(sp)
        'missing_low_semaphore': lambda cpu: cpu.write(low_jal[0], instruction_jump(s['write_vmdatal'] + 20, True)),
    }
    for name, mutate in mutants.items():
        try:
            run_pair(original, s, [channel()], mutate=mutate)
        except AssertionError as error:
            assert 'ordered event mismatch' in str(error), (name, error)
        else:
            raise AssertionError(('emitted mutant escaped', name))
    print(json.dumps({'result': 'PASS', 'paired_cases': cases, 'source_reads_checked': byte_count,
                      'emitted_mutants_rejected': list(mutants), 'zero_count_steps': zero_steps,
                      'scope': 'linked architectural ordering, not timing or complete TLB/RCP emulation'}, indent=2))


if __name__ == '__main__':
    main()
