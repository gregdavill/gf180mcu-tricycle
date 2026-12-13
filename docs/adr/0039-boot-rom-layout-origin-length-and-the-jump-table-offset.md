# 0039. Boot ROM layout: origin, length and the jump table offset

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The ROM is the ROM_2048x8 macro, 2048 bytes, on the serial bus register window 0 at 0x40000000, the reset address of every core. The jump table entry addresses must stay the same in later ROM versions (TRM).

## Decision

Link.ld cannot include soc_map.h, so ORIGIN = 0x40000000 and LENGTH = 2048 are written out and must equal ROM_BASE and the macro size. `.text` (boot, run time, rodata) starts at the origin; `.romtab` (the rom_flash_default descriptor at 0x78C and the header and jump table at 0x7A0) is placed at the fixed offset 0x78C; an ASSERT fails the link if the code grows past 0x78C.

## Consequences

A change of ROM_BASE or of the macro size needs link.ld changed as well. The code (0x000-0x78B, currently with 40 bytes free) cannot grow into the table; new entries are only appended after the last one (8 bytes, 2 entries, are left up to 0x7FF).

## Source

fw/boot/link.ld; fw/lib/soc_map.h (ROM_BASE)
