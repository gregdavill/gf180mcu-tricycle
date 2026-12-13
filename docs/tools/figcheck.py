#!/usr/bin/env python3
"""List figures too wide for the common scale.

At pdfwidth={diagram-scale} (62iw) one SVG px is 0.62 pt and the A4 text
width is 523 pt, so a figure fits only up to 843 px. A wider one is shrunk
to the text width and loses the common scale (smaller text and lanes).
Timing diagrams: ~140 px of name column + 20 px per slot -> <= 35 slots
(17 clock cycles), gap slots included. Timing and register diagrams print at {wave-scale} (56iw,
10% smaller), so the same 843 px limit keeps them the same size as each
other (they would fit up to 933 px).

usage: figcheck.py [svg ...]   (default: docs/build/gen/*.svg, docs/diagrams/*.svg)
exit 1 if any figure is too wide.
"""
import glob, os, re, sys

MAX_PX = 843
here = os.path.dirname(os.path.abspath(__file__))
files = sys.argv[1:] or sorted(glob.glob(os.path.join(here, '../build/gen/*.svg')) +
                               glob.glob(os.path.join(here, '../diagrams/*.svg')))
bad = 0
for f in files:
    head = open(f, encoding='utf-8', errors='replace').read()
    m = re.search(r'<svg\b[^>]*>', head, re.S)
    if not m:
        bad += 1
        print(f'{os.path.relpath(f)}: no <svg> tag')
        continue
    tag = m.group(0)
    w = re.search(r'\swidth=["\']([\d.]+)(px)?["\']', tag)
    if not w:
        vb = re.search(r'viewBox=["\'][\d.\-]+ [\d.\-]+ ([\d.]+)', tag)
        w = vb
    if w and float(w.group(1)) > MAX_PX:
        bad += 1
        print(f'{os.path.relpath(f)}: {float(w.group(1)):.0f} px > {MAX_PX} px')
print(f'{len(files)} figures, {bad} too wide' if bad else f'{len(files)} figures, all fit')
sys.exit(1 if bad else 0)
