#!/usr/bin/env python3
"""Linked direct-port dispatch, generated-code, clock and invalidation proof.

Reuses the existing CPU runner and generic-reader timer/value oracle. This is
not a native timing, interrupt, cache/bus or full SPC/DSP fidelity model.
"""
import argparse
from collections import ChainMap
import hashlib
import json
from pathlib import Path

from linked_cpu_regression import CPU, load_elf, signed, sx32
import test_apu_known_io_read as io


BUFFER = 0xa01c0000
DEBT = 100000
GUEST_REGS = {'apu_flags': 0, 'apu_accum': 0x35, 'apu_reg_x': 2,
              'apu_reg_y': 3, 'apu_stack': 0x7f, 'apu_halt': 0}


def put(memory, address, value, size=4):
    address &= 0x1fffffff
    value &= (1 << (size * 8)) - 1
    for i, byte in enumerate(value.to_bytes(size, 'big')):
        memory[address + i] = byte


def jal(address):
    return 0x0c000000 | (address >> 2 & 0x03ffffff)


def generic_control(memory, symbols):
    """Same layout, original four-word generic-read emitter callsite."""
    control = memory.copy()
    address = symbols['apu_read8']
    words = (0x3c080000 | ((address + 0x8000) >> 16 & 65535),
             0x25080000 | (address & 65535), jal(symbols['emit_jal']), 0)
    for i, word in enumerate(words):
        put(control, symbols['apu_direct_read_call'] + i * 4, word)
    return control


def check_control_image(candidate, control):
    # Compare the raw allocated image before io.image installs RAM/map fixtures.
    memory, symbols = load_elf(candidate)
    actual, control_symbols = load_elf(control)
    assert symbols == control_symbols, 'control symbol layout differs'
    assert generic_control(memory, symbols) == actual, 'control differs beyond the original generic callsite'
    return hashlib.sha256(Path(control).read_bytes()).hexdigest()


def target(symbols, operand):
    return symbols[f'apu_read_direct_{operand:02x}'] if operand in io.KNOWN else symbols['apu_read8']


def check_selector(memory, symbols):
    cpu = CPU(ChainMap({}, memory))
    cases = 0
    for operand in range(256):
        for budget in (0, 19, 20):
            cpu.pattern(operand)
            cpu.regs[2], cpu.regs[5], cpu.regs[6] = operand, sx32(BUFFER), sx32(BUFFER + 4096)
            initial = cpu.regs.copy()
            cp, hilo = cpu.cp.copy(), (cpu.hi, cpu.lo)
            cpu.write(symbols['jit_block_cycles'], budget)
            cpu.memory_writes.clear()
            cpu.cache_ops.clear()
            cpu.execute(symbols['emit_direct_read'], max_steps=64)
            assert cpu.read(BUFFER) == jal(target(symbols, operand)), ('emitted target', operand)
            assert cpu.regs[5] == sx32(BUFFER + 4), 'emitted size changed'
            assert cpu.read(symbols['jit_block_cycles']) == budget + 1, 'guest bus budget'
            assert all(cpu.regs[i] == initial[i] for i in range(32) if i not in (1, 5, 8, 9)), \
                ('emitter clobber', operand)
            assert cpu.memory_writes == [
                (symbols['jit_block_cycles'] & 0x1fffffff, 4, budget + 1),
                (BUFFER & 0x1fffffff, 4, jal(target(symbols, operand)))], 'emitter write extent/order'
            assert len(cpu.cache_ops) == 2 and cpu.cp == cp and not cpu.cp_writes
            assert (cpu.hi, cpu.lo) == hilo
            cases += 1
    return cases


def check_helpers(loaded):
    memory, symbols = loaded
    cases = 0
    costs = set()
    for original in io.scenarios():
        port = original['address']
        if port not in io.KNOWN:
            continue
        for page in (0, 1):
            case = dict(original, address=port | page << 8)
            direct = io.execute(loaded, case, entry=f'apu_read_direct_{port:02x}')
            generic = io.execute(loaded, case)
            assert direct.regs[2] == generic.regs[2]
            assert all(direct.regs[i] == generic.regs[i] for i in range(32)
                       if i not in (1, 8, 10)), ('helper GPR differential', case)
            assert (direct.hi, direct.lo, direct.cp) == (generic.hi, generic.lo, generic.cp)
            assert io.read_state(direct) == io.read_state(generic)
            assert direct.writes == generic.writes, ('handler writes/debits', case)
            assert direct.backing_reads == generic.backing_reads, ('backing reads', case)
            assert direct.handler_debts == generic.handler_debts, ('handler entry debit', case)
            difference = generic.steps - direct.steps
            assert difference == (7 if page == 0 else 0), ('instruction delta', case, difference)
            costs.add((page, difference))
            cases += 1
    return cases, sorted(costs)


class JitCPU(CPU):
    def __init__(self, memory, symbols):
        super().__init__(ChainMap({}, memory))
        self.s = symbols
        self.active = False
        self.events = []
        self.runtime_writes = []
        self.read_targets = []
        self.handlers = []
        self.read_entries = [symbols['apu_read8']] + [target(symbols, p) for p in io.KNOWN]
        for entry in self.read_entries:
            self.before_instruction[entry] = self.read_hook(entry)
        self.before_instruction[symbols['apu_write8']] = self.write_hook
        for name in io.KNOWN.values():
            entry = symbols[name]
            self.before_instruction[entry] = self.handler_hook(entry)

    def read_hook(self, entry):
        def observe(cpu):
            self.before_instruction[entry] = observe
            if not self.active:
                return
            record = ['read', self.regs[4] & 65535, signed(self.regs[19], 32)]
            self.events.append(record)
            self.read_targets.append(entry)
            address = self.regs[31] & 0xffffffff

            def returned(cpu):
                record.extend((self.regs[2], signed(self.regs[19], 32)))

            self.before_instruction[address] = returned
        return observe

    def write_hook(self, cpu):
        self.before_instruction[self.s['apu_write8']] = self.write_hook
        if self.active:
            self.events.append(['write', self.regs[4] & 65535, self.regs[5] & 255,
                                signed(self.regs[19], 32)])

    def handler_hook(self, entry):
        def observe(cpu):
            self.before_instruction[entry] = observe
            if self.active:
                self.handlers.append((entry, signed(self.regs[19], 32)))
        return observe

    def write(self, address, value, size=4):
        if self.active:
            self.runtime_writes.append((address & 0x1fffffff, size, value & ((1 << (size * 8)) - 1)))
        super().write(address, value, size)

    def enter(self, cpu):
        self.active = True

    def arm(self, pc):
        pointer = self.read(self.s['jit_lookup'] + pc * 4)
        if pointer:
            self.before_instruction[pointer + 12] = self.enter

        def published(cpu):
            self.arm(pc)

        self.before_instruction[self.s['jit_lookup_published']] = published


def prepare_guest(cpu, pc, flags, clock):
    cpu.active = False
    for name, value in dict(GUEST_REGS, apu_flags=flags).items():
        cpu.write(cpu.s[name], value, 1)
    cpu.write(cpu.s['apu_count'], pc, 2)
    cpu.write(cpu.s['apu_clock'], clock, 1)
    cpu.write(cpu.s['apu_map'] + 1023, 0, 1)
    case = {'address': 0xfd, 'clock': clock, 'before': DEBT,
            'timer': 'late', 'control': 7, 'divs': (3, 5, 7)}
    for name, values in io.initial_state(case).items():
        width, _ = io.FIELDS[name]
        for i, value in enumerate(values):
            cpu.write(cpu.s[name] + i * width, value, width)
    cpu.write(cpu.s['dsp_addr'], 0xa6, 1)
    for i in range(128):
        cpu.write(cpu.s['dsp_regs'] + i, (i * 13 ^ 0xb7) & 255, 1)
    for i, value in enumerate((0x23, 0x56, 0x89, 0xbc)):
        cpu.write(cpu.s['apu_inputs'] + i, value, 1)
    cpu.pattern()
    cpu.regs[19], cpu.regs[7] = DEBT, 0
    cpu.events.clear()
    cpu.handlers.clear()
    cpu.read_targets.clear()
    cpu.runtime_writes.clear()
    cpu.cp_writes.clear()
    cpu.arm(pc)


def run_guest(cpu, pc, flags, clock):
    prepare_guest(cpu, pc, flags, clock)
    cpu.execute(cpu.s['apu_execute'], stop=cpu.s['cpu_execute'])
    cpu.active = False
    assert not cpu.cp_writes
    state = {name: cpu.read(cpu.s[name], 1) for name in GUEST_REGS}
    state['pc'] = cpu.read(cpu.s['apu_count'], 2)
    state['debt'] = signed(cpu.regs[19], 32)
    state['timers'] = io.read_state(cpu)
    state['dsp_regs'] = cpu.blob(cpu.s['dsp_regs'], 128).hex()
    state['ram'] = hashlib.sha256(cpu.blob(cpu.s['apu_ram'], 65536)).hexdigest()
    return {'state': state, 'events': cpu.events.copy(), 'handlers': cpu.handlers.copy(),
            'writes': cpu.runtime_writes.copy(), 'hilo': (cpu.hi, cpu.lo)}


def pair(memory, previous, symbols, code, *, pc=0x400, clock=21, flags=(0, 0x20),
         expected_reads=None, expected_pc=None, expected_cycles=None, expected_targets=None):
    cpus = [JitCPU(mem, symbols) for mem in (memory, previous)]
    for cpu in cpus:
        for i, byte in enumerate(code):
            cpu.write(symbols['apu_ram'] + ((pc + i) & 65535), byte, 1)
        cpu.write(symbols['jit_pointer'], BUFFER)
    first_pointer = None
    for p in flags:
        results = [run_guest(cpu, pc, p, clock) for cpu in cpus]
        assert results[0] == results[1], ('generated differential', code.hex(), pc, p)
        assert all(len(e) == 5 for e in results[0]['events'] if e[0] == 'read'), 'missing return observation'
        if expected_targets is not None:
            assert cpus[0].read_targets == expected_targets, 'generated read targets'
        assert all(t == symbols['apu_read8'] for t in cpus[1].read_targets), 'control bypassed generic reader'
        state = results[0]['state']
        if expected_reads is not None:
            actual = [e[1] for e in results[0]['events'] if e[0] == 'read']
            wanted = expected_reads(p) if callable(expected_reads) else expected_reads
            assert actual == wanted, ('guest read order', code.hex(), p, actual, wanted)
        if expected_pc is not None:
            assert state['pc'] == expected_pc
        if expected_cycles is not None:
            assert DEBT - state['debt'] == expected_cycles * clock
        pointers = tuple(cpu.read(symbols['jit_pointer']) for cpu in cpus)
        assert pointers[0] == pointers[1], 'generated length differs'
        if first_pointer is None:
            first_pointer = pointers
        else:
            assert pointers == first_pointer, 'unchanged block was recompiled'
    return cpus


def check_generated(memory, previous, symbols):
    cases = 0
    for operand in range(256):
        for clock in (21, 42):
            pair(memory, previous, symbols, bytes((0xe4, operand, 0x2f, 0)), clock=clock,
                 expected_reads=lambda p: [operand | ((p & 0x20) << 3)],
                 expected_pc=0x404, expected_cycles=7,
                 expected_targets=[target(symbols, operand)])
            cases += 2
    # Same-block P transitions, read-clear repetition, RMW and direct word
    # families. Their later generic accesses retain their existing ordering.
    for clock in (21, 42):
        programs = (
            ('20e4f440e4f42f00', [0xf4, 0x1f4], 14, [target(symbols, 0xf4)] * 2),
            ('e4fde4fd2f00', lambda p: [0xfd | ((p & 0x20) << 3)] * 2, 10, [target(symbols, 0xfd)] * 2),
            ('abfd2f00', lambda p: [0xfd | ((p & 0x20) << 3)], 8, [target(symbols, 0xfd)]),
            ('bafd2f00', lambda p: [0xfd | ((p & 0x20) << 3), 0xfe | ((p & 0x20) << 3)], 9,
             [target(symbols, 0xfd), symbols['apu_read8']]),
            # Preserve the existing MOVW high-byte read at direct+$100. This
            # differential test does not certify the inherited SPC wrap rule.
            ('baff2f00', lambda p: [0xff | ((p & 0x20) << 3), 0x100 + ((p & 0x20) << 3)], 9,
             [target(symbols, 0xff), symbols['apu_read8']]),
            ('e5f4002f00', [0xf4], 8, [symbols['apu_read8']]),
            ('f4f22f00', lambda p: [0xf4 | ((p & 0x20) << 3)], 8, [symbols['apu_read8']]),
        )
        for code, reads, cycles, targets in programs:
            raw = bytes.fromhex(code)
            pair(memory, previous, symbols, raw, clock=clock, expected_reads=reads,
                 expected_pc=0x400 + len(raw), expected_cycles=cycles, expected_targets=targets)
            cases += 2
        pair(memory, previous, symbols, bytes.fromhex('e4f4') * 8, clock=clock,
             expected_reads=lambda p: [0xf4 | ((p & 0x20) << 3)] * 7,
             expected_pc=0x40e, expected_cycles=21, expected_targets=[target(symbols, 0xf4)] * 7)
        cases += 2
    for pc in (0x43f, 0xfffd, 0xffff):
        pair(memory, previous, symbols, bytes.fromhex('e4f42f00'), pc=pc,
             expected_reads=lambda p: [0xf4 | ((p & 0x20) << 3)], expected_targets=[target(symbols, 0xf4)])
        cases += 2
    return cases


def check_invalidation(memory, previous, symbols):
    """Real source writes must replace a baked-in target; clocks must not go stale."""
    pc = 0x400
    cpus = [JitCPU(mem, symbols) for mem in (memory, previous)]
    for cpu in cpus:
        cpu.write(symbols['apu_ram'] + pc, 0xe4f22f00)
        cpu.write(symbols['jit_pointer'], BUFFER)
    pointer = None
    cases = 0
    for operand in (0xf2, 0xf3, 0xf8, 0x40, 0xf2):
        if pointer is not None:
            for cpu in cpus:
                cpu.pattern()
                cpu.regs[4], cpu.regs[5], cpu.regs[19] = pc + 1, operand, DEBT
                cpu.execute(symbols['apu_write8'])
        results = [run_guest(cpu, pc, 0, 21) for cpu in cpus]
        assert results[0] == results[1], ('source mutation differential', operand)
        assert cpus[0].read_targets == [target(symbols, operand)], 'source operand retained stale target'
        assert [e[1] for e in results[0]['events'] if e[0] == 'read'] == [operand], 'source operand read'
        current = cpus[0].read(symbols['jit_pointer'])
        assert current != pointer, 'source change kept stale block'
        assert current == cpus[1].read(symbols['jit_pointer'])
        pointer = current
        cases += 2
    for clock in (42, 21):
        for cpu in cpus:
            cpu.pattern()
            cpu.execute(symbols['apu_invalidate_jit'])
            assert cpu.read(symbols['jit_lookup'] + pc * 4) == 0
            assert cpu.read(symbols['jit_pointer']) == BUFFER
        results = [run_guest(cpu, pc, 0, clock) for cpu in cpus]
        assert results[0] == results[1], ('clock change differential', clock)
        assert DEBT - results[0]['state']['debt'] == 7 * clock, 'stale clock debit'
        assert cpus[0].read_targets == [target(symbols, 0xf2)]
        cases += 2
    return cases


def reject_faults(memory, previous, symbols):
    """Mutate linked instructions/data, accepting only the intended assertion."""
    failures = []

    def rejected(name, call, expected):
        try:
            call()
        except AssertionError as error:
            first = error.args[0]
            first = first[0] if isinstance(first, tuple) else first
            assert first == expected, (name, 'wrong failure', error)
            failures.append(name)
        else:
            raise AssertionError((name, 'escaped'))

    # Ignoring runtime P would turn ordinary page-one RAM into I/O.
    broken = memory.copy()
    put(broken, symbols['apu_read_direct_f4'] + 8, 0)
    rejected('page_one_forced_io', lambda: io.execute((broken, symbols),
             dict(address=0x1f4, clock=21), entry='apu_read_direct_f4'), 'value oracle')

    # Selection must identify the precise constant port, not merely its page.
    broken = memory.copy()
    put(broken, symbols['apu_direct_read_targets'] + 4 * 4, symbols['apu_read_direct_f5'])
    rejected('wrong_port_target', lambda: check_selector(broken, symbols), 'emitted target')

    # Even a value-correct I/O read must debit before entering its handler.
    broken = memory.copy()
    put(broken, symbols['apu_read_direct_f4'] + 20, 0)
    rejected('missing_runtime_bus_debit', lambda: io.execute((broken, symbols),
             dict(address=0xf4, clock=21), entry='apu_read_direct_f4'), 'cycle debit')

    # Omitting the compile-side guest bus count would enlarge scheduler blocks.
    broken = memory.copy()
    cpu = CPU(broken)
    increment, = [at for at in range(symbols['emit_jal_guest_bus'], symbols['emit_jal_encode'], 4)
                  if cpu.read(at) == 0x25290001]
    put(broken, increment, 0)
    rejected('missing_compile_bus_count', lambda: check_selector(broken, symbols), 'guest bus budget')

    # Source writes still use the existing tag protocol. Drop its increment:
    # the next dispatch must be detected as stale, rather than silently passing.
    broken = memory.copy()
    cpu = CPU(broken)
    increment, = [at for at in range(symbols['apu_write8'], symbols['io_write8'], 4)
                  if cpu.read(at) == 0x21290001]
    put(broken, increment, 0)
    rejected('stale_source_target', lambda: check_invalidation(broken, previous, symbols),
             'source mutation differential')
    return failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('elf', type=Path)
    parser.add_argument('--control-elf', type=Path,
                        help='optional separately built, identical-layout generic control')
    parser.add_argument('--json-output', type=Path)
    args = parser.parse_args()
    memory, symbols = io.image(args.elf)
    previous = generic_control(memory, symbols)
    control_hash = None
    if args.control_elf:
        control_hash = check_control_image(args.elf, args.control_elf)
    selector = check_selector(memory, symbols)
    helpers, costs = check_helpers((memory, symbols))
    generated = check_generated(memory, previous, symbols)
    invalidation = check_invalidation(memory, previous, symbols)
    faults = reject_faults(memory, previous, symbols)
    proof = {'passed': True, 'selector_cases': selector, 'helper_cases': helpers,
             'generated_executions': generated, 'page_instruction_savings': costs,
             'invalidation_executions': invalidation, 'rejected_faults': faults,
             'elf_sha256': hashlib.sha256(args.elf.read_bytes()).hexdigest(),
             'matched_control_elf_sha256': control_hash,
             'inherited_limit': 'MOVW direct FF high byte remains direct+1; no SPC wrap certification',
             'authority': 'linked guest/ABI/cycle equivalence, not native FPS'}
    if args.json_output:
        args.json_output.parent.mkdir(parents=True, exist_ok=True)
        args.json_output.write_text(json.dumps(proof, indent=2) + '\n')
    print('APU_DIRECT_KNOWN_IO PASS ' + json.dumps(proof, sort_keys=True))


if __name__ == '__main__':
    main()
