/* UART payload is contiguous in SDRAM. Startup copies the render loop
 * into unused scratch RAM so instruction fetches do not compete with DMA. */
ENTRY(_start)
SECTIONS {
  . = 0x80040000;
  .text : { KEEP(*(.text.entry)) *(.text .rodata .rodata.* .srodata*) }
  _load = ALIGN(., 4);
  /* 0x20000000..0x20000c00 is the monitor's scratch: tables below 0x800,
   * tile records and frame constants above. */
  .hot 0x20000c00 : AT(_load) {
    _begin = .;
    *(.hot .text.*)
    . = ALIGN(4);
    _end = .;
  }
  .data : { *(.data* .sdata*) }
  .bss : { *(.bss* .sbss* COMMON) }
  ASSERT(SIZEOF(.data) + SIZEOF(.bss) == 0, "no global storage")
  ASSERT(_end <= 0x20003000, "leave 4 KiB for stack")
  ASSERT(_load + SIZEOF(.hot) <= 0x8004f000, "monitor exceeds upload limit")
}
