OUTPUT_ARCH(riscv)
ENTRY(_start)
MEMORY { ROM (rx) : ORIGIN = 0, LENGTH = 8K  FAST (rw) : ORIGIN = 0x2000f000, LENGTH = 1K }
SECTIONS {
  .text : { KEEP(*(.text.entry)) *(.text .text.* .rodata .rodata.* .srodata .srodata.*) } > ROM
  .data : { *(.data .data.* .sdata .sdata.*) } > ROM
  .bss (NOLOAD) : { *(.bss .bss.* .sbss .sbss.* COMMON) } > FAST
  ASSERT(SIZEOF(.data) == 0, "the boot ROM cannot hold writable data")
}
