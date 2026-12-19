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

#include "macros.h"

.globl reload_hdma
.globl trigger_hdma
.globl write_mdmaen
.globl read_dmapx
.globl read_bbadx
.globl read_a1txl
.globl read_a1txh
.globl read_a1bx
.globl read_dasxl
.globl read_dasxh
.globl read_dasbx
.globl read_a2axl
.globl read_a2axh
.globl read_ntrlx
.globl read_unusedx
.globl write_hdmaen
.globl write_dmapx
.globl write_bbadx
.globl write_a1txl
.globl write_a1txh
.globl write_a1bx
.globl write_dasxl
.globl write_dasxh
.globl write_dasbx
.globl write_a2axl
.globl write_a2axh
.globl write_ntrlx
.globl write_unusedx

// The remote bench keeps zero-initialized channel state after the aligned
// RAM pages, before the first CGRAM queue. The loader clears this BSS too.
#ifdef SODIUM64_REMOTE
.section .bss.dma, "aw", @nobits
#else
.data
#endif

.align 4
dma_stack: .hword 0
hdma_mask: .byte 0
end_mask: .byte 0
hdmaen: .byte 0

.align 4
a1tbx: .word 0:8
dastbx: .word 0:8
a2abx: .word 0:8
dmapx: .byte 0:8
bbadx: .byte 0:8
ntrlx: .byte 0:8
unusedx: .byte 0:8

.data
.align 4
transfer_modes: // I/O address offsets, repeated every 4 bytes
    .byte 0, 0, 0, 0
    .byte 0, 1, 0, 1
    .byte 0, 0, 0, 0
    .byte 0, 0, 1, 1
    .byte 0, 1, 2, 3
    .byte 0, 1, 0, 1
    .byte 0, 0, 0, 0
    .byte 0, 0, 1, 1

.align 4
unit_lengths: .byte 1, 2, 2, 4, 4, 4, 2, 4 // Transfer mode unit lengths
address_steps: .byte 1, 0, -1, 0 // CPU address steps

.text
.set noreorder

.align 5
reload_hdma:
    // Reload the HDMA channel masks
    lbu t0, hdmaen
    li t1, 0
    sb t0, hdma_mask
    sb zero, end_mask

reload_start:
    // Check if the current HDMA channel is enabled
    andi t2, t0, 0x1
    beqz t2, reload_end

    // Reload the channel's table address and line counter
    sll t2, t1, 2
    lw t3, a1tbx(t2)
    li t4, 1
    sw t3, a2abx(t2)
    sb t4, ntrlx(t1)

reload_end:
    // Move to the next channel until no more are enabled
    srl t0, t0, 1
    bnez t0, reload_start
    addi t1, t1, 1
    jr ra
    nop

.align 5
trigger_hdma:
    // Set initial HDMA values and check if any channels are enabled
    lbu s0, hdma_mask // Mask
    move s1, zero // Index
    bnez s0, hdma_start
    move gp, ra
    jr gp

hdma_start:
    // Disable TLB-mapped I/O registers during HDMA
    li t0, 0x1
    sb t0, io_disable

hdma_next:
    // Check if the current HDMA channel is enabled
    andi t0, s0, 0x1
    beqz t0, hdma_end
    nop
    lbu t0, dmapx(s1)

    // Get the channel's I/O transfer mode (t8) and unit length (t9)
    andi t1, t0, 0x7
    sll t2, t1, 2
    la t8, transfer_modes
    add t8, t8, t2
    lbu t9, unit_lengths(t1)

    // Decrement the line counter and check if finished
    lbu v1, ntrlx(s1)
    sll t1, s1, 2
    lw s2, a2abx(t1)
    addi v1, v1, -1
    sb v1, ntrlx(s1)
    andi t1, v1, 0x7F
    bnez t1, same_entry
    nop

    // Reload the line counter for the next table entry
    MEM_READ8 0(s2)
    sb v0, ntrlx(s1)
    addi s2, s2, 1
    sll t1, s1, 2
    sw s2, a2abx(t1)
    beqz v0, hdma_disable
    nop
    ori v1, v1, 0x80 // Do transfer

same_entry:
    // Check if a transfer should occur (repeat or first)
    andi t1, v1, 0x80
    beqz t1, hdma_end
    nop

    // Check for indirect mode
    lbu t0, dmapx(s1)
    andi t0, t0, 0x40
    bnez t0, hdma_indir

    // Increment the direct address and start a transfer
    add t0, s2, t9
    sll t1, s1, 2
    sh t0, a2abx + 2(t1)
    b hdma_ready

hdma_indir:
    // Check if the indirect address should be reloaded
    andi t1, v1, 0x7F
    bnez t1, indir_ready
    nop

    // Read the value and increment the direct address
    MEM_READ16 0(s2)
    addi t0, s2, 2
    sll t1, s1, 2
    sh t0, a2abx + 2(t1)

    // Reload the indirect address
    lbu t2, dastbx + 1(t1)
    sll t2, t2, 16
    or s2, t2, v0
    sw s2, dastbx(t1)

indir_ready:
    // Increment the indirect address and start a transfer
    sll t1, s1, 2
    lw s2, dastbx(t1)
    add t0, s2, t9
    sw t0, dastbx(t1)

hdma_ready:
    // Check the channel's transfer direction
    lbu t0, dmapx(s1)
    andi t0, t0, 0x80
    bnez t0, hio_cpu
    nop

hcpu_io:
    // Copy a value from memory to an I/O register
    MEM_READ8 0(s2)
    lbu a0, bbadx(s1)
    lbu t0, (t8)
    add a0, a0, t0
    sll t0, a0, 2
    lw t0, write_iomap(t0)
    jalr t0
    move a1, v0

    // Move to the next byte until a unit has been transferred
    addi s2, s2, 1
    addi t9, t9, -1
    bnez t9, hcpu_io
    addi t8, t8, 1
    b hdma_end
    nop

hio_cpu:
    // Copy a value from an I/O register to memory
    lbu a0, bbadx(s1)
    lbu t0, (t8)
    add a0, a0, t0
    sll t0, a0, 2
    lw t0, read_iomap(t0)
    jalr t0
    nop
    move a1, v0
    MEM_WRITE8 0(s2)

    // Move to the next byte until a unit has been transferred
    addi s2, s2, 1
    addi t9, t9, -1
    bnez t9, hio_cpu
    addi t8, t8, 1
    b hdma_end
    nop

hdma_disable:
    // Disable an HDMA channel for the rest of the frame
    lbu t0, hdma_mask
    lbu t1, end_mask
    li t2, 1
    sll t2, t2, s1
    or t1, t1, t2
    sb t1, end_mask
    xori t1, t1, 0xFF
    and t0, t0, t1
    sb t0, hdma_mask

hdma_end:
    // Move to the next channel until no more are enabled
    srl s0, s0, 1
    bnez s0, hdma_next
    addi s1, s1, 1
    sb zero, io_disable
    jr gp
    nop

.align 5
write_mdmaen: // a1: value
    // Backup registers and set initial DMA values
    move gp, ra
    sh a1, dma_stack
    andi t8, a1, 0xFF // Mask
    move t9, zero // Index

    // Disable TLB-mapped I/O registers during DMA
    li t0, 0x1
    sb t0, io_disable

dma_next:
    // Check if the current DMA channel is enabled
    andi t0, t8, 0x1
    beqz t0, dma_end
    nop
    lbu t0, dmapx(t9)

    // Get the channel's CPU address step (s2)
    srl t1, t0, 3
    andi t1, t1, 0x3
    lb s2, address_steps(t1)

    // Get the channel's I/O transfer mode (sp)
    andi t1, t0, 0x7
    sll t1, t1, 2
    la sp, transfer_modes
    add sp, sp, t1

    // Select direction and transfer form once per channel.
    b dma_route
    andi t0, t0, 0x9F

cpu_io:
    // Read a value from the CPU address and adjust
    sll t0, t9, 2
    lw a0, a1tbx(t0)
    MEM_READ8 0(a0)
    add a0, a0, s2
    sll t0, t9, 2
    sh a0, a1tbx + 2(t0)

    // Write the value to the I/O address
    lbu a0, bbadx(t9)
    lbu t0, (sp)
    add a0, a0, t0
    sll t0, a0, 2
    lw t0, write_iomap(t0)
    jalr t0
    move a1, v0

    // Move to the next I/O offset in the transfer mode
    andi t0, sp, 0x3
    sub sp, sp, t0
    addi t0, t0, 1
    andi t0, t0, 0x3
    add sp, sp, t0

    // Decrement byte counter and continue until it hits zero
    sll t0, t9, 2
    lhu t1, dastbx + 2(t0)
    addi t1, t1, -1
    sh t1, dastbx + 2(t0)
    bnez t1, cpu_io
    nop
    b dma_end
    nop

io_cpu:
    // Read a value from the I/O address
    lbu a0, bbadx(t9)
    lbu t0, (sp)
    add a0, a0, t0
    sll t0, a0, 2
    lw t0, read_iomap(t0)
    jalr t0
    nop

    // Move to the next I/O offset in the transfer mode
    andi t0, sp, 0x3
    sub sp, sp, t0
    addi t0, t0, 1
    andi t0, t0, 0x3
    add sp, sp, t0

    // Write the value to the CPU address and adjust
    sll t0, t9, 2
    lw a0, a1tbx(t0)
    move a1, v0
    MEM_WRITE8 0(a0)
    add a0, a0, s2
    sll t0, t9, 2
    sh a0, a1tbx + 2(t0)

    // Decrement byte counter and continue until it hits zero
    sll t0, t9, 2
    lhu t1, dastbx + 2(t0)
    addi t1, t1, -1
    sh t1, dastbx + 2(t0)
    bnez t1, io_cpu
    nop

dma_end:
    // Move to the next channel until no more are enabled
    srl t8, t8, 1
    bnez t8, dma_next
    addi t9, t9, 1
    lhu a1, dma_stack
    sb zero, io_disable
    jr gp
    nop

// Restrict batching to normal WRAM reads and complete four-byte transfer
// cycles. Any other channel keeps the per-byte dispatch and side effects.
.pushsection keep.text.dma_vram, "ax", @progbits
.align 4
dma_route:
    andi t1, t0, 0x80
    bnez t1, io_cpu
    addiu t0, t0, -1
    bnez t0, cpu_io
    nop
dma_vram:
    lbu t0, bbadx(t9)
    bne t0, 0x18, cpu_io
    sll t0, t9, 2
    lw a0, a1tbx(t0)
    lhu t2, dastbx + 2(t0)
    srl t0, a0, 17
    bne t0, 0x3F, cpu_io // banks 7E and 7F only
    andi t0, a0, 1
    bnez t0, cpu_io // both bytes must share a TLB page
    andi t0, t2, 3
    bnez t0, cpu_io
    sltiu t0, t2, 16 // includes zero (65536 bytes)
    bnez t0, cpu_io
    andi t0, a0, 0xFFFF
    addu t0, t0, t2
    addiu t0, t0, -1
    srl t0, t0, 16
    bnez t0, cpu_io // would read across a source bank boundary
    nop
    lw t0, vram_trans
    bnez t0, cpu_io
    nop
    lbu t0, vram_incl
    bnez t0, cpu_io
    nop
    lbu t0, vram_inch
    bne t0, 1, cpu_io
    lui t1, 0xA404

    // No new RSP copy can be launched during a synchronous DMA channel.
dma_vram_wait:
    lw t0, 0x001C(t1)
    bnez t0, dma_vram_wait
    nop
    sw zero, 0x001C(t1)
    lhu t1, vmadd
dma_vram_pair:
    lbu a1, (a0)
    lbu v0, 1(a0)
    sll t3, t1, 1
    sll t0, v0, 8
    or t0, t0, a1
    sh t0, vram(t3)
    srl t3, t3, 6
    li t0, 0x1F
    sb t0, vram_table(t3)
    addiu t1, t1, 1
    andi t1, t1, 0x7FFF
    addiu a0, a0, 2
    addiu t2, t2, -2
    bnez t2, dma_vram_pair
    addi s5, s5, -RAM_CYCLE * 2

    sh t1, vmadd
    sll t0, t9, 2
    sh a0, a1tbx + 2(t0)
    sh zero, dastbx + 2(t0)
    b dma_end
    li a0, 0x19
.popsection

.align 5
write_hdmaen: // a1: value
    // Write to the HDMAEN register and update the HDMA mask
    sb a1, hdmaen
    lbu t0, hdma_mask
    lbu t1, end_mask
    or t0, t0, a1
    xori t1, t1, 0xFF
    and t0, t0, t1
    sb t0, hdma_mask
    jr ra
    nop

.align 5
read_dmapx: // a0: address - v0: value
    // Read from one of the DMAPx registers
    srl t0, a0, 4
    andi t0, t0, 0x7
    lbu v0, dmapx(t0)
    jr ra
    nop

.align 5
read_bbadx: // a0: address - v0: value
    // Get the low byte of one of the I/O addresses
    srl t0, a0, 4
    andi t0, t0, 0x7
    lbu v0, bbadx(t0)
    jr ra
    nop

.align 5
read_a1txl: // a0: address - v0: value
    // Get the low byte of one of the CPU addresses
    srl t0, a0, 2
    andi t0, t0, 0x1C
    lbu v0, a1tbx + 3(t0)
    jr ra
    nop

.align 5
read_a1txh: // a0: address - v0: value
    // Get the high byte of one of the CPU addresses
    srl t0, a0, 2
    andi t0, t0, 0x1C
    lbu v0, a1tbx + 2(t0)
    jr ra
    nop

.align 5
read_a1bx: // a0: address - v0: value
    // Get the bank of one of the CPU addresses
    srl t0, a0, 2
    andi t0, t0, 0x1C
    lbu v0, a1tbx + 1(t0)
    jr ra
    nop

.align 5
read_dasxl: // a0: address - v0: value
    // Get the low byte of one of the byte counters
    srl t0, a0, 2
    andi t0, t0, 0x1C
    lbu v0, dastbx + 3(t0)
    jr ra
    nop

.align 5
read_dasxh: // a0: address - v0: value
    // Get the high byte of one of the byte counters
    srl t0, a0, 2
    andi t0, t0, 0x1C
    lbu v0, dastbx + 2(t0)
    jr ra
    nop

.align 5
read_dasbx: // a0: address - v0: value
    // Get the bank of one of the indirect HDMA addresses
    srl t0, a0, 2
    andi t0, t0, 0x1C
    lbu v0, dastbx + 1(t0)
    jr ra
    nop

.align 5
read_a2axl: // a0: address - v0: value
    // Get the low byte of one of the HDMA current addresses
    srl t0, a0, 2
    andi t0, t0, 0x1C
    lbu v0, a2abx + 3(t0)
    jr ra
    nop

.align 5
read_a2axh: // a0: address - v0: value
    // Get the high byte of one of the HDMA current addresses
    srl t0, a0, 2
    andi t0, t0, 0x1C
    lbu v0, a2abx + 2(t0)
    jr ra
    nop

.align 5
read_ntrlx: // a0: address - v0: value
    // Get one of the HDMA line counters
    srl t0, a0, 4
    andi t0, t0, 0x7
    lbu v0, ntrlx(t0)
    jr ra
    nop

.align 5
read_unusedx: // a0: address - v0: value
    // Get one of the unused DMA values
    srl t0, a0, 4
    andi t0, t0, 0x7
    lbu v0, unusedx(t0)
    jr ra
    nop

.align 5
write_dmapx: // a0: address, a1: value
    // Write to one of the DMAPx registers
    srl t0, a0, 4
    andi t0, t0, 0x7
    sb a1, dmapx(t0)
    jr ra
    nop

.align 5
write_bbadx: // a0: address, a1: value
    // Set the low byte of one of the I/O addresses
    srl t0, a0, 4
    andi t0, t0, 0x7
    sb a1, bbadx(t0)
    jr ra
    nop

.align 5
write_a1txl: // a0: address, a1: value
    // Set the low byte of one of the CPU addresses
    srl t0, a0, 2
    andi t0, t0, 0x1C
    sb a1, a1tbx + 3(t0)
    jr ra
    nop

.align 5
write_a1txh: // a0: address, a1: value
    // Set the high byte of one of the CPU addresses
    srl t0, a0, 2
    andi t0, t0, 0x1C
    sb a1, a1tbx + 2(t0)
    jr ra
    nop

.align 5
write_a1bx: // a0: address, a1: value
    // Set the bank of one of the CPU addresses
    srl t0, a0, 2
    andi t0, t0, 0x1C
    sb a1, a1tbx + 1(t0)
    sb a1, a2abx + 1(t0)
    jr ra
    nop

.align 5
write_dasxl: // a0: address, a1: value
    // Set the low byte of one of the byte counters
    srl t0, a0, 2
    andi t0, t0, 0x1C
    sb a1, dastbx + 3(t0)
    jr ra
    nop

.align 5
write_dasxh: // a0: address, a1: value
    // Set the high byte of one of the byte counters
    srl t0, a0, 2
    andi t0, t0, 0x1C
    sb a1, dastbx + 2(t0)
    jr ra
    nop

.align 5
write_dasbx: // a0: address, a1: value
    // Set the bank of one of the indirect HDMA addresses
    srl t0, a0, 2
    andi t0, t0, 0x1C
    sb a1, dastbx + 1(t0)
    jr ra
    nop

.align 5
write_a2axl: // a0: address, a1: value
    // Set the low byte of one of the HDMA current addresses
    srl t0, a0, 2
    andi t0, t0, 0x1C
    sb a1, a2abx + 3(t0)
    jr ra
    nop

.align 5
write_a2axh: // a0: address, a1: value
    // Set the high byte of one of the HDMA current addresses
    srl t0, a0, 2
    andi t0, t0, 0x1C
    sb a1, a2abx + 2(t0)
    jr ra
    nop

.align 5
write_ntrlx: // a0: address, a1: value
    // Set one of the HDMA line counters
    srl t0, a0, 4
    andi t0, t0, 0x7
    sb a1, ntrlx(t0)
    jr ra
    nop

.align 5
write_unusedx: // a0: address, a1: value
    // Set one of the unused DMA values
    srl t0, a0, 4
    andi t0, t0, 0x7
    sb a1, unusedx(t0)
    jr ra
    nop
