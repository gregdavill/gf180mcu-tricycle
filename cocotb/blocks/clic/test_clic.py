# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge
from cocotb.utils import get_sim_time
from cocotb_coverage.coverage import CoverCross, CoverPoint

import ral_tests
from env import PERIOD_NS, block_test, setup
from irq_serial import IrqSerial

NONE = 0xFFFF_FFFF
ALL = 0xFFFF_FFFF


def clocks_now():
    return get_sim_time("ns") / PERIOD_NS


def cls(i):
    return "src0" if i == 0 else "src1" if i == 1 else "src31" if i == 31 else \
        "low" if i < 16 else "high"


@CoverPoint("clic.func.target", xf=lambda t, op: t, bins=[
    "src_n", "src_0", "ie", "ip", "next", "swi", "unmapped", "alias"])
@CoverPoint("clic.func.target_op", xf=lambda t, op: op, bins=["rd", "wr"])
@CoverCross("clic.func.target_x_op", items=["clic.func.target", "clic.func.target_op"])
def cover_target(t, op):
    pass


@CoverPoint("clic.func.phase", bins=[0, 1, 2, 3, 4, 5, 6, 7])
def cover_phase(p):
    pass


@CoverPoint("clic.func.next_result", xf=lambda v: "none" if v == NONE else cls(v),
            bins=["none", "src0", "src1", "low", "high", "src31"])
def cover_next(v):
    pass


@CoverPoint("clic.func.pending", xf=lambda n, e: "0" if n == 0 else "1" if n == 1 else
            "2" if n == 2 else "many", bins=["0", "1", "2", "many"])
@CoverPoint("clic.func.enabled_pending", xf=lambda n, e: "0" if e == 0 else "1" if e == 1 else
            "2" if e == 2 else "many", bins=["0", "1", "2", "many"])
@CoverCross("clic.func.pend_x_enpend", items=["clic.func.pending", "clic.func.enabled_pending"],
            ign_bins=[("0", "1"), ("0", "2"), ("0", "many"), ("1", "2"), ("1", "many"),
                      ("2", "many")])
def cover_mix(n, e):
    pass


@CoverPoint("clic.func.ie_sel", bins=list(range(1, 16)))
def cover_ie_sel(s):
    pass


@CoverPoint("clic.func.src_wr_lane", bins=["lane0", "lane1", "lane2", "lane3", "lanes01",
                                           "lanes0123"])
def cover_src_lane(s):
    pass


@CoverPoint("clic.func.swi_path", bins=["swi_set", "swi_clear", "src0_set", "src0_clear",
                                        "src0_other_lane", "swi_other_lane", "swi_hi_bits"])
def cover_swi(p):
    pass


@CoverPoint("clic.func.line_latency", bins=["rise_33_48", "rise_49_64", "fall_33_48", "fall_49_64"])
def cover_latency(p):
    pass


@CoverPoint("clic.func.access_clks", bins=["unmapped_fast", "rotation_1", "rotation_2"])
def cover_access_time(p):
    pass


@CoverPoint("clic.func.event", bins=[
    "line_rise", "line_fall", "line_stays_after_clear", "next_fresh_after_clear",
    "next_fresh_after_raise", "handler_loop", "source0_serial_ignored", "reset_clears",
    "ie_ring_wrap", "bit_bash_ie", "next_31_not_none", "sources_pend_not_enabled",
    "line_changes_at_rotation_end", "swi_wins_over_ser"])
def cover_event(e):
    pass


class Line:
    """Records every change of irq_o and checks that it only changes in the
    first clock of a rotation (the line is registered at the last index)."""

    def __init__(self, env):
        self.env = env
        self.value = int(env.dut.irq_o.value)
        self.changes = []
        self.task = cocotb.start_soon(self.run())

    async def run(self):
        d = self.env.dut
        while True:
            await FallingEdge(d.clk)
            v = int(d.irq_o.value)
            if v != self.value:
                self.changes.append((clocks_now(), v, self.env.irq.index))
                self.value = v
                assert self.env.irq.index == 0, f"irq_o changed at rotation index {self.env.irq.index}"
                cover_event("line_changes_at_rotation_end")


async def start(dut):
    dut.irq_ser.value = 0
    dut.irq_sof.value = 0
    env = await setup(dut, "clic", reset=False)
    env.irq = IrqSerial(dut.irq_ser, dut.irq_sof, dut.clk, dut.rst_n)
    await env.reset()
    env.ie = 0
    env.swi = 0
    env.line = Line(env)
    return env


async def jitter(env):
    await ClockCycles(env.clk, random.randrange(32))
    cover_phase(env.irq.index // 4)


def model_next(sources, ie, swi):
    pend = (sources & ~1) | swi
    en = pend & ie
    return NONE if en == 0 else en.bit_length() - 1


def pending(env):
    return (env.irq.sources & ~1) | env.swi


async def set_ie(env, v, sel=0xF):
    if sel == 0xF:
        await env.ral.ie.set(ie=v)
    else:
        await env.bus.write(0x80, v, sel=sel)
    cover_target("ie", "wr")
    for b in range(4):
        if sel >> b & 1:
            env.ie = (env.ie & ~(0xFF << 8 * b)) | (v & (0xFF << 8 * b))


async def read_next(env):
    await jitter(env)
    v = int(await env.ral.next.get())
    cover_target("next", "rd")
    cover_next(v)
    return v


async def check_next(env, what=""):
    exp = model_next(env.irq.sources, env.ie, env.swi)
    got = await read_next(env)
    assert got == exp, f"{what}: NEXT {got:#x}, expected {exp:#x} (sources {env.irq.sources:#x}," \
        f" ie {env.ie:#x}, swi {env.swi})"
    p = bin(pending(env)).count("1")
    e = bin(pending(env) & env.ie).count("1")
    cover_mix(p, e)
    return got


async def read_ip(env):
    await jitter(env)
    v = int(await env.ral.ip.get())
    cover_target("ip", "rd")
    return v


async def read_ie(env):
    await jitter(env)
    v = int(await env.ral.ie.get())
    cover_target("ie", "rd")
    return v


async def read_src(env, i):
    await jitter(env)
    v = int(await env.ral.src[i].get())
    cover_target("src_0" if i == 0 else "src_n", "rd")
    return v


async def set_swi(env, v):
    await env.ral.swi.set(swi=v & 1)
    cover_target("swi", "wr")
    env.swi = v & 1
    cover_swi("swi_set" if v & 1 else "swi_clear")


async def expect_swi(env, v):
    got = int(await env.ral.swi.get())
    cover_target("swi", "rd")
    assert got == v, f"SWI {got:#x}, expected {v}"


async def line_is(env, v, clks=70):
    for _ in range(clks):
        if int(env.dut.irq_o.value) == v:
            return True
        await FallingEdge(env.clk)
    return int(env.dut.irq_o.value) == v


@block_test
async def test_reset_values(dut):
    """After reset every source is disabled and not pending, the line is low,
    NEXT is NONE, SWI is 0, and the SRC bytes show attr 0xC0 and ctl 0xFF."""
    env = await start(dut)
    checked = await ral_tests.check_reset(env.ral)
    assert "clic.next" in checked and "clic.ie" in checked and "clic.src[31]" in checked
    assert dut.irq_o.value == 0
    assert await env.bus.read(0x88) == NONE
    assert await env.bus.read(0x8C) == 0


@block_test
async def test_bit_bash(dut):
    """The enable bits hold walking-one and pattern values through IE and
    through SRC[i] bit 8 (bit_bash skips them: the hardware reads them), and
    the pending bits are never changed by those writes."""
    env = await start(dut)
    bashed = await ral_tests.bit_bash(env.ral)
    assert bashed == [], bashed
    pats = [0, ALL, 0x5555_5555, 0xAAAA_AAAA] + [1 << i for i in range(32)]
    for v in pats:
        await set_ie(env, v)
        got = await read_ie(env)
        assert got == v, f"IE {v:#x} read back {got:#x}"
        await env.ral.ip.expect(0)
    cover_event("bit_bash_ie")
    await set_ie(env, 0)
    for i in range(32):
        await env.ral.src[i].set(ie=1)
        cover_target("src_0" if i == 0 else "src_n", "wr")
        got = await read_ie(env)
        assert got == 1 << i, f"SRC[{i}].ie set, IE = {got:#x}"
        v = await read_src(env, i)
        assert (v >> 8) & 1 == 1
        await env.ral.src[i].set(ie=0)
        assert await read_ie(env) == 0
    for i in range(3, 32, 4):
        await env.bus.write(4 * i, 0x100, sel=0b0010)
        cover_src_lane("lane1")
        assert await read_ie(env) == 1 << i
        await env.bus.write(4 * i, 0x000, sel=0b0010)
        assert await read_ie(env) == 0
    env.ie = 0


@block_test
async def test_src_view(dut):
    """SRC[i] shows pending in bit 0, enable in bit 8, attr 0xC0 and ctl 0xFF
    for every source, in every state; writes of the read-only bytes, of
    lanes 2-3 and of the pending bit of sources 1-31 change nothing."""
    env = await start(dut)
    env.irq.sources = random.getrandbits(32) & ~1
    await set_ie(env, 0xA5A5_C33C)
    await env.irq.rotations(2)
    for i in range(32):
        v = await read_src(env, i)
        want_ip = (env.irq.sources >> i) & 1 if i else 0
        assert v == 0xFFC0_0000 | ((env.ie >> i) & 1) << 8 | want_ip, f"SRC[{i}] = {v:#010x}"
    ie_before = env.ie
    for i in (1, 2, 17, 31):
        await env.bus.write(4 * i, 0xFFFF_FEFE, sel=0b1101)
        cover_src_lane("lane2")
        await env.bus.write(4 * i, 0xFFFF_FEFE, sel=0b1000)
        cover_src_lane("lane3")
        await env.bus.write(4 * i, 0xFFFF_FFFF & ~0x100, sel=0b0001)
        cover_src_lane("lane0")
        cover_target("src_n", "wr")
    assert await read_ie(env) == ie_before
    for i in (1, 17, 31):
        v = await read_src(env, i)
        assert v >> 16 == 0xFFC0 and (v >> 8 & 1) == (ie_before >> i & 1)
    await env.bus.write(8, 0xFFFF_FFFF, sel=0b0011)
    cover_src_lane("lanes01")
    assert (await read_ie(env)) & 4 == 4
    await env.bus.write(8, 0x0, sel=0b1111)
    cover_src_lane("lanes0123")
    assert (await read_ie(env)) & 4 == 0
    env.ie = ie_before & ~4
    await env.ral.ip.expect(ip=(env.irq.sources & ~1))
    assert await read_ie(env) == env.ie
    await set_ie(env, ALL)
    await set_swi(env, 1)
    env.irq.sources = ALL
    await env.irq.rotations(2)
    for i in range(32):
        v = await read_src(env, i)
        assert v == 0xFFC0_0101, f"SRC[{i}] = {v:#010x}"


@block_test
async def test_ie_byte_lanes(dut):
    """An IE write changes only the bytes selected by sel, for every sel, and
    the SRC[i] bit 8 view follows."""
    env = await start(dut)
    for sel in range(1, 16):
        before = env.ie
        v = random.getrandbits(32)
        await set_ie(env, v, sel)
        cover_ie_sel(sel)
        got = await read_ie(env)
        assert got == env.ie, f"sel {sel:#x}: IE {got:#x}, expected {env.ie:#x}"
        assert got != before or v == before
    await set_ie(env, ALL)
    await set_ie(env, 0, 0b0100)
    assert await read_ie(env) == 0xFF00_FFFF
    for i in (0, 15, 16, 23, 24, 31):
        v = await read_src(env, i)
        assert (v >> 8 & 1) == (env.ie >> i & 1), f"SRC[{i}]"
    assert await env.bus.read(0x80, sel=0b0001) & 0xFF == env.ie & 0xFF
    assert await env.bus.read(0x80, sel=0b0011) & 0xFFFF == env.ie & 0xFFFF
    cover_event("ie_ring_wrap")


@block_test
async def test_ip_view(dut):
    """IP shows every source as it is on the serial line (bit 0 is the SWI,
    the serial source 0 is ignored), before the enables, and ignores
    writes."""
    env = await start(dut)
    for v in [0, ALL & ~1, 0x5555_5554, 0xAAAA_AAAA, 1 << 31, 1 << 1] + \
            [random.getrandbits(32) for _ in range(6)]:
        env.irq.sources = v
        await env.irq.rotations(2)
        got = await read_ip(env)
        assert got == (v & ~1) | env.swi, f"IP {got:#x} for sources {v:#x}"
        if v & 1:
            cover_event("source0_serial_ignored")
        await env.bus.write(0x84, ALL)
        cover_target("ip", "wr")
        assert await read_ip(env) == got
        assert await read_ie(env) == 0
        cover_event("sources_pend_not_enabled")
    await set_swi(env, 1)
    env.irq.sources = 0
    await env.irq.rotations(2)
    assert await read_ip(env) == 1
    env.irq.sources = ALL
    await env.irq.rotations(2)
    assert await read_ip(env) == ALL
    cover_event("swi_wins_over_ser")
    await set_swi(env, 0)
    assert await read_ip(env) == ALL & ~1
    for i in range(32):
        v = await read_src(env, i)
        assert (v & 1) == (1 if i else 0)


@block_test
async def test_next_priority(dut):
    """NEXT is the highest-numbered source that is both pending and enabled,
    NONE (0xFFFF_FFFF) when there is none, and source 31 (0x1F) is not
    confused with NONE; sources that are only pending or only enabled are
    ignored."""
    env = await start(dut)
    await check_next(env, "idle")
    await set_ie(env, ALL)
    await check_next(env, "enabled, nothing pending")
    for i in range(32):
        if i == 0:
            await set_swi(env, 1)
        else:
            env.irq.raise_(i)
        got = await check_next(env, f"source {i}")
        assert got == i
        if i == 31:
            cover_event("next_31_not_none")
        if i == 0:
            await set_swi(env, 0)
            cover_swi("swi_clear")
        else:
            env.irq.clear(i)
    await set_ie(env, 0)
    env.irq.sources = 0x5555_5554
    await check_next(env, "pending, none enabled")
    for _ in range(40):
        env.irq.sources = random.getrandbits(32) & ~1
        mask = random.getrandbits(32) if random.random() < 0.7 else random.getrandbits(32) & \
            random.getrandbits(32) & random.getrandbits(32)
        await set_ie(env, mask)
        if random.random() < 0.3:
            await set_swi(env, random.getrandbits(1))
        await check_next(env, "random")
    await set_swi(env, 0)
    await set_ie(env, 0)
    env.irq.sources = 1 << 5
    await check_next(env, "one pending, none enabled")
    env.irq.sources = (1 << 5) | (1 << 9)
    await check_next(env, "two pending, none enabled")
    await set_ie(env, (1 << 5) | (1 << 9))
    assert await check_next(env, "two enabled") == 9
    env.irq.sources = 0b1001_0000_0010
    await set_ie(env, 0b0100_0001_0100)
    assert await check_next(env, "disjoint") == NONE
    await set_ie(env, 0b0100_0001_0110)
    assert await check_next(env, "overlap") == 1
    await set_ie(env, 0b1100_0001_0110)
    assert await check_next(env, "overlap 2") == 11
    await set_ie(env, 0b1100_0001_0110 | 1 << 31)
    env.irq.raise_(31, 30)
    assert await check_next(env, "top") == 31
    env.irq.clear(31)
    assert await check_next(env, "top 2") == 11


@block_test
async def test_irq_line(dut):
    """irq_o is 1 while any source is pending and enabled, rises within 64
    clocks of the source, falls within 64 clocks of its clear, changes only
    at a rotation boundary, and follows the enables."""
    env = await start(dut)
    assert dut.irq_o.value == 0
    await set_ie(env, 1 << 7)
    for phase in (28, 4, 12, 22):
        await env.irq.until_index(phase)
        t0 = clocks_now()
        env.irq.raise_(7)
        assert await line_is(env, 1)
        lat = clocks_now() - t0
        assert 33 <= lat <= 64, lat
        cover_latency("rise_33_48" if lat <= 48 else "rise_49_64")
        cover_event("line_rise")
        await ClockCycles(env.clk, 100)
        assert dut.irq_o.value == 1
        await env.irq.until_index(phase + 3)
        t0 = clocks_now()
        env.irq.clear(7)
        assert await line_is(env, 0)
        lat = clocks_now() - t0
        assert 33 <= lat <= 64, lat
        cover_latency("fall_33_48" if lat <= 48 else "fall_49_64")
        cover_event("line_fall")
        await ClockCycles(env.clk, random.randrange(40))
    env.irq.raise_(7)
    await line_is(env, 1)
    await set_ie(env, 0)
    assert await line_is(env, 0), "disabling the source drops the line"
    await set_ie(env, 1 << 7)
    assert await line_is(env, 1), "enabling a pending source raises the line"
    env.irq.clear(7)
    env.irq.raise_(8, 9)
    await ClockCycles(env.clk, 200)
    assert dut.irq_o.value == 0, "pending but not enabled"
    await set_ie(env, 1 << 9)
    assert await line_is(env, 1)
    env.irq.clear(9)
    await set_ie(env, ALL)
    await ClockCycles(env.clk, 100)
    assert dut.irq_o.value == 1, "source 8 still pending"
    assert len(env.line.changes) >= 8


@block_test
async def test_next_fresh(dut):
    """A NEXT read is current: after a source clears it reads NONE even when
    the line is still high, and leaves the line low; after a source rises it
    already reads it."""
    env = await start(dut)
    await set_ie(env, ALL)
    for src in (5, 31, 17):
        env.irq.raise_(src)
        got = await read_next(env)
        assert got == src
        cover_event("next_fresh_after_raise")
        assert await line_is(env, 1)
        env.irq.clear(src)
        high = dut.irq_o.value == 1
        got = await read_next(env)
        assert got == NONE, f"NEXT {got:#x} after the source cleared"
        cover_event("next_fresh_after_clear")
        if high:
            cover_event("line_stays_after_clear")
        assert dut.irq_o.value == 0, "the line is fresh after the NEXT read"
        await ClockCycles(env.clk, random.randrange(40))


@block_test
async def test_handler_loop(dut):
    """The interrupt handler flow: several sources pending, read NEXT, clear
    the source, repeat until NEXT reads NONE; they come highest first and
    the line is low at the end."""
    env = await start(dut)
    srcs = [3, 12, 13, 21, 28]
    await set_ie(env, ALL)
    env.irq.raise_(*srcs)
    await set_swi(env, 1)
    assert await line_is(env, 1)
    order = []
    for _ in range(10):
        n = await read_next(env)
        if n == NONE:
            break
        order.append(n)
        if n == 0:
            await set_swi(env, 0)
        else:
            env.irq.clear(n)
    assert order == sorted(srcs, reverse=True) + [0], order
    cover_event("handler_loop")
    assert dut.irq_o.value == 0
    assert await read_next(env) == NONE


@block_test
async def test_swi(dut):
    """SWI is source 0: the SWI register and SRC[0] byte lane 0 write the same
    bit, it shows in IP bit 0, raises the line only with IE bit 0 and NEXT = 0;
    other lanes and bits do not change it."""
    env = await start(dut)
    await expect_swi(env, 0)
    await env.ral.swi.set(swi=1)
    cover_target("swi", "wr")
    cover_swi("swi_set")
    env.swi = 1
    await expect_swi(env, 1)
    assert (await read_src(env, 0)) & 1 == 1
    assert await read_ip(env) == 1
    await ClockCycles(env.clk, 100)
    assert dut.irq_o.value == 0, "SWI is not enabled"
    await set_ie(env, 1)
    assert await line_is(env, 1)
    assert await check_next(env, "swi") == 0
    await env.bus.write(0x8C, 0xFFFF_FFFE)
    cover_swi("swi_hi_bits")
    cover_target("swi", "wr")
    await expect_swi(env, 0)
    await env.bus.write(0x8C, 0xFFFF_FFFF)
    await expect_swi(env, 1)
    await env.bus.write(0x8C, 0, sel=0b1110)
    cover_swi("swi_other_lane")
    await expect_swi(env, 1)
    await env.bus.write(0x00, 0, sel=0b1100)
    cover_swi("src0_other_lane")
    cover_target("src_0", "wr")
    await expect_swi(env, 1)
    await env.bus.write(0x00, 0, sel=0b0001)
    cover_swi("src0_clear")
    cover_target("src_0", "wr")
    env.swi = 0
    await expect_swi(env, 0)
    assert await line_is(env, 0)
    assert await check_next(env, "swi cleared") == NONE
    await env.bus.write(0x00, 1, sel=0b0001)
    cover_swi("src0_set")
    env.swi = 1
    await expect_swi(env, 1)
    assert (await read_src(env, 0)) == 0xFFC0_0101
    assert await check_next(env, "set via SRC[0]") == 0
    await env.bus.write(0x00, 0x0100, sel=0b0011)
    env.swi = 0
    await expect_swi(env, 0)
    assert (await read_src(env, 0)) == 0xFFC0_0100
    await env.ral.swi.set(swi=1)
    env.swi = 1
    await env.bus.write(0x00, 0, sel=0b0010)
    await expect_swi(env, 1)
    assert await read_ie(env) == 0, "writing 0 to SRC[0] lane 1 clears IE bit 0"
    env.ie = 0
    await env.ral.swi.set(swi=0)
    env.swi = 0


@block_test
async def test_unmapped_alias(dut):
    """Offsets 0x90-0xFF read 0 and ignore writes, and end at once without
    waiting for the rotation; the 256-byte block repeats every 0x100 in the
    window."""
    env = await start(dut)
    await set_ie(env, 0x0000_00F0)
    env.irq.raise_(6, 20)
    await ClockCycles(env.clk, 80)
    for off in (0x90, 0x94, 0xA0, 0xC8, 0xFC):
        t0 = clocks_now()
        await env.bus.write(off, ALL)
        cover_target("unmapped", "wr")
        assert await env.bus.read(off) == 0, f"offset {off:#x}"
        cover_target("unmapped", "rd")
        dt = clocks_now() - t0
        assert dt < 140, dt
        cover_access_time("unmapped_fast")
    assert await read_ie(env) == 0xF0
    assert await env.bus.read(0x188) == 6
    cover_target("alias", "rd")
    assert await env.bus.read(0xF88) == 6
    assert await env.bus.read(0x280) == 0xF0
    assert await env.bus.read(0x394) == 0
    await env.bus.write(0x58C, 1)
    cover_target("alias", "wr")
    assert await env.bus.read(0x8C) == 1
    env.swi = 1
    await env.bus.write(0x88C, 0)
    env.swi = 0
    assert await env.bus.read(0x8C) == 0
    await env.bus.write(0x88, 0)
    cover_target("next", "wr")
    assert await read_next(env) == 6
    assert await env.bus.read(0x110) == 0xFFC0_0100


@block_test
async def test_access_time(dut):
    """A SRC, IE, IP or NEXT access waits for the rotation: at most two
    rotations (64 clocks) more than a SWI access, whatever the phase it
    starts at; a SWI or unmapped access does not wait."""
    env = await start(dut)
    env.irq.raise_(9)
    await env.irq.rotations(2)
    t0 = clocks_now()
    await env.bus.read(0x8C)
    base = clocks_now() - t0
    worst = {}
    for name, addr in (("src", 0x20), ("ie", 0x80), ("ip", 0x84), ("next", 0x88)):
        worst[name] = 0
        for phase in range(0, 32, 3):
            await env.irq.until_index(phase)
            t0 = clocks_now()
            await env.bus.read(addr)
            dt = clocks_now() - t0
            worst[name] = max(worst[name], dt)
            assert dt - base <= 64 + 4, f"{name} at phase {phase}: {dt - base} extra clocks"
        cover_access_time("rotation_2" if worst[name] - base > 32 else "rotation_1")
        assert worst[name] - base > 20, f"{name} never waited"
    assert base < 120, base


@block_test
async def test_reset_clears(dut):
    """A reset clears the enables, the SWI, the pending state and the line;
    sources that are still high do not raise the line until they are enabled
    again."""
    env = await start(dut)
    env.irq.raise_(4, 22)
    await set_ie(env, ALL)
    await set_swi(env, 1)
    assert await line_is(env, 1)
    await env.reset()
    env.ie = 0
    env.swi = 0
    assert dut.irq_o.value == 0
    await env.irq.rotations(3)
    assert dut.irq_o.value == 0
    assert await read_ie(env) == 0
    await expect_swi(env, 0)
    assert await read_next(env) == NONE
    assert await read_ip(env) == (1 << 4 | 1 << 22)
    await set_ie(env, 1 << 22)
    assert await line_is(env, 1)
    assert await check_next(env, "after reset") == 22
    cover_event("reset_clears")
