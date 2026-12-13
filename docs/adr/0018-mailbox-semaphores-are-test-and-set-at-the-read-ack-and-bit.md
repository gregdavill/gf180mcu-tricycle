# 0018. Mailbox semaphores are test-and-set at the read ack and bit-serial

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The boot ROM uses MSG[n] as core n's entry address and PEND[n] to release it (fw/boot/boot.S).

## Decision

Bit serial, like SYSCTL: write data bits land in their register bit as the frame arrives (bidx), reads pick a bit per response beat; there is no data buffer. The test-and-set happens at the read's ack, and the old value is answered; a debugger read (s_dbg) only looks and does not set.

## Consequences

The semaphore value must be latched before the read so the response is the old value.

## Source

src/mailbox/mailbox.sv (SEM, MSG, PEND)
