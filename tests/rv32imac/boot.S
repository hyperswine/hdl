# Built into BRAM. The program reports 0x5a only after every check passes.
.section .text
.globl _start
_start:
    li s0, 0x80000000
    li s1, 0x10000000
    li s2, 1
    # Force a 32-bit instruction starting in the upper half of a fetch word.
    .balign 4
    c.nop
    .option push
    .option norvc
    addi t0, zero, 17
    .option pop
    li t1, 17
    bne t0, t1, fail
    c.jal link_test
    j linked
link_test:
    c.jr ra
linked:
    li s2, 2
    li a0, 0x89abcdef
    sw a0, 0(s0)
    lw a1, 0(s0)
    bne a0, a1, fail
    lb a1, 3(s0)
    li t1, -119
    bne a1, t1, fail
    lhu a1, 2(s0)
    li t1, 0x89ab
    bne a1, t1, fail
    li a1, 0x1357
    sh a1, 2(s0)
    sb a1, 1(s0)
    lw a1, 0(s0)
    li t1, 0x135757ef
    bne a1, t1, fail
    # Exercise distant rows/banks and the last addressable word.
    li t2, 0x807ffffc
    sw a0, 0(t2)
    lw a2, 0(t2)
    bne a2, a0, fail
    lw a2, 0(s0)
    bne a2, t1, fail

    li s2, 3
    li a0, 0x80000001
    li a1, -3
.macro check op, expected
    \op a2, a0, a1
    li t1, \expected
    bne a2, t1, fail
.endm
    check mul, 0x7ffffffd
    check mulh, 1
    check mulhu, 0x7fffffff
    check mulhsu, 0x80000002
    check div, 715827882
    check rem, -1
    check divu, 0
    check remu, 0x80000001
    li a0, 0x80000000
    li a1, -1
    check div, 0x80000000
    check rem, 0
    li a1, 0
    check div, -1
    check rem, 0x80000000
    check divu, -1
    check remu, 0x80000000

    li s2, 4
    li a0, 9
    sw a0, 0(s0)
    lr.w.aq t1, (s0)
    bne t1, a0, fail
    sc.w.rl t1, zero, (s0)
    bnez t1, fail
    sc.w t1, a0, (s0)
    beqz t1, fail
    lr.w t1, (s0)
    sw a0, 0(s0)
    sc.w t1, zero, (s0)
    beqz t1, fail
.macro atomic op, operand, before, after
    li t0, \operand
    \op a2, t0, (s0)
    li t1, \before
    bne a2, t1, fail
    lw a3, 0(s0)
    li t1, \after
    bne a3, t1, fail
.endm
    atomic amoadd.w.aqrl, -10, 9, -1
    atomic amoand.w, 15, -1, 15
    atomic amoor.w, 32, 15, 47
    atomic amoxor.w, 3, 47, 44
    atomic amoswap.w, -8, 44, -8
    atomic amomin.w, 1, -8, -8
    atomic amomax.w, 1, -8, 1
    atomic amomaxu.w, -1, 1, -1
    atomic amominu.w, 17, -1, 17
    fence rw,rw
    # Execute a small subroutine from SDRAM.
    li s2, 5
    li t0, 0x03500513    # addi a0,x0,53
    sw t0, 0(s0)
    li t0, 0x00008067    # jalr x0,0(ra)
    sw t0, 4(s0)
    jalr ra, s0, 0
    li t0, 53
    bne t0, a0, fail
    li s2, 0x5a
fail:
    sw s2, 0(s1)
1:  j 1b
