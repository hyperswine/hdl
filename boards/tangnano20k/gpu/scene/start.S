.section .text.entry,"ax"
.globl _start
_start:
    li sp, 0x20004000
    call main
1:  j 1b
