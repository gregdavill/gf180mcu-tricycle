# 0068. PDF theme and diagrams share one scale; headings keep room for a register block

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The spec and TRM use the same theme as the gf180-sram-mbist datasheets: the default asciidoctor-pdf theme at 80% of its font sizes (body 8.4 pt, code 6.5 pt, captions 7 pt, smaller than the body), with narrower side margins, so that block and timing diagrams fit at one common scale ({diagram-scale}, docs/common/attributes.adoc). Heading min_height_after is 150: a heading starts a new page unless this much space is left below it. 150 is enough for a register heading, its sentence and a two-row bit-field diagram; the default "auto" only keeps the heading with its first block.

## Decision

Margins and font sizes are set so one diagram scale works for every figure; min_height_after 150 keeps a register heading with its bit-field diagram.

## Consequences

Changing margins or font sizes changes the diagram scale and the figure sizes in both documents. Lowering min_height_after lets register headings be stranded at the foot of a page.

## Source

docs/common/tricycle-theme.yml (page margins, base/code font sizes, heading min_height_after, caption)
