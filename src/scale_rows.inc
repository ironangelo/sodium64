// The three arrays fit between __bss_end and HCOMP_CGRAM_BASE_QUEUE1.
// RDP/RSP readers use uncached storage. Only the CPU accesses records/tags.
#define RUN_RECORDS 0x800B5200  // 240 x 16
#define RUN_PIXELS 0xA00B6200   // 112 x 256 CI8
#define RUN_TAGS 0x800BD200     // 240 x 16, shared by mutually exclusive caches
// Leave the first 64 bytes after the raw palettes for the SP's BG scratch.
#define RUN_LIST (BG_RECOLOR + 64)
#define RUN_LIMIT 112
#if (RUN_RECORDS + 240 * 16 > RUN_PIXELS - 0x20000000) || (RUN_PIXELS - 0x20000000 + RUN_LIMIT * 256 > RUN_TAGS) || (RUN_TAGS + 240 * 16 > HCOMP_CGRAM_BASE_QUEUE1 - 0x20000000)
#error "Overlapping Mode 7 row data"
#endif
#define RUN_MAX_PACKET_BYTES (64 * ((RUN_LIMIT + 7) / 8))
#define M7_COLOR_BYTES 32
#if RUN_MAX_PACKET_BYTES + M7_COLOR_BYTES > VRAM_TABLE || (RUN_LIST + 64 * RUN_LIMIT) > FRAMEBUFFER1
#error "Mode 7 commands exceed texture scratch or RDRAM"
#endif

// One record per scanline. No pointers to the guest's live PPU state cross
// the handoff. Only unflipped, non-rotated, tile-zero exterior scaling with
// horizontal footprints too wide for four 8x8 tiles qualify.
.pushsection keep.data.m7lines,"aw",@progbits
.balign 16
m7_span: .word 0
m7_cached: .word 0
m7_saved: .space 144
m7_affine: .word 0
m7_flip: .word 0 // Adjacent so the existing frame reset clears both.
m7_affine_sel: .word 0
m7_flip_sel: .word 0
m7_dual_active: .word 0

m7_capture:
    // BG mode 7, forced blank clear, and BG1 in at least one of TS/TM.
    // All four fields live in the final aligned word of the section.
    la t3, bghofs
    ld t0, 56(t3)
    lbu t2, 51(t3)
    dsrl t1, t0, 15
    andi t1, t1, 31
    xori t1, t1, 14
    bnez t1, m7_resume
    dsrl32 t0, t0, 8
    andi t0, t0, 0x0101
    beqz t0, m7_resume
    lui t3, %hi(cur_line)
    // An IRQ can replace s0 with a vector address.
    lhu t3, %lo(cur_line)(t3)
    addiu t1, t3, -1
    sltiu t0, t1, 240
    beqz t0, m7_resume
    nop
    beqz t2, m7_other
    xori t0, t2, 0xc0
    bnez t0, m7_check_flip
    nop
    lh t0, m7a
    slti t0, t0, 878
    bnez t0, m7_other
    nop
    lhu t0, m7b
    lhu t2, m7c
    or t0, t0, t2
    bnez t0, m7_other
    li t2, 0xc0
    la t2, m7_span
    b m7_record
    nop
m7_check_flip:
    // Only full-width H-flip with wrap or tile-zero exterior. Preserve the
    // original selector gate for V-flip, transparent exterior, reserved bits.
    andi t0, t2, 0xfe
    beqz t0, m7_flip_capture
    xori t0, t0, 0xc0
    bnez t0, m7_resume
    nop
m7_flip_capture:
    lw t0, m7_flip
    bltz t0, m7_resume
    nop
    beqz t0, m7_flip_first
    andi t0, t0, 0xffff
    bne t0, t1, m7_flip_invalid
    nop
    lw t0, m7_flip_sel
    bne t0, t2, m7_flip_invalid
    nop
m7_flip_first:
    sw t2, m7_flip_sel
    la t2, m7_flip
    b m7_record
    nop
m7_flip_invalid:
    // Reject a fragmented or differently selected H-flip run as a whole.
    li t0, -1
    sw t0, m7_flip
    b m7_resume
    nop
m7_other:
    lw t0, m7_affine_sel
    beq t0, t2, 2f
    nop
    sw t2, m7_affine_sel
    sw zero, m7_affine
2:
    la t2, m7_affine
m7_record:
    lhu t0, 2(t2)
    beq t0, t1, 1f
    sh t3, 2(t2)
    sh t1, 0(t2)
1:
    sll t1, t1, 4
    li t2, RUN_RECORDS
    addu t1, t1, t2
    // This is the only writer of RUN_RECORDS. A negative key owns
    // the previous affine rows in place. The first change invalidates
    // both outputs, so moving frames need no further comparisons.
    lw t0, m7_cached
    la t3, bghofs
    bltz t0, m7_compare_row
    lw t0, 20(t3)
m7_store_row:
    ld t2, 24(t3)
    lw t3, 32(t3)
    sw t0, 0(t1)
    sw t3, 4(t1)
    j m7_latched
    sd t2, 8(t1)
m7_compare_row:
    lw t2, 0(t1)
    bne t0, t2, m7_row_changed
    lw t0, 32(t3)
    lw t2, 4(t1)
    bne t0, t2, m7_row_changed
    ld t0, 24(t3)
    ld t2, 8(t1)
    bne t0, t2, m7_row_changed
    nop
m7_resume:
    j m7_latched
    nop
m7_row_changed:
    sw zero, m7_cached
    b m7_store_row
    lw t0, 20(t3)

// Called after SP halt and before the consumer can see the handed slot.
// The cache is valid for the same run, all source parameters, and no writes
// in the 32 KiB occupied by interleaved Mode 7 map and character data.
m7_prepare:
    sw zero, DMEM(AFFINE_COUNT)
    lw t0, m7_span
    beqz t0, m7_nomap
    andi t1, t0, 0xffff
    srl t2, t0, 16
    subu t3, t1, t2
    addiu t3, t3, -1
    sltiu t3, t3, RUN_LIMIT
    bnez t3, m7_save
    nop
m7_nomap:
    lw t3, m7_affine
    lw v0, m7_flip
    or t3, t3, v0
    beqz t3, m7_skip
    move t0, zero
m7_save:
    la t3, m7_saved
    sd t8, 128(t3)
    sd t9, 136(t3)
    sd ra, 0(t3)
    sd t4, 8(t3)
    sd t5, 16(t3)
    sd t6, 24(t3)
    sd a3, 32(t3)
    sd s0, 40(t3)
    sd s1, 48(t3)
    sd s2, 56(t3)
    sd s3, 64(t3)
    sd s4, 72(t3)
    sd s5, 80(t3)
    sd s6, 88(t3)
    sd s7, 96(t3)
    sd s8, 104(t3)
    mfhi v0
    mflo v1
    sd v0, 112(t3)
    sd v1, 120(t3)

    // HALT retires the SP, not the RDP. PIPE_BUSY and TMEM_BUSY
    // can stay high until SyncFull. Use the resident immutable command
    // through XBUS and acknowledge only our own masked DP interrupt.
    move s0, t2
    move s1, t1
    lui a0, 0xa410
    lw t3, 12(a0)
    andi t2, t3, 0x770
    beqz t2, m7_idle
    andi t3, t3, 7
    addiu t3, t3, -1
    bnez t3, m7_cancel
    lui a1, 0xa430
    lw t3, 12(a1)
    andi t3, t3, 32
    bnez t3, m7_cancel
    ori t1, zero, 32767
1:
    lw t3, 12(a0)
    andi t3, t3, 0x740
    addiu t1, t1, -1
    beqz t1, m7_cancel
    nop
    bnez t3, 1b
    nop
    lw a2, 8(a1)
    li t3, 0xf58
    sw t3, 0(a0)
    li t3, 0xf60
    sw t3, 4(a0)
    sync
    // Command DMA and pipeline retirement have independent wait budgets.
    ori t1, zero, 32767
    andi a2, a2, 32
2:
    lw t2, 8(a0)
    lw t3, 12(a0)
    andi t2, t2, 0xfff
    xori t2, t2, 0xf60
    andi t3, t3, 0x770
    or t2, t2, t3
    lw t3, 8(a1)
    andi t3, t3, 32
    xori t3, t3, 32
    or t2, t2, t3
    beqz t2, 3f
    addiu t1, t1, -1
    bnez t1, 2b
    nop
    b m7_cancel
    nop
3:
    bnez a2, m7_idle
    li t3, 0x800
    sw t3, 0(a1)
    sync
m7_idle:
    beqz t0, m7_second
    nop
    lw s2, sect_queues(t5)
    lw s3, dirty_queues(t5)
    lbu s4, fb_border
    addiu s4, s4, 8
    sll t1, s0, 4
    li s5, RUN_RECORDS
    addu s5, s5, t1
    li s6, RUN_TAGS
    li s7, RUN_PIXELS
    lw s8, m7_cached
    bne s8, t0, m7_miss
    addiu t1, s3, 512
1:
    ld t2, 0(s3)
    ld t3, 8(s3)
    or t2, t2, t3
    bnez t2, m7_miss
    addiu s3, s3, 16
    bne s3, t1, 1b
    nop
    b m7_row
    move t4, s0
m7_miss:
    move s8, zero
    move t4, s0
m7_row:
    ld t0, 0(s5)
    ld t1, 8(s5)
    beqz s8, m7_render
    ld t2, 0(s6)
    bne t0, t2, m7_render
    ld t3, 8(s6)
    beq t1, t3, m7_next
    nop
m7_render:
    // Each product drops its low six bits independently. Coordinates
    // outside the 1024 x 1024 map retain x/y within character zero.
    sd t0, 0(s6)
    sd t1, 8(s6)
    lh t0, 0(s5)
    lh t1, 2(s5)
    lh t2, 4(s5)
    lh t3, 6(s5)
    lh t5, 8(s5)
    lh t6, 14(s5)
    subu t0, t0, t2
    subu t1, t1, t3
    srl t7, t0, 3
    andi t7, t7, 1024
    andi t0, t0, 1023
    subu t0, t0, t7
    mult t0, t5
    srl t7, t1, 3
    andi t7, t7, 1024
    andi t1, t1, 1023
    subu t1, t1, t7
    li t7, -64
    mflo t0
    and t0, t0, t7
    sll t2, t2, 8
    mult t1, t6
    addu t0, t0, t2
    addiu t2, t4, 1
    mflo t1
    and t1, t1, t7
    sll t3, t3, 8
    mult t2, t6
    addu t1, t1, t3
    la a0, vram
    mflo t2
    and t2, t2, t7
    addu t1, t1, t2
    sra t1, t1, 8
    andi t2, t1, 7
    sll t2, t2, 4
    addu a1, a0, t2
    andi t2, t1, 0x3f8
    sll t2, t2, 5
    addu a0, a0, t2
    sltiu a2, t1, 1024
    move t6, s7
    addiu t7, t6, 256
m7_pixels:
    .rept 8
    srl t1, t0, 10
    andi t1, t1, 254
    addu t1, a0, t1
    lbu t2, 1(t1)
    srl t3, t0, 18
    sltiu t3, t3, 1
    and t3, t3, a2
    subu t3, zero, t3
    and t2, t2, t3
    sll t2, t2, 7
    srl t1, t0, 7
    andi t1, t1, 14
    addu t1, t1, t2
    addu t1, t1, a1
    lbu t3, 0(t1)
    addu t0, t0, t5
    dsll v1, v1, 8
    or v1, v1, t3
    .endr
    sd v1, 0(t6)
    addiu t6, t6, 8
    bne t6, t7, m7_pixels
    nop
m7_next:
    addiu s5, s5, 16
    addiu s6, s6, 16
    addiu t4, t4, 1
    bne t4, s1, m7_row
    addiu s7, s7, 256

    lw t0, m7_span
    sw t0, m7_cached
    li s3, RUN_LIST
    li s5, RUN_PIXELS
    li s6, FRAMEBUFFER1
m7_submit:
    addiu s7, s2, 0x5000
    move t4, zero
    // Only the exceptional dual route needs mask dispatch. Cache the mode
    // once in a register unused by the section/color/packet emitters.
    lw a2, m7_dual_active
    move v1, zero
m7_section:
    // Read the aligned section tail once. Reuse the masks and color
    // controls for this same section before t8 becomes packet height.
    ld t8, 56(s2)
    sltu t0, t4, s0
    andi t5, t8, 255
    bnez t0, m7_advance
    sltu t0, s1, t5
    bnez t0, m7_done
    subu t7, t5, t4
    addiu t0, t7, -1
    sltiu t0, t0, RUN_LIMIT
    beqz t0, m7_advance
    dsrl t0, t8, 8
    andi t0, t0, 0x0fbf
    xori t0, t0, 0x0700
    bnez t0, m7_advance
    addiu t0, s3, RUN_MAX_PACKET_BYTES
    sltu t0, s6, t0
    bnez t0, m7_done
    nop
    beqz a2, m7_section_offset
    nop
    // The two runs share a packed CI8 tail. A section spanning their gap
    // or the selector change must never be replaced by a partial texture.
    lw t0, m7_affine
    andi t1, t0, 0xffff
    sltu t2, t1, t5
    beqz t2, m7_section_offset
    move v1, zero
    lw t2, m7_flip
    srl t2, t2, 16
    sltu t0, t4, t2
    bnez t0, m7_advance
    nop
    lbu t0, 51(s2)
    lw t3, m7_flip_sel
    bne t0, t3, m7_advance
    nop
    subu t1, t2, t1
    subu t0, t4, s0
    subu a3, t0, t1
    // Already in the dual lower interval, with full coverage and capacity.
    // Do not add a second dispatch to the ordinary or upper path.
    jal m7_mask_bounds
    nop
    beqz v0, m7_dual_mask_offset
    nop
    li t0, 1
    sh t0, 38(s2)
    bne v0, t0, m7_dual_mask_offset
    nop
    // Every other layer is hidden where full-white math selects BG1.
    lbu t0, 58(s2)
    andi t0, t0, 0xfe
    b m7_advance
    sb t0, 58(s2)
m7_dual_mask_offset:
    b m7_section_offset_ready
    move t0, a3
m7_section_offset:
    subu t0, t4, s0
m7_section_offset_ready:
    sll t0, t0, 8
    addu t2, s5, t0
    addu t3, t4, s4
    lhu a0, 38(s2)
    bnez a0, m7_color
    move t6, s3
m7_packet:
    // Up to eight 256-pixel rows fit in 2 KiB of TMEM beside the TLUT.
    // SyncPipe, tile 4 CI8, SetTileSize, SetTextureImage, SyncLoad,
    // LoadBlock (in 16-bit units), then an unscaled texture rectangle.
    dli t0, 0x2700000000000000
    sd t0, 0(t6)
m7_tile:
    sltiu t0, t7, 9
    bnez t0, 1f
    move t8, t7
    li t8, 8
1:
    dli t0, 0x3548400004000000
    sd t0, 8(t6)
    dli t0, 0x32000000043fc01c
    sd t0, 16(t6)
    // Write one aligned doubleword for each uncached RDP command.
    // The texture address occupies only the low 32 bits.
    dsll32 t1, t2, 0
    dsrl32 t1, t1, 0
    dli t0, 0x3d50000300000000
    or t0, t0, t1
    sd t0, 24(t6)
    dli t0, 0x2600000000000000
    sd t0, 32(t6)
    sll t0, t8, 19
    addiu t0, t0, -4032
    dli t1, 0x3300000001000000
    or t0, t0, t1
    sd t0, 40(t6)
    bnez v1, m7_clipped_rect
    nop
    sll t0, t3, 2
    lui t1, 0x0403
    or a1, t0, t1
    addu t3, t3, t8
    sll t0, t3, 2
    lui t1, 0x2443
    or t0, t0, t1
    dsll32 t0, t0, 0
    or t0, t0, a1
    sd t0, 48(t6)
    li t0, 0x04000400
    sd t0, 56(t6)
m7_packet_next:
    addiu t6, t6, 64
    subu t7, t7, t8
    bnez t7, m7_packet
    addiu t2, t2, 2048
    bnez a0, m7_restore_texture
    subu t0, t6, s3
m7_commit:
    addiu t0, t0, -1
    sh t0, 4(s2)
    sw s3, 0(s2)
    move s3, t6
m7_advance:
    sltu t0, t5, s1
    beqz t0, m7_done
    move t4, t5
    addiu s2, s2, 64
    bne s2, s7, m7_section
    nop
    b m7_done
    nop
m7_cancel:
    sw zero, m7_affine
    sw zero, m7_cached
    b m7_cleanup
    nop
m7_second:
    lw t0, m7_flip
    blez t0, m7_second_regular
    nop
    lw t1, m7_span
    beqz t1, m7_dual_prepare
    nop
m7_second_regular:
    lw v1, m7_cached
    sw zero, m7_cached
m7_done:
    lw t0, m7_dual_active
    bnez t0, m7_dual_finish
    nop
    lw t0, m7_affine
    beqz t0, m7_cleanup
    nop
    sw zero, m7_affine
    srl s0, t0, 16
    andi s1, t0, 0xffff
    subu t1, s1, s0
    sltiu t1, t1, 8
    bnez t1, m7_cleanup
    nop
    // The finished queue will only be read up to its published count.
    // Preserve every event and fall back when the tail is occupied.
    lhu t1, hcomp_cgram_event_count
    sltiu t1, t1, 1024
    beqz t1, m7_cleanup
    nop
    lbu t0, hcomp_cgram_event_overflow
    bnez t0, m7_cleanup
    nop
    la t3, m7_saved
    ld t5, 16(t3)
    lw s2, sect_queues(t5)
    lw s3, hcomp_cgram_event_queues(t5)
    // Preserve 8 KiB of event space, then allow a separate 64-byte
    // packet for every line plus the worst-case size check in m7_section.
    // Headers at +6000 end before CI8 at +8000, which ends at +17000.
    addiu s3, s3, 0x2000
    addiu s6, s3, 0x4000
    lbu s4, fb_border
    addiu s4, s4, 8
    lw s8, m7_affine_sel
    li s5, RUN_RECORDS
    sll t0, s0, 4
    addu s5, s5, t0
    addiu t1, s1, -1
    sll t1, t1, 4
    li t0, RUN_RECORDS
    addu t1, t1, t0
    ld t2, 8(t1)
    ld t0, 8(s5)
    beq t0, t2, m7_cleanup
    move s7, s6
    // The static map has priority over affine history. If active, its
    // tags and key remain owned by m7_row. Always project the other run.
    lw t0, m7_cached
    bnez t0, m7_dynamic
    move t8, v1

    // Negative keys describe a lone affine run. Bit 29 is the completed
    // queue index. Bit 30 certifies the same indices in BOTH queues.
    sll v1, s0, 16
    or v1, v1, s1
    sll t0, s8, 8
    or v1, v1, t0
    sll t0, t5, 27
    or v1, v1, t0
    lui t0, 0x8000
    or v1, v1, t0
    xor t0, t8, v1
    lui t2, 0xbfff
    ori t2, t2, 0xffff
    and t0, t0, t2
    lui t2, 0x2000
    // Range, selector and queue must match. The row comparison above
    // is exact and independent of the existing VRAM dirty test.
    bne t0, t2, m7_project_line
    nop
    lw t2, dirty_queues(t5)
    addiu t3, t2, 512
2:
    ld a0, 0(t2)
    ld a1, 8(t2)
    or a0, a0, a1
    bnez a0, m7_project_line
    addiu t2, t2, 16
    bne t2, t3, 2b
    nop
    lui t0, 0x4000
    and t8, t8, t0
    beqz t8, m7_project_line
    or v1, v1, t0
    // Only reuse this queue's own CI8 tail. Rebuild all palette, geometry
    // and output commands. The producer may start writing the other queue.
    sw v1, m7_cached
    b m7_submit
    addiu s5, s6, 0x2000
m7_dynamic:
    move v1, zero
m7_project_line:
    beqz s8, 1f
    move t9, zero
    ori t9, zero, 0xfc00
    dsll t9, t9, 16
1:
    move t4, s0
    b m7_project
    nop
m7_cleanup:
    sync
    la t3, m7_saved
    ld t8, 128(t3)
    ld t9, 136(t3)
    ld ra, 0(t3)
    ld t4, 8(t3)
    ld t5, 16(t3)
    ld t6, 24(t3)
    ld a3, 32(t3)
    ld s0, 40(t3)
    ld s1, 48(t3)
    ld s2, 56(t3)
    ld s3, 64(t3)
    ld s4, 72(t3)
    ld s5, 80(t3)
    ld s6, 88(t3)
    ld s7, 96(t3)
    ld s8, 104(t3)
    ld t1, 112(t3)
    ld t2, 120(t3)
    mthi t1
    mtlo t2
    b m7_continue
    nop
m7_skip:
    sw zero, m7_cached
m7_continue:
    // Keep the handoff site the original size. Clear VI only after
    // preparing the current frame, just before updating its counters.
    li t0, 0x40
    j frame_mask
    lui t1, 0xa430
m7_project:
    lh t0, 0(s5)
    lh t1, 2(s5)
    lh t2, 4(s5)
    lh t3, 6(s5)
    lh t5, 8(s5)
    lh t6, 10(s5)
    lh t7, 12(s5)
    lh t8, 14(s5)
    subu t0, t0, t2
    subu t1, t1, t3
    srl a0, t0, 3
    srl a1, t1, 3
    andi a0, a0, 1024
    andi a1, a1, 1024
    andi t0, t0, 1023
    andi t1, t1, 1023
    subu t0, t0, a0
    subu t1, t1, a1
    mult t0, t5
    li a2, -64
    sll t2, t2, 8
    sll t3, t3, 8
    mflo a0
    and a0, a0, a2
    addu t2, t2, a0
    mult t0, t7
    addiu a3, t4, 1
    sll t0, t5, 16
    mflo a1
    and a1, a1, a2
    addu t3, t3, a1
    mult t1, t6
    addiu s5, s5, 16
    addiu t4, t4, 1
    mflo a0
    and a0, a0, a2
    addu t2, t2, a0
    mult t1, t8
    andi a1, t7, 0xffff
    or t0, t0, a1
    mflo a1
    and a1, a1, a2
    addu t3, t3, a1
    mult a3, t6
    dsll32 t0, t0, 0
    or t0, t0, t9
    mflo a0
    and a0, a0, a2
    addu t2, t2, a0
    mult a3, t8
    sd t0, 8(s7)
    mflo a1
    and a1, a1, a2
    addu t3, t3, a1
    // Publish origin, step and exterior mask. For a signed 16.16
    // interpolation, both endpoints must fit in the integer part.
    sll a0, t5, 8
    sll a1, t7, 8
    subu a0, a0, t5
    subu a1, a1, t7
    addu a0, a0, t2
    addu a1, a1, t3
    lui t0, 0x80
    addu a0, a0, t0
    addu a1, a1, t0
    or a0, a0, a1
    addu a1, t2, t0
    or a0, a0, a1
    addu a1, t3, t0
    or a0, a0, a1
    srl a0, a0, 24
    bnez a0, m7_cleanup
    dsll32 t2, t2, 8
    // Each uncached 16-byte header is aligned. Clear the upper half
    // of the second origin before combining signed coordinates.
    dsll32 t3, t3, 8
    dsrl32 t3, t3, 0
    or t2, t2, t3
    sd t2, 0(s7)
    bne t4, s1, m7_project
    addiu s7, s7, 16
    beqz v1, 2f
    nop
    sw v1, m7_cached
2:
    // Upload only the renderer slot. Its two fault stubs re-enter the
    // normal overlays after the prepass. The SP is still halted.
    sync
    lui t0, 0xa404
    li t1, 0x13a8
    la t2, rsp_zrows_text_start
    li t3, 0x3e7
    sw t1, 0(t0)
    sw t2, 4(t0)
    sw t3, 8(t0)
    subu t3, s1, s0
1:
    lw t1, 24(t0)
    bnez t1, 1b
    nop
    sw t3, DMEM(AFFINE_COUNT)
    b m7_submit
    addiu s5, s6, 0x2000

// Apply fixed color on the affine BG1 draw only. The CPU has committed
// this section's RGB555 fill, main/window masks and color-math selectors.
// No command is added for a masked, half, subscreen or direct-color draw.
m7_color:
    addiu t0, s6, 0x2000
    bne s5, t0, m7_uncolored
    andi t0, a0, 0x8421
    // Keep the signed combiner result in its normal clamp range.
    bnez t0, m7_uncolored
    dsrl32 t1, t8, 0
    // Full fixed add or subtract on main BG1. No sub layers or BG1 mask.
    lui t0, 0x41ff
    ori t0, t0, 0x0100
    and t0, t0, t1
    lui t1, 0x0100
    ori t1, t1, 0x0100
    bne t0, t1, m7_uncolored
    dsrl t0, t8, 24
    andi t0, t0, 1
    bnez t0, m7_uncolored
    lui t0, %hi(brightness)
    lbu t0, %lo(brightness)(t0)
    xori t0, t0, 16
    bnez t0, m7_uncolored
    nop
    // Fixed operand, no clipping. One non-inverted full-width window.
    lw t0, 52(s2)
    lui t1, 0xf000
    ori t1, t1, 255
    and t0, t0, t1
    lui t1, 0x2000
    ori t1, t1, 0x10
    bne t0, t1, m7_uncolored
    nop
    lhu t0, 46(s2)
    xori t0, t0, 0xff
    bnez t0, m7_uncolored
    subu t0, s1, t4
    // Reserve a worst-case packet per remaining line and retain the
    // maximum section guard on the final line. Never displace a packet.
    sll t0, t0, 6
    addiu t0, t0, RUN_MAX_PACKET_BYTES - 64 + M7_COLOR_BYTES
    subu t1, s6, s3
    sltu t0, t1, t0
    bnez t0, m7_uncolored
    andi t0, a0, 0xF800
    sll t0, t0, 16
    andi t1, a0, 0x7C0
    sll t1, t1, 13
    or t0, t0, t1
    andi t1, a0, 0x3E
    sll t1, t1, 10
    or t0, t0, t1
    ori t0, t0, 255
    // SyncPipe, SetEnvColor, SetCombine. With ENV_ALPHA=255 and each
    // ENV component <=120, TEX0 +/- ENV * 255 / 256 rounds to TEX0 +/- ENV.
    // Texture alpha, scissor, pixel addressing and TLUT are unchanged.
    dli t1, 0x2700000000000000
    sd t1, 0(t6)
    lui t1, 0x3B00
    sw t1, 8(t6)
    sw t0, 12(t6)
    dsrl32 t8, t8, 31
    beqz t8, m7_add
    nop
    dli t1, 0x3C860F0C551C8241
    b m7_emit_color
    nop
m7_add:
    dli t1, 0x3C560EAC881C8241
m7_emit_color:
    sd t1, 16(t6)
    // The prefix already issued the first packet's SyncPipe.
    b m7_tile
    addiu t6, t6, 16
m7_uncolored:
    b m7_packet
    move a0, zero
m7_restore_texture:
    dli t1, 0x2700000000000000
    sd t1, 0(t6)
    dli t1, 0x3C080E10001C8241
    sd t1, 8(t6)
    addiu t6, t6, 16
    b m7_commit
    addiu t0, t0, 16

// A clipped packet retains its full 256-wide CI8 texel ownership. Change
// only rectangle X and initial S, never texture DMA or packet length.
m7_clipped_rect:
    srl t1, v1, 16
    addiu t1, t1, 12
    sll t1, t1, 14
    sll t0, t3, 2
    or a1, t0, t1
    lui t1, 0x0400
    or a1, a1, t1
    addu t3, t3, t8
    andi t1, v1, 0xffff
    addiu t1, t1, 12
    sll t1, t1, 14
    sll t0, t3, 2
    or t0, t0, t1
    lui t1, 0x2400
    or t0, t0, t1
    dsll32 t0, t0, 0
    or t0, t0, a1
    sd t0, 48(t6)
    srl t1, v1, 16
    sll t1, t1, 21 // S = left * 32, T = 0.
    sw t1, 56(t6)
    li t0, 0x04000400
    b m7_packet_next
    sw t0, 60(t6)

// A subtract-white color window makes every selected BG1/backdrop pixel
// black. It is equivalent to omitting BG1 there ONLY when every other
// possible main layer is already hidden there. Restrict to equal, inverted
// windows ORed together; the other main masks must cover their complement.
// Inputs: s2 committed descriptor; preserve all loop state and a3.
// v0=0 unsupported, 1 all pixels math-selected, 2 partial. v1=[L,R).
m7_mask_bounds:
    move v0, zero
    move v1, zero
    lbu t0, layer_set
    bnez t0, m7_mask_return
    nop
    lbu t0, 62(s2)
    andi t0, t0, 0xbf
    bnez t0, m7_mask_return
    nop
    lhu t0, 38(s2)
    xori t0, t0, 0xfffe
    bnez t0, m7_mask_return
    nop
    lbu t0, 55(s2)
    xori t0, t0, 0x10 // fixed operand, no main clipping, selected color window
    bnez t0, m7_mask_return
    nop
    lhu t0, 56(s2)
    andi t1, t0, 0xe0ff // subtract, no half, backdrop math, no sub layers
    xori t1, t1, 0xa000
    bnez t1, m7_mask_return
    nop
    lbu t1, 59(s2)
    bnez t1, m7_mask_return
    nop
    lw t1, m7_flip_sel
    lbu t2, 51(s2)
    bne t1, t2, m7_mask_return
    nop
    lbu t1, 61(s2)
    lbu t2, 58(s2)
    beqz t1, m7_mask_mode0
    nop
    xori t1, t1, 7
    bnez t1, m7_mask_return
    nop
    andi t1, t0, 0x0100 // BG1 participates in math
    beqz t1, m7_mask_return
    nop
    andi t1, t2, 1
    beqz t1, m7_mask_return
    nop
    andi t2, t2, 0xfe // every other enabled main layer must be masked
m7_mask_mode0:
    lbu t1, 60(s2)
    and t1, t1, t2
    bne t1, t2, m7_mask_return
    nop
    lhu t1, 36(s2)
    xori t1, t1, 0xffff
    bnez t1, m7_mask_return
    nop
    lbu t1, 53(s2)
    bnez t1, m7_mask_return // BG window OR
    lbu t1, 54(s2)
    bnez t1, m7_mask_return // OBJ and color window OR
    nop
    lbu t1, 52(s2)
    xori t2, t1, 0xff
    beqz t2, m7_mask_equal
    xori t2, t1, 0xfb // OBJ union of inside/outside also covers math region
    bnez t2, m7_mask_return
    nop
m7_mask_equal:
    lhu t0, 46(s2)
    lhu t1, 48(s2)
    bne t0, t1, m7_mask_return
    nop
    xori t1, t0, 0x00ff
    beqz t1, m7_mask_return // full-width complement: no math to change
    nop
    srl t1, t0, 8
    andi t0, t0, 255
    sltu t2, t0, t1
    bnez t2, m7_mask_return
    li v0, 1 // empty complement means all math-selected
    sll v1, t1, 16
    addiu t0, t0, 1
    or v1, v1, t0
    li v0, 2
m7_mask_return:
    jr ra
    nop

// The ordinary (one affine + optional static) route remains authoritative.
// Enter this bounded exception only for an ordered regular/H-flipped pair.
// Generate one packed header array, without extra RSP code or texture storage.
// Any new eligibility failure occurs before publishing descriptors or starting SP.
m7_dual_prepare:
    lw t0, m7_affine
    beqz t0, m7_dual_reject
    nop
    srl s0, t0, 16
    andi s1, t0, 0xffff
    subu t2, s1, s0
    sltiu t2, t2, 8
    bnez t2, m7_dual_reject
    nop
    lw t0, m7_flip
    srl t1, t0, 16
    andi t2, t0, 0xffff
    sltu t3, t1, s1
    bnez t3, m7_dual_reject
    nop
    sltu t3, t1, t2
    beqz t3, m7_dual_reject
    nop
    sltiu t3, t2, 241
    beqz t3, m7_dual_reject
    nop
    lhu t0, hcomp_cgram_event_count
    sltiu t0, t0, 1024
    beqz t0, m7_dual_reject
    nop
    lbu t0, hcomp_cgram_event_overflow
    bnez t0, m7_dual_reject
    nop
    la t3, m7_saved
    ld t5, 16(t3)
    lw s2, sect_queues(t5)
    lw s3, hcomp_cgram_event_queues(t5)
    // Reject unknown BG1 window ownership and reserve enough command space
    // for the original fixed-color handling before writing any headers. Only
    // inspect overlapping mode7 descriptors, not HUD or divider styles.
    move t0, s2
    move t1, zero
    move t7, zero
    addiu t6, s2, 0x5000
m7_dual_scan:
    lbu t3, 63(t0)
    sltu a0, t3, t1
    bnez a0, m7_dual_reject
    nop
    lbu a0, 61(t0)
    andi a0, a0, 15
    xori a0, a0, 7
    bnez a0, m7_dual_scan_next
    nop
    sltu a0, t1, t2
    beqz a0, m7_dual_scan_next
    nop
    sltu a0, s0, t3
    beqz a0, m7_dual_scan_next
    nop
    addiu t7, t7, 1
    lbu a0, 59(t0)
    lbu a1, 60(t0)
    or a0, a0, a1
    andi a0, a0, 1
    bnez a0, m7_dual_reject
    nop
m7_dual_scan_next:
    sltu a0, t3, t2
    beqz a0, m7_dual_scan_done
    move t1, t3
    addiu t0, t0, 64
    bne t0, t6, m7_dual_scan
    nop
    b m7_dual_reject
    nop
m7_dual_scan_done:
    // Even one 64-byte packet per outer scanline plus a 32-byte color
    // prefix/restore for every intersecting descriptor must fit; retain
    // the ordinary reserve guard for the final packet. This ensures the
    // regular upper section cannot lose color math due to the lower run.
    subu t0, t2, s0
    sll t0, t0, 6
    sll t1, t7, 5
    addu t0, t0, t1
    addiu t0, t0, RUN_MAX_PACKET_BYTES + M7_COLOR_BYTES
    sltiu t0, t0, 0x4001
    beqz t0, m7_dual_reject
    nop
    addiu s3, s3, 0x2000
    addiu s6, s3, 0x4000
    lbu s4, fb_border
    addiu s4, s4, 8
    li s5, RUN_RECORDS
    sll t0, s0, 4
    addu s5, s5, t0
    // Preserve the existing ordinary affine eligibility test.
    addiu t1, s1, -1
    sll t1, t1, 4
    li t0, RUN_RECORDS
    addu t1, t1, t0
    ld t2, 8(t1)
    ld t0, 8(s5)
    beq t0, t2, m7_dual_reject
    nop
    // Disable affine reuse for both queues during this exceptional route.
    // A possible rejection may have touched headers, but no consumer sees
    // those bytes: the fallback must re-project instead of reusing them.
    sw zero, m7_cached
    move s7, s6
    lw s8, m7_affine_sel
    move t4, s0
m7_dual_select:
    andi t0, s8, 0x80
    beqz t0, m7_dual_project
    move t9, zero
    ori t9, zero, 0xfc00
    dsll t9, t9, 16
m7_dual_project:
    lh t0, 0(s5)
    lh t1, 2(s5)
    lh t2, 4(s5)
    lh t3, 6(s5)
    lh t5, 8(s5)
    lh t6, 10(s5)
    lh t7, 12(s5)
    lh t8, 14(s5)
    subu t0, t0, t2
    subu t1, t1, t3
    srl a0, t0, 3
    srl a1, t1, 3
    andi a0, a0, 1024
    andi a1, a1, 1024
    andi t0, t0, 1023
    andi t1, t1, 1023
    subu t0, t0, a0
    subu t1, t1, a1
    mult t0, t5
    li a2, -64
    sll t2, t2, 8
    sll t3, t3, 8
    mflo a0
    and a0, a0, a2
    addu t2, t2, a0
    mult t0, t7
    addiu a3, t4, 1
    nop
    mflo a1
    and a1, a1, a2
    addu t3, t3, a1
    mult t1, t6
    addiu s5, s5, 16
    addiu t4, t4, 1
    mflo a0
    and a0, a0, a2
    addu t2, t2, a0
    mult t1, t8
    nop
    nop
    mflo a1
    and a1, a1, a2
    addu t3, t3, a1
    mult a3, t6
    nop
    nop
    mflo a0
    and a0, a0, a2
    addu t2, t2, a0
    mult a3, t8
    nop
    nop
    mflo a1
    and a1, a1, a2
    addu t3, t3, a1
    // H-flip is exactly sampling x=255..0 at full-width raster scale.
    // Preserve independent SNES product truncation and original signed steps.
    andi t0, s8, 1
    beqz t0, m7_dual_endpoints
    li t0, -32768
    beq t5, t0, m7_dual_reject
    nop
    beq t7, t0, m7_dual_reject
    nop
    sll a0, t5, 8
    sll a1, t7, 8
    subu a0, a0, t5
    subu a1, a1, t7
    addu t2, t2, a0
    addu t3, t3, a1
    subu t5, zero, t5
    subu t7, zero, t7
m7_dual_endpoints:
    sll a0, t5, 8
    sll a1, t7, 8
    subu a0, a0, t5
    subu a1, a1, t7
    addu a0, a0, t2
    addu a1, a1, t3
    lui t0, 0x80
    addu a0, a0, t0
    addu a1, a1, t0
    or a0, a0, a1
    addu a1, t2, t0
    or a0, a0, a1
    addu a1, t3, t0
    or a0, a0, a1
    srl a0, a0, 24
    bnez a0, m7_dual_reject
    nop
    sll t0, t5, 16
    andi a1, t7, 0xffff
    or t0, t0, a1
    dsll32 t0, t0, 0
    or t0, t0, t9
    sd t0, 8(s7)
    dsll32 t2, t2, 8
    dsll32 t3, t3, 8
    dsrl32 t3, t3, 0
    or t2, t2, t3
    sd t2, 0(s7)
    bne t4, s1, m7_dual_project
    addiu s7, s7, 16
    andi t0, s8, 1
    bnez t0, m7_dual_upload
    nop
    lw t0, m7_flip
    srl t4, t0, 16
    andi s1, t0, 0xffff
    sll t0, t4, 4
    li s5, RUN_RECORDS
    addu s5, s5, t0
    lw s8, m7_flip_sel
    b m7_dual_select
    nop
m7_dual_upload:
    // Both independent intervals are now proven; one packed CI8 projection
    // fits 240 rows in the original handed queue's 0xf000-byte texture tail.
    subu t3, s7, s6
    srl t3, t3, 4
    sltiu t0, t3, 241
    beqz t0, m7_dual_reject
    nop
    // The monotone completed descriptor scan and all header/capacity
    // guards succeeded. Normalize the same Mode 0 backdrop sections as
    // the old dual loop, before publishing the handed queue. Only the
    // dual route runs this bounded scan; ordinary Mode 7 pays nothing.
    move a3, s2
m7_dual_backdrop:
    lbu t0, 61(s2)
    bnez t0, m7_dual_backdrop_next
    nop
    jal m7_mask_bounds
    nop
    beqz v0, m7_dual_backdrop_next
    nop
    li t0, 1
    sh t0, 38(s2)
m7_dual_backdrop_next:
    lbu t0, 63(s2)
    sltu t1, t0, s1
    bnez t1, m7_dual_backdrop
    addiu s2, s2, 64
    move s2, a3
    // m7_submit uses the outer y range; its offset guard skips the gap.
    lw t0, m7_affine
    srl s0, t0, 16
    li t0, 1
    sw t0, m7_dual_active
    sync
    lui t0, 0xa404
    li t1, 0x13a8
    la t2, rsp_zrows_text_start
    sw t1, 0(t0)
    sw t2, 4(t0)
    li t1, 0x3e7
    sw t1, 8(t0)
1:
    lw t1, 24(t0)
    bnez t1, 1b
    nop
    sw t3, DMEM(AFFINE_COUNT)
    b m7_submit
    addiu s5, s6, 0x2000
m7_dual_reject:
    // No SP/descriptor published. The old ordinary path remains correct.
    sw zero, m7_flip
    sw zero, m7_dual_active
    sw zero, m7_cached
    b m7_second_regular
    nop
m7_dual_finish:
    sd zero, m7_affine
    sw zero, m7_dual_active
    sw zero, m7_cached
    b m7_cleanup
    nop

.popsection
