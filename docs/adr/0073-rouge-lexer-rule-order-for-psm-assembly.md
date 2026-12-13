# 0073. Rouge lexer rule order for PSM assembly

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

X, y, pin and txe are also operands, so a jmp condition pattern that matches them as plain operands would win. The shift width and step count forms (w1 w4 w8, x8, xY) overlap with the register x.

## Decision

CONDS lists the longer forms first (osre|txe|pin|x|y, then [xy]--, x!=y, rxf with a (?![\w-]) guard), and the shift width rule (w\d+ | x(\d+|Y)) comes before the register x rule.

## Consequences

Reordering these rules makes conditions and shift widths highlight as plain operands.

## Source

docs/tools/rouge_lexers.rb (psm lexer CONDS and shift-width rule)
