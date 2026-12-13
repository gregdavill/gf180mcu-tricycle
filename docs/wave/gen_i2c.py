"""Sample the I2C waveform source (build/i2c.vcd, i2c_tb.sv) into the
WaveJSON files for docs/spec and docs/trm (i2c-*.json). Run through
`make waves`. The windows are found from events in the VCD.
"""
import json
from v2w import lane, encode, raw, chan

F = 'build/i2c.vcd'
CLK = 20000
G = CLK // 2
STEP = {0: 'START', 1: 'BIT', 2: 'STOP', 3: 'WAIT'}
BIT = {**{i: f'D{7 - i}' for i in range(8)}, 8: 'ACK'}

def after(path, val, t):
    return next(tt for tt, v in chan(F, path) if tt > t and v == val)

def write(name, lanes):
    def j(l):
        if isinstance(l, list):
            return '[' + json.dumps(l[0]) + ',\n ' + ',\n '.join(j(x) for x in l[1:]) + ']'
        return json.dumps(l)
    with open(name, 'w') as f:
        f.write('{signal: [\n' + ',\n'.join(j(l) for l in lanes) + '\n]}\n')

def bit_lane(t0, t1, cuts):
    """The bit of the byte (D7..D0, ACK) while the step is BIT."""
    st = raw(F, t0, t1, G, 'i2c_tb.dut.step')
    bc = raw(F, t0, t1, G, 'i2c_tb.dut.bc')
    bz = raw(F, t0, t1, G, 'i2c_tb.busy')
    seq = [('=', BIT[int(b, 2)]) if y == '1' and int(s, 2) == 1 else ('z', None)
           for s, b, y in zip(st, bc, bz)]
    return encode('bit', seq, cuts)

def common(t0, t1, cuts):
    L = lambda *a, **k: lane(F, t0, t1, G, *a, cuts=cuts, **k)
    return L, [
        L('clk', 'clk', 'clk'),
        L('STAT.BUSY', 'busy'),
        L('step', 'dut.step', 'map', STEP, oe='busy', brick='7'),
        L('quarter', 'dut.ph', 'bus', oe='busy'),
        bit_lane(t0, t1, cuts),
    ]

def slot(t, t0):
    return (t - t0) // G

busy = [t for t, v in chan(F, 'i2c_tb.busy') if v == '1' and t > 0]

ts = busy[0]
t0 = ts - CLK
t1 = after('i2c_tb.dut.ph', '10', after('i2c_tb.dut.step', '1', ts)) + CLK
cuts = [(6, 16), (38, 46)]
L, ls = common(t0, t1, cuts)
write('i2c-start.json', ls + [
    {},
    ['master', L('scl_oe', 'scl_oe'), L('sda_oe', 'sda_oe')],
    ['bus', L('SCL', 'i2c_tb.scl'), L('SDA', 'i2c_tb.sda')],
    {},
    L('SCL seen', 'dut.scl'),
    L('sample', 'dut.sample'),
    L('STAT.HELD', 'dut.held'),
])

ts = busy[1]
t0 = ts - CLK
t1 = after('i2c_tb.dut.bc', '1', ts) + CLK
L, ls = common(t0, t1, ())
write('i2c-stretch.json', ls + [
    L('quarter count', 'dut.qc', 'bus', oe='busy'),
    {},
    ['SCL', L('master pulls', 'scl_oe'), L('slave pulls', 's_scl'), L('SCL line', 'i2c_tb.scl'),
     L('SCL seen', 'dut.scl')],
    {},
    L('SDA', 'i2c_tb.sda'),
    L('sample', 'dut.sample'),
])

ts = busy[2]
t0 = ts - CLK
t1 = after('i2c_tb.dut.step', '1', ts) + 2 * CLK
L, ls = common(t0, t1, ())
write('i2c-rstart.json', ls + [
    {},
    ['master', L('scl_oe', 'scl_oe'), L('sda_oe', 'sda_oe')],
    ['bus', L('SCL', 'i2c_tb.scl'), L('SDA', 'i2c_tb.sda')],
    {},
    L('sample', 'dut.sample'),
    L('STAT.HELD', 'dut.held'),
])

ts = busy[3]
t0 = after('i2c_tb.dut.ph', '10', after('i2c_tb.dut.bc', '1000', ts)) - CLK
t1 = after('i2c_tb.busy', '0', ts) + G
L, ls = common(t0, t1, [(18, 26)])
write('i2c-stop.json', ls + [
    {},
    ['master', L('scl_oe', 'scl_oe'), L('sda_oe', 'sda_oe')],
    ['bus', L('SCL', 'i2c_tb.scl'), L('SDA', 'i2c_tb.sda')],
    {},
    L('sample', 'dut.sample'),
    L('STAT.NACK', 'dut.nack'),
    L('STAT.HELD', 'dut.held'),
    L('STAT.DONE', 'dut.done'),
])
