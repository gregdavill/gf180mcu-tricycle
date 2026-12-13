# 0040. soc_map.h is read by C, assembler and Python

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The base addresses of the SBUS register windows and memory windows are needed by the boot ROM (fw/boot), fw/lib/rom.h and the cocotb tests. One definition per base avoids copies that drift apart.

## Decision

The file is plain `#define NAME_BASE 0x...` lines, so the C compiler, the assembler (cpp) and Python (the cocotb tests parse the file with a regular expression) can all read it. ROM_BASE is the reset PC (and the origin in fw/boot/link.ld, see the layout ADR).

## Consequences

Keep one `#define NAME_BASE 0x...` per line with a plain hexadecimal value: no expressions, no continuation lines, no other macros of that form. A different style breaks the cocotb parser silently or at test start.

## Source

fw/lib/soc_map.h
