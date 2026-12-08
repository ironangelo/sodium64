#!/usr/bin/env python3
"""Exact linked DSP timer arithmetic, caller ABI, HI/LO and mutation checks.

Uses the existing bounded architectural runner, not a timing/audio model.
The default executes every reachable timer/rate pair. --quick retains boundary
coverage for secondary build variants. --baseline also checks exact old layout.
"""
import argparse
import hashlib
import json
from pathlib import Path

from linked_cpu_regression import CPU, load_elf, sx32


PERIODS = (65535, 2048, 1536, 1280, 1024, 768, 640, 512, 384, 320,
           256, 192, 160, 128, 96, 80, 64, 48, 40, 32, 24, 20, 16, 12,
           10, 8, 6, 5, 4, 3, 2, 1)
OFFSETS = (32768, 0, 1040, 536, 0, 1040, 536, 0, 1040, 536, 0, 1040,
           536, 0, 1040, 536, 0, 1040, 536, 0, 1040, 536, 0, 1040,
           536, 0, 1040, 536, 0, 1040, 0, 0)
TIMER_MODULUS = 0x7800
LEGACY_CALC = (
    0x010a4020, 0x15200002, 0x0109001a, 0x0007000d,
    0x2401ffff, 0x15210004, 0x3c018000, 0x15010002,
    0x00000000, 0x0006000d, 0x00004012, 0x00005810,
    0x014b5022, 0x05410002, 0x00000000, 0x214a7800,
)


def put(memory, address, value, size=4):
    address &= 0x1fffffff
    value &= (1 << (size * 8)) - 1
    for i, byte in enumerate(value.to_bytes(size, 'big')):
        memory[address + i] = byte


def oracle(rate, timer):
    base = (timer - 1) % TIMER_MODULUS
    numerator = base + OFFSETS[rate]
    quotient, remainder = divmod(numerator, PERIODS[rate])
    step = base - remainder
    if step < 0:
        step += TIMER_MODULUS
    return quotient, remainder, step


def boundaries(rate):
    period, offset = PERIODS[rate], OFFSETS[rate]
    # Wrap, adjacent quotient transitions, and the upper legal timer edge.
    return sorted({0, 1, 2, 0x77fe, 0x77ff} |
                  {(period - offset + delta) % TIMER_MODULUS
                   for delta in (0, 1, 2)})


def reconstructed_baseline(memory, symbols):
    """Previous linked DIV sequence; checked byte-for-byte with --baseline."""
    previous = memory.copy()
    for i, word in enumerate(LEGACY_CALC):
        put(previous, symbols['calc_step'] + i * 4, word)
    address = symbols['noise_step']
    old_noise = (0x3c010000 | ((address + 0x8000) >> 16 & 65535),
                 0xa42a0000 | (address & 65535), 0x03e00008, 0, 0, 0)
    for i, word in enumerate(old_noise):
        put(previous, symbols['set_noise'] + i * 4, word)
    return previous


def check_layout(memory, symbols, previous, baseline_path):
    start = symbols['update_step']
    assert {name: symbols[name] - start for name in
            ('calc_step', 'set_step', 'set_noise', 'update_vols')} == {
                'calc_step': 40, 'set_step': 104,
                'set_noise': 136, 'update_vols': 160}, 'timer code slot moved'
    if baseline_path is None:
        return {'external_baseline': False, 'timer_slot_bytes': 160}
    reference, names = load_elf(baseline_path)
    terminators = {'_gp', '__rom_end', '__data_end', '__bss_start',
                   '__bss_end', 'end'}
    moved = {name: symbols.get(name, 0) - value for name, value in names.items()
             if symbols.get(name) != value}
    assert set(moved) <= terminators and set(moved.values()) <= {128}, moved
    assert set(symbols) - set(names) == {'dsp_step_reciprocals'}
    assert set(names) <= set(symbols), 'original symbol disappeared'
    table = symbols['dsp_step_reciprocals'] & 0x1fffffff
    assert memory.keys() - reference.keys() == set(range(table, table + 128))
    assert not reference.keys() - memory.keys(), 'allocated bytes disappeared'
    changed = {a for a in reference if memory[a] != reference[a]}
    slot = set(range(start & 0x1fffffff, (start & 0x1fffffff) + 160))
    assert changed and changed <= slot, 'old bytes outside timer slot changed'
    assert all(previous[a] == byte for a, byte in reference.items()), \
        'reconstructed previous sequence differs from supplied baseline'
    return {'external_baseline': True, 'timer_slot_bytes': 160,
            'changed_existing_bytes': len(changed), 'added_bytes': 128,
            'moved_end_symbols': moved,
            'baseline_sha256': hashlib.sha256(Path(baseline_path).read_bytes()).hexdigest()}


def check_hilo_restores(memory, symbols):
    """Supplement the runner's MULT/DIV guard for new MTHI/MTLO writers.

    The arithmetic sequence is linear; the restore sequence follows the branch
    and delay slot, both well beyond the last MFLO. Check actual linked words.
    """
    cpu = CPU(memory)
    start, end = symbols['update_step'], symbols['update_vols']
    restores = []
    for pc in range(start, end, 4):
        word = cpu.read(pc)
        if word >> 26 == 0 and word & 63 in (17, 19):
            fn = word & 63
            restores.append((pc, fn))
            forbidden = 16 if fn == 17 else 18
            for distance in (4, 8):
                earlier = cpu.read(pc - distance)
                assert not (earlier >> 26 == 0 and earlier & 63 == forbidden), \
                    ('HI/LO restore spacing', hex(pc), hex(pc - distance))
    assert restores == [(symbols['set_noise'], 17),
                        (symbols['set_noise'] + 16, 19)], restores


def check_tables(memory, symbols):
    cpu = CPU(memory)
    for rate, (period, offset) in enumerate(zip(PERIODS, OFFSETS)):
        assert cpu.read(symbols['timer_rates'] + 4 * rate) == period << 16 | offset
        reciprocal = cpu.read(symbols['dsp_step_reciprocals'] + 4 * rate)
        assert reciprocal == 0xffffffff // period, (rate, reciprocal)
        for numerator in range(65536):
            assert (numerator + 1) * reciprocal >> 32 == numerator // period, \
                (rate, numerator)
    return 32 * 65536


def noise_case(cpu, symbols, template, rate, timer):
    cpu.regs = template.copy()
    cpu.regs[4], cpu.regs[14] = rate * 4, 8
    initial = cpu.regs.copy()
    cpu.hi, cpu.lo = 0x13579bdf2468ace0, 0xfedcba9876543210
    put(cpu.memory, symbols['dsp_timer'], timer, 2)
    cpu.memory_writes.clear()
    cpu.cp_writes.clear()
    before = cpu.steps
    cpu.execute(symbols['update_step'], max_steps=96)
    quotient, remainder, step = oracle(rate, timer)
    initial[1] = sx32((symbols['noise_step'] + 0x8000) & 0xffff0000)
    initial[8:12] = [quotient, 128, sx32(step), remainder]
    assert cpu.regs == initial, ('noise register result', rate, timer,
                                [i for i in range(32) if cpu.regs[i] != initial[i]])
    assert (cpu.hi, cpu.lo) == (remainder, quotient), ('noise HI/LO', rate, timer)
    assert cpu.memory_writes == [(symbols['noise_step'] & 0x1fffffff, 2, step & 65535)], \
        ('noise ownership', rate, timer)
    assert not cpu.cp_writes
    return cpu.steps - before - 1


def check_noise(memory, symbols, quick):
    cpu = CPU(memory.copy())
    cpu.enforce_hilo_spacing = True
    cpu.pattern()
    template = cpu.regs.copy()
    cases = 0
    minimum, maximum = 1000, 0
    for rate in range(32):
        for timer in boundaries(rate) if quick else range(TIMER_MODULUS):
            steps = noise_case(cpu, symbols, template, rate, timer)
            minimum, maximum = min(minimum, steps), max(maximum, steps)
            cases += 1
    return {'linked_timer_rate_cases': cases, 'exhaustive': not quick,
            'minimum_issued_instructions': minimum, 'maximum_issued_instructions': maximum}


def prepare(cpu, symbols, rate, timer, voice, variant):
    cpu.pattern(variant)
    cpu.regs[4], cpu.regs[5], cpu.regs[14] = rate * 4, rate | 0xe0, voice
    cpu.regs[24], cpu.regs[28], cpu.regs[19] = voice * 16, timer, 100000
    cpu.enforce_hilo_spacing = True
    cpu.hi, cpu.lo = 0x13579bdf2468ace0, 0xfedcba9876543210
    put(cpu.memory, symbols['dsp_timer'], timer, 2)
    put(cpu.memory, symbols['noise_step'], 0xdead, 2)
    put(cpu.memory, symbols['dsp_addr'], 0x6c, 1)
    put(cpu.memory, symbols['dsp_regs'] + 0x6c, rate | 0xe0, 1)
    for v in range(8):
        offset = v * 16
        envelope = (0, 1, 15, 16, 2047)[(variant + v) % 5]
        left, right = ((-128, 127), (127, -128), (0, 0), (1, -1))[(variant + v) % 4]
        put(cpu.memory, symbols['envelopes'] + offset, envelope, 2)
        put(cpu.memory, symbols['cached_vols'] + offset, 0x12345678)
        put(cpu.memory, symbols['next_steps'] + offset, 0xbeef, 2)
        put(cpu.memory, symbols['dsp_regs'] + offset, left, 1)
        put(cpu.memory, symbols['dsp_regs'] + offset + 1, right, 1)
        adsr1 = 0x80 | (rate & 15) | ((rate & 7) << 4)
        put(cpu.memory, symbols['dsp_regs'] + offset + 5, adsr1, 1)
        for register in (6, 7):
            put(cpu.memory, symbols['dsp_regs'] + offset + register, rate | 0x80, 1)
    cpu.memory_writes.clear()
    cpu.cp_writes.clear()


def check_callers(memory, previous, symbols):
    actual, reference = CPU(memory.copy()), CPU(previous.copy())
    cases = 0
    for rate in range(32):
        for timer in boundaries(rate):
            for voice in range(8):
                variant = (rate + timer + voice) % 20
                for entry in ('update_step', 'attack_time', 'decay_time',
                              'sustain_time', 'gain_time'):
                    for cpu in (actual, reference):
                        prepare(cpu, symbols, rate, timer, voice, variant)
                        cpu.execute(symbols[entry], max_steps=128)
                    assert actual.regs == reference.regs, (entry, rate, timer, voice, 'GPR')
                    assert (actual.hi, actual.lo) == (reference.hi, reference.lo), \
                        (entry, rate, timer, voice, 'HI/LO')
                    assert actual.memory_writes == reference.memory_writes, \
                        (entry, rate, timer, voice, 'writes')
                    assert not actual.cp_writes and not reference.cp_writes
                    cases += 1
            for entry in ('time_noise', 'make_noise', 'write_dspdata', 'apu_write8'):
                for cpu in (actual, reference):
                    prepare(cpu, symbols, rate, timer, 8, rate)
                    put(cpu.memory, symbols['noise_sample'], 0x4000 ^ (timer >> 1), 2)
                    if entry == 'apu_write8':
                        cpu.regs[4] = 0xf3
                    cpu.execute(symbols[entry], max_steps=128)
                assert actual.regs == reference.regs, (entry, rate, timer, 'GPR')
                assert (actual.hi, actual.lo) == (reference.hi, reference.lo), \
                    (entry, rate, timer, 'HI/LO')
                assert actual.memory_writes == reference.memory_writes, \
                    (entry, rate, timer, 'writes')
                assert not actual.cp_writes and not reference.cp_writes
                cases += 1
    return cases


def negative_controls(memory, symbols):
    calc = symbols['calc_step']
    cases = (
        ('zero_reciprocal', symbols['dsp_step_reciprocals'] + 8, 0, 2, 497),
        ('missing_numerator_increment', calc + 16, 0x25010000, 2, 497),
        ('signed_multiply', calc + 20, 0x002b0018, 31, 19),
        ('multiply_read_hazard', calc + 28, 0x01690019, 2, 497),
        ('missing_hi_restore', symbols['set_noise'], 0, 2, 498),
        ('missing_lo_restore', symbols['set_noise'] + 16, 0, 2, 497),
        ('stereo_accumulator_clobber', calc + 32, 0x01606025, 2, 497),
    )
    rejected = []
    for name, pc, word, rate, timer in cases:
        mutant = memory.copy()
        put(mutant, pc, word)
        if name == 'stereo_accumulator_clobber':
            # Save q in t4 instead of $1, then recover q from t4. This keeps
            # arithmetic/HI-LO/stores correct, isolating the live-register fault.
            put(mutant, calc + 56, 0x01804025)  # move t0,t4
        cpu = CPU(mutant)
        cpu.pattern()
        cpu.enforce_hilo_spacing = True
        try:
            noise_case(cpu, symbols, cpu.regs.copy(), rate, timer)
        except AssertionError as error:
            if name == 'multiply_read_hazard':
                assert 'VR4300 HI/LO spacing' in str(error), error
            if name == 'stereo_accumulator_clobber':
                assert error.args[0][-1] == [12], error
                quotient, remainder, step = oracle(rate, timer)
                assert (cpu.hi, cpu.lo) == (remainder, quotient)
                assert cpu.memory_writes == [
                    (symbols['noise_step'] & 0x1fffffff, 2, step & 65535)]
            rejected.append(name)
        else:
            raise AssertionError(('accepted injected fault', name))
    mutant = memory.copy()
    put(mutant, calc + 44, 0x01200013)  # MTLO t1 immediately after MFLO t1.
    try:
        check_hilo_restores(mutant, symbols)
    except AssertionError as error:
        assert 'HI/LO restore spacing' in str(error), error
        rejected.append('restore_read_hazard')
    else:
        raise AssertionError('accepted injected MTLO read hazard')
    return rejected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('elf', type=Path)
    parser.add_argument('--baseline', type=Path)
    parser.add_argument('--quick', action='store_true')
    parser.add_argument('--json-output', type=Path)
    args = parser.parse_args()
    memory, symbols = load_elf(args.elf)
    previous = reconstructed_baseline(memory, symbols)
    layout = check_layout(memory, symbols, previous, args.baseline)
    check_hilo_restores(memory, symbols)
    scalar_cases = check_tables(memory, symbols)
    noise = check_noise(memory, symbols, args.quick)
    callers = check_callers(memory, previous, symbols)
    rejected = negative_controls(memory, symbols)
    proof = {'passed': True, 'elf_sha256': hashlib.sha256(args.elf.read_bytes()).hexdigest(),
             'scalar_u16_cases': scalar_cases, 'noise': noise,
             'differential_caller_cases': callers, 'negative_controls': rejected,
             'layout': layout,
             'authority': 'linked arithmetic/ABI/ownership; not native timing or audio fidelity'}
    if args.json_output:
        args.json_output.parent.mkdir(parents=True, exist_ok=True)
        args.json_output.write_text(json.dumps(proof, indent=2) + '\n')
    print('DSP_STEP_RECIPROCAL PASS ' + json.dumps(proof, sort_keys=True), flush=True)


if __name__ == '__main__':
    main()
