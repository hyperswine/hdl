/* Execute in BRAM. Stock crt0 clears SDRAM BSS but does not copy data. */
OUTPUT_ARCH(riscv)
ENTRY(_start)
MEMORY {
  ROM (rx) : ORIGIN = 0, LENGTH = 32K
  RAM (rw) : ORIGIN = 0x80000000, LENGTH = 8M
}
SECTIONS {
  .text : { KEEP(*(.text.entry)) *(.text .text.*) } > ROM
  .rodata : { *(.rodata .rodata.* .srodata .srodata.*) } > ROM
  .data : { *(.data .data.* .sdata .sdata.*) } > RAM
  ASSERT(SIZEOF(.data) == 0, "initialized RAM requires a copy routine")
  .bss (NOLOAD) : {
    . = ALIGN(16); _bss_start = .;
    PROVIDE(__global_pointer$ = . + 0x800);
    *(.bss .bss.* .sbss .sbss.* COMMON)
    . = ALIGN(16); _bss_end = .;
  } > RAM
  _heap_start = .;
  _stack_top = ORIGIN(RAM) + LENGTH(RAM);
  _heap_end = _stack_top - 64K;
  ASSERT(_heap_start + 4K <= _heap_end, "insufficient heap")
}
