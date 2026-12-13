#!/usr/bin/env python3
"""docs/diagrams/logic-symbols.drawio.svg: the logic symbol set (fig-logic-symbols in
docs/common/figures.adoc). Regenerate with
    DRAWIO=/path/to/drawio python3 docs/tools/figs/logic_symbols.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from dio import Diagram  # noqa: E402

d = Diagram('logic-symbols')


def cap(s, cx, y, w=110):
    d.text(s, cx - w / 2, y, w, 16 * (s.count('\n') + 1), size=11)


y = 20
for i, (fn, kw, c) in enumerate((
        (d.dff, {}, 'D flip-flop,\nrising edge'),
        (d.dff, {'rst': True}, 'with reset R\n(active low)'),
        (d.dff, {'en': True}, 'with enable EN'),
        (d.dff, {'edge': 'fall'}, 'falling edge\n(bubble at clock)'),
        (d.latch, {}, 'latch, G high\n(en_low: G low)'),
        (d.icg, {}, 'clock gate'))):
    x = 40 + i * 135
    s = fn(x, y, **kw)
    cap(c, s.x + s.w / 2, 105, 130)

y = 170
for i, k in enumerate(('and', 'or', 'xor', 'nand', 'nor', 'xnor', 'not', 'buf', 'tbuf')):
    x = 10 + i * 90
    d.gate(k, x, y)
    cap({'tbuf': 'tri-state\n(EN high)', 'not': 'NOT', 'buf': 'buffer'}.get(k, k.upper()), x + 30, 225, 80)

y = 280
m2 = d.mux(40, y)
cap('2:1 mux', 53, 355, 80)
m4 = d.mux(140, y, w=30, h=100, n=4)
cap('4:1 mux', 155, 395, 80)
d.sync(260, y, label='synchroniser (2 flops)')
d.text('The mux input whose number equals the\nselect value is passed to the output.\nA bubble inverts: output, clock edge or reset.\nThe synchroniser is flops on one clock; each can have reset R.', 480, 290, 340, 64, align='left', size=11)
print(d.save())
