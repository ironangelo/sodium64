#!/usr/bin/env python3
"""Verify linked lookup publication, invalidation and replay with exact bounds."""
import argparse
from collections import ChainMap
from linked_cpu_regression import CPU, load_elf, sx32
from spc_lookup import jit_header

PHYSICAL = 0x1fffffff
LOOKUP_SIZE = 0x40000
GROUP_SIZE = 512
GROUP_COUNT = LOOKUP_SIZE // GROUP_SIZE
JIT_BUFFER = 0xa01c0000
ROM_BUFFER = JIT_BUFFER + LOOKUP_SIZE


def check(memory, symbols):
    cpu = CPU(memory.copy())
    start, end = symbols['jit_lookup'], symbols['jit_pointer']
    flags = symbols.get('jit_lookup_live_groups')
    poll = symbols.get('apu_poll')
    if poll is not None:
        cpu.write(poll, 3, 1)
        cpu.memory_writes.clear()
    assert start % 8 == end % 8 == 0 and end-start == 0x40000
    lo, hi = start & PHYSICAL, end & PHYSICAL
    # Every pointer, including stale or never-replayed entries, starts nonzero.
    # Both sentinels include adjacent live metadata, not just unused padding.
    cpu.memory.update((lo-32+i, 0xa5) for i in range(hi-lo+64))
    if flags is not None:
        assert cpu.blob(flags, GROUP_COUNT) == bytes(GROUP_COUNT), 'nonzero cold live groups'
        owner = flags & PHYSICAL
        cpu.memory.update((owner+i, 1) for i in range(GROUP_COUNT))
    cpu.pattern()
    before = cpu.regs.copy()
    cp, product = cpu.cp.copy(), (cpu.hi, cpu.lo)
    cpu.execute(symbols['reset_buffer'], stop=symbols['compile_block'])
    if poll is not None:
        assert cpu.read(poll, 1) == 0
        assert cpu.memory_writes[-1] == (poll & PHYSICAL, 1, 0)
        assert sum(a == (poll & PHYSICAL) for a, _, _ in cpu.memory_writes) == 1
    assert cpu.blob(start, hi-lo) == bytes(hi-lo), 'lookup entry survived reset'
    assert cpu.blob(start-32, 32) == bytes([0xa5])*32, 'leading owner overwritten'
    assert cpu.blob(end+4, 28) == bytes([0xa5])*28, 'trailing owner overwritten'
    assert cpu.read(end) == 0xa01c0000, 'JIT pointer was not reset'
    clobbers = (1, 8, 9, 31) if flags is None else (1, 8, 9, 10, 11, 12, 31)
    assert all(cpu.regs[i] == before[i] for i in range(32) if i not in clobbers)
    # Restarted compilation installs its own link before calling the emitter.
    assert cpu.regs[31] & 0xffffffff == symbols['reset_buffer']+8
    assert (cpu.hi, cpu.lo) == product and cpu.cp == cp and not cpu.cp_writes
    coverage = set()
    cleared_groups = []
    for address, width, value in cpu.memory_writes:
        if poll is not None and address == (poll & PHYSICAL):
            assert (width, value) == (1, 0)
            continue
        assert value == 0 or address == hi, 'nonzero lookup publication during reset'
        if flags is not None and owner <= address < owner+GROUP_COUNT:
            assert width == 1 and value == 0, 'invalid live-group clear'
            cleared_groups.append(address-owner)
            continue
        assert lo <= address and address+width <= hi+4, 'write escaped lookup/pointer owner'
        if address < hi:
            assert not coverage.intersection(range(address, address+width)), 'duplicate clear'
            coverage.update(range(address, address+width))
    assert len(coverage) == 0x40000, 'incomplete lookup invalidation'
    if flags is not None:
        assert sorted(cleared_groups) == list(range(GROUP_COUNT))
        assert cpu.blob(flags, GROUP_COUNT) == bytes(GROUP_COUNT)
    return cpu.steps


def check_publication(memory, symbols):
    cpu = CPU(memory.copy())
    lookup = symbols['jit_lookup'] & PHYSICAL
    flags = symbols['jit_lookup_live_groups'] & PHYSICAL
    for group in range(GROUP_COUNT):
        for offset in (0, 1, 127):
            pc = group*128 + offset
            cpu.pattern()
            cpu.regs[16], cpu.regs[5] = pc, sx32(JIT_BUFFER + 0x100)
            # First aligned code address after a 32-byte header.
            end = (pc + 1) & 0xffff
            cpu.regs[4] = end
            cpu.write(symbols['jit_pointer'], JIT_BUFFER + 20)
            cpu.memory_writes.clear()
            cpu.execute(symbols['jit_publish_lookup'], stop=symbols['jit_lookup_published'])
            mark = (flags+group, 1, 1)
            header = (JIT_BUFFER & PHYSICAL) + 20
            word = 8 if pc >> 6 == end >> 6 else header | 0x80000000
            assert cpu.memory_writes[-4:] == [
                mark, (header + 2, 2, (end >> 6)*4), (header + 8, 4, 0),
                (lookup+4*pc, 4, word),
            ], 'lookup published without its owner'
    return GROUP_COUNT*3


def check_overflow_replay(memory, symbols):
    """Compile and run SPC code, stale a block, overflow, then reuse rebuilt code."""
    lookup = symbols['jit_lookup']
    pointer = symbols['jit_pointer']
    tags = symbols['jit_tags']
    flags = symbols.get('jit_lookup_live_groups')
    pcs, fresh = (0x027c, 0x0280, 0xff80), 0x8200

    def dispatch(cpu, pc, expected):
        cpu.write(symbols['apu_count'], pc, 2)
        cpu.pattern()
        cpu.regs[19], cpu.regs[7] = 4096, 0
        cpu.execute(symbols['apu_execute'], stop=symbols['cpu_execute'])
        assert cpu.read(symbols['apu_count'], 2) == pc+4
        assert cpu.read(symbols['apu_accum'], 1) == expected
        assert 4096-cpu.regs[19] == 6*21
        header = jit_header(cpu.read(lookup+pc*4))
        assert 0x801c0000 <= header < 0x80200000
        return header, cpu.read(pointer)

    def check_cleared(cpu, groups):
        assert cpu.blob(lookup, LOOKUP_SIZE) == bytes(LOOKUP_SIZE), 'lookup survived reset'
        assert cpu.read(pointer) == JIT_BUFFER
        if flags is None:
            return
        assert cpu.blob(flags, GROUP_COUNT) == bytes(GROUP_COUNT), 'live groups survived reset'
        lo, hi = lookup & PHYSICAL, pointer & PHYSICAL
        writes = [(address-lo, width, value) for address, width, value in cpu.memory_writes
                  if lo <= address < hi]
        expected = [(offset, 8, 0) for group in groups
                    for offset in range(group*GROUP_SIZE, (group+1)*GROUP_SIZE, 8)]
        assert writes == expected, 'reset wrote outside its live groups'

    for cursor, from_emitter in ((ROM_BUFFER, False), (ROM_BUFFER-64, True)):
        cpu = CPU(memory.copy())
        assert cpu.blob(lookup, LOOKUP_SIZE) == bytes(LOOKUP_SIZE), 'cold lookup not zero'
        cpu.pattern()
        cpu.execute(symbols['apu_invalidate_jit'])
        check_cleared(cpu, ())
        cpu.write(symbols['apu_clock'], 21, 1)
        cpu.write(symbols['apu_map']+0x3ff, 0, 1)
        for pc in (*pcs, fresh):
            cpu.write(symbols['apu_ram']+pc, 0xe8312f00)  # MOV A,#$31; BRA +0
        for pc in pcs:
            compiled = dispatch(cpu, pc, 0x31)
            assert dispatch(cpu, pc, 0x31) == compiled, 'warm block was not reused'

        stale = cpu.read(lookup+pcs[0]*4)
        tag_offset = pcs[0]//64*4
        cpu.pattern()
        cpu.regs[4], cpu.regs[5], cpu.regs[19] = pcs[0]+1, 0x42, 4096
        cpu.execute(symbols['apu_write8'])
        assert cpu.read(lookup+pcs[0]*4) == stale
        assert cpu.read(tags+tag_offset) != cpu.read(stale+4), 'block did not become stale'
        tag_bytes = cpu.blob(tags, 4096)

        reached = []
        attempted_emit = []

        def after_reset(machine):
            check_cleared(machine, sorted({pc//128 for pc in pcs}))
            assert machine.blob(tags, 4096) == tag_bytes
            reached.append(True)

        def before_reset(machine):
            assert bool(attempted_emit) == from_emitter, 'wrong overflow path'
            machine.memory_writes.clear()
            machine.before_instruction[symbols['compile_block']] = after_reset

        cpu.write(pointer, cursor)
        cpu.before_instruction[symbols['emit_op']] = lambda _: attempted_emit.append(True)
        cpu.before_instruction[symbols['reset_buffer']] = before_reset
        compiled = dispatch(cpu, fresh, 0x31)
        assert reached == [True], 'did not reach common reset and restart'
        assert dispatch(cpu, fresh, 0x31) == compiled
        assert all(cpu.read(lookup+pc*4) == 0 for pc in pcs)
        rebuilt = dispatch(cpu, pcs[0], 0x42)
        assert dispatch(cpu, pcs[0], 0x42) == rebuilt
    return 2



def check_source_revalidation(memory, symbols, pc=0x0280, can_reuse=True):
    """Distinguish real source changes from unrelated writes on the tagged page."""
    cpu = CPU(memory.copy())
    lookup = symbols['jit_lookup'] + pc * 4
    pointer = symbols['jit_pointer']
    tag = symbols['jit_tags'] + (pc // 64) * 4
    cpu.write(symbols['apu_clock'], 21, 1)
    cpu.write(symbols['apu_map'] + 0x3ff, 0, 1)
    cpu.write(symbols['apu_ram'] + pc, 0xe8312f00)  # MOV A,#$31; BRA +0

    def dispatch(expected):
        cpu.write(symbols['apu_count'], pc, 2)
        cpu.pattern()
        cpu.regs[19], cpu.regs[7] = 4096, 0
        cpu.execute(symbols['apu_execute'], stop=symbols['cpu_execute'])
        assert cpu.read(symbols['apu_count'], 2) == pc + 4
        assert cpu.read(symbols['apu_accum'], 1) == expected, 'stale instruction material'
        assert 4096 - cpu.regs[19] == 6 * 21
        return jit_header(cpu.read(lookup)), cpu.read(pointer)

    def write_spc(address, value):
        cpu.pattern()
        cpu.regs[4], cpu.regs[5], cpu.regs[19] = address, value, 4096
        cpu.execute(symbols['apu_write8'])

    original = dispatch(0x31)
    header = original[0]
    assert (header + 12) % 32 == 0
    if can_reuse:
        assert cpu.blob(header - 20, 5) == b'\x04\xe8\x31\x2f\x00'
    else:
        assert cpu.read(header - 20, 1) == 0
    unrelated = pc & ~63 if pc & 63 else pc + 15
    write_spc(unrelated, 0x72)
    assert cpu.read(tag) != cpu.read(header + 4)
    after_unrelated = dispatch(0x31)
    if can_reuse:
        assert after_unrelated == original, 'unrelated page write forced recompilation'
        assert cpu.read(header + 4) == cpu.read(header + 8) == cpu.read(tag)
    else:
        assert after_unrelated != original, 'ineligible source skipped recompilation'
    write_spc(pc + 1, 0x42)
    assert dispatch(0x42) != after_unrelated, 'changed operand reused old code'


def check_dispatch_words(memory, s):
    """Exercise hits, full-width mismatches, demotion and the last arena line."""
    cpu = CPU(memory.copy())
    pc = 0x0280
    slot = s['jit_lookup'] + pc * 4
    page = s['jit_tags'] + (pc >> 6) * 4
    assert cpu.read(s['jit_pointer']) == JIT_BUFFER
    cpu.write(s['apu_clock'], 21, 1)

    def dispatch(value):
        cpu.pattern()
        cpu.regs[19], cpu.regs[7] = 4096, 0
        cpu.write(s['apu_count'], pc, 2)
        cpu.execute(s['apu_execute'], stop=s['cpu_execute'])
        assert cpu.read(s['apu_accum'], 1) == value, 'stale compact block'
        assert cpu.read(s['apu_count'], 2) == pc + 4 and cpu.regs[19] == 4096 - 6*21
        return cpu.read(slot), cpu.read(s['jit_pointer'])

    for tag in (0, 1, 0x7fff, 0x8000, 0x10000, 0xffff0000):
        cpu.pattern()
        cpu.execute(s['apu_invalidate_jit'])
        cpu.write(page, tag)
        cpu.write(s['apu_ram'] + pc, 0xe8312f00)  # MOV A,#$31 / BRA +0
        first = dispatch(0x31)
        entry = first[0]
        header = jit_header(entry)
        assert header == 0x801c0014
        assert entry == ((tag << 16 | 8) if tag < 0x8000 else header)
        assert dispatch(0x31) == first

        # A new tag with identical low 16 bits must still reject changed code.
        cpu.write(s['apu_ram'] + pc + 1, 0x52, 1)
        cpu.write(page, tag ^ 0x10000)
        second = dispatch(0x52)
        assert second[1] > first[1] and dispatch(0x52) == second

    # Changing a different byte reuses the code but restores header lookup.
    cpu.write(page, 1)
    cpu.write(s['apu_ram'] + pc + 1, 0x63, 1)
    entry, cursor = dispatch(0x63)
    assert 0 < entry < 0x80000000
    cpu.write(s['apu_ram'] + pc + 12, 0x55, 1)
    cpu.write(page, 2)
    assert dispatch(0x63) == (jit_header(entry), cursor)
    assert dispatch(0x63) == (jit_header(entry), cursor)

    cpu.pattern()
    cpu.regs[16], cpu.regs[4] = pc, pc+4
    cpu.regs[5] = sx32(ROM_BUFFER)
    cpu.write(s['jit_pointer'], ROM_BUFFER - 32 - 12)
    cpu.execute(s['jit_publish_lookup'], stop=s['jit_lookup_published'])
    assert cpu.read(slot) == 0x2fff8
    assert jit_header(cpu.read(slot)) == 0x801fffd4


def check_clock_change(memory, symbols):
    """Run cached NOP blocks, operate the linked settings menu, then dispatch again."""
    pcs = (0x0200, 0x8200, 0xfe00)
    start = symbols['jit_lookup']
    pointer = symbols['jit_pointer']
    flags = symbols.get('jit_lookup_live_groups')
    clock = symbols['apu_clock']
    options = ('counter_set', 'layer_set', 'precision_set', 'skipped_set', 'audio_set')

    def dispatch(cpu, pc, clock_value):
        cpu.write(symbols['apu_count'], pc, 2)
        cpu.pattern()
        cpu.regs[19], cpu.regs[7] = 4096, 0
        cpu.execute(symbols['apu_execute'], stop=symbols['cpu_execute'], max_steps=15000)
        cycles = 2*(cpu.read(symbols['apu_count'], 2)-pc)
        assert cycles > 0
        assert 4096-cpu.regs[19] == cycles*clock_value, 'cached debit uses the wrong clock'

    def close(cpu, selected):
        start_button, down, left, right = 0x10, 4, 2, 1
        current = cpu.read(clock, 1)
        old_options = [cpu.read(symbols[name], 1) for name in options]
        joybus = symbols['joybus_cmd'] & 0x1fffffff

        def update(button_samples):
            samples = iter(button_samples)
            input_pc = symbols['get_pressed']

            def sample(c):
                # Supply the Joybus result, then execute the actual edge detector.
                buttons = next(samples, None)
                assert buttons is not None, 'menu requested unexpected input'
                c.memory[joybus+4] = buttons
                c.before_instruction[input_pc] = sample

            cpu.pattern()
            cpu.regs[4] = cpu.read(symbols['framebuffer'])
            cpu.before_instruction[input_pc] = sample
            cpu.execute(symbols['update_menu'], stop=symbols['menu_return'])
            del cpu.before_instruction[input_pc]
            assert next(samples, None) is None, 'menu returned before consuming the input'

        cpu.memory[joybus+2] = 0  # Controller connected.
        cpu.memory[symbols['frame_count'] & 0x1fffffff] = 0
        if 'remote_frame_bridge' in symbols:
            cpu.hooks[symbols['remote_frame_bridge']] = lambda _cpu: None
        update([0])  # Release Start from the preceding game frame.
        cpu.memory_writes.clear()
        buttons = [start_button]
        if selected != current:
            # Five separate D-pad edges select the sixth option, APU underclock.
            buttons.extend([0, down] * 5)
            buttons.extend((0, right if selected == 42 else left))
        buttons.extend((0, start_button))
        update(buttons)
        assert cpu.read(symbols['underclk_set'], 1) == (4 if selected == 42 else 0), 'menu did not select the requested APU clock'
        assert cpu.read(clock, 1) == selected, 'menu did not apply the requested APU clock'
        assert [cpu.read(symbols[name], 1) for name in options] == old_options

    for old, new in ((42,21),(21,42)):
        cpu = CPU(memory.copy())
        cpu.write(clock, old, 1)
        cpu.write(symbols['underclk_set'], 4 if old == 42 else 0, 1)
        for pc in pcs:
            dispatch(cpu, pc, old)
        compiled = cpu.read(pointer)
        assert compiled > 0xa01c0000
        entries = [cpu.read(start+4*pc) for pc in pcs]
        assert all(0x801c0000 <= jit_header(value) < 0x80200000 for value in entries)
        if flags is not None:
            groups = cpu.blob(flags, GROUP_COUNT)
        close(cpu, old)
        lookup, limit = start & 0x1fffffff, pointer & 0x1fffffff
        assert not any(lookup <= address <= limit or address == (clock & 0x1fffffff)
                       for address, _, _ in cpu.memory_writes), 'unchanged menu close wrote APU cache state'
        assert cpu.read(pointer) == compiled
        assert [cpu.read(start+4*pc) for pc in pcs] == entries
        if flags is not None:
            assert cpu.blob(flags, GROUP_COUNT) == groups
        dispatch(cpu, pcs[0], old)
        assert cpu.read(pointer) == compiled, 'unchanged menu close evicted cached code'
        tags = cpu.blob(symbols['jit_tags'], 4096)
        close(cpu, new)
        assert cpu.blob(start, 0x40000) == bytes(0x40000), 'old-clock lookup survived menu close'
        assert cpu.read(pointer) == 0xa01c0000
        assert cpu.blob(symbols['jit_tags'], 4096) == tags
        if flags is not None:
            assert cpu.blob(flags, GROUP_COUNT) == bytes(GROUP_COUNT)
        for pc in pcs:
            dispatch(cpu, pc, new)
        assert all(cpu.read(start+4*pc) for pc in pcs)
        compiled = cpu.read(pointer)
        dispatch(cpu, pcs[1], new)
        assert cpu.read(pointer) == compiled
    return len(pcs)*2


def check_timer_poll(memory, s):
    """Reach the emitted return, repeat one iteration, then force every exit."""
    from test_apu_known_io_read import FIELDS, initial_state, oracle
    assert s['apu_halt'] % 2 == 0 and s['apu_poll'] == s['apu_halt'] + 1
    count = 0
    for op, reg in ((0xe5, 'apu_accum'), (0xe9, 'apu_reg_x'), (0xec, 'apu_reg_y')):
        for timer in range(3):
            for event in ('before', 'exact', 'after', 'late', 'pending', 'source', 'dsp',
                          'clock', 'cross', 'ipl', 'other_operand', 'branch'):
                cpu = CPU(ChainMap({}, memory))
                clock = 42 if event == 'clock' else 21
                pc = {'cross': 0x23c, 'ipl': 0xffc0}.get(event, 0x235)
                cpu.write(s['apu_count'], pc, 2)
                cpu.write(s['apu_clock'], clock, 1)
                cpu.write(s['apu_flags'], 0xfd, 1)
                cpu.write(s['apu_map'] + 1023, 0, 1)
                cpu.write(s[reg], 0x85, 1)
                port = 0xfd + timer
                code = [op, port, int(event == 'other_operand'), 0xf0, 0xfc if event == 'branch' else 0xfb]
                for i, v in enumerate(code):
                    cpu.write(s['apu_ram'] + pc + i, v, 1)

                def set_timer(mode, pending):
                    case = dict(address=port, clock=clock, timer=mode)
                    state = initial_state(case)
                    state['apu_tmouts'][timer] = pending
                    for key, values in state.items():
                        for i, value in enumerate(values):
                            width = FIELDS[key][0]
                            cpu.write(s[key] + i*width, value, width)
                    return oracle(case, state)

                def dispatch():
                    cpu.pattern()
                    cpu.regs[19], cpu.regs[7] = 100000, 99700
                    cpu.memory_writes.clear()
                    cpu.execute(s['apu_execute'], stop=s['cpu_execute'], max_steps=15000)
                    return (cpu.read(s['apu_count'], 2), cpu.read(s[reg], 1),
                            cpu.read(s['apu_flags'], 1), 100000-cpu.regs[19])

                set_timer('idle', 0)
                first = dispatch()
                count += 1
                if event in ('clock', 'cross', 'ipl', 'other_operand', 'branch'):
                    assert not cpu.read(s['apu_poll'], 1), ('ineligible timer poll', event)
                    continue
                assert first == (pc, 0, 0x7f, 168)
                assert cpu.read(s['apu_poll'], 1) == timer + 1
                assert dispatch() == first and not cpu.memory_writes
                if event == 'dsp':
                    cpu.regs[7] = cpu.regs[19]
                    cpu.execute(s['apu_execute'], stop=s['dsp_sample'], max_steps=8)
                    assert not cpu.memory_writes
                elif event == 'source':
                    cpu.write(s['apu_ram'] + pc + 4, 0xfa, 1)
                    cpu.write(s['jit_tags'] + (pc >> 6)*4, 1)
                    assert dispatch() == (pc-1, 0, 0x7f, 168)
                    assert not cpu.read(s['apu_poll'], 1)
                else:
                    value, expected = set_timer('idle', 9) if event == 'pending' else set_timer(event, 0)
                    assert dispatch() == ((pc+5, value, 0x7d, 126) if value else first)
                    for key, values in expected.items():
                        width = FIELDS[key][0]
                        for i, v in enumerate(values):
                            assert cpu.read(s[key] + i*width, width) == v & ((1 << (8*width))-1)
                    assert cpu.read(s['apu_poll'], 1) == (0 if value else timer + 1)
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('elf')
    args = parser.parse_args()
    memory, symbols = load_elf(args.elf)
    steps = check(memory, symbols)
    publications = check_publication(memory, symbols) if 'jit_lookup_live_groups' in symbols else 0
    overflow_replays = check_overflow_replay(memory, symbols)
    check_dispatch_words(memory, symbols)
    clock_rebuilds = check_clock_change(memory, symbols)
    polls = check_timer_poll(memory, symbols)
    # Real emitted-code faults: omit a store, omit the delay-slot store, or
    # stop one batch early. All must fail independently of the positive run.
    begin, end = symbols['reset_loop'], symbols['compile_block']
    words = [(pc, int.from_bytes(bytes(memory.get((pc+i) & 0x1fffffff, 0) for i in range(4)), 'big'))
             for pc in range(begin, begin+80, 4)]
    stores = [(pc, word) for pc, word in words if word >> 26 == 63]
    assert len(stores) == 8, 'expected eight linked SD stores'
    mutants = [(stores[0][0], 0), (stores[-1][0], 0)]
    for pc, word in words:
        if word >> 26 in (8, 9) and (word >> 16 & 31) == 8 and (word & 65535) == 64:
            mutants.append((pc, (word & ~65535) | 128))
    assert len(mutants) == 3
    for pc, replacement in mutants:
        bad = memory.copy()
        for i, byte in enumerate(replacement.to_bytes(4, 'big')):
            bad[(pc+i) & 0x1fffffff] = byte
        try:
            check(bad, symbols)
        except AssertionError:
            continue
        raise AssertionError('reset fault accepted')
    cpu = CPU(memory.copy())
    call = [pc for pc in range(symbols['menu_close'],symbols['menu_close']+64,4)
            if cpu.read(pc) >> 26 == 3 and
            (((pc+4)&0xf0000000) | ((cpu.read(pc)&0x3ffffff)<<2)) == symbols['apu_invalidate_jit']]
    assert len(call) == 1
    cpu.write(call[0], 0)
    try:
        check_clock_change(cpu.memory, symbols)
    except AssertionError as error:
        assert str(error) == 'old-clock lookup survived menu close'
    else:
        raise AssertionError('missing clock invalidation fault accepted')
    cpu = CPU(memory.copy())
    setting_store = symbols['menu_close']-4
    assert cpu.read(setting_store) == 0xa1090000, 'expected the right-button setting store'
    cpu.write(setting_store, 0)
    try:
        check_clock_change(cpu.memory, symbols)
    except AssertionError as error:
        assert str(error) == 'menu did not select the requested APU clock'
    else:
        raise AssertionError('missing menu setting update fault accepted')
    faults = 5
    revalidation_cases = 0
    if 'revalidate_jit_source' in symbols:
        check_source_revalidation(memory, symbols)
        for pc in (0x027c, 0x027e, 0xffc0):
            check_source_revalidation(memory, symbols, pc=pc, can_reuse=False)
        revalidation_cases = 4
        cpu = CPU(memory.copy())
        mismatch_branch = symbols['compare_jit_source'] + 8
        assert cpu.read(mismatch_branch) >> 26 == 5
        cpu.write(mismatch_branch, 0)
        try:
            check_source_revalidation(cpu.memory, symbols)
        except AssertionError as error:
            assert str(error) == 'stale instruction material'
        else:
            raise AssertionError('source mismatch fault accepted')
        faults += 1
    if publications:
        cpu = CPU(memory.copy())
        stores = [pc for pc in range(symbols['jit_publish_lookup'], symbols['jit_lookup_published'], 4)
                  if cpu.read(pc) >> 26 == 40]
        assert len(stores) == 1, 'expected one live-group byte store'
        cpu.write(stores[0], 0)
        try:
            check_publication(cpu.memory, symbols)
        except AssertionError as error:
            assert str(error) == 'lookup published without its owner'
        else:
            raise AssertionError('missing live-group store fault accepted')
        faults += 1
    print(f'APU_LOOKUP_RESET PASS entries=65536 bytes=262144 faults={faults} instructions={steps} '
          f'publications={publications} overflow_replays={overflow_replays} timer_poll_cases={polls} '
          f'clock_rebuilds={clock_rebuilds} source_revalidation_cases={revalidation_cases} menu_transitions=4; no N64 timing claim')


if __name__ == '__main__':
    main()
