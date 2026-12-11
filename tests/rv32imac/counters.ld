SECTIONS {
 .boot 0 : { *(.boot) }
 .ram 0x80000000 : AT(ADDR(.boot)+SIZEOF(.boot)) { *(.ram) }
 __ram_lma = LOADADDR(.ram);
 __ram_end = SIZEOF(.ram);
}
