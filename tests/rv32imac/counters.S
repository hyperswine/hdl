# Checks the read-only Zicntr counters (mcycle/mcycleh/minstret/minstreth and
# the user aliases cycle/cycleh/instret/instreth). Built into BRAM and run from
# SDRAM; reports 0x5a only when every check passes. The failure group goes to
# the status register with bit 8 set. SDRAM_CYCLES is the cycle distance between
# two adjacent counter reads executed from SDRAM (10 at 27 MHz, 11 at 54 MHz).
.macro csr_read rd, csr
    .word (\csr << 20) | (2 << 12) | (\rd << 7) | 0x73
.endm
.macro csr_op funct3, rd, csr, rs1
    .word (\csr << 20) | (\rs1 << 15) | (\funct3 << 12) | (\rd << 7) | 0x73
.endm

.macro rom_checks
    li s2, 6
    # Reading a counter into x0 leaves x0 zero.
    .balign 4
    csr_read 0, 0xC00
    mv t0, zero
    bne t0, zero, fail
    # Adjacent mcycle reads are five cycles apart when executing from BRAM.
    .balign 4
    csr_read 5, 0xC00
    csr_read 6, 0xC00
    sub t2, t1, t0
    li t3, 5
    bne t2, t3, fail
    # Adjacent minstret reads differ by one retired instruction.
    .balign 4
    csr_read 5, 0xC02
    csr_read 6, 0xC02
    sub t2, t1, t0
    li t3, 1
    bne t2, t3, fail
    # The machine addresses read the same counters as the user aliases.
    .balign 4
    csr_read 5, 0xC00
    csr_read 6, 0xB00
    sub t2, t1, t0
    li t3, 5
    bne t2, t3, fail
    .balign 4
    csr_read 5, 0xC02
    csr_read 6, 0xB02
    sub t2, t1, t0
    li t3, 1
    bne t2, t3, fail
    # The high halves are still zero this early after reset.
    .balign 4
    csr_read 5, 0xC80
    bne t0, zero, fail
    .balign 4
    csr_read 5, 0xB80
    bne t0, zero, fail
    .balign 4
    csr_read 5, 0xC82
    bne t0, zero, fail
    .balign 4
    csr_read 5, 0xB82
    bne t0, zero, fail
    # CSRRC with rs1 = x0, then CSRRSI and CSRRCI with uimm = 0, are reads too.
    .balign 4
    csr_op 3, 5, 0xC00, 0
    csr_op 6, 6, 0xC00, 0
    csr_op 7, 7, 0xC00, 0
    sub t4, t1, t0
    li t3, 5
    bne t4, t3, fail
    sub t4, t2, t1
    bne t4, t3, fail
.endm

.macro ram_checks
    li s2, 7
    .balign 4
    csr_read 5, 0xC00
    csr_read 6, 0xC00
    sub t2, t1, t0
    li t3, SDRAM_CYCLES
    bne t2, t3, ram_fail
    .balign 4
    csr_read 5, 0xC02
    csr_read 6, 0xC02
    sub t2, t1, t0
    li t3, 1
    bne t2, t3, ram_fail
    .balign 4
    csr_read 5, 0xC00
    csr_read 6, 0xB00
    sub t2, t1, t0
    li t3, SDRAM_CYCLES
    bne t2, t3, ram_fail
.endm

.section .boot,"ax"
.globl _start
_start:
    li s1, 0x10000000
    li s2, 0
    rom_checks
    # Copy the SDRAM part and run it there.
    la t0, __ram_lma
    li t1, 0x80000000
    la t2, __ram_end
    add t2, t2, t0
copy:
    lw t3, 0(t0)
    sw t3, 0(t1)
    addi t0, t0, 4
    addi t1, t1, 4
    bltu t0, t2, copy
    li t0, 0x80000000
    jalr zero, 0(t0)
fail:
    ori t5, s2, 0x100
    sw t5, 0(s1)
1:  j 1b

.balign 4
.section .ram,"ax"
ram_start:
    li s1, 0x10000000
    ram_checks
    li t5, 0x5a
    sw t5, 0(s1)
2:  j 2b
ram_fail:
    ori t5, s2, 0x100
    sw t5, 0(s1)
3:  j 3b
ram_end:
