"""Sample the core waveform source (build/core.vcd, core_tb.sv) into the
WaveJSON files of docs/spec/sections/processor.adoc and clic.adoc. Run
through `make waves`.

Each diagram is a list of time spans kept from the simulation (found from
events in the VCD: bus strobes, the master's states, the interrupt
source, the CLIC rotation); the time between them is cut to one gap slot.
"""
import json
from v2w import lane, encode, chan, at
from sbus_frame import Frame, ST, cuts_for, width

F = 'build/core.vcd'
G = 10
C = 2 * G
M = 'u_core.u_sbus.'
K = 'u_core.u_clic.'
FR = Frame(F, G, M)

def edges(path, value='1', after=0):
    """Times at which path becomes value"""
    out, prev = [], None
    for t, v in chan(F, path):
        if v == value and prev != value and t >= after:
            out.append(t)
        prev = v
    return out

def first(path, value='1', after=0):
    return edges(path, value, after)[0]

def next_lane(t0, t1, cuts, name='NEXT'):
    """The value a NEXT read returns: nxt, or 0xFFFF_FFFF without nxt_v"""
    n = (t1 - t0) // G
    seq = []
    for k in range(n):
        t = t0 + k * G + G // 2
        if at(chan(F, K + 'nxt_v'), t) == '1':
            seq.append(('5', str(int(at(chan(F, K + 'nxt'), t), 2))))
        else:
            seq.append(('5', 'FFFF_FFFF'))
    return encode(name, seq, cuts)

def fmt(sig, ind='  '):
    out = []
    for s in sig:
        if isinstance(s, list):
            out.append(ind + '[' + json.dumps(s[0]) + ',\n' + fmt(s[1:], ind + '  ') + '\n' + ind + ']')
        else:
            out.append(ind + json.dumps(s, separators=(', ', ': ')))
    return ',\n'.join(out)

W = {}
SC = {int(v, 2): t for t, v in chan(F, 'scen') if 'x' not in v}

stbs = [t for t in edges('wb_stb') if t > SC[1]]
adrs = [int(at(chan(F, 'wb_adr'), t + G // 2), 2) for t in stbs]
t_lw = next(t for t, a in zip(stbs, adrs) if a == 0x4000_1004)
t_sw = next(t for t, a in zip(stbs, adrs) if a == 0x4000_1008)
for name, ts, kw in (('core_load', t_lw, dict(rx_last=3)), ('core_store', t_sw, dict(data=3))):
    keeps = FR.keeps(ts, **kw)
    t0, t1 = min(a for a, b in keeps), max(b for a, b in keeps)
    c = cuts_for(t0, t1, keeps, G)
    L = lambda *a, **k: lane(F, t0, t1, G, *a, cuts=c, **k)
    W[name] = [
        L('clk', 'clk', 'clk'),
        ['core', L('wb_stb', 'wb_stb'), L('wb_adr', 'wb_adr', 'hex', oe='wb_stb', brick='3'),
         L('wb_we', 'wb_we'), L('sh', 'wb_sh'),
         L('sq (store bit)', 'wb_sq', oe=M + 'tx_vld') if name == 'core_store' else
         L('sd (load bit)', 'wb_sd', oe=M + 'rx_vld'), L('wb_ack', 'wb_ack')],
        {},
        ['SBUS master', FR.state_lane(t0, t1, c), L('req', M + 'req'),
         L('gnt', M + 'gnt'), L('tx_vld', M + 'tx_vld'), L('tx', M + 'tx'),
         L('rx_vld', M + 'rx_vld'), L('rx', M + 'rx'), FR.frame_lane(t0, t1, c)],
    ]

t_src = SC[2]
t_snap = first('irq_sof', '1', t_src)
t_line = first('irq', '1', t_src)
t_vec = next(t for t in edges('ibus_cyc', '1', t_line)
             if int(at(chan(F, 'ibus_adr'), t + G // 2), 2) == 0x30)
keeps = [(t_src - C, t_src + C),
         (t_snap, t_snap + 7 * C),
         (t_line - C, t_line + C),
         (t_vec - C, t_vec + 2 * C)]
t0, t1 = keeps[0][0], keeps[-1][1]
c = cuts_for(t0, t1, keeps, G)
L = lambda *a, **k: lane(F, t0, t1, G, *a, cuts=c, **k)
W['clic_irq'] = [
    L('clk', 'clk', 'clk'),
    L('source 5', 'src5'),
    {},
    ['chip_core', L('irq_sof', 'irq_sof'), L('irq_ser', 'irq_ser')],
    {},
    ['CLIC', L('index', K + 'cur', 'bus', brick='='), L('ie[0] (ring)', K + 'ie_n'),
     L('any', K + 'any_q'), L('irq_o', K + 'irq_o'), next_lane(t0, t1, c)],
    {},
    ['core', L('fetch address', 'ibus_adr', 'hex', oe='ibus_cyc', brick='3')],
]

t_nx = next(t for t in edges('wb_stb', '1', t_vec)
            if int(at(chan(F, 'wb_adr'), t + G // 2), 2) == 0xC000_0088)
t_pass = first(K + 'pass', '1', t_nx)
t_ack = first(K + 'ack_o', '1', t_nx)
t_stbi = first(K + 'stb_i', '1', t_nx)
t_mack = first('wb_ack', '1', t_nx)
tx0 = first(M + 'tx_vld', '1', t_nx)
keeps = [(t_nx - C, tx0 + C),
         (t_stbi - C, t_stbi + 2 * C),
         (t_pass - C, t_pass + C),
         (t_ack - C, t_ack + 2 * C),
         (t_mack - C, t_mack + C)]
t0, t1 = keeps[0][0], max(b for a, b in keeps)
c = cuts_for(t0, t1, keeps, G)
L = lambda *a, **k: lane(F, t0, t1, G, *a, cuts=c, **k)
W['clic_claim'] = [
    L('clk', 'clk', 'clk'),
    ['core', L('wb_stb', 'wb_stb'), L('wb_ack', 'wb_ack')],
    {},
    ['SBUS master', FR.state_lane(t0, t1, c),
     L('local gnt', 'u_core.l_gnt'), L('tx_vld', M + 'tx_vld'), L('rx_vld', M + 'rx_vld')],
    {},
    ['CLIC', L('irq_sof', 'irq_sof'), L('stb', K + 'stb_i'), L('armed', K + 'armed'),
     L('pass', K + 'pass'), L('ack', K + 'ack_o'), next_lane(t0, t1, c),
     L('irq_o', K + 'irq_o')],
]

t_clr = next(t for t in edges('wb_stb', '1', t_nx + C)
             if int(at(chan(F, 'wb_adr'), t + G // 2), 2) == 0x4000_1000)
t_src0 = first('src5', '0', t_clr)
t_low = first('irq', '0', t_src0)
t_nx2 = next(t for t in edges('wb_stb', '1', t_low)
             if int(at(chan(F, 'wb_adr'), t + G // 2), 2) == 0xC000_0088)
t_nx2a = first('wb_ack', '1', t_nx2)
t_ret = next(t for t in edges('ibus_cyc', '1', t_nx2a)
             if int(at(chan(F, 'ibus_adr'), t + G // 2), 2) == 0x2C)
keeps = [(t_clr - C, t_clr + C), (t_src0 - C, t_src0 + C),
         (t_low - C, t_low + C), (t_nx2 - C, t_nx2 + C),
         (t_nx2a - C, t_nx2a + C), (t_ret - C, t_ret + 2 * C)]
t0, t1 = keeps[0][0], keeps[-1][1]
c = cuts_for(t0, t1, keeps, G)
L = lambda *a, **k: lane(F, t0, t1, G, *a, cuts=c, **k)
W['clic_complete'] = [
    L('clk', 'clk', 'clk'),
    ['core', L('wb_stb', 'wb_stb'), L('wb_adr', 'wb_adr', 'hex', oe='wb_stb', brick='3'),
     L('wb_we', 'wb_we'), L('wb_ack', 'wb_ack'),
     L('fetch address', 'ibus_adr', 'hex', oe='ibus_cyc', brick='3')],
    {},
    L('source 5', 'src5'),
    {},
    ['CLIC', L('irq_sof', 'irq_sof'), L('irq_ser', 'irq_ser'), L('irq_o', K + 'irq_o'),
     next_lane(t0, t1, c)],
]

for k, sig in W.items():
    with open(k.replace('_', '-') + '.json', 'w') as fh:
        fh.write('{ "signal": [\n' + fmt(sig) + '\n],\n  "config": { "hscale": 1 } }\n')
    print(f'{k}: {width(sig)} slots')
