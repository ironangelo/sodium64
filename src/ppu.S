/*
    Copyright 2021-2025 Hydr8gon

    This file is part of sodium64.

    sodium64 is free software: you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published
    by the Free Software Foundation, either version 3 of the License,
    or (at your option) any later version.

    sodium64 is distributed in the hope that it will be useful, but
    WITHOUT ANY WARRANTY; without even the implied warranty of
    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU
    General Public License for more details.

    You should have received a copy of the GNU General Public License
    along with sodium64. If not, see <https://www.gnu.org/licenses/>.
*/

#include "defines.h"

.globl ppu_event
.globl section_init
.globl menu_return
.globl m7a
.globl m7_old
.globl mpy
.globl sect_status
.globl read_mpyl
.globl read_mpym
.globl read_mpyh
.globl read_slhv
.globl read_rdvraml
.globl read_rdvramh
.globl read_ophct
.globl read_opvct
.globl read_stat78
.globl read_rdnmi
.globl read_timeup
.globl read_hvbjoy
.globl write_inidisp
.globl write_obsel
.globl write_oamaddl
.globl write_oamaddh
.globl write_oamdata
.globl write_bgmode
.globl write_bg1sc
.globl write_bg2sc
.globl write_bg3sc
.globl write_bg4sc
.globl write_bg12nba
.globl write_bg34nba
.globl write_bg1hofs
.globl write_bg1vofs
.globl write_bg2hofs
.globl write_bg2vofs
.globl write_bg3hofs
.globl write_bg3vofs
.globl write_bg4hofs
.globl write_bg4vofs
.globl write_vmain
.globl write_vmaddl
.globl write_vmaddh
.globl write_vmdatal
.globl write_vmdatah
.globl oam, oam_addr, oam_lsb, stat_flags
.globl vram, vram_table, vmadd, vram_trans, vram_inch, vram_incl
.globl write_m7sel
.globl write_m7a
.globl write_m7b
.globl write_m7c
.globl write_m7d
.globl write_m7x
.globl write_m7y
.globl write_cgadd
.globl write_cgdata
.globl write_w12sel
.globl write_w34sel
.globl write_wobjsel
.globl write_wh0
.globl write_wh1
.globl write_wh2
.globl write_wh3
.globl write_wbglog
.globl write_wobjlog
.globl write_tm
.globl write_ts
.globl write_tmw
.globl write_tsw
.globl write_cgwsel
.globl write_cgadsub
.globl write_coldata
.globl write_setini
.globl nmitimen
.globl write_nmitimen
.globl write_vtimel
.globl write_vtimeh

.data

.align 4
vram: .hword 0:0x8000
cgram: .hword 0:0x100
oam: .byte 0:0x220
vram_table: .byte 0:0x400

.align 4
section_ptr: .word SECTION_QUEUE1
oam_ptr: .word OAM_QUEUE1
sect_status: .hword 0
cur_line: .hword 0
vblank_line: .byte 0xE1
cooldown: .byte 0
fb_border: .byte 0
brightness: .byte 0
queue_id: .byte 0
frame_done: .byte 0
oam_count: .byte 0

.align 4
vram_trans: .word 0
vram_fetch: .hword 0
oam_addr: .hword 0
vram_incl: .byte 0
vram_inch: .byte 0
oam_lsb: .byte 0
oph_low: .byte 0
opv_low: .byte 0
bg_old: .byte 0
m7_old: .byte 0
cg_lsb: .byte 0

.align 4
mpy: .word 0
ophct: .hword 0
opvct: .hword 0
coldata: .hword 0
vmadd: .hword 0
cgadd: .hword 0
vtime: .hword 0
stat78: .byte 0x1
nmitimen: .byte 0
rdnmi: .byte 0
timeup: .byte 0
hvbjoy: .byte 0
// Mirror BGMODE in padding. HVBJOY reads still access only the high byte.
m7_gate: .byte 0

.align 4
// Values that are saved for each frame section (0x40 bytes)
bghofs: .hword 0:4
bgvofs: .hword 0:4
bgnba: .hword 0
oamadd: .hword 0
m7hofs: .hword 0
m7vofs: .hword 0
m7a: .hword 0
m7b: .hword 0
m7c: .hword 0
m7d: .hword 0
m7x: .hword 0
m7y: .hword 0
wbgsel: .hword 0
sub_color: .hword 0
main_color: .hword 0
bgxsc: .byte 0:4
whx: .byte 0:4
obsel: .byte 0
m7sel: .byte 0
wobjsel: .byte 0
wbglog: .byte 0
wobjlog: .byte 0
cgwsel: .byte 0
cgadsub: .byte 0
ts: .byte 0
tm: .byte 0
tsw: .byte 0
tmw: .byte 0
bg_mode: .byte 0
stat_flags: .byte 0
split_line: .byte 0

.align 4
// Double-buffered addresses for queued frame data
pal_queues: .word PALETTE_QUEUE1, PALETTE_QUEUE2
hcomp_raw_pal_queues: .word HCOMP_RAW_PALETTE_QUEUE1, HCOMP_RAW_PALETTE_QUEUE2
oam_queues: .word OAM_QUEUE1, OAM_QUEUE2
dirty_queues: .word DIRTY_QUEUE1, DIRTY_QUEUE2
sect_queues: .word SECTION_QUEUE1, SECTION_QUEUE2
hcomp_cgram_base_queues: .word HCOMP_CGRAM_BASE_QUEUE1, HCOMP_CGRAM_BASE_QUEUE2
hcomp_cgram_sideband_queues: .word HCOMP_CGRAM_SIDEBAND_QUEUE1, HCOMP_CGRAM_SIDEBAND_QUEUE2
hcomp_cgram_event_queues: .word HCOMP_CGRAM_EVENT_QUEUE1, HCOMP_CGRAM_EVENT_QUEUE2
hcomp_cgram_event_ptr: .word HCOMP_CGRAM_EVENT_QUEUE1
hcomp_cgram_sideband_ptr: .word HCOMP_CGRAM_SIDEBAND_QUEUE1
hcomp_cgram_event_count: .hword 0
hcomp_cgram_event_overflow: .byte 0
.byte 0

.align 4
// Values that control the cooldown between frame sections (shift, minimum, increment)
section_vals: .word 0x000401, 0x010801, 0x021001, 0x000400, 0x000200, 0x000100

.align 4
vram_funcs: .word 0, vram_trans8, vram_trans9, vram_trans10 // VRAM address translation functions
vram_incrs: .byte 1, 32, 128, 128 // VRAM access address increments

.text
.set noreorder

.align 5
ppu_event:
    // Increment the line counter
    lhu s0, cur_line
    addi s0, s0, 1
    sh s0, cur_line

    // Check if a V-blank start or end event should occur
    lbu t0, vblank_line
    beq s0, t0, vblank_start
    addi t1, t0, -1
    beq s0, t1, pre_vblank
    li t0, 262
    beq s0, t0, vblank_end
    nop

vcount_check:
    // Check if a V-count IRQ event should occur
    lhu t0, vtime
    lhu s0, cur_line
    beq s0, t0, vcount_irq
    nop

run_line:
m7_latch:
    // Check V-blank and BGMODE bit 2 with one load. Ordinary
    // lines execute the same number of instructions as before.
    lhu t0, hvbjoy
    andi t0, t0, 0x8004
    bnez t0, m7_check
    nop
m7_latched:
    // Decrement the section cooldown if non-zero
    lhu t0, sect_status
    andi t1, t0, 0xFF
    sltu t1, zero, t1
    sub t0, t0, t1

    // Make a new section if dirty and increase the cooldown
    bne t0, 0x100, skip_section
    lui t2, %hi(frame_done)
    // A late forced blank can already have submitted this frame. Do not
    // append a marker to the handed queue or close an unstarted section.
    // HDMA still runs and the final section in rsp_frame is unaffected.
    lbu t1, %lo(frame_done)(t2)
    bnez t1, skip_section
    nop
    jal make_section
    lhu a0, %lo(cur_line)(t2)
    lbu t2, precision_set
    lui t1, %hi(cooldown)
    lbu t0, %lo(cooldown)(t1)
    addu t1, t1, t2
    lbu t1, %lo(section_vals + 3)(t1) // Increment
    lbu t2, section_vals + 1(t2) // Shift
    add t1, t1, t0
    sb t1, cooldown
    srl t0, t0, t2

skip_section:
    // Update the section status and trigger HDMA
    sh t0, sect_status
    jal trigger_hdma
    nop

next_line:
    // Offset all cycle counts for the next event
    li a0, 341 * 4
    add s5, s5, a0 // CPU
    add s3, s3, a0 // APU
    jal offset_timers
    add a3, a3, a0 // DSP

    // Don't let the CPU run if it's halted
    andi t0, s4, 0x200 // Halted
    beqz t0, cpu_execute
    nop
    li s5, 0
    j cpu_execute
    nop

m7_check:
    // Blank takes precedence over any outstanding Mode 7 state.
    andi t0, t0, 0x8000
    bnez t0, next_line
    nop
    j m7_capture
    nop

.align 5
pre_vblank:
    // Set the NMI flag slightly before V-blank to fake interrupt delay
    // This isn't accurate, but it fixes issues in games like Chrono Trigger
    li t0, 0x80
    sb t0, rdnmi
    b vcount_check
    nop

.align 5
vblank_start:
    // Set the V-blank flag
    lbu t0, hvbjoy
    ori t0, t0, 0x80
    sb t0, hvbjoy

    // Flush input state to registers every frame
    jal input_flush
    nop

    // Skip handling the frame if it was already done
    lbu t0, frame_done
    bnez t0, skip_frame
    nop
    jal rsp_frame
    nop
skip_frame:
    sb zero, frame_done

    // Reload the OAM address
    lhu t1, oamadd
    sll t0, t1, 1
    andi t0, t0, 0x3FE
    sh t0, oam_addr

    // Trigger an NMI if enabled
    lbu t0, nmitimen
    andi t0, t0, 0x80 // NMI enable
    beqz t0, vcount_check
    li a1, 0
    andi s4, s4, 0xFDFF // Unhalt CPU
    la ra, vcount_check
    j trigger_nmi
    nop

.align 5
vblank_end:
    // Clear the V-blank and NMI flags
    lbu t0, hvbjoy
    andi t0, t0, 0x7F
    sb t0, hvbjoy
    sb zero, rdnmi

    // Reset the frame status and start the first section
    lbu t0, precision_set
    lbu t0, section_vals + 2(t0) // Minimum
    sb t0, cooldown
    sh zero, sect_status
    sh zero, cur_line
    sw zero, m7_span
    sd zero, m7_affine // Also reset the adjacent H-flip interval
    la t0, stat_flags
    lbu t1, (t0)
    ori t1, t1, 0x40 // OAM dirty
    jal reload_hdma
    sb t1, (t0)

    // Start the typed CGRAM producer for this frame's queue slot.
    jal hcomp_cgram_begin_frame
    nop

    la ra, vcount_check
    li t0, 16 // Max OAM updates
    sb t0, oam_count
    j section_init
    nop

.align 5
vcount_irq:
    // Trigger a V-count IRQ if enabled
    lbu t0, nmitimen
    andi t0, t0, 0x30 // H/V-IRQ enable
    beqz t0, run_line
    andi t1, s4, 0x4 // IRQ disable
    bnez t1, run_line
    andi s4, s4, 0xFDFF // Unhalt CPU
    jal trigger_nmi
    li a1, 4

    // Set the V-count IRQ flag
    li t0, 0x80
    lui t1, %hi(timeup)
    j run_line
    sb t0, %lo(timeup)(t1)

make_section: // a0: line
    // Close this section before inspecting its bounds. A mode change may
    // conservatively end a run. Recheck the queued mode in the helper.
    lbu t0, bg_mode
    lw t1, section_ptr
    addi a0, a0, -1
    beq t0, 8, layer_guard
    sb a0, -1(t1)

section_init:
    // Check if OAM should be updated
    lbu t0, stat_flags
    andi t1, t0, 0x40
    beqz t1, oam_skip
    nop
    lbu t1, oam_count
    beqz t1, oam_full
    addi t1, t1, -1
    sb t1, oam_count

    // Make a new copy of OAM, so it can be updated mid-frame
    li t2, 0x220
    lw t1, oam_ptr
    la t0, oam
oam_loop:
    addi t2, t2, -8
    ld t3, (t0)
    addi t0, t0, 8
    sd t3, (t1)
    bnez t2, oam_loop
    addi t1, t1, 8
    sw t1, oam_ptr
    b oam_skip

oam_full:
    // Clear the OAM dirty flag if no more updates can fit
    andi t0, t0, 0xBF
    sb t0, stat_flags

oam_skip:
    // Copy values for the next frame section
    la t0, bghofs
    lw t1, section_ptr
    addi t2, t0, SECTION_SIZE
section_loop:
    ld t3, (t0)
    addi t0, t0, 8
    sd t3, (t1)
    bne t0, t2, section_loop
    addi t1, t1, 8
    sw t1, section_ptr

    // Append one typed section marker after every color event that precedes
    // this section. High16 carries lossless raw fixed-color RGBA5551 and
    // metadata bit15 distinguishes the marker from palette byte offsets.
    lhu t0, hcomp_cgram_event_count
    li t1, HCOMP_CGRAM_EVENT_CAPACITY
    bge t0, t1, hcomp_cgram_marker_overflow
    nop
    lhu t2, coldata
    andi t3, t2, 0x1F
    sll t3, t3, 11
    andi t1, t2, 0x3E0
    sll t1, t1, 1
    or t3, t3, t1
    andi t1, t2, 0x7C00
    srl t1, t1, 9
    or t3, t3, t1
    ori t3, t3, 0x1
    sll t3, t3, 16
    ori t3, t3, 0x8000
    lw t1, hcomp_cgram_event_ptr
    sw t3, 0(t1)
    addi t1, t1, 4
    sw t1, hcomp_cgram_event_ptr
    addi t0, t0, 1
    sh t0, hcomp_cgram_event_count
    b hcomp_cgram_marker_done
    nop

hcomp_cgram_marker_overflow:
    li t0, 1
    sb t0, hcomp_cgram_event_overflow

hcomp_cgram_marker_done:
    // Clear the OAM dirty flag for the next section
    la t1, stat_flags
    lbu t0, (t1)
    andi t0, t0, 0xBF
    jr ra
    sb t0, (t1)

.align 5
hcomp_cgram_begin_frame:
    // Select producer buffers with the existing section/OAM queue parity.
    // The raw shadow is now the handed frame's historical-base workspace,
    // not a frame-final diagnostic snapshot.
    lbu t0, queue_id
    lw t1, hcomp_cgram_base_queues(t0)
    lw t2, hcomp_cgram_event_queues(t0)
    lw t3, hcomp_cgram_sideband_queues(t0)
    lw t5, hcomp_raw_pal_queues(t0)
    sw t2, hcomp_cgram_event_ptr
    sw t3, hcomp_cgram_sideband_ptr
    sh zero, hcomp_cgram_event_count
    sb zero, hcomp_cgram_event_overflow

    // Snapshot all 256 live CGRAM words after VBlank writes as canonical
    // RGB555 and initialize the aligned 8-byte raw RGBA5551 workspace from
    // exactly the same historical base, including entry0/backdrop.
    la t0, cgram
    li t4, 0x200
hcomp_cgram_base_loop:
    lhu t3, 0(t0)
    addi t4, t4, -2
    andi t3, t3, 0x7FFF
    sh t3, 0(t1)

    andi t6, t3, 0x1F
    sll t6, t6, 11
    andi t7, t3, 0x3E0
    sll t7, t7, 1
    or t6, t6, t7
    andi t7, t3, 0x7C00
    srl t7, t7, 9
    or t6, t6, t7
    ori t6, t6, 0x1
    // Build four copies of the same RGBA5551 value. Use a 64-bit shift
    // even for the first pair to avoid sign-extending the red component.
    dsll t7, t6, 16
    or t6, t6, t7
    dsll32 t7, t6, 0
    or t6, t6, t7
    sd t6, 0(t5)

    addi t0, t0, 2
    addi t1, t1, 2
    bnez t4, hcomp_cgram_base_loop
    addi t5, t5, 8
    jr ra
    nop

// Check HALT immediately. Only on a miss, leave a short CPU-only interval
// between SP_STATUS reads while the RSP finishes the previous frame.
rsp_wait_retry:
    li t0, 64
1:
    bnez t0, 1b
    addiu t0, t0, -1
    b rsp_wait
    nop

.align 5
update_frame:
    // Mark the current frame section as dirty
    li t0, 0x1
    sb t0, sect_status
    jr ra
    nop

.align 5
update_window_frame:
    // Raster-sensitive state: mark dirty and clear the section countdown
    li t0, 0x100
    sh t0, sect_status
    jr ra
    nop

.align 5
update_fill:
    // Load the first fill color and both destinations
    lhu t1, coldata
    la t4, sub_color
    la t5, main_color

set_fill:
    // Space out the color's components and multiply with current brightness
    lbu t0, brightness
    andi t2, t1, 0x1F // R
    andi t3, t1, 0x3E0 // G
    sll t3, t3, 5
    or t2, t2, t3
    andi t3, t1, 0x7C00 // B
    sll t3, t3, 10
    or t2, t2, t3
    mult t2, t0
    mflo t1

    // Pack the components back together in N64 format
    andi t2, t1, 0x1F0 // R
    sll t2, t2, 7
    srl t1, t1, 14
    andi t3, t1, 0x1F // G
    sll t3, t3, 6
    or t2, t2, t3
    andi t3, t1, 0x7C00 // B
    srl t3, t3, 9
    or t2, t2, t3

    // Set the fill color and force a next-line section if changed.
    lhu t1, (t4)
    beq t1, t2, next_fill
    li t1, 0x100
    sh t2, (t4)
    sh t1, sect_status

next_fill:
    // Move to the next color until both are done
    beq t4, t5, end_fill
    move t4, t5
    lhu t1, cgram
    b set_fill
    nop
end_fill:
    jr ra
    nop

.align 5
rsp_frame:
#ifdef SODIUM64_REMOTE
    // Count an actual guest boundary before optional renderer skipping.
    // Remote durations expire here, not at VI or rendered frame cadence.
    lw t0, remote_guest_frames
    addiu t0, t0, 1
    sw t0, remote_guest_frames
    lw t0, remote_button_frames
    beqz t0, remote_guest_count_done
    nop
    addiu t0, t0, -1
    sw t0, remote_button_frames
    bnez t0, remote_guest_count_done
    nop
    sw zero, remote_buttons
    sh zero, joyxlh
remote_guest_count_done:
#endif
    // Make a final frame section and get alternating queue indices
    lbu t5, queue_id // Next
    lhu a0, cur_line
    move t4, ra
    jal make_section
    xori t6, t5, 4 // Current

    // Skip rendering frames based on the setting
    lbu t0, skipped_set
    srl t0, t0, 2
    lbu t1, skip_emulate
    bge t1, t0, skip_reset
    li t0, 0
    addi t0, t1, 1

skip_reset:
    // Update the skip counter and the section pointers if not skipped
    la t1, skip_emulate
    bnez t0, ignore_frame
    sb t0, (t1)
    jal fold_black_main
    nop
    sb t6, queue_id
    lw t0, sect_queues(t6)
    lw t1, oam_queues(t6)
    lui t3, %hi(section_ptr)
    lw a0, %lo(section_ptr)(t3)
    sw t0, %lo(section_ptr)(t3)
    sw t1, oam_ptr

    // Use the completed queue to select the palette conversion.
    lw v1, pal_queues(t5)
    jal prepare_palette
    addi v1, v1, 0x7F8
    li t6, 0x1FE

update_dpal:
    // Space out a color's components and multiply with current brightness
    lhu t1, cgram(t6)
    andi t2, t1, 0x1F // R
    andi t3, t1, 0x3E0 // G
    sll t3, t3, 5
    or t2, t2, t3
    andi t3, t1, 0x7C00 // B
    sll t3, t3, 10
    or t2, t2, t3
    mult t2, t0
    mflo t1

    // Pack the components back together in N64 format
    andi t2, t1, 0x1F0 // R
    sll t2, t2, 7
    srl t1, t1, 14
    andi t3, t1, 0x1F // G
    sll t3, t3, 6
    or t2, t2, t3
    andi t3, t1, 0x7C00 // B
    srl t3, t3, 9
    or t2, t2, t3
    ori t2, t2, 0x1 // A

    // Set a color in the palette queue and loop until finished
    sll t3, t2, 16
    or t2, t2, t3
    sw t2, 0(v1)
    sw t2, 4(v1)
    addi t6, t6, -2
    bnez t6, update_dpal
    addi v1, v1, -8

palette_ready:
    // Reset and copy the VRAM dirty table to the queue for the next frame
    la t0, vram_table
    lw t1, dirty_queues(t5)
    li t2, 0x400
dirty_loop:
    addi t2, t2, -8
    ld t3, (t0)
    sd zero, (t0)
    addi t0, t0, 8
    sd t3, (t1)
    bnez t2, dirty_loop
    addi t1, t1, 8

    // Inspect this frame before writeback. Return the VRAM base in t0
    // and carry the verified range in v1 across the flush and HALT wait.
    jal half_screen
    nop
    add t1, t0, 0xFFE0
vram_loop:
    cache 0x19, 0x00(t0)
    cache 0x19, 0x10(t0)
    bne t0, t1, vram_loop
    addi t0, t0, 0x20

rsp_wait:
    // Wait until the RSP is finished rendering
    lw t0, 0xA4040010 // SP_STATUS
    andi t0, t0, 0x1 // Halt
    beqz t0, rsp_wait_retry
    xori t6, t5, 0x4

    // Update the software-rendered UI
    lw a0, DMEM(FRAMEBUFFER)(t6)
    j half_install
    nop

menu_return:
    j m7_prepare
    nop
frame_mask:
    // Increment the frame counters with VI interrupts disabled
    sw t0, 0x000c(t1) // MI_MASK
    lbu t0, frame_count
    lbu t1, fps_emulate
    addi t0, t0, 1
    sb t0, frame_count
    lbu t2, skipped_set
    addi t1, t1, 1
    srl t2, t2, 2
    add t1, t1, t2
    sb t1, fps_emulate
    li t0, 0x80 // Set VI mask
    sw t0, 0xA430000C // MI_MASK

    // Update/reset values for the next frame
    lbu t0, layer_set
    lbu t1, fb_border
    jal submitted_height
    nop
    lw t3, sect_queues(t5)
    lw t7, oam_queues(t5)
    srl t0, t0, 2
    addi t1, t1, 8
    addi t2, t2, -1
    sw t0, DMEM(MASK_SEL)(t5)
    sw t1, DMEM(FB_OFFSET)(t5)
    sw t2, DMEM(FRAME_END)(t5)
    sw t3, DMEM(SECTION_PTR)(t5)
    sw t7, DMEM(OAM_PTR)(t5)

    // Get the address of the next of three framebuffers
    lw t0, DMEM(FRAMEBUFFER)(t6)
    li t1, FRAMEBUFFER2 - FRAMEBUFFER1
    add t0, t0, t1
    li t1, MODE7_TEXTURE
    bne t0, t1, set_buffer
    nop
    li t0, FRAMEBUFFER1
set_buffer:
    sw t0, DMEM(FRAMEBUFFER)(t5)

    // Publish the handed frame's typed event-stream base while the RSP is
    // halted. The future consumer will advance its private EA0 cursor.
    lw t0, hcomp_cgram_event_queues(t5)
    sw t0, DMEM(HCOMP_CGRAM_EVENT_CURSOR)

    // Provide an address and set the semaphore for copying VRAM
    la t0, UNCACHED(vram)
    sw t0, DMEM(VRAM_ADDRS + 4)
    lw t0, 0xA404001C

frame_wait:
    // Wait for a framebuffer to be available
    lbu t0, frame_count
    beq t0, 2, frame_wait

    // Unhalt the RSP so it can render the next frame
    li t0, 0x1 // Clear halt
    lui t1, 0xA404
    jr t4
    sw t0, 0x0010(t1) // SP_STATUS

ignore_frame:
    // Reset the section pointers and reuse them for the next frame
    lw t0, sect_queues(t5)
    lw t1, oam_queues(t5)
    sw t0, section_ptr
    sw t1, oam_ptr
    // An unsubmitted frame cannot carry its VRAM invalidations forward.
    lui t0, %hi(m7_cached)
    jr t4
    sw zero, %lo(m7_cached)(t0)

.align 5
vram_trans8: // t0: address, t6: return - t1: output
    // Perform 8-bit translation on a VRAM address
    andi t2, t0, 0x7F00
    sll t3, t0, 3
    andi t3, t3, 0xF8
    or t2, t2, t3
    srl t3, t0, 5
    andi t3, t3, 0x7
    or t1, t2, t3
    jr t6
    sll t1, t1, 1

.align 5
vram_trans9: // t0: address, t6: return - t1: output
    // Perform 9-bit translation on a VRAM address
    andi t2, t0, 0x7E00
    sll t3, t0, 3
    andi t3, t3, 0x1F8
    or t2, t2, t3
    srl t3, t0, 6
    andi t3, t3, 0x7
    or t1, t2, t3
    jr t6
    sll t1, t1, 1

.align 5
vram_trans10: // t0: address, t6: return - t1: output
    // Perform 10-bit translation on a VRAM address
    andi t2, t0, 0x7C00
    sll t3, t0, 3
    andi t3, t3, 0x3F8
    or t2, t2, t3
    srl t3, t0, 7
    andi t3, t3, 0x7
    or t1, t2, t3
    jr t6
    sll t1, t1, 1

.align 5
read_mpyl: // v0: value
    // Read the low byte of the signed multiply result
    lbu v0, mpy + 3
    jr ra
    nop

.align 5
read_mpym: // v0: value
    // Read the middle byte of the signed multiply result
    lbu v0, mpy + 2
    jr ra
    nop

.align 5
read_mpyh: // v0: value
    // Read the high byte of the signed multiply result
    lbu v0, mpy + 1
    jr ra
    nop

.align 5
read_slhv: // a0: address - v0: value
    // Latch the vertical counter
    lhu t0, cur_line
    sh t0, opvct

    // Latch the horizontal counter based on cycles until next line
    li t0, 341
    srl t1, s5, 2
    sub t0, t0, t1
    sh t0, ophct

    // Set the latch flag and return approximate open bus
    lbu t0, stat78
    ori t0, t0, 0x40
    sb t0, stat78
    jr ra
    srl v0, a0, 8

.align 5
read_rdvraml: // v0: value
    // Read the low byte of the prefetched VRAM data
    lbu v0, vram_fetch + 1
    lbu t2, vram_incl
    beqz t2, vraml_end
    nop

    // Prefetch a new 16-bit value before increment
    lhu t0, vmadd
    lw t3, vram_trans
    sll t1, t0, 1
    bnez t3, vraml_trans
    nop
vraml_ret:
    lhu t1, vram(t1)
    sh t1, vram_fetch

    // Increment the VRAM address
    add t0, t0, t2
    andi t0, t0, 0x7FFF
    sh t0, vmadd
vraml_end:
    jr ra
    nop

vraml_trans:
    // Call the VRAM address translation function if it's set
    la t6, vraml_ret
    jr t3
    nop

.align 5
read_rdvramh: // v0: value
    // Read the low byte of the prefetched VRAM data
    lbu v0, vram_fetch
    lbu t2, vram_inch
    beqz t2, vramh_end
    nop

    // Prefetch a new 16-bit value before increment
    lhu t0, vmadd
    lw t3, vram_trans
    bnez t3, vramh_trans
    sll t1, t0, 1
vramh_ret:
    lhu t1, vram(t1)
    sh t1, vram_fetch

    // Increment the VRAM address
    add t0, t0, t2
    andi t0, t0, 0x7FFF
    sh t0, vmadd
vramh_end:
    jr ra
    nop

vramh_trans:
    // Call the VRAM address translation function if it's set
    la t6, vramh_ret
    jr t3
    nop

.align 5
read_ophct: // v0: value
    // Read from the OPHCT register's low or high byte
    lhu v0, ophct
    lbu t0, oph_low
    beqz t0, oph_toggle
    nop
    srl v0, v0, 8

oph_toggle:
    // Toggle which byte to read next
    xori t0, t0, 0x1
    sb t0, oph_low
    jr ra
    andi v0, v0, 0xFF

.align 5
read_opvct: // v0: value
    // Read from the OPVCT register's low or high byte
    lhu v0, opvct
    lbu t0, opv_low
    beqz t0, opv_toggle
    nop
    srl v0, v0, 8

opv_toggle:
    // Toggle which byte to read next
    xori t0, t0, 0x1
    sb t0, opv_low
    jr ra
    andi v0, v0, 0xFF

.align 5
read_stat78: // v0: value
    // Read from the STAT78 register and reset the latch flag
    lbu v0, stat78
    andi t0, v0, 0xBF
    sb t0, stat78

    // Reset the latched counter byte toggles
    sb zero, oph_low
    sb zero, opv_low
    jr ra
    nop

.align 5
read_rdnmi: // v0: value
    // Read from the RDNMI register, resetting its flag
    lbu v0, rdnmi
    sb zero, rdnmi
    jr ra
    nop

.align 5
read_timeup: // v0: value
    // Read from the TIMEUP register, resetting its flag
    lbu v0, timeup
    sb zero, timeup
    jr ra
    nop

.align 5
read_hvbjoy: // v0: value
    // Read from the HVBJOY register with H-blank based on cycles until next line
    lbu v0, hvbjoy
    slti t0, s5, (341 - 274) * 4
    sll t0, t0, 6
    jr ra
    or v0, v0, t0

.align 5
write_inidisp: // a1: value
    // Set the force blank bit and update the frame if changed
    lbu t1, stat_flags
    andi t0, a1, 0x80
    andi t2, t1, 0x80
    beq t2, t0, set_bright
    xori t1, t1, 0x80
    sb t1, stat_flags
    li t1, 0x100
    sh t1, sect_status

    // Some games use mid-frame events to achieve a longer V-blank period
    // If force blank is set after a certain line, handle the frame now
    beqz t0, set_bright
    nop
    lbu t1, hvbjoy
    andi t1, t1, 0x80
    bnez t1, set_bright
    li t2, 210
    lhu t1, cur_line
    ble t1, t2, set_bright
    nop
    lbu t1, frame_done
    bnez t1, set_bright
    nop
    sb t0, frame_done
    b rsp_frame

set_bright:
    // Set the master brightness coefficient (0 or INIDISP[3:0]+1).
    andi t0, a1, 0xF
    sgtu t1, t0, zero
    add t0, t0, t1

    // Brightness is raster-sensitive. Only a real coefficient change forces
    // the next-line section boundary; no H-COMP metadata is packed here.
    lbu t2, brightness
    beq t2, t0, bright_store_done
    nop
    sb t0, brightness
    li t2, 0x100
    sh t2, sect_status

bright_store_done:
    j update_fill
    nop

.align 5
write_obsel: // a1: value
    // Write to the OBSEL register and update the frame if changed
    la t1, obsel
    lbu t0, (t1)
    bne t0, a1, update_frame
    sb a1, (t1)
    jr ra
    nop

.align 5
write_oamaddl: // a1: value
    // Set the low byte of the OAM address reload
    lhu t2, oamadd
    andi t1, a1, 0xFF
    andi t0, t2, 0x8100
    or t1, t1, t0
    sh t1, oamadd

    // Reload the OAM address and update the frame if changed
    sll t0, t1, 1
    andi t0, t0, 0x3FE
    sh t0, oam_addr
    bne t2, t1, update_frame
    nop
    jr ra
    nop

.align 5
write_oamaddh: // a1: value
    // Set the high bits of the OAM address reload
    lhu t2, oamadd
    sll t1, a1, 8
    andi t1, t1, 0x8100
    andi t0, t2, 0xFF
    or t1, t1, t0
    sh t1, oamadd

    // Reload the OAM address and update the frame if changed
    sll t0, t1, 1
    andi t0, t0, 0x3FE
    sh t0, oam_addr
    bne t2, t1, update_frame
    nop
    jr ra
    nop

.align 5
write_oamdata: // a1: value
    // Mark OAM as dirty
    lbu t0, stat_flags
    ori t0, t0, 0x40
    sb t0, stat_flags

    // Increment the OAM address, wrapping around on overflow
    lhu t0, oam_addr
    blt t0, 0x220, no_wrap
    nop
    addi t0, t0, -0x220
no_wrap:
    addi t1, t0, 1
    sh t1, oam_addr

    // Check if writing to the last 32 bytes, otherwise check for first/second access
    andi t1, t0, 0x200
    bnez t1, oam_end
    andi t1, t0, 0x1
    bnez t1, oam_high
    nop

    // Save the low byte on first access
    sb a1, oam_lsb
    jr ra
    nop

oam_high:
    // Form a 16-bit value with the low byte and store it in OAM
    andi t0, t0, 0x3FE
    lbu t1, oam_lsb
    sll t2, a1, 8
    or t3, t1, t2
    sh t3, oam(t0)
    jr ra
    nop

oam_end:
    // Store an 8-bit value in the last 32 bytes of OAM
    sb a1, oam(t0)
    jr ra
    nop

.align 5
write_bgmode: // a1: value
    // Set the BG screen mode from 0 to 7
    lbu t1, bg_mode
    andi t0, a1, 0xF
    beq t0, 0x9, high_prio
    andi t0, a1, 0xF7

set_mode:
    // Update the frame if changed
    .set push
    .set noat
    lui $1, %hi(bg_mode)
    sb t0, %lo(bg_mode)($1)
    sb t0, %lo(m7_gate)($1)
    .set pop
    bne t1, t0, update_window_frame
    nop
    jr ra

high_prio:
    // Set a special mode when mode 1 is set with the BG3 priority bit
    andi t0, a1, 0xF0
    b set_mode
    ori t0, t0, 8

.align 5
write_bg1sc: // a1: value
    // Write to the BG1SC register and update the frame if changed
    la t1, bgxsc + 0
    lbu t0, (t1)
    bne t0, a1, update_frame
    sb a1, (t1)
    jr ra
    nop

.align 5
write_bg2sc: // a1: value
    // Write to the BG2SC register and update the frame if changed
    la t1, bgxsc + 1
    lbu t0, (t1)
    bne t0, a1, update_frame
    sb a1, (t1)
    jr ra
    nop

.align 5
write_bg3sc: // a1: value
    // Write to the BG3SC register and update the frame if changed
    la t1, bgxsc + 2
    lbu t0, (t1)
    bne t0, a1, update_frame
    sb a1, (t1)
    jr ra
    nop

.align 5
write_bg4sc: // a1: value
    // Write to the BG4SC register and update the frame if changed
    la t1, bgxsc + 3
    lbu t0, (t1)
    bne t0, a1, update_frame
    sb a1, (t1)
    jr ra
    nop

.align 5
write_bg12nba: // a1: value
    // Set the low byte of the combined BGNBA register and update the frame if changed
    la t1, bgnba + 1
    lbu t0, (t1)
    bne t0, a1, update_frame
    sb a1, (t1)
    jr ra
    nop

.align 5
write_bg34nba: // a1: value
    // Set the high byte of the combined BGNBA register and update the frame if changed
    la t1, bgnba + 0
    lbu t0, (t1)
    bne t0, a1, update_frame
    sb a1, (t1)
    jr ra
    nop

.align 5
write_bg1hofs: // a1: value
    // Update BG1HOFS in DMEM with a 10-bit value from the old and new bytes
    lbu t0, bg_old
    andi t1, a1, 0x3
    sll t1, t1, 8
    or t0, t0, t1
    sb a1, bg_old
    sh t0, bghofs + 0

    // Update M7HOFS with a 13-bit value from the old and new bytes
    lbu t0, m7_old
    sll t1, a1, 8
    or t0, t0, t1
    sb a1, m7_old
    sll t0, t0, 19
    sra t0, t0, 19
    sh t0, m7hofs
    j update_frame
    nop

.align 5
write_bg1vofs: // a1: value
    // Update BG1VOFS in DMEM with a 10-bit value from the old and new bytes
    lbu t0, bg_old
    andi t1, a1, 0x3
    sll t1, t1, 8
    or t0, t0, t1
    sb a1, bg_old
    sh t0, bgvofs + 0

    // Update M7VOFS with a 13-bit value from the old and new bytes
    lbu t0, m7_old
    sll t1, a1, 8
    or t0, t0, t1
    sb a1, m7_old
    sll t0, t0, 19
    sra t0, t0, 19
    sh t0, m7vofs
    j update_frame
    nop

.align 5
write_bg2hofs: // a1: value
    // Update BG2HOFS in DMEM with a 10-bit value from the old and new bytes
    lbu t0, bg_old
    andi t1, a1, 0x3
    sll t1, t1, 8
    or t0, t0, t1
    sb a1, bg_old
    sh t0, bghofs + 2
    j update_frame
    nop

.align 5
write_bg2vofs: // a1: value
    // Update BG2VOFS in DMEM with a 10-bit value from the old and new bytes
    lbu t0, bg_old
    andi t1, a1, 0x3
    sll t1, t1, 8
    or t0, t0, t1
    sb a1, bg_old
    sh t0, bgvofs + 2
    j update_frame
    nop

.align 5
write_bg3hofs: // a1: value
    // Update BG3HOFS in DMEM with a 10-bit value from the old and new bytes
    lbu t0, bg_old
    andi t1, a1, 0x3
    sll t1, t1, 8
    or t0, t0, t1
    sb a1, bg_old
    sh t0, bghofs + 4
    j update_frame
    nop

.align 5
write_bg3vofs: // a1: value
    // Update BG3VOFS in DMEM with a 10-bit value from the old and new bytes
    lbu t0, bg_old
    andi t1, a1, 0x3
    sll t1, t1, 8
    or t0, t0, t1
    sb a1, bg_old
    sh t0, bgvofs + 4
    j update_frame
    nop

.align 5
write_bg4hofs: // a1: value
    // Update BG4HOFS in DMEM with a 10-bit value from the old and new bytes
    lbu t0, bg_old
    andi t1, a1, 0x3
    sll t1, t1, 8
    or t0, t0, t1
    sb a1, bg_old
    sh t0, bghofs + 6
    j update_frame
    nop

.align 5
write_bg4vofs: // a1: value
    // Update BG4VOFS in DMEM with a 10-bit value from the old and new bytes
    lbu t0, bg_old
    andi t1, a1, 0x3
    sll t1, t1, 8
    or t0, t0, t1
    sb a1, bg_old
    sh t0, bgvofs + 6
    j update_frame
    nop

.align 5
write_vmain: // a1: value
    // Set the VRAM address translation function
    andi t0, a1, 0xC
    lw t0, vram_funcs(t0)
    sw t0, vram_trans

    // Get the VRAM increment and check if it applies to high or low access
    andi t0, a1, 0x3
    lbu t0, vram_incrs(t0)
    andi t1, a1, 0x80
    bnez t1, vmain_high
    nop

    // Set the VRAM increment for low access
    sb t0, vram_incl
    sb zero, vram_inch
    jr ra
    nop

vmain_high:
    // Set the VRAM increment for high access
    sb zero, vram_incl
    sb t0, vram_inch
    jr ra
    nop

.align 5
write_vmaddl: // a1: value
    // Set the low byte of the VRAM address
    sb a1, vmadd + 1
    b vmadd_prefetch
    nop

write_vmaddh: // a1: value
    // Set the high byte of the VRAM address
    andi t0, a1, 0x7F
    sb t0, vmadd

vmadd_prefetch:
    // Prefetch a 16-bit value for reading
    lhu t0, vmadd
    lw t3, vram_trans
    bnez t3, vmadd_trans
    sll t1, t0, 1
vmadd_ret:
    lhu t0, vram(t1)
    sh t0, vram_fetch
    jr ra
    nop

vmadd_trans:
    // Call the VRAM address translation function if it's set
    la t6, vmadd_ret
    jr t3
    nop

.align 5
write_vmdatal: // a1: value
    // Wait for the RSP semaphore to ensure VRAM copying is done
    lui t1, 0xA404
    lw t0, 0x001C(t1)
    bnez t0, write_vmdatal
    nop
    sw zero, 0x001C(t1)

    // Write to the low VRAM byte at the current address
    lhu t0, vmadd
    lw t3, vram_trans
    bnez t3, datal_trans
    sll t1, t0, 1
datal_ret:
    sb a1, vram + 1(t1)

    // Set each layer's dirty bit for the modified VRAM block
    srl t1, t1, 6
    li t2, 0x1F
    sb t2, vram_table(t1)

    // Increment the VRAM address
    lbu t1, vram_incl
    add t0, t0, t1
    andi t0, t0, 0x7FFF
    sh t0, vmadd
    jr ra
    nop

datal_trans:
    // Call the VRAM address translation function if it's set
    la t6, datal_ret
    jr t3
    nop

.align 5
write_vmdatah: // a1: value
    // Wait for the RSP semaphore to ensure VRAM copying is done
    lui t1, 0xA404
    lw t0, 0x001C(t1)
    bnez t0, write_vmdatah
    nop
    sw zero, 0x001C(t1)

    // Write to the high VRAM byte at the current address
    lhu t0, vmadd
    lw t3, vram_trans
    bnez t3, datah_trans
    sll t1, t0, 1
datah_ret:
    sb a1, vram(t1)

    // Set each layer's dirty bit for the modified VRAM block
    srl t1, t1, 6
    li t2, 0x1F
    sb t2, vram_table(t1)

    // Increment the VRAM address
    lbu t1, vram_inch
    add t0, t0, t1
    andi t0, t0, 0x7FFF
    sh t0, vmadd
    jr ra
    nop

datah_trans:
    // Call the VRAM address translation function if it's set
    la t6, datah_ret
    jr t3
    nop

.align 5
write_m7sel: // a1: value
    // Write to the M7SEL register and update the frame if changed
    la t1, m7sel
    lbu t0, (t1)
    bne t0, a1, update_frame
    sb a1, (t1)
    jr ra
    nop

.align 5
write_m7a: // a1: value
    // Update M7A with a 16-bit value from the old and new bytes
    lbu t0, m7_old
    sll t1, a1, 8
    or t0, t0, t1
    sb a1, m7_old
    sh t0, m7a

    // Update the signed multiply result
    lh t0, m7a
    lb t1, m7b
    mult t0, t1
    mflo t0
    sw t0, mpy
    j update_frame
    nop

.align 5
write_m7b: // a1: value
    // Update M7B with a 16-bit value from the old and new bytes
    lbu t0, m7_old
    sll t1, a1, 8
    or t0, t0, t1
    sb a1, m7_old
    sh t0, m7b

    // Update the signed multiply result
    lh t0, m7a
    lb t1, m7b
    mult t0, t1
    mflo t0
    sw t0, mpy
    j update_frame
    nop

.align 5
write_m7c: // a1: value
    // Update M7C with a 16-bit value from the old and new bytes
    lbu t0, m7_old
    sll t1, a1, 8
    or t0, t0, t1
    sb a1, m7_old
    sh t0, m7c
    j update_frame
    nop

.align 5
write_m7d: // a1: value
    // Update M7D with a 16-bit value from the old and new bytes
    lbu t0, m7_old
    sll t1, a1, 8
    or t0, t0, t1
    sb a1, m7_old
    sh t0, m7d
    j update_frame
    nop

.align 5
write_m7x: // a1: value
    // Update M7X with a 13-bit value from the old and new bytes
    lbu t0, m7_old
    sll t1, a1, 8
    or t0, t0, t1
    sb a1, m7_old
    sll t0, t0, 19
    sra t0, t0, 19
    sh t0, m7x
    j update_frame
    nop

.align 5
write_m7y: // a1: value
    // Update M7Y with a 13-bit value from the old and new bytes
    lbu t0, m7_old
    sll t1, a1, 8
    or t0, t0, t1
    sb a1, m7_old
    sll t0, t0, 19
    sra t0, t0, 19
    sh t0, m7y
    j update_frame
    nop

.align 5
write_cgadd: // a1: value
    // Set the palette address, resetting to first access
    sll t0, a1, 1
    sh t0, cgadd
    jr ra
    nop

.align 5
write_cgdata: // a1: value
    // Increment the palette address and check bit 0 for first/second access
    lhu t0, cgadd
    addi t1, t0, 1
    sh t1, cgadd
    andi t1, t0, 0x1
    bnez t1, cg_high
    nop

    // Save the low byte on first access
    sb a1, cg_lsb
    jr ra
    nop

cg_high:
    // Form a 16-bit value with the low byte and write it to CGRAM
    andi t0, t0, 0x1FE
    lbu t1, cg_lsb
    sll t2, a1, 8
    or t1, t1, t2
    lhu t2, cgram(t0)
    sh t1, cgram(t0)

    // An identical raw color leaves the current palette epoch intact.
    beq t2, t1, cg_epoch_done
    nop

    // VBlank writes fold into the next frame's base snapshot. During the
    // active frame, append each changed color before sectioning.
    lbu t2, hvbjoy
    andi t2, t2, 0x80
    bnez t2, cg_epoch_done
    nop
    // A late force-blank may have already handed this frame to the RSP before
    // HVBJOY enters VBlank. Treat that tail exactly like VBlank: its palette
    // writes belong to the next frame's base snapshot, not the closed slot.
    lbu t2, frame_done
    bnez t2, cg_epoch_done
    nop

    lhu t2, hcomp_cgram_event_count
    li t3, HCOMP_CGRAM_EVENT_CAPACITY
    bge t2, t3, cg_epoch_overflow
    nop

    // Typed 4-byte color record: high16 is lossless raw RGBA5551; low16 is
    // the destination byte offset (CGRAM index * 8) in the raw shadow.
    andi t3, t1, 0x1F
    sll t3, t3, 11
    andi t4, t1, 0x3E0
    sll t4, t4, 1
    or t3, t3, t4
    andi t4, t1, 0x7C00
    srl t4, t4, 9
    or t3, t3, t4
    ori t3, t3, 0x1
    sll t3, t3, 16
    sll t4, t0, 2
    or t3, t3, t4
    lw t4, hcomp_cgram_event_ptr
    sw t3, 0(t4)
    addi t4, t4, 4
    sw t4, hcomp_cgram_event_ptr
    addi t2, t2, 1
    sh t2, hcomp_cgram_event_count

    // Palette history now exists, so a next-line section can safely refer to
    // the new typed stream state instead of coalescing the change later.
    li t3, 0x100
    sh t3, sect_status
    b cg_epoch_done
    nop

cg_epoch_overflow:
    // Hardware-bound proof says this is unreachable; fail safe without writing
    // beyond the reserved queue and leave a diagnostic byte for validation.
    li t2, 1
    sb t2, hcomp_cgram_event_overflow
    li t2, 0x100
    sh t2, sect_status

cg_epoch_done:
    beqz t0, update_fill
    nop
    jr ra
    nop

.align 5
write_w12sel: // a1: value
    // Set the low byte of the combined WBGSEL register and update the frame if changed
    la t1, wbgsel + 1
    lbu t0, (t1)
    bne t0, a1, update_window_frame
    sb a1, (t1)
    jr ra
    nop

.align 5
write_w34sel: // a1: value
    // Set the high byte of the combined WBGSEL register and update the frame if changed
    la t1, wbgsel + 0
    lbu t0, (t1)
    bne t0, a1, update_window_frame
    sb a1, (t1)
    jr ra
    nop

.align 5
write_wobjsel: // a1: value
    // Write to the WOBJSEL register and update the frame if changed
    la t1, wobjsel
    lbu t0, (t1)
    bne t0, a1, update_window_frame
    sb a1, (t1)
    jr ra
    nop

.align 5
write_wh0: // a1: value
    // Write to the WH0 register and update the frame if changed
    la t1, whx + 0
    lbu t0, (t1)
    bne t0, a1, update_window_frame
    sb a1, (t1)
    jr ra
    nop

.align 5
write_wh1: // a1: value
    // Write to the WH1 register and update the frame if changed
    la t1, whx + 1
    lbu t0, (t1)
    bne t0, a1, update_window_frame
    sb a1, (t1)
    jr ra
    nop

.align 5
write_wh2: // a1: value
    // Write to the WH2 register and update the frame if changed
    la t1, whx + 2
    lbu t0, (t1)
    bne t0, a1, update_window_frame
    sb a1, (t1)
    jr ra
    nop

.align 5
write_wh3: // a1: value
    // Write to the WH3 register and update the frame if changed
    la t1, whx + 3
    lbu t0, (t1)
    bne t0, a1, update_window_frame
    sb a1, (t1)
    jr ra
    nop

.align 5
write_wbglog: // a1: value
    // Write to the WBGLOG register and update the frame if changed
    la t1, wbglog
    lbu t0, (t1)
    bne t0, a1, update_window_frame
    sb a1, (t1)
    jr ra
    nop

.align 5
write_wobjlog: // a1: value
    // Write to the WOBJLOG register and update the frame if changed
    la t1, wobjlog
    lbu t0, (t1)
    bne t0, a1, update_window_frame
    sb a1, (t1)
    jr ra
    nop

.align 5
write_tm: // a1: value
    // Write to the TM register and update the frame if changed
    la t1, tm
    lbu t0, (t1)
    bne t0, a1, update_window_frame
    sb a1, (t1)
    jr ra
    nop

.align 5
write_ts: // a1: value
    // Write to the TS register and update the frame if changed
    la t1, ts
    lbu t0, (t1)
    bne t0, a1, update_window_frame
    sb a1, (t1)
    jr ra
    nop

.align 5
write_tmw: // a1: value
    // Write to the TMW register and update the frame if changed
    la t1, tmw
    lbu t0, (t1)
    bne t0, a1, update_window_frame
    sb a1, (t1)
    jr ra
    nop

.align 5
write_tsw: // a1: value
    // Write to the TSW register and update the frame if changed
    la t1, tsw
    lbu t0, (t1)
    bne t0, a1, update_window_frame
    sb a1, (t1)
    jr ra
    nop

.align 5
write_cgwsel: // a1: value
    // Write to the CGWSEL register and update the frame if changed
    la t1, cgwsel
    lbu t0, (t1)
    bne t0, a1, update_window_frame
    sb a1, (t1)
    jr ra
    nop

.align 5
write_cgadsub: // a1: value
    // Write to the CGADSUB register and update the frame if changed
    la t1, cgadsub
    lbu t0, (t1)
    bne t0, a1, update_window_frame
    sb a1, (t1)
    jr ra
    nop

.align 5
write_coldata: // a1: value
    // Prepare to update the sub screen background color
    lhu t0, coldata
    andi t1, a1, 0x1F // Intensity
    li t2, 0x1F // Mask
    li t3, 3 // Count

next_channel:
    // Update a channel's intensity if its bit is set
    sll t4, a1, t3
    andi t4, t4, 0x100
    beqz t4, skip_channel
    not t4, t2
    and t0, t0, t4
    or t0, t0, t1

skip_channel:
    // Move to the next of the RGB channels
    sll t1, t1, 5
    addi t3, t3, -1
    bnez t3, next_channel
    sll t2, t2, 5
    sh t0, coldata
    j update_fill
    nop

.align 5
write_setini: // a1: value
    // Set an 8-pixel border if 224-line mode is set
    // TODO: use the rest of the bits
    andi t0, a1, 0x4
    sll t0, t0, 1
    xori t0, t0, 0x8
    sb t0, fb_border

    // Set the line to trigger V-blank on based on border
    li t1, 240
    beqz t0, no_border
    nop
    addi t1, t1, -15
no_border:
    sb t1, vblank_line
    jr ra
    nop

.align 5
write_nmitimen: // a1: value
    // Write to the NMITIMEN register
    sb a1, nmitimen
    jr ra
    nop

.align 5
write_vtimel: // a1: value
    // Write the low byte of the V-count timer value
    sb a1, vtime + 1
    jr ra
    nop

.align 5
write_vtimeh: // a1: value
    // Write the high bit of the V-count timer value
    andi t0, a1, 0x1
    sb t0, vtime
    jr ra
    nop


#include "scale_rows.inc"

// Keep the row test outside the scanline and register handlers.
.pushsection .text.layer_guard, "ax", @progbits
.align 4
layer_guard:
    // Both RSP overlays bind one frame TLUT before next_section. CGRAM
    // writes still replay into the separate raw shadow at every section,
    // including deferred ones. Keep every backdrop fill in order. If layers
    // start sampling per-section palettes, split runs at those changes.
    addiu t1, t1, -SECTION_SIZE
    lbu t0, queue_id
    lw t2, sect_queues(t0)
    addiu t2, t2, 2 * SECTION_SIZE
    sltu t2, t1, t2
    bnez t2, section_init
    lbu t2, 61(t1) // BG_MODE
    // write_bgmode maps Mode 1 with high BG3 priority to index 8.
    bne t2, 8, section_init
    lbu t2, 62(t1) // STAT_FLAGS: no forced blank or new OAM
    bnez t2, section_init
    lbu t2, 56(t1) // CGADSUB: no backdrop math
    andi t2, t2, 0x20
    bnez t2, section_init
    lbu t2, 59(t1) // no layer windows
    bnez t2, section_init
    lbu t2, 60(t1)
    bnez t2, section_init
    lbu t2, -1(t1)
    sltu t3, t2, a0
    beqz t3, section_init
    lbu t3, -1 - SECTION_SIZE(t1)
    // Encode a distance in scanlines, not a count of sections. Reject
    // empty or reversed bounds and never carry into the control bits.
    subu t0, t2, t3
    addiu t3, t0, -1
    sltiu t3, t3, 31
    beqz t3, section_init
    lbu t2, -2(t1)
    addu t0, t0, t2
    sltiu t2, t0, 32 // rejects previous control flags as well
    beqz t2, section_init
    nop
    lbu t2, hcomp_cgram_event_overflow
    bnez t2, section_init
    nop

    // Exact comparison of all 62 state bytes except MAIN_COLOR at 40..41.
    .irp offset, 0,8,16,24,32,40,48
        ld t2, \offset(t1)
        ld t3, \offset - SECTION_SIZE(t1)
        .if \offset == 40
            dsll t2, t2, 16
            dsll t3, t3, 16
        .endif
        bne t2, t3, section_init
        nop
    .endr
    lw t2, 56(t1)
    lw t3, 56 - SECTION_SIZE(t1)
    bne t2, t3, section_init
    lhu t2, 60(t1)
    lhu t3, 60 - SECTION_SIZE(t1)
    bne t2, t3, section_init
    lbu t2, -2(t1)
    ori t3, t2, 0x20
    sb t3, -2(t1)
    sb t0, 62(t1)
    b section_init
    nop
.popsection

// The two screens normally share a draw list. For full addition onto a
// black main screen, BG2 already is the result wherever OBJ is absent.
// Suppress the occluding BG1 only in the last completed section, after
// proving its entire map black or transparent. Never change live PPU state.
// t5 selects the submitted queue. Preserve t4 (return), t5 and t6.
.pushsection .text.fold_black_main, "ax", @progbits
.align 4
fold_black_main:
    // make_section opened one extra descriptor after closing the picture.
    lw t2, section_ptr
    lw t3, sect_queues(t5)
    addiu t2, t2, -2*SECTION_SIZE
    sltu t0, t2, t3
    bnez t0, fold_return
    nop
    lw t0, 56(t2) // CGADSUB, TS, TM, TSW
    li t7, 0x21021300 // Add BG2 to BG1 and backdrop, leave OBJ alone
    bne t0, t7, fold_return
    lbu t0, 55(t2) // CGWSEL
    bne t0, 2, fold_return
    lhu t0, 60(t2) // TMW off, Mode 1, 8x8 tiles
    bne t0, 1, fold_return
    lbu t0, 63(t2)
    bne t0, 224, fold_return
    nop
    lbu t0, layer_set
    bnez t0, fold_return
    nop
    lbu t0, vblank_line
    bne t0, 225, fold_return
    lhu t0, 38(t2)
    bnez t0, fold_return
    lhu t0, 40(t2)
    bnez t0, fold_return
    lbu t0, 52(t2)
    andi t0, t0, 0xf0
    bnez t0, fold_return
    lbu t0, 42(t2) // BG1SC, one 32x32 map
    andi t0, t0, 3
    bnez t0, fold_return
    lbu t0, 62(t2)
    bnez t0, fold_return
    lbu t0, 62(t3)
    bne t0, 0x40, fold_return
    lbu t0, 50(t3)
    lbu t7, 50(t2)
    bne t0, t7, fold_return
    andi t0, t0, 0xe0
    bnez t0, fold_return
    nop
    // Require exactly one OAM snapshot, taken at the start of the frame.
    lw t3, oam_queues(t5)
    lw t0, oam_ptr
    addiu t3, t3, 0x220
    bne t0, t3, fold_return
    nop

    // Only palettes 1..7 may contribute BG1 pixels. Reject color early.
    la t3, cgram+32
    addiu a0, t3, 224
    dli t1, 0x7fff7fff7fff7fff
fold_pal:
    ld t0, 0(t3)
    addiu t3, t3, 8
    and t0, t0, t1
    bnez t0, fold_return
    nop
    bne t3, a0, fold_pal
    nop

    // An 8/16 sprite can wrap into the top starting at y=241.
    lw t3, oam_queues(t5)
    addiu a0, t3, 512
fold_obj:
    lw t0, 0(t3)
    addiu t3, t3, 4
    andi t7, t0, 0x3000
    beq t7, 0x3000, fold_next
    srl t0, t0, 24
    addiu t0, t0, -224
    sltiu t0, t0, 17
    beqz t0, fold_return
    nop
fold_next:
    bne t3, a0, fold_obj
    nop
    // Palette 0 can only be referenced by an empty tile zero.
    lhu t0, 16(t2)
    andi t0, t0, 7
    sll t0, t0, 13
    la t3, vram
    addu t0, t0, t3
    ld t7, 0(t0)
    ld t1, 8(t0)
    or t1, t1, t7
    ld t7, 16(t0)
    or t1, t1, t7
    ld t7, 24(t0)
    or t1, t1, t7
    bnez t1, fold_return
    lbu t0, 42(t2)
    andi t0, t0, 0x7c
    sll t0, t0, 9
    addu t3, t3, t0
    addiu a0, t3, 2048
fold_cells:
    lhu t0, 0(t3)
    addiu t3, t3, 2
    andi t7, t0, 0x1c00
    bnez t7, fold_cell_ok
    andi t0, t0, 1023
    bnez t0, fold_return
    nop
fold_cell_ok:
    bne t3, a0, fold_cells
    nop
    li t0, 0x12
    sb t0, 58(t2) // TM: keep BG2 and OBJ
fold_return:
    jr ra
    nop
.popsection

// Draw the common W1 stack once. An unmasked BG3-high goes after
// the exterior fill. If BG3 shares the mask, draw both passes before it.
// Run only after the previous renderer has stopped. Preserve the UI's a0.
.pushsection keep.text.clip_check, "ax", @progbits
.align 3
clip_frame:
    jal clip_check
    nop
    jal clip_submit
    nop
    j update_menu
    nop

clip_check:
    move v1, zero
    lw t1, sect_queues(t5)
    lw t0, 56(t1)
    li t2, 0x20021502 // backdrop math, BG2 below BG1/BG3/OBJ
    bne t0, t2, clip_masked
    lhu t0, 60(t1)
    bne t0, 0x1508, clip_done
    lw t0, 52(t1) // W1 for OBJ and backdrop, no W2 or logic
    li t2, 0x23000012
    bne t0, t2, clip_done
    lhu t0, 36(t1) // W1 for BG1/2, no masking of BG3
    bne t0, 0x33, clip_done
    nop
    b clip_common
    nop
clip_masked:
    // BG2, BG3 and OBJ use the same W1 with no subscreen. Require
    // black outside. Any nonzero fixed operand must be resolved first.
    lw t0, 56(t1)
    li t2, 0xb3001600
    bne t0, t2, clip_done
    lhu t0, 60(t1)
    bne t0, 0x1608, clip_done
    lw t0, 52(t1)
    li t2, 0x33000002
    bne t0, t2, clip_done
    lw t0, 36(t1)
    lui t2, 0x0333
    bne t0, t2, clip_done
    nop
clip_common:
    lhu t0, 40(t1)
    bnez t0, clip_done
    li t7, 3
clip_rules:
    lbu t0, 62(t1)
    bne t0, 0x40, clip_done
    lhu t0, 4(t1)
    bnez t0, clip_done
    lhu t0, 12(t1)
    bnez t0, clip_done
    nop
    lbu t0, layer_set
    bnez t0, clip_done
    nop
    lbu t0, vblank_line
    bne t0, 225, clip_done
    nop
    lbu t0, fb_border
    bne t0, 8, clip_done
    nop
    lbu t0, hcomp_cgram_event_overflow
    bnez t0, clip_done
    nop
    lhu t0, hcomp_cgram_event_count
    // There is an extra marker for the open descriptor. An additional
    // palette event will put the final row before the expected bound.
    addiu t0, t0, -1
    sltu t3, t0, t7
    bnez t3, clip_done
    sltiu t3, t0, 226
    beqz t3, clip_done
    sll t0, t0, 6
    // The producer writes aligned descriptors through KSEG1. Compare
    // through a read-only KSEG0 alias, invalidating each whole cache line
    // before first use. All submissions and later edits still use KSEG1.
    sync
    lui t2, 0x2000
    xor t1, t1, t2
    .irp line, 0,16,32,48
        cache 0x11, \line(t1)
    .endr
    addu t2, t1, t0
    addiu t3, t1, SECTION_SIZE
    lbu a1, 63(t1)
clip_section:
    .irp line, 0,16,32,48
        cache 0x11, \line(t3)
    .endr
    lbu t0, 63(t3)
    sltu t7, a1, t0
    beqz t7, clip_done
    move a1, t0
    sltiu t7, a1, 225
    beqz t7, clip_done
    lbu t0, 62(t3)
    bnez t0, clip_done
    nop
    // Only the W1 bounds, row end and initial OAM flag may differ.
    .irp offset, 0,8,16,24,32,40,48,56
        ld t0, \offset(t1)
        ld t7, \offset(t3)
        .if (\offset == 40) || (\offset == 56)
            dsrl t0, t0, 16
            dsrl t7, t7, 16
        .endif
        bne t0, t7, clip_done
        nop
    .endr
    addiu t3, t3, SECTION_SIZE
    bne t3, t2, clip_section
    nop
    bne a1, 224, clip_done
    lbu t0, 58(t1)
    beq t0, 0x16, clip_accept
    lbu t0, 44(t1)

    // Prove every tile of the unscrolled BG3 is high priority, including
    // the partial last row after the renderer's vertical offset.
    andi t0, t0, 0x7c
    sll t0, t0, 9
    la t3, vram
    addu t3, t3, t0
    addiu a1, t3, 29*64
    dli t7, 0x2000200020002000
clip_tiles:
    ld t0, 0(t3)
    ld v0, 8(t3)
    and t0, t0, v0
    ld v0, 16(t3)
    and t0, t0, v0
    ld v0, 24(t3)
    and t0, t0, v0
    and t0, t0, t7
    bne t0, t7, clip_done
    addiu t3, t3, 32
    bne t3, a1, clip_tiles
    nop
clip_accept:
    subu v1, t2, t1
clip_done:
    jr ra
    nop

// The previous renderer has stopped. Publish only the accepted queue.
clip_submit:
    lui t3, 0xa400
    bnez v1, clip_enable
    nop
    lbu t0, LAYER_CHART+136(t3)
    beq t0, 0x83, clip_done
    nop
    la t0, rsp_mode7_text_start + 0x3A8
    sw t0, OVERLAY_MODE7_SRC(t3)
    li t0, 0x06808109
    li t1, 0x08824948
    b clip_chart
    lui t2, 0x8346
clip_enable:
    lw t1, sect_queues(t5)
    sw v1, CLIP_BYTES(t3)
    lbu t0, 63(t1)
    sw t0, CLIP_FIRST_END(t3)
    la t0, rsp_clip_text_start
    sw t0, OVERLAY_MODE7_SRC(t3)
    lhu t0, 38(t1)
    sh zero, 38(t1)
    sh t0, 40(t1)
    lbu t2, 58(t1)
    sb zero, 58(t1)
    sb zero, 59(t1)
    sb zero, 60(t1)
    li t0, 224
    sb t0, 63(t1)
    bne t2, 0x16, clip_upper
    sb t2, 57(t1)
    // Preserve Mode 1 order, omitting disabled BG1. Clip after BG3.
    li t0, 0x06808109
    li t1, 0x82498346
    b clip_chart
    lui t2, 0x4000
clip_upper:
    li t0, 0x17
    sb t0, 57(t1)
    // Preserve the sub/main order including both priorities of BG2.
    // BG2 first loads the regular overlay even after a Mode 7 frame.
    // Token 40 now loads the clip renderer. It restores the regular
    // overlay directly into the BG3-high pass before the terminator.
    li t0, 0x09498081
    li t1, 0x08824883
    lui t2, 0x4000
clip_chart:
    sw t0, LAYER_CHART+128(t3)
    sw t1, LAYER_CHART+132(t3)
    jr ra
    sw t2, LAYER_CHART+136(t3)
.popsection

// One TLUT is shared by all layers. With full brightness, a black backdrop
// and a constant fixed operand, subtract only when palette ownership is
// provably disjoint. Never touch the guest CGRAM or the raw event stream.
// a0 points past the open descriptor, v1 to the last palette entry.
// Return for normal conversion, or write once and jump to palette_ready.
.pushsection keep.text.fixed_subtract, "ax", @progbits
.align 3
// A late forced blank submits the frame before VBlank. The final
// make_section already opened the blank descriptor and emitted its
// palette marker. Close that descriptor so the RSP clears the tail
// instead of showing stale rows from the last use of the framebuffer.
prepare_palette:
    lbu t0, frame_done
    beqz t0, fixed_subtract
    nop
    lbu t0, vblank_line
    addiu t0, t0, -1
    sb t0, -1(a0)
fixed_subtract:
    lbu t0, brightness
    bne t0, 16, fixed_return
    addiu a0, a0, -SECTION_SIZE
    lw t1, sect_queues(t5)
    sltu t0, t1, a0
    beqz t0, fixed_done
    lhu t6, 38(t1)
    beqz t6, fixed_done
    lbu t3, 43(t1)
    // A single TLUT cannot represent an intervening palette change.
    lbu t0, hcomp_cgram_event_overflow
    bnez t0, fixed_done
    subu t7, a0, t1
    lhu t0, hcomp_cgram_event_count
    srl t7, t7, 6
    addiu t7, t7, 1
    bne t0, t7, fixed_done
    nop
    // A fixed scroll aligned to a horizontal screen, with the visible
    // rows wholly within a single map. RSP draw_row adds one to VOFS.
    lhu a1, 2(t1)
    andi t0, a1, 255
    bnez t0, fixed_done
    lhu v0, 10(t1)
    addiu t0, v0, 1
    andi t0, t0, 255
    sltiu t0, t0, 33
    beqz t0, fixed_done
    nop
    lbu t0, vblank_line
    bne t0, 225, fixed_done
    nop
    // Read the relevant cache lines per descriptor through a
    // read-only alias. Keep all CPU and RSP handoff writes uncached.
    sync
    lui t0, 0x2000
    xor t2, t1, t0
    xor a0, a0, t0
fixed_section:
    cache 0x11, 0(t2)
    cache 0x11, 32(t2)
    cache 0x11, 48(t2)
    // Mode 1 with either priority ordering. Only BG2, BG3 and OBJ
    // may be enabled. BG3 and the low OBJ palettes bypass math.
    lbu t0, 61(t2)
    beq t0, 1, fixed_mode
    nop
    bne t0, 8, fixed_done
    nop
fixed_mode:
    lhu t0, 2(t2)
    bne t0, a1, fixed_done
    lhu t0, 10(t2)
    bne t0, v0, fixed_done
    lhu t0, 38(t2)
    bne t0, t6, fixed_done
    lhu t0, 40(t2)
    bnez t0, fixed_done
    lbu t0, 43(t2)
    bne t0, t3, fixed_done
    lbu t0, 55(t2)
    andi t0, t0, 0xfd
    bnez t0, fixed_done
    lhu t0, 56(t2)
    // Full subtraction on BG2, OBJ and backdrop. No subscreen.
    andi t0, t0, 0xf6ff
    li t7, 0xb200
    bne t0, t7, fixed_done
    lbu t0, 58(t2)
    andi t0, t0, 0xe9
    bnez t0, fixed_done
    addiu t2, t2, SECTION_SIZE
    bne t2, a0, fixed_section
    nop

    // BG2SC bits 0 and 1 select a second horizontal or vertical
    // screen. Use the same 2 KiB page layout as the RSP.
    andi t0, t3, 0x7c
    sll t0, t0, 9
    andi t1, t3, 1
    sll t7, t1, 8
    and t7, t7, a1
    sll t7, t7, 3
    addu t0, t0, t7
    andi t3, t3, 2
    beqz t3, fixed_base
    addiu t7, v0, 1
    andi t7, t7, 256
    sllv t7, t7, t1
    sll t7, t7, 3
    addu t0, t0, t7
fixed_base:
    li t3, 0xf800
    sltu t3, t3, t0
    bnez t3, fixed_done
    nop
    la t3, vram
    addu t0, t0, t3
    addiu t2, t0, 2048
    // Every tile must use palette 2..7, leaving colors 0..31 to BG3.
    dli t3, 0x0800080008000800
fixed_tiles:
    move t1, t3
    .irp off, 0,8,16,24
        ld t7, \off(t0)
        dsrl a1, t7, 1
        or a1, a1, t7
        and t1, t1, a1
    .endr
    bne t1, t3, fixed_done
    addiu t0, t0, 32
    bne t0, t2, fixed_tiles
    nop

    // Black minus the fixed operand saturates to black even outside
    // the visible iris. Clear only the handed backdrop operand.
    lui t0, 0x2000
    xor a0, a0, t0
    lw t1, sect_queues(t5)
fixed_backdrop:
    sh zero, 38(t1)
    addiu t1, t1, SECTION_SIZE
    bne t1, a0, fixed_backdrop
    nop
    // Avoid reading uncached TLUT memory. Convert from the original
    // BGR555 data and apply the fixed operand before the only two stores.
    srl a0, t6, 11
    andi v0, t6, 0x07c0
    srl v0, v0, 1
    andi t7, t6, 0x003e
    sll t7, t7, 9
    li t6, 510
fixed_color:
    lhu t1, cgram(t6)
    andi t0, t1, 0x001f
    andi t2, t1, 0x03e0
    andi t3, t1, 0x7c00
    sltiu t1, t6, 384
    beqz t1, fixed_math
    addiu t1, t6, -64
    sltiu t1, t1, 192
    beqz t1, fixed_pack
    nop
fixed_math:
    subu t0, t0, a0
    subu t2, t2, v0
    bgez t0, 1f
    subu t3, t3, t7
    move t0, zero
1:
    bgez t2, 2f
    nop
    move t2, zero
2:
    bgez t3, fixed_pack
    nop
    move t3, zero
fixed_pack:
    sll t0, t0, 11
    sll t2, t2, 1
    srl t3, t3, 9
    or t2, t2, t0
    or t2, t2, t3
    ori t2, t2, 1
    sll t3, t2, 16
    or t2, t2, t3
    sw t2, 0(v1)
    sw t2, 4(v1)
    addiu t6, t6, -2
    bnez t6, fixed_color
    addiu v1, v1, -8
    b palette_ready
    nop
fixed_done:
    lbu t0, brightness
fixed_return:
    jr ra
    nop

// Normal submissions end at cur_line. Extend early ones to the
// visible limit, keeping the original end if SETINI shortened it.
submitted_height:
    lhu t2, cur_line
    lbu t3, frame_done
    beqz t3, 1f
    nop
    lbu t3, vblank_line
    sltu t7, t2, t3
    beqz t7, 1f
    nop
    move t2, t3
1:
    jr ra
    nop
.popsection

.pushsection keep.text.half_screen, "ax", @progbits
// Only loads from this CPU's current submission. Return zero for the
// ordinary path, or the verified descriptor byte count in v1.
half_screen:
    lbu t0, frame_done
    bnez t0, half_skip
    nop
    lw t1, sect_queues(t5)
    lbu t0, 55(t1)
    bne t0, 0x82, half_skip
    nop
    // Only uniform Mode 1 runs. Main BG2, OBJ and the backdrop
    // blend with BG1. BG3-high is exempt. No extra object sizes.
    lbu t0, 50(t1)
    andi t0, t0, 0xe0
    bnez t0, half_skip
    lw t0, 56(t1)
    lhu t7, 60(t1)
    bne t7, 0x1608, half_plain
    lui t2, 0x7201
    ori t2, t2, 0x1601
    bne t0, t2, half_skip
    lw t0, 36(t1)
    lui t2, 0x0333
    bne t0, t2, half_skip
    lw t0, 52(t1)
    li t2, 0x33000082
    bne t0, t2, half_skip
    nop
    b half_uniform
    nop
half_plain:
    bne t7, 8, half_skip
    lui t2, 0x4000
    or t0, t0, t2
    li t2, 0x72011600
    bne t0, t2, half_skip
    lw t0, 36(t1)
    bnez t0, half_skip
    lw t0, 52(t1)
    bne t0, 0x82, half_skip
    nop
half_uniform:
    // Reuse the visible-row proof. BG3 scroll is zero and TM is
    // 0x16, so the high-only test (which needs v0) is never entered.
    move v0, ra
    move v1, zero
    jal clip_rules
    li t7, 2
    move ra, v0
    beqz v1, half_skip
    move t2, v1

half_objects:
    // Low OBJ palettes bypass SNES color math. Only accept an 8/16 OBJ
    // set when every low-palette sprite is wholly outside the picture.
    lw t3, oam_queues(t5)
    // OAM was also written uncached. Invalidate each aligned line
    // before its first read so four sprites share a single fill.
    sync
    lui t0, 0x2000
    xor t3, t3, t0
    addiu a0, t3, 512
half_obj_line:
    cache 0x11, 0(t3)
half_obj:
    lw t0, 0(t3)
    addiu t3, t3, 4
    andi t7, t0, 0x0800
    bnez t7, half_obj_next
    srl t0, t0, 24
    addiu t0, t0, -224
    sltiu t0, t0, 17
    beqz t0, half_skip
    nop
half_obj_next:
    andi t0, t3, 15
    bnez t0, half_obj
    nop
    bne t3, a0, half_obj_line
    nop

    // BG3 high is emitted after blending. Low cells must point to the
    // same transparent 2bpp character in the 32 by 29 visible tile area.
    lbu t0, 44(t1)
    andi t0, t0, 0x7c
    sll t0, t0, 9
    la t3, vram
    addu t3, t3, t0
    addiu a0, t3, 1856
    // Once a low-priority character is known, eight matching character
    // indices cannot invalidate it, regardless of priority or palette.
    // Mixed blocks and the first low character use the scalar check.
    li v0, -1
    dli v1, 0x03ff03ff03ff03ff
half_block:
    bltz v0, half_cell
    ld t0, 0(t3)
    ld t7, 8(t3)
    xor t0, t0, v0
    xor t7, t7, v0
    or t0, t0, t7
    and t0, t0, v1
    bnez t0, half_cell
    nop
    addiu t3, t3, 16
    bne t3, a0, half_block
    nop
    b half_pattern
    nop
half_cell:
    lhu t0, 0(t3)
    addiu t3, t3, 2
    andi t7, t0, 0x2000
    bnez t7, half_next
    andi t0, t0, 1023
    bltz v0, half_first
    andi t7, v0, 1023
    bne t0, t7, half_skip
    nop
half_next:
    andi t0, t3, 15
    bnez t0, half_cell
    nop
    bne t3, a0, half_block
    nop
half_pattern:
    bltz v0, half_confirmed
    lhu t0, 16(t1)
    andi v0, v0, 1023
    andi t0, t0, 0x700
    sll t0, t0, 5
    sll v0, v0, 4
    addu t0, t0, v0
    andi t0, t0, 0xffff
    la t3, vram
    addu t3, t3, t0
    ld t0, 0(t3)
    ld t7, 8(t3)
    or t0, t0, t7
    bnez t0, half_skip
    nop
half_confirmed:
    b half_finish
    move v1, t2
half_skip:
    move v1, zero
half_finish:
    la t0, vram
    jr ra
    nop
half_first:
    // Broadcast all ten bits, including character 1023. The sign stays clear.
    sll v0, t0, 16
    or v0, v0, t0
    dsll32 t7, v0, 0
    b half_next
    or v0, v0, t7

// Never touch the hardware or rewrite descriptors until SP_STATUS.HALT.
half_install:
    lui t3, 0xa400
    lw t0, LAYER_CHART+140(t3) // Only the sum issues a DP full sync
    beqz t0, no_sum_irq
    nop
    sw zero, LAYER_CHART+140(t3)
    bgez t0, no_sum_irq
    li t7, 0x800
    sw t7, 0xA4300000
no_sum_irq:
    beqz v1, covered_check
    move t2, v1
    lw t1, sect_queues(t5)
    lbu t0, 59(t1)
    bnez t0, half_clip
    lbu t0, 63(t1)
    // With no window, only an OAM record followed by one span.
    bnez t0, half_normal
    lbu t0, 56(t1)
    bne t2, 2*SECTION_SIZE, half_normal
    li t7, 0x17
    bne t0, 0x32, half_both
    li t0, 0x60
    sb t0, 62(t1)
    // Full addition uses the first screen group and the auxiliary pass.
    sb t7, 57(t1)
    sb zero, 58(t1)
    sb t7, SECTION_SIZE+57(t1)
    b half_full
    sb zero, SECTION_SIZE+58(t1)
half_both:
    sb zero, 57(t1)
    sb t7, 58(t1)
    sb zero, SECTION_SIZE+57(t1)
    sb t7, SECTION_SIZE+58(t1)
    li t7, 0x2000
    b half_begin_table
    nop
half_clip:
    // Draw a single stack including BG3-high. A final W1 pass blacks
    // out the common exterior. Its token precedes the normal sentinel.
    sw t2, CLIP_BYTES(t3)
    sw t0, CLIP_FIRST_END(t3)
    la t7, rsp_clip_text_start
    sw t7, OVERLAY_MODE7_SRC(t3)
    li t0, 0x17
    sb t0, 57(t1)
    sb zero, 58(t1)
    sb zero, 59(t1)
    sb zero, 60(t1)
    li t0, 224
    sb t0, 63(t1)
    li t7, 0x40002000 // W1 token, end of list, transparent BG3-low
    b half_begin_table
    nop
half_full:
    li t0, 0x06808109
    la t7, rsp_clip_text_start
    sw t7, 0xF40(t3)
    li t7, 0xFF002000 // Saturated sum, end of list, transparent BG3-low
    sw t7, LAYER_CHART+140(t3)
    li t1, 0x824983C0
    li t2, 0xD8F00848
    b half_table
    nop
half_begin_table:
    // The last halfword seeds BG3 priority after the terminator.
    li t0, 0x06808109
    sw t7, LAYER_CHART+140(t3)
    li t1, 0x82498390
    li t2, 0x0848a846
half_table:
    sw t0, LAYER_CHART+128(t3)
    sw t1, LAYER_CHART+132(t3)
    j update_menu
    sw t2, LAYER_CHART+136(t3)
half_normal:
    j clip_frame
    nop

// Mode 3 can put a 4bpp BG2 on main and an 8bpp BG1 on sub. Add only
// on covered main pixels. No window, OBJ, direct color or mid-frame change.
covered_check:
    lw t1, sect_queues(t5)
    lw t0, 56(t1) // CGADSUB, TS, TM, TSW
    li t2, 0x02010200
    bne t0, t2, half_normal
    lw t0, 60(t1) // TMW, BGMODE, section flags, end line
    li t2, 0x000340E0
    bne t0, t2, half_normal
    lbu t0, 55(t1)
    bne t0, 2, half_normal
    lhu t0, 38(t1)
    bnez t0, half_normal
    lhu t0, 40(t1)
    bnez t0, half_normal
    lbu t0, 52(t1)
    andi t0, t0, 0xF0
    bnez t0, half_normal
    nop
    lbu t0, frame_done
    bnez t0, half_normal
    nop
    lbu t0, layer_set
    bnez t0, half_normal
    nop
    lbu t0, vblank_line
    bne t0, 225, half_normal
    nop
    lbu t0, fb_border
    bne t0, 8, half_normal
    nop
    lbu t0, brightness
    bne t0, 16, half_normal
    nop
    lbu t0, hcomp_cgram_event_overflow
    bnez t0, half_normal
    nop
    lhu t0, hcomp_cgram_event_count
    bne t0, 2, half_normal
    nop

    // Black can be an opaque tile color too. Mark the backdrop with a
    // value absent from BG2's 128 converted colors. A collision rules out
    // one distinct color, so there are at most 129 trials.
    lw t7, pal_queues(t5)
    ori v0, zero, 0xF83F
    addiu a1, t7, 1024
covered_pick:
    move t2, t7
covered_scan:
    lhu t0, 0(t2)
    addiu t2, t2, 8
    beq t0, v0, covered_busy
    nop
    bne t2, a1, covered_scan
    nop

    // Reuse the full-add overlay and both tile priorities. The renderer
    // selects tile depth from the chart and retains 8x8 tiles on both BGs.
    sh v0, 40(t1)
    li t0, 8
    sb t0, 61(t1)
    li t0, 3
    sb t0, 57(t1)
    sb zero, 58(t1)
    la t7, rsp_clip_text_start
    sw t7, 0xF40(t3)
    lui t7, 0xFF00
    sw t7, LAYER_CHART+140(t3)
    li t0, 0x0949C0D8
    li t1, 0xF00C4CFF
    b half_table
    move t2, zero
covered_busy:
    b covered_pick
    addiu v0, v0, -2
.popsection
