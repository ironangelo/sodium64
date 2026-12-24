#!/usr/bin/env python3
"""Directed linked proof for I/O-first SPC reads, independent of old candidates.

Uses the existing bounded architectural runner. This is not a TLB/cache,
interrupt, DSP-waveform or native performance model. --baseline optionally
adds a differential run against a separately built parent ELF.
"""
import argparse
from collections import ChainMap, Counter
import hashlib
import json
from pathlib import Path

from linked_cpu_regression import CPU, RETURN, load_elf, signed, sx32


KNOWN = {0xf2: 'read_dspaddr', 0xf3: 'read_dspdata',
         **{0xf4 + i: f'read_cpuio{i}' for i in range(4)},
         **{0xfd + i: f'read_t{i}out' for i in range(3)}}
FALLBACK = (0xf0, 0xf1, 0xf8, 0xf9, 0xfa, 0xfb, 0xfc)
PERIODS = (2688, 2688, 336)
PRESERVED = (3, 4, 5, 6, 7, 15, 16, 17, 18, 20, 21, 22, 23, 24, 25, 29, 30)
FIELDS = {'apu_cycle1': (4, 1), 'apu_cycle2': (4, 1),
          'apu_ocycles': (4, 3), 'apu_timers': (1, 3),
          'apu_tmdivs': (1, 3), 'apu_tmouts': (1, 3),
          'apu_control': (1, 1)}


def ram_byte(address):
    return ((address * 29) ^ (address >> 8) ^ 0x67) & 255


def ipl_byte(address):
    return ((address * 71) ^ 0xa6) & 255


def image(path):
    memory, symbols = load_elf(path)
    base = symbols['apu_ram'] & 0x1fffffff
    memory.update((base + i, ram_byte(i)) for i in range(65536))
    memory.update((base + 65536 + i, ipl_byte(i)) for i in range(64))
    base = symbols['apu_map'] & 0x1fffffff
    memory.update((base + i, 0) for i in range(1024))
    return memory, symbols


def initial_state(case):
    before, clock = case.get('before', 100000), case['clock']
    index = max(0, case['address'] - 0xfd)
    index = index if index < 3 else 0
    period = PERIODS[index]
    mode = case.get('timer', 'idle')
    divs = case.get('divs', (3, 5, 7))
    counters = [0, 0, 0] if mode == 'idle' else [(x or 256) - 1 for x in divs]
    elapsed = {'idle': 0, 'before': period - clock - 1,
               'exact': period - clock, 'after': period - 1,
               'late': 5 * 2688 + 173}[mode]
    last = before + elapsed
    control = case.get('control', 7)
    deadlines = [last - ((d or 256) - count) * p if control & (1 << i)
                 else -0x80000000
                 for i, (d, count, p) in enumerate(zip(divs, counters, PERIODS))]
    return {'apu_cycle1': [last], 'apu_cycle2': [last],
            'apu_ocycles': deadlines, 'apu_timers': counters,
            'apu_tmdivs': list(divs), 'apu_tmouts': [9, 14, 15],
            'apu_control': [control]}


def oracle(case, state):
    result = {name: list(values) for name, values in state.items()}
    address, after = case['address'], case.get('before', 100000) - case['clock']
    if address not in KNOWN:
        offset = address + (case.get('rom', 0) if address >= 0xffc0 else 0)
        value = ram_byte(offset) if offset < 65536 else ipl_byte(offset - 65536)
        return value, result
    if address == 0xf2:
        return case.get('dsp_address', 0xa6), result
    if address == 0xf3:
        return ((case.get('dsp_address', 0xa6) & 127) * 13 ^ 0xb7) & 255, result
    if address < 0xfd:
        return (0x23, 0x56, 0x89, 0xbc)[address - 0xf4], result
    index = address - 0xfd
    if after <= state['apu_ocycles'][index]:
        # Valid initialized timer states: compute elapsed ticks and wraps in
        # closed form, rather than replaying the assembly overflow loops.
        ticks2 = (state['apu_cycle2'][0] - after) // 336
        if ticks2:
            result['apu_cycle2'][0] -= ticks2 * 336
            ticks1 = (state['apu_cycle1'][0] - after) // 2688
            if ticks1:
                result['apu_cycle1'][0] -= ticks1 * 2688
            for i, ticks in enumerate((ticks1, ticks1, ticks2)):
                if ticks and state['apu_control'][0] & (1 << i):
                    divisor = state['apu_tmdivs'][i] or 256
                    wraps, count = divmod(state['apu_timers'][i] + ticks, divisor)
                    result['apu_timers'][i] = count
                    result['apu_tmouts'][i] = (state['apu_tmouts'][i] + wraps) & 15
                    result['apu_ocycles'][i] -= wraps * divisor * PERIODS[i]
    value = result['apu_tmouts'][index]
    result['apu_tmouts'][index] = 0
    return value, result


class ReadCPU(CPU):
    def __init__(self, memory, symbols):
        super().__init__(ChainMap({}, memory))
        self.s = symbols
        self.active = False
        self.backing_reads = []
        self.handler_debts = []
        self.writes = []

    def read(self, address, size=4):
        value = super().read(address, size)
        relative = (address & 0x1fffffff) - (self.s['apu_ram'] & 0x1fffffff)
        if self.active and 0 <= relative < 0x10040:
            self.backing_reads.append((relative, size, value))
        return value

    def write(self, address, value, size=4):
        if self.active:
            physical = address & 0x1fffffff
            owner = [(name, physical - (self.s[name] & 0x1fffffff))
                     for name, (width, count) in FIELDS.items()
                     if self.s[name] & 0x1fffffff <= physical and
                     physical + size <= (self.s[name] & 0x1fffffff) + width * count]
            assert len(owner) == 1, ('unexpected state write', hex(physical), size)
            self.writes.append((*owner[0], size, value & ((1 << (8 * size)) - 1),
                                signed(self.regs[19], 32)))
        super().write(address, value, size)


def read_state(cpu):
    return {name: [signed(cpu.read(cpu.s[name] + i * width, width), 32)
                   if width == 4 else cpu.read(cpu.s[name] + i, 1)
                   for i in range(count)] for name, (width, count) in FIELDS.items()}


def execute(loaded, case, *, handler=False, mutation=None):
    memory, symbols = loaded
    cpu = ReadCPU(memory, symbols)
    state = initial_state(case)
    for name, values in state.items():
        width, _ = FIELDS[name]
        for i, value in enumerate(values):
            cpu.write(symbols[name] + i * width, value, width)
    cpu.write(symbols['apu_clock'], case['clock'], 1)
    cpu.write(symbols['apu_map'] + 1023, case.get('rom', 0), 1)
    cpu.write(symbols['dsp_addr'], case.get('dsp_address', 0xa6), 1)
    for i in range(128):
        cpu.write(symbols['dsp_regs'] + i, (i * 13 ^ 0xb7) & 255, 1)
    for i, value in enumerate((0x23, 0x56, 0x89, 0xbc)):
        cpu.write(symbols['apu_inputs'] + i, value, 1)
    cpu.pattern(case.get('ordinal', 0))
    cpu.regs[2], cpu.regs[9] = 0x12345678, sx32(0xbad00040)
    cpu.regs[4] = case['address']
    cpu.regs[19] = sx32(case.get('before', 100000) - (case['clock'] if handler else 0))
    before = [cpu.regs[i] for i in PRESERVED]
    cp_before = dict(cpu.cp)
    if case['address'] in KNOWN:
        target = symbols[KNOWN[case['address']]]
        cpu.before_instruction[target] = lambda c: c.handler_debts.append(signed(c.regs[19], 32))
    if mutation:
        mutation(cpu)
    cpu.memory_writes.clear()
    cpu.active = True
    cpu.execute(target if handler else symbols['apu_read8'], max_steps=100000)
    cpu.active = False
    expected_value, expected_state = oracle(case, state)
    assert cpu.regs[2] == expected_value, ('value oracle', case, cpu.regs[2], expected_value)
    assert read_state(cpu) == expected_state, ('timer state oracle', case, read_state(cpu), expected_state)
    assert signed(cpu.regs[19], 32) == case.get('before', 100000) - case['clock'], ('cycle debit', case)
    assert [cpu.regs[i] for i in PRESERVED] == before, ('preserved caller register', case)
    assert cpu.cp == cp_before and not cpu.cp_writes and not cpu.cache_ops, 'CP0/cache changed'
    if case['address'] in KNOWN:
        assert cpu.handler_debts == [case.get('before', 100000) - case['clock']], ('handler deadline', case)
    return cpu


def scenarios():
    for clock in (21, 42):
        for rom in (0, 64):
            for address in (0, 1, 0xef, 0x100, 0x1f0, 0x1ff, 0x200,
                            0x3fff, 0x4000, 0x7fff, 0x8000, 0xffbf, 0xffc0, 0xfffd, 0xffff):
                yield dict(address=address, clock=clock, rom=rom, group='RAM_IPL')
        for address in range(0xf0, 0x100):
            yield dict(address=address, clock=clock, group='all_ports')
    for value in (0, 1, 0x7f, 0x80, 0xa6, 0xff):
        for address in (0xf2, 0xf3):
            yield dict(address=address, clock=21, dsp_address=value, group='DSP_mirror')
    for index in range(3):
        for clock in (21, 42):
            for before in (100000, 5):
                for mode in ('before', 'exact', 'after', 'late'):
                    for divs in ((1, 1, 1), (3, 5, 7), (0, 0, 0)):
                        yield dict(address=0xfd + index, clock=clock, before=before,
                                   timer=mode, divs=divs, group='timer_deadline')
            for control in (0, 1 << index):
                yield dict(address=0xfd + index, clock=clock, timer='late',
                           control=control, group='timer_enable')


def find_word(cpu, start, end, predicate):
    matches = [pc for pc in range(cpu.s[start], cpu.s[end], 4) if predicate(cpu.read(pc))]
    assert len(matches) == 1, ('mutation site', start, end, matches)
    return matches[0]


def missing_clock(cpu):
    pc = find_word(cpu, 'apu_read8', 'io_read8', lambda w: w == 0x02689822)
    cpu.write(pc, 0)


def wrong_fallback(cpu):
    pc = find_word(cpu, 'apu_read8', 'io_read8',
                   lambda w: w >> 26 == 36 and w >> 16 & 31 == 2)
    cpu.write(pc, 0x34020000)  # ori v0,zero,0


def missing_timer_clear(cpu):
    pc = find_word(cpu, 'end_t0out', 'read_t1out',
                   lambda w: w >> 26 == 40 and w >> 16 & 31 == 0)
    cpu.write(pc, 0)


def check_ram_pages(memory, symbols):
    """Writes always update ARAM and the tag for that 64-byte page, even under IPL."""
    cpu = CPU(ChainMap({}, memory))
    ram, tags = symbols['apu_ram'], symbols['jit_tags']
    assert cpu.blob(symbols['apu_map'], 1024) == bytes(1023) + b'\x40'
    assert tags + 4096 == symbols['jit_lookup']
    count = 0
    for page in range(1024):
        tag = tags + 4*page
        # End page 3 at $ef. The 16 I/O addresses have their own handlers.
        for offset, clock in ((0, 21), (47 if page == 3 else 63, 42)):
            address = page*64 + offset
            value = (page ^ offset) & 255
            cpu.write(symbols['apu_clock'], clock, 1)
            cpu.write(tag, page+0x10000)
            cpu.pattern(page)
            cpu.regs[4], cpu.regs[5], cpu.regs[19] = address, value, 1000
            cpu.memory_writes.clear()
            cpu.execute(symbols['apu_write8'])
            assert cpu.regs[19] == 1000-clock
            assert cpu.memory_writes == [((ram+address) & 0x1fffffff, 1, value),
                                         (tag & 0x1fffffff, 4, page+0x10001)]
            cpu.pattern(page)
            cpu.regs[4], cpu.regs[19] = address, 1000
            cpu.memory_writes.clear()
            cpu.execute(symbols['apu_read8'])
            expected = cpu.read(ram+address+64, 1) if page == 1023 else value
            assert cpu.regs[2] == expected and cpu.regs[19] == 1000-clock
            assert not cpu.memory_writes
            count += 1
    return count


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('elf', type=Path)
    p.add_argument('--baseline', type=Path)
    args = p.parse_args()
    current = image(args.elf)
    page_pairs = check_ram_pages(*load_elf(args.elf))
    baseline = image(args.baseline) if args.baseline else None
    counts, costs = Counter(), Counter()
    for ordinal, case in enumerate(scenarios()):
        case['ordinal'] = ordinal % 7
        cpu = execute(current, case)
        known = case['address'] in KNOWN
        if known:
            assert not cpu.backing_reads, ('known port read backing RAM', case)
            control = execute(current, case, handler=True)
            assert (cpu.writes, cpu.hi, cpu.lo) == (control.writes, control.hi, control.lo), ('handler equivalence', case)
        else:
            offset = case['address'] + (case.get('rom', 0) if case['address'] >= 0xffc0 else 0)
            assert cpu.backing_reads == [(offset, 1, cpu.regs[2])], ('backing read oracle', case)
            assert not cpu.writes, ('RAM/fallback wrote state', case)
        if baseline:
            old = execute(baseline, case)
            assert (cpu.writes, cpu.hi, cpu.lo) == (old.writes, old.hi, old.lo), ('parent state/write equivalence', case)
            assert [cpu.regs[i] for i in range(32) if i not in (1, 8, 9, 31)] == [old.regs[i] for i in range(32) if i not in (1, 8, 9, 31)], ('parent register equivalence', case)
            assert old.steps - cpu.steps == (8 if known else 0), ('instruction count', case, old.steps, cpu.steps)
            assert len(old.backing_reads) == 1
            costs['known_minus8' if known else 'RAM_fallback_equal'] += 1
        counts[case['group']] += 1
    faults = []
    for name, mutation, case, reasons in (
            ('missing_clock', missing_clock, dict(address=0xfd, clock=21, timer='exact'),
             ('value oracle', 'timer state oracle', 'cycle debit', 'handler deadline')),
            ('wrong_fallback', wrong_fallback, dict(address=0xf8, clock=21), ('value oracle',)),
            ('missing_timer_clear', missing_timer_clear, dict(address=0xfd, clock=21), ('timer state oracle',))):
        try:
            execute(current, case, mutation=mutation)
        except AssertionError as error:
            assert isinstance(error.args[0], tuple) and error.args[0][0] in reasons, (name, error)
            faults.append({'mutation': name, 'detected_by': error.args[0][0]})
        else:
            raise AssertionError(('mutation escaped', name))
    print(json.dumps({'status': 'PASS', 'cases': sum(counts.values()), 'ram_page_pairs': page_pairs,
                      'case_groups': dict(counts),
                      'known_ports': [hex(x) for x in KNOWN],
                      'fallback_ports': [hex(x) for x in FALLBACK], 'negative_controls': faults,
                      'baseline_differential': bool(baseline), 'instruction_cases': dict(costs),
                      'elf_sha256': hashlib.sha256(args.elf.read_bytes()).hexdigest(),
                      'baseline_sha256': hashlib.sha256(args.baseline.read_bytes()).hexdigest() if baseline else None,
                      'scope': 'new directed linked RAM/port/timer proof; no native timing or complete machine claim'}, indent=2))


if __name__ == '__main__':
    main()
