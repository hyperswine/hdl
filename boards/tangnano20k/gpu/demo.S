# Fixed VL=3, SEW=16. Lane i represents vertex i.
.option norvc
.text
.global _start
_start:
    lui s0, 0x10000
    vsetivli zero,3,e16,m1,ta,ma
    li t0,16
    vslide1down.vx v1,v1,zero
    vslide1down.vx v1,v1,t0
    vslide1down.vx v1,v1,zero
    vslide1down.vx v2,v2,zero
    vslide1down.vx v2,v2,zero
    vslide1down.vx v2,v2,t0
    li t1,8
    li t2,3
    li t3,1
draw:
    # (x',y') = offset + [a b; b a] * (x,y)
    vmv.v.x v3,t1
    vmv.v.x v4,t1
    vmacc.vx v3,t2,v1
    vmacc.vx v3,t3,v2
    vmacc.vx v4,t3,v1
    vmacc.vx v4,t2,v2
wait:
    lw t4,0(s0)
    bnez t4,wait
    sw zero,0(s0)
    # Prepare the next pose while the rasterizer owns its snapshot.
    li t5,63
    sub t1,t5,t1
    neg t2,t2
    neg t3,t3
    j draw
