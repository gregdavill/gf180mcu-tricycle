# 0071. Figure checker reads the whole SVG file

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Draw.io puts a long content= attribute before width= in the svg element.

## Decision

The checker reads the whole file and matches the svg start tag with a regular expression instead of looking at a fixed number of leading bytes.

## Consequences

Reading only a file prefix would miss width/height on draw.io exports.

## Source

docs/tools/figcheck.py (header scan of each docs/diagrams/*.svg)
