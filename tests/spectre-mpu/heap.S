/* Reproduce the 72 MHz pipe7 classifier store at 0x800003f8.
 * Reuse only the two instruction sequences through that store.
 * The original routine continues into a free list. Check its base
 * register and the stored bin number here instead. */
.section .text
.option norelax
.globl _start
_start:
 la t0,trapped
 csrw mtvec,t0
 li sp,0x80007800
 li s2,0x80004400
 li s3,100000
 /* Direct-cache aliases for insert, log2_word and the store line. */
 li s4,0x800023c0
 li s5,0x800022a0
 li s6,0x800023e0
 li s7,0
/* Alternate sizes 16 and 1024, bin indices 1 and 32. */
again:
 li t0,16
 li s8,1
 andi t1,s3,1
 beqz t1,small
 li t0,1024
 li s8,32
small:
 sw t0,0(s2)
 sw zero,28(s2)
 beqz s7,warm
 lw t0,0(s4)
 lw t0,0(s5)
 lw t0,0(s6)
warm:
 mv a0,s2
 jal ra,insert
 lw t0,28(s2)
 bne t0,s8,failed
 addi s3,s3,-1
 bnez s3,again
 bnez s7,done
 li s7,1
 li s3,100000
 j again
done:
 la t0,ok
 j send
.balign 4
trapped:
#ifdef DETAIL
 j report
 .space 8
#else
 la t0,trap
 j send
#endif
failed:
 la t0,bad
send:
 li t1,0x10000000
next:
 lbu t2,0(t0)
 beqz t2,stop
wait:
 lw t3,4(t1)
 andi t3,t3,1
 beqz t3,wait
 sw t2,0(t1)
 addi t0,t0,1
 j next
stop:
 j stop
ok: .asciz "HEAP PASS\n"
bad: .asciz "HEAP FAIL\n"
trap: .asciz "HEAP TRAP\n"
#ifdef DETAIL
/* Record mepc, mtval, mcause, saved base, phase and loop count.
 * Keep this handler outside the two instruction sequences. */
.org 0x100
report:
 csrr s9,mepc
 csrr s10,mtval
 csrr s11,mcause
 li t1,0x10000000
 mv a0,s9
 jal ra,hex
 mv a0,s10
 jal ra,hex
 mv a0,s11
 jal ra,hex
 mv a0,s1
 jal ra,hex
 mv a0,s7
 jal ra,hex
 mv a0,s3
 jal ra,hex
 la t0,trap
 j send
hex:
 li t3,8
digit:
 srli t4,a0,28
 slli a0,a0,4
 li t5,10
 bltu t4,t5,numeric
 addi t4,t4,39
numeric:
 addi t4,t4,48
 jal t6,emit
 addi t3,t3,-1
 bnez t3,digit
 li t4,32
 jal t6,emit
 ret
emit:
 lw t5,4(t1)
 andi t5,t5,1
 beqz t5,emit
 sw t4,0(t1)
 jr t6
#endif
.org 0x2b2
log2_word:
 srli a5,a0,16
 li a4,16
 bnez a5,1f
 li a4,0
 mv a5,a0
1:
 srli a3,a5,8
 beqz a3,2f
 addi a4,a4,8
 mv a5,a3
2:
 srli a3,a5,4
 beqz a3,3f
 addi a4,a4,4
 mv a5,a3
3:
 srli a3,a5,2
 beqz a3,4f
 addi a4,a4,2
 mv a5,a3
4:
 srli a5,a5,1
 add a0,a5,a4
 ret
.org 0x3ca
insert:
 addi sp,sp,-16
 sw s0,8(sp)
 lw s0,0(a0)
 sw s1,4(sp)
 mv s1,a0
 srli s0,s0,4
 mv a0,s0
 sw ra,12(sp)
 c.jal log2_word
 li a5,2
 li a3,0
 bgeu a5,a0,5f
 addi a3,a0,-2
 addi a0,a0,-3
 srl s0,s0,a0
 addi s0,s0,-8
5:
 slli a5,a3,3
 add a4,a5,s0
 sw a4,28(s1)
 bne s1,s2,failed
 lw ra,12(sp)
 lw s0,8(sp)
 lw s1,4(sp)
 addi sp,sp,16
 ret
