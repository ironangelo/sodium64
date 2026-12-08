#!/usr/bin/env python3
"""Bounded linked-code proof for skipping known-empty OBJ priority lists.

Executes emitted scalar instructions and branch delay slots. DMA, RDP command
submission and tile decoding are explicit functional hooks, not timing models.
The one OBJ MTC2 palette write is checked and omitted from the scalar image;
unchanged vector arithmetic is outside this proof. No pixels/native FPS claim.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path

from linked_cpu_regression import CPU, load_elf, signed, sx32
from check_rsp_branch_delay_slots import hazards, read_text


DMEM = 0x04000000
TABLE, VRAM_TABLE, OAM = 0x40, 0x440, 0x840
BASES, EMPTY, BGHOFS = 0xB70, 0xB7C, 0xB80
OBSEL, WOBJSEL, WOBJLOG = 0xBB2, 0xBB4, 0xBB6
STAT_FLAGS, TS, TM, TSW, TMW = 0xBBE, 0xBB9, 0xBBA, 0xBBB, 0xBBC
FB_OFFSET, OAM_PTR = 0xBC8, 0xBE8
RDP_FILL, RDP_WINDOW = 0xC60, 0xC98
WIN_BOUNDS, WIN_COUNT = 0xE84, 0xE8A
OBJECT_CACHE, STATS = 0x176600, 0x177000 - 0x200
OBJ_SIZES = ((8, 8, 16, 16), (8, 8, 32, 32), (8, 8, 64, 64),
             (16, 16, 32, 32), (16, 16, 64, 64), (32, 32, 64, 64),
             (16, 32, 32, 64), (16, 32, 32, 32))


def put(memory, address, data):
    address &= 0x1FFFFFFF
    memory.update((address + i, byte) for i, byte in enumerate(data))


def blob(memory, address, size):
    address &= 0x1FFFFFFF
    return bytes(memory.get(address + i, 0) for i in range(size))


def number(memory, address, value, size=4):
    put(memory, address, (value & ((1 << (size * 8)) - 1)).to_bytes(size, "big"))


def image(path):
    memory, symbols = load_elf(path)
    base, text = read_text(Path(path))
    assert base == 0xA4001000 and len(text) == 4096, "IMEM layout changed"
    assert not hazards(Path(path)), "control transfer in branch delay slot"
    for name, expected in (("draw_bg", 0x3A8), ("draw_mode7_entry", 0x788), ("draw_obj", 0x790)):
        assert symbols[name] - base == expected, ("fixed overlay entry", name)
    put(memory, 0, blob(memory, DMEM, 4096))
    assert blob(memory, EMPTY, 4) == bytes(4), "reset must leave occupancy unknown"
    omitted = []
    for pc in range(symbols["draw_obj"], symbols["next_frame"], 4):
        word = int.from_bytes(blob(memory, pc, 4), "big")
        if word >> 26 == 18:
            assert word == 0x488B2800, ("unexpected scalar/COP2 operation", hex(pc), hex(word))
            omitted.append(pc)
            number(memory, pc, 0)
    assert len(omitted) == 1, "expected one unchanged OBJ palette MTC2"
    return {"path": str(path), "memory": memory, "symbols": symbols, "text": text,
            "sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest()}


def machine(img, memory=None):
    cpu = CPU((memory if memory is not None else img["memory"]).copy())
    cpu.pattern()
    cpu.regs = [sx32(value) for value in cpu.regs]
    cpu.regs[29] = 0
    cpu.regs[26], cpu.regs[27] = 0, 224
    cpu.trace = []
    cpu.scissor = blob(cpu.memory, RDP_FILL + 8, 8)
    symbols = img["symbols"]

    def dma(cpu, write=False):
        local, remote = cpu.regs[4] & 0x1FFF, cpu.regs[5] & 0x1FFFFFFF
        local_address = DMEM + local if local & 0x1000 else local
        length = (cpu.regs[6] & 0xFFF) + 1
        assert length % 8 == 0, "test expects aligned whole DMA transfers"
        data = blob(cpu.memory, local_address if write else remote, length)
        put(cpu.memory, remote if write else local_address, data)
        cpu.trace.append(("write" if write else "read", local, remote, length, data.hex()))
        cpu.regs[8] = 0  # dma_wait's final observed busy bit

    def rdp(cpu):
        start, end = cpu.regs[4] & 0xFFF, cpu.regs[5] & 0xFFF
        assert end >= start and (end - start) % 8 == 0
        data = blob(cpu.memory, start, end - start)
        cpu.trace.append(("rdp", start, end, data.hex()))
        for at in range(0, len(data), 8):
            if data[at] == 0x2D:
                cpu.scissor = data[at:at + 8]
        cpu.regs[8] = 0  # rdp_send's final command-busy test

    def clear(cpu):
        put(cpu.memory, TABLE, bytes(1024))
        cpu.regs[8] = VRAM_TABLE
        # clear_cache returns through shared_mirror's first instruction.
        cpu.regs[10] = (cpu.regs[14] & 0xFFFFFFFF) >> 11
        cpu.trace.append(("clear",))

    def decode(cpu):
        # Functional ownership hook only: both binaries must call it with the
        # same input and subsequently publish the same deterministic payload.
        source = blob(cpu.memory, 0xAE0, 32)
        put(cpu.memory, 0, source * 2)
        cpu.regs[9], cpu.regs[15] = 0xADE, 0
        cpu.trace.append(("decode", source.hex()))

    cpu.hooks[symbols["dma_read"]] = lambda cpu: dma(cpu)
    cpu.hooks[symbols["dma_write"]] = lambda cpu: dma(cpu, True)
    cpu.hooks[symbols["rdp_send"]] = rdp
    cpu.hooks[symbols["clear_cache"]] = clear
    cpu.hooks[symbols["shared_decode"]] = decode
    return cpu


def oam_bytes(objects):
    """Fixture schema: x signed9, y byte, priority, large, tile, flips."""
    assert len(objects) == 128
    data = bytearray(0x220)
    for index, obj in enumerate(objects):
        x, y, priority, large, tile, flips = obj
        word = ((y & 255) << 24) | ((x & 255) << 16) | (priority << 12) | (flips & 0xC000) | tile
        data[index * 4:index * 4 + 4] = word.to_bytes(4, "big")
        high = ((x >> 8) & 1) | (large << 1)
        data[512 + index // 4] |= high << ((index % 4) * 2)
    return bytes(data)


def expected_lists(objects, size_mode, border_offset, rotation):
    lists = [[] for _ in range(4)]
    for ordinal in range(128):
        index = (rotation - 1 - ordinal) % 128
        x, y, priority, large, _, _ = objects[index]
        width, height = OBJ_SIZES[size_mode][large * 2:large * 2 + 2]
        y = y if y <= 255 - border_offset * 2 else y - 256
        # Preserve the existing list's X-edge convention (right == 0 retained).
        if y + height <= 0 or x + width < 0:
            continue
        size_index = size_mode * 4 + large * 2
        first, second = ((y << 7) | index) & 65535, ((x << 7) | size_index) & 65535
        lists[priority].append(first.to_bytes(2, "big") + second.to_bytes(2, "big"))
    return lists


def run_build(img, objects, size_mode=0, border=8, rotation=0, memory=None, force_blank=None):
    cpu = machine(img, memory)
    put(cpu.memory, OAM, oam_bytes(objects))
    number(cpu.memory, OBSEL, size_mode << 5, 1)
    number(cpu.memory, FB_OFFSET, border)
    cpu.regs[8], cpu.regs[3] = border, rotation * 4
    if force_blank is None:
        cpu.execute(img["symbols"]["init_cache"], stop=img["symbols"]["oam_skip"], max_steps=40000)
    else:
        number(cpu.memory, STAT_FLAGS, 0x40 | (0x80 if force_blank else 0), 1)
        number(cpu.memory, 0xB92, 0x8000 | (rotation * 2), 2)
        number(cpu.memory, OAM_PTR, 0xA0100000)
        put(cpu.memory, 0x100000, oam_bytes(objects))
        for address in (TS, TM, TSW, TMW):
            number(cpu.memory, address, 0, 1)
        # Use the loaded renderer with all layers disabled; exercising a full
        # fault-driven renderer swap is a separate test below.
        number(cpu.memory, 0xBBD, 7 if "mode7" in img["path"] else 0, 1)
        cpu.execute(img["symbols"]["hcomp_cgram_return"],
                    stop=img["symbols"]["next_section"], max_steps=45000)
    return cpu


def check_built(cpu, objects, size_mode, border, rotation, candidate=True):
    expected = expected_lists(objects, size_mode, border, rotation)
    for priority, records in enumerate(expected):
        prefix = b"".join(records) + b"\xff" * 4
        size = min(len(prefix), 512)
        assert blob(cpu.memory, OBJECT_CACHE + priority * 512, size) == prefix[:size], (
            "priority list differs", priority, len(records))
        if candidate:
            assert blob(cpu.memory, EMPTY + priority, 1) == bytes([not records]), (
                "stale/wrong-priority occupancy", priority, len(records))
    return expected


def fixtures():
    hidden = [(-256, 240, 0, 0, 1, 0)] * 128
    yield hidden, 0, 8, 0
    for priority in range(4):
        for count in (1, 64, 127, 128):
            rows = hidden.copy()
            rows[:count] = [(16 + i % 16, 20, priority, i % 2, i % 256, 0) for i in range(count)]
            yield rows, 0, 8, (count * 3) % 128
    rng = random.Random(0x534F424A)
    for size_mode in range(8):
        for border in (8, 16):
            rows = [(rng.choice((-256, -65, -64, -33, -32, -17, -16, -9, -8, -1, 0, 255)),
                     rng.choice((0, 1, 127, 223, 224, 239, 240, 247, 248, 255)),
                     rng.randrange(4), rng.randrange(2), rng.randrange(256), rng.randrange(4) << 14)
                    for _ in range(128)]
            yield rows, size_mode, border, rng.choice((0, 1, 63, 127))


WINDOWS = {
    "off": (0, 0, 0, (0, 255, 0, 255)),
    "none": (0x10, 0x2, 0, (0, 255, 0, 255)),
    "one": (0x10, 0x3, 0, (2, 250, 0, 255)),
    "three": (0x10, 0xA, 2, (1, 2, 5, 6)),
}


def run_draw(img, priority, flag, enabled=True, window="off", populated=True, base=0, memory=None):
    cpu = machine(img, memory)
    objects = [(-256, 240, 0, 0, 1, 0)] * 128
    objects[127] = (16, 20, priority, 0, 1, 0)
    put(cpu.memory, OAM, oam_bytes(objects))
    if flag is not None:
        number(cpu.memory, EMPTY + priority, flag, 1)
    number(cpu.memory, OBSEL, base, 1)
    if memory is None:
        number(cpu.memory, BASES + 8, (base & 3) << 14 | (base & 0x18), 2)
    number(cpu.memory, FB_OFFSET, 8)
    mask, selector, logic, bounds = WINDOWS[window]
    number(cpu.memory, TMW, mask, 1)
    number(cpu.memory, TSW, 0, 1)
    number(cpu.memory, WOBJSEL, selector, 1)
    number(cpu.memory, WOBJLOG, logic, 1)
    put(cpu.memory, 0xBAE, bytes(bounds))
    if memory is None:
        put(cpu.memory, STATS, bytes([1]) * 512)
        put(cpu.memory, VRAM_TABLE, bytes(1024))
    record = expected_lists(objects, 0, 8, 0)[priority][0] if populated else b""
    put(cpu.memory, OBJECT_CACHE + priority * 512, record + b"\xff" * 4)
    cpu.regs[8] = sx32(-128 + priority)
    cpu.regs[23] = 0x10 if enabled else 0
    cpu.regs[19] = 0x79
    cpu.regs[24] = 0  # The unwindowed entry must explicitly replace this by -1.
    cpu.regs[26], cpu.regs[27] = 8, 32
    before = (blob(cpu.memory, BASES, 10), blob(cpu.memory, STATS, 512),
              blob(cpu.memory, WIN_BOUNDS, 7), cpu.scissor)
    cpu.execute(img["symbols"]["draw_obj"], stop=img["symbols"]["next_layer"], max_steps=10000)
    assert (cpu.regs[19], cpu.regs[23], cpu.regs[26], cpu.regs[27], cpu.regs[29]) == (
        0x79, 0x10 if enabled else 0, 8, 32, 0), "live dispatcher state changed"
    return cpu, before


def prove(img, baseline=None):
    cases, draw_cases, memory = 0, 0, None
    for objects, mode, border, rotation in fixtures():
        cpu = run_build(img, objects, mode, border, rotation, memory)
        check_built(cpu, objects, mode, border, rotation)
        memory = cpu.memory  # catches stale flags on consecutive reconstructions
        if baseline:
            old = run_build(baseline, objects, mode, border, rotation)
            check_built(old, objects, mode, border, rotation, False)
            # Tail bytes after the sentinel are irrelevant residual state.
            assert [row[:4] for row in cpu.trace if row[0] == "write"] == [
                row[:4] for row in old.trace if row[0] == "write"]
        cases += 1
    # A final empty rebuild explicitly clears every previously occupied flag.
    objects, mode, border, rotation = next(fixtures())
    cpu = run_build(img, objects, mode, border, rotation, memory)
    check_built(cpu, objects, mode, border, rotation)
    cases += 1
    for force_blank in (False, True):
        objects, mode, border, rotation = list(fixtures())[5]
        cpu = run_build(img, objects, mode, border, rotation, force_blank=force_blank)
        check_built(cpu, objects, mode, border, rotation)
        cases += 1

    for priority in range(4):
        for window in WINDOWS:
            for enabled in (False, True):
                # Known-empty: no object cache/base/window publication or DMA.
                cpu, before = run_draw(img, priority, 1, enabled, window, False)
                assert not cpu.trace and not cpu.memory_writes, "known-empty/disabled pass did work"
                assert before == (blob(cpu.memory, BASES, 10), blob(cpu.memory, STATS, 512),
                                  blob(cpu.memory, WIN_BOUNDS, 7), cpu.scissor)
                draw_cases += 1
                # Zero is conservative: exercise even an actually empty list.
                for populated in (False, True):
                    cpu, _ = run_draw(img, priority, 0, enabled, window, populated)
                    if baseline:
                        old, _ = run_draw(baseline, priority, 0, enabled, window, populated)
                        assert cpu.trace == old.trace, ("nonempty/unknown path differs", priority, window)
                        assert cpu.scissor == old.scissor
                    if enabled:
                        assert [entry[0] for entry in cpu.trace].count("read") >= 2
                        assert any(entry[:4] == ("write", TABLE, STATS, 512) for entry in cpu.trace)
                    else:
                        assert not cpu.trace, "disabled OBJ pass did work"
                    draw_cases += 1

    # Deferred invalidation: empty base A->B, then nonempty B clears; empty
    # A->B->A leaves the valid A status intact. A nonempty flag always falls back.
    for final_base in (0, 1, 0x1B):
        memory = img["memory"].copy()
        number(memory, BASES + 8, 0, 2)
        put(memory, STATS, bytes([1]) * 512)
        empty, _ = run_draw(img, 2, 1, base=1, populated=False, memory=memory)
        assert blob(empty.memory, BASES + 8, 2) == b"\0\0"
        nonempty, _ = run_draw(img, 2, 0, base=final_base, memory=empty.memory)
        assert (any(entry[0] == "clear" for entry in nonempty.trace)) == (final_base != 0)
        assert int.from_bytes(blob(nonempty.memory, BASES + 8, 2), "big") == (
            (final_base & 3) << 14 | (final_base & 0x18))
        draw_cases += 2
    return {"elf": img["path"], "sha256": img["sha256"],
            "builder_cases": cases, "draw_and_transition_cases": draw_cases,
            "baseline_compared": bool(baseline)}


def prove_vram_argument(img, baseline=None):
    def run(current):
        cpu = machine(current)
        source = bytes(range(256)) * 256
        dirty = bytes(reversed(range(256))) * 4
        number(cpu.memory, 0xBD8, 0xA0120000)
        number(cpu.memory, 0xBDC, 0xA0130000)
        number(cpu.memory, 0xBF0, 0xA0140000)
        put(cpu.memory, 0x130000, source)
        put(cpu.memory, 0x140000, dirty)
        cpu.execute(current["symbols"]["draw_frame"],
                    stop=current["symbols"]["table_loop"], max_steps=2000)
        assert blob(cpu.memory, 0x120000, 65536) == source
        assert blob(cpu.memory, TABLE, 1024) == dirty
        assert cpu.regs[4] == TABLE, "VRAM loop did not preserve dirty-table destination"
        assert len(cpu.trace) == 129, "VRAM/dirty DMA sequence changed"
        return cpu

    candidate = run(img)
    if baseline:
        old = run(baseline)
        assert candidate.trace == old.trace, "VRAM/dirty DMA trace differs from baseline"
    return {"vram_bytes_copied": 65536, "dirty_bytes_loaded": 1024, "dma_calls": 129}


def prove_overlay(images):
    objects, mode, border, rotation = next(fixtures())
    built = run_build(images[0], objects, mode, border, rotation)
    assert blob(built.memory, EMPTY, 4) == b"\x01" * 4
    cpu = machine(images[0], built.memory)
    put(cpu.memory, 0x110000, images[0]["text"])
    put(cpu.memory, 0x112000, images[1]["text"])
    number(cpu.memory, 0xE90, 0xA01103A8)
    number(cpu.memory, 0xE94, 0xA01123A8)
    cpu.regs[9], cpu.regs[23] = 0, 0  # Mode7/BG disabled after each swap.
    cpu.execute(images[0]["symbols"]["draw_mode7_entry"],
                stop=images[0]["symbols"]["next_layer"], max_steps=100)
    assert blob(cpu.memory, 0xA40013A8, 0x3E8) == images[1]["text"][0x3A8:0x790]
    assert blob(cpu.memory, EMPTY, 4) == b"\x01" * 4
    cpu.regs[8] = 0x08  # Regular BG0/16-color dispatch entry.
    cpu.execute(images[1]["symbols"]["draw_bg"],
                stop=images[1]["symbols"]["next_layer"], max_steps=100)
    assert blob(cpu.memory, 0xA40013A8, 0x3E8) == images[0]["text"][0x3A8:0x790]
    assert blob(cpu.memory, EMPTY, 4) == b"\x01" * 4
    assert [row[:4] for row in cpu.trace] == [
        ("read", 0x13A8, 0x1123A8, 0x3E8), ("read", 0x13A8, 0x1103A8, 0x3E8)]
    for priority in range(4):
        # None leaves the rebuilt/swapped metadata untouched, unlike fixtures
        # that explicitly arrange a flag for independent draw-entry tests.
        drawn, _ = run_draw(images[0], priority, None, window="three", populated=False,
                            memory=cpu.memory)
        assert not drawn.trace and not drawn.memory_writes, "overlay lost empty metadata"
    return {"executed_overlay_dma_swaps": 2, "retained_empty_priorities": 4}


def mutate_word(img, address, word):
    changed = dict(img)
    changed["memory"] = img["memory"].copy()
    number(changed["memory"], address, word)
    return changed


def mutants(img):
    memory, symbols = img["memory"], img["symbols"]
    start, end = symbols["finish_cache"], symbols["oam_skip"]
    at = next(pc for pc in range(start, end, 4)
              if int.from_bytes(blob(memory, pc, 4), "big") == 0x2DC90244)
    store = at + 4
    guard = symbols["draw_obj"] + 16
    tests = [
        ("stale_flag_no_publication", mutate_word(img, store, 0)),
        ("nonboolean_cursor_predicate", mutate_word(img, at, 0x35C90000)),
        ("wrong_priority_publication", mutate_word(img, at - 4, 0x000F4142)),
        ("wrong_priority_guard", mutate_word(img, guard - 4, 0x90090B7C)),
        ("missing_enable_guard", mutate_word(img, symbols["draw_obj"] + 4, 0)),
        ("missing_empty_guard", mutate_word(img, guard, 0)),
        ("control_in_empty_guard_delay_slot", mutate_word(
            img, guard + 4, int.from_bytes(blob(memory, guard, 4), "big"))),
        ("missing_unwindowed_sentinel", mutate_word(img, symbols["obj_no_windows"] + 4, 0)),
    ]
    rejected = []
    for name, changed in tests:
        try:
            prove(changed)
        except AssertionError:
            rejected.append(name)
        else:
            raise AssertionError(("negative mutant escaped", name))
    return rejected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rsp-elf", nargs=2, type=Path, required=True)
    parser.add_argument("--baseline", nargs=2, type=Path)
    parser.add_argument("--json-output", type=Path)
    args = parser.parse_args()
    images = [image(path) for path in args.rsp_elf]
    baselines = [image(path) for path in args.baseline] if args.baseline else [None, None]
    assert images[0]["text"][:0x3A8] == images[1]["text"][:0x3A8], "overlay common prefix differs"
    assert images[0]["text"][0x790:] == images[1]["text"][0x790:], "overlay common suffix differs"
    rows = [prove(img, baseline) for img, baseline in zip(images, baselines)]
    vram = [prove_vram_argument(img, baseline) for img, baseline in zip(images, baselines)]
    overlay = prove_overlay(images)
    result = {"status": "PASS", "variants": rows, "imem_bytes": 4096,
              "fixed_entries": {"draw_bg": "0x3a8", "draw_mode7_entry": "0x788", "draw_obj": "0x790"},
              "common_regions_identical": True, "overlay": overlay,
              "vram_destination_checks": vram,
              "mutants_rejected": mutants(images[0]),
              "authority": "linked scalar paths and functional DMA/RDP/decoder hooks only; no pixel/timing/FPS claim"}
    if args.json_output:
        args.json_output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
