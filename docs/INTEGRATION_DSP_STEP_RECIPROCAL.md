# Exact DSP step reciprocal candidate

Status: **REJECTED for integration in batch5**: bounded correctness passed,
but representative value did not. This is one arithmetic replacement in the
existing DSP envelope/noise scheduler, preserved as a measured experiment.
This document does not claim native N64 FPS or full-speed audio.

Baseline: `887eb29549031f755e43b41c64f2cb1a481c7f46`.

## Problem and scope

`update_step` divides a bounded nonnegative numerator by one of 32 fixed periods
to find the remainder used by envelope and noise deadlines. The linked GNU
`div t0,t1` also emits divide guards and writes the quotient into `t0`.

The candidate replaces this division with two unsigned multiplies and a 128-byte
constant table. It retains the same timer, envelope, noise and cached
volume behavior. It does not change rate selection, the DSP sample clock,
APU clock, frame cadence, or the legacy audio backend.

## Exact integer identity

For a period `1 <= d <= 65535`, define:

```
M = floor((2^32 - 1) / d)
q = high32((N + 1) * M)
r = N - q*d
```

This gives the exact quotient and remainder for every `0 <= N <= 65535`.
To see why, write `2^32 = M*d + s`, where `1 <= s <= d`, and
`N = k*d + r`, where `0 <= r < d`. Then:

```
M*(N+1)/2^32 = k + (r+1-epsilon)/d
epsilon = (N+1)*s/2^32
```

Since `0 < epsilon <= 65536*65535/2^32 < 1`, the fractional term is strictly
between zero and one. Its floor is exactly `k`.

The actual domain is smaller: `dsp_timer` cycles through 0..30719;
`base=(timer-1) mod30720`; and `N=base+offset` is at most 63487.
Period one uses `M=0xFFFFFFFF`. Disabled rate zero uses period 65535 and retains
the baseline stored deadline `0xF800`. There is no approximation or correction
branch.

## ABI and instruction schedule

The first multiply gives `q`. Two independent instructions separate its `MFHI`
from the second `MULTU`, meeting the VR4300 HI/LO interruption constraint.
The second multiply gives `q*d`. The code derives both `r` and `base-r`, then
keeps the old wrap and voice/noise dispatch.

All 64-bit GPR results match the baseline, including `t0=q`, `t3=r`, the live
stereo accumulators `t4/t5`, and the cached SPC registers. Noise returns restore
`HI=r` and`LO=q`; voice returns retain the unchanged volume multiplies' HI/LO.
The new `MTHI`/`MTLO` are separated from the last `MFLO` by sufficient
instructions. CP0 and memory ownership are unchanged.

The NEC [VR4300 manual](https://datasheets.chipdb.org/NEC/Vr-Series/Vr43xx/U10504EJ7V0UMJ1.pdf)
lists DIV as 37 PCycles and MULTU as 5 each in Table 3-12 (printed page 76), and
the MFHI/MFLO spacing rule on printed pages 472–473. The candidate adds four
issued instructions for voices and five for noise, so the arithmetic stall
reduction must pay for those instructions and the extra table load. This is a
native instruction rationale, not a workload or cache measurement.

The exact pinned Ares source was checked before interpreting virtual VI.
Its [MULTU and DIV emitters](https://github.com/ares-emulator/ares/blob/17813a3ccda21ab9bd45f09bfc2f91196dbf50ff/ares/n64/cpu/recompiler-ipu.cpp#L1341-L1371)
charge four and 36 additional PCycles respectively; the ordinary instruction
charge supplies the remaining cycle. Deferred cycles reach the CPU clock and
the VI/AI/RSP/RDP scheduler. A model that charges both operations equally is
therefore a **rejected explanation** for the small observed gain. The extra
cached table load also has a modeled cost. Source-level cycle savings do not
establish representative call frequency or native cache behavior.

## Binary scope

Both normal and REMOTE builds preserve the existing 160-byte `update_step` slot.
`calc_step`, `set_step`, `set_noise`, `update_vols`, and all other preexisting
code and object addresses stay fixed. The new table follows the existing
initialized data. Comparing the exact baseline ELFs finds:

| Property | Normal | REMOTE |
|---|---:|---:|
| Existing allocated bytes changed |58|58|
| Changed bytes outside timer slot |0|0|
| New table bytes |128|128|
| Existing code/object addresses moved |0|0|

End markers and `_gp` increase by 128 bytes. REMOTE's BSS object addresses remain
fixed. No RSP payload, diagnostic state or production counter is added.

## Linked proof and controls

`scripts/test_dsp_step_reciprocal.py` uses the existing architectural CPU runner.
It checks the linked table against the original 32 periods and offsets, and the
integer identity over all 2,097,152 numerator/rate pairs in the full 16-bit
domain. Its default additionally executes every 983,040 reachable timer/rate
pair through the real noise return, checking all GPRs, HI/LO, exact write
ownership and CP0 silence. `--quick` keeps 253 boundary cases for other build
variants.

Another 11,132 comparisons execute both old and candidate linked instructions
through all eight voices, attack/decay/sustain/GAIN scheduling, noise generation,
DSP register writes and APU-port writes. They cover timer wrap, quotient
boundaries, envelope extremes and signed channel volumes. The old DIV code is
reconstructed for CI; `--baseline` verifies that reconstruction byte-for-byte
against an external baseline ELF and checks all allocated bytes and symbols.

Eight linked mutations must be rejected: a zero reciprocal, omission of `N+1`,
signed multiply, missing HI or LO restoration, stereo-accumulator clobber, and
both multiply and explicit-restore HI/LO hazards. A narrow static linked check
covers MTHI/MTLO, which the shared runner's existing multiply/divide guard does
not cover.

Example local gates:

```bash
python3 scripts/test_dsp_step_reciprocal.py build/sodium64.elf \
  --baseline ../sodium64/build/sodium64.elf --json-output normal-proof.json
python3 scripts/test_dsp_step_reciprocal.py build_usb_bench/sodium64-usb-bench.elf \
  --baseline ../sodium64/build_usb_bench/sodium64-usb-bench.elf \
  --quick --json-output remote-proof.json
```

These checks establish bounded arithmetic and caller equivalence. They do not
model cache/bus effects, interrupt timing or the full audio waveform. Admission
still requires matched representative retired-frame windows with identical
PCM/DSP, pixels, payload, settings and guest work, followed by the existing
hardware authority for native performance.

## Batch5 measured disposition — 2026-12-08

Measurements used runtime commit `3927c2885110b104ad8d1e0378d25bcc6fb63a73`
against the baseline above, with fresh inputs/state, full-rate settings
APU21 / frameskip0 / underclock0 / audio4 / precision8, and identical
terminal-only retired-frame plans and harnesses.

| Workload | Guest window | Baseline virtual VI | Candidate virtual VI | Reduction | Endpoint authority |
|---|---:|---:|---:|---:|---|
| DKC1 |120→1320|1287|1287|0%|Strict pixels/PCM/DSP/control equivalence PASS|
| F-Zero |1200→2400|1651|1648|0.181708%|Pixels unqualified; PCM/DSP/control match|

F-Zero's unchanged baseline was repeated with identical source, executable,
plan and harness. Its entire VI trace and audio/control observations repeat,
but 5,860 of 67,200 endpoint pixels differ between baseline runs. This is an
existing **LAB LIMITATION / unresolved image reproducibility issue**, not
evidence that the arithmetic candidate caused a functional visual regression.
The candidate comparison's 6,234 differing pixels cannot be promoted to a
qualified visual pass either. No tolerance or pixel mask was substituted.

The DKC result and F-Zero's 0.18% timing observation are below the approximately
2% representative value screen. The candidate is not proposed for merging;
its exact arithmetic, ABI proof, timing-source finding and negative result are
retained so the same experiment need not be repeated without new evidence.
