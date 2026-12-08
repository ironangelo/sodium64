# Empty OBJ priority passes — deferred experiment

Status (2026-12-08): **IMPLEMENTED / bounded proofs VALIDATED / DEFERRED**.
The candidate remains separate from `master`; no PR or merge is justified by
the measured representative benefit. This note records the completed experiment,
not a claim of full-game fidelity or native N64 performance.

## Identity and hypothesis

- Baseline: `887eb29549031f755e43b41c64f2cb1a481c7f46` (`master`, PR #58).
- Exact measured runtime: `19ae90ab68116b55f00cd75409929b28790d2d58`, branch
  `phase5/empty-obj-priorities`. Later documentation does not change this runtime.
- Candidate REMOTE ELF SHA256:
  `5d50ff8d1c2dee11c9c7c40a76fee7f5f5418e4d8d98b5f4d9a012a565bfea5b`.
- Candidate USB bench ROM SHA256:
  `a85e77c9c8355ecb9b4e3efd65944b7adb6d448ca32d12f45cd17204cce120e9`.

An enabled OBJ priority with an empty cached list still traverses the draw setup.
The candidate records exact emptiness during the existing OAM-list rebuild and
skips only a known-empty priority. Source-derived removable traffic per steady
cache-base pass is 1,536 bytes across three DMA calls; a changed-base pass avoids
1,024 bytes and the cache clear. These are byte counts, not measured cycle savings.

Admission evidence was a read-only master SMW endpoint at guest frame 4216:
priorities 0, 1 and 3 were empty; priority 2 had nine records. This establishes
endpoint occupancy only, not its frequency over a measured interval.

## Change and preserved controls

Four bytes at DMEM `0xB7C..0xB7F` encode `0 = unknown/nonempty`, `1 = known empty`.
Zero-initialized state takes the original draw path. Every existing list rebuild
refreshes all four flags, using the existing priority mapping and list cursor.
The draw guard follows the existing OBJ-enable check and precedes window/scissor,
cache-base and DMA mutations. Force-blank rebuild ordering, dirty-bit ownership,
unknown/nonempty behavior and later cache-base invalidation are preserved.

The required 20 bytes of instruction space come from removing one redundant
VRAM-loop destination load, replacing the expanded `sle`/branch with `blez`, and
moving the unwindowed OBJ block to remove an unconditional branch and `nop`.
Both RSP IMEM images remain 4,096 bytes; common regions and overlay entry points remain
identical (`draw_bg=0x3A8`, `draw_mode7_entry=0x788`, `draw_obj=0x790`, overlay
length `0x3E8`). Metadata survives the existing IMEM overlay swap. No extra
renderer cleanup or per-game mode is included.

## Completed bounded validation

Normal and REMOTE builds passed. Their loaded RSP text plus data are byte-identical
for each renderer, despite different ELF metadata. The committed
[`test_rsp_empty_obj_priorities.py`](../scripts/test_rsp_empty_obj_priorities.py)
executed the linked scalar paths against the archived baseline binaries. Per build:

- 72 builder cases and 204 draw/transition cases, including all priorities,
  zero/one/full-128 lists, stale-flag rebuilds, reset/unknown state, force blank,
  windows/no windows and cache-base transitions.
- Eight deliberately incorrect mutants rejected; two actual overlay-loader DMA
  swaps executed with all four flags retained.
- Original 129-call VRAM/dirty-table transfer sequence preserved for both variants.
- Existing branch-delay, decoder-cursor, window, color-window and CGRAM-consumer
  checks passed.

This proof uses explicit functional DMA/RDP/decoder hooks. It establishes bounded
scalar control and layout properties, not GPU pixel equivalence, hardware
synchronization, cycle cost or a correction to the pre-existing full-list limit.

## Representative A/B results

Each workload's A/B used fresh boots without saves or input, matching SNES payloads,
plans and terminal-only `SyncFull` capture protocol. Settings remained APU 21,
underclock 0, frameskip 0, audio 4 and precision 8. The pinned Ares source was
`17813a3ccda21ab9bd45f09bfc2f91196dbf50ff`, with R4300 JIT, RSP interpreter and
paraLLEl-RDP on lavapipe; emulator SHA256 was
`a9b25ad1bb5fa422afb2041a58e906494a0f089d7588dfa7bcf75579d5ce4834`.

| Workload / guest window | Baseline virtual VI | Candidate virtual VI | Endpoint result |
| --- | ---: | ---: | --- |
| DKC1, 120 → 1320 | 1,287 | 1,287 | Strict pixel, PCM-ring, DSP and control equivalence PASS |
| F-Zero, 1200 → 2400 | 1,651 | 1,651 | PCM-ring, DSP and controls equal; pixels remain unqualified |

Both windows show **0.0% virtual-VI reduction**. DKC1 is a bounded parent-equivalence
pass. The PCM ring is an endpoint sample, not continuous DAC validation; these VI
observations are not native N64 FPS or host-wall-clock performance measurements.

F-Zero is a **LAB LIMITATION**: a separate identical-master repetition already
differed by 5,860 pixels, with identical trace, VI window, audio/DSP and controls.
The candidate also differs visually; causality is unknown, and the pixel gate is
not relaxed. Terminal draining changed no pixels within those captures. Deferred
consumption of recycled Mode7 texture memory is a source-supported hypothesis,
not an established cause. Archived SMK also has an unstable identical-binary pixel
control, so it is not a qualified substitute.

## Decision and evidence

**DEFERRED: insufficient representative value.** The bounded optimization works
in its scalar proof and passes the DKC1 endpoint comparison, but neither measured
window improves virtual cadence. F-Zero additionally lacks a qualified pixel
oracle. This does not prove zero benefit for every game or real N64; it does mean
there is insufficient evidence to add the complexity to `master` now. Revisit only
with representative evidence of material empty-pass cost and a qualified fidelity
gate. No additional Mode7 laboratory implementation is part of this experiment.

Private receipts are preserved separately from the repository and commercial ROMs:
`restored-lab/candidate-obj-{build-identities,linked-normal,linked-remote,loaded-parity}.json`,
`restored-lab/batch5/{obj-dkc1-comparison,obj-fzero-comparison,fzero-baseline-repeat-comparison}.json`,
and `restored-lab/fzero-mode7-lablimitation.json`. Raw runs are
`batch5-{master,obj}-dkc1-1320`, `batch5-{master,obj}-fzero-2400` and
`batch5-master-fzero-2400-repeat` under `restored-lab/results/`.

Comparison receipt SHA256 values:

- DKC1: `a64e99df2189e87a1068ce4fdbe47396b51c993091e4a17aadc4af0f30f33c36`.
- F-Zero: `bf392813cfd33b45f174112a213bf24d17a0b98dd02181aeed028fbc9cfb7fd5`.
- F-Zero master repetition: `864bdd79025223a68116b3051258acec560fffafe0606023344c5b066ce89746`.
