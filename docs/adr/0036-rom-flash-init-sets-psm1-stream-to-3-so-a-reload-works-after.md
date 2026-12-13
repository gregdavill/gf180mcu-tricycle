# 0036. rom_flash_init sets PSM1 STREAM to 3 so a reload works after firmware used the FIFOs directly

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

`rom_flash_init` is called at boot and later by programs that loaded their own program into PSM1. Firmware can give the PSM1 TX and RX FIFOs to the bus (STREAM bits 0 and 1 = 0), and a reload must work in that case too.

## Decision

It first stops PSM1 (CTRL = 0x18: TX/RX flush, EN = 0), copies PSM_FLASH_WORDS words of `psm_prog` (fw/psm/flash.s assembled) to PSM1 IMEM at +0x400, then writes the (address, value) pairs of `psm_cfg`, which include STREAM = 3 (the bridge owns both FIFOs), then CTRL.EN, then clears the bridge STATUS.TIMEOUT (BR+0x04 = 1) and sets bridge EN and SEQ_EN (BR+0x00 = 3). Registers used: a0-a2, t0, t1. STREAM is written before EN because STREAM is locked while the PSM runs.

## Consequences

Any extra PSM1 setting that the flash program depends on must be added to `psm_cfg`; the ROM flash routines (rom_flash_cmd and the helpers) rely on this state and do not restore anything.

## Source

fw/boot/boot.S (rom_flash_init, psm_cfg); fw/lib/rom.h (rom_flash_init)
