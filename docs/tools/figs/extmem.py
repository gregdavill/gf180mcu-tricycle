#!/usr/bin/env python3
"""docs/diagrams/extmem-flash.drawio.svg and extmem-psram.drawio.svg: the board
connection of the boot flash (PSM1, GPIO A2-A7) and of the example PSRAM
(PSM0, GPIO A30, A31, B0-B3), with the pull-up, pull-down, series resistor and
decoupling that docs/spec/sections/external-memory.adoc asks for. Regenerate with
    DRAWIO=/path/to/drawio python3 docs/tools/figs/extmem.py
Pins: fw/psm/flash.s, fw/psm/psram.s; pad pull-ups: src/chip_core.sv (INIT_PU)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from dio import Diagram  # noqa: E402

ROW = 46
Y0 = 40
XP, WP = 170, 100
XD, WD = 560, 150
XR = 300
XRE = 780
YT, YB = -40, 360


def res(d, label, x, y, vertical=True):
    """Resistor or capacitor: a small white block centred at (x, y)."""
    if vertical:
        return d.block(label, x - 22, y - 9, 44, 18, fill='white', size=10)
    return d.block(label, x - 20, y - 9, 40, 18, fill='white', size=10)


def dot(d, x, y):
    d._vertex('', x - 2.5, y - 2.5, 5, 5, 'ellipse;fillColor=#000000;strokeColor=#000000;strokeWidth=1;')


def draw(name, psm, prog, who, pads, dev, dev_pins, dev_pull, decap, notes):
    """pads: [(pad label, signal, direction)], direction 'out', 'in' or 'io',
    in net order from CS# (top) to SCK (bottom); dev_pins: the memory pin
    label for each row; dev_pull: 'cs' = pull-up row index, 'sck' = pull-down."""
    d = Diagram(name)
    h = len(pads) * ROW + 12
    d.region(f'chip: {who}', 0, Y0 - 20, 280, h + 20, fill='green')
    d.block(f'{psm}\n{prog}', 10, Y0 + 60, 100, 100, fill='green')
    d.block(dev[0], XD, Y0 - 40, WD, h + 14, fill='grey', valign='top')
    xt = 140
    for i, (pl, sig, direction) in enumerate(pads):
        y = Y0 + i * ROW + 14
        pad = d.block(pl, XP, y - 14, WP, 28, fill='grey', size=11)
        d.edge((xt, y), pad, start=direction in ('in', 'io'), end=direction in ('out', 'io'))
        dot(d, xt, y)
        d.text(sig, XP + WP + 4, y - 20, 50, 14, align='left', size=10)
        d.line((XP + WP, y), (XD, y))
        d.text(dev_pins[i], XD + 6, y - 8, 130, 16, align='left', size=11)
    d.line((110, Y0 + 110), (xt, Y0 + 110))
    d.line((xt, Y0 + 14), (xt, Y0 + (len(pads) - 1) * ROW + 14))
    d.line((XR, YT), (XRE, YT))
    d.text('3.3 V (DVDD)', XRE - 90, YT - 18, 90, 16, align='right', size=11)
    d.line((XR, YB), (XRE, YB))
    d.text('GND', XRE - 90, YB + 2, 90, 16, align='right', size=11)
    ycs = Y0 + 14
    xu = 350
    dot(d, xu, ycs)
    res(d, dev_pull[0], xu, 20)
    d.line((xu, YT), (xu, 11))
    d.line((xu, 29), (xu, ycs))
    ysk = Y0 + (len(pads) - 1) * ROW + 14
    res(d, '33', 330, ysk, vertical=False)
    xd = 500
    dot(d, xd, ysk)
    res(d, dev_pull[1], xd, ysk + 50)
    d.line((xd, ysk), (xd, ysk + 41))
    d.line((xd, ysk + 59), (xd, YB))
    xv = XD + 40
    d.line((xv, YT), (xv, Y0 - 40))
    d.text(dev[1], xv + 4, Y0 - 58, 40, 14, align='left', size=10)
    xg = XD + WD - 40
    d.line((xg, Y0 - 40 + h + 14), (xg, YB))
    d.text('GND' if dev[1] == 'VCC' else 'VSS', xg + 4, YB - 36, 40, 14, align='left', size=10)
    xc = 740
    d.line((xc, YT), (xc, YB))
    res(d, decap, xc, 160)
    dot(d, xc, YT)
    dot(d, xc, YB)
    for i, t in enumerate(notes):
        d.text(t, 0, YB + 28 + 16 * i, 800, 16, align='left', size=11)
    print(d.save())


draw('extmem-flash', 'PSM1', 'flash.s', 'boot ROM sets up PSM1',
     [('A2: CS#', 'CS#', 'out'), ('A4: IO0', 'IO0', 'out'), ('A5: IO1', 'IO1', 'in'),
      ('A6: IO2', 'IO2', 'out'), ('A7: IO3', 'IO3', 'out'), ('A3: SCK', 'SCK', 'out')],
     ('SPI flash\n(SOIC-8 or WSON-8)', 'VCC'),
     ['/CS', 'DI (IO0)', 'DO (IO1)', '/WP (IO2)', '/HOLD, /RESET (IO3)', 'CLK'],
     ('10k', '10k'), '100 nF',
     ['IO2 and IO3 have pad pull-ups from reset; the program drives them high.',
      'The 33 ohm series resistor sits at the chip end of SCK.'])

draw('extmem-psram', 'PSM0', 'psram.s', 'firmware sets up PSM0',
     [('A30: CS#', 'CS#', 'out'), ('B0: IO0', 'IO0', 'io'), ('B1: IO1', 'IO1', 'io'),
      ('B2: IO2', 'IO2', 'io'), ('B3: IO3', 'IO3', 'io'), ('A31: SCK', 'SCK', 'out')],
     ('quad SPI PSRAM\n(SOP-8 or USON-8)', 'VDD'),
     ['CE#', 'SI, SIO0', 'SO, SIO1', 'SIO2', 'SIO3', 'CLK'],
     ('10k', '10k'), '1 uF',
     ['Every pin of the PSRAM stays at 3.3 V logic levels: no level shifter.',
      'The 33 ohm series resistor sits at the chip end of SCK.'])
