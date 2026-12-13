# 0084. PSM PSRAM test limits

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The longest CS-low time is checked in halves of the clock; a timeout of about 4 us at 50 MHz, also in halves. At clock k the quad data {IO1, IO0} is in bits [31-2k:30-2k] of the word.

## Decision

The test checks CS-low duration and the bit placement of the 2-bit data per clock against these numbers.

## Consequences

Changing the PSM program timing or the data bit order requires changing them.

## Source

tb/psm_psram_test.py (transaction checks)
