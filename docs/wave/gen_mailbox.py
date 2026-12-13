"""Sample build/mailbox.vcd (mailbox_tb.sv) into mailbox-doorbell.json
(SET then CLR of core 1's doorbell) and mailbox-sem.json (two reads of
SEM[0], then the start of its release). Run through `make waves`. The windows are
tied to the frame sequence in mailbox_tb.sv."""
import json
from v2w import lane, encode, raw

f, g = 'build/mailbox.vcd', 10000
T = lambda c: 10000 + 20000 * c

def frame(t0, t1, cuts, bits=True):
    """Label the request frame: 15 header beats, then data beats d0-d31."""
    k0 = (t0 - T(0)) // g
    rxv = raw(f, T(0), t1, g, 'rx_vld')
    seq, n = [], 0
    for k in range(0, len(rxv), 2):
        if rxv[k] == '1':
            lab = ('3', 'header') if n < 15 else ('4', f'd{n - 15}' if bits else 'write data')
            n += 1
        else:
            lab, n = ('z', None), 0
        seq += [lab, lab]
    return encode('rx (frame)', seq[k0:], cuts)

def response(t0, t1, cuts):
    txv, we = raw(f, t0, t1, g, 'tx_vld'), raw(f, t0, t1, g, 'dut.we_i')
    seq, n = [], 0
    for k in range(0, len(txv), 2):
        if txv[k] != '1': lab, n = ('z', None), 0
        elif we[k] == '1': lab = ('=', 'ok')
        else:
            lab = ('5', f'q{n}' if n < 1 else 'q1-q31'); n += 1
        seq += [lab, lab]
    return encode('tx (response)', seq, cuts)

W = {}

S, C = 57, 115
t0, t1 = T(S + 14), T(C + 51)
cyc = lambda c: 2 * (c - (S + 14))
cuts = [(cyc(S + 18), cyc(S + 48)), (cyc(S + 51), cyc(C + 14)), (cyc(C + 18), cyc(C + 47))]
L = lambda *a, **k: lane(f, t0, t1, g, *a, cuts=cuts, **k)
W['mailbox-doorbell'] = [
    L('clk', 'clk', 'clk'),
    L('rx_vld', 'rx_vld'),
    frame(t0, t1, cuts),
    L('rx', 'rx', oe='rx_vld'),
    {},
    L('stb', 'dut.stb_i'),
    L('ack', 'dut.ack_o'),
    L('tx_vld', 'tx_vld'),
    response(t0, t1, cuts),
    {},
    L('PEND = irq_o[2:0]', 'irq', 'bus', brick='7'),
]

R1, R2, WR = 169, 222, 275
t0, t1 = T(R1 + 14), T(WR + 17)
cyc = lambda c: 2 * (c - (R1 + 14))
cuts = [(cyc(R1 + 20), cyc(R2 + 15)), (cyc(R2 + 20), cyc(WR + 14))]
L = lambda *a, **k: lane(f, t0, t1, g, *a, cuts=cuts, **k)
W['mailbox-sem'] = [
    L('clk', 'clk', 'clk'),
    L('rx_vld', 'rx_vld'),
    frame(t0, t1, cuts),
    L('rx', 'rx', oe='rx_vld'),
    {},
    L('stb', 'dut.stb_i'),
    L('ack', 'dut.ack_o'),
    L('tx_vld', 'tx_vld'),
    L('tx', 'tx', oe='tx_vld'),
    response(t0, t1, cuts),
    {},
    L('SEM[0]', 'sem0'),
    L('sem_q', 'dut.sem_q'),
]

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
