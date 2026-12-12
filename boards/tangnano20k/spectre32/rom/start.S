# Reset vector, and where a trap lands while mtvec is 0.
    .section .text.entry,"ax"
    .globl _start
_start:
    li sp, 0x20010000
    call rom_main

# Enter the program as a reset would: registers zero, trap state clear, interrupts off.
    .text
    .globl run
run:
    csrw mtvec, zero
    csrw mscratch, zero
    csrw mie, zero
    csrw mcause, zero
    csrw mtval, zero
    csrw mstatus, zero
    li t0, 0x80000000
    csrw mepc, t0
    fence.i
.irp r, 1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
    li x\r, 0
.endr
    mret
