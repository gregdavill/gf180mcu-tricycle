# 0115. The algorithms are a small ROM; each element is a 16-bit word

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Four algorithms (March C-, March SS, write background, read background) with up to MAX_OPS = 6 ops per element and up to 6 elements.

## Decision

Algorithms are a small combinational ROM, not a loadable program register. Element word: bit 15 = down, bits 14:12 = number of ops (0 marks the end of the algorithm), op k in bits [2k+1:2k] = {w, v} (w = write, v = inverted background). The background for data bit i of background k is bit (k-1) of i; k = 0 is solid. The next position (opi, addr, elem, next state) is computed once and shared by write, compare and resume.

## Consequences

A new algorithm is a new case entry; the op count field limits an element to 6 ops (clamped to MAX_OPS).

## Source

Src/mbist/mbist_engine.sv (function rom)
