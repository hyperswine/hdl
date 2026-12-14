# Tang Nano 20K / Wio-SX1262. 30 test packets then standby.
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
    li s4, 0xfd
    la s5, setup
    call commands
    call errors
    bnez a0, failed
    li s6, 0
packet:
    rdcycle s7
    la s5, transmit
    call commands
poll:
    li a1, 0x12000000        # GetIrqStatus
    li a2, 32
    call transfer
    andi t0, a0, 0x200
    bnez t0, failed
    andi t0, a0, 1
    bnez t0, sent
    rdcycle t1
    sub t1, t1, s7
    li t2, 54000000
    bltu t1, t2, poll
failed:
    li t0, 0xfe
    sw t0, 0(s0)
halt:
    j halt
sent:
    call errors
    bnez a0, failed
    addi s6, s6, 1
    sw s6, 0(s0)
    li t0, 30
    beq s6, t0, halt
    li t2, 162000000         # 3 s at 54 MHz, 6 s at 27 MHz
1:  rdcycle t1
    sub t1, t1, s7
    bltu t1, t2, 1b
    j packet

# Each table entry has a length byte, then one NSS-framed command.
commands:
    mv s8, ra
next:
    lbu s9, 0(s5)
    beqz s9, end
    addi s5, s5, 1
    lbu a1, 0(s5)
    slli a1, a1, 24
    li a2, 8
    call begin
more:
    addi s5, s5, 1
    addi s9, s9, -1
    beqz s9, deselect
    lbu a1, 0(s5)
    slli a1, a1, 24
    call shift
    j more
deselect:
    call finish
    j next
end:
    jr s8
delay:
    li t1, 6000
1:  addi t1, t1, -1
    bnez t1, 1b
    ret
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

.balign 4
setup:
    .byte 5,0x97,2,0,1,0x40      # TCXO 1.8 V, 5 ms
    .byte 3,0x07,0,0             # clear cold start errors
    .byte 2,0x89,0x7f           # calibrate
    .byte 2,0x9d,1              # DIO2 drives TX switch, RF_SW stays low
    .byte 2,0x8a,1              # LoRa
    .byte 3,0x98,0xe1,0xe9      # image calibration 902-928 MHz
    .byte 5,0x86,0x39,0x90,0,0  # 921 MHz
    .byte 5,0x95,4,7,0,1        # SX1262 PA
    .byte 3,0x8e,0xf7,4         # -9 dBm, 200 us ramp
    .byte 5,0x8b,7,4,1,0        # SF7 BW125 CR4/5
    .byte 7,0x8c,0,12,0,8,1,0   # preamble 12, explicit, 8 bytes, CRC, normal IQ
    .byte 3,0x8f,0,0
    .byte 9,0x08,2,1,0,0,0,0,0,0 # poll TX_DONE and TIMEOUT
    .byte 10,0x0e,0
    .ascii "TANG20K!"
    .byte 0
transmit:
    .byte 3,0x02,0xff,0xff
    .byte 4,0x83,0,0x40,0       # 256 ms timeout
    .byte 0
