"""Sample the external memory waveform sources (build/extmem_fl.vcd,
build/extmem_wr.vcd from extmem_tb.sv) into WaveJSON files of the external
memory chapter (docs/spec/sections/external-memory.adoc):

  extmem-flash-cmd.json      flash read at 0x8000_0040 (boot configuration,
                             fw/psm/flash.s): request, opcode 0x03, address
  extmem-flash-data.json     the end of the address, 32 data clocks, response
  extmem-psram-wr-cmd.json   PSRAM write at 0x8100_0080 (fw/psm/psram.s):
                             request, data word, opcode 0x38, address
  extmem-psram-wr-data.json  data nibbles, CS# idle

Grid: 10 ns, half the 20 ns clock (two slots per clock cycle). The windows
are placed on events of the VCDs (bus strobes, FIFO pushes); the cuts are
slot ranges relative to the window start. Run through `make waves`.
"""
import json
import sys
from v2w import lane, encode, raw, chan

G = 10000

def rises(fn, path):
    ch = chan(fn, path)
    return [t for (t, v), (_, p) in zip(ch[1:], ch[:-1]) if v == '1' and p != '1']

def known(v):
    return all(c in '01' for c in v)

def ext(v, n):
    return v.rjust(n, v[0] if v[0] in 'xXzZ' else '0')

def hexw(v):
    return f"{int(v, 2):08X}" if known(v) else 'x'

def nib(v):
    v = ext(v, 4)
    if all(c in 'zZ' for c in v):
        return 'z'
    return f"{int(v, 2):X}" if known(v) else 'x'

def pin(n):
    def f(v):
        c = ext(v, 32)[-1 - n]
        return c.lower() if c in 'xXzZ' else c
    return f

def custom(fn, t0, t1, name, path, fmt, brick='=', valid=None, cuts=()):
    vals = raw(fn, t0, t1, G, path)
    vv = raw(fn, t0, t1, G, valid) if valid else None
    seq = []
    for k, v in enumerate(vals):
        if vv is not None and vv[k] != '1':
            seq.append(('x', None))
            continue
        lab = fmt(v)
        if lab in ('x', 'z', None):
            seq.append((lab or 'x', None))
        else:
            seq.append((brick, lab))
    return encode(name, seq, cuts)

def bitlane(fn, t0, t1, name, path, n, cuts=()):
    vals = raw(fn, t0, t1, G, path)
    return encode(name, [(pin(n)(v), None) for v in vals], cuts)

def txword(fn, t0, t1, cuts):
    """The word that the bridge sends to the PSM: the request (yellow) or the
    write data (orange), while the bridge offers it"""
    vld = raw(fn, t0, t1, G, 'u_bridge.txs_valid')
    st = raw(fn, t0, t1, G, 'u_bridge.st')
    dat = raw(fn, t0, t1, G, 'u_bridge.txs_data')
    seq = []
    for k in range(len(vld)):
        if vld[k] != '1' or not known(dat[k]):
            seq.append(('x', None))
        else:
            req = int(st[k], 2) == 1
            seq.append(('3' if req else '4', f"{int(dat[k], 2):X}" if req else hexw(dat[k])))
    return encode('TX word', seq, cuts)

W = {}
STM = {0: 'IDLE', 1: 'HDR', 2: 'DATA', 3: 'RSP', 4: 'REL'}

def rdata(fn, t0, t1, cut):
    """Read data: the response word (byte swapped) during the ack, then the
    port buffer while the response goes out"""
    ack = raw(fn, t0, t1, G, 'u_bridge.m_ack')
    vld = raw(fn, t0, t1, G, 'u_bridge.mem_tx_vld')
    rd = raw(fn, t0, t1, G, 'u_bridge.m_rdata')
    buf = raw(fn, t0, t1, G, 'u_bridge.m_buf')
    seq = []
    for k in range(len(ack)):
        v = rd[k] if ack[k] == '1' else buf[k] if vld[k] == '1' else None
        seq.append(('5', hexw(v)) if v and known(v) else ('x', None))
    return encode('read data', seq, cut)

def bridge(f, t0, t1, cut, wide, read):
    """The lanes of a bridge access: SBUS strobes, bridge, PSM, pads; wide:
    the pads of the quad PSRAM (IO[3:0]), else those of the single-wire
    flash (IO0 MOSI, IO1 MISO, IO2 and IO3 driven high)"""
    L = lambda *a, **k: lane(f, t0, t1, G, *a, cuts=cut, **k)
    C = lambda *a, **k: custom(f, t0, t1, *a, cuts=cut, **k)
    B = lambda name, n: bitlane(f, t0, t1, name, 'extmem_tb.pad', n, cuts=cut)
    bl = [
        L('stb', 'u_bridge.m_stb'),
        L('state', 'u_bridge.st', 'map', STM, brick='7'),
        txword(f, t0, t1, cut),
        L('ack', 'u_bridge.m_ack'),
    ]
    if read:
        bl.append(rdata(f, t0, t1, cut))
    pads = [B('CS#', 0), B('SCK', 1)]
    if wide:
        pads += [B('IO0', 2), C('IO[3:0]', 'extmem_tb.io', nib)]
    else:
        pads += [B('IO0 (SI)', 2), B('IO1 (SO)', 3), B('IO2 (WP#)', 4), B('IO3 (HOLD#)', 5)]
    return [
        L('clk', 'extmem_tb.clk', 'clk'),
        ['bridge'] + bl,
        {},
        ['PSM',
         L('TX pop', 'u_core.tx_pop'),
         L('PC', 'u_core.pc', 'bus', brick='7'),
         L('RX push', 'u_core.rx_push')],
        {},
        ['pads'] + pads,
    ]

if __name__ == '__main__':
    f = 'build/extmem_fl.vcd'
    t0 = rises(f, 'u_bridge.m_stb')[0] - 2 * G
    W['extmem-flash-cmd'] = bridge(f, t0, t0 + 48 * G, [(10, 21), (32, 38)], False, True)
    W['extmem-flash-data'] = bridge(f, t0 + 94 * G, t0 + 174 * G, [(16, 62)], False, True)
    f = 'build/extmem_wr.vcd'
    t0 = rises(f, 'u_bridge.m_stb')[0] - 2 * G
    W['extmem-psram-wr-cmd'] = bridge(f, t0, t0 + 48 * G, [(10, 25)], True, False)
    W['extmem-psram-wr-data'] = bridge(f, t0 + 48 * G, t0 + 86 * G, [(6, 12)], True, False)
    for name, lanes in W.items():
        with open(f'{name}.json', 'w') as fh:
            fh.write('{signal: [\n' + ',\n'.join(json.dumps(l) for l in lanes) + '\n]}\n')
