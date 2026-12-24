#include <rsp.inc>
#include "defines.h"

// Mode 1 has already loaded the regular BG renderer. For this frame only,
// its secondary overlay request loads this code at the same entry point.
// TILE_TABLE is free between the last object and the high BG3 pass.
.data
.word 0,0
.text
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
    andi t3, s7, 1
    sll t3, t3, 1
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
.org 0x3E0
clip_entry:
    b clip_start
    nop
