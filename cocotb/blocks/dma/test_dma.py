# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import random
from collections import namedtuple

import cocotb
from cocotb.triggers import ClockCycles, RisingEdge, ReadOnly
from cocotb.utils import get_sim_time
from cocotb_coverage.coverage import CoverCross, CoverPoint

import ral_tests
from env import PERIOD_NS, block_test, setup
from ral import Reg
from sbus import SbusTarget

R10, R3, R5, R12, OWN = 0x4000_A000, 0x4000_3000, 0x4000_5000, 0x4000_C000, 0x4000_D000
M16 = 0x8000_0000
SIZES = {"word": 0, "byte": 1, "half": 2, "rsvd": 3}
NBYTES = {"word": 4, "byte": 1, "half": 2, "rsvd": 1}
CTRL, STATUS = 0x0C, 0x10

Xfer = namedtuple("Xfer", "ch size sinc dinc src dst count")


def kind(a):
    return "mem" if a >> 28 == 8 else "reg"


def align(size, a):
    if size == "word":
        return "w0"
    if size == "half":
        return f"h{a & 3}"
    return f"b{a & 3}"


@CoverPoint("dma.func.chan", xf=lambda x: x.ch, bins=[0, 1])
@CoverPoint("dma.func.size", xf=lambda x: x.size, bins=["word", "byte", "half", "rsvd"])
@CoverPoint("dma.func.inc", xf=lambda x: ["none", "src", "dst", "both"][x.sinc + 2 * x.dinc],
            bins=["none", "src", "dst", "both"])
@CoverCross("dma.func.size_x_inc", items=["dma.func.size", "dma.func.inc"])
@CoverPoint("dma.func.src_kind", xf=lambda x: kind(x.src), bins=["reg", "mem"])
@CoverPoint("dma.func.dst_kind", xf=lambda x: kind(x.dst), bins=["reg", "mem"])
@CoverCross("dma.func.src_x_dst", items=["dma.func.src_kind", "dma.func.dst_kind"])
@CoverPoint("dma.func.src_align", xf=lambda x: align(x.size, x.src),
            bins=["w0", "h0", "h2", "b0", "b1", "b2", "b3"])
@CoverPoint("dma.func.dst_align", xf=lambda x: align(x.size, x.dst),
            bins=["w0", "h0", "h2", "b0", "b1", "b2", "b3"])
@CoverPoint("dma.func.count", xf=lambda x: "one" if x.count == 1 else "few" if x.count < 16 else "many",
            bins=["one", "few", "many"])
@CoverCross("dma.func.chan_x_size", items=["dma.func.chan", "dma.func.size"])
def cover_xfer(x):
    pass


TRIGS = ["none", 1, 2, 3, 4, "never"]


@CoverPoint("dma.func.trig", xf=lambda t, c: t, bins=TRIGS)
@CoverPoint("dma.func.trig_chan", xf=lambda t, c: c, bins=[0, 1])
@CoverCross("dma.func.trig_x_chan", items=["dma.func.trig", "dma.func.trig_chan"])
def cover_trig(t, c):
    pass


ERRS = ["src_invalid", "dst_invalid", "src_own", "dst_own", "src_misaligned", "dst_misaligned",
        "src_no_target", "dst_no_target", "src_err_rsp", "dst_err_rsp", "src_bad_dst_misaligned",
        "src_misaligned_dst_invalid", "both_invalid", "count0_over_bad"]


@CoverPoint("dma.func.err", xf=lambda k, c: k, bins=ERRS)
@CoverPoint("dma.func.err_chan", xf=lambda k, c: c, bins=[0, 1])
@CoverCross("dma.func.err_x_chan", items=["dma.func.err", "dma.func.err_chan"])
def cover_err(k, c):
    pass


EVENTS = ["count_zero", "stop", "resume", "busy_read_waits", "busy_write_ignored",
          "gated_write_ignored", "irq_done", "irq_err", "irq_masked", "done_w1c", "done_w0_kept",
          "err_w1c_clears_algn", "en_clears_flags", "other_chan_flags_kept", "arb_alternate",
          "arb_unequal", "arb_blocked_chan", "arb_ch0_first", "reset_clears", "trig_change_releases",
          "count_max_stop", "err_other_chan_unaffected", "err_midcopy", "recover_after_err",
          "reserved_read0", "reserved_write_nop", "ctrl_lane1", "en_needs_lane0", "count_hi_ignored",
          "src_lane_write", "zero_count_overrides_trig", "trig_level_held", "trig_pulse",
          "trig_other_ignored", "mixed_sizes", "own_neighbour", "errw_cleared_by_en"]


@CoverPoint("dma.func.event", bins=EVENTS)
def cover_event(e):
    pass


def locate(a):
    if a >> 28 == 8:
        return 16, a & 0xFF_FFFF
    return (a >> 12) & 0xF, a & 0xFFF


class Soc:
    """The crossbar's four present windows (registers 10, 3 and 5, memory
    16) as SbusTarget memories, a byte-level shadow of what they must hold,
    and a log of the windows the DMA was granted."""

    def __init__(self, dut, clk):
        self.dut = dut
        self.clk = clk
        self.win = {
            10: SbusTarget(dut, "r10", clk, aw=10),
            16: SbusTarget(dut, "m16", clk, aw=22),
            3: SbusTarget(dut, "r3", clk, aw=10),
            5: SbusTarget(dut, "r5", clk, aw=10),
        }
        self.shadow = {}
        self.grants = []
        cocotb.start_soon(self._grants())

    async def _grants(self):
        while True:
            await RisingEdge(self.clk)
            await ReadOnly()
            if int(self.dut.m_gnt.value):
                self.grants.append(int(self.dut.m_mem.value) << 4 | int(self.dut.m_idx.value))

    def frames(self):
        return sum(len(t.log) for t in self.win.values())

    def clear(self):
        for t in self.win.values():
            t.log.clear()
        self.grants.clear()

    def put_byte(self, a, b):
        w, off = locate(a)
        t = self.win[w]
        word = t.mem.get(off >> 2, 0)
        sh = 8 * (off & 3)
        t.mem[off >> 2] = (word & ~(0xFF << sh)) | (b << sh)
        self.shadow[a] = b

    def get_byte(self, a):
        w, off = locate(a)
        return self.win[w].mem.get(off >> 2, 0) >> (8 * (off & 3)) & 0xFF

    def fill(self, a, data):
        for i, b in enumerate(data):
            self.put_byte(a + i, b)

    def fill_random(self, a, n):
        self.fill(a, [random.randrange(256) for _ in range(n)])

    def canary(self, a, n, v=0xEE):
        self.fill(a, [v] * n)

    def model(self, src, dst, count, nbytes, sinc, dinc):
        for i in range(count):
            s = src + (i * nbytes if sinc else 0)
            d = dst + (i * nbytes if dinc else 0)
            data = [self.shadow.get(s + j, self.get_byte(s + j)) for j in range(nbytes)]
            for j, b in enumerate(data):
                self.shadow[d + j] = b

    def check(self, what=""):
        bad = [f"{a:#x}: {self.get_byte(a):#04x}, expected {v:#04x}"
               for a, v in sorted(self.shadow.items()) if self.get_byte(a) != v]
        assert not bad, f"{what} memory differs at {len(bad)} bytes:\n  " + "\n  ".join(bad[:12])

    def expect_frames(self, src, dst, count, nbytes, sinc, dinc):
        exp = {w: [] for w in self.win}
        for i in range(count):
            s = src + (i * nbytes if sinc else 0)
            d = dst + (i * nbytes if dinc else 0)
            for a, we in ((s, False), (d, True)):
                w, off = locate(a)
                sel = 0xF if nbytes == 4 else ((1 << nbytes) - 1) << (a & 3)
                exp[w].append((we, off & ~3, sel))
        for w, t in self.win.items():
            got = [(x.we, x.addr, x.sel) for x in t.log]
            assert got == exp[w], f"window {w} frames {got}, expected {exp[w]}"


class Chan:
    def __init__(self, env, c):
        self.c = c
        raw = env.ral.ch[c]
        for n in ("src", "dst", "count", "ctrl", "status"):
            setattr(self, n, Reg(getattr(raw, n), env.ral))
        self.base = 0x20 * c


class Dma:
    def __init__(self, env, dut):
        self.env = env
        self.dut = dut
        self.soc = Soc(dut, env.clk)
        self.ch = [Chan(env, 0), Chan(env, 1)]

    async def program(self, c, src, dst, count, size="word", sinc=1, dinc=1, trig=0, ie=0, en=1):
        ch = self.ch[c]
        await ch.src.set(addr=src)
        await ch.dst.set(addr=dst)
        await ch.count.set(count=count)
        await ch.ctrl.set(en=en, sinc=sinc, dinc=dinc, trig=trig, ie=ie, size=SIZES[size])

    async def idle(self, c, clks=None, n=1):
        return await self.ch[c].status.wait_for(busy=0, timeout_clks=clks or 4000 * n + 4000,
                                                poll_clks=10)

    async def copy(self, c, src, dst, count, size="word", sinc=1, dinc=1, trig=0, ie=0):
        self.soc.clear()
        await self.program(c, src, dst, count, size, sinc, dinc, trig, ie)
        st = await self.idle(c, n=count)
        cover_xfer(Xfer(c, size, sinc, dinc, src, dst, count))
        return st

    async def verify_copy(self, c, src, dst, count, size="word", sinc=1, dinc=1, ie=0):
        nb = NBYTES[size]
        self.soc.model(src, dst, count, nb, sinc, dinc)
        self.soc.check(f"ch{c} {size} copy")
        self.soc.expect_frames(src, dst, count, nb, sinc, dinc)
        ch = self.ch[c]
        await ch.src.expect(addr=src + (count * nb if sinc else 0))
        await ch.dst.expect(addr=dst + (count * nb if dinc else 0))
        await ch.count.expect(count=0)
        await ch.status.expect(busy=0, done=1, err=0, errw=0, algn=0)
        await ch.ctrl.expect(en=0, sinc=sinc, dinc=dinc, ie=ie, size=SIZES[size])

    def irq(self):
        return int(self.dut.irq.value)


def set_trig(dut, mask):
    dut.trig.value = mask


async def start(dut):
    dut.sbus_tx_vld.value = 0
    dut.trig.value = 0
    env = await setup(dut, "dma")
    return Dma(env, dut)


async def until(clk, cond, clks=20000, what="condition"):
    for _ in range(clks):
        if cond():
            return
        await ClockCycles(clk, 1)
    raise AssertionError(f"timed out waiting for {what}")


async def pulse(d, c, t):
    before = d.soc.frames()
    set_trig(d.dut, 1 << (t - 1))
    await until(d.env.clk, lambda: d.soc.frames() > before, what=f"transfer on trigger {t}")
    set_trig(d.dut, 0)
    return await d.ch[c].count.get()


@block_test
async def test_reset_values(dut):
    """After reset both channels read CTRL = 0 and STATUS = 0, irq is low and
    the bus is silent. SRC, DST and COUNT have no reset value and are
    skipped (they are X in simulation until written)."""
    d = await start(dut)
    checked = await ral_tests.check_reset(d.env.ral, skip=[r".*\.(src|dst|count)"])
    assert "dma.ch[0].ctrl" in checked and "dma.ch[1].status" in checked, checked
    for c in range(2):
        await d.ch[c].ctrl.expect(0)
        await d.ch[c].status.expect(0)
    assert d.irq() == 0
    assert d.soc.frames() == 0 and not d.soc.grants


@block_test
async def test_bit_bash(dut):
    """Every register of the DMA has a hardware write, a write side effect or
    a read side effect (CTRL.EN, SRC/DST/COUNT, STATUS W1C), so the generic
    bit bash has nothing to do; test_register_storage bashes them by hand."""
    d = await start(dut)
    bashed = await ral_tests.bit_bash(d.env.ral)
    assert bashed == [], bashed


@block_test
async def test_register_storage(dut):
    """SRC, DST, COUNT and the CTRL fields hold walking-one patterns per
    channel without disturbing the other channel; COUNT keeps 16 bits and
    CTRL has no bits above 8."""
    d = await start(dut)
    for c in range(2):
        for reg, width in (("src", 32), ("dst", 32)):
            for v in [0, 0xFFFF_FFFF, 0x5555_5555, 0xAAAA_AAAA] + [1 << i for i in range(width)]:
                await getattr(d.ch[c], reg).set(addr=v)
                await getattr(d.ch[c], reg).expect(addr=v)
        for v in [0, 0xFFFF, 0x5555, 0xAAAA] + [1 << i for i in range(16)]:
            await d.ch[c].count.set(count=v)
            await d.ch[c].count.expect(count=v)
    await d.ch[0].src.set(addr=0x1234_5678)
    await d.ch[1].src.set(addr=0x9ABC_DEF0)
    await d.ch[0].dst.set(addr=0x1111_1111)
    await d.ch[1].dst.set(addr=0x2222_2222)
    await d.ch[0].count.set(count=0x0123)
    await d.ch[1].count.set(count=0x4567)
    for c, (s, ds, n) in enumerate([(0x1234_5678, 0x1111_1111, 0x0123),
                                    (0x9ABC_DEF0, 0x2222_2222, 0x4567)]):
        await d.ch[c].src.expect(addr=s)
        await d.ch[c].dst.expect(addr=ds)
        await d.ch[c].count.expect(count=n)
    for c in range(2):
        for bit in range(1, 9):
            await d.ch[c].ctrl.set(en=0, sinc=bit == 1, dinc=bit == 2, trig=(bit == 3) * 1 | (bit == 4) * 2 | (bit == 5) * 4,
                                   ie=bit == 6, size=(bit == 7) * 1 | (bit == 8) * 2)
            got = await d.ch[c].ctrl.get()
            assert int(got) == 1 << bit, f"ch{c} CTRL bit {bit}: {int(got):#x}"
        await d.ch[c].ctrl.set(en=0, sinc=1, dinc=1, trig=7, ie=1, size=3)
        await d.ch[c].ctrl.expect(0x1FE)
        await d.ch[c].ctrl.set(0)
    await d.ch[0].ctrl.set(0xFFFF_FFFE)
    await d.ch[0].ctrl.expect(0x1FE)
    await d.ch[1].ctrl.expect(0)
    assert d.irq() == 0
    await d.ch[0].ctrl.set(0)
    await d.ch[0].status.set(done=0, err=0)
    await d.ch[0].status.expect(0)


@block_test
async def test_reserved_offsets(dut):
    """The reserved registers of a channel (0x14-0x1C) and everything from
    0x40 read 0 and ignore writes; writing them starts nothing."""
    d = await start(dut)
    for c in range(2):
        await d.program(c, R10, M16, 4, en=0)
    offs = [0x14, 0x18, 0x1C, 0x34, 0x38, 0x3C, 0x40, 0x44, 0x7C, 0x80, 0x100, 0x400, 0x800, 0xFFC]
    for a in offs:
        assert await d.env.bus.read(a) == 0, f"read {a:#x}"
        cover_event("reserved_read0")
    for a in offs:
        await d.env.bus.write(a, 0xFFFF_FFFF)
        cover_event("reserved_write_nop")
    for c in range(2):
        await d.ch[c].src.expect(addr=R10)
        await d.ch[c].dst.expect(addr=M16)
        await d.ch[c].count.expect(count=4)
        await d.ch[c].ctrl.expect(en=0, sinc=1, dinc=1, ie=0, trig=0, size=0)
        await d.ch[c].status.expect(0)
    assert d.soc.frames() == 0 and d.irq() == 0


@block_test
async def test_byte_lanes(dut):
    """Byte-lane writes: SRC/DST change only the selected byte, COUNT stores
    16 bits (lanes 2 and 3 are dropped), CTRL.EN needs lane 0 (a write of
    EN = 1 on other lanes starts nothing) and lane 1 changes only SIZE[1]."""
    d = await start(dut)
    bus = d.env.bus
    c = 1
    ch = d.ch[c]
    await ch.src.set(addr=0x1122_3344)
    await bus.write(ch.base + 0x00, 0xFFFF_FF99, sel=0b0001)
    await bus.write(ch.base + 0x00, 0xFF88_FFFF, sel=0b0100)
    cover_event("src_lane_write")
    await ch.src.expect(addr=0x1188_3399)
    await bus.write(ch.base + 0x00, 0x5566_7700, sel=0b1010)
    await ch.src.expect(addr=0x5588_7799)
    await ch.count.set(count=0x1234)
    await bus.write(ch.base + 0x08, 0xFFFF_AB00, sel=0b0010)
    await ch.count.expect(count=0xAB34)
    await bus.write(ch.base + 0x08, 0xFFFF_FFFF, sel=0b1100)
    await ch.count.expect(count=0xAB34)
    cover_event("count_hi_ignored")
    await bus.write(ch.base + 0x08, 0xFFFF_0001)
    assert await bus.read(ch.base + 0x08) == 1
    await ch.count.set(count=0)
    await bus.write(ch.base + CTRL, 0x0000_0101, sel=0b0010)
    cover_event("ctrl_lane1")
    await ch.ctrl.expect(en=0, size=2)
    await bus.write(ch.base + CTRL, 0xFFFF_FFFF, sel=0b1110)
    cover_event("en_needs_lane0")
    await ch.ctrl.expect(en=0, size=2)
    await ch.status.expect(busy=0, done=0)
    await bus.write(ch.base + CTRL, 0x0000_0001, sel=0b0001)
    await ch.status.wait_for(done=1, timeout_clks=2000)
    await ch.ctrl.expect(en=0, size=2)
    assert (await bus.read(ch.base + CTRL, sel=0b0010)) & 0xFF00 == 0x0100
    assert (await bus.read(ch.base + CTRL, sel=0b0011)) & 0xFFFF == 0x0100
    assert d.soc.frames() == 0


@block_test
async def test_copy_sizes_and_increments(dut):
    """Word, byte, half-word and the reserved size 3 (acts as byte) copy
    register -> memory with every SRC/DST increment combination: the data,
    the select lanes of every frame, the final SRC/DST/COUNT and STATUS all
    match a model, and the memory around the target is untouched."""
    d = await start(dut)
    i = 0
    for size in SIZES:
        for sinc in (0, 1):
            for dinc in (0, 1):
                c = i % 2
                i += 1
                src, dst = R10 + 0x40, M16 + 0x100
                n = 4 if size == "word" else 6
                d.soc.fill_random(src, 32)
                d.soc.canary(dst - 8, 64)
                st = await d.copy(c, src, dst, n, size, sinc, dinc)
                assert st.busy == 0
                await d.verify_copy(c, src, dst, n, size, sinc, dinc)


@block_test
async def test_alignment_offsets(dut):
    """Byte copies from and to every byte offset, half-word copies at both
    half-word offsets and word copies move exactly the right lanes: source
    lane shifted to the destination lane, neighbours untouched."""
    d = await start(dut)
    i = 0
    for so in range(4):
        for do in range(4):
            c = i % 2
            i += 1
            src, dst = R10 + 0x80 + so, M16 + 0x200 + do
            d.soc.fill_random(R10 + 0x7C, 24)
            d.soc.canary(M16 + 0x1F8, 32)
            await d.copy(c, src, dst, 6, "byte")
            await d.verify_copy(c, src, dst, 6, "byte")
    for so in (0, 2):
        for do in (0, 2):
            c = i % 2
            i += 1
            src, dst = M16 + 0x20 + so, R10 + 0x2C0 + do
            d.soc.fill_random(M16 + 0x1C, 32)
            d.soc.canary(R10 + 0x2B8, 32)
            await d.copy(c, src, dst, 5, "half")
            await d.verify_copy(c, src, dst, 5, "half")
    for c in range(2):
        d.soc.fill_random(R10 + 0x300, 32)
        d.soc.canary(M16 + 0x300, 40)
        await d.copy(c, R10 + 0x300, M16 + 0x304, 6, "word")
        await d.verify_copy(c, R10 + 0x300, M16 + 0x304, 6, "word")


@block_test
async def test_window_combinations(dut):
    """Copies between every kind of window pair: register to register,
    memory to memory, memory to register and register to memory, on both
    channels."""
    d = await start(dut)
    cases = [(R10 + 0x10, R3 + 0x20), (R3 + 0x40, R10 + 0x50), (M16 + 0x400, M16 + 0x500),
             (M16 + 0x600, R5 + 0x60), (R5 + 0x80, M16 + 0x700), (R3 + 0x90, R5 + 0xA0)]
    for i, (src, dst) in enumerate(cases):
        for size, n in (("word", 4), ("byte", 5)):
            c = (i + (size == "byte")) % 2
            d.soc.fill_random(src, 24)
            d.soc.canary(dst - 4, 32)
            await d.copy(c, src, dst, n, size)
            await d.verify_copy(c, src, dst, n, size)


@block_test
async def test_fixed_addresses(dut):
    """With SINC = 0 the same source word is read every time (a peripheral
    data register); with DINC = 0 every transfer lands on the same address
    and SRC or DST stay put."""
    d = await start(dut)
    d.soc.fill(R10 + 0x20, [0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88, 1, 2, 3, 4, 0xA1, 0xA2, 0xA3, 0xA4])
    d.soc.canary(M16 + 0x40, 40)
    await d.copy(0, R10 + 0x24, M16 + 0x48, 5, "word", sinc=0, dinc=1)
    await d.verify_copy(0, R10 + 0x24, M16 + 0x48, 5, "word", sinc=0, dinc=1)
    assert [d.soc.get_byte(M16 + 0x48 + i) for i in range(20)] == [0x55, 0x66, 0x77, 0x88] * 5
    await d.copy(1, R10 + 0x20, M16 + 0x4C, 4, "word", sinc=1, dinc=0)
    await d.verify_copy(1, R10 + 0x20, M16 + 0x4C, 4, "word", sinc=1, dinc=0)
    assert [d.soc.get_byte(M16 + 0x4C + i) for i in range(4)] == [0xA1, 0xA2, 0xA3, 0xA4]
    await d.copy(0, R10 + 0x22, M16 + 0x41, 3, "byte", sinc=0, dinc=0)
    await d.verify_copy(0, R10 + 0x22, M16 + 0x41, 3, "byte", sinc=0, dinc=0)
    assert d.soc.get_byte(M16 + 0x41) == 0x33


@block_test
async def test_count(dut):
    """COUNT = 0 finishes at once with DONE and no bus frame, even with bad
    addresses or a trigger that never comes; COUNT = 1 and 2 make exactly
    that many transfers; a count of 65535 runs until stopped."""
    d = await start(dut)
    for c in range(2):
        for trig in (0, 1, 5):
            d.soc.clear()
            await d.program(c, 0x0, 0x5000_0000, 0, trig=trig)
            await d.ch[c].status.wait_for(busy=0, done=1, err=0, timeout_clks=500)
            assert d.soc.frames() == 0 and not d.soc.grants
            await d.ch[c].ctrl.expect(en=0)
            await d.ch[c].count.expect(count=0)
            await d.ch[c].status.set(done=1)
            cover_event("count_zero")
            if trig:
                cover_event("zero_count_overrides_trig")
    d.soc.fill_random(R10, 16)
    d.soc.canary(M16 + 0x20, 32)
    for c, n in ((0, 1), (1, 2), (0, 2), (1, 1)):
        await d.copy(c, R10, M16 + 0x24, n)
        await d.verify_copy(c, R10, M16 + 0x24, n)
        assert len(d.soc.grants) == 2 * n
        await d.ch[c].status.set(done=1)
    d.soc.clear()
    await d.program(0, R10, M16 + 0x1000, 0xFFFF, "byte", ie=1)
    await until(d.env.clk, lambda: len(d.soc.grants) >= 8, what="4 transfers")
    await d.ch[0].ctrl.set(en=0, sinc=1, dinc=1, ie=1, size=1)
    st = await d.idle(0)
    assert st.done == 0 and st.err == 0 and d.irq() == 0
    left = (await d.ch[0].count.get()).count
    done = 0xFFFF - left
    assert 4 <= done < 12 and left != 0
    assert len(d.soc.grants) == 2 * done
    cover_event("count_max_stop")


@block_test
async def test_stop_and_busy_registers(dut):
    """While a channel runs, reads of SRC, DST and COUNT wait for the
    transfer in progress and show a consistent position; writes to them are
    ignored (also while the channel only waits for its trigger). Writing
    EN = 0 stops after the current transfer without DONE; EN = 1 resumes
    from where it stopped."""
    d = await start(dut)
    d.soc.win[3].latency = 40
    d.soc.fill(R3, list(range(1, 65)))
    d.soc.canary(M16 + 0x800, 80)
    c = 1
    ch = d.ch[c]
    await d.program(c, R3, M16 + 0x804, 16)
    await ch.status.expect(busy=1)
    prev = 17
    durations = []
    for _ in range(5):
        t = get_sim_time("ns")
        n = (await ch.count.get()).count
        durations.append((get_sim_time("ns") - t) / PERIOD_NS)
        assert n <= prev and n <= 16, f"COUNT {n} after {prev}"
        prev = n
        s = (await ch.src.get()).addr
        assert s in (R3 + 4 * (16 - prev), R3 + 4 * (17 - prev)), f"SRC {s:#x}, COUNT {prev}"
    assert max(durations) > min(durations) + 20, durations
    cover_event("busy_read_waits")
    await ch.src.set(addr=R10)
    await ch.dst.set(addr=R10)
    await ch.count.set(count=1)
    cover_event("busy_write_ignored")
    await ch.ctrl.set(en=0, sinc=1, dinc=1)
    cover_event("stop")
    st = await d.idle(c)
    assert st.done == 0 and st.err == 0
    left = (await ch.count.get()).count
    assert 0 < left < prev, f"stopped at {left}, was {prev}"
    k = 16 - left
    await ch.src.expect(addr=R3 + 4 * k)
    await ch.dst.expect(addr=M16 + 0x804 + 4 * k)
    d.soc.model(R3, M16 + 0x804, k, 4, 1, 1)
    d.soc.check("after stop")
    await ch.ctrl.set(en=1, sinc=1, dinc=1)
    cover_event("resume")
    await d.idle(c)
    d.soc.model(R3, M16 + 0x804, 16, 4, 1, 1)
    d.soc.check("after resume")
    await ch.status.expect(done=1, err=0)
    await ch.count.expect(count=0)
    d.soc.win[3].latency = 2

    await d.program(0, R10, M16 + 0x900, 3, trig=1)
    await ClockCycles(d.env.clk, 100)
    await d.ch[0].status.expect(busy=1)
    await d.ch[0].src.set(addr=R3)
    await d.ch[0].dst.set(addr=R3)
    await d.ch[0].count.set(count=9)
    cover_event("gated_write_ignored")
    await d.ch[0].src.expect(addr=R10)
    await d.ch[0].dst.expect(addr=M16 + 0x900)
    await d.ch[0].count.expect(count=3)
    await d.ch[0].ctrl.set(en=0, sinc=1, dinc=1, trig=1)
    await d.ch[0].status.expect(busy=0)
    await d.ch[0].src.set(addr=R3)
    await d.ch[0].src.expect(addr=R3)


@block_test
async def test_triggers(dut):
    """Trigger 1-4 (level) paces each channel: with the trigger low the
    channel waits busy with COUNT unchanged; one pulse makes exactly one
    transfer; a held trigger runs the rest; other trigger inputs and the
    never-triggers 5-7 start nothing; TRIG = 0 runs back to back; writing
    TRIG = 0 releases a waiting channel."""
    d = await start(dut)
    for t in (1, 2, 3, 4):
        for c in range(2):
            src, dst = R10 + 0x100, M16 + 0x1000 + 0x100 * c
            d.soc.fill_random(src, 16)
            d.soc.canary(dst, 16)
            d.soc.clear()
            await d.program(c, src, dst, 4, trig=t)
            ch = d.ch[c]
            await ClockCycles(d.env.clk, 400)
            await ch.status.expect(busy=1, done=0)
            await ch.ctrl.expect(en=1, trig=t)
            await ch.count.expect(count=4)
            assert d.soc.frames() == 0 and not d.soc.grants
            others = 0xF & ~(1 << (t - 1))
            set_trig(dut, others)
            await ClockCycles(d.env.clk, 400)
            assert d.soc.frames() == 0
            cover_event("trig_other_ignored")
            set_trig(dut, 0)
            left = await pulse(d, c, t)
            assert left.count == 3
            cover_event("trig_pulse")
            await ClockCycles(d.env.clk, 200)
            await ch.count.expect(count=3)
            left = await pulse(d, c, t)
            assert left.count == 2
            d.soc.model(src, dst, 2, 4, 1, 1)
            d.soc.check("after two pulses")
            set_trig(dut, 1 << (t - 1))
            await ch.status.wait_for(busy=0, timeout_clks=6000, poll_clks=10)
            set_trig(dut, 0)
            cover_event("trig_level_held")
            d.soc.model(src, dst, 4, 4, 1, 1)
            d.soc.check("held")
            await ch.status.expect(done=1, err=0)
            await ch.status.set(done=1)
            cover_trig(t, c)
    for c in range(2):
        for t in (5, 6, 7):
            d.soc.clear()
            await d.program(c, R10, M16 + 0x2000, 2, trig=t)
            set_trig(dut, 0xF)
            await ClockCycles(d.env.clk, 400)
            assert d.soc.frames() == 0
            await d.ch[c].status.expect(busy=1)
            set_trig(dut, 0)
            await d.ch[c].ctrl.set(en=0, trig=t)
            await d.ch[c].status.expect(busy=0)
            cover_trig("never", c)
        d.soc.clear()
        await d.program(c, R10, M16 + 0x2000, 3, trig=1)
        await ClockCycles(d.env.clk, 200)
        assert d.soc.frames() == 0
        await d.ch[c].ctrl.set(en=1, sinc=1, dinc=1, trig=0)
        cover_event("trig_change_releases")
        await d.idle(c)
        await d.ch[c].count.expect(count=0)
        await d.ch[c].status.expect(done=1)
        await d.ch[c].status.set(done=1)
        d.soc.fill_random(R10 + 0x40, 4)
        d.soc.canary(M16 + 0x2100, 8)
        await d.copy(c, R10 + 0x40, M16 + 0x2100, 1)
        await d.verify_copy(c, R10 + 0x40, M16 + 0x2100, 1)
        cover_trig("none", c)


@block_test
async def test_arbitration(dut):
    """Two ready channels alternate transfer by transfer (channel 0 first
    after reset); a channel that waits for its trigger does not hold up the
    other; a channel left alone runs back to back; different sizes
    interleave correctly."""
    d = await start(dut)

    async def arm(n0, n1, src0=R10, src1=R3, size0="word", size1="word"):
        d.soc.clear()
        await d.program(0, src0, M16 + 0x100, n0, size0, trig=1)
        await d.program(1, src1, M16 + 0x300, n1, size1, trig=1)
        await ClockCycles(d.env.clk, 100)
        assert d.soc.frames() == 0

    d.soc.fill_random(R10, 64)
    d.soc.fill_random(R3, 64)
    d.soc.canary(M16 + 0xF8, 0x300)
    await arm(6, 6)
    set_trig(dut, 1)
    await d.idle(0)
    await d.idle(1)
    set_trig(dut, 0)
    reads = d.soc.grants[0::2]
    assert d.soc.grants[1::2] == [16] * 12
    assert reads[0] == 10, "channel 0 first after reset"
    cover_event("arb_ch0_first")
    assert reads == [10, 3] * 6, reads
    cover_event("arb_alternate")
    d.soc.model(R10, M16 + 0x100, 6, 4, 1, 1)
    d.soc.model(R3, M16 + 0x300, 6, 4, 1, 1)
    d.soc.check("alternating copies")
    for c in range(2):
        await d.ch[c].status.set(done=1)

    d.soc.fill_random(R10, 64)
    await arm(7, 2)
    set_trig(dut, 1)
    await d.idle(0)
    await d.idle(1)
    set_trig(dut, 0)
    reads = d.soc.grants[0::2]
    assert reads[:4] == [10, 3, 10, 3] and reads[4:] == [10] * 5, reads
    cover_event("arb_unequal")
    d.soc.model(R10, M16 + 0x100, 7, 4, 1, 1)
    d.soc.model(R3, M16 + 0x300, 2, 4, 1, 1)
    d.soc.check("unequal copies")
    for c in range(2):
        await d.ch[c].status.set(done=1)

    d.soc.clear()
    await d.program(0, R10, M16 + 0x100, 3, trig=1)
    await d.program(1, R3, M16 + 0x300, 5, trig=0)
    await d.idle(1)
    assert d.soc.grants[0::2] == [3] * 5, d.soc.grants
    await d.ch[0].status.expect(busy=1)
    await d.ch[0].count.expect(count=3)
    cover_event("arb_blocked_chan")
    set_trig(dut, 1)
    await d.idle(0)
    set_trig(dut, 0)
    await d.ch[0].count.expect(count=0)
    d.soc.model(R10, M16 + 0x100, 3, 4, 1, 1)
    d.soc.model(R3, M16 + 0x300, 5, 4, 1, 1)
    d.soc.check("blocked channel")

    d.soc.fill_random(R10 + 0x100, 40)
    d.soc.fill_random(R3 + 0x100, 40)
    d.soc.canary(M16 + 0x500, 0x80)
    d.soc.clear()
    await d.program(0, R10 + 0x103, M16 + 0x501, 20, "byte", trig=1)
    await d.program(1, R3 + 0x100, M16 + 0x540, 8, "word", trig=1)
    set_trig(dut, 1)
    await d.idle(0)
    await d.idle(1)
    set_trig(dut, 0)
    d.soc.model(R10 + 0x103, M16 + 0x501, 20, 1, 1, 1)
    d.soc.model(R3 + 0x100, M16 + 0x540, 8, 4, 1, 1)
    d.soc.check("mixed sizes")
    cover_event("mixed_sizes")
    reads = d.soc.grants[0::2]
    assert all(reads[i] != reads[i + 1] for i in range(15)), reads
    for c, nb, n in ((0, 1, 20), (1, 4, 8)):
        cover_xfer(Xfer(c, "byte" if nb == 1 else "word", 1, 1, M16, M16, n))


@block_test
async def test_status_and_interrupts(dut):
    """DONE and ERR are write-1-to-clear (a 0 keeps them), clearing ERR
    clears ALGN, a write of EN = 1 clears DONE, ERR, ERRW and ALGN, and
    irq[c] = IE and (DONE or ERR) per channel, independent of the other
    channel."""
    d = await start(dut)
    d.soc.fill_random(R10, 16)
    d.soc.canary(M16, 16)
    for c in range(2):
        o = 1 - c
        ch, och = d.ch[c], d.ch[o]
        await d.copy(c, R10, M16, 2, ie=0)
        await ch.status.expect(done=1)
        assert d.irq() == 0
        cover_event("irq_masked")
        await ch.ctrl.set(en=0, sinc=1, dinc=1, ie=1)
        assert d.irq() == 1 << c
        cover_event("irq_done")
        await ch.status.set(done=0, err=0)
        await ch.status.expect(done=1)
        cover_event("done_w0_kept")
        await och.ctrl.set(en=0, ie=1)
        await och.status.expect(done=0)
        assert d.irq() == 1 << c
        await och.status.set(done=1)
        await ch.status.expect(done=1)
        cover_event("other_chan_flags_kept")
        await ch.status.set(done=1)
        await ch.status.expect(done=0)
        cover_event("done_w1c")
        assert d.irq() == 0
        await och.ctrl.set(0)

        await d.program(c, 0x5000_0000, M16, 3, ie=1)
        await d.idle(c)
        await ch.status.expect(err=1, errw=0, algn=0, done=0)
        assert d.irq() == 1 << c
        cover_event("irq_err")
        await ch.ctrl.set(en=0, ie=0)
        assert d.irq() == 0
        await ch.ctrl.set(en=0, ie=1)
        await ch.status.set(err=1)
        await ch.status.expect(err=0)
        assert d.irq() == 0

        await d.program(c, R10 + 2, M16 + 1, 3, ie=1)
        await d.idle(c)
        await ch.status.expect(err=1, errw=0, algn=1)
        await ch.status.set(err=1)
        await ch.status.expect(err=0, algn=0)
        cover_event("err_w1c_clears_algn")
        await d.program(c, R10, M16 + 0x2000_0000, 3, ie=1)
        await d.idle(c)
        await ch.status.expect(err=1, errw=1)
        assert d.irq() == 1 << c
        await ch.count.set(count=0)
        await ch.ctrl.set(en=1, ie=1)
        await ch.status.wait_for(done=1, timeout_clks=500)
        await ch.status.expect(err=0, errw=0, algn=0, done=1)
        cover_event("en_clears_flags")
        cover_event("errw_cleared_by_en")
        assert d.irq() == 1 << c
        await ch.status.set(done=1)
        await ch.ctrl.set(0)
        assert d.irq() == 0

    await d.program(0, R10, M16, 1, ie=1)
    await d.program(1, R10, M16 + 8, 1, ie=1)
    await d.idle(0)
    await d.idle(1)
    assert d.irq() == 3
    await d.ch[0].status.set(done=1)
    assert d.irq() == 2
    await d.ch[1].status.set(done=1)
    assert d.irq() == 0


@block_test
async def test_errors(dut):
    """Every error ends the channel with ERR (and ERRW for the destination,
    ALGN for misalignment), clears EN and raises the interrupt: invalid or
    own-window or misaligned addresses go out as no frame at all with COUNT
    kept, a window with no target is refused by the crossbar, error
    responses stop the channel after SRC or DST moved on. The source is
    checked first. COUNT = 0 wins over bad addresses. Afterwards the channel
    works again."""
    d = await start(dut)
    d.soc.fill_random(R10, 64)
    d.soc.canary(M16, 64)

    async def bad(c, name, src, dst, errw, algn, size="word", count=4, frames=0):
        d.soc.clear()
        await d.program(c, src, dst, count, size, ie=1)
        await d.idle(c)
        ch = d.ch[c]
        await ch.status.expect(err=1, errw=errw, algn=algn, done=0, busy=0)
        assert d.irq() == 1 << c
        await ch.ctrl.expect(en=0, ie=1)
        assert d.soc.frames() == frames, f"{name}: {d.soc.frames()} frames"
        if frames == 0:
            await ch.count.expect(count=count)
            await ch.src.expect(addr=src)
            await ch.dst.expect(addr=dst)
        cover_err(name, c)
        await ch.status.set(err=1)
        await ch.status.expect(err=0, algn=0)
        assert d.irq() == 0

    for c in range(2):
        for a in (0x0, 0x5000_0000, 0x4001_0000, 0x3FFF_F000, 0x9000_0000, 0xB000_0000, 0xC000_0000):
            await bad(c, "src_invalid", a, M16, 0, 0)
            await bad(c, "dst_invalid", R10, a, 1, 0)
        await bad(c, "both_invalid", 0x5000_0000, 0xC000_0000, 0, 0)
        for a in (OWN, OWN + 0x7FC, OWN + 0xFFC):
            await bad(c, "src_own", a, M16, 0, 0)
            await bad(c, "dst_own", R10, a, 1, 0)
        await bad(c, "src_own", OWN + 0x10, OWN + 0x20, 0, 0, "byte")
        for a in (R12, R12 + 0xFFC, 0x4000_E000, 0x4000_0000, 0x8100_0000, 0x8F00_0000):
            await bad(c, "src_no_target", a, M16, 0, 0)
        d.soc.clear()
        for a in (R12, 0x4000_E000, 0x8100_0000):
            await bad(c, "dst_no_target", R10, a, 1, 0, frames=1)
        cover_event("own_neighbour")
        for size, offs in (("half", (1, 3)), ("word", (1, 2, 3))):
            for o in offs:
                await bad(c, "src_misaligned", R10 + 0x10 + o, M16, 0, 1, size)
                await bad(c, "dst_misaligned", R10, M16 + 0x10 + o, 1, 1, size)
        await bad(c, "src_bad_dst_misaligned", 0x5000_0000, M16 + 1, 0, 0)
        await bad(c, "src_misaligned_dst_invalid", R10 + 1, 0x5000_0000, 0, 1, "half")
        await bad(c, "src_misaligned_dst_invalid", R10 + 2, 0x5000_0000, 0, 1)
        for size in ("byte", "rsvd"):
            d.soc.clear()
            await d.copy(c, R10 + 0x3, M16 + 0x7, 2, size)
            await d.verify_copy(c, R10 + 0x3, M16 + 0x7, 2, size)
            await d.ch[c].status.set(done=1)

        d.soc.clear()
        await d.program(c, 0x5000_0000, 0xC000_0000, 0, ie=1)
        await d.idle(c)
        await d.ch[c].status.expect(done=1, err=0)
        cover_err("count0_over_bad", c)
        await d.ch[c].status.set(done=1)

        d.soc.win[5].error = lambda txn: True
        d.soc.clear()
        await d.program(c, R5 + 8, M16, 4, ie=1)
        await d.idle(c)
        await d.ch[c].status.expect(err=1, errw=0, algn=0)
        await d.ch[c].src.expect(addr=R5 + 12)
        await d.ch[c].count.expect(count=4)
        await d.ch[c].dst.expect(addr=M16)
        assert d.irq() == 1 << c
        assert d.soc.win[5].log[0].err and len(d.soc.win[16].log) == 0
        cover_err("src_err_rsp", c)
        await d.ch[c].status.set(err=1)
        d.soc.clear()
        await d.program(c, R10, R5 + 8, 4, ie=1)
        await d.idle(c)
        await d.ch[c].status.expect(err=1, errw=1, algn=0)
        await d.ch[c].dst.expect(addr=R5 + 12)
        await d.ch[c].count.expect(count=3)
        await d.ch[c].src.expect(addr=R10 + 4)
        assert d.irq() == 1 << c
        cover_err("dst_err_rsp", c)
        await d.ch[c].status.set(err=1)
        d.soc.win[5].error = None

        d.soc.fill_random(R5 + 0x100, 40)
        d.soc.canary(M16 + 0x80, 40)
        d.soc.win[5].error = lambda txn: (not txn.we) and txn.addr >= 0x110
        d.soc.fill_random(R10 + 0x200, 64)
        d.soc.canary(M16 + 0x180, 64)
        d.soc.clear()
        o = 1 - c
        await d.program(o, R10 + 0x200, M16 + 0x180, 8, trig=1)
        await d.program(c, R5 + 0x100, M16 + 0x80, 6, ie=1)
        set_trig(dut, 1)
        await d.idle(c)
        await d.idle(o)
        set_trig(dut, 0)
        await d.ch[c].status.expect(err=1, errw=0)
        await d.ch[c].count.expect(count=2)
        await d.ch[c].src.expect(addr=R5 + 0x114)
        await d.ch[c].dst.expect(addr=M16 + 0x90)
        d.soc.model(R5 + 0x100, M16 + 0x80, 4, 4, 1, 1)
        d.soc.model(R10 + 0x200, M16 + 0x180, 8, 4, 1, 1)
        d.soc.check("mid-copy error")
        await d.ch[o].status.expect(done=1, err=0)
        await d.ch[o].count.expect(count=0)
        cover_event("err_midcopy")
        cover_event("err_other_chan_unaffected")
        await d.ch[c].status.set(err=1)
        await d.ch[o].status.set(done=1)
        d.soc.win[5].error = None

        d.soc.canary(M16 + 0x1000, 16)
        await d.copy(c, R10, M16 + 0x1000, 3)
        await d.verify_copy(c, R10, M16 + 0x1000, 3)
        cover_event("recover_after_err")
        await d.ch[c].status.set(done=1)


@block_test
async def test_reset_clears_state(dut):
    """A reset ends a waiting channel and clears CTRL, STATUS and irq."""
    d = await start(dut)
    await d.program(0, R10, M16, 2, ie=1, trig=1)
    await d.program(1, 0x5000_0000, M16, 2, ie=1)
    await d.idle(1)
    await d.ch[0].status.expect(busy=1)
    assert d.irq() == 2
    await d.env.reset()
    set_trig(dut, 1)
    await ClockCycles(d.env.clk, 300)
    set_trig(dut, 0)
    assert d.irq() == 0 and d.soc.frames() == 0
    for c in range(2):
        await d.ch[c].ctrl.expect(0)
        await d.ch[c].status.expect(0)
    cover_event("reset_clears")
