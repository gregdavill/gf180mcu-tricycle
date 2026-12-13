"""Sample the TIMER0 waveform source (build/timer.vcd, timer_tb.sv) into
the WaveJSON files used by the timer sections. Run through `make waves`.

Grid: g = 10 ns, half the 20 ns clock (slot k starts at k * g, slot 1 at
the first rising edge), except timer-pwm: one slot per half pass (8
clocks). The windows follow the fixed sequence in timer_tb.sv; if it
changes, adjust t0/t1/cuts here.
"""
import json
from v2w import lane

f, g = 'build/timer.vcd', 10000

def save(name, lanes):
    with open(name + '.json', 'w') as fh:
        fh.write('{"signal": [\n' + ',\n'.join(json.dumps(l) for l in lanes) + '\n]}\n')

t0, gp = 12850000, 160000
L = lambda *a, **k: lane(f, t0, t0 + 34 * gp, gp, *a, **k)
save('timer-pwm', [
    L('pass (16 clk)', 'pass', 'clk'),
    L('CTRL.RUN[0]', 'run0'),
    L('CNT0', 'cnt0', 'bus', brick='7'),
    L('timer_out[0]', 'out0'),
    L('timer_out[4]', 'out4'),
    L('STATUS.WRAP[0]', 'wrap0'),
])

t0, t1 = 11730000, 12270000
cut = [(22, 44)]
L = lambda *a, **k: lane(f, t0, t1, g, *a, cuts=cut, **k)
save('timer-ring', [
    L('clk', 'clk', 'clk'),
    L('ring bit', 'bitc', 'hex', brick='7'),
    L('rx_vld', 'rx_vld'),
    L('stb', 'stb'),
    L('ring access', 'acc'),
    L('ack', 'ack'),
    L('tx_vld', 'tx_vld'),
    L('CNT1', 'cnt1', 'hex'),
])

t0, t1 = 17190000, 17710000
cut = [(24, 44)]
L = lambda *a, **k: lane(f, t0, t1, g, *a, cuts=cut, **k)
save('timer-capture', [
    L('clk', 'clk', 'clk'),
    L('ring bit', 'bitc', 'hex', brick='7'),
    L('timer_in[0]', 'in0'),
    L('in_s', 'in_s2'),
    L('in_p', 'in_p2'),
    L('cap_pend', 'pend2'),
    L('capture pass', 'capt2'),
    L('STATUS.CAP[2]', 'cap2'),
    L('CMP2', 'cmp2', 'hex'),
])

t0, t1 = 19550000, 19750000
L = lambda *a, **k: lane(f, t0, t1, g, *a, **k)
save('timer-time', [
    L('clk', 'clk', 'clk'),
    L('TIME', 'time_q', 'hex'),
    L('TIMECMP', 'tcmp', 'hex'),
    L('STATUS.TCMP', 'tcmp_f'),
])
