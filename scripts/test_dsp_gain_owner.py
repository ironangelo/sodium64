#!/usr/bin/env python3
"""Execute linked GAIN handlers with independent stereo-accumulator sentinels."""
import argparse
from linked_cpu_regression import CPU, load_elf


def check(memory, symbols):
    cpu = CPU(memory.copy())
    cases = 0
    for voice in range(8):
        for gain in range(256):
            offset = voice*16
            cpu.write(symbols['dsp_regs']+offset+7, gain, 1)
            cpu.write(symbols['envelopes']+offset, 1024, 2)
            cpu.write(symbols['next_steps']+offset, 0x1234, 2)
            cpu.pattern(voice+gain)
            cpu.regs[14] = voice
            # Distinct 64-bit values catch clobbers and accidental truncation.
            cpu.regs[12] = 0xabcdef0123456789
            cpu.regs[13] = 0x123456789abcdef0
            before = cpu.regs.copy()
            product, cp = (cpu.hi, cpu.lo), cpu.cp.copy()
            cpu.memory_writes.clear()
            target = symbols['update_vols'] if gain < 128 else symbols['update_step']
            cpu.execute(symbols['gain_time'], stop=target)
            assert cpu.regs[12:14] == before[12:14], ('stereo accumulator clobber', voice, gain)
            assert all(cpu.regs[i] == before[i] for i in range(32) if i not in (1, 4, 8, 9, 10))
            if gain < 128:
                assert cpu.read(symbols['envelopes']+offset, 2) == gain*16
                assert cpu.read(symbols['next_steps']+offset, 2) == 0xffff
                expected = {(symbols[name]+offset) & 0x1fffffff for name in ('envelopes', 'next_steps')}
                assert len(cpu.memory_writes) == 2
                assert {address for address, _, _ in cpu.memory_writes} == expected
                assert all(width == 2 for _, width, _ in cpu.memory_writes)
            else:
                assert cpu.regs[4] == (gain & 31)*4
                assert not cpu.memory_writes
            assert (cpu.hi, cpu.lo) == product and cpu.cp == cp and not cpu.cp_writes
            cases += 1
    return cases


def scheduler_check(memory, symbols):
    """Exercise the unchanged legacy mixer across actual due-envelope calls."""
    cpu = CPU(memory.copy())
    for due_voice in range(8):
        for gain in range(256):
            cpu.write(symbols['enabled'], 255, 1)
            cpu.write(symbols['audio_set'], 4, 1)
            cpu.write(symbols['dsp_timer'], 100, 2)
            cpu.write(symbols['noise_step'], 65535, 2)
            cpu.write(symbols['dsp_pointer'], 0x200, 2)
            cpu.write(symbols['dsp_regs']+0x3d, 0, 1)
            total = 0
            for voice in range(8):
                offset = voice*16
                cpu.write(symbols['envelopes']+offset, 1024, 2)
                cpu.write(symbols['mode_funcs']+offset, symbols['gain_mode'])
                cpu.write(symbols['next_steps']+offset, 99 if voice == due_voice else 65535, 2)
                cpu.write(symbols['dsp_regs']+offset+7, gain if voice == due_voice else 64, 1)
                cpu.write(symbols['dsp_regs']+offset, 64, 1)
                cpu.write(symbols['dsp_regs']+offset+1, 64, 1)
                cpu.write(symbols['dsp_regs']+offset+2, 0, 2)
                cpu.write(symbols['cached_vols']+offset, 4096, 2)
                cpu.write(symbols['cached_vols']+offset+2, 4096, 2)
                cpu.write(symbols['counters']+offset, 0, 2)
                for sample in range(4):
                    cpu.write(symbols['cur_samples']+voice*8+sample*2, 1000, 2)
                env = 1024
                if voice == due_voice:
                    if gain < 128:
                        env = gain*16
                    else:
                        env = (992, 1020, 1056, 1056)[(gain >> 5) & 3]
                # Independent expression for the legacy cached mixer. This is
                # not the full-precision dry-mix oracle or full DSP fidelity.
                total += 1000*(64*(env//16))//16384
            cpu.pattern()
            cpu.execute(symbols['dsp_sample'], stop=symbols['apu_execute'])
            word = cpu.read(symbols['dsp_buffer']+0x200)
            assert word == (total << 16 | total), ('scheduled stereo', due_voice, gain, word, total)
            assert not cpu.cp_writes
    return 2048


def voice_base_check(memory, symbols, single=False):
    """Independent PCM across base restoration, zero signals and BRR entry."""
    cpu = CPU(memory.copy())
    cpu.allow_rcp_writes = True
    cpu.enforce_hilo_spacing = True
    masks = (255,) if single else (0, 1, 2, 0x11, 0x55, 0xaa, 0x80, 255)
    gains = (159,) if single else (0, 64, 127, 128, 159, 160, 191, 192, 223, 224, 255)
    cases = 0
    for mask in masks:
        for gain in gains:
            for due in (False, True):
                for decode in (False, True):
                    cpu.write(symbols['enabled'], mask, 1)
                    cpu.write(symbols['audio_set'], 4, 1)
                    cpu.write(symbols['dsp_timer'], 100, 2)
                    cpu.write(symbols['noise_step'], 65535, 2)
                    cpu.write(symbols['dsp_pointer'], 0xffc, 2)
                    cpu.write(symbols['dsp_regs']+0x3d, 0, 1)
                    left, right = 0, 0
                    expected_envs = []
                    for voice in range(8):
                        offset = voice*16
                        vol_l, vol_r = -128+voice*29, 127-voice*23
                        nibble = (-8, -3, 0, 1, 2, 4, 6, 7)[voice]
                        sample = 0 if voice == 2 else 1000+voice*113
                        cpu.write(symbols['mode_funcs']+offset, symbols['gain_mode'])
                        cpu.write(symbols['envelopes']+offset, 1024, 2)
                        cpu.write(symbols['next_steps']+offset, 99 if due else 65535, 2)
                        cpu.write(symbols['dsp_regs']+offset+7, gain, 1)
                        cpu.write(symbols['dsp_regs']+offset, vol_l, 1)
                        cpu.write(symbols['dsp_regs']+offset+1, vol_r, 1)
                        cpu.write(symbols['cached_vols']+offset, vol_l*64, 2)
                        cpu.write(symbols['cached_vols']+offset+2, vol_r*64, 2)
                        cpu.write(symbols['counters']+offset, 0x3ff0 if decode else 0, 2)
                        cpu.write(symbols['dsp_pitches']+offset, 32 if decode else 0, 2)
                        address = 0x2000+voice*16
                        cpu.write(symbols['cur_addrs']+offset, address, 2)
                        cpu.write(symbols['apu_ram']+address, 0x80, 1)  # range8, filter0
                        for byte in range(1, 9):
                            cpu.write(symbols['apu_ram']+address+byte, (nibble & 15)*17, 1)
                        for index in range(4):
                            cpu.write(symbols['cur_samples']+voice*8+index*2, sample, 2)
                        env = 1024
                        if due and mask & (1 << voice):
                            env = gain*16 if gain < 128 else (992, 1020, 1056, 1056)[(gain >> 5) & 3]
                        expected_envs.append(env)
                        if mask & (1 << voice):
                            signal = nibble*128 if decode else sample
                            left += signal*(vol_l*(env//16))//16384
                            right += signal*(vol_r*(env//16))//16384
                    cpu.pattern()
                    before = cpu.regs.copy()
                    cpu.regs[7] = 100000
                    cpu.execute(symbols['dsp_sample'], stop=symbols['apu_execute'])
                    expected = ((left & 65535) << 16) | (right & 65535)
                    assert cpu.read(symbols['dsp_buffer']+0xffc) == expected, ('voice-base PCM', mask, gain, due, decode)
                    assert [cpu.read(symbols['envelopes']+voice*16, 2) for voice in range(8)] == expected_envs
                    assert cpu.regs[7] == 100000-672 and not cpu.cp_writes
                    for reg in (2, 5, 6, 18, 19, 20, 21, 22, 23, 26, 27, 30):
                        assert cpu.regs[reg] == before[reg], ('voice-base clobber', reg)
                    cases += 1
    return cases


def voice_base_faults(memory, symbols):
    cpu = CPU(memory.copy())
    lane = symbols['skip_sample']+4
    mutations = ((symbols['dsp_voice_base_a0']+8, 0),
                 (symbols['dsp_voice_restore_a0'], 0),
                 (lane, (cpu.read(lane) & ~65535) | 4))
    for pc, word in mutations:
        original = cpu.read(pc)
        cpu.write(pc, word)
        try:
            try:
                voice_base_check(cpu.memory, symbols, single=True)
            except AssertionError:
                pass
            else:
                raise AssertionError(('voice-base mutation escaped', hex(pc)))
        finally:
            cpu.write(pc, original)
    return len(mutations)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('elf')
    args = parser.parse_args()
    memory, symbols = load_elf(args.elf)
    cases = check(memory, symbols)
    scheduled = scheduler_check(memory, symbols)
    voice_base = voice_base_check(memory, symbols)
    base_faults = voice_base_faults(memory, symbols)
    # Put the old destination register back in the actual linked SLL. The
    # independent sentinel invariant must reject it even if arithmetic agrees.
    entry = symbols['gain_time'] & 0x1fffffff
    candidates = []
    for pc in range(entry, entry+16, 4):
        word = int.from_bytes(bytes(memory.get(pc+i, 0) for i in range(4)), 'big')
        if word >> 26 == 0 and word & 63 == 0 and (word >> 16 & 31) == 14 and (word >> 6 & 31) == 4:
            candidates.append((pc, word))
    assert len(candidates) == 1
    pc, word = candidates[0]
    mutant = memory.copy()
    for i, byte in enumerate(((word & ~(31 << 11)) | (12 << 11)).to_bytes(4, 'big')):
        mutant[pc+i] = byte
    try:
        check(mutant, symbols)
    except AssertionError:
        pass
    else:
        raise AssertionError('old accumulator clobber accepted')
    print(f'DSP_GAIN_OWNER PASS voices=8 GAIN_values=256 handler_cases={cases} scheduled_stereo={scheduled} voice_base_samples={voice_base} faults={1+base_faults}; full waveform remains outside this gate')


if __name__ == '__main__':
    main()
