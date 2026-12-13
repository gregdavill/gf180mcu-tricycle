# 0029. The memory bridge assumes SERV byte selects are contiguous

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

A write to the memory window carries a 4-bit byte select. The request word needs the address of the first selected byte and the number of bytes (TYPE 1-4).

## Decision

The first selected byte k is the lowest set bit of m_sel, n is the popcount, and the request address is {m_adr[23:2], k}. This is only correct because the SERV cores (and the bus masters) issue contiguous byte selects (1, 2 or 4 bytes starting at their natural alignment). A read always uses k = 0, n = 4 (the whole word) and the bridge returns the selected bytes. A write with m_sel = 0 is acknowledged without a request.

## Consequences

(Inferred from the code.) A bus master that issues a non-contiguous select (for example 4'b1010) would write the wrong bytes: the bridge would send n bytes starting at k. A new master type needs a check or a split into several writes.

## Source

src/psm/psm_mem_bridge.sv (k, n, start in the memory access logic)
