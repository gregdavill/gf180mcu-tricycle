"""Sample the SPI waveform source (build/spi.vcd, spi_tb.sv) into the
WaveJSON files for docs/spec and docs/trm (spi-*.json). Run through
`make waves`. The windows are found from events in the VCD.
"""
import json
from v2w import lane, chan

F = 'build/spi.vcd'
CLK = 20000
G = CLK // 2
HEX2 = {i: f'{i:02X}' for i in range(256)}

def rises(path):
    return [t for t, v in chan(F, path) if v == '1' and t > 0]

def first(path, val, after):
    return next(t for t, v in chan(F, path) if t > after and v == val)

def write(name, lanes):
    def j(l):
        if isinstance(l, list):
            return '[' + json.dumps(l[0]) + ',\n ' + ',\n '.join(j(x) for x in l[1:]) + ']'
        return json.dumps(l)
    with open(name, 'w') as f:
        f.write('{signal: [\n' + ',\n'.join(j(l) for l in lanes) + '\n]}\n')

starts = rises('spi_tb.busy')

ts = starts[1]
t0 = ts - CLK
t1 = first('spi_tb.busy', '0', ts) + CLK
cut = [((first('spi_tb.dut.n', '11', ts) - t0) // G + 4,
        (first('spi_tb.dut.n', '1110', ts) - t0) // G)]
L = lambda *a, **k: lane(F, t0, t1, G, *a, cuts=cut, **k)
write('spi-xfer.json', [
    L('clk', 'clk', 'clk'),
    L('STAT.BUSY', 'busy'),
    L('edge n', 'dut.n', 'bus'),
    L('launch', 'dut.launch'),
    {},
    ['block',
     L('cs_n', 'cs_n'),
     L('sck', 'sck'),
     L('mosi', 'mosi'),
     L('miso', 'miso_q')],
    {},
    ['pins',
     L('SCK', 'sck_pin'),
     L('MISO', 'miso_pin')],
    {},
    L('capture', 'capture'),
    L('DATA (read)', 'dut.rxd', 'map', HEX2, brick='5'),
    L('STAT.DONE', 'dut.done'),
])

n = 23 * 2
c0 = starts[2] - CLK
cut = [((first('spi_tb.dut.n', '100', starts[2]) - c0) // G,
        (first('spi_tb.dut.n', '1100', starts[2]) - c0) // G)]
lanes = [lane(F, c0, c0 + n * G, G, 'clk', 'clk', 'clk', cuts=cut)]
for m in range(4):
    t0 = starts[2 + m] - CLK
    L = lambda *a, **k: lane(F, t0, t0 + n * G, G, *a, cuts=cut, **k)
    lanes += [{}, [f'mode {m}',
                   L('cs_n', 'cs_n'),
                   L('sck', 'sck'),
                   L('mosi', 'mosi'),
                   L('MISO pin', 'miso_pin')]]
write('spi-modes.json', lanes)
