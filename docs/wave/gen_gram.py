"""Sample build/gram.vcd (gram_tb.sv) into gram-write.json (a byte write)
and gram-read.json (a word read). Run through `make waves`.
The windows are tied to the frame sequence in gram_tb.sv."""
import json
from v2w import lane, encode, raw

f, g = 'build/gram.vcd', 10000
T = lambda c: 10000 + 20000 * c
F, R = 111, 165

def window(c0, c1, segs):
    """Cycles c0..c1 with cuts between the segments [(a, b), ...] (cycles)."""
    cyc = lambda c: 2 * (c - c0)
    cuts = [(cyc(b), cyc(a2)) for (_, b), (a2, _) in zip(segs, segs[1:])]
    return T(c0), T(c1), cuts

def lanes(t0, t1, cuts):
    L = lambda *a, **k: lane(f, t0, t1, g, *a, cuts=cuts, **k)
    R_ = lambda path: raw(f, t0, t1, g, path)
    k0 = (t0 - T(0)) // g
    rxv_all = raw(f, T(0), t1, g, 'rx_vld')
    rxv, txv, we, wb, busy = R_('rx_vld'), R_('tx_vld'), R_('dut.we_i'), R_('dut.wbeat'), R_('dut.busy')

    def frame():
        """Label the request frame: 15 header beats, then 32 data beats."""
        seq, n = [], 0
        for k in range(0, len(rxv_all), 2):
            if rxv_all[k] == '1':
                lab = ('3', 'header') if n < 15 else ('4', 'write data')
                n += 1
            else:
                lab, n = ('z', None), 0
            seq += [lab, lab]
        return encode('rx (frame)', seq[k0:], cuts)

    def response():
        seq = []
        for k in range(len(txv)):
            if txv[k] != '1': seq.append(('z', None))
            elif we[k] == '1': seq.append(('=', 'ok'))
            else: seq.append(('5', 'read data'))
        return encode('tx (response)', seq, cuts)

    def masked(name, path, fmt, brick='='):
        """A header field: not valid while the frame shifts in."""
        v = R_(path)
        seq = []
        for k in range(len(v)):
            if rxv[k] == '1' or 'x' in v[k]: seq.append(('x', None))
            else: seq.append((brick, fmt(int(v[k], 2))))
        return encode(name, seq, cuts)

    def word_buf():
        v = R_('dut.dat')
        seq, b = [], '='
        for k in range(len(v)):
            if wb[k] == '1': seq.append(('4', 'shift in')); b = '4'
            else:
                if k and busy[k - 1] == '1' and v[k] != v[k - 1]: b = '5'
                seq.append((b, f'{int(v[k], 2):08X}'))
        return encode('dat (buffer)', seq, cuts)

    return [
        L('clk', 'clk', 'clk'),
        L('rx_vld', 'rx_vld'),
        frame(),
        {},
        ['port',
         L('stb', 'dut.stb_i'),
         masked('we', 'dut.we_i', str),
         masked('sel', 'dut.sel_i', lambda x: f'{x:04b}'),
         masked('f_a1 (word)', 'a1', lambda x: f'{x:03X}', '3')],
        {},
        ['macros',
         L('ce[3:0]', 'ce', 'hex'),
         L('q1[3:0]', 'q1', 'hex', brick='5')],
        {},
        L('busy', 'dut.busy'),
        word_buf(),
        L('ack', 'dut.ack_o'),
        L('tx_vld', 'tx_vld'),
        response(),
    ]

W = {
    'gram-write': lanes(*window(F - 1, F + 53, [(F - 1, F + 2), (F + 14, F + 16), (F + 44, F + 53)])),
    'gram-read': lanes(*window(R - 1, R + 52, [(R - 1, R + 2), (R + 13, R + 22), (R + 49, R + 52)])),
}

def split(sig, near=3):
    """Start a new brick after a gap when the brick's label would sit on
    the gap (its centre within `near` slots of it) and both parts have
    room for the label."""
    for s in sig:
        if isinstance(s, list): split(s[1:], near); continue
        if not s or 'data' not in s: continue
        w = list(s['wave'])
        data = list(s['data'])
        while True:
            bricks, i = [], -1
            for k, c in enumerate(w):
                if c in '=2345679':
                    i += 1; bricks.append([k, k + 1, i])
                elif c in '.|' and bricks and bricks[-1][1] == k:
                    bricks[-1][1] = k + 1
            hit = None
            for a, b, i in bricks:
                n = len(data[i]) // 2 + 1
                gaps = [k for k in range(a, b) if w[k] == '|' and k - a >= n and b - k - 1 >= n]
                if any(abs(k - (a + b) / 2) < near for k in gaps):
                    hit = (min(gaps, key=lambda k: abs(k - (a + b) / 2)), i); break
            if not hit: break
            k, i = hit
            w[k + 1] = w[next(j for j in range(k, -1, -1) if w[j] in '=2345679')]
            data.insert(i + 1, data[i])
        s['wave'], s['data'] = ''.join(w), data
    return sig

def fmt(sig, ind='  '):
    out = []
    for s in sig:
        if isinstance(s, list):
            out.append(ind + '[' + json.dumps(s[0]) + ',\n' + fmt(s[1:], ind + '  ') + '\n' + ind + ']')
        else:
            out.append(ind + json.dumps(s, separators=(', ', ': ')))
    return ',\n'.join(out)

for k, sig in W.items():
    with open(k + '.json', 'w') as fh:
        fh.write('{ "signal": [\n' + fmt(split(sig)) + '\n] }\n')
