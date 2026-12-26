#include <rsp.inc>
#include "defines.h"

// Loaded into 13a8..178f while halted. Resident routines above 1790
// stay in IMEM. The two renderer entry points retain their load stubs.
// Build the next eight map indices and pixel offsets in parallel with
// the scalar loads for the current eight. Carry steps stay in lane order.
.macro affine_op stage
    .if \stage == 0
        vmudl $v05, $v01, $v15, 8
    .elseif \stage == 1
        vmudn $v06, $v03, $v15, 9
    .elseif \stage == 2
        vmudn $v07, $v01, $v15, 10
    .elseif \stage == 3
        vor   $v08, $v01, $v03, 0
    .elseif \stage == 4
        vand  $v05, $v05, $v15, 11
    .elseif \stage == 5
        vand  $v09, $v06, $v15, 12
    .elseif \stage == 6
        vand  $v07, $v07, $v15, 13
    .elseif \stage == 7
        vand  $v10, $v06, $v15, 14
    .elseif \stage == 8
        vand  $v08, $v08, $v16, 14
    .elseif \stage == 9
        vor   $v05, $v05, $v09, 0
    .elseif \stage == 10
        vor   $v07, $v07, $v10, 0
    .elseif \stage == 11
        vaddc $v00, $v00, $v04, 12
    .elseif \stage == 12
        vadd  $v01, $v01, $v11, 12
    .elseif \stage == 13
        veq   $v08, $v08, $v14, 0
    .elseif \stage == 14
        vaddc $v02, $v02, $v04, 13
    .elseif \stage == 15
        vadd  $v03, $v03, $v11, 13
    .endif
.endm

.data
.word 0,0
.text
slot:
    .word 0x080007e5 // j overlay_load_main
    move v0, t0
project:
    lw s2, HCOMP_CGRAM_EVENT_CURSOR
    move s1, t4
    lw s4, VRAM_ADDRS
    addiu s2, s2, 0x6000
    addiu s3, s2, 0x2000
    // Borrow the non-persistent tile workspace and spill dirty flags,
    // OAM and decode scratch while the map and character caches are live.
    ori s8, zero, 0xf000
    addu s8, s8, s3
    li a0, VRAM_TABLE
    move a1, s8
    .word 0x0c0007c3 // jal dma_write
    li a2, MODE7_BOUNDS - VRAM_TABLE - 1
    li t0, -1
    li t1, 0x900
    li t2, 0xa10
clear_tags:
    sw t0, 0(t1)
    sw t0, 4(t1)
    sw t0, 8(t1)
    addiu t1, t1, 16
    bne t1, t2, clear_tags
    sw t0, -4(t1)
    li s5, 0xffff
    li a3, -1
    // Read length minus one for map blocks and full characters.
    li t8, 7
    li t9, 127
    li s0, 0xa20
    li t0, 0x20000010
    li t1, 0x0002007f
    li t2, 0x3f80000e
    li t3, 0x00708000
    sw t0, 0xa40
    sw t1, 0xa44
    sw t2, 0xa48
    sw t3, 0xa4c
    li t0, 0x00000100
    li t1, 0x02000300
    li t2, 0x04000500
    li t3, 0x06000700
    sw t0, 0xa50
    sw t1, 0xa54
    sw t2, 0xa58
    sw t3, 0xa5c
    li t0, 0x08000800
    sw t0, 0xa60
    sw t0, 0xa64
    sw t0, 0xa68
    sw t0, 0xa6c
    lqv $v15, 0, 32, s0
    lqv $v18, 0, 48, s0
    lqv $v19, 0, 64, s0
    vxor $v14, $v14, $v14, 0
line:
    li a0, 0xa10
    move a1, s2
    .word 0x0c0007d1 // jal dma_read
    li a2, 15
    lqv $v16, 0, 0, a0
    addiu s2, s2, 16
    li gp, -256
    // Each lane starts at origin + (lane * step). The low and middle
    // halves of the signed product are the fractional and integer parts.
    vmudn $v00, $v18, $v16, 12
    vsar  $v01, COP2_ACC_MD
    vmudn $v02, $v18, $v16, 13
    vsar  $v03, COP2_ACC_MD
    vmudn $v04, $v19, $v16, 0
    vsar  $v11, COP2_ACC_MD
    vaddc $v00, $v00, $v16, 9
    vadd  $v01, $v01, $v16, 8
    vaddc $v02, $v02, $v16, 11
    vadd  $v03, $v03, $v16, 10
    // Interleaved map byte offset. The sign bit selects the exterior.
    .irp n,0,1,2,3,4,5,6,7
    affine_op (2*\n)
    .if \n == 6
    vmudn $v05, $v05, $v15, 10
    .endif
    affine_op (2*\n+1)
    .endr
    vmrg $v05, $v05, $v15, 15
group:
    sqv $v07, 0, 16, s0
    sqv $v05, 0, 0, s0
    .irp n,0,1,2,3,4,5,6,7
    lh t1, 0xa20+2*\n
    affine_op (2*\n)
    .if \n
    sb t4, (255+\n)(gp)
    .endif
    .if \n == 6
    vmudn $v05, $v05, $v15, 10
    .endif
    lhu t2, 0xa30+2*\n
    affine_op (2*\n+1)
    beq t1, s5, 1f
    addu t3, s6, t2
    .word 0x0c000000 + ((0x13a8 + fetch - slot) >> 2)
    move s5, t1
1:
    lbu t4, 0(t3)
    .endr
    vmrg $v05, $v05, $v15, 15
    addiu gp, gp, 8
    bnez gp, group
    sb t4, 255(gp)

    move a0, zero
    move a1, s3
    .word 0x0c0007c3 // jal dma_write
    li a2, 255
    addiu s1, s1, -1
    bnez s1, line
    addiu s3, s3, 256
    li a0, VRAM_TABLE
    move a1, s8
    .word 0x0c0007d1 // jal dma_read
    li a2, MODE7_BOUNDS - VRAM_TABLE - 1
    li a0, TILE_TABLE
    .word 0x0800041d // j resume_dirty
    li a2, 1023

fetch:
    // Keep the lane return in ra. No other transfer is outstanding.
    bltz t1, exterior
    srl t6, t1, 5
    // Each pair of tag bytes covers eight cached map bytes.
    xor t6, t6, t1
    andi t6, t6, 0x3f8
    srl t5, t6, 2
    lhu t0, 0x900(t5)
    srl t7, t1, 3
    beq t0, t7, map_hit
    andi t3, t1, 6
    addiu a0, t6, 0x500
    andi a1, t1, 0x7ff8
    mtc0 a0, COP0_DMA_SPADDR
    addu a1, s4, a1
    mtc0 a1, COP0_DMA_RAMADDR
    mtc0 t8, COP0_DMA_READ
    sh t7, 0x900(t5)
1:
    mfc0 t0, COP0_DMA_BUSY
    bnez t0, 1b
    nop
map_hit:
    addu t3, t3, t6
    lbu t7, 0x501(t3)
character:
    // Neighboring map entries often reference the same character. Only
    // this path can replace a character, so s6 still addresses the last one.
    beq t7, a3, return_texel
    move a3, t7
    srl t6, t7, 2
    xor t6, t6, t7
    andi t6, t6, 7
    sll t6, t6, 1
    lhu t0, 0xa00(t6)
    sll s6, t6, 6
    beq t0, t7, return_texel
    addiu s6, s6, 0x100
    sll a1, t7, 7
    mtc0 s6, COP0_DMA_SPADDR
    addu a1, s4, a1
    mtc0 a1, COP0_DMA_RAMADDR
    mtc0 t9, COP0_DMA_READ
    sh t7, 0xa00(t6)
1:
    mfc0 t0, COP0_DMA_BUSY
    bnez t0, 1b
    nop
return_texel:
    jr ra
    addu t3, s6, t2
exterior:
    b character
    move t7, zero

.org 0x3e0
    .word 0x080007df // j overlay_load_mode7
    nop
