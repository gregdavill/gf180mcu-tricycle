# 0117. ROM signature: MISR with an optional second (down) pass, sampled half a cycle after the ROM's falling edge

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

ROM macros drive q on the falling edge after the read. Errors that cancel in a one-direction MISR pass must be caught.

## Decision

The data of a read issued in cycle t (edge at the end of t) is sampled into the MISR at the end of t+1; q has half a cycle into the MISR (one XOR level), the same half cycle that functional logic registering f_q has. With ud = 1 an up pass is followed by a down pass into the same signature (2 reads per address): an error pair that cancels in one direction cannot cancel in the other. FLUSH enters the last word. A one-address range (lo = hi, ud = 0) gives sig = M(SIG_SEED) ^ q, so the signature register doubles as a read-out of a single word. At DONE the signature is compared with MB_EXP (FAIL = sig != EXP); the raw signature is in MB_STATUS so a host can compare sub-ranges itself. CLK_GATE = 0 drives m_clk = clk and relies on m_ce (the ROM_<D>x<W> macros gate their clock internally from ce); CLK_GATE = 1 adds a clock gate on the ROM clock (one edge per read) for a ROM without a chip enable. Elaboration checks use an undefined module name (mbist_rom_error_*) so a bad size fails the build.

## Consequences

SIG_POLY 0x04C1_1DB7 is primitive; the TRM host algorithm (MISR model) must stay in step with the engine.

## Source

Src/mbist/mbist_rom_engine.sv, src/mbist/mbist_rom.sv (CLK_GATE, m_clk)
