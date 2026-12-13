"""fw/psm/flash.s on the PSM reference model (src/psm/tools) against an SPI
flash model (READ 0x03), fed with the request words of the memory bridge
(src/psm/psm_mem_bridge.sv). Run: make test-psm-flash"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src/psm/tools"))
sys.path.insert(0, str(ROOT / "tb"))

from psm.asm import assemble  # noqa: E402
from psm.models import QspiFlash  # noqa: E402
from psm.sim import Config, Psm, World  # noqa: E402
from psm_psram_test import RELEASE, cmd, rdata, req, wdata  # noqa: E402

PROGRAM = (ROOT / "fw/psm/flash.s").read_text()
PINS = {0: "cs", 1: "sck", 2: "io0", 3: "io1", 4: "io2", 5: "io3"}


class Flash(QspiFlash):
    """QspiFlash with a log of (opcode, address) per transaction"""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.cmds = []
        self.was_low = False

    def observe(self, h, w):
        low = w.level("cs", h) == 0
        if self.was_low and not low:
            self.cmds.append((self.op, self.addr))
        self.was_low = low
        super().observe(h, w)


def build():
    prog = assemble(PROGRAM)
    cfg = Config.for_program(prog, lanes={"sck": (1, 0), "cs": (0, 1)},
                             out_left=True, in_left=True, out_base=2, in_base=3,
                             set_base=2, set_count=4, in_dly=1, sync_bypass=0b111100)
    cfg.start = prog.labels["start"]
    cfg.wrap_bot, cfg.wrap_top = 0, 127
    psm = Psm(num_pins=8)
    psm.load(prog, cfg)
    w = World()
    w.attach(psm, PINS)
    psm.now = w.c
    psm.enable()
    mem = bytes((i * 37 + 5) & 0xFF for i in range(4096))
    dev = Flash("cs", "sck", ["io0", "io1", "io2", "io3"], mem)
    w.add(dev)
    return w, psm, dev, prog, mem


class FlashProgram(unittest.TestCase):
    def setUp(self):
        self.w, self.psm, self.dev, self.prog, self.mem = build()

    def read(self, addr, seq=False):
        self.psm.host_push(req(0, addr, seq))
        self.w.run(200, until=lambda _: self.psm.host_rx_level() > 0)
        return rdata(self.psm.host_pop())

    def word(self, a):
        return int.from_bytes(self.mem[a:a + 4], "little")

    def test_fits(self):
        self.assertLessEqual(len(self.prog.words), 128)

    def test_wp_hold_high(self):
        self.w.run(10)
        self.assertEqual((self.w.level("io2", 2 * self.w.c - 1), self.w.level("io3", 2 * self.w.c - 1)),
                         (1, 1))

    def test_read(self):
        for a in (0x10, 0x84, 0x400):
            self.assertEqual(self.read(a), self.word(a), hex(a))
        self.w.run(3000)
        self.assertEqual([c[0] for c in self.dev.cmds], [0x03] * 3)

    def test_sequential_read(self):
        got = [self.read(0x40 + 4 * k, seq=k > 0) for k in range(4)]
        self.assertEqual(got, [self.word(0x40 + 4 * k) for k in range(4)])
        self.w.run(3000)
        self.assertEqual(self.dev.cmds, [(0x03, 0x40)])

    def test_write_dropped(self):
        self.read(0x40)
        self.psm.host_push(req(4, 0x44))
        self.psm.host_push(wdata(0x12345678, 4))
        self.w.run(20)
        self.assertEqual(self.read(0x44, seq=False), self.word(0x44))
        self.assertEqual(self.psm.host_rx_level(), 0)

    def test_command_read(self):
        """READ as a command: 32 bits out, 16 in; then held: opcode, then
        address and data in a continuation, then release"""
        self.psm.host_push(cmd(32, 16))
        self.psm.host_push(0x03000100)
        self.psm.host_push(RELEASE)
        self.w.run(200, until=lambda _: self.psm.host_rx_level() > 0)
        self.assertEqual(self.psm.host_pop(), int.from_bytes(self.mem[0x100:0x102], "big"))
        self.psm.host_push(cmd(8, 0))
        self.psm.host_push(0x03 << 24)
        self.psm.host_push(cmd(24, 8, cont=True))
        self.psm.host_push(0x000200 << 8)
        self.psm.host_push(RELEASE)
        self.w.run(300)
        self.assertEqual(self.psm.host_pop(), 0)
        self.assertEqual(self.psm.host_pop(), self.mem[0x200])
        self.assertEqual(self.dev.cmds, [(0x03, 0x100), (0x03, 0x200)])


if __name__ == "__main__":
    unittest.main()
