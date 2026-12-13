#!/usr/bin/env python3
"""docs/diagrams/io-cell.drawio.svg: the io_cell (src/io/io_cell.sv, DDR_OUT = DDR_IN = 1)
between the GPIO / PSM and one bidirectional pad cell. Regenerate with
    DRAWIO=/path/to/drawio python3 docs/tools/figs/io_cell.py
Signal and flop names are those of the RTL; keep them in step with it."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from dio import Diagram, FONT  # noqa: E402

d = Diagram('io-cell')


def dot(x, y):
    d._vertex('', x - 2.5, y - 2.5, 5, 5, 'ellipse;fillColor=#000000;strokeColor=#000000;strokeWidth=1;')


def tag(s, x, y, w=60, align='center'):
    return d.text(s, x, y - 8, w, 16, align=align, size=10)


def net(pin, name, rail='left'):
    """Short stub with a net name into a clk pin (left) or R pin (below)."""
    x, y = pin
    if rail == 'left':
        d.edge((x - 18, y), pin)
        tag(name, x - 40, y - 9 if False else y - 11, 24)
    elif rail == 'right':
        d.edge((x + 18, y), pin)
        tag(name, x + 20, y - 11, 24)
    else:
        d.edge((x, y + 14), pin)
        tag(name, x + 3, y + 21, 36, 'left')


d.region('io_cell (src/io/io_cell.sv)\nclk, rst_n_sync', 215, 5, 405, 560, fill='green')
PX = 705
d.block('gf180mcu_ocd_io\n__bi_24t', PX, 20, 100, 565, fill='grey', valign='top', size=11)
for name, y in (('A', 57), ('OE', 300), ('IE', 335), ('Y', 390)):
    d.text(name, PX + 4, y - 8, 30, 16, align='left', size=11)
d.text('PU, PD,\nCS, SL', PX + 4, 565 - 16, 70, 32, align='left', size=11)

d.block('GPIO\nOUT, DIR', 0, 53, 120, 44, fill='yellow')
d.block('PSM0 / PSM1\no_rise, o_fall, oe', 0, 103, 120, 44, fill='yellow')
mux = d.mux(140, 50, 24, 100)
d.edge((120, 75), mux.in0, bus=True)
d.edge((120, 125), mux.in1, bus=True)
d.text('sel: ALT\n(PSM pads)', 118, 160, 70, 32, size=11)
d.text('GPIO: o_fall = o_rise', 0, 160, 110, 20, align='left', size=11)
d.line(mux.out, (185, 100), bus=True)
d.line((185, 39), (185, 300), bus=True)

xa = d.gate('xor', 235, 30, w=50, h=36)
q_rise = d.dff(305, 33, 'q_rise', rst=True)
fall_r = d.dff(305, 152, 'fall_r', rst=True)
xb = d.gate('xor', 385, 140, w=50, h=36)
q_fall = d.dff(455, 143, 'q_fall', edge='fall')
xc = d.gate('xor', 545, 39, w=50, h=36)
for g, n in ((xa, 'u_d_rise_x'), (xb, 'u_d_fall_x'), (xc, 'u_xor')):
    d.text(n, g.x - 5, g.y - 16, g.w + 10, 14, size=10)

d.edge((185, 39), xa.in0); tag('o_rise', 190, 31, 44)
d.edge(xa.out, q_rise.d)
d.edge((185, 167), fall_r.d); tag('o_fall', 190, 159, 44)
d.edge(fall_r.q, xb.in1)
d.edge(xb.out, q_fall.d)
d.edge(q_rise.q, xc.in0)
dot(370, q_rise.q[1])
d.line((370, q_rise.q[1]), (370, xb.in0[1]))
d.edge((370, xb.in0[1]), xb.in0)
fx = 520
d.line(q_fall.q, (fx, q_fall.q[1]))
dot(fx, q_fall.q[1])
d.edge((fx, q_fall.q[1]), xc.in1, points=[(fx, xc.in1[1])])
d.edge((fx, q_fall.q[1]), xa.in1, points=[(fx, 255), (222, 255), (222, xa.in1[1]), (xa.in1[0] - 10, xa.in1[1])])
d.edge(xc.out, (PX, 57)); tag('pad_a', 625, 49, 44)
tag('q_fall', 523, 250, 36)

u_oe = d.dff(305, 285, 'u_oe', rst=True)
d.edge((185, 300), u_oe.d); tag('oe', 190, 292, 30)
d.edge(u_oe.q, (PX, 300)); tag('pad_oe', 520, 292, 44)
dot(625, 300)
inv = d.gate('not', 635, 317, w=50, h=36)
d.edge((625, 300), inv.in0, points=[(625, inv.in0[1])])
d.edge(inv.out, (PX, 335))
d.text('chip_core', 625, 356, 70, 14, size=10)

i_rise = d.dff(450, 375, 'i_rise', flip=True)
fall_n = d.dff(540, 455, 'fall_n', edge='fall', flip=True)
i_fall = d.dff(330, 455, 'i_fall', flip=True)
d.line((PX, 390), (560, 390))
d.edge((560, 390), i_rise.d); tag('pad_y', 640, 382, 40)
dot(560, 390)
d.edge((560, 390), fall_n.d, points=[(560, fall_n.d[1])])
d.edge(fall_n.q, i_fall.d)
d.edge(i_rise.q, (185, i_rise.q[1]))
d.text('i_rise: GPIO IN, PSM', 0, i_rise.q[1] - 8, 180, 16, align='right', size=11)
d.edge(i_fall.q, (185, i_fall.q[1]))
d.text('i_fall: PSM only', 0, i_fall.q[1] - 8, 180, 16, align='right', size=11)

for f in (q_rise, fall_r, q_fall, u_oe):
    net(f.clk, 'clk', 'left')
for f in (i_rise, fall_n, i_fall):
    net(f.clk, 'clk', 'right')
for f in (q_rise, fall_r, u_oe):
    net(f.rst, 'rst_n', 'below')

d.edge((0, 575), (PX, 575)); d.text('GPIO PU, PD, SCHMIT, SLEW (no register)', 0, 559, 212, 16, align='left', size=11)

print(d.save())
