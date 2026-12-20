# Two triangles per draw, X/Y components stored in six-element rows.
.option norvc
.text
.global _start
_start:
    lui s0,0x10000
    lui s1,0x20000
    addi s2,s1,16
    addi s3,s1,32
    vsetivli zero,6,e16,m1,ta,ma
    vle16.v v1,(s1)
    vle16.v v2,(s2)
    li t2,3
    li t3,1
draw:
    vle16.v v3,(s3)
    vle16.v v4,(s3)
    vmacc.vx v3,t2,v1
    vmacc.vx v3,t3,v2
    vmacc.vx v4,t3,v1
    vmacc.vx v4,t2,v2
wait:
    lw t4,0(s0)
    bnez t4,wait
    sw zero,0(s0)
    j draw
