"""Sample build/dma.vcd (dma_tb.sv) into dma-read.json, dma-turn.json and dma-write.json:
channel 0 copies one word in GRAM, paced by trig[2] (the read, then the
write), then ends (COUNT = 0: DONE, irq[0]).
Run through `make waves`. The window is tied to the sequence in
dma_tb.sv (the trigger rises at cycle TRIG)."""
import json
from v2w import lane, encode, raw

f, g = 'build/dma.vcd', 10000
T = lambda c: 10000 + 20000 * c
ST = dict(enumerate('ARB CHK RREQ RTX RRSP WREQ WTX WRSP'.split()))

TRIG = 217
hlen = 15

def lanes(segs, end):
    """Cycles in segments [(a, b), ...], cuts between them."""
    c0, c1 = segs[0][0], segs[-1][1]
    cyc = lambda c: 2 * (c - c0)
    cuts = [(cyc(b_), cyc(a2)) for (_, b_), (a2, _) in zip(segs, segs[1:])]
    t0, t1 = T(c0), T(c1)
    L = lambda *a, **k: lane(f, t0, t1, g, *a, cuts=cuts, **k)
    R = lambda p: raw(f, t0, t1, g, p)
    st, beat, rxv = R('st'), R('beat'), R('mrxv')

    def tx_fields():
        """The request frame of the DMA: we, sel, address, write data."""
        seq = []
        for k in range(len(st)):
            s_, b = ST[int(st[k], 2)], int(beat[k], 2)
            if s_ not in ('RTX', 'WTX'): seq.append(('z', None))
            elif b == 0: seq.append(('=', 'we'))
            elif b < 5: seq.append(('=', 'sel'))
            elif b < hlen: seq.append(('3', 'address'))
            else: seq.append(('4', 'write data'))
        return encode('m_tx', seq, cuts)

    def rx_fields():
        seq = []
        for k in range(len(st)):
            if rxv[k] != '1': seq.append(('z', None))
            elif ST[int(st[k], 2)] == 'RRSP': seq.append(('5', 'read data'))
            else: seq.append(('=', 'ok'))
        return encode('m_rx', seq, cuts)

    def rotation():
        """The ring rotation of the channel's registers during a frame."""
        on, k_ = R('dut.rot_on'), R('dut.rot_k')
        seq = []
        for k in range(len(on)):
            if on[k] != '1': seq.append(('z', None))
            elif k_[k] == '1': seq.append(('=', 'SRC'))
            else: seq.append(('=', 'DST, COUNT'))
        return encode('rotation', seq, cuts)

    return [
        L('clk', 'clk', 'clk'),
        L('trig[2]', 'trig2'),
        L('state', 'st', 'map', ST, brick='7'),
        {},
        ['SBUS master',
         L('m_req', 'mreq'),
         L('m_gnt', 'mgnt'),
         L('m_tx_vld', 'mtxv'),
         tx_fields(),
         L('m_rx_vld', 'mrxv'),
         rx_fields()],
        {},
        rotation(),
    ] + end(L)

chan = lambda L: [{}, ['channel 0', L('CTRL.EN', 'en0'), L('STATUS.DONE', 'done0'),
                         L('irq[0]', 'irq0')]]
W = {
    'dma-read': lanes([(TRIG - 1, TRIG + 12), (TRIG + 19, TRIG + 22)], lambda L: []),
    'dma-turn': lanes([(TRIG + 20, TRIG + 23), (TRIG + 50, TRIG + 63)], lambda L: []),
    'dma-write': lanes([(TRIG + 62, TRIG + 66), (TRIG + 102, TRIG + 114)], chan),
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
