# Wio-SX1262 cold-start diagnostic. No TX/RX. No stack.
.section .text
.global _start
_start:
    lui s0, 0x10000
    li t0, 4
    sw t0, 4(s0)
    call delay
    li t0, 12
    sw t0, 4(s0)
    call delay

    li s4, 0xf1
    call status
    mv s1, a0
    call errors
    slli s1, s1, 16
    or s1, s1, a0

    li s4, 0xf2
    li a1, 0x97020001         # DIO3 1.8 V, 0x000140 ticks (5 ms)
    li a2, 32
    call begin
    li a1, 0x40000000
    li a2, 8
    call shift
    call finish
    li s4, 0xf3
    li a1, 0x07000000         # ClearDeviceErrors
    li a2, 24
    call transfer
    li s4, 0xf4
    li a1, 0x80010000         # SetStandby(XOSC) actually starts TCXO
    li a2, 16
    call transfer
    li s4, 0xf5
    call status
    mv s2, a0
    call errors
    slli s2, s2, 16
    or s2, s2, a0

    # The UART samples every 2^22 clocks at 54 MHz (2^21 at 27).
    # Each tagged nibble stays visible for at least one full interval.
report:
    mv a3, s1
    li a4, 0x10
    call send
    mv a3, s2
    call send
    j report
send:
    li a5, 6
1:  srli t0, a3, 20
    andi t0, t0, 15
    or t0, t0, a4
    sw t0, 0(s0)
    rdcycle t1
    li t2, 0x401000
2:  rdcycle t3
    sub t3, t3, t1
    bltu t3, t2, 2b
    addi a4, a4, 16
    slli a3, a3, 4
    addi a5, a5, -1
    bnez a5, 1b
    ret

delay:
    li t1, 6000
1:  addi t1, t1, -1
    bnez t1, 1b
    ret
status:
    li a1, 0xc0000000
    li a2, 16
    j transfer
errors:
    li a1, 0x17000000
    li a2, 32
transfer:
    mv s3, ra
    call begin
    call finish
    li t0, 16
    beq a2, t0, 1f
    slli a0, a0, 16
    srli a0, a0, 16
    jr s3
1:  andi a0, a0, 255
    jr s3
finish:
    li t0, 12
    sw t0, 4(s0)
    ret
begin:
    li t1, 120000
1:  lw t2, 8(s0)
    andi t2, t2, 2
    beqz t2, shift
    addi t1, t1, -1
    bnez t1, 1b
    sw s4, 0(s0)              # stuck BUSY: report stage
2:  j 2b
shift:
    mv t2, a2
    li a0, 0
1:  srli t0, a1, 30
    andi t0, t0, 2
    ori t0, t0, 8
    sw t0, 4(s0)
    ori t3, t0, 1
    sw t3, 4(s0)
    lw t4, 8(s0)
    andi t4, t4, 1
    slli a0, a0, 1
    or a0, a0, t4
    sw t0, 4(s0)
    slli a1, a1, 1
    addi t2, t2, -1
    bnez t2, 1b
    ret
