# 0069. WaveDrom diagrams are rendered by a local wavedrom-cli replacement with a fixed geometry

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Asciidoctor-diagram calls this script in place of wavedrom-cli (same --input / --svg arguments). It is taken from the gf180-sram-mbist datasheets so the figures of both projects look the same. It differs from plain wavedrom-cli: it uses the "narrow" skin (half-width time slots) restyled with monospace text, thicker traces, a light grid and data colours matching the draw.io block diagrams; register (bit-field) diagrams get a fixed width per bit (BIT_W 40 px) so all registers share one scale, and names too long for their field are rotated; every timing diagram has hscale 1 (a configured hscale is ignored with a message) and a lane-name column of at least NAME_COL (120) px, so a time slot and a lane have the same size in every figure at the common {diagram-scale}; all styles are written inline (no <style>, no classes) because asciidoctor-pdf (prawn-svg) renders that reliably.

## Decision

The name-column width is enforced by replacing render-signal.js in the module cache with a copy where lane.xg uses Math.max(xmax, NAME_COL); the script throws if the patch text no longer matches. The font is the documents' monospace font (M+ 1mn in the PDF theme); onml does not escape attribute values, so the quotes in FONT are pre-escaped (&quot;). Data brick fills for '3'..'9' and register field types 2..8 use the draw.io palette: yellow, orange, blue, cyan, green, purple, red. Text width is estimated as characters * FONT_PX * 0.52 because the M+ 1mn advance is 0.5 em. Register hspace is lane bits * BIT_W + 9 (margins 4 + 4 + 1). bit-field draws its lines with an inline stroke-width of 1 or 1.2; both are rewritten to 1.3 to match the timing traces. bit-field draws field outlines before the field fills; with opaque fills the outlines must come last, so the black-stroke group is moved to the end of its parent. The <style> element is dropped after its rules have been inlined.

## Consequences

A wavedrom or wavedrom-cli upgrade that changes render-signal.js, the stroke widths or the group order breaks the patch (the script aborts) or the look of the figures. Changing FONT_PX, BIT_W or NAME_COL changes figure sizes in both documents.

## Source

docs/tools/wavedrom-cli (NAME_COL render-signal patch, FONT, FILLS, textW, prepReg, STROKE_ATTR, inlineStyles)
