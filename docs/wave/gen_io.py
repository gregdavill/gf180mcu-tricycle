"""Sample build/io.vcd (io_tb.sv) into io-ddr.json. Run through `make waves`.
clk 20 ns, rising at 10 + 20k ns; the window starts on a falling edge."""
import json
from v2w import lane

f, t0, t1, g = 'build/io.vcd', 40000, 290000, 10000
L = lambda *a, **k: lane(f, t0, t1, g, *a, **k)
sig = [
    L('clk', 'clk', 'clk'), L('rst_n', 'rst_n'),
    {},
    ['core side', L('oe', 'oe'), L('o_rise', 'o_rise'), L('o_fall', 'o_fall')],
    ['pad side', L('pad_oe', 'pad_oe'), L('pad_a', 'pad_a'), L('pad_y', 'pad_y')],
    ['core side', L('i_rise', 'i_rise'), L('i_fall', 'i_fall')],
]
with open('io-ddr.json', 'w') as fh:
    fh.write('{ "signal": [\n' + ',\n'.join('  ' + json.dumps(s) for s in sig) + '\n] }\n')
