# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import random

import cocotb
from cocotb.triggers import ClockCycles, ReadOnly, RisingEdge
from cocotb_coverage.coverage import CoverCross, CoverPoint

import ral_tests
from ral import Reg
from env import block_test, setup

PASS = 16
CH = 4


def in_range(v, b):
    return b[0] <= v <= b[1]


@CoverPoint("timer.func.prescale", xf=lambda p: p, rel=in_range,
            bins=[(0, 0), (1, 254), (255, 255)], bins_labels=["zero", "mid", "max"])
def cover_prescale(p):
    pass


def cmp_kind(top, cmp):
    if cmp == 0:
        return "zero"
    if cmp < top:
        return "below_top"
    if cmp == top:
        return "equal_top"
    return "above_top"


@CoverPoint("timer.func.pwm_cmp", xf=cmp_kind, bins=["zero", "below_top", "equal_top", "above_top"])
def cover_pwm(top, cmp):
    pass


@CoverPoint("timer.func.top", xf=lambda t: "zero" if t == 0 else "max" if t == 0xFFFF else "other",
            bins=["zero", "max", "other"])
def cover_top(t):
    pass


MODES = ["pwm", "invert", "oneshot", "capture_rise", "capture_fall", "gate"]


@CoverPoint("timer.func.mode", xf=lambda m, c: m, bins=MODES)
@CoverPoint("timer.func.channel", xf=lambda m, c: c, bins=[0, 1, 2, 3])
@CoverCross("timer.func.mode_x_channel", items=["timer.func.mode", "timer.func.channel"])
def cover_mode(mode, ch):
    pass


@CoverPoint("timer.func.insel", bins=list(range(8)))
def cover_insel(n):
    pass


EVENTS = ["wrap", "oneshot_stop", "capture", "capture_while_stopped", "capture_one_clock",
          "capture_wrong_edge", "capture_other_input", "gate_blocks", "irq_ch", "irq_time",
          "tcmp_match", "tcmp_clear_status", "tcmp_clear_write", "tcmp_wrap", "tcmp_past",
          "time_wrap", "ctrl_set", "ctrl_clr", "ctrl_rmw_lost", "stop_race", "ring_write_running",
          "ring_latency", "alias", "hole_read", "hole_write", "byte_lanes", "reset_mid",
          "status_w1c_one", "irq_wrap_and_cap", "write_cnt_running", "write_cmp_running"]


@CoverPoint("timer.func.event", bins=EVENTS)
def cover_event(e):
    pass


def reg(env, c, name):
    return Reg(getattr(env.ral.model.ch[c], name), env.ral)


class Pins:
    def __init__(self, dut):
        self.dut = dut
        self.v = 0
        dut.timer_in.value = 0

    def set(self, n, level):
        self.v = (self.v | (1 << n)) if level else (self.v & ~(1 << n))
        self.dut.timer_in.value = self.v

    def all(self, level):
        self.v = 0xFF if level else 0
        self.dut.timer_in.value = self.v


async def start(dut):
    pins = Pins(dut)
    env = await setup(dut, "timer")
    await init_channels(env)
    return env, pins


async def init_channels(env):
    for c in range(CH):
        await reg(env, c, "cnt").set(0)
        await reg(env, c, "top").set(0)
        await reg(env, c, "cmp").set(0)


async def configure(env, c, top, cmp, cnt=None, **cfg):
    await reg(env, c, "cfg").set(**cfg)
    await reg(env, c, "top").set(top)
    await reg(env, c, "cmp").set(cmp)
    await reg(env, c, "cnt").set(top if cnt is None else cnt)
    cover_top(top)


async def samples(env, n):
    out = []
    for _ in range(n):
        await RisingEdge(env.clk)
        out.append(int(env.dut.timer_out.value))
    return out


def bit(v, n):
    return (v >> n) & 1


@block_test
async def test_reset_values(dut):
    """Every register reads its RDL reset value after reset, the outputs
    are idle (PWM low, complement high) and no interrupt is pending. TIME
    is not compared (it runs) and is checked in test_timebase."""
    env, pins = await start(dut)
    await env.reset()
    await init_channels(env)
    checked = await ral_tests.check_reset(env.ral, skip=["timer.time"])
    assert "timer.timecmp" in checked and "timer.status" in checked
    assert "timer.ctrl" in checked and "timer.ch[3].cfg" in checked
    assert dut.irq.value == 0 and dut.irq_time.value == 0
    assert dut.timer_out.value == 0xF0


@block_test
async def test_bit_bash(dut):
    """Storage fields (PRESCALE, CFGc, TOPc) hold every walking-one and
    pattern. CNT, CMP, CTRL, STATUS, TIMECMP and the SET/CLR aliases have
    hardware or side-effect behaviour and are checked by their own tests."""
    env, pins = await start(dut)
    bashed = await ral_tests.bit_bash(env.ral)
    want = {"timer.prescale"} | {f"timer.ch[{c}].{r}" for c in range(CH) for r in ("cfg", "top")}
    assert set(bashed) == want, bashed


@block_test
async def test_ring_registers(dut):
    """CNT, TOP and CMP of the four channels hold independent 16-bit
    values: writing one does not change another, and bits [31:16] of a
    write are not stored. A ring access takes 16 to 32 clocks more than a
    plain register access."""
    env, pins = await start(dut)
    vals = {}
    for c in range(CH):
        for r in ("cnt", "top", "cmp"):
            vals[c, r] = random.randrange(1, 0x10000)
    vals[1, "top"] = 0xFFFF
    vals[2, "cmp"] = 0x8001
    for (c, r), v in vals.items():
        await reg(env, c, r).set(v)
    for (c, r), v in vals.items():
        await reg(env, c, r).expect(v)
    await env.bus.write(0x14, 0xABCD_1234)
    assert await env.bus.read(0x14) == 0x1234
    await reg(env, 1, "cnt").set(0)
    await reg(env, 1, "top").expect(0xFFFF)
    await reg(env, 0, "cnt").expect(0x1234)
    plain = await env.bus.access(False, 0x04)
    ring = await env.bus.access(False, 0x14)
    extra = (ring.t_end - ring.t_start) / 20 - (plain.t_end - plain.t_start) / 20
    assert 15 <= extra <= 33, f"ring access took {extra} clocks more than a plain access"
    cover_event("ring_latency")


@block_test
async def test_pwm(dut):
    """Output = CNT < CMP (inverted with INVERT), complement on the upper
    four bits: over whole periods the high time is min(CMP, TOP + 1) ticks
    of 16 x (PRESCALE + 1) clocks per period of TOP + 1 ticks. Covers CMP
    = 0, CMP = TOP, CMP > TOP, TOP = 0, prescaler 0, 1, 2 and 255, and all
    four channels; the other channels stay idle."""
    env, pins = await start(dut)
    cases = [
        (0, 9, 3, 0, 0), (1, 9, 3, 0, 1), (2, 4, 1, 2, 0), (3, 0, 0, 0, 0),
        (0, 0, 1, 0, 0), (1, 5, 5, 0, 0), (2, 3, 9, 1, 0), (3, 1, 1, 255, 0),
        (0, 7, 0, 0, 1), (1, 6, 6, 0, 0), (2, 2, 3, 0, 1), (3, 11, 4, 0, 1),
    ]
    for c, top, cmp, pre, inv in cases:
        await env.reset()
        await init_channels(env)
        await env.ral.prescale.set(pre)
        await configure(env, c, top, cmp, invert=inv)
        await env.ral.ctrl_set.set(run=1 << c)
        period = (top + 1) * PASS * (pre + 1)
        await ClockCycles(env.clk, 2 * period)
        s = await samples(env, 3 * period)
        high = min(cmp, top + 1) * PASS * (pre + 1)
        want = 3 * (period - high if inv else high)
        got = sum(bit(v, c) for v in s)
        assert got == want, f"ch{c} top={top} cmp={cmp} pre={pre} inv={inv}: {got} high, want {want}"
        assert all(bit(v, c + CH) == 1 - bit(v, c) for v in s), "complement output"
        for o in range(CH):
            if o != c:
                assert all(bit(v, o) == 0 and bit(v, o + CH) == 1 for v in s), f"ch{o} not idle"
        cover_prescale(pre)
        cover_pwm(top, cmp)
        cover_mode("invert" if inv else "pwm", c)


@block_test
async def test_period_and_start(dut):
    """The period is TOP + 1 ticks: a free-running channel wraps once per
    period, so a wrap flag set again after a clear needs at least that
    long. A channel that has not been started (RUN = 0) holds CNT."""
    env, pins = await start(dut)
    await env.ral.prescale.set(1)
    await configure(env, 0, 5, 2)
    await ClockCycles(env.clk, 300)
    await reg(env, 0, "cnt").expect(5)
    await env.ral.status.expect(wrap=0)
    await env.ral.ctrl_set.set(run=1)
    await env.ral.status.wait_for(wrap=1, timeout_clks=400)
    cover_event("wrap")
    await env.ral.status.set(wrap=1)
    t0 = cocotb.utils.get_sim_time("ns")
    await env.ral.status.wait_for(wrap=1, timeout_clks=400)
    dt = (cocotb.utils.get_sim_time("ns") - t0) / 20
    period = 6 * PASS * 2
    assert period - 70 <= dt <= period + 70, f"wrap interval {dt} clocks, period {period}"


@block_test
async def test_run_stop(dut):
    """RUN bits start and stop channels independently: a stopped channel
    holds CNT, a restarted one continues from it, one CTRL write starts
    several channels together, and CTRL keeps only four bits."""
    env, pins = await start(dut)
    for c in range(CH):
        await configure(env, c, 0xFFFF, 0, cnt=0x8000 + c)
    await env.ral.ctrl.set(run=0b0101)
    await ClockCycles(env.clk, 20 * PASS)
    await env.ral.ctrl.expect(run=0b0101)
    c0 = (await reg(env, 0, "cnt").get()).cnt
    c2 = (await reg(env, 2, "cnt").get()).cnt
    assert 0x8000 - 40 <= c0 < 0x8000 - 15, hex(c0)
    assert 0x8002 - 40 <= c2 < 0x8002 - 15, hex(c2)
    await reg(env, 1, "cnt").expect(0x8001)
    await reg(env, 3, "cnt").expect(0x8003)
    await env.ral.ctrl.set(run=0b0100)
    await ClockCycles(env.clk, 4)
    held = (await reg(env, 0, "cnt").get()).cnt
    await ClockCycles(env.clk, 10 * PASS)
    await reg(env, 0, "cnt").expect(held)
    await env.ral.ctrl.set(run=0b0101)
    await ClockCycles(env.clk, 10 * PASS)
    assert (await reg(env, 0, "cnt").get()).cnt < held
    await env.ral.ctrl.set(run=0)
    await env.bus.write(0x00, 0xFFFF_FFFF)
    assert await env.bus.read(0x00) == 0xF
    await env.ral.ctrl.set(run=0)
    await env.ral.ctrl.expect(run=0)


@block_test
async def test_ctrl_set_clr(dut):
    """CTRL_SET sets only the bits written as 1, CTRL_CLR clears only
    those, both read back CTRL, and a CTRL read-modify-write from a second
    core can undo the other core's change (the reason for the aliases)."""
    env, pins = await start(dut)
    await env.ral.ctrl_set.set(run=0b0101)
    await env.ral.ctrl.expect(run=0b0101)
    await env.ral.ctrl_set.set(run=0b0010)
    await env.ral.ctrl.expect(run=0b0111)
    await env.ral.ctrl_set.set(run=0)
    await env.ral.ctrl.expect(run=0b0111)
    await env.ral.ctrl_set.expect(run=0b0111)
    cover_event("ctrl_set")
    await env.ral.ctrl_clr.set(run=0b0100)
    await env.ral.ctrl.expect(run=0b0011)
    await env.ral.ctrl_clr.expect(run=0b0011)
    await env.ral.ctrl_clr.set(run=0b1100)
    await env.ral.ctrl.expect(run=0b0011)
    cover_event("ctrl_clr")
    await env.bus.write(0x88, 0xFFF0)
    await env.ral.ctrl.expect(run=0b0011)
    await env.bus.write(0x8C, 0xFFF0)
    await env.ral.ctrl.expect(run=0b0011)
    stale = (await env.ral.ctrl.get()).run
    await env.ral.ctrl_set.set(run=0b1000)
    await env.ral.ctrl.set(run=stale | 0b0100)
    await env.ral.ctrl.expect(run=0b0111)
    cover_event("ctrl_rmw_lost")
    await env.ral.ctrl_clr.set(run=0b1111)
    await env.ral.ctrl.expect(run=0)


@block_test
async def test_oneshot(dut):
    """A one-shot channel reloads CNT from TOP at the first wrap (after
    CNT + 1 ticks), sets WRAP and clears its own RUN bit, and then stays
    stopped; a free-running channel keeps wrapping. All four channels."""
    env, pins = await start(dut)
    for c in range(CH):
        await env.ral.ctrl.set(run=0)
        await env.ral.status.set(wrap=0xF)
        await configure(env, c, 5 + c, 0, cnt=3, oneshot=1)
        await env.ral.ctrl_set.set(run=1 << c)
        await env.ral.ctrl.wait_for(run=0, timeout_clks=10 * PASS + 100)
        await env.ral.status.expect(wrap=1 << c)
        await reg(env, c, "cnt").expect(5 + c)
        await ClockCycles(env.clk, 6 * PASS)
        await reg(env, c, "cnt").expect(5 + c)
        await env.ral.ctrl.expect(run=0)
        cover_event("oneshot_stop")
        cover_mode("oneshot", c)
    await configure(env, 0, 1, 0, cnt=1)
    await env.ral.status.set(wrap=0xF)
    await env.ral.ctrl_set.set(run=1)
    await ClockCycles(env.clk, 12 * PASS)
    await env.ral.ctrl.expect(run=1)
    await env.ral.status.expect(wrap=1)


@block_test
async def test_oneshot_stop_race(dut):
    """A one-shot channel that stops in the same clock as a CTRL_SET write
    for another channel stays stopped, and the other channel starts."""
    env, pins = await start(dut)
    seen = {"hit": False}

    async def watch():
        while True:
            await RisingEdge(env.clk)
            await ReadOnly()
            if int(dut.u_dut.par_wr.value) and int(dut.u_dut.stop_set.value) & 1:
                seen["hit"] = True

    cocotb.start_soon(watch())
    for d in range(0, 48):
        await env.ral.ctrl.set(run=0)
        await configure(env, 0, 9, 0, cnt=4, oneshot=1)
        await env.ral.status.set(wrap=0xF)
        await env.ral.ctrl_set.set(run=1)
        await ClockCycles(env.clk, d)
        await env.ral.ctrl_set.set(run=2)
        await ClockCycles(env.clk, 8 * PASS)
        await env.ral.ctrl.expect(run=2)
        assert (await env.ral.status.get()).wrap & 1
    assert seen["hit"], "no CTRL_SET write coincided with the one-shot stop"
    cover_event("stop_race")
    await env.ral.ctrl_set.set(run=1)
    await env.ral.ctrl.expect(run=0b11)


@block_test
async def test_status_flags(dut):
    """WRAP and CAP bits of one channel are cleared by writing 1 to that
    bit only; writing 0 changes nothing; bits [15:9] read 0 and the irq
    output of channel c is WRAP[c] OR CAP[c]."""
    env, pins = await start(dut)
    await env.ral.prescale.set(0)
    for c in range(CH):
        await configure(env, c, 0, 0, cnt=0)
    await env.ral.ctrl_set.set(run=0xF)
    await ClockCycles(env.clk, 4 * PASS)
    await env.ral.ctrl_clr.set(run=0xF)
    await env.ral.status.expect(wrap=0xF)
    assert int(dut.irq.value) == 0xF
    cover_event("irq_ch")
    await env.ral.status.set(wrap=0)
    await env.ral.status.expect(wrap=0xF)
    for c in range(CH):
        await env.ral.status.set(wrap=1 << c)
        await env.ral.status.expect(wrap=0xF & ~(((1 << (c + 1)) - 1)))
        assert int(dut.irq.value) == 0xF & ~(((1 << (c + 1)) - 1))
        cover_event("status_w1c_one")
    assert await env.bus.read(0x04) == 0
    await env.bus.write(0x04, 0xFFFF_FFFF)


@block_test
async def test_capture(dut):
    """On an edge of the selected input an enabled channel copies CNT into
    CMP and sets CAP and its irq. Every input (INSEL 0-7), every channel,
    both edges, with the channel stopped so the captured value is exact.
    The wrong edge, another input and CAPEN = 0 do not capture."""
    env, pins = await start(dut)
    n = 0
    for c in range(CH):
        for insel in (c, c + 4):
            for fall in (0, 1):
                n += 1
                value = 0x1000 + 0x111 * n
                await env.ral.status.set(cap=0xF)
                await configure(env, c, 0xFFFF, 0x0042, cnt=value)
                pins.all(fall)
                await ClockCycles(env.clk, 6)
                other = insel ^ 1
                await reg(env, c, "cfg").set(capen=1, capfall=fall, insel=insel)
                await ClockCycles(env.clk, 6)
                await env.ral.status.expect(cap=0)
                pins.set(other, 1 - fall)
                await ClockCycles(env.clk, 6)
                pins.set(other, fall)
                await ClockCycles(env.clk, 6)
                await env.ral.status.expect(cap=0)
                await reg(env, c, "cmp").expect(0x0042)
                cover_event("capture_other_input")
                pins.set(insel, 1 - fall)
                await env.ral.status.wait_for(cap=1 << c, timeout_clks=100)
                assert int(dut.irq.value) == 1 << c
                await reg(env, c, "cmp").expect(value)
                await env.ral.status.set(cap=1 << c)
                await env.ral.status.expect(cap=0)
                pins.set(insel, fall)
                await ClockCycles(env.clk, 6 * PASS)
                await env.ral.status.expect(cap=0)
                cover_event("capture_wrong_edge")
                cover_event("capture")
                cover_event("capture_while_stopped")
                cover_insel(insel)
                cover_mode("capture_fall" if fall else "capture_rise", c)
                await reg(env, c, "cfg").set(capen=0, capfall=fall, insel=insel)
                await ClockCycles(env.clk, 4)
                pins.set(insel, 1 - fall)
                await ClockCycles(env.clk, 6 * PASS)
                await env.ral.status.expect(cap=0)
                await reg(env, c, "cmp").expect(value)
                pins.all(0)
                await ClockCycles(env.clk, 4)


@block_test
async def test_capture_pulse_and_running(dut):
    """A one-clock input pulse is captured. On a running channel the
    captured value is the counter at the edge: between CNT read before
    and after it. CAP and WRAP in one channel hold the interrupt until
    both are cleared."""
    env, pins = await start(dut)
    await env.ral.prescale.set(255)
    await configure(env, 2, 0xFFFF, 0, cnt=0xC000, capen=1, insel=5)
    await env.ral.ctrl_set.set(run=0b100)
    await ClockCycles(env.clk, 100)
    before = (await reg(env, 2, "cnt").get()).cnt
    pins.set(5, 1)
    await env.ral.status.wait_for(cap=0b100, timeout_clks=100)
    after = (await reg(env, 2, "cnt").get()).cnt
    got = (await reg(env, 2, "cmp").get()).cmp
    assert after <= got <= before, f"captured {got:#x}, CNT {before:#x} before and {after:#x} after"
    await env.ral.ctrl_clr.set(run=0b100)
    await env.ral.status.set(cap=0b100)
    pins.set(5, 0)
    await ClockCycles(env.clk, 8)
    await env.ral.status.expect(cap=0)
    await reg(env, 2, "cmp").set(0x77)
    await ClockCycles(env.clk, 3)

    async def blip():
        await RisingEdge(env.clk)
        pins.set(5, 1)
        await RisingEdge(env.clk)
        pins.set(5, 0)

    await env.ral.status.set(cap=0xF)
    await reg(env, 2, "cnt").set(0x5A5A)
    await blip()
    await env.ral.status.wait_for(cap=0b100, timeout_clks=100)
    await reg(env, 2, "cmp").expect(0x5A5A)
    cover_event("capture_one_clock")

    await env.ral.prescale.set(0)
    await ClockCycles(env.clk, 256 * PASS)
    await reg(env, 2, "top").set(0)
    await reg(env, 2, "cnt").set(0)
    await env.ral.ctrl_set.set(run=0b100)
    await env.ral.status.wait_for(wrap=0b100, timeout_clks=200)
    await env.ral.status.expect(cap=0b100, wrap=0b100)
    assert int(dut.irq.value) == 0b100
    cover_event("irq_wrap_and_cap")
    await env.ral.status.set(wrap=0b100)
    await env.ral.ctrl_clr.set(run=0b100)
    await env.ral.status.set(wrap=0b100)
    assert int(dut.irq.value) == 0b100
    await env.ral.status.set(cap=0b100)
    await ClockCycles(env.clk, 2)
    assert int(dut.irq.value) == 0


@block_test
async def test_gate(dut):
    """With GATE = 1 a running channel counts only while the selected
    input is high: no change while low, about one tick per 16 clocks while
    high. Each channel on its own input."""
    env, pins = await start(dut)
    for c in range(CH):
        insel = 2 * c + 1
        await env.ral.ctrl.set(run=0)
        await configure(env, c, 0xFFFF, 0, cnt=1000, gate=1, insel=insel)
        await env.ral.ctrl_set.set(run=1 << c)
        await ClockCycles(env.clk, 20 * PASS)
        await reg(env, c, "cnt").expect(1000)
        pins.set(insel ^ 1, 1)
        await ClockCycles(env.clk, 20 * PASS)
        await reg(env, c, "cnt").expect(1000)
        cover_event("gate_blocks")
        pins.set(insel, 1)
        await ClockCycles(env.clk, 20 * PASS)
        pins.set(insel, 0)
        await ClockCycles(env.clk, 4)
        got = (await reg(env, c, "cnt").get()).cnt
        assert 1000 - 22 <= got <= 1000 - 18, f"ch{c}: gated count {1000 - got}"
        await ClockCycles(env.clk, 10 * PASS)
        await reg(env, c, "cnt").expect(got)
        pins.all(0)
        cover_insel(insel)
        cover_mode("gate", c)


@block_test
async def test_write_while_running(dut):
    """CNT and CMP written while the channel runs take effect: CNT reads
    back from the new value, and a new CMP changes the PWM high time."""
    env, pins = await start(dut)
    await configure(env, 0, 9, 3)
    await env.ral.ctrl_set.set(run=1)
    await ClockCycles(env.clk, 4 * 160)
    s = await samples(env, 480)
    assert sum(bit(v, 0) for v in s) == 3 * 48
    await reg(env, 0, "cmp").set(6)
    cover_event("write_cmp_running")
    await ClockCycles(env.clk, 4 * 160)
    s = await samples(env, 480)
    assert sum(bit(v, 0) for v in s) == 3 * 96
    await reg(env, 0, "top").set(0xFFFF)
    await reg(env, 0, "cnt").set(0x4000)
    cover_event("write_cnt_running")
    await ClockCycles(env.clk, 20 * PASS)
    got = (await reg(env, 0, "cnt").get()).cnt
    assert 0x4000 - 40 <= got < 0x4000 - 5, hex(got)
    cover_event("ring_write_running")


@block_test
async def test_timebase(dut):
    """TIME counts one per clock from reset (starting near 0), a read
    returns the value at the access strobe (two reads separated by N extra
    clocks differ by N more), writes to TIME have no effect, and it wraps
    at 2^32."""
    env, pins = await start(dut)
    await env.reset()
    t0 = (await env.ral.time.get()).time
    assert t0 < 300, t0
    a = (await env.ral.time.get()).time
    b = (await env.ral.time.get()).time
    base = b - a
    assert 20 < base < 200, base
    gaps = {}
    for n in (1, 100, 1000, 3):
        x = (await env.ral.time.get()).time
        await ClockCycles(env.clk, n)
        y = (await env.ral.time.get()).time
        gaps[n] = y - x
    for n in (100, 1000, 3):
        assert gaps[n] - gaps[1] == n - 1, f"{gaps[n]} for {n} extra clocks, {gaps[1]} for 1"
    await env.bus.write(0x80, 0)
    z = (await env.ral.time.get()).time
    assert z > b
    dut.u_dut.time_q.value = 0xFFFF_FF00
    await ClockCycles(env.clk, 2)
    hi = (await env.ral.time.get()).time
    assert hi >= 0xFFFF_FF00
    await ClockCycles(env.clk, 300)
    lo = (await env.ral.time.get()).time
    assert lo < 0x1000, hex(lo)
    cover_event("time_wrap")


@block_test
async def test_timecmp(dut):
    """TIMECMP resets to 0xFFFFFFFF. STATUS.TCMP and irq_time set at the
    end of the clock in which TIME equals TIMECMP, hold, and clear by a
    write of 1 to STATUS bit 8 or by a TIMECMP write; the compare is
    equality only, so a value TIME has passed matches only after the
    wrap."""
    env, pins = await start(dut)
    await env.ral.timecmp.expect(0xFFFF_FFFF)
    await env.ral.status.expect(tcmp=0)

    async def match(target, ahead):
        await env.ral.timecmp.set(target)
        dut.u_dut.time_q.value = target - ahead
        seen = None
        for _ in range(ahead + 8):
            await RisingEdge(env.clk)
            await ReadOnly()
            t = int(dut.u_dut.time_q.value)
            f = int(dut.irq_time.value)
            if f and seen is None:
                seen = t
            if t <= target:
                assert f == 0, f"flag set early at TIME {t:#x}, TIMECMP {target:#x}"
        assert seen == target + 1, f"flag first seen at TIME {seen}, TIMECMP {target:#x}"

    await match(0x1234, 5)
    cover_event("tcmp_match")
    await env.ral.status.expect(tcmp=1)
    await ClockCycles(env.clk, 100)
    assert dut.irq_time.value == 1
    cover_event("irq_time")
    await env.ral.status.set(tcmp=1)
    await ClockCycles(env.clk, 2)
    assert dut.irq_time.value == 0
    await env.ral.status.expect(tcmp=0)
    cover_event("tcmp_clear_status")
    await match(0x0102_0304, 4)
    await env.ral.timecmp.set(0xFFFF_FFFF)
    await ClockCycles(env.clk, 2)
    assert dut.irq_time.value == 0
    await env.ral.status.expect(tcmp=0)
    cover_event("tcmp_clear_write")

    await env.ral.timecmp.set(0x40)
    dut.u_dut.time_q.value = 0x1000
    await ClockCycles(env.clk, 300)
    assert dut.irq_time.value == 0
    cover_event("tcmp_past")
    dut.u_dut.time_q.value = 0xFFFF_FFF0
    await ClockCycles(env.clk, 100)
    assert dut.irq_time.value == 1
    await env.ral.status.expect(tcmp=1)
    cover_event("tcmp_wrap")
    await env.ral.status.set(tcmp=1)

    await env.ral.status.set(wrap=0xF, cap=0xF)
    assert int(dut.irq.value) == 0


@block_test
async def test_timecmp_byte_lanes(dut):
    """A byte or half-word write to TIMECMP changes only the selected
    bytes; unselected bytes of the same frame are ignored."""
    env, pins = await start(dut)
    await env.bus.write(0x84, 0xAABB_CCDD)
    await env.ral.timecmp.expect(0xAABB_CCDD)
    await env.bus.write(0x84, 0x1122_3344, sel=0b0001)
    await env.ral.timecmp.expect(0xAABB_CC44)
    await env.bus.write(0x84, 0x1122_3344, sel=0b0010)
    await env.ral.timecmp.expect(0xAABB_3344)
    await env.bus.write(0x84, 0x1122_5566, sel=0b0100)
    await env.ral.timecmp.expect(0xAA22_3344)
    await env.bus.write(0x84, 0x7788_5566, sel=0b1000)
    await env.ral.timecmp.expect(0x7722_3344)
    await env.bus.write(0x84, 0x0000_FEED, sel=0b0011)
    await env.ral.timecmp.expect(0x7722_FEED)
    await env.bus.write(0x84, 0x9999_0000, sel=0b1100)
    await env.ral.timecmp.expect(0x9999_FEED)
    assert (await env.bus.read(0x84, sel=0b0010)) & 0xFF00 == 0xFE00
    assert (await env.bus.read(0x84, sel=0b0011)) & 0xFFFF == 0xFEED
    cover_event("byte_lanes")


@block_test
async def test_address_decode(dut):
    """Only address bits [7:2] are decoded: the register block repeats
    in the 4 KB window. Offsets 0x0C, 0x50-0x7F and 0x90-0xFF read 0 and
    writes to them change nothing."""
    env, pins = await start(dut)
    await env.ral.prescale.set(0x5A)
    await env.ral.timecmp.set(0x1357_9BDF)
    await reg(env, 2, "top").set(0x2468)
    await reg(env, 1, "cfg").set(oneshot=1, insel=3)
    assert await env.bus.read(0x108) == 0x5A
    assert await env.bus.read(0xF08) == 0x5A
    assert await env.bus.read(0x984) == 0x1357_9BDF
    assert await env.bus.read(0x438) == 0x2468
    await env.bus.write(0x208, 0x11)
    await env.ral.prescale.expect(0x11)
    await env.bus.write(0xA88, 0x6)
    await env.ral.ctrl.expect(run=6)
    cover_event("alias")
    await env.ral.ctrl.set(run=0)
    holes = [0x0C] + list(range(0x50, 0x80, 4)) + list(range(0x90, 0x100, 4))
    for a in holes:
        assert await env.bus.read(a) == 0, f"offset {a:#x}"
    cover_event("hole_read")
    for a in holes:
        await env.bus.write(a, 0xFFFF_FFFF)
    cover_event("hole_write")
    await env.ral.ctrl.expect(run=0)
    await env.ral.status.expect(0)
    await env.ral.prescale.expect(0x11)
    await env.ral.timecmp.expect(0x1357_9BDF)
    await reg(env, 2, "top").expect(0x2468)
    await reg(env, 1, "cfg").expect(oneshot=1, insel=3)
    await reg(env, 0, "cfg").expect(0)
    assert int(dut.irq.value) == 0 and dut.irq_time.value == 0


@block_test
async def test_cfg_fields(dut):
    """CFG stores all eleven bits (including the spare bits 7:5) and a
    channel's CFG does not leak into another channel's."""
    env, pins = await start(dut)
    await reg(env, 2, "cfg").set(0x7FF)
    await env.bus.write(0x30, 0xFFFF_F800)
    await reg(env, 2, "cfg").expect(0)
    await reg(env, 1, "cfg").set(oneshot=1, spare=5, insel=6)
    await reg(env, 1, "cfg").expect(oneshot=1, spare=5, insel=6, invert=0, capen=0, gate=0)
    await reg(env, 0, "cfg").expect(0)
    await reg(env, 3, "cfg").expect(0)
    await reg(env, 2, "cfg").expect(0)
    assert await env.bus.read(0x20) == 0x6A1


@block_test
async def test_reset_mid_operation(dut):
    """A reset while channels run and flags are set clears RUN, STATUS,
    PRESCALE, CFG, TIMECMP and the interrupt outputs and restarts TIME."""
    env, pins = await start(dut)
    await env.ral.prescale.set(3)
    for c in range(CH):
        await configure(env, c, 0, 0, cnt=0, invert=1, spare=3)
    await env.ral.ctrl_set.set(run=0xF)
    await env.ral.timecmp.set(0x10)
    dut.u_dut.time_q.value = 0
    await ClockCycles(env.clk, 4 * PASS * 4)
    assert int(dut.irq.value) == 0xF and dut.irq_time.value == 1
    await env.reset()
    assert (await env.ral.time.get()).time < 150
    assert int(dut.irq.value) == 0 and dut.irq_time.value == 0
    assert dut.timer_out.value == 0xF0
    await env.ral.ctrl.expect(run=0)
    await env.ral.status.expect(0)
    await env.ral.prescale.expect(0)
    await env.ral.timecmp.expect(0xFFFF_FFFF)
    for c in range(CH):
        await reg(env, c, "cfg").expect(0)
    cover_event("reset_mid")
