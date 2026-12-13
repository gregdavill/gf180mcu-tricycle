"""Sample the reset waveform source (build/rst.vcd, rst_tb.sv) into
rst-seq.json for docs/spec/sections/clocks-resets.adoc. Run through
`make waves`. The window starts two clocks before the reset pulse (scen)
and ends after core 0's first bus request."""
import json
from v2w import lane, chan

F = 'build/rst.vcd'
G = 10
C = 2 * G
t_s = next(t for t, v in chan(F, 'scen') if v != 'x' and int(v, 2) == 1)
t0 = t_s - 2 * C
t_req = next(t for t, v in chan(F, 'core0_req') if v == '1' and t > t_s)
t1 = t_req + 3 * C
L = lambda *a, **k: lane(F, t0, t1, G, *a, **k)
sig = [
    L('clk', 'clk', 'clk'),
    L('rst_n (pad)', 'rst_n'),
    {},
    ['synchroniser', L('rst_n_sync_r[0]', 'rst_n_sync_r0'), L('rst_n_por', 'rst_n_por'),
     L('rst_n_sync', 'rst_n_sync')],
    {},
    ['core 0', L('core_rst', 'core0_rst'), L('wb_stb', 'core0_stb'),
     L('wb_adr', 'core0_adr', 'hex', oe='core0_stb', brick='3'), L('sb_req', 'core0_req')],
    {},
    ['core 1', L('core_rst', 'core1_rst')],
]

def fmt(sig, ind='  '):
    out = []
    for s in sig:
        if isinstance(s, list):
            out.append(ind + '[' + json.dumps(s[0]) + ',\n' + fmt(s[1:], ind + '  ') + '\n' + ind + ']')
        else:
            out.append(ind + json.dumps(s, separators=(', ', ': ')))
    return ',\n'.join(out)

with open('rst-seq.json', 'w') as fh:
    fh.write('{ "signal": [\n' + fmt(sig) + '\n],\n  "config": { "hscale": 1 } }\n')
print('rst_seq:', max(len(s['wave']) for g in sig for s in (g[1:] if isinstance(g, list) else [g])
                      if isinstance(s, dict) and 'wave' in s), 'slots')
