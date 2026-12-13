"""Helpers shared by gen_sbus.py and gen_core.py: time spans to keep from an
SBUS access (the rest is cut to gap slots), and a lane that labels each
beat of a frame with its field.

The common figure width holds about 35 slots (17 clocks), so a frame of
47 or more beats is shown as: the request, the first beat (we), the last
beats of the address and of the write data, the wait for the target, the first response beat and
the last response beats. A cut is put at the start of a long field, so its
label sits in the kept part of the field.
"""
from v2w import encode, chan, at

ST = {0: 'IDLE', 1: 'REQ', 2: 'TX', 3: 'RSP', 4: 'ACK', 5: 'ERR'}

class Frame:
    def __init__(self, fn, g, master):
        """master: VCD path prefix of an sbus_master instance (ending in '.')"""
        self.fn, self.g, self.c, self.m = fn, g, 2 * g, master

    def ch(self, name):
        return chan(self.fn, self.m + name)

    def first(self, name, value, after):
        prev = None
        for t, v in self.ch(name):
            if v == value and prev != value and t >= after:
                return t
            prev = v
        raise ValueError(f'{name} never {value} after {after}')

    def runs(self, t0, t1):
        """[(state, start, end)] of the master's FSM in [t0, t1)"""
        out, cur, ts = [], None, None
        for t, v in self.ch('state') + [(t1, 'x')]:
            s = int(v, 2) if 'x' not in v else None
            if s != cur or t >= t1:
                if cur is not None and t > t0 and ts < t1:
                    out.append((cur, max(ts, t0), min(t, t1)))
                cur, ts = s, t
            if t >= t1:
                break
        return out

    def keeps(self, t_stb, pre=1, we=True, sel=False, adr=2, data=3, rx_first=1, rx_last=2,
              post=1, hdr=15, wait=None):
        """Time spans of the access that starts at t_stb (the core's strobe).
        wait: keep only that many clocks of the wait for the target's
        response (default: all of it)"""
        C = self.c
        t_end = None
        for t, v in self.ch('state'):
            if t > t_stb and 'x' not in v and int(v, 2) in (4, 5):
                t_end = t + C
                break
        rr = self.runs(t_stb, t_end)
        tx = [r for r in rr if r[0] == 2]
        rsp = [r for r in rr if r[0] == 3]
        k = [(t_stb - pre * C, (tx[0][1] + (C if we else 0)) if tx else t_end)]
        if tx:
            a = tx[0][1]
            if sel:
                k.append((a + 3 * C, a + 5 * C))
            if adr:
                k.append((a + (hdr - adr) * C, a + hdr * C))
            if tx[0][2] - a > hdr * C:
                k.append((tx[0][2] - data * C, tx[0][2]))
        if rsp:
            a, b = rsp[0][1], rsp[0][2]
            try:
                rx_on = self.first('rx_vld', '1', a)
            except ValueError:
                rx_on = b
            rx_on = min(rx_on, b)
            if wait is None:
                k.append((a, rx_on + rx_first * C))
            else:
                k += [(a, a + wait * C), (rx_on - C, rx_on + rx_first * C)]
            k.append((b - rx_last * C, b))
        k.append((t_end - C, t_end + post * C))
        return k

    def state_lane(self, t0, t1, cuts, name='state'):
        """The master's FSM state. TX is two bricks, the header and the
        write data, so that the label of each lands in a kept span."""
        g = self.g
        st, cnt = self.ch('state'), self.ch('cnt')
        seq = []
        for k in range((t1 - t0) // g):
            t = t0 + k * g + g // 2
            v = at(st, t)
            if 'x' in v:
                seq.append(('x', None))
                continue
            s = int(v, 2)
            lab = ST.get(s, str(s))
            if s == 2 and int(at(cnt, t), 2) >= 15:
                lab = 'TX '
            seq.append(('7', lab))
        return encode(name, seq, cuts)

    def frame_lane(self, t0, t1, cuts, name='frame', wdata=None, error_read=False):
        """Field of each beat: we, sel, address, write data, read data or the
        write's status. wdata(t): the store data (default: from tx)."""
        g, C = self.g, self.c
        st, cnt, we = self.ch('state'), self.ch('cnt'), self.ch('wb_we')
        sel, adr, rxv, rx, tx = (self.ch('wb_sel'), self.ch('wb_adr'), self.ch('rx_vld'),
                                 self.ch('rx'), self.ch('tx'))
        iv = lambda c, t: int(at(c, t), 2)
        seq, wd, rd = [], None, None
        for k in range((t1 - t0) // g):
            t = t0 + k * g + g // 2
            s = iv(st, t)
            if s == 2:
                c = iv(cnt, t)
                if c == 0:
                    seq.append(('=', f'we={iv(we, t)}'))
                elif c < 5:
                    seq.append(('=', f'sel={iv(sel, t):X}'))
                elif c < 15:
                    seq.append(('3', f'adr {(iv(adr, t) >> 2) & 0x3ff:03X}'))
                else:
                    if wd is None:
                        t15 = t - (c - 15) * C
                        wd = sum(iv(tx, t15 + j * C) << j for j in range(32))
                    seq.append(('4', f'{wd:08X}'))
            elif s == 3 and at(rxv, t) == '1':
                if iv(we, t):
                    seq.append(('=', 'error' if at(rx, t) == '1' else 'ok'))
                elif error_read and at(rxv, t + C) != '1' and iv(cnt, t) == 0:
                    seq.append(('=', 'error'))
                else:
                    if rd is None:
                        rd = sum(iv(rx, t + j * C) << j for j in range(32))
                    seq.append(('5', f'{rd:08X}'))
            else:
                seq.append(('z', None))
                if s == 0:
                    wd, rd = None, None
        return encode(name, seq, cuts)

def cuts_for(t0, t1, keeps, g):
    """Slot cuts [a, b) for everything in [t0, t1) outside the kept spans.
    Spans closer than two clocks are joined (a gap must save time)."""
    ks = sorted((max(a, t0), min(b, t1)) for a, b in keeps if b > t0 and a < t1)
    merged = []
    for a, b in ks:
        if merged and a <= merged[-1][1] + 4 * g:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    cuts, pos = [], t0
    for a, b in merged:
        if a > pos:
            cuts.append(((pos - t0) // g, (a - t0) // g))
        pos = max(pos, b)
    if pos < t1:
        cuts.append(((pos - t0) // g, (t1 - t0) // g))
    return [c for c in cuts if c[1] > c[0]]

def width(sig):
    """Slots of the widest lane"""
    n = 0
    for s in sig:
        if isinstance(s, list):
            n = max(n, width(s[1:]))
        elif isinstance(s, dict) and 'wave' in s:
            n = max(n, len(s['wave']))
    return n
