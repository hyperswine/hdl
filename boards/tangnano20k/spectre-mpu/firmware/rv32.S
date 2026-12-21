/* Leaf ABI for the pinned Builtin compiler's monomorphic RV32 output.
 * Immediate Int/Bool/Unit use the standard tags. Addr and I32 never
 * escape to generic code or heap objects, so carry their bits directly.
 * Only the explicitly listed operations are available. */
.section .text.entry,"ax"
.globl _start
_start:
    li sp, 0x20004000
#ifndef BOOT
    la t0, _load
    la t1, _begin
    la t2, _end
1:  lw t3, 0(t0)
    sw t3, 0(t1)
    addi t0, t0, 4
    addi t1, t1, 4
    bltu t1, t2, 1b
#endif
    call fpr_fn_main
#ifdef BOOT
    li t1, 24577  /* tagged 12288 */
    li t0, 0x20000000
    ble a0, t1, 1f
    li t0, 0x80040000
1:
    jr t0
#endif
#ifndef BOOT
    j .
    .section .text.fault,"ax"
#endif
.Ltrap:
    ebreak
    j .

#ifdef BOOT
/* The ROM only uses inlined, range-checked Int fast paths. */
.macro guard name
    .globl fpr_prim_fn_\name
    .set fpr_prim_fn_\name, .Ltrap
.endm
guard _x2b
guard _x2d
guard _x2a
guard _x3c
guard _x3c_x3d
guard _x3e
guard _x3e_x3d
#else
/* The backend sometimes calls a primitive directly, even for small
 * Ints. Reject a non-immediate or an out-of-range result. */
.macro ints name
    .section .text.int\name,"ax"
    .globl fpr_prim_fn_\name
fpr_prim_fn_\name:
    and t0, a0, a1
    andi t0, t0, 1
    beqz t0, .Ltrap
    srai a0, a0, 1
    srai a1, a1, 1
.endm
.macro tag
    slli t0, a0, 1
    srai t1, t0, 1
    bne a0, t1, .Ltrap
    ori a0, t0, 1
    ret
.endm
ints _x2b
    add a0, a0, a1
    tag
ints _x2d
    sub a0, a0, a1
    tag
ints _x2a
    mulh t0, a0, a1
    mul a0, a0, a1
    srai t1, a0, 31
    bne t0, t1, .Ltrap
    tag
ints _x2f
    beqz a1, .Ltrap
    div t0, a0, a1
    rem t1, a0, a1
    xor t2, a0, a1
    mv a0, t0
    beqz t1, 1f
    bgez t2, 1f
    addi a0, a0, -1
1:  tag
.macro cmp name, op
    ints \name
    \op a0, a1, 1f
    li a0, 10
    ret
1:  li a0, 266
    ret
.endm
cmp _x3c, blt
cmp _x3c_x3d, ble
cmp _x3e, bgt
cmp _x3e_x3d, bge
cmp _x21_x3d, bne
cmp _x3d_x3d, beq

#endif

.macro prim name
    .section .text.\name,"ax"
    .globl fpr_g_\name
fpr_g_\name:
.endm
prim Addr_x2enull_call1
    li a0, 0
    ret
prim Addr_x2eadd_call2
    srai a1, a1, 1
    add a0, a0, a1
    ret
prim Mem_x2eread8_call1
    lbu a0, 0(a0)
    slli a0, a0, 1
    ori a0, a0, 1
    ret
prim Mem_x2ewrite8_call2
    srai a1, a1, 1
    sb a1, 0(a0)
    li a0, 2
    ret
prim Mem_x2eread32_call1
    lw a0, 0(a0)
    ret
prim Mem_x2ewrite32_call2
    sw a1, 0(a0)
    li a0, 2
    ret
prim I32_x2etruncN_call1
    srai a0, a0, 1
    ret
prim I32_x2eneg_call1
    neg a0, a0
    ret
prim I32_x2enot_call1
    not a0, a0
    ret
prim I32_x2e_x3d_x3d_call2
    xor a0, a0, a1
    seqz a0, a0
    slli a0, a0, 8
    ori a0, a0, 10
    ret
.macro binary name, op
    prim I32_x2e\name\()_call2
    \op a0, a0, a1
    ret
.endm
binary and, and
binary or, or
binary xor, xor
.macro shift name, op
    prim I32_x2e\name\()_call2
    srai a1, a1, 1
    \op a0, a0, a1
    ret
.endm
shift shl, sll
shift shrU, srl
prim Mem_x2eread16_call1
    lhu a0, 0(a0)
    slli a0, a0, 1
    ori a0, a0, 1
    ret
prim I32_x2e_x21_x3d_call2
    xor a0, a0, a1
    snez a0, a0
    slli a0, a0, 8
    ori a0, a0, 10
    ret
binary _x2d, sub
binary _x2b, add

/* Address + offset forms fused by the Builtin backend. */
.section .text.indexed,"ax"
.globl fpr_prim_fn__x24mem_x2eread8at
fpr_prim_fn__x24mem_x2eread8at:
    srai a1, a1, 1
    add a0, a0, a1
    j fpr_g_Mem_x2eread8_call1
.globl fpr_prim_fn__x24mem_x2ewrite8at
fpr_prim_fn__x24mem_x2ewrite8at:
    srai a1, a1, 1
    add a0, a0, a1
    mv a1, a2
    j fpr_g_Mem_x2ewrite8_call2
.globl fpr_prim_fn__x24mem_x2eread32at
fpr_prim_fn__x24mem_x2eread32at:
    srai a1, a1, 1
    add a0, a0, a1
    lw a0, 0(a0)
    ret
.globl fpr_prim_fn__x24mem_x2ewrite32at
fpr_prim_fn__x24mem_x2ewrite32at:
    srai a1, a1, 1
    add a0, a0, a1
    sw a2, 0(a0)
    li a0, 2
    ret
