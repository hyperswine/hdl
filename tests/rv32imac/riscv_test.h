#ifndef HDL_RISCV_TEST_H
#define HDL_RISCV_TEST_H
#define RVTEST_RV32U
#define TESTNUM gp
#define RVTEST_CODE_BEGIN .section .text.init; .globl _start; _start:
#define RVTEST_CODE_END
#define RVTEST_DATA_BEGIN .balign 16
#define RVTEST_DATA_END
#define RVTEST_PASS li t4,0x10000000; li t5,0x5a; sw t5,0(t4); 1: j 1b
#define RVTEST_FAIL li t4,0x10000000; ori t5,TESTNUM,0x100; sw t5,0(t4); 1: j 1b
#endif
