"""Sample the MBIST waveform-source simulations (build/mbist-*.vcd, from
mbist_tb.sv) into docs/wave/mbist-*.json. Run through `make waves`.

Timing in mbist_tb.sv: clk 20 ns (rises at 5 + 20k ns), TCK 60 ns. JTAG
tick k starts (falling TCK, TMS / TDI change) at 65 + 60k ns and TCK rises
at 95 + 60k ns. The windows below are tied to the fixed JTAG sequence in
mbist_tb.sv; if that changes, adjust the tick numbers here.
"""
import json
from v2w import lane, encode, raw

NS = 1000
GJ = 30 * NS
GC = 10 * NS

ST = "TLR RTI SelDR CapDR ShDR Ex1DR PaDR Ex2DR UpDR SelIR CapIR ShIR Ex1IR PaIR Ex2IR UpIR".split()
STM = dict(enumerate(ST))
ENG = dict(enumerate("IDLE INIT ACC CMP HALT DONE WAIT".split()))
RENG = dict(enumerate("IDLE RUN FLUSH DONE".split()))
IRM = {1: "IDCODE", 8: "MBIST_WIR", 9: "MBIST_WDR", 10: "MBIST_CLK"}
WIRM = {0: "WS_BYPASS", 1: "MB_CTRL", 2: "MB_STATUS", 3: "MB_INFO", 4: "MB_EXP"}

G13 = 'g_gram[13].u.u_mbist'

def tick(k):
    """Start of JTAG tick k (falling TCK), in VCD units."""
    return (65 + 60 * k) * NS

def tcut(k0, a, b):
    """Slot range of ticks [a, b) in a JTAG window that starts at tick k0."""
    return (2 * (a - k0), 2 * (b - k0))

def fields(fn, k0, k1, names, cuts=(), name='bit', brick='='):
    """Label each Shift-IR / Shift-DR tick (both halves) with the next name:
    TDI is driven for the whole tick and sampled at its rising edge; TDO
    changes at the falling edge that starts the tick."""
    st = raw(fn, tick(k0), tick(k1), GJ, 'u_tap.st')
    seq = [('z', None)] * len(st)
    i = 0
    for s in range(0, len(st), 2):
        if ST[int(st[s], 2)] in ('ShDR', 'ShIR') and i < len(names):
            for d in (0, 1):
                seq[s + d] = (brick, names[i]) if names[i] else ('z', None)
            i += 1
    return encode(name, seq, cuts)

W = {}

f = 'build/mbist-main.vcd'
k0, k1 = 4, 19
L = lambda *a, **k: lane(f, tick(k0), tick(k1), GJ, *a, **k)
W['jtag-ir'] = [
    L('TCK', 'tck', 'clk'),
    L('TMS', 'tms'), L('TDI', 'tdi'),
    fields(f, k0, k1, [f'IR{i}' for i in range(5)], (), 'TDI bit', '4'),
    L('TDO', 'tdo', oe='tdo_oe'),
    L('TAP state', 'u_tap.st', 'map', STM, brick='7'),
    L('IR', 'u_tap.ir', 'map', IRM),
    {},
    ['WSP', L('WRSTN', 'wrstn'), L('SelectWIR', 'swir')],
]

k0, k1 = 16, 65
cut = [tcut(k0, 23, 60)]
L = lambda *a, **k: lane(f, tick(k0), tick(k1), GJ, *a, cuts=cut, **k)
wirb = [f'#{13 - i // 3}.{i % 3}' for i in range(42)]
W['jtag-entry'] = [
    L('TCK', 'tck', 'clk'),
    L('TMS', 'tms'), L('TDI', 'tdi'),
    fields(f, k0, k1, wirb, cut, 'TDI bit', '4'),
    L('TDO', 'tdo', oe='tdo_oe'),
    L('TAP state', 'u_tap.st', 'map', STM, brick='7'),
    {},
    ['WSP', L('SelectWIR', 'swir'), L('CaptureWR', 'cap'),
     L('ShiftWR', 'sh'), L('UpdateWR', 'upd')],
    {},
    L('WIR #13', G13 + '.u_wsp.wir', 'map', WIRM),
    L('WIR #0', 'u_c0.u_wsp.wir', 'map', WIRM),
]

CTRLB = "EN START RESUME SOF CHK0 CHK1 ALG0 ALG1 BGS0 BGS1 BGS2 BGCOL BGROW".split()
k0, k1 = 76, 276
cut = [tcut(k0, 85, 271)]
L = lambda *a, **k: lane(f, tick(k0), tick(k1), GJ, *a, cuts=cut, **k)
ctrlb = CTRLB + [''] * 178 + ['ALG1', 'BGS0', 'BGS1', 'BGS2', 'BGCOL', 'BGROW'][-3:]
W['jtag-ctrl'] = [
    L('TCK', 'tck', 'clk'),
    L('TMS', 'tms'), L('TDI', 'tdi'),
    fields(f, k0, k1, ctrlb, cut, 'TDI bit', '4'),
    L('TDO', 'tdo', oe='tdo_oe'),
    L('TAP state', 'u_tap.st', 'map', STM, brick='7'),
    {},
    ['WSP', L('CaptureWR', 'cap'), L('ShiftWR', 'sh'), L('UpdateWR', 'upd')],
    {},
    L('MB_CTRL #13', G13 + '.ctrl', 'hex', brick='4'),
    L('start_tgl #13', G13 + '.start_tgl'),
]

t0, t1 = 16445 * NS, 16745 * NS
L = lambda *a, **k: lane(f, t0, t1, GC, *a, **k)
W['start-cdc'] = [
    ['TCK domain',
     L('TCK', 'tck', 'clk'),
     L('TAP state', 'u_tap.st', 'map', STM, brick='7'),
     L('UpdateWR', 'upd'),
     L('MB_CTRL', G13 + '.ctrl', 'hex', brick='4'),
     L('start_tgl', G13 + '.start_tgl'),
     L('ack (sync)', G13 + '.ack_t'),
     L('pending', G13 + '.pending')],
    {},
    ['clk domain',
     L('clk', 'clk', 'clk'),
     L('en_s', G13 + '.en_s'),
     L('req (sync)', G13 + '.u_start.req_s'),
     L('start', G13 + '.start'),
     L('ack_tgl', G13 + '.ack_tgl'),
     L('engine', G13 + '.u_eng.st', 'map', ENG, brick='7'),
     L('ce1, ce2', G13 + '.b_ce')],
]

k0, k1 = 3957, 4006
cut = [tcut(k0, 3964, 4000)]
L = lambda *a, **k: lane(f, tick(k0), tick(k1), GJ, *a, cuts=cut, **k)
pin = [('WIR0', 'WIR1', 'WIR2')[i % 3] for i in range(42)]
pout = [('1', '0', 'READY')[i % 3] for i in range(42)]
W['jtag-poll'] = [
    L('TCK', 'tck', 'clk'),
    L('TMS', 'tms'), L('TDI', 'tdi'),
    fields(f, k0, k1, pin, cut, 'TDI bit', '4'),
    L('TDO', 'tdo', oe='tdo_oe'),
    fields(f, k0, k1, pout, cut, 'TDO bit', '5'),
    L('TAP state', 'u_tap.st', 'map', STM, brick='7'),
    {},
    ['WSP', L('CaptureWR', 'cap'), L('ShiftWR', 'sh'), L('UpdateWR', 'upd')],
    {},
    L('WIR #13', G13 + '.u_wsp.wir', 'map', WIRM),
]

STB = ("DONE BUSY FAIL HALTED CLKRDY ELEM0 ELEM1 ELEM2 OP0 OP1 OP2").split()
k0, k1 = 4017, 4553
cut = [tcut(k0, 4027, 4549)]
L = lambda *a, **k: lane(f, tick(k0), tick(k1), GJ, *a, cuts=cut, **k)
stb = STB + [''] * 518 + ['FB6', 'FB7']
W['jtag-status'] = [
    L('TCK', 'tck', 'clk'),
    L('TMS', 'tms'),
    L('TDO', 'tdo', oe='tdo_oe'),
    fields(f, k0, k1, stb, cut, 'TDO bit', '5'),
    L('TAP state', 'u_tap.st', 'map', STM, brick='7'),
    {},
    ['WSP', L('CaptureWR', 'cap'), L('ShiftWR', 'sh')],
]

t0, t1 = 289145 * NS, 289445 * NS
L = lambda *a, **k: lane(f, t0, t1, GC, *a, **k)
W['exit-en'] = [
    ['TCK domain', L('TCK', 'tck', 'clk'),
     L('TAP state', 'u_tap.st', 'map', STM, brick='7'),
     L('UpdateWR', 'upd'), L('MB_CTRL', G13 + '.ctrl', 'hex', brick='4')],
    {},
    ['clk domain', L('clk', 'clk', 'clk'), L('en_s', G13 + '.en_s'),
     L('engine', G13 + '.u_eng.st', 'map', ENG, brick='7'),
     L('mbist_mode', G13 + '.mbist_mode')],
]

f2 = 'build/mbist-tlr.vcd'
t0, t1 = 17015 * NS, 17355 * NS
L = lambda *a, **k: lane(f2, t0, t1, GC, *a, **k)
W['exit-tlr'] = [
    ['TCK domain', L('TCK', 'tck', 'clk'), L('TMS', 'tms'),
     L('TAP state', 'u_tap.st', 'map', STM, brick='7'), L('WRSTN', 'wrstn'),
     L('WIR', G13 + '.u_wsp.wir', 'map', WIRM),
     L('MB_CTRL', G13 + '.ctrl', 'hex', brick='4')],
    {},
    ['clk domain', L('clk', 'clk', 'clk'), L('rst_n (sync)', G13 + '.rst_n'),
     L('en_s', G13 + '.en_s'),
     L('engine', G13 + '.u_eng.st', 'map', ENG, brick='7'),
     L('mbist_mode', G13 + '.mbist_mode')],
]

f3 = 'build/mbist-sof.vcd'
t0, t1 = 18045 * NS, 18325 * NS
L = lambda *a, **k: lane(f3, t0, t1, GC, *a, **k)
W['engine-ops'] = [
    L('clk', 'clk', 'clk'),
    L('state', 'u_c0.u_eng.st', 'map', ENG, brick='7'),
    L('ELEM', 'u_c0.elem', 'bus'), L('OP', 'u_c0.opi', 'bus'),
    L('ADDR', 'u_c0.addr', 'bus', brick='3'),
    {},
    ['macro', L('ce1, ce2', 'u_c0.b_ce'),
     L('a1, a2', 'c0_a1', 'bus', brick='3'), L('we1', 'c0_we1'),
     L('d1', 'c0_d1', 'hex', brick='4'),
     L('q1', 'c0_q1', 'hex', brick='5'), L('q2', 'c0_q2', 'hex', brick='5')],
    L('q2_r', 'u_c0.q2_r', 'hex', brick='5'),
    {},
    L('FAIL', 'u_c0.fail'), L('HALTED', 'u_c0.halted'),
    L('FAIL_BITS', 'u_c0.fail_bits', 'hex', brick='5'),
]

t0, t1 = 7805 * NS, 8105 * NS
L = lambda *a, **k: lane(f3, t0, t1, GC, *a, **k)
W['rom-engine'] = [
    L('clk', 'clk', 'clk'),
    L('start', 'u_rom.u_bist.start'),
    L('state', 'u_rom.u_bist.u_eng.st', 'map', RENG, brick='7'),
    {},
    ['ROM', L('m_ce', 'u_rom.u_bist.m_ce'),
     L('m_a', 'u_rom.u_bist.m_a', 'bus', brick='3'),
     L('m_q', 'u_rom.u_bist.m_q', 'hex', brick='5')],
    {},
    L('vld', 'u_rom.u_bist.u_eng.vld'),
    L('SIG[15:0]', 'rom_sig_lo', 'hex'),
    L('DONE', 'u_rom.u_bist.done'),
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
    with open('mbist-' + k + '.json', 'w') as fh:
        fh.write('{ "signal": [\n' + fmt(sig) + '\n] }\n')
