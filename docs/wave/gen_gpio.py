"""Sample the GPIO waveform source (build/gpio.vcd, gpio_tb.sv) into the
WaveJSON files used by the GPIO sections. Run through `make waves`.

Grid: g = 10 ns, half the 20 ns clock; slot k starts at k * g, slot 1 at
the first rising edge. The windows follow the fixed sequence in
gpio_tb.sv; if it changes, adjust t0/t1/cuts here.
"""
import json
from v2w import lane, encode, raw

f, g = 'build/gpio.vcd', 10000

def beats(t0, t1, vld, names, cuts=(), name='frame', origin=None):
    """Label each beat (2 slots) while vld is 1 with the next (brick, name);
    counting starts at origin (the start of the frame) if given."""
    org = t0 if origin is None else origin
    v = raw(f, org, t1, g, vld)
    seq, i = [], 0
    for s in range(len(v)):
        if v[s] == '1' and i < 2 * len(names):
            seq.append(names[i // 2])
            i += 1
        else:
            seq.append(('z', None))
    return encode(name, seq[(t0 - org) // g:], cuts)

def save(name, lanes, extra=None):
    d = {'signal': lanes}
    if extra:
        d.update(extra)
    with open(name + '.json', 'w') as fh:
        fh.write('{"signal": [\n' + ',\n'.join(json.dumps(l) for l in lanes) + '\n]}\n')

HDR = [('3', 'we')] + [('3', 's%d' % i) for i in range(4)] + [('3', 'a%d' % i) for i in range(2, 12)]
D = [('4', 'd%d' % i) for i in range(32)]
R = [('5', 'q%d' % i) for i in range(32)]

t0, t1 = 370000, 1190000
cut = [(12, 64)]
L = lambda *a, **k: lane(f, t0, t1, g, *a, cuts=cut, **k)
save('gpio-write', [
    L('clk', 'clk', 'clk'),
    L('rx_vld', 'rx_vld'),
    beats(t0, t1, 'rx_vld', HDR + D, cuts=cut, name='rx', origin=130000),
    L('shift', 'shift'),
    L('scan[31]', 'so31'),
    L('scan[0]', 'so0'),
    L('stb', 'stb'),
    L('update', 'upd'),
    L('ack', 'ack'),
    L('io_out_o[0]', 'out0'),
    L('tx_vld', 'tx_vld'),
])

t0, t1 = 2270000, 2830000
cut = [(12, 34)]
L = lambda *a, **k: lane(f, t0, t1, g, *a, cuts=cut, **k)
save('gpio-read', [
    L('clk', 'clk', 'clk'),
    L('pad[0]', 'pad0'),
    L('io_in_i[0] (IN)', 'in0'),
    L('rx_vld', 'rx_vld'),
    beats(t0, t1, 'rx_vld', HDR, cuts=cut, name='rx'),
    L('stb', 'stb'),
    L('capture', 'cap'),
    L('ack', 'ack'),
    L('scan[0]', 'so0'),
    L('tx_vld', 'tx_vld'),
    beats(t0, t1, 'tx_vld', R, cuts=cut, name='tx'),
])
