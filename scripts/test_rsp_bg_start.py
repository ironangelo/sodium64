#!/usr/bin/env python3
"""Verify regular BG row start and Mode 0 palette/cache scalar contracts."""
import argparse
from pathlib import Path

from linked_cpu_regression import CPU, load_elf, sx32


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("elf", type=Path)
    args = parser.parse_args()
    memory, symbols = load_elf(args.elf)
    # Fixed overlay ABI, including expanded instructions and alignment.
    assert symbols["draw_mode7_entry"] - symbols["draw_bg"] == 248 * 4
    assert symbols["draw_obj"] - symbols["draw_bg"] == 1000
    cpu = CPU(memory)
    entry = symbols["bg_start_row"]
    stop = symbols["draw_row"]
    cases = 0
    for top in range(239):
        # k0 is the effective scissor after including any deferred lines.
        for scroll in (*range(8), *range(0x3F8, 0x400), 0xFFFF):
            cpu.pattern(cases)
            cpu.regs[26] = top
            cpu.regs[21] = scroll + 1
            before = cpu.regs[:]
            cpu.execute(entry, stop=stop, max_steps=6)
            start = cpu.regs[17] & 0xFFFFFFFF
            if start >= 1 << 31:
                start -= 1 << 32

            # The first line maps to a source tile. Its top in screen
            # coordinates is the only permissible starting point.
            tile = (top + scroll + 1) // 8
            expected = 8 * tile - (scroll + 1)
            assert start == expected, (top, scroll, start, expected)
            assert start <= top < start + 8
            assert cpu.regs[3] == 0xFFFF
            for reg in range(32):
                if reg not in (3, 8, 9, 17):
                    assert cpu.regs[reg] == before[reg], reg
            cases += 1
    assert not cpu.memory_writes
    print(f"Regular BG first visible row passed {cases} linked cases")
    check_mode0_palette(memory, symbols)
    check_texture_reuse(memory, symbols)



# Regular BG palette-bank/cache regression. Only the linked scalar flow is
# executed here; the shared vector decoder's transparency/index arithmetic
# is modeled explicitly, not presented as an RSP timing or raster test.
def rsp_blob(memory, address, count):
    return bytes(memory[(address + i) & 0x1FFFFFFF] for i in range(count))


def rsp_word(memory, address):
    return int.from_bytes(rsp_blob(memory, address, 4), "big")


def palette_cpu(memory):
    # Scalar instructions in an RSP bank address DMEM through the low 12
    # bits; mirror its linked DMEM image for the architectural CPU model.
    low = dict(memory)
    low.update(enumerate(rsp_blob(memory, 0xA4000000, 4096)))
    cpu = CPU(low)
    cpu.pattern()
    cpu.regs = [sx32(value) for value in cpu.regs]
    return cpu


def check_texture_reuse(memory, sym):
    """A recolor must not overwrite the last submitted texture address."""
    cpu = palette_cpu(memory)
    source = rsp_word(memory, sym['not_empty'] + 4) & 0xfff
    assert source == rsp_word(memory, sym['draw_tile']) & 0xfff
    for layer in range(4):
        for tile in (0, 35, 511, 1023):
            cache = 0xa0180000 + (layer << 16) + tile * 64
            for hit in (True, False):
                for same in (True, False):
                    cpu.pattern()
                    cpu.regs[18], cpu.regs[30], cpu.regs[9] = layer * 2, tile, 0x41
                    cpu.write(source, cache if same else cache ^ 64)
                    cpu.write(0x40 + tile, 0x41, 1)
                    cpu.cp_writes.clear()
                    cpu.memory_writes.clear()
                    cpu.execute(sym['skip_decode' if hit else 'not_empty'], sym['draw_tile'], 40)
                    scratch = same and not hit
                    target = 0xa00f0000 if scratch else cache
                    assert cpu.regs[5] & 0xffffffff == target
                    assert cpu.memory_writes == ([(0x40 + tile, 1, 0)] if scratch else [])
                    assert cpu.cp_writes == ([] if hit else [(0, 0), (1, target), (3, 63)])
    print('Regular BG texture address and cache ownership passed')


def check_palette_base(cpu, sym, mode, layer, kind, base, old_key):
    cache = 0xB70 + 2*layer
    cpu.regs[8], cpu.regs[18], cpu.regs[19], cpu.regs[20] = (
        base << 13, layer*2, mode*16+1, kind+3)
    cpu.write(cache, old_key, 2)
    cpu.memory_writes.clear()
    before = cpu.regs[:]
    cpu.execute(sym["bg_palette_base_tag"], stop=sym["bg_palette_base_compare"],
                max_steps=4)
    want = (base << 13) | (kind+3-(mode == 0))
    assert cpu.regs[8] == want and not cpu.memory_writes
    assert all(cpu.regs[i] == before[i] for i in range(32) if i not in (8, 9))
    hit = want == old_key
    cpu.execute(sym["bg_palette_base_compare"],
                stop=sym["load_cache" if hit else "clear_cache"], max_steps=8)
    assert cpu.memory_writes == [(cache, 2, want)]
    if not hit:
        assert cpu.regs[31] & 0xFFFFFFFF == sym["get_offsets"]
    return want, hit


def check_palette_offset(cpu, sym, mode, layer, kind, ordinal, palette):
    cpu.regs[18], cpu.regs[19] = layer*2, mode*16+ordinal+1
    cpu.regs[14] = 0xE000 | ((ordinal*67+layer*199+palette*131)&1023) | (palette << 10)
    cpu.memory_writes.clear()
    before = cpu.regs[:]
    cpu.execute(sym["bg_palette_key"], stop=sym["bg_palette_cache_branch"],
                max_steps=4)
    tag = palette*32 | 1
    assert cpu.regs[10] == palette*32 and cpu.regs[8] == tag
    assert all(cpu.regs[i] == before[i] for i in range(32) if i not in (8, 10))
    assert not cpu.memory_writes
    for old in (tag, tag ^ 0x20):
        cpu.regs[30], cpu.regs[9] = 17, old
        cpu.write(0x40+17, old, 1)
        cpu.memory_writes.clear()
        cpu.execute(sym["bg_palette_cache_branch"],
                    stop=sym["skip_decode"] if tag == old else sym["bg_palette_cache_branch"]+8,
                    max_steps=4)
        assert cpu.memory_writes == [(0x40+17, 1, tag)]
    cpu.memory_writes.clear()
    if kind == 1:
        cpu.execute(sym["decode_tile4"], stop=sym["bg_palette_offset4_mtc2"],
                    max_steps=7)
        assert rsp_word(cpu.memory, sym["bg_palette_offset4_mtc2"]) == 0x48882800
        offset, expected = cpu.regs[8]&65535, palette*4+(layer*32 if mode == 0 else 0)
    elif kind == 2:
        cpu.execute(sym["decode_tile16"], stop=sym["decode_tile16"]+4, max_steps=2)
        assert rsp_word(cpu.memory, sym["decode_tile16"]+8) == 0x48882800
        offset, expected = cpu.regs[8]&65535, palette*16
    else:
        assert kind == 3 and mode != 0
        assert rsp_word(cpu.memory, sym["decode_tile256"]+4) == 0x48802800
        offset, expected = 0, 0
    assert offset == expected << 8 and not cpu.memory_writes
    # The unchanged shared decoder treats texel zero as transparent and
    # adds the palette offset to nonzero indices, with signed VADD/SPV.
    for texel in range(1 << (2**kind)):
        x = texel << 8
        x = x-65536 if x&32768 else x
        y = offset-65536 if offset&32768 else offset
        index = ((max(-32768, min(32767, x+y))&65535)>>8) if texel else 0
        assert index == (expected+texel if texel else 0)
    return 1 << (2**kind)


def check_dirty_address(cpu, sym, mode, layer, kind, base, char, dirty):
    shift, tag = kind+3, kind+3-(mode == 0)
    physical = base*8192+(char << shift)
    tagged = physical | tag
    assert tagged&~7 == physical and tagged>>6 == physical>>6
    cpu.regs[18], cpu.regs[20], cpu.regs[30], cpu.regs[7] = (
        2*layer, shift, char, 1<<layer)
    cpu.write(0xB70+2*layer, (base<<13)|tag, 2)
    d, tile = 0x440+(physical>>6), 0x40+(char&~3)
    clean = 0x1F^(1<<layer)
    cpu.write(d, 0x1F if dirty else clean, 1)
    cpu.write(tile, 0xFF7FE101, 4)
    cpu.memory_writes.clear()
    cpu.execute(sym["bg_dirty_address"], stop=sym["check_cache"], max_steps=16)
    assert cpu.regs[11] == tagged
    assert cpu.memory_writes == ([(d, 1, clean), (tile, 4, 0)] if dirty else [])
    assert cpu.read(tile) == (0 if dirty else 0xFF7FE101)


def check_mode0_palette(memory, sym):
    cpu = palette_cpu(memory)
    chart = rsp_blob(memory, sym["layer_chart"], 144)
    modes = []
    for mode in range(9):
        for ordinal, value in enumerate(chart[16*mode:16*(mode+1)]):
            if not value:
                break
            if value&128 or value == 0x40:
                continue
            layer, kind = value&3, (value>>2)&3
            assert 1 <= kind <= 3 and (mode != 0 or kind == 1)
            assert ((mode*16+ordinal+1) < 16) == (mode == 0)
            modes.append((mode, layer, kind, ordinal))
    colors = bases = dirty_cases = 0
    for mode, layer, kind, ordinal in modes:
        for palette in range(8):
            colors += check_palette_offset(cpu, sym, mode, layer, kind, ordinal, palette)
        for base in range(8):
            key = (base<<13)|(kind+3-(mode == 0))
            assert key and key&7 in (3,4,5,6)
            for old in (0, key, key^1, ((base^1)<<13)|(key&7)):
                assert check_palette_base(cpu, sym, mode, layer, kind, base, old) == (key, key == old)
                bases += 1
    # A real mode transition at the same character base must miss the
    # cache in both directions; an unchanged Mode 0 lookup must hit.
    switches = 0
    for layer in range(4):
        for base in range(8):
            first, hit = check_palette_base(cpu, sym, 0, layer, 1, base, 0)
            assert not hit and first&7 == 3
            assert check_palette_base(cpu, sym, 0, layer, 1, base, first) == (first, True)
            regular, hit = check_palette_base(cpu, sym, 1, layer, 1, base, first)
            assert not hit and regular&7 == 4
            assert check_palette_base(cpu, sym, 0, layer, 1, base, regular) == (first, False)
            switches += 2
    assert switches == 64
    # The actual shared cache-clear loop writes only its two 16-byte vector
    # stores per iteration, covering TILE_TABLE, never DIRTY_TABLE.
    assert [rsp_word(memory, sym["clear_cache"]+4*i) for i in range(7)] == [
        0x24080040,0x240A0440,0xE91F2000,0x21080020,0x150AFFFD,0xE91F207F,0x03E00008]
    assert rsp_blob(memory, sym["vec_data"]+8*16, 16) == bytes(16)
    for mode, kind in ((0,1),(1,1),(1,2),(3,3)):
        for layer in range(4):
            for base in range(8):
                for char in (0,1,2,3,4,7,15,31,63,127,255,511,512,1020,1023):
                    for dirty in (False, True):
                        check_dirty_address(cpu, sym, mode, layer, kind, base, char, dirty)
                        dirty_cases += 1
    # The shortened window-mask sequence must retain the original BG enable
    # mask, not a stale register; type setup owns its branch delay slot.
    start = sym["bg_window_mask"]
    assert rsp_word(memory,start+8) == 0x01094025
    assert rsp_word(memory,start+12) == 0x01074024
    assert rsp_word(memory,sym["draw_bg"])>>16 == 0x9167
    tmw,tsw = rsp_word(memory,start)&0xFFFF,rsp_word(memory,start+4)&0xFFFF
    windows = 0
    for layer in range(4):
        for main in (0,1,2,4,8,16,255,0xA5,0x5A):
            for sub in (0,1,2,4,8,16,255,0xA5,0x5A):
                cpu=palette_cpu(memory)
                cpu.memory[tmw],cpu.memory[tsw]=main,sub
                cpu.regs[7],cpu.regs[10]=1<<layer,0xF0
                cpu.execute(start,stop=start+16,max_steps=5)
                assert cpu.regs[8] == ((main|sub)&(1<<layer))
                assert not cpu.memory_writes
                windows += 1
    type_cases = 0
    entry=sym["draw_bg"]+0x20
    assert rsp_word(memory,entry)>>26 == 5
    for code in range(256):
        for skip in (0,1):
            cpu=palette_cpu(memory)
            cpu.regs[8],cpu.regs[9]=code,skip
            before=cpu.regs[:]
            cpu.execute(entry,stop=sym["next_layer"] if skip else entry+16,max_steps=5)
            assert cpu.regs[25] == code&0xC
            if not skip:
                assert cpu.regs[20] == ((code>>2)&3)+3
            allowed={25} if skip else {20,25}
            assert all(cpu.regs[i]==before[i] for i in range(32) if i not in allowed)
            assert not cpu.memory_writes
            type_cases += 1
    assert (colors,bases,dirty_cases,windows,type_cases) == (11008,1216,3840,324,512)
    # Falsify the test itself: remove each new invariant separately in a
    # private in-memory copy. These mutated words are never written to ROM.
    def reject(at, word, check):
        broken=dict(memory)
        address=at&0x1FFFFFFF
        broken.update((address+i,b) for i,b in enumerate(word.to_bytes(4,"big")))
        try:
            check(palette_cpu(broken))
        except AssertionError:
            return
        raise AssertionError("palette regression mutant escaped")
    reject(sym["bg_palette_base_tag"]+4,0x02804825,
           lambda c:check_palette_base(c,sym,0,3,1,0,0))
    reject(sym["bg_palette_offset4_mtc2"]-4,0,
           lambda c:check_palette_offset(c,sym,0,3,1,0,7))
    print(f"Regular BG palette regression passed {colors} modeled indices, "
          f"{bases} base compares, {switches} mode transitions, {dirty_cases} linked dirty checks, "
          f"{windows} window and {type_cases} type cases")


if __name__ == "__main__":
    main()
