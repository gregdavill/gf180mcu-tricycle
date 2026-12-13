"""Build draw.io block diagrams in the house style and export them as
editable SVGs (docs/diagrams/*.drawio.svg).

The .drawio.svg files are the sources: open one in draw.io (desktop or
app.diagrams.net), edit, save. This module is only a quick way to start a
new diagram from Python with the same styles:

    from dio import Diagram
    d = Diagram('uart')
    a = d.block('tx shift register', 40, 40, 140, 50, fill='green')
    b = d.block('pad', 260, 40, 80, 50, fill='grey')
    d.edge(a, b, 'TXD')
    d.save()                      # -> docs/diagrams/uart.drawio.svg

Style (shared with the gf180-sram-mbist datasheets):
  Noto Serif 12 px (the PDF body font), plain SVG text (html=0), 1.5 px
  black outlines, square corners, block arrowheads (size 5). Fills give the
  kind of element (see docs/common/figures.adoc for the legend):

    green   logic of the block that the figure describes
    blue    processors, bus masters, JTAG / debug
    yellow  other blocks of the chip (context)
    orange  memories: SRAM / ROM macros, FIFOs
    purple  clock and reset cells: gates, muxes, synchronisers
    grey    pads and off-chip devices
    white   registers, plain boxes
    red     error / fault paths (edges)

  Text never wraps (whiteSpace=nowrap: wrapped plain-SVG text is placed
  wrongly in the PDF); break lines with '\n' in the label.

  Regions (clock or power domains, groupings) are pale rounded areas with
  no outline and the label at the bottom.

Export needs draw.io: DRAWIO=/path/to/drawio, else `drawio` from PATH,
else `nix shell nixpkgs#drawio`.
"""
import html
import os
import base64
import shutil
import subprocess
import tempfile


def _esc(label):
    """XML attribute value; '\n' must become &#xa; (a raw newline in an
    attribute is read back as a space)."""
    return html.escape(label, quote=True).replace('\n', '&#xa;')

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.normpath(os.path.join(HERE, '..', 'diagrams'))

FONT = 'fontFamily=Noto Serif;fontSize=12;html=0;'
FILLS = {
    'green': '#d5e8d4', 'blue': '#dae8fc', 'yellow': '#fff2cc',
    'orange': '#ffe6cc', 'purple': '#e1d5e7', 'grey': '#f5f5f5',
    'white': '#ffffff', 'red': '#f8cecc', 'cyan': '#d4f1f4', 'none': 'none',
}
RED = '#b85450'


def _fill(f):
    return FILLS.get(f, f)


class Cell:
    def __init__(self, cid, x=0, y=0, w=0, h=0):
        self.id, self.x, self.y, self.w, self.h = cid, x, y, w, h

    @property
    def cx(self): return self.x + self.w / 2
    @property
    def cy(self): return self.y + self.h / 2
    @property
    def r(self): return self.x + self.w
    @property
    def b(self): return self.y + self.h


class Diagram:
    def __init__(self, name):
        self.name = name
        self.cells = []
        self.n = 1

    def _id(self):
        self.n += 1
        return f'{self.name}-{self.n}'

    def _vertex(self, label, x, y, w, h, style, parent='1'):
        c = Cell(self._id(), x, y, w, h)
        self.cells.append(
            f'<mxCell id="{c.id}" value="{_esc(label)}" style="{style}" '
            f'vertex="1" parent="{parent}"><mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" '
            f'as="geometry"/></mxCell>')
        return c

    def block(self, label, x, y, w, h, fill='green', bold=False, valign='middle',
              align='center', dashed=False, size=12):
        st = (f'rounded=0;whiteSpace=nowrap;{FONT}fontSize={size};fillColor={_fill(fill)};'
              f'strokeColor=#000000;verticalAlign={valign};align={align};strokeWidth=1.5;'
              + ('fontStyle=1;' if bold else '') + ('dashed=1;' if dashed else ''))
        return self._vertex(label, x, y, w, h, st)

    def state(self, label, x, y, w=90, h=40, fill='green'):
        """FSM state (ellipse)."""
        st = f'ellipse;whiteSpace=nowrap;{FONT}fillColor={_fill(fill)};strokeColor=#000000;strokeWidth=1.5;'
        return self._vertex(label, x, y, w, h, st)

    def region(self, label, x, y, w, h, fill='green', bold=False):
        """Pale background area (clock / power domain, sub-system)."""
        st = (f'rounded=1;arcSize=4;whiteSpace=nowrap;{FONT}fillColor={_fill(fill)};strokeColor=none;'
              f'opacity=60;verticalAlign=bottom;' + ('fontStyle=1;' if bold else 'fontStyle=0;'))
        return self._vertex(label, x, y, w, h, st)

    def text(self, label, x, y, w=100, h=20, align='center', size=11, bold=False, italic=False,
             color=None):
        style = (1 if bold else 0) | (2 if italic else 0)
        st = (f'text;whiteSpace=nowrap;{FONT}fontSize={size};align={align};verticalAlign=middle;'
              f'strokeColor=none;fillColor=none;fontStyle={style};'
              + (f'fontColor={color};' if color else ''))
        return self._vertex(label, x, y, w, h, st)

    def image(self, path, x, y, w, h, label=''):
        """Embed a PNG / JPEG file as an image cell (data URI, so the exported
        SVG is self-contained)."""
        ext = os.path.splitext(path)[1].lower().lstrip('.')
        mime = 'jpeg' if ext in ('jpg', 'jpeg') else ext
        with open(path, 'rb') as f:
            b64 = base64.b64encode(f.read()).decode()
        st = (f'shape=image;imageAspect=0;verticalLabelPosition=bottom;verticalAlign=top;'
              f'{FONT}image=data:image/{mime},{b64};')
        return self._vertex(label, x, y, w, h, st)

    def triangle(self, x, y, w, h, corner='sw', fill='#000000', stroke='#000000'):
        """Right triangle whose right angle is at the given corner of the
        bounding box (sw, se, nw, ne)."""
        pts = {'sw': ((0, 0), (0, 1), (1, 1)), 'se': ((1, 0), (1, 1), (0, 1)),
               'nw': ((0, 1), (0, 0), (1, 0)), 'ne': ((1, 1), (1, 0), (0, 0))}[corner]
        st = (f'shape=mxgraph.basic.orthogonal_triangle;fillColor={fill};strokeColor={stroke};strokeWidth=1;')
        flip = {'sw': '', 'se': 'flipH=1;', 'nw': 'flipV=1;', 'ne': 'flipH=1;flipV=1;'}[corner]
        return self._vertex('', x, y, w, h, st + flip)

    def mux(self, x, y, w=24, h=60, label=''):
        """Multiplexer trapezoid, inputs on the left."""
        st = (f'shape=trapezoid;perimeter=trapezoidPerimeter;direction=south;size=0.25;'
              f'whiteSpace=nowrap;{FONT}fontSize=10;fillColor={FILLS["white"]};strokeColor=#000000;strokeWidth=1.5;')
        return self._vertex(label, x, y, w, h, st)

    def pad(self, label, x, y, w=60, h=24):
        return self.block(label, x, y, w, h, fill='grey', size=11)

    def edge(self, src, dst, label='', points=(), bus=False, dashed=False, red=False,
             start=False, end=True, exit=None, entry=None, rounded=False, label_pos=None):
        """Arrow from src to dst. src / dst are Cells or (x, y) points.
        points: waypoints [(x, y), ...]. exit / entry: (fx, fy) port on the
        source / target box (0..1, 0..1). bus = thick line (multi-bit)."""
        st = (f'endArrow={"block" if end else "none"};endFill=1;endSize=5;'
              f'startArrow={"block" if start else "none"};startFill=1;startSize=5;'
              f'{FONT}fontSize=11;edgeStyle=none;rounded={1 if rounded else 0};'
              f'labelBackgroundColor=#ffffff;strokeColor={RED if red else "#000000"};'
              + (f'fontColor={RED};' if red else '')
              + ('strokeWidth=3;' if bus else 'strokeWidth=1;')
              + ('dashed=1;' if dashed else ''))
        if exit:
            st += f'exitX={exit[0]};exitY={exit[1]};exitDx=0;exitDy=0;'
        if entry:
            st += f'entryX={entry[0]};entryY={entry[1]};entryDx=0;entryDy=0;'
        cid = self._id()
        attrs = ''
        geo = []
        if isinstance(src, Cell):
            attrs += f' source="{src.id}"'
        else:
            geo.append(f'<mxPoint x="{src[0]}" y="{src[1]}" as="sourcePoint"/>')
        if isinstance(dst, Cell):
            attrs += f' target="{dst.id}"'
        else:
            geo.append(f'<mxPoint x="{dst[0]}" y="{dst[1]}" as="targetPoint"/>')
        if points:
            geo.append('<Array as="points">' + ''.join(
                f'<mxPoint x="{x}" y="{y}"/>' for x, y in points) + '</Array>')
        lp = f' x="{label_pos}"' if label_pos is not None else ''
        self.cells.append(
            f'<mxCell id="{cid}" value="{_esc(label)}" style="{st}" edge="1" '
            f'parent="1"{attrs}><mxGeometry{lp} relative="1" as="geometry">{"".join(geo)}'
            f'</mxGeometry></mxCell>')
        return Cell(cid)

    def line(self, p0, p1, points=(), **kw):
        return self.edge(p0, p1, points=points, end=False, **kw)

    def xml(self):
        body = '<mxCell id="0"/><mxCell id="1" parent="0"/>' + ''.join(self.cells)
        return (f'<mxfile><diagram id="{self.name}" name="{self.name}">'
                f'<mxGraphModel grid="0" gridSize="10" guides="1" page="0" math="0" shadow="0">'
                f'<root>{body}</root></mxGraphModel></diagram></mxfile>')

    def save(self, out_dir=OUT_DIR):
        os.makedirs(out_dir, exist_ok=True)
        out = os.path.join(out_dir, self.name + '.drawio.svg')
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, self.name + '.drawio')
            with open(src, 'w') as f:
                f.write(self.xml())
            export(src, out)
        return out


def drawio_cmd():
    exe = os.environ.get('DRAWIO') or shutil.which('drawio')
    return [exe] if exe else ['nix', 'shell', 'nixpkgs#drawio', '-c', 'drawio']


def export(src, out):
    """.drawio (or .drawio.svg) -> editable .drawio.svg, light theme, plain
    SVG text, uncompressed embedded diagram (readable diffs)."""
    cmd = drawio_cmd() + ['-x', '-f', 'svg', '-e', '-u', '--theme', 'light',
                          '--embed-svg-fonts', 'false', '-o', out, src]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode or not os.path.exists(out):
        raise RuntimeError(f'draw.io export failed: {r.stderr[-2000:]}')
    return out


BUBBLE = 7
_LW = 'strokeColor=#000000;strokeWidth=1.5;'


class Sym(Cell):
    """A logic symbol: bounding box plus named pins (absolute coordinates)."""
    def __init__(self, cid, x, y, w, h, ports):
        super().__init__(cid, x, y, w, h)
        self.ports = ports

    def __getattr__(self, name):
        ports = self.__dict__.get('ports', {})
        if name in ports:
            return ports[name]
        raise AttributeError(name)


def _sym_rect(fill):
    return f'rounded=0;whiteSpace=nowrap;{FONT}fillColor={_fill(fill)};{_LW}'


def _sym_text(align='left', size=10, bold=False):
    return (f'text;whiteSpace=nowrap;{FONT}fontSize={size};align={align};verticalAlign=middle;'
            f'strokeColor=none;fillColor=none;' + ('fontStyle=1;' if bold else ''))


def _sym_bubble(cx, cy):
    r = BUBBLE
    return ('v', '', cx - r / 2, cy - r / 2, r, r,
            f'ellipse;whiteSpace=nowrap;{FONT}fillColor=#ffffff;{_LW}')


def _sym_wedge(x, cy):
    """Dynamic-input (clock) wedge on a left edge at x, apex inward."""
    return ('v', '', x, cy - 5, 8, 10,
            f'triangle;direction=east;whiteSpace=nowrap;fillColor=none;{_LW}')


def _sym_stub(pts):
    return ('e', pts, f'endArrow=none;edgeStyle=none;rounded=0;{_LW}')


def _sym_group(self, parts, ports):
    """Emit parts [('v', label, x, y, w, h, style) | ('e', [(x, y)..], style)]
    as one group; returns the Sym."""
    xs, ys = [], []
    for p in parts:
        if p[0] == 'v':
            xs += [p[2], p[2] + p[4]]
            ys += [p[3], p[3] + p[5]]
        else:
            xs += [q[0] for q in p[1]]
            ys += [q[1] for q in p[1]]
    gx, gy = min(xs), min(ys)
    gw, gh = max(xs) - gx, max(ys) - gy
    gid = self._id()
    out = [f'<mxCell id="{gid}" value="" style="group" vertex="1" connectable="0" parent="1">'
           f'<mxGeometry x="{gx:g}" y="{gy:g}" width="{gw:g}" height="{gh:g}" as="geometry"/></mxCell>']
    for p in parts:
        cid = self._id()
        if p[0] == 'v':
            _, label, x, y, w, h, st = p
            out.append(f'<mxCell id="{cid}" value="{_esc(label)}" style="{st}" vertex="1" parent="{gid}">'
                       f'<mxGeometry x="{x - gx:g}" y="{y - gy:g}" width="{w:g}" height="{h:g}" '
                       f'as="geometry"/></mxCell>')
        else:
            pts = [(q[0] - gx, q[1] - gy) for q in p[1]]
            mid = ''.join(f'<mxPoint x="{a:g}" y="{b:g}"/>' for a, b in pts[1:-1])
            out.append(
                f'<mxCell id="{cid}" value="" style="{p[2]}" edge="1" parent="{gid}">'
                f'<mxGeometry relative="1" as="geometry">'
                f'<mxPoint x="{pts[0][0]:g}" y="{pts[0][1]:g}" as="sourcePoint"/>'
                f'<mxPoint x="{pts[-1][0]:g}" y="{pts[-1][1]:g}" as="targetPoint"/>'
                + (f'<Array as="points">{mid}</Array>' if mid else '')
                + '</mxGeometry></mxCell>')
    self.cells.extend(out)
    return Sym(gid, gx, gy, gw, gh, ports)


def _dff(self, x, y, label='', w=50, edge='rise', rst=False, en=False, fill='white', flip=False):
    """D flip-flop: rectangle, D left, Q right, clock wedge at the lower
    left (edge='fall' adds the inversion bubble), optional active-low
    asynchronous reset at the bottom (rst) and enable EN (en). `label`
    is centred in the body. flip=True mirrors it (D and clock on the
    right, Q on the left) for data flowing right to left.
    Pins: d q clk [en] [rst]."""
    h = 60 + (20 if en else 0)
    cy = y + h - 15
    xd, xq = (x + w, x) if flip else (x, x + w)
    sg = -1 if flip else 1
    parts = [('v', label, x, y, w, h, _sym_rect(fill) + 'fontSize=10;'),
             ('v', 'D', xd + sg * 3 - (14 if flip else 0), y + 7, 14, 16,
              _sym_text('right' if flip else 'left')),
             ('v', 'Q', xq - sg * 3 - (0 if flip else 14) + (0 if flip else 0), y + 7, 14, 16,
              _sym_text('left' if flip else 'right')),
             ('v', '', xd - (8 if flip else 0), cy - 5, 8, 10,
              f'triangle;direction={"west" if flip else "east"};whiteSpace=nowrap;fillColor=none;{_LW}')]
    ports = {'d': (xd, y + 15), 'q': (xq, y + 15), 'clk': (xd, cy)}
    if en:
        parts.append(('v', 'EN', xd + sg * 11 - (20 if flip else 0), y + 27, 20, 16,
                      _sym_text('right' if flip else 'left')))
        ports['en'] = (xd, y + 35)
    if edge == 'fall':
        parts.append(_sym_bubble(xd - sg * BUBBLE / 2, cy))
        ports['clk'] = (xd - sg * BUBBLE, cy)
    if rst:
        parts.append(('v', 'R', x + w / 2 - 6, y + h - 18, 12, 16, _sym_text('center')))
        parts.append(_sym_bubble(x + w / 2, y + h + BUBBLE / 2))
        ports['rst'] = (x + w / 2, y + h + BUBBLE)
    return _sym_group(self, parts, ports)


def _latch(self, x, y, label='', w=50, en_low=False, fill='white'):
    """Level-sensitive latch: like dff without the wedge; gate input G
    (en_low adds the bubble: transparent while G is low). Pins: d q g."""
    h = 60
    cy = y + h - 15
    parts = [('v', label, x, y, w, h, _sym_rect(fill) + 'fontSize=10;'),
             ('v', 'D', x + 3, y + 7, 14, 16, _sym_text('left')),
             ('v', 'Q', x + w - 17, y + 7, 14, 16, _sym_text('right')),
             ('v', 'G', x + 3, cy - 8, 14, 16, _sym_text('left'))]
    ports = {'d': (x, y + 15), 'q': (x + w, y + 15), 'g': (x, cy)}
    if en_low:
        parts.append(_sym_bubble(x - BUBBLE / 2, cy))
        ports['g'] = (x - BUBBLE, cy)
    return _sym_group(self, parts, ports)


_GATE_BODY = 'shape=mxgraph.electrical.logic_gates.%s;'


def _gate(self, kind, x, y, w=60, h=40, fill='white'):
    """Distinctive-shape gate with 12 px leads. kind: and or xor nand nor
    xnor not buf tbuf. Pins: in0 in1 out (not / buf: in0 out; tbuf: in0
    en out, en is the stub below the triangle, active high)."""
    kind = kind.lower()
    base = {'nand': 'and', 'nor': 'or', 'xnor': 'xor'}.get(kind, kind)
    if base in ('and', 'or', 'xor'):
        shape = _GATE_BODY % 'logic_gate' + f'operation={base};'
    else:
        shape = _GATE_BODY % 'buffer'
    st = shape + f'whiteSpace=nowrap;fillColor={_fill(fill)};{_LW}'
    parts = [('v', '', x, y, w, h, st)]
    ports = {'out': (x + w, y + h / 2)}
    if base in ('and', 'or', 'xor'):
        ports['in0'], ports['in1'] = (x, y + h / 4), (x, y + 3 * h / 4)
    else:
        ports['in0'] = (x, y + h / 2)
    if kind in ('nand', 'nor', 'xnor', 'not'):
        parts.append(_sym_bubble(x + 0.8 * w + BUBBLE / 2, y + h / 2))
    if kind == 'tbuf':
        top = (x + w / 2, y + 0.75 * h)
        ports['en'] = (x + w / 2, y + h + 8)
        parts.append(_sym_stub([top, ports['en']]))
    return _sym_group(self, parts, ports)


def _mux(self, x, y, w=26, h=60, label='', n=2, fill='white', sel=True):
    """Multiplexer trapezoid, n inputs on the left (numbered), output
    right, select stub at the bottom. Pins: in0..in{n-1} out sel."""
    inset = h / 6 if n == 2 else h / 8
    st = (f'shape=trapezoid;perimeter=trapezoidPerimeter;direction=south;size={inset / h:g};'
          f'whiteSpace=nowrap;{FONT}fontSize=10;fillColor={_fill(fill)};{_LW}')
    parts = [('v', label, x, y, w, h, st)]
    ports = {'out': (x + w, y + h / 2)}
    for i in range(n):
        yy = y + h * (i + 0.5) / n
        ports[f'in{i}'] = (x, yy)
        parts.append(('v', str(i), x + 2, yy - 7, 12, 14, _sym_text('left')))
    if sel:
        ports['sel'] = (x + w / 2, y + h + 6)
        parts.append(_sym_stub([(x + w / 2, y + h - inset / 2), ports['sel']]))
    return _sym_group(self, parts, ports)


def _icg(self, x, y, label='ICG', w=64, h=60, fill='purple'):
    """Integrated clock gate: CLK (wedge) and enable E in, gated clock
    GCLK out. Pins: clk en gclk."""
    parts = [('v', label, x, y, w, h, _sym_rect(fill) + 'fontSize=10;'),
             ('v', 'E', x + 3, y + 7, 14, 16, _sym_text('left')),
             ('v', 'GCLK', x + w - 34, y + 7, 31, 16, _sym_text('right')),
             _sym_wedge(x, y + h - 15),
             ('v', 'CLK', x + 11, y + h - 23, 28, 16, _sym_text('left'))]
    ports = {'en': (x, y + 15), 'clk': (x, y + h - 15), 'gclk': (x + w, y + 15)}
    return _sym_group(self, parts, ports)


def _sync(self, x, y, label='synchroniser', stages=2, rst=False, fill='purple'):
    """Chain of `stages` rising-edge flops on one clock, in a dashed frame.
    Pins: d q clk (the clock rail runs under the flops), rst0.. if rst."""
    w, gap, pad, h = 50, 22, 14, 60
    fw = 2 * pad + stages * w + (stages - 1) * gap
    fh = 2 * pad + h + (BUBBLE if rst else 0) + 30
    frame = self._vertex(label, x, y, fw, fh,
                         f'rounded=0;whiteSpace=nowrap;{FONT}fontSize=10;fillColor=none;'
                         f'strokeColor=#000000;strokeWidth=1;dashed=1;verticalAlign=bottom;')
    ff = [_dff(self, x + pad + i * (w + gap), y + pad, w=w, rst=rst, fill=fill)
          for i in range(stages)]
    rail = y + pad + h + (BUBBLE if rst else 0) + 8
    ports = {'d': ff[0].d, 'q': ff[-1].q, 'clk': (x + 4, rail)}
    for i in range(stages - 1):
        self.edge(ff[i].q, ff[i + 1].d, end=False)
    for f in ff:
        self.edge(ports['clk'], f.clk, end=False,
                  points=[(f.clk[0] - 8, rail), (f.clk[0] - 8, f.clk[1])])
    if rst:
        for i, f in enumerate(ff):
            ports[f'rst{i}'] = f.rst
    return Sym(frame.id, x, y, fw, fh, ports)


def _bubble(self, x, y):
    """Free inversion bubble centred on (x, y)."""
    p = _sym_bubble(x, y)
    return self._vertex('', p[2], p[3], p[4], p[5], p[6])


for _n, _f in (('dff', _dff), ('latch', _latch), ('gate', _gate), ('mux', _mux),
               ('icg', _icg), ('sync', _sync), ('bubble', _bubble)):
    setattr(Diagram, _n, _f)
