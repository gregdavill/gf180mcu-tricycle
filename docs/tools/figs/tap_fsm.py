#!/usr/bin/env python3
"""docs/diagrams/debug-tap-fsm.drawio.svg: the IEEE 1149.1 TAP controller state
machine, with the TMS value of each transition. Regenerate with
    DRAWIO=/path/to/drawio python3 docs/tools/figs/tap_fsm.py

Layout: Test-Logic-Reset and Run-Test/Idle on the left, the DR column and the
IR column to the right. Every edge runs on its own lane, so only one crossing
remains (the Update -> Run-Test/Idle bus over the Update -> Select-DR lane),
drawn with a jump."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from dio import FONT, Diagram  # noqa: E402

W, H = 150, 44
HW, HH = W // 2, H // 2
A, B, C = 120, 400, 680
Y_TLR, Y_SEL = 50, 140
ROWS = ['Capture', 'Shift', 'Exit1', 'Pause', 'Exit2', 'Update']
DY = 88
Y = {r: Y_SEL + DY * (i + 1) for i, r in enumerate(ROWS)}
LOOP = 18
Y_BUS0 = Y['Update'] + 58
Y_BUS1 = Y['Update'] + 84
X_UP = B - HW - 62
SHORT = {'Capture': 'Cap', 'Shift': 'Sh', 'Exit1': 'Ex1', 'Pause': 'Pa',
         'Exit2': 'Ex2', 'Update': 'Up'}


def state(d, name, short, cx, cy):
    st = (f'rounded=1;arcSize=40;whiteSpace=nowrap;{FONT}fontSize=11;'
          'fillColor=#d5e8d4;strokeColor=#000000;strokeWidth=1.5;')
    return d._vertex(f'{name}\n{short}', cx - HW, cy - HH, W, H, st)


def tms(d, v, x, y, align='center'):
    d.text(str(v), x - 8 if align == 'center' else (x if align == 'left' else x - 16), y - 8,
           16, 16, align=align, size=11, bold=True)


def arrow(d, pts, end=True, jump=False):
    d.edge(pts[0], pts[-1], points=pts[1:-1], end=end)
    if jump:
        d.cells[-1] = d.cells[-1].replace('edgeStyle=none;', 'edgeStyle=none;jumpStyle=arc;jumpSize=8;')


def dot(d, x, y):
    d._vertex('', x - 3, y - 3, 6, 6, 'ellipse;fillColor=#000000;strokeColor=#000000;strokeWidth=1;')


def loop_right(d, cx, cy, v):
    x0 = cx + HW
    arrow(d, [(x0, cy - 8), (x0 + LOOP, cy - 8), (x0 + LOOP, cy + 8), (x0, cy + 8)])
    tms(d, v, x0 + LOOP + 4, cy, 'left')


def main():
    d = Diagram('debug-tap-fsm')

    tlr = (A, Y_TLR)
    state(d, 'Test-Logic-Reset', 'TLR', *tlr)
    state(d, 'Run-Test/Idle', 'RTI', A, Y_SEL)
    arrow(d, [(A - 20, Y_TLR - HH), (A - 20, Y_TLR - HH - LOOP), (A + 20, Y_TLR - HH - LOOP),
              (A + 20, Y_TLR - HH)])
    tms(d, 1, A, Y_TLR - HH - LOOP - 9)
    arrow(d, [(A, Y_TLR + HH), (A, Y_SEL - HH)])
    tms(d, 0, A + 10, (Y_TLR + Y_SEL) / 2, 'left')
    x0 = A - HW
    arrow(d, [(x0, Y_SEL - 8), (x0 - LOOP, Y_SEL - 8), (x0 - LOOP, Y_SEL + 8), (x0, Y_SEL + 8)])
    tms(d, 0, x0 - LOOP - 4, Y_SEL, 'right')
    arrow(d, [(A + HW, Y_SEL - 8), (B - HW, Y_SEL - 8)])
    tms(d, 1, (A + B) / 2, Y_SEL - 18)

    for col, kind in ((B, 'DR'), (C, 'IR')):
        state(d, f'Select-{kind}-Scan', f'Sel{kind}', col, Y_SEL)
        for r in ROWS:
            state(d, f'{r}-{kind}', f'{SHORT[r]}{kind}', col, Y[r])
        down = [(Y_SEL, 0), (Y['Capture'], 0), (Y['Shift'], 1), (Y['Exit1'], 0), (Y['Pause'], 1),
                (Y['Exit2'], 1)]
        for (y0, v), y1 in zip(down, [Y[r] for r in ROWS]):
            arrow(d, [(col, y0 + HH), (col, y1 - HH)])
            tms(d, v, col + 10, (y0 + y1) / 2, 'left')
        loop_right(d, col, Y['Shift'], 0)
        loop_right(d, col, Y['Pause'], 0)
        xa, xb = col + HW + 40, col + HW + 62
        arrow(d, [(col + HW, Y['Capture']), (xa, Y['Capture']), (xa, Y['Exit1'] - 8),
                  (col + HW, Y['Exit1'] - 8)])
        tms(d, 1, xa + 4, (Y['Capture'] + Y['Shift']) / 2, 'left')
        arrow(d, [(col + HW, Y['Exit1'] + 8), (xb, Y['Exit1'] + 8), (xb, Y['Update']),
                  (col + HW, Y['Update'])])
        tms(d, 1, xb + 4, (Y['Exit2'] + Y['Update']) / 2, 'left')
        xl = col - HW - 30
        arrow(d, [(col - HW, Y['Exit2']), (xl, Y['Exit2']), (xl, Y['Shift']), (col - HW, Y['Shift'])])
        tms(d, 0, xl - 4, (Y['Exit1'] + Y['Pause']) / 2, 'right')

    arrow(d, [(B + HW, Y_SEL), (C - HW, Y_SEL)])
    tms(d, 1, (B + C) / 2, Y_SEL - 10)
    arrow(d, [(C, Y_SEL - HH), (C, Y_TLR), (A + HW, Y_TLR)])
    tms(d, 1, (A + C) / 2, Y_TLR - 10)

    yu = Y['Update']
    arrow(d, [(C + 20, yu + HH), (C + 20, Y_BUS1), (X_UP, Y_BUS1), (X_UP, Y_SEL + 8),
              (B - HW, Y_SEL + 8)])
    tms(d, 1, C + 30, yu + HH + 14, 'left')
    arrow(d, [(B - HW, yu), (X_UP, yu)], end=False)
    dot(d, X_UP, yu)
    tms(d, 1, (B - HW + X_UP) / 2 + 8, yu - 10)

    arrow(d, [(C - 20, yu + HH), (C - 20, Y_BUS0), (A, Y_BUS0), (A, Y_SEL + HH)], jump=True)
    tms(d, 0, C - 30, yu + HH + 14, 'right')
    arrow(d, [(B - 20, yu + HH), (B - 20, Y_BUS0)], end=False)
    dot(d, B - 20, Y_BUS0)
    tms(d, 0, B - 30, yu + HH + 14, 'right')

    d.text('Number on each arrow: TMS at the rising edge of TCK.\ntrst_n = 0: Test-Logic-Reset.',
           A + HW + 40, Y_TLR - HH - 38, 340, 32, align='left', size=11)
    print(d.save())


if __name__ == '__main__':
    main()
