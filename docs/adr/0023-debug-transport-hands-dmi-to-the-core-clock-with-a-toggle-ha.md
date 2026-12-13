# 0023. Debug transport hands DMI to the core clock with a toggle handshake

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Dbg_dtm is the TCK domain; the debug module runs on the core clock. DTMCS is IR 0x10: version 1 (0.13 and 1.0), abits 7, idle hint. DMI is IR 0x11: {address[6:0], data[31:0], op[1:0]}.

## Decision

A DMI read or write is handed over with a toggle: req_* stay stable until ack_tgl matches req_tgl. A scan that starts while a request is in flight returns op = 3 (busy) and sets the sticky busy status, cleared by dmireset; the request in that scan is dropped and OpenOCD retries with more Run-Test/Idle cycles (the DTMCS idle field is the suggested count). Data registers have no reset: the shift register is loaded at Capture-DR and the request fields before req_tgl changes. req_tgl and the DTM's ack synchroniser are reset only by the power-on reset (por_n, the same rst_n_por that resets the debug module's synchroniser); TRST (and the reset escape of the cJTAG bridge) clears the sticky busy status but leaves the toggles alone, so a TAP reset never looks like a new request.

## Consequences

The request fields must be written before req_tgl toggles. The idle hint and busy behaviour are what OpenOCD relies on.

## Source

src/debug/dbg_dtm.sv (dbg_dtm; req_tgl, ack_tgl, dtmcs, busy)
