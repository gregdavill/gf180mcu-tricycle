# 0070. draw.io helper module: logic symbol API and pin naming

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

The logic symbol section (IEEE Std 91 / ANSI Y32.14 distinctive shapes) is self-contained: nothing above it depends on it, so it merges cleanly. Each helper draws one symbol as a draw.io group and returns a Sym whose named pins are absolute coordinates, used as edge ends, for example ff = d.dff(100, 100, rst=True); d.edge((40, ff.d[1]), ff.d); g = d.gate('xor', 160, 90). gen_drawio_lib.py builds the shape library docs/diagrams/lib/tricycle.drawio.xml from the same helpers. Pin names: dff/latch d q clk (en rst); gate in0 in1 out (tbuf: in0 en out); mux in0..inN-1 sel out; icg en clk gclk; sync d q clk (rst0 rst1). Reset pins are active low (inversion bubble). The reset pin is called 'rst', not 'r', because Cell.r is the right edge.

## Decision

Pins are named as above. Embedded images use the draw.io style syntax without ';base64', because ';' separates style keys (the style is shape=image;...;image=data:image/<mime>,<b64>;).

## Consequences

Renaming pins breaks the figure scripts in docs/tools/figs and the generated shape library. Adding ';base64' to an image style truncates the data at the ';'.

## Source

docs/tools/dio.py (logic symbol section, Diagram image style, dff helper), docs/tools/gen_drawio_lib.py
