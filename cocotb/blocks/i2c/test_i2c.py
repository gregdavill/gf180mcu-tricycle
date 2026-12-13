# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge, Timer, with_timeout
from cocotb.utils import get_sim_time
from cocotb_coverage.coverage import CoverPoint
from cocotbext.i2c import I2cMemory

import ral_tests
from env import PERIOD_NS, block_test, setup

ADDR = 0xA0
Q = PERIOD_NS


def div_kind(d):
    if d == 0x7C:
        return "reset"
    if d == 0x1E:
        return "400k"
    if d == 4:
        return "min"
    return "other"


@CoverPoint("i2c.func.div", xf=div_kind, bins=["min", "other", "400k", "reset"])
def cover_div(d):
    pass


def cmd_kind(f):
    names = [n for n in ("start", "write", "read", "stop") if f.get(n)]
    if f.get("nack"):
        names.append("nack")
    return "+".join(names) if names else "none"


CMD_KINDS = ["none", "start", "write", "read", "stop", "start+write", "start+read", "write+stop",
             "read+stop", "start+write+stop", "start+stop", "write+read", "read+nack",
             "read+stop+nack"]


@CoverPoint("i2c.func.cmd", xf=cmd_kind, bins=CMD_KINDS)
def cover_cmd(f):
    pass


def stretch_kind(ns):
    return "none" if ns == 0 else "short" if ns < 1000 else "long"


@CoverPoint("i2c.func.stretch", xf=stretch_kind, bins=["none", "short", "long"])
def cover_stretch(ns):
    pass


def tout_kind(t):
    return "off" if t == 0 else "one" if t == 1 else "reset" if t == 0xA0 else "other"


@CoverPoint("i2c.func.tout", xf=tout_kind, bins=["off", "one", "other", "reset"])
def cover_tout(t):
    pass


def byte_kind(b):
    return {0x00: "0x00", 0xFF: "0xff", 0x55: "0x55", 0xAA: "0xaa"}.get(b, "other")


@CoverPoint("i2c.func.wr_byte", xf=byte_kind, bins=["0x00", "0xff", "0x55", "0xaa", "other"])
def cover_wr(b):
    pass


@CoverPoint("i2c.func.rd_byte", xf=byte_kind, bins=["0x00", "0xff", "0x55", "0xaa", "other"])
def cover_rd(b):
    pass


EVENTS = ["repeated_start", "start_waits_free", "bbusy_clear_w1c", "bbusy_clear_timeout",
          "al", "al_clear_w1c", "to_stretch", "to_start_wait", "to_sda_stuck", "to_clear_w1c",
          "tout_off_long_stretch", "nack_cleared_by_cmd", "stop_after_nack", "write_priority",
          "read_ack", "read_nack", "irq", "irq_clear_w1c", "irq_clear_start", "done_no_ie",
          "lane_cmd_flags", "lane_cmd_data", "hole_read", "hole_write", "reset_mid_transfer",
          "write_while_busy_lost", "no_command", "stat_ro_ignored", "recover_after_to"]


@CoverPoint("i2c.func.event", bins=EVENTS)
def cover_event(e):
    pass


class Mem(I2cMemory):
    """cocotbext-i2c I2cMemory at ADDR >> 1, with a log of the ACK/NACK the
    master sent after read bytes, a count of bytes read, and a kill switch
    that releases both lines for good."""

    def __init__(self, dut):
        self.master_acks = []
        self.reads = 0
        self.dead = False
        super().__init__(sda=dut.i2c_sda, sda_o=dut.dev_sda, scl=dut.i2c_scl, scl_o=dut.dev_scl,
                         addr=ADDR >> 1, size=256)
        for i in range(256):
            self.mem[i] = i ^ 0xFF

    def kill(self):
        self.dead = True
        self.sda_o.value = 1
        self.scl_o.value = 1

    def _set_sda(self, val):
        if not self.dead:
            super()._set_sda(val)

    def _set_scl(self, val):
        if not self.dead:
            super()._set_scl(val)

    async def _send_byte_ack(self, b):
        ack = await super()._send_byte_ack(b)
        self.master_acks.append(int(ack))
        return ack

    async def handle_read(self):
        self.reads += 1
        return await super().handle_read()


class BusLog:
    """START / STOP conditions and SCL edges on the resolved bus."""

    def __init__(self, dut):
        self.dut = dut
        self.events = []
        self.scl = []
        cocotb.start_soon(self._sda())
        cocotb.start_soon(self._scl())

    async def _sda(self):
        sda, scl = self.dut.i2c_sda, self.dut.i2c_scl
        while True:
            await sda.value_change
            if int(scl.value):
                self.events.append((get_sim_time("ns"), "S" if int(sda.value) == 0 else "P"))

    async def _scl(self):
        scl = self.dut.i2c_scl
        while True:
            await scl.value_change
            self.scl.append((get_sim_time("ns"), int(scl.value)))

    def count(self, kind):
        return sum(1 for _, k in self.events if k == kind)

    def clear(self):
        self.events.clear()
        self.scl.clear()


async def start(dut, div=9, tout=None, device=True, **ctrl):
    for s in ("dev_scl", "dev_sda", "rogue_scl", "rogue_sda"):
        getattr(dut, s).value = 1
    env = await setup(dut, "i2c")
    env.log_ = BusLog(dut)
    env.mem = Mem(dut) if device else None
    if div is not None:
        await set_div(env, div)
    if tout is not None or ctrl:
        await set_ctrl(env, tout=env_tout(tout), **ctrl)
    return env


def env_tout(t):
    return 0xA0 if t is None else t


async def set_div(env, div):
    await env.ral.div.set(div=div)
    cover_div(div)


async def set_ctrl(env, tout, ie=0):
    await env.ral.ctrl.set(tout=tout, ie=ie)
    cover_tout(tout)


async def cmd(env, timeout=400_000, **f):
    """Issue one command and wait for BUSY = 0; returns the STAT value."""
    cover_cmd(f)
    if f.get("write"):
        cover_wr(f.get("data", 0))
    await env.ral.cmd.set(**f)
    return await env.ral.stat.wait_for(busy=0, timeout_clks=timeout)


async def read_data(env):
    return (await env.ral.cmd.get()).data


async def other_start(dut, t=1000):
    dut.rogue_sda.value = 0
    await Timer(t, "ns")
    dut.rogue_scl.value = 0
    await Timer(t, "ns")


async def other_stop(dut, t=1000):
    dut.rogue_scl.value = 1
    await Timer(t, "ns")
    dut.rogue_sda.value = 1
    await Timer(t, "ns")


async def stretcher(dut, ns, every=1):
    """A second slave that holds SCL low for ns after every `every`-th
    falling edge of SCL (a clock-stretching slave on the wired-AND bus)."""
    n = 0
    while True:
        await FallingEdge(dut.i2c_scl)
        n += 1
        if n % every == 0:
            dut.rogue_scl.value = 0
            await Timer(ns, "ns")
            dut.rogue_scl.value = 1


def released(dut):
    return int(dut.scl_oe.value) == 0 and int(dut.sda_oe.value) == 0


@block_test
async def test_reset_values(dut):
    """Reset values match the RDL (CMD is skipped: its data byte has no reset,
    so it reads X until the first command); both lines released, no interrupt, not
    busy."""
    env = await start(dut, div=None)
    checked = await ral_tests.check_reset(env.ral, skip=["i2c.cmd"])
    assert {"i2c.stat", "i2c.ctrl", "i2c.div"} <= set(checked)
    assert released(dut) and dut.irq.value == 0 and dut.busy.value == 0
    assert dut.i2c_scl.value == 1 and dut.i2c_sda.value == 1
    await env.ral.ctrl.expect(0xA000)
    await env.ral.div.expect(0x7C)


@block_test
async def test_bit_bash(dut):
    """CTRL and DIV store every bit; CMD and STAT are not plain storage and
    are covered by the behaviour tests."""
    env = await start(dut, div=None, device=False)
    bashed = await ral_tests.bit_bash(env.ral)
    assert set(bashed) == {"i2c.ctrl", "i2c.div"}, bashed


@block_test
async def test_write_read(dut):
    """EEPROM access with the documented commands: START + address, memory
    address, data bytes, WRITE + STOP; then a random read with a repeated
    START, ACKed reads and a last read with NACK + STOP. Bytes arrive in the
    memory and in DATA; STAT shows DONE, HELD from START to STOP, BBUSY
    until STOP, no NACK."""
    env = await start(dut)
    data = [0x00, 0xFF, 0x55, 0xAA] + [random.randrange(256) for _ in range(3)]
    st = await cmd(env, start=1, write=1, data=ADDR)
    assert (st.nack, st.held, st.done, st.bbusy, st.al, st.to) == (0, 1, 1, 1, 0, 0), st
    st = await cmd(env, write=1, data=0x10)
    assert (st.nack, st.held, st.bbusy) == (0, 1, 1), st
    assert await read_data(env) == 0x10
    for i, b in enumerate(data):
        last = i == len(data) - 1
        st = await cmd(env, write=1, stop=int(last), data=b)
        assert st.nack == 0 and st.done == 1
        assert st.held == (0 if last else 1) and st.bbusy == (0 if last else 1), st
        assert await read_data(env) == b, "DATA after a WRITE is the byte seen on SDA"
    assert env.mem.read_mem(0x10, len(data)) == bytes(data)
    assert env.log_.count("S") == 1 and env.log_.count("P") == 1
    await cmd(env, start=1, write=1, data=ADDR)
    await cmd(env, write=1, data=0x10)
    st = await cmd(env, start=1, write=1, data=ADDR | 1)
    cover_event("repeated_start")
    assert (st.nack, st.held) == (0, 1)
    got = []
    for i in range(len(data)):
        last = i == len(data) - 1
        st = await cmd(env, read=1, nack=int(last), stop=int(last))
        got.append(await read_data(env))
        cover_rd(got[-1])
        assert st.nack == 0, "NACK is the slave's answer to a WRITE, not ours after a READ"
    assert bytes(got) == bytes(data), got
    assert env.mem.master_acks == [0] * (len(data) - 1) + [1], env.mem.master_acks
    cover_event("read_ack")
    cover_event("read_nack")
    assert (st.held, st.bbusy, st.done) == (0, 0, 1)
    assert env.log_.count("S") == 3 and env.log_.count("P") == 2
    assert released(dut)
    cover_stretch(0)


@block_test
async def test_scl_timing(dut):
    """SCL period = 4 x (DIV + 1) clocks plus a constant overhead that does
    not depend on DIV (the harness's 150 ns rise time and four clocks of
    I/O cell flops and input synchroniser: 240 ns); SCL high and low are
    each at least two quarter periods. Checked at 100 kHz (reset DIV), 400
    kHz, the minimum DIV 4 and DIV 9."""
    env = await start(dut, div=None)
    overheads = []
    for div in (4, 9, 0x1E, 0x7C):
        await set_div(env, div)
        env.log_.clear()
        await cmd(env, start=1, write=1, stop=1, data=ADDR)
        edges = env.log_.scl
        q = (div + 1) * Q
        rises = [t for t, v in edges if v]
        falls = [t for t, v in edges if not v]
        periods = [b - a for a, b in zip(rises, rises[1:]) if b - a < 8 * q]
        assert len(periods) >= 6, f"div {div}: {len(periods)} full periods"
        assert max(periods) - min(periods) <= Q, f"div {div}: period jitter {periods}"
        overheads.append(periods[0] - 4 * q)
        highs = [f - r for r in rises for f in falls if 0 < f - r < 8 * q][:8]
        lows = [r - f for f in falls for r in rises if 0 < r - f < 8 * q][:8]
        assert min(highs) >= 2 * q - 1 and min(lows) >= 2 * q - 1, f"div {div}: {highs} {lows}"
    assert max(overheads) - min(overheads) <= Q, f"overhead depends on DIV: {overheads}"
    assert all(abs(o - 240) <= Q // 2 for o in overheads), overheads


@block_test
async def test_commands(dut):
    """Every combination of the command bits: an empty command ends at once
    without bus activity; START alone, STOP alone and START + STOP produce
    exactly those conditions; WRITE has priority over READ; a command that
    is START + READ clocks a byte in."""
    env = await start(dut)
    log = env.log_
    st = await env.ral.cmd.set(data=0x55)
    st = await env.ral.stat.expect(busy=0, done=1)
    cover_cmd({})
    cover_event("no_command")
    assert log.events == [] and released(dut)
    await env.ral.stat.set(done=1)
    st = await cmd(env, start=1)
    assert (st.held, st.bbusy, st.done, st.nack) == (1, 1, 1, 0)
    assert log.count("S") == 1 and log.count("P") == 0
    assert dut.scl_oe.value == 1 and dut.sda_oe.value == 1, "HELD: SCL and SDA low after START"
    st = await cmd(env, stop=1)
    assert (st.held, st.bbusy) == (0, 0) and log.count("P") == 1 and released(dut)
    st = await cmd(env, start=1, stop=1)
    assert (st.held, st.bbusy, st.done) == (0, 0, 1)
    assert log.count("S") == 2 and log.count("P") == 2
    assert [k for _, k in log.events] == ["S", "P", "S", "P"]
    st = await cmd(env, start=1, write=1, stop=1, data=ADDR)
    assert (st.nack, st.held) == (0, 0)
    reads = env.mem.reads
    await cmd(env, start=1, write=1, data=ADDR)
    await cmd(env, write=1, data=0x20)
    st = await cmd(env, write=1, read=1, data=0x77)
    cover_event("write_priority")
    assert env.mem.reads == reads, "READ ran although WRITE was set"
    await cmd(env, write=1, stop=1, data=0x33)
    assert env.mem.read_mem(0x20, 1) == b"\x77" and env.mem.read_mem(0x21, 1) == b"\x33"
    await cmd(env, start=1, write=1, data=ADDR | 1)
    st = await cmd(env, read=1)
    assert await read_data(env) == 0x22 ^ 0xFF
    st = await cmd(env, read=1, stop=1)
    assert st.held == 0 and env.mem.master_acks[-2:] == [0, 0]
    cover_rd(0x23 ^ 0xFF)
    env.mem.kill()
    env.mem = Mem(dut)
    st = await cmd(env, start=1, read=1)
    assert await read_data(env) == 0xFF, "no slave answers a START + READ: SDA stays high"
    assert (st.held, st.nack) == (1, 0)
    await cmd(env, stop=1)
    await cmd(env, start=1, read=1, nack=1, stop=1)
    assert released(dut)
    await cmd(env, start=1, write=1, data=ADDR | 1)
    st = await cmd(env, read=1, nack=1)
    assert (st.held, st.bbusy) == (1, 1) and env.mem.master_acks[-1] == 1
    await cmd(env, stop=1)
    assert released(dut)


@block_test
async def test_nack(dut):
    """A slave that does not answer its address sets STAT.NACK; the command
    still ends and the master holds the bus. STOP alone ends it and leaves
    NACK set; a command with WRITE or READ clears NACK; WRITE + STOP on a
    missing slave sends the STOP after the NACK."""
    env = await start(dut)
    st = await cmd(env, start=1, write=1, data=ADDR ^ 0x10)
    assert (st.nack, st.held, st.done, st.bbusy) == (1, 1, 1, 1), st
    assert await read_data(env) == ADDR ^ 0x10
    st = await cmd(env, stop=1)
    cover_event("stop_after_nack")
    assert (st.nack, st.held, st.bbusy, st.done) == (1, 0, 0, 1), "STOP alone must keep NACK"
    st = await cmd(env, start=1, write=1, data=ADDR)
    assert st.nack == 0
    cover_event("nack_cleared_by_cmd")
    await cmd(env, stop=1)
    await cmd(env, start=1, write=1, data=0x42)
    st = await env.ral.stat.expect(nack=1)
    st = await cmd(env, read=1, nack=1, stop=1)
    assert st.nack == 0, "READ must clear NACK"
    assert await read_data(env) == 0xFF
    n = env.log_.count("P")
    st = await cmd(env, start=1, write=1, stop=1, data=0x42)
    assert (st.nack, st.held, st.bbusy) == (1, 0, 0), st
    assert env.log_.count("P") == n + 1
    assert released(dut)


@block_test
async def test_clock_stretch(dut):
    """A slave that holds SCL low after the ACK of each byte and before
    each read byte makes the bus slower but not wrong: writes and reads
    carry the right bytes, no timeout; SCL high time still starts when SCL
    is seen high."""
    env = await start(dut)
    for ns, every in ((400, 1), (5000, 9)):
        hog = cocotb.start_soon(stretcher(dut, ns, every))
        cover_stretch(ns)
        env.log_.clear()
        base = 0x30 + (ns // 400)
        data = [random.randrange(256) for _ in range(3)]
        await cmd(env, start=1, write=1, data=ADDR)
        await cmd(env, write=1, data=base)
        for i, b in enumerate(data):
            st = await cmd(env, write=1, stop=int(i == 2), data=b)
            assert st.to == 0 and st.nack == 0
        assert env.mem.read_mem(base, 3) == bytes(data)
        await cmd(env, start=1, write=1, data=ADDR)
        await cmd(env, write=1, data=base)
        await cmd(env, start=1, write=1, data=ADDR | 1)
        got = []
        for i in range(3):
            st = await cmd(env, read=1, nack=int(i == 2), stop=int(i == 2))
            got.append(await read_data(env))
            assert st.to == 0
        assert bytes(got) == bytes(data), f"stretch {ns} ns: {got}"
        edges = env.log_.scl
        lows = [b[0] - a[0] for a, b in zip(edges, edges[1:]) if a[1] == 0]
        assert max(lows) >= ns, f"the slave's {ns} ns stretch never showed on SCL"
        highs = [b[0] - a[0] for a, b in zip(edges, edges[1:]) if a[1] == 1]
        assert min(h for h in highs if h < 20_000) >= 2 * 10 * Q - 1
        hog.cancel()
        dut.rogue_scl.value = 1
        await ClockCycles(env.clk, 20)


@block_test
async def test_arbitration_lost(dut):
    """SDA low while the master releases it during a WRITE: AL and DONE are
    set, BUSY and HELD clear, both lines are released. AL clears on a write
    of 1; a new START then waits for the other master's STOP."""
    env = await start(dut)

    async def other():
        await FallingEdge(dut.i2c_scl)
        await FallingEdge(dut.i2c_scl)
        dut.rogue_sda.value = 0

    t = cocotb.start_soon(other())
    st = await cmd(env, start=1, write=1, data=0xFF)
    await t
    assert (st.al, st.done, st.busy, st.held, st.bbusy, st.to) == (1, 1, 0, 0, 1, 0), st
    assert released(dut), "lines held after arbitration loss"
    cover_event("al")
    await ClockCycles(env.clk, 100)
    assert dut.i2c_scl.value == 1
    await env.ral.stat.set(al=1)
    st = await env.ral.stat.expect(al=0, done=1)
    cover_event("al_clear_w1c")
    n = env.log_.count("S")
    await env.ral.cmd.set(start=1, write=1, data=ADDR)
    await ClockCycles(env.clk, 300)
    await env.ral.stat.expect(busy=1, bbusy=1)
    assert env.log_.count("S") == n and released(dut), "START did not wait for the other master"
    dut.rogue_sda.value = 1
    await ClockCycles(env.clk, 20)
    dut.rogue_sda.value = 0
    await ClockCycles(env.clk, 20)
    dut.rogue_sda.value = 1
    st = await env.ral.stat.wait_for(busy=0, timeout_clks=2000)
    assert (st.nack, st.held, st.al) == (0, 1, 0), st
    await cmd(env, stop=1)


@block_test
async def test_bus_busy(dut):
    """BBUSY follows START and STOP of another master. A START waits with
    BUSY = 1 and the lines released, and goes out at least four quarter
    periods after the other master's STOP. A bus left without STOP stays
    busy until a write of 1 to BBUSY, or until the timeout frees it for a
    START."""
    env = await start(dut)
    await other_start(dut)
    await env.ral.stat.expect(bbusy=1, busy=0)
    await env.ral.cmd.set(start=1, write=1, data=ADDR)
    await ClockCycles(env.clk, 200)
    await env.ral.stat.expect(busy=1, bbusy=1, held=0)
    assert released(dut) and dut.busy.value == 1
    assert env.log_.count("S") == 1, "our START went out while the bus was busy"
    cover_event("start_waits_free")
    await other_stop(dut)
    await env.ral.stat.wait_for(busy=0, timeout_clks=3000)
    st = await env.ral.stat.expect(nack=0, held=1, bbusy=1)
    kinds = [k for _, k in env.log_.events]
    assert kinds == ["S", "P", "S"], kinds
    gap = env.log_.events[2][0] - env.log_.events[1][0]
    q = 10 * Q
    assert 4 * q <= gap <= 4 * q + 600, f"bus free time before our START {gap} ns, 4 quarters {4 * q}"
    await cmd(env, stop=1)
    await env.ral.stat.expect(bbusy=0)

    env.log_.clear()
    await other_start(dut)
    dut.rogue_sda.value = 1
    await Timer(1000, "ns")
    dut.rogue_scl.value = 1
    await Timer(1000, "ns")
    await env.ral.stat.expect(bbusy=1)
    env.mem.kill()
    env.mem = Mem(dut)
    await env.ral.stat.set(bbusy=1)
    await env.ral.stat.expect(bbusy=0)
    cover_event("bbusy_clear_w1c")
    st = await cmd(env, start=1, write=1, data=ADDR)
    assert st.nack == 0 and st.bbusy == 1
    await cmd(env, stop=1)

    await other_start(dut)
    dut.rogue_sda.value = 1
    await Timer(1000, "ns")
    dut.rogue_scl.value = 1
    await Timer(1000, "ns")
    env.mem.kill()
    env.mem = Mem(dut)
    await set_ctrl(env, tout=1)
    await env.ral.stat.set(done=1)
    env.log_.clear()

    async def rise():
        await RisingEdge(dut.busy)
        return get_sim_time("ns")

    w = cocotb.start_soon(rise())
    st = await cmd(env, start=1, write=1, data=ADDR)
    waited = env.log_.events[0][0] - await w
    assert st.nack == 0 and st.bbusy == 1 and st.to == 0 and st.held == 1, st
    assert 64 * 10 * Q <= waited <= 64 * 10 * Q + 3000, \
        f"START went out {waited} ns after BUSY, TOUT 1 = {64 * 10 * Q} ns"
    cover_event("bbusy_clear_timeout")
    await cmd(env, stop=1)


@block_test
async def test_timeout(dut):
    """TOUT x 64 x (DIV + 1) clocks of SCL stuck low (or a bus that stays
    busy with SDA low) end the command: TO and DONE set, BUSY and HELD
    clear, both lines released, no START sent. TO clears on a write of 1.
    TOUT = 0 never times out. A slave stretching longer than TOUT also
    times out; afterwards a new device works."""
    env = await start(dut, tout=1)

    async def busy_time():
        await RisingEdge(dut.busy)
        t0 = get_sim_time("ns")
        await FallingEdge(dut.busy)
        return get_sim_time("ns") - t0

    for tout, div in ((1, 9), (2, 9), (3, 4)):
        await set_div(env, div)
        await set_ctrl(env, tout=tout)
        dut.rogue_scl.value = 0
        n = env.log_.count("S")
        w = cocotb.start_soon(busy_time())
        st = await cmd(env, start=1, write=1, data=ADDR)
        dt = await w
        want = tout * 64 * (div + 1) * Q
        assert want <= dt <= want + 12 * (div + 1) * Q, f"TOUT {tout} DIV {div}: {dt} ns, want {want}"
        assert (st.to, st.done, st.busy, st.held) == (1, 1, 0, 0), st
        assert released(dut) and env.log_.count("S") == n, "a START went out with SCL stuck low"
        cover_event("to_start_wait")
        await env.ral.stat.set(to=1)
        await env.ral.stat.expect(to=0)
        cover_event("to_clear_w1c")
        dut.rogue_scl.value = 1
        await ClockCycles(env.clk, 50)
    await set_div(env, 9)
    await set_ctrl(env, tout=1)

    dut.rogue_sda.value = 0
    await ClockCycles(env.clk, 50)
    await env.ral.stat.expect(bbusy=1)
    st = await cmd(env, start=1, write=1, data=ADDR)
    assert (st.to, st.done, st.held, st.bbusy) == (1, 1, 0, 1), "SDA stuck low must time out, BBUSY stays"
    assert released(dut)
    cover_event("to_sda_stuck")
    dut.rogue_sda.value = 1
    await ClockCycles(env.clk, 50)
    await env.ral.stat.set(to=1, bbusy=1)
    await env.ral.stat.expect(to=0, bbusy=0)

    async def hog():
        for _ in range(9):
            await FallingEdge(dut.i2c_scl)
        dut.rogue_scl.value = 0

    cocotb.start_soon(hog())
    st = await cmd(env, start=1, write=1, data=ADDR)
    assert (st.to, st.done, st.busy, st.held) == (1, 1, 0, 0), st
    assert released(dut)
    cover_event("to_stretch")
    dut.rogue_scl.value = 1
    await ClockCycles(env.clk, 50)
    await env.ral.stat.set(to=1, bbusy=1)
    env.mem.kill()
    env.mem = Mem(dut)
    await cmd(env, start=1, write=1, data=ADDR)
    await cmd(env, write=1, stop=1, data=0x5C)
    st = await env.ral.stat.expect(to=0, nack=0, held=0)
    cover_event("recover_after_to")

    await set_ctrl(env, tout=0)
    hog = cocotb.start_soon(stretcher(dut, 40_000, 9))
    cover_stretch(40_000)
    await cmd(env, start=1, write=1, data=ADDR)
    st = await cmd(env, write=1, stop=1, data=0x50)
    assert st.to == 0 and st.nack == 0
    cover_event("tout_off_long_stretch")
    await set_ctrl(env, tout=1)
    await cmd(env, start=1, write=1, data=ADDR)
    st = await cmd(env, write=1, stop=1, data=0x50)
    assert st.to == 1, "a 40 us stretch must exceed TOUT = 1 (12.8 us)"
    assert released(dut)
    hog.cancel()
    dut.rogue_scl.value = 1


@block_test
async def test_interrupt(dut):
    """irq = CTRL.IE and STAT.DONE: set when a command ends, cleared by a
    write of 1 to DONE or by starting a command; DONE shows without IE; a
    write of 0 leaves DONE."""
    env = await start(dut)
    await cmd(env, start=1, write=1, data=ADDR)
    await env.ral.stat.expect(done=1)
    assert dut.irq.value == 0
    cover_event("done_no_ie")
    await env.ral.stat.set(done=1)
    await set_ctrl(env, tout=0xA0, ie=1)
    await ClockCycles(env.clk, 2)
    assert dut.irq.value == 0
    await env.ral.cmd.set(write=1, data=0x00)
    await env.ral.stat.expect(busy=1, done=0)
    assert dut.irq.value == 0
    await with_timeout(RisingEdge(dut.irq), 2000 * Q, "ns")
    assert dut.busy.value == 0, "irq before the command ended"
    cover_event("irq")
    await env.ral.stat.set(done=0)
    await env.ral.stat.expect(done=1)
    assert dut.irq.value == 1
    await env.ral.stat.set(done=1)
    await ClockCycles(env.clk, 2)
    assert dut.irq.value == 0
    cover_event("irq_clear_w1c")
    await env.ral.cmd.set(write=1, data=0x01)
    await env.ral.stat.wait_for(busy=0)
    assert dut.irq.value == 1
    await env.ral.cmd.set(write=1, data=0x02)
    await env.ral.stat.expect(busy=1)
    assert dut.irq.value == 0
    cover_event("irq_clear_start")
    await env.ral.stat.wait_for(busy=0)
    await set_ctrl(env, tout=0xA0, ie=0)
    await ClockCycles(env.clk, 2)
    assert dut.irq.value == 0
    await env.ral.stat.expect(done=1)
    await cmd(env, stop=1)


@block_test
async def test_register_access(dut):
    """CTRL, DIV and DATA access: bits [31:16] read 0 and are ignored;
    byte lanes change only their bytes (a CMD write with only byte 0 reuses
    the old command bits, with only byte 1 the old data byte); offsets
    0x10-0xFFF read 0 and ignore writes; STAT.BUSY, NACK and HELD ignore
    writes."""
    env = await start(dut, div=None)
    await env.bus.write(0x0C, 0xFFFF_FF05)
    assert await env.bus.read(0x0C) == 0x05
    await env.bus.write(0x0C, 0x0000_AA00, sel=0b0010)
    assert await env.bus.read(0x0C) == 0x05
    assert await env.bus.read(0x0C, sel=0b0001) & 0xFF == 0x05
    assert await env.bus.read(0x0C, sel=0b0011) & 0xFFFF == 0x05
    await env.bus.write(0x0C, 0x0000_0005, sel=0b0011)
    await env.bus.write(0x08, 0xFFFF_0001, sel=0b1111)
    assert await env.bus.read(0x08) == 0x0001
    await env.bus.write(0x08, 0x0000_3300, sel=0b0010)
    assert await env.bus.read(0x08) == 0x3301
    await env.bus.write(0x08, 0x0000_0000, sel=0b0001)
    assert await env.bus.read(0x08) == 0x3300
    await env.bus.write(0x08, 0xAAAA_0001, sel=0b1100)
    assert await env.bus.read(0x08) == 0x3300
    await env.ral.ctrl.set(tout=0xA0)
    await env.ral.div.set(div=9)
    for off in (0x10, 0x14, 0x40, 0x100, 0xFFC):
        assert await env.bus.read(off) == 0, f"offset {off:#x} reads nonzero"
        await env.bus.write(off, 0xFFFF_FFFF)
    cover_event("hole_read")
    cover_event("hole_write")
    await env.ral.ctrl.expect(0xA000)
    await env.ral.div.expect(9)
    await env.ral.stat.expect(0)

    await cmd(env, start=1, write=1, data=ADDR)
    await cmd(env, write=1, data=0x40)
    await env.ral.stat.set(0xFFFF_FFFF & ~0x4C)
    await env.ral.stat.expect(held=1, bbusy=1, done=1, nack=0)
    cover_event("stat_ro_ignored")
    await env.bus.write(0x00, 0x0000_0011, sel=0b0001)
    await env.ral.stat.wait_for(busy=0)
    assert await read_data(env) == 0x11
    cover_event("lane_cmd_flags")
    await env.bus.write(0x00, 0x0000_0A00, sel=0b0010)
    await env.ral.stat.wait_for(busy=0)
    st = await env.ral.stat.expect(held=0, bbusy=0, nack=0)
    assert env.mem.read_mem(0x40, 2) == bytes([0x11, 0x11]), env.mem.read_mem(0x40, 2)
    cover_event("lane_cmd_data")


@block_test
async def test_write_while_busy(dut):
    """The master takes a CMD write only while BUSY = 0; a write of the
    whole register during a command is lost: the running command is not
    restarted and a STOP in the lost write is not sent."""
    env = await start(dut, div=0x20)
    await env.ral.cmd.set(start=1, write=1, data=ADDR)
    await env.ral.stat.expect(busy=1)
    await env.ral.cmd.set(stop=1, write=1, data=0x00)
    cover_event("write_while_busy_lost")
    await env.ral.stat.wait_for(busy=0, timeout_clks=100_000)
    await env.ral.stat.expect(held=1, nack=0)
    assert env.log_.count("S") == 1 and env.log_.count("P") == 0
    await cmd(env, stop=1)


@block_test(expect_fail=True)
async def test_write_while_busy_byte1(dut):
    """The same rule for a write that selects only byte 1 (the command
    bits): during a command it is lost. RTL: dat_ok is only refreshed by a
    write that selects byte 0 (src/i2c/i2c.sv, `dat_ok <= !busy`), so a
    byte-1 write sees the stale value from the last idle write, and the
    start strobe has no BUSY term; the write is taken and its STOP is
    appended to the running command."""
    env = await start(dut, div=0x20)
    await env.ral.cmd.set(write=1, data=0x00)
    await env.ral.stat.expect(busy=1)
    await env.bus.write(0x00, 0x0000_0800, sel=0b0010)
    await env.ral.stat.wait_for(busy=0, timeout_clks=100_000)
    await env.ral.stat.expect(held=0)
    assert env.log_.count("P") == 0, "a byte-1 write during a command was taken"


@block_test(expect_fail=True)
async def test_byte1_write_after_lost_write(dut):
    """A write that selects only byte 1, made while the master is idle, is
    taken even if the last CMD write was lost because the master was busy.
    RTL: dat_ok keeps the 0 that the lost write left (src/i2c/i2c.sv), so
    the idle byte-1 write is dropped."""
    env = await start(dut, div=0x20)
    await env.ral.cmd.set(start=1, write=1, data=ADDR)
    await env.ral.stat.expect(busy=1)
    await env.ral.cmd.set(write=1, data=0x00)
    await env.ral.stat.wait_for(busy=0, timeout_clks=100_000)
    await env.ral.stat.expect(held=1)
    await env.bus.write(0x00, 0x0000_0800, sel=0b0010)
    await env.ral.stat.wait_for(busy=0, timeout_clks=100_000)
    await env.ral.stat.expect(held=0)
    assert env.log_.count("P") == 1, "an idle byte-1 write was dropped"


@block_test
async def test_reset_during_transfer(dut):
    """A reset in the middle of a command releases both lines and returns
    every register to its reset value."""
    env = await start(dut, div=9)
    await set_ctrl(env, tout=5, ie=1)
    await env.ral.cmd.set(start=1, write=1, data=ADDR)
    await ClockCycles(env.clk, 120)
    assert dut.busy.value == 1 and (dut.scl_oe.value or dut.sda_oe.value)
    env.mem.kill()
    await env.reset()
    assert released(dut) and dut.busy.value == 0 and dut.irq.value == 0
    await env.ral.stat.expect(0)
    await env.ral.ctrl.expect(0xA000)
    await env.ral.div.expect(0x7C)
    cover_event("reset_mid_transfer")
