"""Sample the debug waveform sources (build/debug_jtag.vcd,
build/debug_chip.vcd, see debug.mk) into the WaveJSON files of the debug
sections. Run through `make waves`.

The windows are tied to the fixed sequences in debug_jtag_tb.sv and
debug_chip_tb.sv; if they change, adjust the times here.
"""
import json
from v2w import lane, encode, raw

PS = 1000

ST = ("TLR RTI SelDR CapDR ShDR Ex1DR PaDR Ex2DR UpDR "
      "SelIR CapIR ShIR Ex1IR PaIR Ex2IR UpIR").split()
STM = dict(enumerate(ST))
IRM = {0x01: "IDCODE", 0x08: "MBIST_WIR", 0x09: "MBIST_WDR", 0x0A: "MBIST_CLK",
       0x10: "DTMCS", 0x11: "DMI", 0x1F: "BYPASS"}
BRM = {0: "offline", 1: "activate", 2: "online"}
HARTM = {0: "run", 1: "halted", 2: "inject", 3: "inject", 4: "exec"}

W = {}

def bits(fn, t0, t1, g, path, names, name, cuts=(), sh=('ShDR', 'ShIR')):
    """Label the TDI/TDO bit of each Shift cycle. t0 is at a falling edge of
    TCK, two slots per TCK cycle: a bit is on TDI and TDO from the falling
    edge of the cycle whose rising edge shifts it to the next falling edge."""
    st = raw(fn, t0, t1, g, path)
    seq = [('z', None)] * len(st)
    i = 0
    for s in range(0, len(st), 2):
        if ST[int(st[s], 2)] in sh and i < len(names):
            for d in (0, 1):
                if s + d < len(seq):
                    seq[s + d] = ('=', names[i]) if names[i] else ('z', None)
            i += 1
    return encode(name, seq, cuts)

def spans(t0, t1, g, marks, name, cuts=()):
    """A label lane from (start, end, label) times."""
    n = (t1 - t0) // g
    seq = [('z', None)] * n
    for a, b, lab in marks:
        for k in range((a - t0) // g, (b - t0) // g):
            if 0 <= k < n:
                seq[k] = ('=', lab)
    return encode(name, seq, cuts)

f, g = 'build/debug_jtag.vcd', 50 * PS
T = lambda n: (200 + 100 * n) * PS

t0, t1 = T(5), T(17)
L = lambda *a, **k: lane(f, t0, t1, g, *a, **k)
W['debug-ir-scan'] = [
    L('TCK', 'tck', 'clk'),
    L('TMS', 'tms'),
    L('TDI', 'tdi'),
    bits(f, t0, t1, g, 'u_tap.st', ['IR[0]', 'IR[1]', 'IR[2]', 'IR[3]', 'IR[4]'], 'TDI bit'),
    L('TDO', 'tdo', oe='tdo_oe'),
    L('TAP state', 'u_tap.st', 'map', STM),
    L('IR', 'u_tap.ir', 'map', IRM),
]

DTB = (['version'] * 4 + ['abits'] * 6 + ['dmistat'] * 2 + ['idle'] * 3 + ['0'] * 17)
t0, t1 = T(19), T(54)
cut = [(22, 62)]
L = lambda *a, **k: lane(f, t0, t1, g, *a, cuts=cut, **k)
W['debug-dtmcs-scan'] = [
    L('TCK', 'tck', 'clk'),
    L('TMS', 'tms'),
    L('TDO', 'tdo', oe='tdo_oe'),
    bits(f, t0, t1, g, 'u_tap.st', DTB, 'DTMCS field', cuts=cut),
    L('TAP state', 'u_tap.st', 'map', STM),
    L('IR', 'u_tap.ir', 'map', IRM),
]

g3 = 10 * PS
t0, t1 = T(158), T(163) + 70 * PS
cut = [(28, 52)]
L = lambda *a, **k: lane(f, t0, t1, g3, *a, cuts=cut, **k)
W['debug-dmi-cdc'] = [
    ['TCK domain',
     L('TCK', 'tck', 'clk'),
     L('TAP state', 'u_tap.st', 'map', STM),
     L('req_tgl', 'u_dtm.req_tgl'),
     L('req_addr', 'u_dtm.req_addr', 'hex', brick='3'),
     L('ack (sync)', 'u_dtm.ack_s2'),
     L('pending', 'u_dtm.pending')],
    {},
    ['clk domain',
     L('clk', 'clk', 'clk'),
     L('req (sync)', 'u_dm.req_s2'),
     L('dmi_req', 'u_dm.dmi_req'),
     L('ack_tgl', 'u_dm.ack_tgl'),
     L('rsp_data', 'u_dm.rsp_data', 'hex', brick='5')],
]

f = 'build/debug_chip.vcd'

t0, t1 = 20850 * PS, 22600 * PS
A0 = 21300 * PS
seqm = [(20100 * PS, 20600 * PS, 'reset esc.'),
        (20900 * PS, 21300 * PS, 'select esc.'),
        (A0, A0 + 400 * PS, 'OAC'), (A0 + 400 * PS, A0 + 800 * PS, 'EC'),
        (A0 + 800 * PS, A0 + 1200 * PS, 'CP'), (A0 + 1200 * PS, t1, 'OScan1')]
L = lambda *a, **k: lane(f, t0, t1, g, *a, **k)
W['debug-cjtag-act'] = [
    L('TCKC', 'tckc', 'clk'),
    L('TMSC', 'tmsc'),
    spans(t0, t1, g, seqm, 'host sends'),
    L('bridge state', 'u_cjtag.st', 'map', BRM),
    L('trst_n', 'u_cjtag.trst_n'),
]

t0, t1 = 25500 * PS, 27250 * PS
sl = raw(f, t0, t1, g, 'u_cjtag.slot')
SLM = {0: 'nTDI', 1: 'TMS', 2: 'TDO'}
seq = []
for s in range(0, len(sl), 2):
    lab = SLM[int(sl[s], 2)]
    seq += [('=', lab), ('=', lab)]
wave, data = '', []
for k in range(0, len(seq), 2):
    wave += '=.'
    data.append(seq[k][1])
L = lambda *a, **k: lane(f, t0, t1, g, *a, **k)
W['debug-oscan1'] = [
    L('TCKC', 'tckc', 'clk'),
    L('TMSC', 'tmsc'),
    {'name': 'TMSC carries', 'wave': wave[:len(sl)], 'data': data[:(len(sl) + 1) // 2]},
    L('TMSC driver', 'u_cjtag.tmsc_oe', 'map', {0: 'host', 1: 'chip'}),
    {},
    L('TCK', 'jtag_tck'),
    L('TMS', 'jtag_tms'),
    L('TDI', 'jtag_tdi'),
    L('TDO', 'jtag_tdo'),
    L('TAP state', 'u_jtag_tap.st', 'map', STM),
]

t0, t1 = 56630 * PS, 57570 * PS
cut = [(23, 86)]
H = 'gen_proc_wrapper[0].u_proc_wrapper.u_proc.servile.dbg.'
L = lambda *a, **k: lane(f, t0, t1, g3, *a, cuts=cut, **k)
W['debug-halt'] = [
    ['TCK domain',
     L('TCK', 'jtag_tck'),
     L('TAP state', 'u_jtag_tap.st', 'map', STM),
     L('req_tgl', 'u_dbg_dtm.req_tgl')],
    {},
    ['clk domain',
     L('clk', 'debug_chip_tb.clk', 'clk'),
     L('dmi_req', 'u_dbg_dm.dmi_req'),
     L('haltreq', H + 'i_haltreq'),
     L('fetch req', H + 'i_cpu_ibus_cyc'),
     L('fetch ack', H + 'i_ibus_ack'),
     L('hart state', H + 'state', 'map', HARTM),
     L('allhalted', H + 'o_halted')],
]

COLOUR = {'TAP state': '7', 'bridge state': '7', 'hart state': '7',
          'TMSC driver': '='}

def colour(sig):
    for s in sig:
        if isinstance(s, list):
            colour(s[1:])
        elif s.get('name') in COLOUR:
            s['wave'] = s['wave'].replace('=', COLOUR[s['name']])

def fmt(sig, ind='  '):
    out = []
    for s in sig:
        if isinstance(s, list):
            out.append(ind + '[' + json.dumps(s[0]) + ',\n' + fmt(s[1:], ind + '  ') + '\n' + ind + ']')
        else:
            out.append(ind + json.dumps(s, separators=(', ', ': ')))
    return ',\n'.join(out)

for k, sig in W.items():
    colour(sig)
    with open(k + '.json', 'w') as fh:
        fh.write('{ "signal": [\n' + fmt(sig) + '\n] }\n')
