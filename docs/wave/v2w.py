"""VCD -> WaveDrom lanes, sampled on a fixed grid (one wave char per slot).
From the gf180-sram-mbist datasheets.

lane(fn, t0, t1, g, name, path, kind, opt, cuts, oe, brick)
  kind: clk | bit | bus | hex | map
  g: grid step; use half the clock period (two slots per clock cycle,
     docs/common/figures.adoc).
  cuts: slot ranges [a, b) replaced by one '|' gap slot.
  oe: output-enable signal; slots where it is not 1 are 'z'.
  brick: wave char for values: '=' (white), '3' address (yellow),
     '4' write data (orange), '5' read data (blue), '7' state (green).
"""
import json

def parse(fn):
    ids, scope, vals, t = {}, [], {}, 0
    for line in open(fn):
        tok = line.split()
        if not tok: continue
        if tok[0] == '$scope': scope.append(tok[2])
        elif tok[0] == '$upscope': scope.pop()
        elif tok[0] == '$var':
            name = '.'.join(scope + [tok[4]])
            ids.setdefault(tok[3], []).append(name); vals[name] = []
        elif tok[0].startswith('#'): t = int(tok[0][1:])
        elif tok[0][0] in '01xzXZ' and len(tok) == 1:
            for n in ids.get(tok[0][1:], []): vals[n].append((t, tok[0][0]))
        elif tok[0][0] == 'b':
            for n in ids.get(tok[1], []): vals[n].append((t, tok[0][1:]))
    return vals

_cache = {}
def chan(fn, path):
    if fn not in _cache: _cache[fn] = parse(fn)
    v = _cache[fn]
    m = [k for k in v if k == path or k.endswith('.' + path)]
    assert m, path
    return v[min(m, key=len)]

def at(ch, t):
    v = 'x'
    for tt, vv in ch:
        if tt > t: break
        v = vv
    return v

def lane(fn, t0, t1, g, name, path, kind='bit', opt=None, cuts=(), oe=None, brick='='):
    ch = chan(fn, path)
    och = chan(fn, oe) if oe else None
    n = (t1 - t0) // g
    seq = []
    for k in range(n):
        t = t0 + k * g + g // 2
        v = at(ch, t)
        if och is not None and at(och, t) != '1':
            seq.append(('z', None)); continue
        if kind in ('bit', 'clk'):
            c = v if v in '01' else 'x'
            if kind == 'clk': c = {'0': 'l', '1': 'h'}.get(c, 'x')
            seq.append((c, None))
        else:
            if any(ch_ in 'xXzZ' for ch_ in v): seq.append(('x', None)); continue
            iv = int(v, 2)
            if kind == 'hex': lab = f"{iv:X}"
            elif kind == 'map': lab = opt.get(iv, str(iv))
            else: lab = str(iv)
            seq.append((brick, lab))
    return encode(name, seq, cuts)

def encode(name, seq, cuts=()):
    out, k = [], 0
    for a, b in sorted(cuts):
        out += seq[k:a] + ['|']
        k = b
    out += seq[k:]
    wave, data, prev = '', [], None
    for s in out:
        if s == '|':
            wave += '|'; continue
        if s == prev: wave += '.'
        else:
            wave += s[0]
            if s[1] is not None: data.append(s[1])
        prev = s
    e = {'name': name, 'wave': wave}
    if data: e['data'] = data
    return e

def dump(lanes):
    return ',\n'.join(json.dumps(l) for l in lanes)

def raw(fn, t0, t1, g, path):
    ch = chan(fn, path)
    return [at(ch, t0 + k * g + g // 2) for k in range((t1 - t0) // g)]
