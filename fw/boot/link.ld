MEMORY { ROM (rx) : ORIGIN = 0x40000000, LENGTH = 2048 }
SECTIONS {
    .text : { *(.text.start) *(.text*) *(.rodata*) *(.srodata*) } > ROM
    .romtab ORIGIN(ROM) + 0x78C : { KEEP(*(.romtab)) } > ROM
    /DISCARD/ : { *(.data*) *(.bss*) *(.sdata*) *(.sbss*) *(.comment) *(.riscv.attributes) }
}
ASSERT(SIZEOF(.text) <= 0x78C, "boot ROM code overlaps the jump table at 0x78C")
