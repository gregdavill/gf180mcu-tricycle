"""Sample the PSM waveform sources (build/psm.vcd, build/psm_br.vcd from
psm_tb.sv) into the WaveJSON files of the PSM and bridge chapters:

  psm-exec.json     psm_demo.s: TXF write, PULL, WAIT, SHIFT with side-set
                    SCK and CS#, PUSH, RXF read (PSM1-like, 8 pins)
  psm-br-read.json  bridge read at 0x8100_0040 with fw/psm/psram.s (0xEB)
  psm-br-seq.json   the sequential read at 0x8100_0044 that follows

Grid: 10 ns, half the 20 ns clock (two slots per clock cycle). The windows
are placed on events of the VCDs (bus strobes, FIFO pushes); the cuts are
slot ranges relative to the window start. Run through `make waves`.
"""
import json
from v2w import lane, encode, raw, chan

G = 10000

def rises(fn, path):
    ch = chan(fn, path)
    return [t for (t, v), (_, p) in zip(ch[1:], ch[:-1]) if v == '1' and p != '1']

def custom(fn, t0, t1, name, path, fmt, brick='=', valid=None, cuts=()):
    """Lane with a value formatter fmt(bits) -> label, 'z' or 'x' (None);
    valid: a 1-bit signal, 'x' where it is not 1."""
    vals = raw(fn, t0, t1, G, path)
    vv = raw(fn, t0, t1, G, valid) if valid else None
    seq = []
    for k, v in enumerate(vals):
        if vv is not None and vv[k] != '1':
            seq.append(('x', None))
            continue
        lab = fmt(v)
        if lab in ('x', 'z', None):
            seq.append((lab or 'x', None))
        else:
            seq.append((brick, lab))
    return encode(name, seq, cuts)

def known(v):
    return all(c in '01' for c in v)

def hexw(v):
    return f"{int(v, 2):08X}" if known(v) else 'x'

def byte_hi(v):
    v = ext(v, 32)
    return f"{int(v[:8], 2):02X}" if known(v[:8]) else 'x'

def byte_lo(v):
    return f"{int(v[-8:], 2):02X}" if known(v[-8:]) else 'x'

def dec(v):
    return str(int(v, 2)) if known(v) else 'x'

def ext(v, n):
    return v.rjust(n, v[0] if v[0] in 'xXzZ' else '0')

def nib(v):
    v = ext(v, 4)
    if all(c in 'zZ' for c in v):
        return 'z'
    return f"{int(v, 2):X}" if known(v) else 'x'

def pin(n):
    def f(v):
        c = ext(v, 32)[-1 - n]
        return c.lower() if c in 'xXzZ' else c
    return f

def bitlane(fn, t0, t1, name, path, n, cuts=()):
    vals = raw(fn, t0, t1, G, path)
    seq = [(pin(n)(v), None) for v in vals]
    return encode(name, seq, cuts)

W = {}

f = 'build/psm.vcd'
tp = rises(f, 'u_tx.push')[0]
tq = rises(f, 'u_rx.pop')[0]
t0, t1 = tp - 2 * G, tp + 40 * G
cut = [(10, 14), (22, 30)]
L = lambda *a, **k: lane(f, t0, t1, G, *a, cuts=cut, **k)
C = lambda *a, **k: custom(f, t0, t1, *a, cuts=cut, **k)
B = lambda name, n: bitlane(f, t0, t1, name, 'psm_tb.pad', n, cuts=cut)
W['psm-exec'] = [
    L('clk', 'psm_tb.clk', 'clk'),
    ['bus',
     L('TXF push', 'u_tx.push'),
     L('TX level', 'u_tx.used', 'bus'),
     L('RX level', 'u_rx.used', 'bus')],
    {},
    ['state machine',
     L('PC', 'u_core.pc', 'bus', brick='7'),
     L('STALLED', 'u_core.stalled'),
     L('TX pop', 'u_core.tx_pop'),
     C('OSR[31:24]', 'u_core.dbg_osr', byte_hi, brick='4'),
     C('ISR[7:0]', 'u_core.dbg_isr', byte_lo, brick='5'),
     L('RX push', 'u_core.rx_push')],
    {},
    ['pads',
     B('RDY (pin 4)', 4),
     B('CS# (pin 0)', 0),
     B('SCK (pin 1)', 1),
     B('MOSI (pin 2)', 2),
     B('MISO (pin 3)', 3)],
]

f = 'build/psm_br.vcd'
STM = {0: 'IDLE', 1: 'HDR', 2: 'DATA', 3: 'RSP', 4: 'REL'}
stb = rises(f, 'u_bridge.m_stb')
rsp = rises(f, 'u_bridge.mem_tx_vld')

def rdata(t0, t1, cut):
    """Read data: the response word (byte swapped) during the ack, then the
    port buffer while the response goes out"""
    ack = raw(f, t0, t1, G, 'u_bridge.m_ack')
    vld = raw(f, t0, t1, G, 'u_bridge.mem_tx_vld')
    rd = raw(f, t0, t1, G, 'u_bridge.m_rdata')
    buf = raw(f, t0, t1, G, 'u_bridge.m_buf')
    seq = []
    for k in range(len(ack)):
        v = rd[k] if ack[k] == '1' else buf[k] if vld[k] == '1' else None
        seq.append(('5', hexw(v)) if v and known(v) else ('x', None))
    return encode('read data', seq, cut)

def bridge(t0, t1, cut):
    L = lambda *a, **k: lane(f, t0, t1, G, *a, cuts=cut, **k)
    C = lambda *a, **k: custom(f, t0, t1, *a, cuts=cut, **k)
    return [
        L('clk', 'psm_tb.clk', 'clk'),
        ['SBUS',
         L('rx_vld', 'u_bridge.mem_rx_vld'),
         L('tx_vld', 'u_bridge.mem_tx_vld')],
        {},
        ['bridge',
         L('stb', 'u_bridge.m_stb'),
         L('state', 'u_bridge.st', 'map', STM, brick='7'),
         C('request', 'u_bridge.hdr_q', hexw, brick='3', valid='u_bridge.busy'),
         L('TX valid', 'u_bridge.txs_valid'),
         L('RX valid', 'u_bridge.rxs_valid'),
         L('ack', 'u_bridge.m_ack'),
         rdata(t0, t1, cut)],
        {},
        ['PSM0',
         L('TX pop', 'u_core.tx_pop'),
         L('PC', 'u_core.pc', 'bus', brick='7'),
         L('RX push', 'u_core.rx_push')],
        {},
        ['pads',
         bitlane(f, t0, t1, 'CS#', 'psm_tb.pad', 0, cuts=cut),
         bitlane(f, t0, t1, 'SCK', 'psm_tb.pad', 1, cuts=cut),
         bitlane(f, t0, t1, 'IO0', 'psm_tb.pad', 2, cuts=cut),
         C('IO[3:0]', 'psm_tb.io', nib)],
    ]

t0 = stb[0] - 2 * G
W['psm-br-read'] = bridge(t0, t0 + 36 * G, [(24, 28)])
t0 = stb[0] + 46 * G
t1 = rsp[0] + 2 * G
W['psm-br-data'] = bridge(t0, t1, [(4, 10), (16, 24), (28, 38)])

t0 = stb[1]
t1 = rsp[1] + 2 * G
W['psm-br-seq'] = bridge(t0, t1, [(4, 8), (10, 14), (28, 36)])

for name, lanes in W.items():
    with open(f'{name}.json', 'w') as fh:
        fh.write('{signal: [\n' + ',\n'.join(json.dumps(l) for l in lanes) + '\n]}\n')
