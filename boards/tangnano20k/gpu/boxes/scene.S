# Orthographic projection of axis-aligned boxes.
# A unit step along X, Z, Y projects to (2,1), (-2,1), (0,-2).
.option norvc
.text
.global _start
_start:
    lui s0,0x10000
frame:
    lw t0,0(s0)
    bnez t0,frame
    sw zero,0(s0)             # clear and start the frame timer
    la s1,scene
    la s2,scene_end
box:
    lbu t0,0(s1)              # x
    lbu t1,1(s1)              # z
    lbu t2,2(s1)              # elevation
    lbu s5,3(s1)              # width
    lbu s6,4(s1)              # depth
    lbu s7,5(s1)              # height
    lbu s8,6(s1)              # texture
    sub s3,t0,t1
    slli s3,s3,1
    addi s3,s3,128
    add s4,t0,t1
    addi s4,s4,108
    add t2,t2,s7
    slli t2,t2,1
    sub s4,s4,t2              # top vertex
    beqz s7,top
    # Left face starts at the top +Z corner.
    slli a2,s5,1
    mv a3,s5
    li a4,0
    slli a5,s7,1
    slli t0,s6,1
    sub a0,s3,t0
    add a1,s4,s6
    ori a6,s8,8
    jal ra,face
    # Right face starts at the top +X+Z corner and goes towards -Z.
    slli a2,s6,1
    neg a3,s6
    li a4,0
    slli a5,s7,1
    sub t0,s5,s6
    slli t0,t0,1
    add a0,s3,t0
    add a1,s4,s5
    add a1,a1,s6
    ori a6,s8,16
    jal ra,face
top:
    mv a0,s3
    mv a1,s4
    slli a2,s5,1
    mv a3,s5
    slli a4,s6,1
    neg a4,a4
    mv a5,s6
    mv a6,s8
    jal ra,face
    addi s1,s1,7
    bltu s1,s2,box
finish:
    lw t0,0(s0)
    bnez t0,finish
    li t0,2
    sw t0,0(s0)
    j frame

# O=(a0,a1), U=(a2,a3), V=(a4,a5). Ux,Vy positive, Vx nonpositive.
# Queue an affine face with bounding rectangle and reciprocal area.
face:
    mul t0,a2,a5
    mul t1,a3,a4
    sub t0,t0,t1
    li t1,4194304
    divu t1,t1,t0
    slli t1,t1,16
    or t1,t1,t0
wait:
    lw t0,0(s0)
    bnez t0,wait
    sw t1,20(s0)
    sw a6,24(s0)
    slli t0,a1,8
    or t0,t0,a0
    sw t0,4(s0)
    slli t0,a3,8
    or t0,t0,a2
    sw t0,8(s0)
    andi t0,a4,255
    slli t1,a5,8
    or t0,t0,t1
    sw t0,12(s0)
    add t0,a0,a4
    add t1,a0,a2
    slli t1,t1,16
    or t0,t0,t1
    srai t1,a3,31
    and t2,a3,t1
    add t3,a1,t2
    slli t3,t3,8
    or t0,t0,t3
    sub t3,a3,t2
    add t3,t3,a1
    add t3,t3,a5
    slli t3,t3,24
    or t0,t0,t3
    sw t0,16(s0)
    li t0,1
    sw t0,0(s0)
    ret

scene:
    .include "layout.inc"
scene_end:
