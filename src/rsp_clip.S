#include <rsp.inc>
#include "defines.h"

// The current section has already loaded the regular BG renderer. For this frame only,
// its secondary overlay request loads this code at the same entry point.
// TILE_TABLE is free between the last object and the high BG3 pass.
.data
.word 0,0
.text
    // Addition enters at the beginning of this slot, W1 at its end.
    b sum_start
    nop
clip_start:
    lw t7, CLIP_BYTES
    lw v1, CLIP_FIRST_END
    lw t6, SECTION_PTR(sp)
    beqz v1, clip_skip_oam
    nop
    b clip_setup
    addiu t6, t6, -SECTION_SIZE
clip_skip_oam:
    addiu t7, t7, -SECTION_SIZE
clip_setup:
    li t1, TILE_TABLE
    lui t0, 0x2700
    sw t0, 0(t1)
    sw zero, 4(t1)
    lw t0, RDP_FILL+8
    lw t2, RDP_FILL+12
    sw t0, 8(t1)
    sw t2, 12(t1)
    lui t0, 0x3a00
    sw t0, 16(t1)
    li t0, 255
    sw t0, 20(t1)
    lw t0, RDP_FILL+24
    lw t2, RDP_FILL+28
    sw t0, 24(t1)
    sw t2, 28(t1)
    addiu t1, t1, 32
    // Use the same framebuffer-space Y as RDP_FILL, including the border.
    lw t8, FB_OFFSET(sp)
    sll t5, t8, 2
clip_row:
    li a0, TILE_TABLE+0x380
    mtc0 a0, COP0_DMA_SPADDR
    mtc0 t6, COP0_DMA_RAMADDR
    li t0, SECTION_SIZE-1
    mtc0 t0, COP0_DMA_READ
    addiu t6, t6, SECTION_SIZE
    addiu t7, t7, -SECTION_SIZE
    move t4, t5
clip_read:
    mfc0 t0, COP0_DMA_BUSY
    bnez t0, clip_read
    nop
    // The first row end was saved before expanding the draw section.
    beqz v1, clip_bound
    lbu t5, 63(a0)
    move t5, v1
    move v1, zero
clip_bound:
    lbu t2, 46(a0)
    lbu t3, 47(a0)
    addu t5, t5, t8
    sll t5, t5, 2
    sltu t0, t3, t2
    bnez t0, clip_full
    nop
    beqz t2, clip_right
    nop
    addiu t2, t2, 12
    sll t2, t2, 14
    lui t0, 0x3600
    or t2, t2, t0
    or t2, t2, t5
    sw t2, 0(t1)
    lui t0, 3
    or t0, t0, t4
    sw t0, 4(t1)
    addiu t1, t1, 8
clip_right:
    li t0, 255
    beq t3, t0, clip_next
    addiu t3, t3, 13
    b clip_edge
    nop
clip_full:
    li t3, 12
clip_edge:
    lui t0, 0x3643
    or t0, t0, t5
    sw t0, 0(t1)
    sll t3, t3, 14
    or t3, t3, t4
    sw t3, 4(t1)
    addiu t1, t1, 8
clip_next:
    beqz t7, clip_end
    sltiu t0, t1, TILE_TABLE+0x360
    bnez t0, clip_row
    nop
    bgezal zero, clip_send
    nop
    b clip_row
    li t1, TILE_TABLE
clip_end:
    lw t0, RDP_FILL+40
    lw t2, RDP_FILL+44
    sw t0, 0(t1)
    sw t2, 4(t1)
    lw t0, RDP_FILL+48
    lw t2, RDP_FILL+52
    sw t0, 8(t1)
    sw t2, 12(t1)
    bgezal zero, clip_send
    addiu t1, t1, 16
    // Restore the regular BG overlay. The CPU submits mask 0x17 for
    // an unmasked high BG3, or 0x16 if BG3 already drew under the mask.
    // Resume at BG3-high in the former and disabled BG1 in the latter.
    li t0, 0x2000
    sh t0, PRIO_CHECKS+4
    // The half-add stack has already drawn BG3-high. Resume at
    // disabled BG4 so the unmasked HUD cannot be emitted twice.
    lw t0, LAYER_CHART+140
    bnez t0, clip_return
    li t3, 3
    andi t3, s7, 1
    sll t3, t3, 1
clip_return:
    jr t9
    li v0, 0x46
clip_send:
    mfc0 t0, COP0_DP_STATUS
    andi t0, t0, 0x740
    bnez t0, clip_send
    li t0, TILE_TABLE
    mtc0 t0, COP0_DP_START
    mtc0 t1, COP0_DP_END
    nop
clip_sent:
    mfc0 t0, COP0_DP_STATUS
    andi t0, t0, 0x740
    bnez t0, clip_sent
    nop
    jr ra
    nop

.org 0x1D0
sum_start:
    // Restore the real color target and retire the RDP pipeline before
    // SP DMA reads either buffer. SyncPipe alone does not clear PIPE_BUSY.
    lw t0, RDP_FRAME+4
    sw t0, 0xF54
    li a0, 0xF48
    li a1, 0xF60
sum_sync:
    mfc0 t0, COP0_DP_STATUS
    andi t0, t0, 0x740
    bnez t0, sum_sync
    nop
    mtc0 a0, COP0_DP_START
    mtc0 a1, COP0_DP_END
    li t7, 32767
    // The preceding pipe sync must finish writing the auxiliary screen.
    // Each row contains 256 visible pixels at horizontal offset 12.
    lw t1, FRAMEBUFFER(sp)
    addiu t1, t1, 8*560+24
    lw t2, CACHE_PTRS
    lui t0, 2
    addu t2, t2, t0
    addiu t2, t2, 8*560+24
    li t3, 224
    lqv $v15, 0, -0xD0, zero
    // Invalidate both overwritten BG cache tags, including the unused BG4.
    sw zero, CACHE_BASES+4
    // In full addition the backdrop participates. Otherwise MAIN_COLOR
    // holds the distinct uncovered value selected from outside the TLUT.
    lbu t8, CGADSUB
    lhu t0, MAIN_COLOR
    andi t8, t8, 0x20
    mtc2 t0, $v16, 0
    vor $v17, $v31, $v15, 15
    vadd $v00, $v31, $v31, 0
sum_drain:
    mfc0 t0, COP0_DP_STATUS
    andi t0, t0, 0x770
    beqz t0, sum_ready
    addiu t7, t7, -1
    bnez t7, sum_drain
    nop
    // Record the unretired state. Never read or modify a busy DP target.
    sw t0, 0xF60
    b sum_end
    nop
sum_ready:
    li t4, 511
sum_line:
    mtc0 zero, COP0_DMA_SPADDR
    mtc0 t1, COP0_DMA_RAMADDR
    mtc0 t4, COP0_DMA_READ
    li t5, 512
    mtc0 t5, COP0_DMA_SPADDR
    mtc0 t2, COP0_DMA_RAMADDR
    mtc0 t4, COP0_DMA_READ
sum_read:
    mfc0 t0, COP0_DMA_BUSY
    bnez t0, sum_read
    move t6, zero
sum_pixels:
    // Red and blue can share a word. Their overflow bits are VCO.lo and
    // bit 6. Green alone overflows into bit 11. Process two vectors at a
    // time so independent work separates consumers from their producers.
    lqv $v00, 0, 0, t6
    lqv $v01, 0, 0x200, t6
    lqv $v08, 0, 16, t6
    lqv $v09, 0, 0x210, t6
    vand $v02, $v00, $v15, 8
    vand $v03, $v01, $v15, 8
    vand $v10, $v08, $v15, 8
    vand $v11, $v09, $v15, 8
    vand $v04, $v00, $v15, 9
    vand $v05, $v01, $v15, 9
    vand $v12, $v08, $v15, 9
    vand $v13, $v09, $v15, 9
    vaddc $v02, $v02, $v03, 0
    vsub $v03, $v31, $v31, 0
    vaddc $v10, $v10, $v11, 0
    vsub $v11, $v31, $v31, 0
    vadd $v04, $v04, $v05, 0
    vadd $v12, $v12, $v13, 0
    vand $v05, $v02, $v15, 10
    vand $v13, $v10, $v15, 10
    vand $v06, $v04, $v15, 11
    vand $v14, $v12, $v15, 11
    vand $v03, $v03, $v15, 12
    vand $v11, $v11, $v15, 12
    vor $v05, $v05, $v06, 0
    vor $v13, $v13, $v14, 0
    vand $v02, $v02, $v15, 8
    vand $v10, $v10, $v15, 8
    // Exact unsigned high product by 31/32 expands the two remaining
    // overflow bits to the corresponding saturated five-bit masks.
    vmudl $v05, $v05, $v15, 12
    vmudl $v13, $v13, $v15, 12
    vand $v04, $v04, $v15, 9
    vand $v12, $v12, $v15, 9
    vor $v02, $v02, $v03, 0
    vor $v10, $v10, $v11, 0
    vor $v04, $v04, $v05, 0
    vor $v12, $v12, $v13, 0
    vor $v02, $v02, $v15, 15
    vor $v10, $v10, $v15, 15
    vor $v04, $v04, $v02, 0
    vor $v12, $v12, $v10, 0
    bnez t8, sum_store
    addiu t6, t6, 32
    // Match RGB independently of coverage bit zero in the RDP output.
    // Only uncovered lanes return opaque black, including across blocks.
    vor $v06, $v00, $v15, 15
    vor $v07, $v08, $v15, 15
    veq $v18, $v06, $v16, 8
    vmrg $v04, $v17, $v04, 0
    veq $v18, $v07, $v16, 8
    vmrg $v12, $v17, $v12, 0
sum_store:
    sqv $v04, 0, -32, t6
    bne t6, t5, sum_pixels
    sqv $v12, 0, -16, t6
    mtc0 zero, COP0_DMA_SPADDR
    mtc0 t1, COP0_DMA_RAMADDR
    mtc0 t4, COP0_DMA_WRITE
    addiu t1, t1, 560
    addiu t2, t2, 560
    addiu t3, t3, -1
sum_written:
    mfc0 t0, COP0_DMA_BUSY
    bnez t0, sum_written
    nop
    bnez t3, sum_line
    nop
sum_end:
    // Resume at the high-priority BG3 entry via the normal BG overlay load.
    li t3, 2
    jr t9
    li v0, 0x46

.org 0x3E0
clip_entry:
    b clip_start
    nop
