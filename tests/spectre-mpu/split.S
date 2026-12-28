/* SDRAM probe. Preserve classifier JAL, compressed LUI and split ADDI.
 * First run hot. Then evict the lines on both sides via data aliases
 * 8192 bytes below the return site (direct 256 x 32 byte cache). */
.section .text
.option norelax
.globl _start
_start:
  la t0, trapped
  csrw mtvec,t0
  li s0,0
  li s1,9000
  la s2,aliases
  j begin
.balign 4
failed:
  la t0,bad
  j send
good:
  la t0,ok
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
bad: .asciz "SPLIT FAIL\n"
ok: .asciz "SPLIT PASS\n"
.org 0x100
trapped:
#ifdef READBACK
  /* Capture both lines before any UART or string traffic. */
  la t6,again
  lw a2,4(t6)
  lw a3,8(t6)
#endif
  csrr t4,mepc
  la t5,again
  addi t5,t5,6
  bne t4,t5,failed
  csrr t4,mcause
  li t5,2
  bne t4,t5,failed
  csrr t4,mtval
  li t5,0x32879793
  bne t4,t5,failed
#ifdef READBACK
  li t5,0x87936789
  bne a2,t5,badword
  li t5,0x84633287
  bne a3,t5,badword
#endif
  la t0,warm
  beqz s0,send
  la t0,cold
  j send
#ifdef READBACK
badword:
  la t0,badread
  j send
badread: .asciz "SPLIT FAIL data mismatch\n"
#endif
warm: .asciz "SPLIT FAIL hot 32879793\n"
#ifdef READBACK
cold: .asciz "SPLIT FAIL conflict 32879793 readback ok\n"
#else
cold: .asciz "SPLIT FAIL conflict 32879793\n"
#endif
.org 0x63c
aliases:
  .word ALIAS_WORD,0
.org 0x95e
callee:
  beqz s0,hot
  lw t0,FIRST_OFFSET(s2)
  lw t1,SECOND_OFFSET(s2)
hot:
  ret
.org 0x2630
begin:
  li s3,100000
  c.nop
.org 0x2638
again:
  jal ra,callee
  c.lui a5,2
  addi a5,a5,808
  bne a5,s1,failed
  addi s3,s3,-1
  bnez s3,again
  bnez s0,good
  li s0,1
  j begin
