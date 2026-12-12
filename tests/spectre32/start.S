    .section .text.entry,"ax"
    .globl _start
_start:
    la sp, _stack_top
    la t0, _bss_start
    la t1, _bss_end
1:  bgeu t0, t1, 2f
    sw zero, 0(t0)
    addi t0, t0, 4
    j 1b
2:  call main
    beqz a0, 3f
    slli a0, a0, 16
    li t0, 0x3333
    or a0, a0, t0
    j 4f
3:  li a0, 0x5555
4:  li t0, 0x00100000
    sw a0, 0(t0)
5:  j 5b
