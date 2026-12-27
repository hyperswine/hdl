/* Direct-mode ROM probe. s0/s1/s2 specify expected cause, PC and mtval.
 * s3 is the resume address, s4 counts successful trap returns. */
.section .text
.global _start
.option norvc
_start:
    la t0, handler
    csrw mtvec, t0
    csrr t1, misa
    li t2, 0x40001105
    bne t1, t2, fail
    li t0, 123
    csrw mscratch, t0
    csrrwi t1, mscratch, 7
    bne t1, t0, fail
    csrr t1, mscratch
    li t0, 7
    bne t1, t0, fail
    fence.i
    .balign 4
    .option rvc
    c.li a0, 6
    .option norvc
    addi a0, a0, 1             /* 32-bit instruction across two words */
    bne a0, t0, fail
    li a1, 0x20000000
    jal ra, atomics
    li a1, 0x80040000
    jal ra, atomics

    /* All other AMOs return the previous value, including when rd == rs2. */
    li a1, 0x20000000
    li t0, -1
    amoswap.w t0, t0, (a1)
    li t1, 24
    bne t0, t1, fail
    amoand.w t0, a0, (a1)
    li t1, -1
    bne t0, t1, fail
    amoor.w t0, t1, (a1)
    bne t0, a0, fail
    amoxor.w t0, a0, (a1)
    bne t0, t1, fail
    amomin.w t0, a0, (a1)
    li t1, -8
    bne t0, t1, fail
    amomax.w t0, a0, (a1)
    bne t0, t1, fail
    amomaxu.w t0, t1, (a1)
    bne t0, a0, fail
    amominu.w t0, a0, (a1)
    bne t0, t1, fail
    lr.w t0, (a1)
    bne t0, a0, fail

    li s4, 0
    li s0, 3
    la s1, breakpoint
    mv s2, s1
    la s3, after_break
breakpoint:
    .option rvc
    c.ebreak
    .option norvc
after_break:
    sc.w t0, zero, (a1)         /* trap entry must drop the reservation */
    beqz t0, fail
    li s0, 11
    la s1, call_os
    li s2, 0
    la s3, after_call
call_os:
    ecall
after_call:
    li s0, 2
    la s1, illegal
    li s2, 0xc0001073
    la s3, after_illegal
illegal:
    csrw cycle, zero
after_illegal:
    li s0, 7
    la s1, bad_amo
    li s2, 0x0c200004
    la s3, after_amo
bad_amo:
    amoadd.w t1, a0, (s2)       /* never issue a claim */
after_amo:
    li s0, 1
    li s1, 0x10006000
    mv s2, s1
    la s3, after_fetch
    jr s1
after_fetch:
    li s0, 5
    la s1, bad_local
    li s2, 0x20004000
    la s3, after_local
bad_local:
    lw t0, 0(s2)                /* first byte beyond fast RAM */
after_local:
    li s0, 6
    la s1, bad_store
    li s2, 0x20000001
    la s3, after_store
bad_store:
    sw a0, 0(s2)
after_store:
    li t0, 7
    bne t0, s4, fail
    /* Locally enabled software IRQ wakes WFI even with global MIE clear. */
    li s5, 0x02000000
    li t0, 8
    csrw mie, t0
    li t0, 1
    sw t0, 0(s5)
    wfi
    li s0, 0x80000003
    la s1, after_soft
    li s2, 0
    csrsi mstatus, 8
after_soft:
    li s6, 0x02004000
    li s0, 0x80000007
    la s1, after_timer
    li t0, 128
    csrw mie, t0
    li t0, 0x0200bff8
    lw t1, 0(t0)
    addi t1, t1, 512
    sw t1, 0(s6)
    sw zero, 4(s6)
    wfi
after_timer:
    li s0, 0x8000000b
    la s1, after_uart
    li s7, 0x10000000
    li s8, 0x0c200000
    li t0, 0x0c000000
    li t1, 1
    sw t1, 40(t0)               /* UART source 10 */
    li t0, 0x0c002000
    li t1, 1024
    sw t1, 0(t0)
    li t1, 1
    sw t1, 0(s8)                /* equal priority is masked */
    li t1, 2
    sw t1, 12(s7)               /* TX-ready level */
    li t1, 2048
    csrw mie, t1
    lw t0, 0(s8)
    li t1, 1
    bne t0, t1, fail
    sw zero, 0(s8)              /* releasing threshold takes pending IRQ */
after_uart:
    li t0, 10
    bne t0, s4, fail
    lw t0, 4(s8)
    bnez t0, fail
    /* The scene extension and all three GPU pages still work after traps. */
    .word 0xcc81f057
    li t1, 7
    .word 0x5e0341d7
    li t0, 0x10004000
    lw t2, 20(t0)
    bne t1, t2, fail
    li t0, 0x10005000
    lw t2, 0(t0)
    li t0, 0x10006000
    lw t2, 0(t0)
    bnez t2, fail
#ifdef PERF
    /* The clock and miss counters (improved-rv32imac/perf.fpr), as a program
     * sees them: they read through both CSR numbers, they move, and a write
     * changes nothing. The bench checks the counts themselves. */
    csrr t0, 0xB03              /* mhpmcounter3: clocks in a fetch */
    beqz t0, fail
    li t2, 0x20000000
    csrw 0xB03, zero
    csrr t1, 0xC03              /* hpmcounter3: the same counter */
    bleu t1, t0, fail
    csrr t0, 0xB08              /* data accesses started */
    lw t2, 0(t2)
    csrr t1, 0xB08
    addi t0, t0, 1
    bne t0, t1, fail
    csrr t0, 0xB09              /* split fetches */
    beqz t0, fail
    csrr t0, 0xB05              /* clocks in multiply or divide */
    li t1, 7
    mul t2, t1, t1
    div t2, t2, t1
    bne t2, t1, fail
    csrr t1, 0xB05
    addi t0, t0, 2              /* a divide alone takes more than two */
    bleu t1, t0, fail
    csrr t0, 0xB0A              /* clocks asleep */
    beqz t0, fail
    /* What retires, by kind: 5 branches of which 4 taken, one direct and
     * one indirect jump, counted between the two reads of each counter.
     * The reads themselves are CSR instructions and count as none. */
    /* A count is one clock late (perf.fpr), and a processor that takes two
     * clocks an instruction reads a counter in the clock after the
     * instruction before it retired. So the branch above must not be the
     * instruction before the first read. */
    nop
    nop
    csrr s2, 0xB0B              /* conditional branches */
    csrr s3, 0xB0C              /* taken ones */
    csrr s4, 0xB0D              /* direct jumps */
    csrr s5, 0xB0E              /* indirect jumps */
    li t0, 5
kinds:
    addi t0, t0, -1
    bnez t0, kinds              /* 5 branches, 4 taken (compressed) */
    j 1f                        /* a direct jump */
1:  la t1, 2f
    jr t1                       /* an indirect jump */
2:  csrr t0, 0xB0B
    sub t0, t0, s2
    li t1, 5
    bne t0, t1, fail
    csrr t0, 0xB0C
    sub t0, t0, s3
    li t1, 4                    /* the bne above was not taken */
    bne t0, t1, fail
    csrr t0, 0xB0D
    sub t0, t0, s4
    li t1, 1
    bne t0, t1, fail
    csrr t0, 0xB0E
    sub t0, t0, s5
    li t1, 1
    bne t0, t1, fail
    /* The last four read; the bench checks what they hold. */
    csrr t0, 0xB11
    csrr t0, 0xB12
    csrr t0, 0xC0F
    csrr t0, 0xC10
    /* The user-level names read the same counters. */
    csrr t0, 0xC0B
    csrr t1, 0xB0B
    bne t0, t1, fail
    csrr t0, 0xC0C
    csrr t1, 0xB0C
    bne t0, t1, fail
    csrr t0, 0xC0D
    csrr t1, 0xB0D
    bne t0, t1, fail
    csrr t0, 0xC0E
    csrr t1, 0xB0E
    bne t0, t1, fail
#endif
    li a0, 0x5555
finish:
    li a1, 0x00100000
    sw a0, 0(a1)
    j .
fail:
    li a0, 0x13333
    j finish
atomics:
    sw a0, 0(a1)
    lr.w.aq t0, (a1)
    bne t0, a0, fail
    li t0, 17
    sc.w.rl t1, t0, (a1)
    bnez t1, fail
    sc.w t1, a0, (a1)
    beqz t1, fail
    amoadd.w.aqrl t1, a0, (a1)
    bne t1, t0, fail
    lw t1, 0(a1)
    li t0, 24
    bne t1, t0, fail
    ret
.balign 4
handler:
    csrr t3, mcause
    bne t3, s0, fail
    csrr t4, mepc
    bne t4, s1, fail
    csrr t5, mtval
    bne t5, s2, fail
    addi s4, s4, 1
    bltz t3, interrupt
    csrw mepc, s3
    mret
interrupt:
    andi t3, t3, 15
    li t4, 3
    beq t3, t4, soft
    li t4, 7
    beq t3, t4, timer
    lw t4, 4(s8)
    li t5, 10
    bne t4, t5, fail
    sw zero, 12(s7)
    sw t4, 4(s8)
    mret
soft:
    sw zero, 0(s5)
    mret
timer:
    li t4, -1
    sw t4, 4(s6)
    mret
