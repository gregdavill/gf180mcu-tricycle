"""Sample the SBUS waveform source (build/sbus.vcd, sbus_tb.sv) into the
WaveJSON files of docs/spec/sections/sbus.adoc. Run through `make waves`.

Each diagram starts at a scenario mark (`scen`) and keeps the spans of the
access that sbus_frame.Frame.keeps finds from the master's states; the
rest is cut. The windows thus follow the RTL if the frame timing changes.
"""
import json
from v2w import lane, chan
from sbus_frame import Frame, ST, cuts_for, width

F = 'build/sbus.vcd'
G = 10
C = 2 * G
OWN = {0: '-', 1: 'M0', 2: 'M1'}
M0 = Frame(F, G, 'ms[0].u.')
M1 = Frame(F, G, 'ms[1].u.')

T = {int(v, 2): t for t, v in chan(F, 'scen') if 'x' not in v and int(v, 2)}

def master(t0, t1, fr, m, cuts, err=False):
    L = lambda *a, **k: lane(F, t0, t1, G, *a, cuts=cuts, **k)
    out = [L('wb_stb', f'ms[{m}].stb'), L('wb_ack', f'ms[{m}].ack')]
    if err:
        out.append(L('wb_err', f'ms[{m}].err'))
    out += [fr.state_lane(t0, t1, cuts),
            L('req', f'ms[{m}].u.req'), L('gnt', f'ms[{m}].u.gnt')]
    if err:
        out.append(L('err (crossbar)', f'ms[{m}].u.err'))
    out += [L('tx_vld', f'ms[{m}].u.tx_vld'), L('tx', f'ms[{m}].u.tx'),
            L('rx_vld', f'ms[{m}].u.rx_vld'), L('rx', f'ms[{m}].u.rx'),
            fr.frame_lane(t0, t1, cuts, error_read=err)]
    return out

def port(t0, t1, s, cuts, extra=()):
    L = lambda *a, **k: lane(F, t0, t1, G, *a, cuts=cuts, **k)
    out = [L('stb', f't[{s}].on.stb'), L('ack', f't[{s}].on.ack')]
    for name, path, kind in extra:
        out.append(L(name, f't[{s}].on.{path}', kind))
    return out

def stb(n, m=0):
    """The core strobe of master m in scenario n"""
    return next(t for t, v in chan(F, f'ms[{m}].stb') if v == '1' and t >= T[n])

def span(keeps):
    return min(a for a, b in keeps), max(b for a, b in keeps)

W = {}

k = M0.keeps(stb(1), rx_last=3)
t0, t1 = span(k)
c = cuts_for(t0, t1, k, G)
W['sbus_read'] = [
    lane(F, t0, t1, G, 'clk', 'clk', 'clk', cuts=c),
    ['master', *master(t0, t1, M0, 0, c)],
    {},
    ['port', *port(t0, t1, 0, c)],
]

k = M0.keeps(stb(2))
t0, t1 = span(k)
c = cuts_for(t0, t1, k, G)
W['sbus_write'] = [
    lane(F, t0, t1, G, 'clk', 'clk', 'clk', cuts=c),
    ['master', *master(t0, t1, M0, 0, c)],
    {},
    ['port', *port(t0, t1, 0, c, [('wbeat', 'wbeat', 'bit')])],
]

k = M0.keeps(stb(3), sel=True, adr=0, data=2)
t0, t1 = span(k)
c = cuts_for(t0, t1, k, G)
L = lambda *a, **k: lane(F, t0, t1, G, *a, cuts=c, **k)
W['sbus_write_byte'] = [
    L('clk', 'clk', 'clk'),
    ['master', L('wb_stb', 'ms[0].stb'), L('wb_ack', 'ms[0].ack'),
     M0.state_lane(t0, t1, c),
     L('tx_vld', 'ms[0].u.tx_vld'), L('tx', 'ms[0].u.tx'), M0.frame_lane(t0, t1, c),
     L('rx_vld', 'ms[0].u.rx_vld')],
    {},
    ['port', L('stb', 't[0].on.stb'), L('ack', 't[0].on.ack'),
     L('word 3', 'reg3', 'hex', brick='4')],
]

k = M0.keeps(stb(4), adr=0, rx_last=3, wait=4)
t0, t1 = span(k)
c = cuts_for(t0, t1, k, G)
W['sbus_wait'] = [
    lane(F, t0, t1, G, 'clk', 'clk', 'clk', cuts=c),
    ['master', *master(t0, t1, M0, 0, c)],
    {},
    ['port', *port(t0, t1, 1, c, [('wait count', 'wcnt', 'bus')])],
]

k = M0.keeps(stb(5), post=2)
t0, t1 = span(k)
c = cuts_for(t0, t1, k, G)
L = lambda *a, **k: lane(F, t0, t1, G, *a, cuts=c, **k)
W['sbus_err_xbar'] = [
    L('clk', 'clk', 'clk'),
    ['master', L('wb_stb', 'ms[0].stb'), L('wb_err', 'ms[0].err'),
     M0.state_lane(t0, t1, c), L('req', 'ms[0].u.req'),
     L('idx', 'ms[0].u.idx', 'bus', oe='ms[0].u.req', brick='3'),
     L('err (crossbar)', 'ms[0].u.err'), L('tx_vld', 'ms[0].u.tx_vld')],
]

k = M0.keeps(stb(6), adr=0, rx_last=0, wait=2)
t0, t1 = span(k)
c = cuts_for(t0, t1, k, G)
L = lambda *a, **k: lane(F, t0, t1, G, *a, cuts=c, **k)
W['sbus_err_target'] = [
    L('clk', 'clk', 'clk'),
    ['master', L('wb_stb', 'ms[0].stb'), L('wb_err', 'ms[0].err'),
     M0.state_lane(t0, t1, c), L('tx_vld', 'ms[0].u.tx_vld'),
     L('rx_vld', 'ms[0].u.rx_vld'), L('rx', 'ms[0].u.rx'), M0.frame_lane(t0, t1, c, error_read=True)],
    {},
    ['port (window 1)', *port(t0, t1, 1, c, [('err', 'err', 'bit')])],
]

t_s = stb(7)
g1 = M1.first('gnt', '1', t_s)
a1 = M1.first('wb_ack', '1', t_s)
g0 = M0.first('gnt', '1', t_s)
a0 = M0.first('wb_ack', '1', t_s)
k = [(t_s - C, g1 + 2 * C), (a1 - 2 * C, g0 + 3 * C), (a0 - 2 * C, a0 + 2 * C)]
t0, t1 = span(k)
c = cuts_for(t0, t1, k, G)
L = lambda *a, **k: lane(F, t0, t1, G, *a, cuts=c, **k)

def short(m):
    return [L('wb_stb', f'ms[{m}].stb'), L('req', f'ms[{m}].u.req'), L('gnt', f'ms[{m}].u.gnt'),
            L('tx_vld', f'ms[{m}].u.tx_vld'), L('rx_vld', f'ms[{m}].u.rx_vld'),
            L('wb_ack', f'ms[{m}].ack')]

W['sbus_contend'] = [
    L('clk', 'clk', 'clk'),
    ['master 0', *short(0)],
    {},
    ['master 1', *short(1)],
    {},
    ['crossbar', L('window 0 busy', 'busy0'), L('window 0 owner', 'own0', 'map', OWN, brick='7')],
]

def fmt(sig, ind='  '):
    out = []
    for s in sig:
        if isinstance(s, list):
            out.append(ind + '[' + json.dumps(s[0]) + ',\n' + fmt(s[1:], ind + '  ') + '\n' + ind + ']')
        else:
            out.append(ind + json.dumps(s, separators=(', ', ': ')))
    return ',\n'.join(out)

for k, sig in W.items():
    with open(k.replace('_', '-') + '.json', 'w') as fh:
        fh.write('{ "signal": [\n' + fmt(sig) + '\n],\n  "config": { "hscale": 1 } }\n')
    print(f'{k}: {width(sig)} slots')
