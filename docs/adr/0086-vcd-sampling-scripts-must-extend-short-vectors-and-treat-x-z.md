# 0086. VCD sampling scripts must extend short vectors and treat x/z per bit

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

VCD vectors drop leading bits: a vector whose leading bit is 0 or 1 is extended with 0, one whose leading bit is x or z is extended with x or z. The IO[3:0] nibble is z when nothing drives it and x when only some of its bits are driven. A pad bit of the testbench pad vector (psm_tb.pad, extmem_tb pad) is z when not driven.

## Decision

Ext() re-extends a truncated VCD value to its declared width using those rules; nib() maps the four IO bits to z (nobody drives) or x (partly driven); pin(n) takes one bit of the pad vector and reports z when undriven.

## Consequences

Reading VCD values without ext() mis-sizes vectors that start with 0 or with x/z. Both scripts carry identical copies, so a fix to one must be made in the other.

## Source

docs/wave/gen_extmem.py, docs/wave/gen_psm.py (ext, nib, pin)
