# 0035. Boot ROM loops and the mtvec target are word aligned

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Each ROM instruction is a separate bus fetch of about 60 clocks (TRM, ROM services). A 32-bit instruction that straddles a word boundary needs two fetches. mtvec holds a 4-byte aligned address, so a trap target must be word aligned.

## Decision

`.balign 4` before the `copy` label ("32-bit beqz and sw word aligned": the `beqz` and `sw` of the loop are 32-bit instructions kept in one word each), before the `1:` loop of `rom_flash_init` ("lw/sw word aligned: one fetch each"), and before `blank` ("an mtvec target during the boot").

## Consequences

Removing or moving a `.balign 4` makes the loops slower (an extra fetch for each straddling instruction, per iteration) and, for `blank`, makes mtvec point at a misaligned address. Code size grows by up to 2 bytes per directive; the boot code must still end below the jump table at 0x78C (the ASSERT in fw/boot/link.ld).

## Source

fw/boot/boot.S (copy loop in `record`, `blank`, copy loop in `rom_flash_init`)
