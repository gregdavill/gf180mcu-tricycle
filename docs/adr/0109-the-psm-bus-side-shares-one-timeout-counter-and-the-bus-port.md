# 0109. The PSM bus side shares one timeout counter and the bus ports ignore the MBIST reset hold

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

An access the PSM has not acked after WAIT_MAX clks (TXF full, RXF empty, IMEM/DBG or a memory window access while the PSM is stopped) is answered with an error response without taking effect (no push or pop): the core takes an access fault. It sets the sticky STATUS.TIMEOUT bit (bit 12; write 1 to STATUS bit 12 to clear). While any PSM macro is in MBIST mode (mbist_mode) the PSM is held in reset, through one flop after mbist_mode.

## Decision

One counter serves both windows. When both have an access pending at once, the older one times out first (r_to has priority, m_to = m_wait && expire && !r_to) and the other restarts its count. The bus ports and the wait counter are not held in reset by MBIST: an access to either window while the PSM is held ends at once with an error response (no effect, STATUS.TIMEOUT unchanged), so a core is never left waiting on a PSM under test.

## Consequences

The memory window must stay on the same counter or it needs its own expiry logic.

## Source

Src/psm/psm_sbus.sv (wait_cnt, r_to, m_to, held, psm_rst_n, r_err, m_err)
