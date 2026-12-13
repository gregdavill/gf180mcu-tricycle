# 0038. rom_flash_cmd packs the transaction into 32-bit bridge commands and keeps CS low across them

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The PSM1 bridge command registers (CMD_DATA at +0x10, CMD at +0x14, RSP at +0x18) take at most 32 bits out per command. A flash transaction (opcode, address, mode byte, dummy clocks, data out) can be longer, and CS must stay low from the first to the last bit.

## Decision

`fl_bits` shifts the bits MSB first into a command word (t3 = bits, t4 = count, t5 = CONT flag, t1 = bridge, link in t0). When 32 bits are full and one more bit arrives, the full word goes out with HOLD (bit 16, CS stays low after it) and, from the second command on, CONT (bit 21, no CS high before it); only then is the next bit shifted in, so the last command always exists and can carry the remaining bits. After the last field `rom_flash_cmd` left-aligns the pending bits (shift by 32 - count), writes CMD_DATA, and writes CMD with NOUT - 1 = count - 1, NIN = rx_len bits shifted to bit 11 (rx_len << 11), the CONT flag, and no HOLD, so CS goes high after it. It returns RSP, the bytes in, right-aligned with the first one highest.

## Consequences

A full command is only sent when another bit follows, so a transaction of exactly 32 bits sends one command, not two. rx_len above 4 is not checked (TRM). The bridge command format (HOLD, CONT, NOUT, NIN fields) must stay as described.

## Source

fw/boot/rom_rt.S (fl_bits, rom_flash_cmd)
