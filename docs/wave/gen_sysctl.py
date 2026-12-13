"""Sample the SYSCTL / watchdog / COREMEM waveform source (build/sysctl.vcd,
sysctl_tb.sv) into the WaveJSON files used by those sections. Run through
`make waves`.

Grid: g = 10 ns, half the 20 ns clock; slot k starts at k * g, slot 1 at
the first rising edge. The windows follow the fixed sequence in
sysctl_tb.sv; if it changes, adjust t0/t1/cuts here.
"""
import json
from v2w import lane

f, g = 'build/sysctl.vcd', 10000

def save(name, lanes):
    with open(name + '.json', 'w') as fh:
        fh.write('{"signal": [\n' + ',\n'.join(json.dumps(l) for l in lanes) + '\n]}\n')

def win(t0, t1, cut=()):
    return lambda *a, **k: lane(f, t0, t1, g, *a, cuts=cut, **k)

L = win(2130000, 2450000)
save('sysctl-run', [
    L('clk', 'clk', 'clk'),
    L('rx_vld', 'rx_vld'),
    L('stb', 'stb'),
    L('ack', 'ack'),
    L('data bits (run_wr)', 'run_wr', 'hex', brick='4'),
    L('RUN (core_run)', 'core_run', 'hex'),
    L('core 1 master idle', 'idle1'),
    L('HELD[0]', 'held0'),
    L('HELD[1]', 'held1'),
    L('tx_vld', 'tx_vld'),
])

B = dict(oe='cm_busy')

def cm_lanes(L, wr):
    lanes = [
        L('clk', 'clk', 'clk'),
        L('stb', 'cm_stb'),
        L('busy', 'cm_busy'),
        L('byte', 'cm_byte', 'bus', brick='7', **B),
    ]
    if not wr:
        lanes.append(L('pend', 'cm_pend', **B))
    lanes += [
        L('cm_sel[1]', 'cm_sel1'),
        L('cm_we', 'cm_we', **B),
        L('cm_adr', 'cm_adr', 'hex', brick='3', **(B if wr else dict(oe='cm_sel1'))),
    ]
    lanes.append(L('cm_wdat', 'cm_wdat', 'hex', brick='4', oe='cm_wr') if wr else
                 L('cm_rdat[1]', 'cm_rdat1', 'hex', brick='5'))
    lanes += [L('ack', 'cm_ack'), L('tx_vld', 'cm_tx_vld')]
    return lanes

save('coremem-write', cm_lanes(win(3390000, 3610000), True))
save('coremem-read', cm_lanes(win(3950000, 4170000), False))

L = win(8850000, 9170000)
save('wdt-kick', [
    L('clk', 'clk', 'clk'),
    L('rx_vld', 'rx_vld'),
    L('stb', 'stb'),
    L('ack', 'ack'),
    L('tick', 'tick'),
    L('WDT_STAT', 'wd_cnt', 'bus'),
    L('irq_wdt', 'irq_wdt'),
])

L = win(11370000, 11970000, cut=[(6, 14), (28, 48)])
save('wdt-expire', [
    L('clk', 'clk', 'clk'),
    L('WDT_CTRL.EN', 'wd_en'),
    L('tick', 'tick'),
    L('WDT_STAT', 'wd_cnt', 'bus'),
    L('irq_wdt', 'irq_wdt'),
    L('expire', 'expire'),
    L('pulse', 'pulse', 'bus', brick='7'),
    L('wdt_rst', 'wdt_rst'),
    L('rst_n_sync', 'rst_n_sync'),
    L('RSTCAUSE.WDT', 'cause_wdt'),
])
