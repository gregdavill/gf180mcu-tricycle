# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause
"""Device models for the PSM simulator. Each model has drive(h, world) ->
{net: 0 | 1 | None} and observe(h, world), called every half cycle. A
model reacts to an edge it observes at half h no earlier than half h + 1
(plus its own delay, in halves)."""


class Waveform:
    """Drives a net from a list of (half, value) events; None releases it."""

    def __init__(self, net, events, init=None):
        self.net = net
        self.events = sorted(events)
        self.init = init
        self.i = 0
        self.v = init

    def drive(self, h, w):
        while self.i < len(self.events) and self.events[self.i][0] <= h:
            self.v = self.events[self.i][1]
            self.i += 1
        return {self.net: self.v}

    def observe(self, h, w):
        pass


class _Sched:
    """Output that changes after a delay: set(h, v) takes effect at half h."""

    def __init__(self, v=None):
        self.q = []
        self.v = v

    def set(self, h, v):
        self.q.append((h, v))

    def at(self, h):
        while self.q and self.q[0][0] <= h:
            self.v = self.q.pop(0)[1]
        return self.v


def _edges(w, net, h):
    p, v = w.level(net, h - 1), w.level(net, h)
    return (p == 0 and v == 1), (p == 1 and v == 0)


class SpiTarget:
    """SPI mode 0 target: samples MOSI on SCK rising, shifts MISO out on SCK
    falling, tco halves after the edge. Answers with bytes from `reply`."""

    def __init__(self, cs, sck, mosi, miso, reply=b"", tco=1):
        self.cs, self.sck, self.mosi, self.miso = cs, sck, mosi, miso
        self.reply = bytes(reply)
        self.tco = tco
        self.out = _Sched()
        self.received = bytearray()
        self.transfers = []
        self._idle()

    def _idle(self):
        self.rbits = self.rbyte = 0
        self.tbit = 0

    def _out_bit(self, n):
        byte = self.reply[n // 8] if n // 8 < len(self.reply) else 0xFF
        return byte >> (7 - n % 8) & 1

    def drive(self, h, w):
        return {self.miso: self.out.at(h)}

    def observe(self, h, w):
        cs_rise, cs_fall = _edges(w, self.cs, h)
        if cs_fall:
            self._idle()
            self.cur = bytearray()
            self.out.set(h + self.tco, self._out_bit(0))
        if cs_rise:
            self.out.set(h + self.tco, None)
            self.transfers.append(bytes(getattr(self, "cur", b"")))
        if w.level(self.cs, h):
            return
        rise, fall = _edges(w, self.sck, h)
        if rise:
            self.rbyte = (self.rbyte << 1) | w.level(self.mosi, h - 1)
            self.rbits += 1
            if self.rbits == 8:
                self.received.append(self.rbyte)
                self.cur.append(self.rbyte)
                self.rbits = self.rbyte = 0
        if fall:
            self.tbit += 1
            self.out.set(h + self.tco, self._out_bit(self.tbit))


class SpiMaster:
    """SPI mode 0 master: SCK half period `half` halves, MISO sampled at each
    SCK rising edge. transfers: list of (start half, bytes, bits or None)."""

    def __init__(self, cs, sck, mosi, miso, transfers, half=10, setup=20):
        self.cs, self.sck, self.mosi, self.miso = cs, sck, mosi, miso
        ev = {cs: [(0, 1)], sck: [(0, 0)], mosi: [(0, 0)]}
        self.rises = []
        for start, data, nbits in transfers:
            bits = [b >> (7 - i) & 1 for b in data for i in range(8)]
            bits = bits[:nbits] if nbits else bits
            ev[cs].append((start, 0))
            h = start + setup
            for b in bits:
                ev[mosi].append((h - half, b))
                ev[sck].append((h, 1))
                self.rises.append(h)
                ev[sck].append((h + half, 0))
                h += 2 * half
            ev[cs].append((h + setup, 1))
        self.wf = [Waveform(n, e) for n, e in ev.items()]
        self.got = []

    def drive(self, h, w):
        out = {}
        for wf in self.wf:
            out.update(wf.drive(h, w))
        return out

    def observe(self, h, w):
        if h in self.rises:
            self.got.append(w.level(self.miso, h - 1))

    def miso_bytes(self):
        g = self.got
        return bytes(sum(g[i + k] << (7 - k) for k in range(8)) for i in range(0, len(g) - 7, 8))


class QspiFlash:
    """Flash read model, SPI mode 0: 0x03 (single) and 0xEB (quad I/O, mode
    byte, 4 dummy clocks). Data changes tco halves after SCK falling."""

    def __init__(self, cs, sck, io, mem, tco=1):
        self.cs, self.sck, self.io = cs, sck, list(io)
        self.mem = bytes(mem)
        self.tco = tco
        self.out = [_Sched() for _ in range(4)]
        self.n = 0
        self.op = self.addr = 0

    def drive(self, h, w):
        return {n: s.at(h) for n, s in zip(self.io, self.out)}

    def _release(self, h):
        for s in self.out:
            s.set(h, None)

    def _byte(self, i):
        return self.mem[(self.addr + i) % len(self.mem)]

    def observe(self, h, w):
        cs_rise, cs_fall = _edges(w, self.cs, h)
        if cs_fall:
            self.n = self.op = self.addr = 0
        if cs_rise:
            self._release(h + self.tco)
        if w.level(self.cs, h):
            return
        rise, fall = _edges(w, self.sck, h)
        if rise:
            n = self.n
            if n < 8:
                self.op = (self.op << 1) | w.level(self.io[0], h - 1)
            elif self.op == 0x03 and n < 32:
                self.addr = (self.addr << 1) | w.level(self.io[0], h - 1)
            elif self.op == 0xEB and n < 14:
                nib = sum(w.level(self.io[i], h - 1) << i for i in range(4))
                self.addr = (self.addr << 4) | nib
            self.n += 1
        if fall:
            n, t = self.n, h + self.tco
            if self.op == 0x03 and n >= 32:
                k = n - 32
                self.out[1].set(t, self._byte(k // 8) >> (7 - k % 8) & 1)
            elif self.op == 0xEB and n >= 20:
                k = n - 20
                nib = self._byte(k // 2) >> (4 if k % 2 == 0 else 0) & 0xF
                for i in range(4):
                    self.out[i].set(t, nib >> i & 1)
            elif self.op == 0xEB and n == 16:
                self._release(t)


class I2cTarget:
    """I2C target, open drain. Write: the first data byte sets the register
    pointer; read: returns mem from the pointer. Optional clock stretching
    (holds SCL low for `stretch` halves after each ACK clock). SDA changes
    td halves after SCL falls."""

    def __init__(self, scl, sda, addr, mem=b"", td=4, stretch=0):
        self.scl, self.sda, self.addr = scl, sda, addr
        self.mem = bytearray(mem) + bytearray(256 - len(mem))
        self.td, self.stretch = td, stretch
        self.sda_out = _Sched()
        self.scl_out = _Sched()
        self.state = "idle"
        self.log = []
        self.ptr = None

    def drive(self, h, w):
        return {self.sda: self.sda_out.at(h), self.scl: self.scl_out.at(h)}

    def _sda(self, h, v):
        self.sda_out.set(h + self.td, 0 if v == 0 else None)

    def observe(self, h, w):
        scl_p, scl = w.level(self.scl, h - 1), w.level(self.scl, h)
        sda_p, sda = w.level(self.sda, h - 1), w.level(self.sda, h)
        if scl_p and scl and sda_p and not sda:
            self.state, self.n, self.sh = "addr", 0, 0
            self.log.append(("start", None))
            self.sda_out.set(h + 1, None)
            return
        if scl_p and scl and not sda_p and sda:
            self.state = "idle"
            self.log.append(("stop", None))
            self.sda_out.set(h + 1, None)
            return
        if self.state == "idle":
            return
        if not scl_p and scl:
            if self.n < 8:
                self.sh = (self.sh << 1) | sda
            elif self.state == "rdata":
                self.master_ack = sda == 0
            self.n += 1
        if scl_p and not scl and self.n:
            if self.n == 8:
                if self.state == "addr":
                    self.match = (self.sh >> 1) == self.addr
                    self.rw = self.sh & 1
                    self._sda(h, 0 if self.match else 1)
                    if not self.match:
                        self.state = "idle"
                elif self.state == "wdata":
                    if self.ptr is None:
                        self.ptr = self.sh
                    else:
                        self.mem[self.ptr] = self.sh
                        self.ptr = (self.ptr + 1) & 0xFF
                    self.log.append(("w", self.sh))
                    self._sda(h, 0)
                else:
                    self._sda(h, 1)
            elif self.n == 9:
                self.n, self.sh = 0, 0
                if self.stretch:
                    self.scl_out.set(h + 1, 0)
                    self.scl_out.set(h + 1 + self.stretch, None)
                if self.state == "addr":
                    self.state = "rdata" if self.rw else "wdata"
                    if not self.rw:
                        self.ptr = None
                elif self.state == "rdata" and not self.master_ack:
                    self.log.append(("nack", None))
                    self.state = "idle"
                    self._sda(h, 1)
                    return
                if self.state == "rdata":
                    self.cur = self.mem[self.ptr or 0]
                    self.log.append(("r", self.cur))
                    self.ptr = ((self.ptr or 0) + 1) & 0xFF
                    self._sda(h, self.cur >> 7 & 1)
                else:
                    self._sda(h, 1)
            elif self.state == "rdata":
                self._sda(h, self.cur >> (7 - self.n) & 1)


def uart_events(data, half_per_bit, start, stop_bits=1):
    """(half, level) events for 8N1 frames starting at half `start`."""
    ev, h = [(0, 1)], start
    for b in data:
        bits = [0] + [b >> i & 1 for i in range(8)] + [1] * stop_bits
        for v in bits:
            ev.append((h, v))
            h += half_per_bit
    return ev, h


def uart_decode(levels, half_per_bit):
    """8N1 bytes from a level list (one entry per half cycle). Returns a list
    of (half of the start edge, byte, stop bit ok)."""
    out, h, n = [], 1, len(levels)
    while h < n:
        if levels[h - 1] == 1 and levels[h] == 0:
            mid = h + half_per_bit // 2
            if mid + 9 * half_per_bit >= n:
                break
            b = sum(levels[mid + (i + 1) * half_per_bit] << i for i in range(8))
            ok = levels[mid + 9 * half_per_bit] == 1
            out.append((h, b, ok))
            h = mid + 9 * half_per_bit
        h += 1
    return out
