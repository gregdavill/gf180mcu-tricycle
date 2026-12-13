#!/usr/bin/env python3
"""Generate the padframe / chip-on-board documentation data.

Reads the signed-off DEF (die area, pad placement), the pad-cell LEF, the slot
YAML (pad order) and the wafer.space COB KiCad files, and writes

  docs/common/padframe-table.adoc   bond pad table (pad, signal, cell, X, Y)
  docs/common/cob-table.adoc        COB connector mapping tables
  docs/diagrams/padframe-pinout.drawio.svg
  docs/diagrams/padframe-bondpad.drawio.svg
  docs/diagrams/cob-mapping.drawio.svg

usage: gen_padframe_doc.py --def final/def/chip_top.def --lef <gf180mcu_ocd_io.lef>
           --cob <chip-on-board-wire-bonded-pcbs checkout>
Needs DRAWIO (see docs/tools/dio.py) to export the diagrams.
"""
import argparse, os, re, sys, collections

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(ROOT, 'docs', 'tools'))
from dio import Diagram  # noqa: E402

def sexpr(s):
    toks = re.findall(r'"(?:\\.|[^"\\])*"|\(|\)|[^\s()]+', s)
    pos = 0
    def rd():
        nonlocal pos
        t = toks[pos]; pos += 1
        if t == '(':
            l = []
            while toks[pos] != ')':
                l.append(rd())
            pos += 1
            return l
        return ('s', t[1:-1]) if t.startswith('"') else t
    return rd()

def val(x): return x[1] if isinstance(x, tuple) else x
def find(l, n): return [e for e in l if isinstance(e, list) and e and e[0] == n]

def pcb_nets(path):
    """{ref: {pad: net}} of the connector (U101) and the die fingers (U102)."""
    t = sexpr(open(path).read())
    out = {}
    for fp in find(t, 'footprint'):
        ref = [val(p[2]) for p in find(fp, 'property') if val(p[1]) == 'Reference'][0]
        if ref not in ('U101', 'U102'):
            continue
        d = {}
        for pd in find(fp, 'pad'):
            n = find(pd, 'net')
            net = val(n[0][2]) if n and len(n[0]) > 2 else (val(n[0][1]) if n else '')
            d.setdefault(val(pd[1]), net.lstrip('/'))
        out[ref] = d
    return out

def sch_conn_names(path):
    """Pin names of the connector symbol (Tiny Tapeout aliases)."""
    t = sexpr(open(path).read())
    for ls in find(t, 'lib_symbols'):
        for s in find(ls, 'symbol'):
            if 'mezzanine' in val(s[1]):
                d = {}
                for sub in find(s, 'symbol'):
                    for pin in find(sub, 'pin'):
                        d[val(find(pin, 'number')[0][1])] = val(find(pin, 'name')[0][1])
                return d
    return {}

def read_def(path):
    die = None; comps = {}
    for l in open(path):
        if l.startswith('DIEAREA'):
            v = list(map(int, re.findall(r'-?\d+', l)))
            die = [x / 2000 for x in v[:4]]
        m = re.match(r'\s+- (\S+) (gf180mcu_ocd_io__\w+) \+ FIXED \( (\d+) (\d+) \) (\w+) ;', l)
        if m:
            comps[m.group(1).replace('\\', '')] = (m.group(2).split('__')[1], int(m.group(3)) / 2000,
                                                   int(m.group(4)) / 2000, m.group(5))
    return die, comps

def read_lef(path):
    t = open(path).read()
    res = {}
    for m in re.finditer(r'MACRO gf180mcu_ocd_io__(\S+)(.*?)END gf180mcu_ocd_io__\1', t, re.S):
        sz = re.search(r'SIZE (\S+) BY (\S+)', m.group(2))
        pad = None
        for p in re.finditer(r'PIN (\S+)(.*?)END \1', m.group(2), re.S):
            for lay, r in re.findall(r'LAYER (\S+) ;\s+RECT (.*?) ;', p.group(2)):
                if lay == 'Metal5' and r.split()[:4] == ['7.500', '2.000', '67.500', '62.000']:
                    pad = tuple(map(float, r.split()))
        res[m.group(1)] = (float(sz.group(1)), float(sz.group(2)), pad)
    return res

def slot_order(path):
    t = open(path).read()
    sides = {}
    for s in ('SOUTH', 'EAST', 'NORTH', 'WEST'):
        body = re.search(r'PAD_%s: \[\n(.*?)\n\]' % s, t, re.S).group(1)
        sides[s] = [(a or b).replace('\\', '') for a, b in re.findall(r'"([^"]*)"|(\w+)', body)]
    return sides

def signal_of(name):
    m = re.match(r'bidir\[(\d+)\]\.pad', name)
    if m:
        n = int(m.group(1))
        if n == 52: return 'TCKC', 'cJTAG TCKC'
        if n == 53: return 'TMSC', 'cJTAG TMSC'
        g = 'A%d' % n if n < 32 else 'B%d' % (n - 32)
        return g, ALT.get(n, '')
    if name == 'clk_pad': return 'clk', 'core clock'
    if name == 'rst_n_pad': return 'rst_n', 'reset, active low'
    m = re.match(r'(dvdd|dvss|vdd|vss)_pads\[(\d+)\]\.pad', name)
    k = m.group(1).upper()
    return k, {'DVDD': 'I/O supply', 'DVSS': 'I/O ground', 'VDD': 'core supply', 'VSS': 'core ground'}[k]

def alt_table():
    a = {0: 'UART TX', 1: 'UART RX'}
    for i in range(8): a[2 + i] = 'PSM1 pin %d' % i
    for i in range(4): a[10 + i] = 'TIMER0 out %d' % i
    for i in range(4): a[14 + i] = 'TIMER0 out %d' % (4 + i)
    for i in range(8): a[18 + i] = 'TIMER0 in %d' % i
    a.update({26: 'SPI SCK', 27: 'SPI MOSI', 28: 'SPI MISO', 29: 'SPI CS#'})
    for i in range(16): a[30 + i] = 'PSM0 pin %d' % i
    a.update({46: 'I2C SCL', 47: 'I2C SDA', 48: '', 49: '', 50: '', 51: ''})
    return a
ALT = alt_table()

PAD_W = 75.0
EDGE = 58.0

def build(args):
    die, comps = read_def(args.defn)
    lef = read_lef(args.lef)
    sides = slot_order(args.slot)
    W, H = die[2], die[3]
    order = []
    order += [('S', n) for n in sides['SOUTH']]
    order += [('E', n) for n in sides['EAST']]
    order += [('N', n) for n in reversed(sides['NORTH'])]
    order += [('W', n) for n in reversed(sides['WEST'])]
    pads = []
    for i, (side, n) in enumerate(order, 1):
        cell, px, py, ori = comps[n]
        assert lef[cell][2] == (7.5, 2.0, 67.5, 62.0), cell
        if side == 'S': x, y = px + 37.5, EDGE
        elif side == 'N': x, y = px + 37.5, H - EDGE
        elif side == 'W': x, y = EDGE, py + 37.5
        else: x, y = W - EDGE, py + 37.5
        if side in 'SN': assert abs(y - ({'S': py + 32, 'N': py + 350 - 32}[side])) < 1e-6, n
        else: assert abs(x - ({'W': px + 32, 'E': px + 350 - 32}[side])) < 1e-6, n
        sig, fn = signal_of(n)
        bi = re.match(r'bidir\[(\d+)\]', n)
        pads.append(dict(no=i, side=side, inst=n, cell=cell, ori=ori, x=x, y=y, sig=sig, fn=fn,
                         bidir=int(bi.group(1)) if bi else None))
    return die, pads, lef

def cob(args, pads):
    runs = {}
    for r in ('run-1', 'run-2'):
        base = os.path.join(args.cob, r, '1x0p5-cob', 'mezzanine-1x0p5')
        n = pcb_nets(base + '.kicad_pcb')
        names = sch_conn_names(base + '.kicad_sch')
        runs[r] = (n, names)
    n1 = runs['run-1'][0]
    def cobname(p):
        return n1['U102'][str(p['no'])]
    for p in pads:
        p['cobnet'] = cobname(p)
        assert runs['run-2'][0]['U102'][str(p['no'])] == p['cobnet']
    for p in pads:
        if p['bidir'] is not None:
            alias = {46: 'an_0', 47: 'an_1', 52: 'an_2', 53: 'an_3', 48: 'in_0', 49: 'in_1', 50: 'in_2', 51: 'in_3'}
            exp = alias.get(p['bidir'], 'bidir_%d' % p['bidir'])
            assert p['cobnet'] == exp, (p['no'], p['cobnet'], exp)
        elif p['cell'] in ('in_s', 'in_c'):
            assert p['cobnet'] == p['sig']
    conn = {}
    for r in ('run-1', 'run-2'):
        c = {}
        for pin, net in runs[r][0]['U101'].items():
            if pin == 'MP': continue
            c[int(pin)] = net
        conn[r] = c
    names = runs['run-1'][1]
    return conn, names

SIDE = {'S': 'South', 'E': 'East', 'N': 'North', 'W': 'West'}
CELLN = {'bi_24t': 'bi_24t', 'in_s': 'in_s', 'in_c': 'in_c', 'dvdd': 'dvdd', 'dvss': 'dvss', 'vdd': 'vdd', 'vss': 'vss'}

def table_pads(pads, out):
    L = ['// Generated by scripts/gen_padframe_doc.py from final/def/chip_top.def. Do not edit.', '',
         '[[tab-bondpads]]',
         '.Bond pads (die origin at the lower-left corner, X east, Y north, in um; centres of the 60 x 60 um openings)',
         '[cols="1,1,1,2,3,1,1,1",options="header",width=100%,stripes=even]', '|===',
         '|Pad |Side |Cell |Signal |Function |bidir |X |Y']
    for p in pads:
        L.append('|%d |%s |`%s` |%s |%s |%s |%g |%g' % (
            p['no'], SIDE[p['side']], p['cell'], p['sig'], p['fn'] or '-',
            '' if p['bidir'] is None else p['bidir'], p['x'], p['y']))
    L.append('|===')
    open(out, 'w').write('\n'.join(L) + '\n')

def table_cob(pads, conn, names, out):
    bynet = {p['cobnet']: p for p in pads}
    r1, r2 = conn['run-1'], conn['run-2']
    L = ['// Generated by scripts/gen_padframe_doc.py from the wafer.space COB KiCad files. Do not edit.', '',
         '[[tab-cob-map]]',
         '.COB connector pins of the 1x0p5 board (run 1; run 2 differs at pins 12 to 15)',
         '[cols="1,2,2,1,2,2",options="header",width=100%,stripes=even]', '|===',
         '|Pin |Symbol name |COB net |Die pad |{chip} signal |Note']
    for pin in range(1, 71):
        net = r1[pin]
        sym = names.get(str(pin), '')
        note = ''
        if net == 'GND':
            L.append('|%d |%s |GND |5, 19, 25, 35, 42, 56, 62, 72 |DVSS, VSS |All GND pads and the die attach pad are one net' % (pin, sym))
            continue
        if net.startswith('VDD') or net.startswith('PWR'):
            p = bynet[net]
            note = 'Supply pad %s' % ('(core VDD cell)' if p['cell'] == 'vdd' else '(DVDD cell)')
            L.append('|%d |%s |%s |%d |%s |%s' % (pin, sym, net, p['no'], p['sig'], note))
            continue
        p = bynet[net]
        if r2[pin] != net:
            note = 'Run 2: %s (pad %d, %s)' % (r2[pin], bynet[r2[pin]]['no'], bynet[r2[pin]]['sig'])
        L.append('|%d |%s |%s |%d |%s |%s' % (pin, sym, net, p['no'], p['sig'] + (' (%s)' % p['fn'] if p['fn'] else ''), note))
    L.append('|===')
    open(out, 'w').write('\n'.join(L) + '\n')

FILL = {'sig': '#e3e3e3', 'clkrst': 'purple', 'jtag': 'blue', 'vdd': 'yellow', 'gnd': 'white'}

def kind(p):
    if p['cell'] in ('in_s', 'in_c'): return 'clkrst'
    if p['bidir'] in (52, 53): return 'jtag'
    if p['cell'] in ('dvdd', 'vdd'): return 'vdd'
    if p['cell'] in ('dvss', 'vss'): return 'gnd'
    return 'sig'

SCALE = 0.2
MARKS = (
    ('QR ID', 'gf180mcu_ws_ip__qrcode_id', None, 26, 26, 142.8, 142.8),
    ('wafer.space logo', 'gf180mcu_ws_ip__logo', 'wafer_space_logo.png', 26, 2361.75, 143.25, 143.25),
    ('Tricycle logo', 'gf180mcu_gsd__logo', 'gsd_logo.png', 3766.5, 26, 139.5, 118.5),
)

def fig_pinout(die, pads, outdir):
    W, H = die[2], die[3]
    S = SCALE
    X0, Y0 = 49, 30
    d = Diagram('padframe-pinout')
    fx = lambda x: X0 + x * S
    fy = lambda y: Y0 + (H - y) * S
    d.block('', fx(0), fy(H), W * S, H * S, fill='#ffffff')
    d.block('', fx(26), fy(H - 26), (W - 52) * S, (H - 52) * S, fill='#f5f5f5')
    d.block('', fx(376), fy(H - 376), (W - 752) * S, (H - 752) * S, fill='#ffffff')
    d.text('tricycle die, %g x %g um\nslot 1x0p5, wafer.space template 1.6.3' % (W, H), fx(W / 2) - 160, fy(H / 2) - 60, 320, 40, size=12, bold=True)
    d.text('Seen from above, north at the top.\nPad numbers run counter-clockwise from pad 1 (clk).\nBond pad: 60 x 60 um, 58 um from the die edge.',
           fx(W / 2) - 160, fy(H / 2) - 10, 320, 50, size=11)
    for name, ip, img, mx, my, mw, mh in MARKS:
        x, y, w, h = fx(mx), fy(my + mh), mw * S, mh * S
        if img:
            d.image(os.path.join(ROOT, 'ip', ip, 'image', img), x, y, w, h)
            d.block('', x, y, w, h, fill='none')
        else:
            d.block('', x, y, w, h, fill='#ffffff')
            u = w / 9
            for qx, qy in ((1, 1), (6, 1), (1, 6)):
                d.block('', x + qx * u - u * 0.5, y + qy * u - u * 0.5, 2.5 * u, 2.5 * u, fill='#000000')
                d.block('', x + qx * u, y + qy * u, 1.5 * u, 1.5 * u, fill='#ffffff')
                d.block('', x + qx * u + u * 0.4, y + qy * u + u * 0.4, 0.7 * u, 0.7 * u, fill='#000000')
            for qx, qy in ((4, 4), (5, 6), (6, 5), (7, 7), (4, 6), (6, 3)):
                d.block('', x + qx * u, y + qy * u, u * 0.9, u * 0.9, fill='#000000')
            d.block('', x, y, w, h, fill='none')
            d.text('QR ID', x + w + 3, y + h / 2 - 8, 36, 16, size=9, align='left')
    tl, to = 110, 190
    for cn, bx, by, col in (('sw', to, to, '#000000'), ('se', W - to - tl, to, '#b0b0b0'),
                             ('nw', to, H - to - tl, '#b0b0b0'), ('ne', W - to - tl, H - to - tl, '#b0b0b0')):
        d.triangle(fx(bx), fy(by + tl), tl * S, tl * S, corner=cn, fill=col)
    lx, ly = fx(W / 2) - 200, fy(H / 2) + 50
    for i, (k, t) in enumerate([('sig', 'GPIO'), ('clkrst', 'clk, rst_n'), ('jtag', 'cJTAG'), ('vdd', 'DVDD, VDD'), ('gnd', 'DVSS, VSS')]):
        d.block('', lx + i * 84, ly, 12, 12, fill=FILL[k], size=9)
        d.text(t, lx + i * 84 + 15, ly - 4, 66, 20, align='left', size=9)
    m = 6
    ix0, ix1, iy0, iy1 = fx(376) + m, fx(W - 376) - m, fy(H - 376) + m, fy(376) - m
    d.edge((ix0 + 30, iy1), (ix1 - 30, iy1), dashed=True)
    d.edge((ix1, iy1 - 30), (ix1, iy0 + 30), dashed=True)
    d.edge((ix1 - 30, iy0), (ix0 + 30, iy0), dashed=True)
    d.edge((ix0, iy0 + 30), (ix0, iy1 - 30), dashed=True)
    d.text('south: pads 1-24', fx(W / 2) - 60, iy1 - 24, 120, 16, size=9, italic=True)
    d.text('north: pads 37-60', fx(W / 2) - 60, iy0 + 8, 120, 16, size=9, italic=True)
    sz = 18
    for p in pads:
        cx, cy = fx(p['x']), fy(p['y'])
        k = kind(p)
        c = d.block(str(p['no']), cx - sz / 2, cy - sz / 2, sz, sz, fill=FILL[k], size=9, bold=(p['no'] == 1))
        idx = p['no']
        if p['side'] in 'SN':
            near = (idx % 2 == 0)
            off = 24 if near else 40
            lw = 44
            ty = cy + off - 8 if p['side'] == 'N' else cy - off - 8
            d.text(p['sig'], cx - lw / 2, ty, lw, 16, size=10)
            if not near:
                d.line((cx, cy + (sz / 2 if p['side'] == 'N' else -sz / 2)), (cx, cy + (off - 8 if p['side'] == 'N' else -(off - 8))))
        else:
            tx = cx + 14 if p['side'] == 'W' else cx - 14 - 44
            d.text(p['sig'], tx, cy - 8, 44, 16, size=10, align='left' if p['side'] == 'W' else 'right')
    p1 = pads[0]
    d.text('(0, 0)', fx(0) - 30, fy(0) + 4, 60, 16, size=10, bold=True, align='left')
    d.edge((fx(0), fy(0) + 26), (fx(W), fy(0) + 26), label='%g um' % W, start=True)
    d.edge((fx(0) - 14, fy(H)), (fx(0) - 14, fy(0)), start=True)
    d.text('%g\num' % H, fx(0) - 14 - 30, (fy(H) + fy(0)) / 2 - 15, 28, 30, align='right')
    d.save(outdir)

def fig_bondpad(die, pads, outdir):
    S = 2.4
    d = Diagram('padframe-bondpad')
    X0 = 130
    top = 40
    ymax = 150
    base = top + ymax * S
    fy = lambda y: base - y * S
    wid = (129 + 75) * S + 40
    d.block('', X0 - 20, fy(0), wid, 22 * S, fill='#e0e0e0')
    d.text('outside the die', X0 - 20, fy(0) + 22 * S - 20, 200, 16, size=10, align='left')
    d.block('', X0 - 20, fy(16), wid, 13 * S, fill='#fff2cc')
    d.text('seal ring (3 to 16 um from the edge)', X0 + 75 * S + 10, fy(16) + 4, 260, 16, size=10, align='left')
    for cx in (0, 129):
        x = X0 + cx * S
        d.block('', x, fy(26 + 112), 75 * S, 112 * S, fill='#f5f5f5', dashed=True)
        d.block('bond pad\n60 x 60 um', x + 7.5 * S, fy(26 + 62), 60 * S, 60 * S, fill='grey', bold=True)
    d.text('pad cell 75 x 350 um\n(350 um deep, cut here)', X0 + 75 * S + 10, fy(26 + 112) + 6, 200, 30, size=10, align='left')
    d.text('next pad cell (pitch 129 um)', X0 + 129 * S, fy(26 + 112) - 14, 200, 14, size=9, align='left') if False else None
    x1 = X0 + 7.5 * S; x2 = x1 + 60 * S; x3 = X0 + 129 * S + 7.5 * S
    yd = fy(26 + 62) - 14
    for xx in (x1, x2, x3):
        d.line((xx, yd - 24), (xx, fy(26 + 62)), dashed=True)
    d.edge((x1, yd), (x2, yd), start=True)
    d.text('60', x1 + 60 * S / 2 - 15, yd - 18, 30, 16, size=10)
    d.edge((x2, yd), (x3, yd), start=True)
    d.text('69 (spacing)', (x2 + x3) / 2 - 40, yd - 18, 80, 16, size=10)
    d.edge((x1, yd - 20), (x3, yd - 20), start=True)
    d.text('pitch 129 (south, north) or 141 (east, west)', (x1 + x3) / 2 - 130, yd - 38, 260, 16, size=10)
    for off, y1, lab in ((18, 28, '28'), (52, 58, '58')):
        xx = X0 - off
        d.edge((xx, fy(0)), (xx, fy(y1)), start=True)
        d.text(lab, xx - 34, fy(y1 / 2) - 8, 30, 16, size=10, align='right')
    d.line((X0 - 52, fy(58)), (x1 + 30 * S, fy(58)), dashed=True)
    d.text('+', x1 + 30 * S - 6, fy(58) - 8, 12, 16, size=12, bold=True)
    d.line((X0 - 18, fy(28)), (x1, fy(28)), dashed=True)
    d.text('28: die edge to the opening. 58: die edge to the pad centre. All in um.', X0 - 120, fy(0) + 22 * S + 8, 500, 16, size=10, align='left')
    d.save(outdir)

def fig_cob(pads, conn, names, outdir):
    bynet = {p['cobnet']: p for p in pads}
    r1, r2 = conn['run-1'], conn['run-2']
    d = Diagram('cob-mapping')
    rowh = 18
    top = 66
    cw = 28
    cx_l, cx_r = 330, 410
    def label(net):
        if net == 'GND':
            return 'GND', 'GND', 'all GND', 'gnd'
        p = bynet[net]
        return p['sig'], net, 'pad %d' % p['no'], kind(p)
    d.text('Connector pins 1-35 and 70-36 (70-pin mezzanine, two rows)', 6, 6, 500, 16, size=12, bold=True, align='left')
    for x, t, al, w in ((6, 'tricycle signal', 'left', 110), (112, 'die pad', 'left', 70), (200, 'COB net', 'right', 110)):
        d.text(t, x, 36, w, 16, size=12, italic=True, align=al)
    x0 = cx_r + cw + 8
    for x, t, al, w in ((x0, 'COB net', 'left', 110), (x0 + 118, 'die pad', 'left', 80), (x0 + 206, 'tricycle signal', 'left', 110)):
        d.text(t, x, 36, w, 16, size=12, italic=True, align=al)
    for i in range(35):
        y = top + i * rowh
        for pin, cx, left in ((i + 1, cx_l, True), (70 - i, cx_r, False)):
            net = r1[pin]
            sig, nn, pd_, k = label(net)
            diff = (r2[pin] != net)
            d.block(str(pin), cx, y, cw, rowh - 1, fill=FILL[k], size=11, bold=diff)
            if left:
                d.text(sig, 6, y - 1, 100, rowh, size=12, align='left')
                d.text(pd_, 112, y - 1, 80, rowh, size=12, align='left')
                d.text(nn, 200, y - 1, 110, rowh, size=12, align='right')
            else:
                x0 = cx + cw + 8
                d.text(nn, x0, y - 1, 110, rowh, size=12, align='left')
                d.text(pd_, x0 + 118, y - 1, 80, rowh, size=12, align='left')
                d.text(sig, x0 + 206, y - 1, 80, rowh, size=12, align='left')
    yb = top + 35 * rowh + 6
    for i, (k, t) in enumerate([('sig', 'GPIO'), ('clkrst', 'clk, rst_n'), ('jtag', 'cJTAG'), ('vdd', 'supply'), ('gnd', 'GND')]):
        d.block('', 6 + i * 110, yb, 12, 12, fill=FILL[k], size=11)
        d.text(t, 6 + i * 110 + 15, yb - 4, 90, 20, align='left', size=12)
    d.text('Bold pin number: the run 2 board has another net here (pins 12-15).', 6, yb + 20, 560, 16, size=12, align='left')
    d.save(outdir)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--def', dest='defn', required=True)
    ap.add_argument('--lef', required=True)
    ap.add_argument('--cob', required=True)
    ap.add_argument('--slot', default=os.path.join(ROOT, 'librelane', 'slots', 'slot_1x0p5.yaml'))
    a = ap.parse_args()
    die, pads, lef = build(a)
    conn, names = cob(a, pads)
    common = os.path.join(ROOT, 'docs', 'common')
    table_pads(pads, os.path.join(common, 'padframe-table.adoc'))
    table_cob(pads, conn, names, os.path.join(common, 'cob-table.adoc'))
    dia = os.path.join(ROOT, 'docs', 'diagrams')
    fig_pinout(die, pads, dia)
    fig_bondpad(die, pads, dia)
    fig_cob(pads, conn, names, dia)
    for p in pads:
        print(p['no'], p['side'], p['inst'], p['cell'], p['ori'], p['x'], p['y'], p['sig'], p['cobnet'])

if __name__ == '__main__':
    main()
