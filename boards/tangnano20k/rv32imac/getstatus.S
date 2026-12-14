# Wio-SX1262 probe. No stack, SDRAM, RF configuration or transmission.
.section .text
.global _start
_start:
    lui s0, 0x10000
    li t0, 4                 # NSS high, NRST low
    sw t0, 4(s0)
    li t1, 6000              # at least 100 us even at 54 MHz
1:  addi t1, t1, -1
    bnez t1, 1b
    li t0, 12
    sw t0, 4(s0)
    li t1, 6000
2:  addi t1, t1, -1
    bnez t1, 2b

    li t1, 50000
wait_busy:
    lw t2, 8(s0)
    andi t2, t2, 2
    beqz t2, ready
    addi t1, t1, -1
    bnez t1, wait_busy
    li a0, 0xfd              # BUSY timeout
    j report

ready:
    li t1, 0xc000            # GetStatus followed by NOP
    li t2, 16
    li a0, 0
bit_loop:
    srli t0, t1, 14
    andi t0, t0, 2           # bit 15 -> MOSI
    ori t0, t0, 8            # keep NRST high, NSS low
    sw t0, 4(s0)
    ori t3, t0, 1
    sw t3, 4(s0)             # mode 0 rising edge
    lw t4, 8(s0)
    andi t4, t4, 1
    slli a0, a0, 1
    or a0, a0, t4
    sw t0, 4(s0)             # falling edge
    slli t1, t1, 1
    addi t2, t2, -1
    bnez t2, bit_loop
    li t0, 12
    sw t0, 4(s0)
    andi a0, a0, 255         # second byte only
    bnez a0, report
    li a0, 0xfe              # zero would silence the UART
report:
    sw a0, 0(s0)
3:  j 3b
