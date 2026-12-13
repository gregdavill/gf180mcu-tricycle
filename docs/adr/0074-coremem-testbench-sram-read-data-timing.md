# 0074. Coremem testbench: SRAM read data timing

Status: Superseded by 0131 (the testbench was removed; cocotb/blocks tests the block)

## Context

The test checks COREMEM behind the serial bus with three byte-wide core SRAMs and a model of the byte port's debug module. Expected timing with no hold: a word write takes 4 cycles, a word read 5 cycles (busy high), also with hold = 0. The SRAM model follows the macro: read data changes 2 ns after the read edge and holds until the next read (cm_sel or the debug module's access). Hold pulses are applied at every cycle of a read, as long pulses and as random pulses (hold_mode 0 none, 1 one pulse of hold_len cycles starting hold_at cycles after busy rises, 2 random each cycle); the word read must still return the right bytes and a write must still land. Reads of a core that is not held, or does not exist, return 0.

## Decision

The model holds read data until the next read so that a hold pulse taking the byte port away mid-access exercises the data capture timing.

## Consequences

A model that changes data earlier hides hold-related capture bugs; changing the cycle counts requires updating the TRM and the checks together.

## Source

tb/coremem_tb.sv (byte-wide core SRAM model, debug module model)
