# 0012. Core reset and hold policy in proc_wrapper

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

A core is held in reset until SYSCTL releases it; MBIST also needs the core quiet; the debugger can claim a held core.

## Decision

The core is held in reset until i_run is set. The debugger can claim a held core: it leaves reset while the debugger wants it halted (halt request, halt on reset, halted) and halts at its first fetch; resumed, it goes back into reset until SYSCTL releases it. A single step runs first: dbg_hold covers stepping. The reset is registered because SERV's reset is synchronous and gates the fetch request, so the reset logic is kept out of that path. A reset waits for the serial bus master to be idle with no request: a frame cut off would leave its crossbar window owned for good, and a late ack would reach the restarted core. While in reset the master's request is masked. Release is immediate. A core stuck in an access to a target that never answers is reset only by the chip reset (the PSM targets time out, src/psm). The byte port (COREMEM, or the debug module for a halted hart) takes the SRAM while it accesses it: the core is in reset, or halted at a fetch. COREMEM byte reads return the byte addressed in the previous cycle. The read enable gates the macro's port 2 clock, so q2 holds between reads (SERV takes the data in the cycle after ren). q2 is driven on the falling edge after the read edge. The interrupt line (SERV's timer interrupt input) is masked in Debug Mode (halted, or running the program buffer) and while stepping (dcsr.stepie = 0).

## Consequences

A core can hang indefinitely on a non-answering target until chip reset. Registering the reset adds a cycle of reset latency.

## Source

src/core/proc_wrapper.sv (held, dbg_hold, reset registering, byte port arbitration, SRAM port enables, interrupt masking)
