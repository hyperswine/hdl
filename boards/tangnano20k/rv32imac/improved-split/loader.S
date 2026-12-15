.global _start
_start:
 li s0,0x10000000
 li s1,0x80000000
 li a0,0x42
 call put
1: call get
 li t1,77
 beq a0,t1,memtest
 li t1,0x55
 bne a0,t1,1b
 call word
 mv s2,a0
 mv s3,s1
 add s4,s1,s2
2: call word
 sw a0,0(s3)
 addi s3,s3,4
 bltu s3,s4,2b
 mv s3,s1
3: lw s5,0(s3)
 li s6,4
4: mv a0,s5
 call put
 srli s5,s5,8
 addi s6,s6,-1
 bnez s6,4b
 addi s3,s3,4
 bltu s3,s4,3b
 call get
 li t1,0x47
 bne a0,t1,_start
 jr s1
get:
 lw t0,4(s0)
 andi t0,t0,2
 beqz t0,get
 lw a0,8(s0)
 ret
word:
 mv t3,ra
 li t4,4
 li t5,0
5: call get
 slli a0,a0,24
 srli t5,t5,8
 or t5,t5,a0
 addi t4,t4,-1
 bnez t4,5b
 mv a0,t5
 jr t3
put:
 lw t0,4(s0)
 andi t0,t0,1
 beqz t0,put
 sw a0,0(s0)
 ret
# Four uncached fill/verify passes, 2^21 words each.
memtest:
 li s2,0
 li s3,0x80800000
pass:
 li s4,0
 li s5,0
 andi t0,s2,1
 beqz t0,1f
 li s4,-1
1: andi t0,s2,2
 beqz t0,2f
 li s5,0x9e3779b9
 beqz s4,2f
 neg s5,s5
2: mv t1,s1
 mv t2,s4
3: sw t2,0(t1)
 add t2,t2,s5
 addi t1,t1,4
 bltu t1,s3,3b
 mv t1,s1
 mv t2,s4
 li s6,0
4: lw t3,0(t1)
 xor t3,t3,t2
 snez t3,t3
 add s6,s6,t3
 add t2,t2,s5
 addi t1,t1,4
 bltu t1,s3,4b
 addi a0,s2,48
 call put
 li s7,4
5: mv a0,s6
 call put
 srli s6,s6,8
 addi s7,s7,-1
 bnez s7,5b
 addi s2,s2,1
 li t0,4
 bltu s2,t0,pass
 j _start
