#!/usr/bin/env python3
"""Generate the draw.io shape library docs/diagrams/lib/tricycle.drawio.xml.

The entries are drawn by the helpers of dio.py (the same code that the
figure scripts in docs/tools/figs use), so the library and the generated
figures share one style definition. Open it in draw.io desktop with
File > Open Library (or drag the file into the shape panel).

usage: gen_drawio_lib.py [out.xml]
"""
import json
import os
import sys
from xml.sax.saxutils import escape

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dio import Diagram, FILLS, OUT_DIR  # noqa: E402

OX, OY = 10, 10


def entries():
    """[(title, fn(d) -> Cell | (w, h))]; fn draws at (OX, OY)."""
    e = []

    def add(title, fn):
        e.append((title, fn))

    for k in ('green', 'blue', 'yellow', 'orange', 'purple', 'grey'):
        add(f'Block {k}', lambda d, k=k: d.block(k, OX, OY, 120, 50, fill=k))
    add('Block white (register)', lambda d: d.block('register', OX, OY, 120, 50, fill='white'))
    add('Block bold title', lambda d: d.block('block', OX, OY, 120, 50, fill='green', bold=True,
                                              valign='top'))
    add('Region', lambda d: d.region('clock domain', OX, OY, 200, 120, fill='green'))
    add('Pad', lambda d: d.pad('PAD', OX, OY))
    add('State', lambda d: d.state('IDLE', OX, OY))
    add('Text note', lambda d: d.text('note', OX, OY, 60, 20))
    add('Signal arrow', lambda d: d.edge((OX, OY), (OX + 80, OY)))
    add('Bus arrow', lambda d: d.edge((OX, OY), (OX + 80, OY), bus=True))
    add('Control arrow (dashed)', lambda d: d.edge((OX, OY), (OX + 80, OY), dashed=True))
    add('Error arrow (red)', lambda d: d.edge((OX, OY), (OX + 80, OY), red=True))
    add('Wire (no arrow)', lambda d: d.line((OX, OY), (OX + 80, OY)))
    add('Inversion bubble', lambda d: d.bubble(OX + 4, OY + 4))

    add('D flip-flop (rising edge)', lambda d: d.dff(OX, OY))
    add('D flip-flop, async reset R (active low)', lambda d: d.dff(OX, OY, rst=True))
    add('D flip-flop with enable EN', lambda d: d.dff(OX, OY, en=True))
    add('D flip-flop with EN and reset', lambda d: d.dff(OX, OY, en=True, rst=True))
    add('D flip-flop, falling edge', lambda d: d.dff(OX + 8, OY, edge='fall'))
    add('D flip-flop, falling edge, reset', lambda d: d.dff(OX + 8, OY, edge='fall', rst=True))
    add('Latch (transparent high)', lambda d: d.latch(OX, OY))
    add('Latch (transparent low)', lambda d: d.latch(OX + 8, OY, en_low=True))
    for k in ('and', 'or', 'xor', 'nand', 'nor', 'xnor', 'not', 'buf', 'tbuf'):
        add({'not': 'NOT (inverter)', 'buf': 'Buffer', 'tbuf': 'Tri-state buffer (EN)'}
            .get(k, k.upper() + ' gate'), lambda d, k=k: d.gate(k, OX, OY))
    add('Mux 2:1', lambda d: d.mux(OX, OY))
    add('Mux 4:1', lambda d: d.mux(OX, OY, w=30, h=100, n=4))
    add('Clock gate (ICG)', lambda d: d.icg(OX, OY))
    add('Synchroniser (2 flops)', lambda d: d.sync(OX, OY))
    return e


def build():
    out = []
    for title, fn in entries():
        d = Diagram('lib')
        d.n = 1
        r = fn(d)
        w, h = (r.w, r.h) if r.w else (80, 1)
        xml = ('<mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
               + ''.join(d.cells) + '</root></mxGraphModel>')
        out.append({'xml': xml, 'w': round(w + 0), 'h': round(h + 0), 'aspect': 'fixed' if r.w else 'variable',
                    'title': title})
    return out


def main():
    dst = sys.argv[1] if len(sys.argv) > 1 else os.path.join(OUT_DIR, 'lib', 'tricycle.drawio.xml')
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    js = json.dumps(build(), indent=1)
    with open(dst, 'w') as f:
        f.write('<mxlibrary>' + escape(js) + '</mxlibrary>\n')
    print(dst, len(json.loads(js)), 'entries')


if __name__ == '__main__':
    main()
