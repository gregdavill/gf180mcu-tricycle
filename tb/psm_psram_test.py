"""fw/psm/psram.s on the PSM reference model (src/psm/tools) against a quad
SPI PSRAM model, fed with the request words of the memory bridge
(src/psm/psm_mem_bridge.sv). Run: make test-psm-psram"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src/psm/tools"))

from psm.asm import assemble  # noqa: E402
from psm.models import _edges, _Sched  # noqa: E402
from psm.sim import Config, Psm, World  # noqa: E402

PROGRAM = (ROOT / "fw/psm/psram.s").read_text()
PINS = {0: "cs", 1: "sck", 2: "io0", 3: "io1", 4: "io2", 5: "io3"}
IO = ["io0", "io1", "io2", "io3"]


def req(typ, addr=0, seq=False):
    """Bridge memory request header: {SEQ, TYPE, ADDR[23:0], 4'b0}"""
    return (seq << 31) | (typ << 28) | (addr & 0xFFFFFF) << 4


def cmd(nout, nin, cont=False):
    """Bridge command header"""
    return (cont << 31) | (5 << 28) | ((nout - 1) << 16) | (nin << 8)


RELEASE = 7 << 28


def wdata(data, nbytes):
    """Write data word: the bytes in address order from [31:24]"""
    return int.from_bytes(data.to_bytes(4, "little")[:nbytes].ljust(4, b"\0"), "big")


def rdata(word):
    """Read response (first byte in [31:24]) as the little-endian bus word"""
    return int.from_bytes(word.to_bytes(4, "big"), "little")


class Psram:
    """APS6404-class PSRAM in SPI mode: 0xEB quad read (6 wait clocks), 0x38
    quad write, 0x9F read ID (single-wire, on SO = IO1); other commands are
    logged. Mode 0; data changes tco halves after SCK falling."""

    ID = bytes([0x0D, 0x5D])

    def __init__(self, size=4096, tco=1):
        self.mem = bytearray((i * 37 + 5) & 0xFF for i in range(size))
        self.tco = tco
        self.out = [_Sched() for _ in range(4)]
        self.cmds = []
        self.max_cs_low = 0
        self.n = self.op = self.addr = 0
        self.cs_fell = None

    def drive(self, h, w):
        return {n: s.at(h) for n, s in zip(IO, self.out)}

    def _release(self, h):
        for s in self.out:
            s.set(h, None)

    def observe(self, h, w):
        cs_rise, cs_fall = _edges(w, "cs", h)
        if cs_fall:
            self.n = self.op = self.addr = 0
            self.cs_fell = h
        if cs_rise:
            self._release(h + self.tco)
            if self.n:
                self.cmds.append((self.op, self.addr))
            if self.cs_fell is not None:
                self.max_cs_low = max(self.max_cs_low, h - self.cs_fell)
        if w.level("cs", h):
            return
        rise, fall = _edges(w, "sck", h)
        if rise:
            n = self.n
            if n < 8:
                self.op = (self.op << 1) | w.level("io0", h - 1)
            elif self.op in (0xEB, 0x38) and n < 14:
                nib = sum(w.level(IO[i], h - 1) << i for i in range(4))
                self.addr = (self.addr << 4) | nib
            elif self.op == 0x38:
                nib = sum(w.level(IO[i], h - 1) << i for i in range(4))
                k = n - 14
                a = (self.addr + k // 2) % len(self.mem)
                if k % 2 == 0:
                    self.mem[a] = (nib << 4) | (self.mem[a] & 0xF)
                else:
                    self.mem[a] = (self.mem[a] & 0xF0) | nib
            self.n += 1
        if fall:
            n, t = self.n, h + self.tco
            if self.op == 0xEB and n >= 20:
                k = n - 20
                b = self.mem[(self.addr + k // 2) % len(self.mem)]
                nib = b >> (4 if k % 2 == 0 else 0) & 0xF
                for i in range(4):
                    self.out[i].set(t, nib >> i & 1)
            elif self.op == 0x9F and n >= 32:
                k = n - 32
                b = self.ID[(k // 8) % len(self.ID)]
                self.out[1].set(t, b >> (7 - k % 8) & 1)


def build():
    prog = assemble(PROGRAM)
    cfg = Config.for_program(prog, lanes={"sck": (1, 0), "cs": (0, 1)},
                             out_left=True, in_left=True, out_base=2, in_base=2,
                             set_base=2, set_count=4, in_dly=1, sync_bypass=0b111100)
    cfg.start = prog.labels["start"]
    cfg.wrap_bot, cfg.wrap_top = 0, 127
    psm = Psm(num_pins=16)
    psm.load(prog, cfg)
    w = World()
    w.attach(psm, PINS)
    psm.now = w.c
    psm.enable()
    dev = Psram()
    w.add(dev)
    return w, psm, dev, prog


class PsramProgram(unittest.TestCase):
    def setUp(self):
        self.w, self.psm, self.dev, self.prog = build()

    def read(self, addr, seq=False):
        self.psm.host_push(req(0, addr, seq))
        self.w.run(200, until=lambda _: self.psm.host_rx_level() > 0)
        return rdata(self.psm.host_pop())

    def write(self, addr, data, nbytes, seq=False):
        self.psm.host_push(req(nbytes, addr, seq))
        self.psm.host_push(wdata(data, nbytes))
        self.w.run(60)

    def word(self, a):
        return int.from_bytes(self.dev.mem[a:a + 4], "little")

    def test_fits(self):
        self.assertLessEqual(len(self.prog.words), 128)

    def test_read(self):
        for a in (0x10, 0x84, 0x400):
            self.assertEqual(self.read(a), self.word(a), hex(a))
        self.assertEqual([c[0] for c in self.dev.cmds], [0xEB, 0xEB])

    def test_sequential_read(self):
        got = [self.read(0x40), self.read(0x44, seq=True), self.read(0x48, seq=True)]
        self.assertEqual(got, [self.word(a) for a in (0x40, 0x44, 0x48)])
        self.w.run(400)
        self.assertEqual(self.dev.cmds, [(0xEB, 0x40)])

    def test_write_sizes(self):
        self.write(0x100, 0x11223344, 4)
        self.write(0x105, 0xAB, 1)
        self.write(0x10A, 0xCDEF, 2)
        self.write(0x10C, 0x00665544, 3)
        self.assertEqual(self.read(0x100), 0x11223344)
        self.assertEqual(self.dev.mem[0x105], 0xAB)
        self.assertEqual(self.dev.mem[0x10A:0x10C], bytes([0xEF, 0xCD]))
        self.assertEqual(self.dev.mem[0x10C:0x10F], bytes([0x44, 0x55, 0x66]))
        self.assertEqual([c[0] for c in self.dev.cmds], [0x38] * 4)

    def test_sequential_write(self):
        for k in range(4):
            self.write(0x200 + 4 * k, 0xA0B0C0D0 + k, 4, seq=k > 0)
        self.w.run(400)
        self.assertEqual(self.dev.cmds, [(0x38, 0x200)])
        for k in range(4):
            self.assertEqual(self.word(0x200 + 4 * k), 0xA0B0C0D0 + k)

    def test_seq_after_cs_release(self):
        """A SEQ request after the idle limit runs as a full transaction"""
        self.read(0x40)
        self.w.run(400)
        self.assertEqual(self.read(0x44, seq=True), self.word(0x44))
        self.w.run(400)
        self.assertEqual(self.dev.cmds, [(0xEB, 0x40), (0xEB, 0x44)])

    def test_cs_low_limit(self):
        self.read(0x40)
        self.w.run(1000)
        self.assertLess(self.dev.max_cs_low, 2 * 300)

    def test_command_read_id(self):
        self.psm.host_push(cmd(32, 16))
        self.psm.host_push(0x9F000000)
        self.psm.host_push(RELEASE)
        self.w.run(200, until=lambda _: self.psm.host_rx_level() > 0)
        raw = self.psm.host_pop()
        so = 0
        for k in range(16):
            so = (so << 1) | (raw >> (31 - 2 * k) & 1)
        self.assertEqual(so.to_bytes(2, "big"), Psram.ID)

    def test_command_out_only(self):
        for op in (0x66, 0x99):
            self.psm.host_push(cmd(8, 0))
            self.psm.host_push(op << 24)
            self.psm.host_push(RELEASE)
            self.w.run(60)
            self.assertEqual(self.psm.host_pop(), 0)
        self.assertEqual([c[0] for c in self.dev.cmds], [0x66, 0x99])


    def test_command_held(self):
        """A held command and its continuation are one transaction"""
        self.psm.host_push(cmd(8, 0))
        self.psm.host_push(0x02 << 24)
        self.psm.host_push(cmd(24, 0, cont=True))
        self.psm.host_push(0x000120 << 8)
        self.psm.host_push(cmd(8, 0, cont=True))
        self.psm.host_push(0x5A << 24)
        self.psm.host_push(RELEASE)
        self.w.run(200)
        for _ in range(3):
            self.assertEqual(self.psm.host_pop(), 0)
        self.assertEqual(self.dev.cmds, [(0x02, 0)])

if __name__ == "__main__":
    unittest.main()
