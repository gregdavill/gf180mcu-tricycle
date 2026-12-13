# 0028. The memory bridge drains the PSM RX stream while disabled

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The bridge takes response words from the PSM RX FIFO through the stream port. While CTRL.EN = 0 (reset state, after a timeout, or when software disables it) no request is waiting for a response.

## Decision

Rxs_ready = (state == RSP) || !en. With EN = 0 the bridge accepts and discards every word the PSM program pushes into the RX stream, so the stream does not stall. With EN = 1 it takes a word only while it waits for a response. One request is in flight at a time and writes are posted (acknowledged once the request word and the data word are in the TX FIFO).

## Consequences

A timeout clears EN, so a late response to the abandoned request is discarded until software enables the bridge again (src/psm/README.md: reset the PSM, then clear STATUS.TIMEOUT, then enable). The source comment gives no reason for the drain; the likely purpose is that the PSM program is never blocked on a full RX FIFO while the bridge is off.

## Source

src/psm/psm_mem_bridge.sv (rxs_ready)
