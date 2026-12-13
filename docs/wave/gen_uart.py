"""Sample the UART waveform source (build/uart.vcd, uart_tb.sv) into the
WaveJSON files for docs/spec and docs/trm (uart-*.json). Run through
`make waves`. The windows are found from events in the VCD.
"""
from v2w import lane, encode, raw, chan

F = 'build/uart.vcd'
CLK = 20000
G = CLK // 2
HEX2 = {i: f'{i:02X}' for i in range(256)}
FRAME = {9: 'START', 0: 'STOP', **{8 - i: f'D{i}' for i in range(8)}}
SAMP = {9: 'st', 0: 'sp', **{8 - i: f'D{i}' for i in range(8)}}

def slot(t, t0):
    return (t - t0) // G

def edge(path, val, after=0):
    """Time of the first change of path to val after a time."""
    return next(t for t, v in chan(F, path) if t > after and v == val)

def write(name, lanes):
    with open(name, 'w') as f:
        f.write('{signal: [\n' + ',\n'.join(_j(l) for l in lanes) + '\n]}\n')

def _j(l):
    import json
    if isinstance(l, list):
        return '[' + json.dumps(l[0]) + ',\n ' + ',\n '.join(_j(x) for x in l[1:]) + ']'
    return json.dumps(l)

def pulses(t0, t1, strobe, label_path, labels, cuts=(), name=''):
    """A lane that is low, with a labelled brick in each cycle where
    strobe is 1 (label from label_path in that cycle)."""
    s = raw(F, t0, t1, G, strobe)
    v = raw(F, t0, t1, G, label_path)
    seq = [('=', labels.get(int(b, 2), '?')) if a == '1' else ('0', None)
           for a, b in zip(s, v)]
    return encode(name, seq, cuts)

tw = edge('uart_tb.dut.txe', '0', 1000000)
t0 = tw - CLK
t1 = edge('uart_tb.dut.tx_run', '0', tw) + CLK
cut = [(slot(edge('uart_tb.dut.tx_bits', '111', tw), t0), slot(edge('uart_tb.dut.tx_bits', '10', tw), t0))]
L = lambda *a, **k: lane(F, t0, t1, G, *a, cuts=cut, **k)
write('uart-tx.json', [
    L('clk', 'clk', 'clk'),
    L('STAT.TXE', 'dut.txe'),
    L('STAT.TXBUSY', 'txbusy'),
    {},
    L('tx_cnt', 'dut.tx_cnt', 'bus'),
    L('tx_acc', 'dut.tx_acc', 'bus'),
    L('tx_tick', 'dut.tx_tick'),
    L('tx_sr', 'dut.tx_sr', 'map', HEX2),
    L('bit', 'dut.tx_bits', 'map', FRAME, oe='dut.tx_run', brick='7'),
    {},
    L('txd', 'txd'),
])

tf = edge('uart_tb.rxd', '0', t1)
t0 = (tf - CLK // 2) - CLK
t1 = edge('uart_tb.dut.rxv', '1', tf) + CLK
cut = [(slot(edge('uart_tb.dut.rx_bits', '111', tf), t0) + 2,
        slot(edge('uart_tb.dut.rx_bits', '10', tf), t0))]
L = lambda *a, **k: lane(F, t0, t1, G, *a, cuts=cut, **k)
write('uart-rx.json', [
    L('clk', 'clk', 'clk'),
    L('rxd', 'rxd'),
    L('rx_in (sync)', 'dut.rx_in'),
    {},
    L('rx_run', 'dut.rx_run'),
    L('rx_cnt', 'dut.rx_cnt', 'bus'),
    pulses(t0, t1, 'dut.rx_tick', 'dut.rx_bits', SAMP, cut, 'rx_tick'),
    L('rx_sr', 'dut.rx_sr', 'map', HEX2),
    {},
    L('STAT.RXV', 'dut.rxv'),
    L('DATA (read)', 'dut.rx_data', 'map', HEX2, brick='5'),
    L('irq_rx', 'irq_rx'),
])
