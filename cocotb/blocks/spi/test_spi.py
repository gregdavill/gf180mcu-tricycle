# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import random

import cocotb
from cocotb.triggers import ClockCycles, First, RisingEdge, Timer, with_timeout
from cocotb.utils import get_sim_time
from cocotb_coverage.coverage import CoverCross, CoverPoint
from cocotbext.spi import SpiBus, SpiConfig, SpiSlaveBase
from cocotbext.spi.exceptions import SpiFrameError

import ral_tests
from env import PERIOD_NS, block_test, setup

DIVS = [0, 1, 4, 0x18, 0xFF]


def in_range(v, b):
    return b[0] <= v <= b[1]


def div_kind(d):
    if d == 0:
        return "0"
    if d == 1:
        return "1"
    if d < 0x18:
        return "small"
    if d == 0x18:
        return "reset"
    return "large"


@CoverPoint("spi.func.mode", xf=lambda m, d: m, bins=[0, 1, 2, 3])
@CoverPoint("spi.func.div", xf=lambda m, d: div_kind(d),
            bins=["0", "1", "small", "reset", "large"])
@CoverCross("spi.func.mode_x_div", items=["spi.func.mode", "spi.func.div"])
def cover_xfer(mode, div):
    pass


def byte_kind(b):
    return {0x00: "0x00", 0xFF: "0xff", 0x55: "0x55", 0xAA: "0xaa"}.get(b, "other")


@CoverPoint("spi.func.tx_byte", xf=byte_kind, bins=["0x00", "0xff", "0x55", "0xaa", "other"])
def cover_tx(b):
    pass


@CoverPoint("spi.func.rx_byte", xf=byte_kind, bins=["0x00", "0xff", "0x55", "0xaa", "other"])
def cover_rx(b):
    pass


@CoverPoint("spi.func.cs_mode", bins=["idle_high", "autocs", "software", "software_autocs"])
def cover_cs(k):
    pass


EVENTS = ["back_to_back", "write_lost", "irq", "irq_clear_w1c", "irq_clear_start",
          "done_no_ie", "done_w0_kept", "byte_lane_ignored", "hole_read", "hole_write",
          "data_write_idle_keeps_rx", "div_change_between", "slow_slave", "multi_byte_cs", "reset_mid_transfer"]


@CoverPoint("spi.func.event", bins=EVENTS)
def cover_event(e):
    pass


class Slave(SpiSlaveBase):
    """cocotbext-spi slave that answers each 8-bit word with the next queued
    reply (0 when empty), for as many words as CS# stays low, and records
    the words it received."""

    def __init__(self, bus, cpol=0, cpha=0):
        self._config = SpiConfig(word_width=8, cpol=bool(cpol), cpha=bool(cpha), sclk_freq=None,
                                 data_output_idle=0, cs_active_low=True)
        self.replies = []
        self.received = []
        self.frames = 0
        self.delay_ns = 0
        super().__init__(bus)

    async def _late(self, value):
        await Timer(self.delay_ns, "ns")
        self._miso.value = value

    def _drive(self, value):
        if self.delay_ns:
            cocotb.start_soon(self._late(value))
        else:
            self._miso.value = value

    def abort(self):
        self._run_coroutine_obj.cancel()

    def restart(self):
        self._restart()

    def _bit(self, word, k):
        return bool(word & (0x80 >> k))

    async def _transaction(self, frame_start, frame_end):
        await frame_start
        self.idle.clear()
        cpha = self._config.cpha
        if not cpha:
            self._drive(self._bit(self.replies[0] if self.replies else 0, 0))
        while True:
            tx = self.replies.pop(0) if self.replies else 0
            rx = 0
            for k in range(8):
                r = await First(self._sclk.value_change, frame_end)
                if r == frame_end:
                    if k:
                        raise SpiFrameError("frame ended inside a word")
                    self.frames += 1
                    return
                if cpha:
                    self._drive(self._bit(tx, k))
                else:
                    rx |= int(self._mosi.value) << (7 - k)
                r = await First(self._sclk.value_change, frame_end)
                if r == frame_end:
                    raise SpiFrameError("frame ended inside a word")
                if cpha:
                    rx |= int(self._mosi.value) << (7 - k)
                elif k < 7:
                    self._drive(self._bit(tx, k + 1))
                else:
                    self._drive(self._bit(self.replies[0] if self.replies else 0, 0))
            self.received.append(rx)


class Probe:
    """Records every pad edge of SCK and CS# with its time in clocks."""

    def __init__(self, dut):
        self.dut = dut
        self.sck = []
        self.cs = []
        cocotb.start_soon(self._watch(dut.spi_sclk, self.sck))
        cocotb.start_soon(self._watch(dut.spi_cs, self.cs))

    async def _watch(self, sig, out):
        while True:
            await sig.value_change
            out.append((get_sim_time("ns") / PERIOD_NS, int(sig.value)))

    def clear(self):
        self.sck.clear()
        self.cs.clear()


async def start(dut, mode=0, div=None, ctrl=None, slave=True):
    dut.spi_miso.value = 0
    env = await setup(dut, "spi")
    env.probe = Probe(dut)
    if slave:
        env.slave = Slave(SpiBus.from_prefix(dut, "spi", sclk_name="sclk", mosi_name="mosi",
                                             miso_name="miso", cs_name="cs"),
                          cpol=mode >> 1, cpha=mode & 1)
    if div is not None:
        await env.ral.div.set(div)
    if ctrl is not None:
        await env.ral.ctrl.set(**ctrl)
    return env


def ctrl_for(mode, **kw):
    return dict(cpol=mode >> 1, cpha=mode & 1, **kw)


async def xfer(env, byte, reply=None, timeout=40000):
    """Send one byte (the slave's next reply is `reply`), wait for BUSY = 0
    and return the byte the master received."""
    if reply is not None:
        env.slave.replies.append(reply)
    await env.ral.data.set(data=byte)
    cover_tx(byte)
    await env.ral.stat.wait_for(busy=0, timeout_clks=timeout)
    rx = (await env.ral.data.get()).data
    return rx


@block_test
async def test_reset_values(dut):
    """Reset values match the RDL (DATA is skipped: the receive shift register
    has no reset, so DATA reads X until the first transfer); CS# idles high, SCK low, MOSI low, no
    interrupt, not busy."""
    env = await start(dut, slave=False)
    checked = await ral_tests.check_reset(env.ral, skip=["spi.data"])
    assert {"spi.ctrl", "spi.div", "spi.stat"} <= set(checked)
    assert dut.spi_cs.value == 1 and dut.spi_sclk.value == 0
    assert dut.irq.value == 0 and dut.busy.value == 0
    cover_cs("idle_high")


@block_test
async def test_bit_bash(dut):
    """CTRL and DIV store every bit; DATA (write starts a transfer) and STAT
    (flags) are not plain storage and are covered by the behaviour tests."""
    env = await start(dut, slave=False)
    bashed = await ral_tests.bit_bash(env.ral)
    assert set(bashed) == {"spi.ctrl", "spi.div"}, bashed


@block_test
async def test_modes(dut):
    """In each of the four SPI modes and at each divider, the master sends
    bytes the slave model receives intact, receives the slave's reply, and
    ends with DONE = 1, BUSY = 0, and SCK back at the idle level."""
    env = await start(dut)
    for div in DIVS:
        await env.ral.div.set(div)
        for mode in range(4):
            await env.ral.ctrl.set(**ctrl_for(mode, autocs=1))
            await ClockCycles(env.clk, 4)
            env.slave._config.cpol = bool(mode >> 1)
            env.slave._config.cpha = bool(mode & 1)
            assert dut.spi_sclk.value == mode >> 1, f"mode {mode}: SCK idle level"
            n = 2 if div < 0x80 else 1
            for k in range(n):
                tx = [0x5A, 0xA5, 0x00, 0xFF][(k + mode) % 4] if div < 0x18 else random.randrange(256)
                rp = [0x3C, 0xC3, 0x00, 0xFF, 0x55, 0xAA][(mode * 2 + k) % 6]
                got = await xfer(env, tx, reply=rp)
                await env.ral.stat.expect(busy=0, done=1)
                assert env.slave.received[-1] == tx, \
                    f"mode {mode} div {div}: slave got {env.slave.received[-1]:#x}, sent {tx:#x}"
                assert got == rp, f"mode {mode} div {div}: master got {got:#x}, slave sent {rp:#x}"
                assert dut.spi_sclk.value == mode >> 1
                cover_rx(got)
                cover_xfer(mode, div)
            await env.ral.stat.set(done=1)


@block_test
async def test_slow_slave(dut):
    """A slave whose MISO is late is still read correctly while pad delays
    plus the slave's output delay stay below half an SCK period (DIV = 0:
    40 ns; DIV = 1: 80 ns), in every mode: the master captures each bit two
    clocks after the next launch edge."""
    env = await start(dut)
    for div, delay in ((0, 25), (1, 62)):
        await env.ral.div.set(div)
        env.slave.delay_ns = delay
        for mode in range(4):
            await env.ral.ctrl.set(**ctrl_for(mode, autocs=1))
            await ClockCycles(env.clk, 4)
            env.slave._config.cpol = bool(mode >> 1)
            env.slave._config.cpha = bool(mode & 1)
            for rp in (0xA6, 0x59, 0xFF, 0x00):
                got = await xfer(env, rp ^ 0xFF, reply=rp)
                assert got == rp, f"mode {mode} div {div} delay {delay}: got {got:#x}, sent {rp:#x}"
                assert env.slave.received[-1] == rp ^ 0xFF
            cover_xfer(mode, div)
    cover_event("slow_slave")


@block_test
async def test_sck_timing(dut):
    """SCK has exactly 16 edges per byte, one half period of DIV + 1 clocks
    apart, at every divider and in every mode, and a new DIV applies to the
    next transfer."""
    env = await start(dut)
    for div in [0, 1, 2, 7, 0x18, 0xFF]:
        await env.ral.div.set(div)
        for mode in (0, 3) if div in (2, 7) else range(4):
            await env.ral.ctrl.set(**ctrl_for(mode, autocs=1))
            await ClockCycles(env.clk, 3)
            env.probe.clear()
            await xfer(env, 0xB4, reply=0x4B)
            await ClockCycles(env.clk, 4)
            edges = [t for t, _ in env.probe.sck]
            assert len(edges) == 16, f"div {div} mode {mode}: {len(edges)} SCK edges"
            for a, b in zip(edges, edges[1:]):
                assert round(b - a, 3) == div + 1, f"div {div}: half period {b - a} clks"
            cover_xfer(mode, div)
    await env.ral.div.set(2)
    await env.ral.ctrl.set(autocs=1)
    for div, half in ((2, 3), (0x20, 0x21), (0, 1)):
        await env.ral.div.set(div)
        env.probe.clear()
        await xfer(env, 0x81)
        await ClockCycles(env.clk, 4)
        edges = [t for t, _ in env.probe.sck]
        assert len(edges) == 16
        assert all(round(b - a, 3) == half for a, b in zip(edges, edges[1:])), \
            f"DIV {div}: the new divider did not apply to the next transfer"
    cover_event("div_change_between")


@block_test
async def test_chip_select(dut):
    """AUTOCS: CS# falls half an SCK period before the first edge and rises
    1 to 3 clocks more than half a period after the last, and goes high
    between transfers. CS = 1 holds CS# low across transfers and after them;
    CS = 0 releases it. CS = 1 with AUTOCS keeps it low throughout."""
    env = await start(dut, div=3)
    half = 4
    await env.ral.ctrl.set(autocs=1)
    await ClockCycles(env.clk, 3)
    assert dut.spi_cs.value == 1
    env.probe.clear()
    await xfer(env, 0x12, reply=0x34)
    await ClockCycles(env.clk, 4)
    assert [v for _, v in env.probe.cs] == [0, 1], env.probe.cs
    t_fall, t_rise = env.probe.cs[0][0], env.probe.cs[1][0]
    first, last = env.probe.sck[0][0], env.probe.sck[-1][0]
    assert round(first - t_fall, 3) == half, f"CS# {first - t_fall} clks before the first edge"
    extra = t_rise - last - half
    assert 1 <= round(extra, 3) <= 3, f"CS# rises {extra} clks after half a period"
    cover_cs("autocs")
    env.probe.clear()
    await env.ral.data.set(data=0x01)
    await env.ral.stat.wait_for(busy=0)
    await env.ral.data.set(data=0x02)
    await env.ral.stat.wait_for(busy=0)
    await ClockCycles(env.clk, 4)
    assert [v for _, v in env.probe.cs] == [0, 1, 0, 1], "CS# not released between transfers"
    for b in (0x9F, 0, 0, 0):
        env.slave.replies.append(b ^ 0xFF)
    await env.ral.ctrl.set(cs=1)
    await ClockCycles(env.clk, 3)
    assert dut.spi_cs.value == 0
    env.probe.clear()
    got = [await xfer(env, b) for b in (0x9F, 0, 0, 0)]
    assert got == [0x60, 0xFF, 0xFF, 0xFF], got
    await ClockCycles(env.clk, 4)
    assert env.probe.cs == [], f"CS# toggled during a software-held transaction: {env.probe.cs}"
    assert dut.spi_cs.value == 0
    cover_cs("software")
    cover_event("multi_byte_cs")
    await env.ral.ctrl.set(cs=0)
    await ClockCycles(env.clk, 3)
    assert dut.spi_cs.value == 1
    await env.ral.ctrl.set(cs=1, autocs=1)
    await ClockCycles(env.clk, 3)
    env.probe.clear()
    await xfer(env, 0x44)
    await ClockCycles(env.clk, 4)
    assert env.probe.cs == [] and dut.spi_cs.value == 0
    cover_cs("software_autocs")
    await env.ral.ctrl.set(cs=0, autocs=0)
    await ClockCycles(env.clk, 3)
    assert dut.spi_cs.value == 1


@block_test
async def test_multi_byte(dut):
    """A flash-style transaction under CS = 1: a command byte and three
    dummy bytes return the slave's four replies in order, in each mode."""
    env = await start(dut, div=1)
    for mode in range(4):
        env.slave._config.cpol = bool(mode >> 1)
        env.slave._config.cpha = bool(mode & 1)
        replies = [random.randrange(256) for _ in range(4)]
        env.slave.replies.extend(replies)
        await env.ral.ctrl.set(**ctrl_for(mode))
        await ClockCycles(env.clk, 4)
        await env.ral.ctrl.set(**ctrl_for(mode, cs=1))
        await ClockCycles(env.clk, 4)
        sent = [0x9F, 0, 0x55, 0xAA]
        got = [await xfer(env, b) for b in sent]
        for g in got:
            cover_rx(g)
        assert got == replies, f"mode {mode}: {got} != {replies}"
        await ClockCycles(env.clk, 4)
        assert env.slave.received[-4:] == sent
        await env.ral.ctrl.set(**ctrl_for(mode))
        await ClockCycles(env.clk, 6)
    cover_event("multi_byte_cs")


@block_test
async def test_back_to_back(dut):
    """A DATA write while BUSY = 1 is lost: the running transfer is not
    disturbed and no second transfer follows. Right after BUSY falls a new
    write starts a transfer. A DATA write while idle does not change the
    received byte that DATA reads."""
    env = await start(dut, div=0x10, ctrl=dict(autocs=1))
    await xfer(env, 0x00, reply=0x6E)
    await env.ral.data.expect(data=0x6E)
    env.slave.replies.append(0x3C)
    await env.ral.data.set(data=0x11)
    await env.ral.stat.expect(busy=1)
    await env.ral.data.set(data=0x22)
    cover_event("write_lost")
    await env.ral.stat.wait_for(busy=0)
    await env.ral.data.expect(data=0x3C)
    await ClockCycles(env.clk, 40 * 0x10)
    assert env.slave.received[-1] == 0x11 and env.slave.frames == 2, \
        f"slave saw {env.slave.received}"
    await env.ral.stat.expect(busy=0)
    cover_event("data_write_idle_keeps_rx")
    n = env.slave.frames
    for b in (0xDE, 0xAD, 0xBE, 0xEF):
        await env.ral.data.set(data=b)
        await env.ral.stat.wait_for(busy=0)
        cover_tx(b)
    await ClockCycles(env.clk, 20)
    assert env.slave.received[n:] == [0xDE, 0xAD, 0xBE, 0xEF]
    cover_event("back_to_back")


@block_test
async def test_interrupt(dut):
    """irq = CTRL.IE and STAT.DONE. DONE sets when the last bit is captured,
    clears on a write of 1 or the start of a transfer, and ignores a write of
    0. DONE is visible without IE; IE = 0 keeps irq low."""
    env = await start(dut, div=0x10, ctrl=dict(autocs=1))
    assert dut.irq.value == 0
    await xfer(env, 0x10)
    await env.ral.stat.expect(done=1, busy=0)
    assert dut.irq.value == 0
    cover_event("done_no_ie")
    await env.ral.stat.set(done=1)
    await env.ral.stat.expect(done=0)
    await env.ral.ctrl.set(autocs=1, ie=1)
    await ClockCycles(env.clk, 2)
    assert dut.irq.value == 0
    await env.ral.data.set(data=0x20)
    assert dut.irq.value == 0
    await env.ral.stat.expect(busy=1, done=0)
    await with_timeout(RisingEdge(dut.irq), 600 * PERIOD_NS, "ns")
    assert dut.busy.value == 0, "irq before the transfer ended"
    cover_event("irq")
    await env.ral.stat.set(done=0)
    await env.ral.stat.expect(done=1)
    assert dut.irq.value == 1
    cover_event("done_w0_kept")
    await env.ral.stat.set(done=1)
    await ClockCycles(env.clk, 2)
    assert dut.irq.value == 0
    await env.ral.stat.expect(done=0)
    cover_event("irq_clear_w1c")
    await env.ral.data.set(data=0x30)
    await env.ral.stat.wait_for(busy=0)
    assert dut.irq.value == 1
    await env.ral.data.set(data=0x40)
    await env.ral.stat.expect(busy=1)
    assert dut.irq.value == 0, "irq stays after a new transfer started"
    cover_event("irq_clear_start")
    await env.ral.stat.wait_for(busy=0)
    await env.ral.ctrl.set(autocs=1, ie=0)
    await ClockCycles(env.clk, 2)
    assert dut.irq.value == 0
    await env.ral.stat.expect(done=1)
    cover_event("done_no_ie")


@block_test
async def test_register_access(dut):
    """Only a write that selects byte 0 starts a transfer and changes a
    register; bits [31:8] are ignored and read 0; offsets 0x10-0xFFF read 0
    and ignore writes; STAT.BUSY is read-only; the busy pin follows
    STAT.BUSY."""
    env = await start(dut, div=1)
    await env.bus.write(0x00, 0xFFFF_FF00 | 0x5A, sel=0b1110)
    await ClockCycles(env.clk, 6)
    assert dut.busy.value == 0 and env.slave.frames == 0
    cover_event("byte_lane_ignored")
    await env.bus.write(0x08, 0x1F, sel=0b0010)
    await env.ral.ctrl.expect(0)
    await env.bus.write(0x08, 0xFFFF_FF0A, sel=0b1111)
    await env.ral.ctrl.expect(0x0A)
    assert await env.bus.read(0x08) == 0x0A
    assert await env.bus.read(0x0C) == 0x01
    assert await env.bus.read(0x0C, sel=0b0001) & 0xFF == 0x01
    assert await env.bus.read(0x0C, sel=0b0011) & 0xFFFF == 0x01
    await env.bus.write(0x0C, 0xFFFF_FF01, sel=0b0011)
    assert await env.bus.read(0x0C) == 0x01
    await env.bus.write(0x0C, 0xFFFF_FF00 | 0x07, sel=0b0001)
    assert await env.bus.read(0x0C) == 0x07
    await env.ral.ctrl.set(0)
    for off in (0x10, 0x14, 0x40, 0x100, 0xFFC):
        assert await env.bus.read(off) == 0, f"offset {off:#x} reads nonzero"
        await env.bus.write(off, 0xFFFF_FFFF)
    cover_event("hole_read")
    cover_event("hole_write")
    await env.ral.stat.expect(0)
    await env.ral.ctrl.expect(0)
    await env.ral.div.expect(0x07)
    assert env.slave.frames == 0
    await env.ral.ctrl.set(autocs=1)
    env.slave.replies.append(0xD2)
    await env.bus.write(0x00, 0xABCD_EF0F)
    await env.ral.stat.expect(busy=1)
    assert dut.busy.value == 1
    await env.bus.write(0x04, 0xFFFF_FFFD)
    await env.ral.stat.expect(busy=1)
    await env.ral.stat.wait_for(busy=0)
    assert dut.busy.value == 0
    assert await env.bus.read(0x00) == 0xD2
    assert env.slave.received[-1] == 0x0F


@block_test
async def test_reset_during_transfer(dut):
    """A reset in the middle of a transfer returns the block to idle: CS#
    high, SCK at its idle level, BUSY and DONE 0, registers at reset."""
    env = await start(dut, div=8)
    await env.ral.ctrl.set(cpol=1, autocs=1, ie=1)
    await env.ral.data.set(data=0xFF)
    await ClockCycles(env.clk, 60)
    assert dut.busy.value == 1
    env.slave.abort()
    await env.reset()
    env.slave.restart()
    assert dut.busy.value == 0 and dut.spi_cs.value == 1 and dut.spi_sclk.value == 0
    await env.ral.stat.expect(0)
    await env.ral.ctrl.expect(0)
    await env.ral.div.expect(0x18)
    cover_event("reset_mid_transfer")
    await env.ral.ctrl.set(autocs=1)
    env.slave.replies.append(0x81)
    got = await xfer(env, 0x42)
    assert got == 0x81 and env.slave.received[-1] == 0x42
