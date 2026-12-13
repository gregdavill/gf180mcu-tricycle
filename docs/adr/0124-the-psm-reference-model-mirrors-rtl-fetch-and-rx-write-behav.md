# 0124. The PSM reference model mirrors RTL fetch and RX write behaviour

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The model is compared cycle by cycle with the RTL (tb/psm_flash_test.py, tb/psm_psram_test.py).

## Decision

With fetch_ir the RTL decodes from an instruction register and resolves a JMP when it is fetched, one cycle before it executes: JMP PIN tests the pin sample of the previous cycle, JMP RXF tests RX full as of the start of the cycle, and a one-cycle MOV PC is followed by a bubble (one stall cycle) while the target is fetched. The RTL writes one RX word per cycle; the model counts in multi_push the cycles that need two writes (a stalled autopush word goes first so RX keeps the word order, and a word held in the RX write register after RX_OVERRUN counts as a write), because the RTL does not support them. The OSR starts empty (ocnt = 32), so the first OUT pulls. A FIFO push blocks while IN samples are still in flight (pending), to be deterministic. The last sample the state machine can use at cycle c is the one at rising edge c - 1 (avail = 2 * (c - 1)). For open-drain pins the output is low for 0 and released for 1; OE is single data rate, so it follows the first-half value.

## Consequences

Changing the RTL fetch, RX write or sample timing needs the same change in these model paths, or the cycle-exact comparison fails. Programs that need two RX writes in one cycle are reported by multi_push but behave differently in RTL.

## Source

Src/psm/tools/psm/sim.py (Psm.__init__ fetch_ir, multi_push, _rx_push, _rx_overrun path in the RX push code, _blocked FIFO case, _resolve_samples, _reset_sm, the open-drain branch of the pin output computation)
