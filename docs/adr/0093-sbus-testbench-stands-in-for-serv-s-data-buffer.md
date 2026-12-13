# 0093. SBUS testbench stands in for SERV's data buffer

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The testbench stands in for SERV's data buffer (bufreg2: a 32-bit shift register, bit 0 out, sd in at the top) and for the peripherals behind the ports (a buffered register file). SERV holds stb until ack or err. The crossbar's window 0 state (arrays are not dumped to the VCD) and the byte write's word are copied to plain wires for the sampler.

## Decision

Model the master side like SERV so the frame timing is the real one, and mirror array contents on wires.

## Consequences

A change to how SERV drives the SBUS master (stb hold, shift direction) must be mirrored here.

## Source

docs/wave/sbus_tb.sv (bufreg2 stand-in, regs, stb), docs/wave/gen_sbus.py
