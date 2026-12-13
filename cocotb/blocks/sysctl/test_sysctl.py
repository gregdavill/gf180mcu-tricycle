# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge, with_timeout
from cocotb.utils import get_sim_time
from cocotb_coverage.coverage import CoverCross, CoverPoint

import ral_tests
from env import PERIOD_NS, block_test, setup

TICK = 1 << 8
KEY = 0x5A
KICK = 0xA5C3


@CoverPoint("sysctl.func.run_op", xf=lambda op, v: op, bins=["run", "run_set", "run_clr"])
@CoverPoint("sysctl.func.run_req", xf=lambda op, v: v, bins=list(range(8)))
@CoverCross("sysctl.func.run_op_x_req", items=["sysctl.func.run_op", "sysctl.func.run_req"])
def cover_run(op, v):
    pass


@CoverPoint("sysctl.func.run_result", bins=["plain", "guard_forced", "no_change", "lane_ignored",
                                            "atomic_multi"])
def cover_run_result(r):
    pass


@CoverPoint("sysctl.func.held", bins=list(range(8)))
def cover_held(v):
    pass


@CoverPoint("sysctl.func.key", bins=["good", "wrong_bit0", "wrong_bit3", "wrong_bit7", "zero"])
def cover_key(k):
    pass


@CoverPoint("sysctl.func.kick", bins=["good", "good_high_bits", "bad_enabled", "bad_disabled",
                                      "bad_one_bit", "bad_zero"])
def cover_kick(k):
    pass


@CoverPoint("sysctl.func.load", xf=lambda v: "zero" if v == 0 else "one" if v == 1 else
            "even" if v % 2 == 0 else "odd", bins=["zero", "one", "even", "odd"])
def cover_load(v):
    pass


@CoverPoint("sysctl.func.rst_src", bins=["pad", "wdt", "ndm"])
def cover_rst(s):
    pass


@CoverPoint("sysctl.func.wdt_event", bins=[
    "count_down", "stat_snapshot", "reload_kick", "reload_ctrl", "expire", "bad_kick_reset", "irq_early",
    "irq_cleared_by_kick", "irq_masked", "halt_pause", "lock_blocks_ctrl", "lock_blocks_load",
    "lock_kick_ok", "stop", "load_zero", "pulse_16", "boot_set", "boot_cleared_by_reset",
    "cause_w1c", "cause_survives_reset", "unmapped", "lane_ignore", "stat_write_ignored"])
def cover_wdt(e):
    pass


async def start(dut):
    dut.core_held.value = 0
    dut.halted.value = 0
    dut.ndmreset.value = 0
    env = await setup(dut, "sysctl", reset=False)
    await env.reset()
    await ClockCycles(env.clk, 6)
    return env


async def set_ctrl(env, en=0, lock=0, irq_en=0, key=KEY):
    await env.ral.wdt_ctrl.set(en=en, lock=lock, irq_en=irq_en, key=key)


async def set_load(env, v):
    await env.ral.wdt_load.set(load=v)
    cover_load(v)


async def read_cnt(env):
    """WDT_STAT is snapshotted when the request arrives, so one read is a
    value the counter held."""
    return (await env.ral.wdt_stat.get()).count


async def run_val(env):
    return int(await env.ral.run.get())


async def wait_wdt_rst(dut, clks):
    await with_timeout(RisingEdge(dut.wdt_rst), clks * PERIOD_NS, "ns")
    return get_sim_time("ns") / PERIOD_NS


async def kick_resets(env, value):
    await resets_during(env, env.bus.write(0x28, value))


async def resets_during(env, access):
    t = cocotb.start_soon(access)
    await RisingEdge(env.dut.wdt_rst)
    await wdt_reset_wait(env)
    t.cancel()


async def pad_reset(env):
    await env.reset()
    await ClockCycles(env.clk, 6)
    cover_rst("pad")


async def wdt_reset_wait(env, clks=64):
    await FallingEdge(env.clk)
    while env.dut.wdt_rst.value or env.dut.sys_rst_n.value == 0:
        await FallingEdge(env.clk)
    await ClockCycles(env.clk, 4)


@block_test
async def test_reset_values(dut):
    """After the pad reset RUN is 0x1 (only core 0 released), INFO = 3, the
    watchdog is off with LOAD = 0xFFFF and the outputs are idle."""
    env = await start(dut)
    checked = await ral_tests.check_reset(env.ral)
    assert "sysctl.run" in checked and "sysctl.wdt_load" in checked
    assert int(dut.core_run.value) == 1
    assert dut.irq_wdt.value == 0 and dut.wdt_rst.value == 0
    await env.ral.info.expect(ncores=3)
    await env.ral.boot.expect(booted=0)
    await env.ral.rstcause.expect(wdt=0, dbg=0)


@block_test
async def test_bit_bash(dut):
    """Plain storage registers hold written patterns. RUN is skipped because
    a write of 0 is forced to 1 (test_run_write walks it)."""
    env = await start(dut)
    bashed = await ral_tests.bit_bash(env.ral, skip=["sysctl.run"])
    assert set(bashed) == {"sysctl.wdt_load"}, bashed


@block_test
async def test_run_write(dut):
    """RUN takes every mask 1-7 and reads it back, drives core_run, forces
    core 0 on for a write of 0, ignores bits above the core count and a write
    without byte lane 0, and changes all cores in a single clock."""
    env = await start(dut)
    for v in range(1, 8):
        await env.ral.run.set(c0=v & 1, c1=v >> 1 & 1, c2=v >> 2 & 1)
        cover_run("run", v)
        cover_run_result("plain")
        assert await run_val(env) == v
        assert int(dut.core_run.value) == v
    await env.ral.run.set(0b110)
    assert await run_val(env) == 0b110
    await env.ral.run.set(0)
    cover_run("run", 0)
    assert await run_val(env) == 1 and int(dut.core_run.value) == 1
    cover_run_result("guard_forced")
    await env.ral.run.set(0b110)
    await env.bus.write(0x00, 0xFFFF_FFF8)
    assert await run_val(env) == 1, "bits above the core count are ignored"
    await env.bus.write(0x00, 0xFFFF_FFF8 | 0b010)
    assert await run_val(env) == 0b010
    await env.bus.write(0x00, 0b101, sel=0b0010)
    assert await run_val(env) == 0b010
    await env.bus.write(0x00, 0b111, sel=0b1110)
    assert await run_val(env) == 0b010
    cover_run_result("lane_ignored")
    await env.bus.write(0x00, 0b101, sel=0b0001)
    assert await run_val(env) == 0b101
    seen = []

    async def watch():
        while True:
            await FallingEdge(env.clk)
            v = int(dut.core_run.value)
            if not seen or seen[-1] != v:
                seen.append(v)

    w = cocotb.start_soon(watch())
    await env.ral.run.set(0b010)
    await ClockCycles(env.clk, 4)
    await env.ral.run.set(0b111)
    await ClockCycles(env.clk, 4)
    await env.ral.run.set(0b001)
    await ClockCycles(env.clk, 4)
    w.cancel()
    assert seen[-4:] == [0b101, 0b010, 0b111, 0b001], f"core_run went through {seen}"
    cover_run_result("atomic_multi")


@block_test
async def test_run_set_clr(dut):
    """RUN_SET only sets the written 1 bits, RUN_CLR only clears them, a 0
    bit changes nothing, both read RUN, RUN_CLR never holds every core and
    neither works without byte lane 0."""
    env = await start(dut)
    await env.ral.run_set.set(core=0b110)
    cover_run("run_set", 6)
    assert await run_val(env) == 0b111
    await env.ral.run_set.expect(core=0b111)
    await env.ral.run_clr.expect(core=0b111)
    await env.ral.run_clr.set(core=0b010)
    cover_run("run_clr", 2)
    assert await run_val(env) == 0b101 and int(dut.core_run.value) == 0b101
    await env.ral.run_clr.set(core=0)
    cover_run("run_clr", 0)
    await env.ral.run_set.set(core=0)
    cover_run("run_set", 0)
    cover_run_result("no_change")
    assert await run_val(env) == 0b101
    await env.ral.run_clr.set(core=0b100)
    cover_run("run_clr", 4)
    assert await run_val(env) == 0b001
    await env.ral.run_clr.set(core=0b001)
    cover_run("run_clr", 1)
    assert await run_val(env) == 0b001, "RUN_CLR of the last core is forced to core 0"
    cover_run_result("guard_forced")
    await env.ral.run_set.set(core=0b010)
    await env.ral.run_clr.set(core=0b111)
    cover_run("run_clr", 7)
    assert await run_val(env) == 0b001
    await env.ral.run.set(0b010)
    await env.ral.run_clr.set(core=0b010)
    assert await run_val(env) == 0b001, "clearing the only running core releases core 0"
    await env.ral.run_set.set(core=0b100)
    cover_run("run_set", 4)
    await env.ral.run_set.set(core=0b010)
    cover_run("run_set", 2)
    await env.ral.run_set.set(core=0b001)
    cover_run("run_set", 1)
    await env.ral.run_set.set(core=0b111)
    cover_run("run_set", 7)
    await env.ral.run_set.set(core=0b011)
    cover_run("run_set", 3)
    await env.ral.run_set.set(core=0b101)
    cover_run("run_set", 5)
    await env.ral.run_set.set(core=0b110)
    cover_run("run_set", 6)
    for v in (3, 5, 6):
        await env.ral.run_clr.set(core=0b111)
        await env.ral.run_set.set(core=v)
        await env.ral.run_clr.set(core=v)
        cover_run("run_clr", v)
        assert await run_val(env) == 1
    await env.ral.run_set.set(core=0b110)
    await env.bus.write(0x0C, 0b110, sel=0b0010)
    await env.bus.write(0x08, 0b001, sel=0b1110)
    assert await run_val(env) == 0b111
    await env.bus.write(0x0C, 0b110, sel=0b1110)
    assert await run_val(env) == 0b111
    cover_run_result("lane_ignored")
    await env.bus.write(0x0C, 0b110, sel=0b0001)
    assert await run_val(env) == 0b001


@block_test
async def test_held_info_unmapped(dut):
    """HELD mirrors the core_held input, INFO is the core count and
    read-only, and unmapped offsets read 0 and ignore writes."""
    env = await start(dut)
    for v in range(8):
        dut.core_held.value = v
        await ClockCycles(env.clk, 2)
        await env.ral.held.expect(core=v)
        cover_held(v)
    await env.bus.write(0x10, 0xFFFF_FFFF)
    await env.bus.write(0x04, 0)
    await env.ral.info.expect(ncores=3)
    assert await env.bus.read(0x04) == 3
    await env.ral.run.set(0b011)
    for off in (0x18, 0x1C, 0x34, 0x38, 0x3C, 0x40, 0x100, 0x7FC, 0xFFC):
        await env.bus.write(off, 0xFFFF_FFFF)
        assert await env.bus.read(off) == 0, f"offset {off:#x}"
    cover_wdt("unmapped")
    assert await run_val(env) == 0b011
    await env.ral.wdt_ctrl.expect(en=0, lock=0, irq_en=0)
    await env.ral.rstcause.expect(wdt=0, dbg=0)
    await env.ral.wdt_load.expect(load=0xFFFF)


@block_test
async def test_boot_flag(dut):
    """BOOT sets on a write of 1 with byte lane 0 and never clears on a
    write; the watchdog, the debugger reset and the pad reset clear it."""
    env = await start(dut)
    await env.ral.boot.set(booted=0)
    await env.ral.boot.expect(booted=0)
    await env.bus.write(0x14, 1, sel=0b0010)
    await env.ral.boot.expect(booted=0)
    await env.ral.boot.set(booted=1)
    await env.ral.boot.expect(booted=1)
    cover_wdt("boot_set")
    await env.ral.boot.set(booted=0)
    await env.ral.boot.expect(booted=1)
    assert await env.bus.read(0x14) == 1
    await env.bus.write(0x14, 0xFFFF_FFFE)
    await env.ral.boot.expect(booted=1)
    dut.ndmreset.value = 1
    await ClockCycles(env.clk, 3)
    dut.ndmreset.value = 0
    await wdt_reset_wait(env)
    cover_rst("ndm")
    await env.ral.boot.expect(booted=0)
    await env.ral.boot.set(booted=1)
    await env.ral.wdt_kick.set(kick=0)
    await set_ctrl(env, en=1)
    await kick_resets(env, 0x1234)
    await env.ral.boot.expect(booted=0)
    await env.ral.boot.set(booted=1)
    await pad_reset(env)
    await env.ral.boot.expect(booted=0)
    cover_wdt("boot_cleared_by_reset")


@block_test
async def test_wdt_key(dut):
    """WDT_CTRL changes only when KEY = 0x5A; a key wrong in any bit leaves
    EN, LOCK and IRQ_EN alone; KEY and reserved bits read 0."""
    env = await start(dut)
    for k, label in [(0x00, "zero"), (0x5B, "wrong_bit0"), (0x52, "wrong_bit3"),
                     (0xDA, "wrong_bit7"), (0xA5, "zero"), (0xFF, "zero")]:
        await env.ral.wdt_ctrl.set(en=1, lock=1, irq_en=1, key=k)
        cover_key(label)
        await env.ral.wdt_ctrl.expect(en=0, lock=0, irq_en=0)
    for bit in range(8):
        await env.ral.wdt_ctrl.set(en=1, irq_en=1, key=KEY ^ (1 << bit))
    await env.ral.wdt_ctrl.expect(0)
    await env.ral.wdt_ctrl.set(en=1, irq_en=1, key=KEY)
    cover_key("good")
    assert await env.bus.read(0x20) == 0b101
    await set_ctrl(env, en=1, irq_en=0, key=0x5E)
    await env.ral.wdt_ctrl.expect(en=1, irq_en=1)
    await env.ral.wdt_ctrl.set(en=0, irq_en=0, key=KEY)
    assert await env.bus.read(0x20) == 0
    await env.bus.write(0x20, 0x5AFF_FFF9)
    assert await env.bus.read(0x20) == 0b001
    await env.ral.wdt_ctrl.set(0x5A00_0000)


@block_test
async def test_wdt_stat_snapshot(dut):
    """A WDT_STAT read started at every phase of the tick returns a value
    the counter held at the request, even when the counter ticks while the
    32 response beats are shifted out: successive reads never rise and
    step down by at most the ticks between them (no torn values such as
    0x1FF -> 0x3FF or 0x000)."""
    env = await start(dut)
    await env.ral.wdt_load.set(load=0x0200)
    await set_ctrl(env, en=1)
    prev, t_prev = await read_cnt(env), get_sim_time("ns")
    for d in range(0, TICK, 3):
        await ClockCycles(env.clk, d)
        cur, t = await read_cnt(env), get_sim_time("ns")
        ticks = int((t - t_prev) // (TICK * PERIOD_NS)) + 1
        assert prev - ticks <= cur <= prev, f"WDT_STAT {prev:#x} -> {cur:#x} after {d} clocks"
        prev, t_prev = cur, t
    assert prev < 0x200 - 40
    cover_wdt("stat_snapshot")


@block_test
async def test_wdt_count_kick(dut):
    """The counter loads WDT_LOAD at enable, counts one per 2^8 clocks and a
    good kick (only bits [15:0] matter) reloads it and restarts the tick; the
    load register keeps 16 bits and WDT_STAT ignores writes."""
    env = await start(dut)
    await env.bus.write(0x24, 0xFFFF_0020)
    await env.ral.wdt_load.expect(load=0x0020)
    cover_load(0x20)
    await set_ctrl(env, en=1)
    s0 = await read_cnt(env)
    assert 0x1F <= s0 <= 0x20, s0
    await ClockCycles(env.clk, 5 * TICK)
    s1 = await read_cnt(env)
    assert 4 <= s0 - s1 <= 6, (s0, s1)
    cover_wdt("count_down")
    await env.bus.write(0x2C, 0)
    s2 = await read_cnt(env)
    assert s2 <= s1
    cover_wdt("stat_write_ignored")
    await ClockCycles(env.clk, TICK // 2)
    await env.ral.wdt_kick.set(kick=KICK)
    cover_kick("good")
    s3 = await read_cnt(env)
    assert s3 >= 0x1F, s3
    cover_wdt("reload_kick")
    await ClockCycles(env.clk, 2 * TICK)
    await env.bus.write(0x28, 0xFFFF_A5C3)
    cover_kick("good_high_bits")
    s4 = await read_cnt(env)
    assert s4 >= 0x1F, s4
    await ClockCycles(env.clk, 3 * TICK)
    await set_ctrl(env, en=1)
    cover_wdt("reload_ctrl")
    s5 = await read_cnt(env)
    assert s5 >= 0x1F, s5
    await ClockCycles(env.clk, TICK - 40)
    await env.ral.wdt_kick.set(kick=KICK)
    await ClockCycles(env.clk, 40)
    s6 = await read_cnt(env)
    assert s6 >= 0x1F, "a kick restarts the tick, so the first tick is a whole tick away"
    await env.ral.wdt_kick.expect(kick=0)
    assert await env.bus.read(0x28) == 0


@block_test
async def test_wdt_timeout(dut):
    """The watchdog resets the chip LOAD ticks after it starts: wdt_rst is
    high for exactly 16 clocks, the reset clears RUN, BOOT, EN and LOCK,
    RSTCAUSE.WDT stays set until cleared by a write of 1."""
    env = await start(dut)
    for load in (1, 2, 5):
        await env.ral.run.set(0b111)
        await env.ral.boot.set(booted=1)
        await set_load(env, load)
        await set_ctrl(env, en=1)
        t0 = get_sim_time("ns") / PERIOD_NS
        t1 = await wait_wdt_rst(dut, (load + 2) * TICK)
        assert load * TICK - 8 <= t1 - t0 <= load * TICK + 12, (load, t1 - t0)
        await FallingEdge(dut.wdt_rst)
        width = get_sim_time("ns") / PERIOD_NS - t1
        assert width == 16, width
        cover_wdt("pulse_16")
        cover_wdt("expire")
        await wdt_reset_wait(env)
        cover_rst("wdt")
        assert int(dut.core_run.value) == 1
        await env.ral.boot.expect(booted=0)
        await env.ral.wdt_ctrl.expect(en=0, lock=0, irq_en=0)
        await env.ral.wdt_load.expect(load=0xFFFF)
        await env.ral.wdt_stat.expect(count=0)
        await env.ral.rstcause.expect(wdt=1, dbg=0)
        cover_wdt("cause_survives_reset")
        await env.ral.rstcause.set(wdt=1)
        await env.ral.rstcause.expect(wdt=0)
        assert dut.wdt_rst.value == 0
    await set_load(env, 0)
    await resets_during(env, set_ctrl(env, en=1))
    cover_wdt("load_zero")
    await env.ral.rstcause.expect(wdt=1)
    await env.ral.rstcause.set(wdt=1)
    await ClockCycles(env.clk, 4 * TICK)
    assert dut.wdt_rst.value == 0
    await env.ral.rstcause.expect(wdt=0)


@block_test
async def test_wdt_bad_kick(dut):
    """Any kick value other than 0xA5C3 resets at once while EN = 1, whichever
    bit is wrong, and does nothing while EN = 0."""
    env = await start(dut)
    await env.ral.wdt_kick.set(kick=0x1234)
    cover_kick("bad_disabled")
    await env.ral.wdt_kick.set(kick=0)
    await ClockCycles(env.clk, 20)
    assert dut.wdt_rst.value == 0
    await env.ral.rstcause.expect(wdt=0)
    for bad, label in [(0x0000, "bad_zero"), (0xA5C2, "bad_one_bit"), (0x25C3, "bad_one_bit"),
                       (0xA5C3 ^ 0x0100, "bad_one_bit"), (0xFFFF, "bad_enabled")]:
        await set_load(env, 0x100)
        await set_ctrl(env, en=1)
        await kick_resets(env, bad)
        cover_kick(label)
        cover_kick("bad_enabled")
        cover_wdt("bad_kick_reset")
        await env.ral.rstcause.expect(wdt=1)
        await env.ral.rstcause.set(wdt=1)
        await env.ral.wdt_ctrl.expect(en=0)


@block_test
async def test_wdt_irq(dut):
    """irq_wdt rises when EN, IRQ_EN and the counter is below LOAD / 2, a
    kick clears it, IRQ_EN = 0 or EN = 0 masks it, and it never rises for
    LOAD 0 or 1."""
    env = await start(dut)
    await set_load(env, 8)
    await set_ctrl(env, en=1, irq_en=0)
    await ClockCycles(env.clk, 6 * TICK)
    assert dut.irq_wdt.value == 0, "IRQ_EN = 0 masks the early warning"
    cover_wdt("irq_masked")
    await env.ral.wdt_kick.set(kick=KICK)
    await set_ctrl(env, en=1, irq_en=1)
    await ClockCycles(env.clk, 3 * TICK)
    assert dut.irq_wdt.value == 0
    await with_timeout(RisingEdge(dut.irq_wdt), 4 * TICK * PERIOD_NS, "ns")
    cover_wdt("irq_early")
    cnt = await read_cnt(env)
    assert cnt <= 3, cnt
    await env.ral.wdt_kick.set(kick=KICK)
    assert dut.irq_wdt.value == 0
    cover_wdt("irq_cleared_by_kick")
    await ClockCycles(env.clk, 3 * TICK)
    assert dut.irq_wdt.value == 0
    await with_timeout(RisingEdge(dut.irq_wdt), 4 * TICK * PERIOD_NS, "ns")
    await set_ctrl(env, en=0, irq_en=1)
    await ClockCycles(env.clk, 2)
    assert dut.irq_wdt.value == 0, "EN = 0 masks the early warning"
    await set_ctrl(env, en=1, irq_en=0)
    await ClockCycles(env.clk, 2)
    assert dut.irq_wdt.value == 0
    await set_ctrl(env, en=0, irq_en=1)
    for load in (0, 1):
        await set_load(env, load)
        await set_ctrl(env, en=1, irq_en=1)
        await ClockCycles(env.clk, 4)
        assert dut.irq_wdt.value == 0, f"LOAD {load}"
        await wdt_reset_wait(env)
        await env.ral.rstcause.set(wdt=1)


@block_test
async def test_wdt_halted(dut):
    """The counter and the tick stop while halted is high, also when halted
    arrives in the very clock of a tick (swept over the clocks around the end
    of a tick), and the watchdog carries on afterwards."""
    env = await start(dut)
    await set_load(env, 4)
    await set_ctrl(env, en=1)
    await ClockCycles(env.clk, TICK + 20)
    dut.halted.value = 1
    await ClockCycles(env.clk, 4)
    c0 = await read_cnt(env)
    await ClockCycles(env.clk, 10 * TICK)
    c1 = await read_cnt(env)
    assert c0 == c1 and dut.wdt_rst.value == 0, (c0, c1)
    cover_wdt("halt_pause")
    dut.halted.value = 0
    t0 = get_sim_time("ns") / PERIOD_NS
    t1 = await wait_wdt_rst(dut, 5 * TICK)
    assert (t1 - t0) > (c1 - 1) * TICK - 20
    await wdt_reset_wait(env)
    await env.ral.rstcause.set(wdt=1)
    await set_load(env, 100)
    for n in range(TICK - 24, TICK + 8):
        await set_ctrl(env, en=1)
        await ClockCycles(env.clk, n)
        dut.halted.value = 1
        await ClockCycles(env.clk, 40)
        dut.halted.value = 0
        c = await read_cnt(env)
        assert c >= 98, f"halt {n} clocks after the start: count {c}"


@block_test
async def test_wdt_lock(dut):
    """LOCK is set by a write of 1 and then blocks WDT_CTRL and WDT_LOAD
    writes until a reset; kicks still reload, the watchdog still resets and
    the reset clears LOCK."""
    env = await start(dut)
    await set_load(env, 6)
    await set_ctrl(env, en=1, lock=1, irq_en=1)
    await env.ral.wdt_ctrl.expect(en=1, lock=1, irq_en=1)
    await set_ctrl(env, en=0, lock=0, irq_en=0)
    await env.ral.wdt_ctrl.expect(en=1, lock=1, irq_en=1)
    cover_wdt("lock_blocks_ctrl")
    await env.ral.wdt_load.set(load=0x1234)
    await env.ral.wdt_load.expect(load=6)
    cover_wdt("lock_blocks_load")
    await ClockCycles(env.clk, 2 * TICK)
    await env.ral.wdt_kick.set(kick=KICK)
    s = await read_cnt(env)
    assert s >= 5, s
    cover_wdt("lock_kick_ok")
    await wait_wdt_rst(dut, 8 * TICK)
    await wdt_reset_wait(env)
    await env.ral.wdt_ctrl.expect(en=0, lock=0, irq_en=0)
    await env.ral.wdt_load.expect(load=0xFFFF)
    await set_ctrl(env, lock=1)
    await env.ral.wdt_ctrl.expect(en=0, lock=1)
    await pad_reset(env)
    await env.ral.wdt_ctrl.expect(en=0, lock=0)
    await env.ral.rstcause.expect(wdt=0)


@block_test
async def test_wdt_stop(dut):
    """EN = 0 (key and LOCK = 0) stops the counter and keeps its value, a
    restart reloads it."""
    env = await start(dut)
    await set_load(env, 6)
    await set_ctrl(env, en=1)
    await ClockCycles(env.clk, 2 * TICK)
    await set_ctrl(env, en=0)
    cover_wdt("stop")
    c0 = await read_cnt(env)
    assert 3 <= c0 <= 4, c0
    await ClockCycles(env.clk, 10 * TICK)
    assert await read_cnt(env) == c0
    assert dut.wdt_rst.value == 0
    await set_ctrl(env, en=1)
    assert await read_cnt(env) == 6


@block_test
async def test_reset_cause(dut):
    """RSTCAUSE: ndmreset sets DBG and resets the chip but not the cause, the
    pad reset clears both, each bit clears on its own write of 1."""
    env = await start(dut)
    await env.ral.run.set(0b011)
    dut.ndmreset.value = 1
    await ClockCycles(env.clk, 3)
    dut.ndmreset.value = 0
    await wdt_reset_wait(env)
    cover_rst("ndm")
    assert int(dut.core_run.value) == 1
    await env.ral.rstcause.expect(wdt=0, dbg=1)
    cover_wdt("cause_survives_reset")
    await set_load(env, 0)
    await set_ctrl(env, en=1)
    await wdt_reset_wait(env)
    await env.ral.rstcause.expect(wdt=1, dbg=1)
    await env.ral.rstcause.set(wdt=1)
    await env.ral.rstcause.expect(wdt=0, dbg=1)
    cover_wdt("cause_w1c")
    await env.ral.rstcause.set(wdt=0)
    await env.ral.rstcause.expect(wdt=0, dbg=1)
    await env.ral.rstcause.set(dbg=1)
    await env.ral.rstcause.expect(wdt=0, dbg=0)
    dut.ndmreset.value = 1
    await ClockCycles(env.clk, 3)
    dut.ndmreset.value = 0
    await wdt_reset_wait(env)
    await set_load(env, 0)
    await set_ctrl(env, en=1)
    await wdt_reset_wait(env)
    await env.ral.rstcause.expect(wdt=1, dbg=1)
    await pad_reset(env)
    await env.ral.rstcause.expect(wdt=0, dbg=0)


@block_test
async def test_wdt_byte_lanes(dut):
    """The watchdog registers ignore the byte lanes: a write with any lane
    mask takes the full word."""
    env = await start(dut)
    for sel in (0b0001, 0b0010, 0b1000, 0b0110):
        await env.bus.write(0x24, 0x00001000 + sel, sel=sel)
        await env.ral.wdt_load.expect(load=0x1000 + sel)
    cover_wdt("lane_ignore")
    await env.bus.write(0x20, 0x5A00_0004, sel=0b0010)
    await env.ral.wdt_ctrl.expect(irq_en=1)
    await env.bus.write(0x28, 0x0000_A5C3, sel=0b1000)
    await env.bus.write(0x30, 0x0, sel=0b1000)
    await env.ral.wdt_ctrl.set(0x5A00_0000)
    await env.bus.write(0x00, 0b011, sel=0b0011)
    assert await run_val(env) == 0b011
    assert await env.bus.read(0x00, sel=0b0001) & 0xFF == 0b011
    assert await env.bus.read(0x00, sel=0b0011) & 0xFFFF == 0b011
    assert await env.bus.read(0x04, sel=0b0001) & 0xFF == 3
