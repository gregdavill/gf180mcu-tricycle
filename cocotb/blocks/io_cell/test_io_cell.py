# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, Edge, FallingEdge, RisingEdge, Timer
from cocotb.utils import get_sim_time
from cocotb_coverage.coverage import CoverCross, CoverPoint

from env import PERIOD_NS, block_test

VARIANT = os.environ.get("BLOCK_VARIANT", "ddr")
DDR_OUT = VARIANT in ("ddr", "ddr_out")
DDR_IN = VARIANT in ("ddr", "ddr_in")
HALF = PERIOD_NS // 2


@CoverPoint("io_cell.func.variant", bins=["ddr", "sdr", "ddr_out", "ddr_in"])
def cover_variant(v):
    pass


def out_kind(s):
    rise, fall = s
    if DDR_OUT:
        return f"ddr_{rise}{fall}"
    return f"sdr_{rise}" if rise == fall else f"sdr_{rise}_fall_ignored"


@CoverPoint("io_cell.func.out_phase", xf=out_kind,
            bins=["ddr_00", "ddr_01", "ddr_10", "ddr_11", "sdr_0", "sdr_1",
                  "sdr_0_fall_ignored", "sdr_1_fall_ignored"])
def cover_out(s):
    pass


def in_kind(s):
    hi, lo = s
    if DDR_IN:
        return f"ddr_{hi}{lo}"
    return f"sdr_{lo}" if hi == lo else f"sdr_{lo}_other_phase_ignored"


@CoverPoint("io_cell.func.in_phase", xf=in_kind,
            bins=["ddr_00", "ddr_01", "ddr_10", "ddr_11", "sdr_0", "sdr_1",
                  "sdr_0_other_phase_ignored", "sdr_1_other_phase_ignored"])
def cover_in(s):
    pass


@CoverPoint("io_cell.func.oe_edge", bins=["rise", "fall", "hold_hi", "hold_lo"])
def cover_oe(e):
    pass


@CoverPoint("io_cell.func.event", bins=["reset_in_run", "reset_release", "glitch_free",
                                       "sdr_data_toggles", "input_stable_between_edges"])
def cover_event(e):
    pass


@CoverPoint("io_cell.func.mode", bins=["ddr_out", "sdr_out"], xf=lambda _: "ddr_out" if DDR_OUT else "sdr_out")
@CoverPoint("io_cell.func.in_mode", bins=["ddr_in", "sdr_in"], xf=lambda _: "ddr_in" if DDR_IN else "sdr_in")
@CoverCross("io_cell.func.mode_x_in", items=["io_cell.func.mode", "io_cell.func.in_mode"])
def cover_mode(_):
    pass


def level(sig):
    return int(sig.value)


class Cell:
    """Cycle-accurate driver. A cycle starts 1 ns after a rising edge,
    drives the stimulus that the next rising edge samples and checks the
    outputs of the previous stimulus in both clock phases."""

    def __init__(self, dut):
        self.dut = dut
        self.prev = None
        self.oe_prev = 0

    async def start(self):
        d = self.dut
        d.rst_n.value = 0
        d.o_rise.value = 0
        d.o_fall.value = 0
        d.oe.value = 0
        d.pad_y.value = 0
        cocotb.start_soon(Clock(d.clk, PERIOD_NS, unit="ns").start())
        await ClockCycles(d.clk, 4)
        cover_variant(VARIANT)
        cover_mode(None)

    async def release(self):
        await FallingEdge(self.dut.clk)
        self.dut.rst_n.value = 1
        cover_event("reset_release")
        await RisingEdge(self.dut.clk)
        await Timer(1, "ns")
        self.prev = None
        self.oe_prev = 0

    async def cycle(self, rise, fall, oe, yhi=0, ylo=0, check=True):
        d = self.dut
        d.o_rise.value = rise
        d.o_fall.value = fall
        d.oe.value = oe
        await Timer(2, "ns")
        d.pad_y.value = yhi
        await Timer(2, "ns")
        p = self.prev
        if p and check:
            hi_exp = p["rise"]
            assert level(d.pad_a) == hi_exp, f"pad_a high phase {level(d.pad_a)}, expected {hi_exp}"
            assert level(d.pad_oe) == p["oe"], f"pad_oe {level(d.pad_oe)}, expected {p['oe']}"
            assert level(d.i_rise) == p["ylo"], f"i_rise {level(d.i_rise)}, expected {p['ylo']}"
            fall_exp = p["yhi"] if DDR_IN else p["ylo"]
            assert level(d.i_fall) == fall_exp, f"i_fall {level(d.i_fall)}, expected {fall_exp}"
        await Timer(HALF - 5 + 3, "ns")
        if p and check:
            lo_exp = p["fall"] if DDR_OUT else p["rise"]
            assert level(d.pad_a) == lo_exp, f"pad_a low phase {level(d.pad_a)}, expected {lo_exp}"
            assert level(d.pad_oe) == p["oe"]
        d.pad_y.value = ylo
        if p:
            cover_out((p["rise"], p["fall"]))
            cover_in((p["yhi"], p["ylo"]))
            cover_oe({1: "rise", -1: "fall", 0: "hold_hi" if p["oe"] else "hold_lo"}[p["oe"] - self.oe_prev])
            self.oe_prev = p["oe"]
        self.prev = {"rise": rise, "fall": fall, "oe": oe, "yhi": yhi, "ylo": ylo}
        await RisingEdge(d.clk)
        await Timer(1, "ns")


def rnd():
    return random.randint(0, 1)


@block_test
async def test_reset_values(dut):
    """In reset the output enable and the pad output are 0 (the pad is an
    input), whatever the core drives; they follow the core after release."""
    c = Cell(dut)
    await c.start()
    dut.o_rise.value = 1
    dut.o_fall.value = 1
    dut.oe.value = 1
    await ClockCycles(dut.clk, 3)
    await Timer(2, "ns")
    assert level(dut.pad_oe) == 0 and level(dut.pad_a) == 0
    await FallingEdge(dut.clk)
    await Timer(2, "ns")
    assert level(dut.pad_oe) == 0 and level(dut.pad_a) == 0
    await c.release()
    await c.cycle(1, 1, 1)
    await c.cycle(1, 1, 1)
    assert level(dut.pad_oe) == 1 and level(dut.pad_a) == 1


@block_test
async def test_oe_registered(dut):
    """The output enable reaches pad_oe one rising edge after the core
    drives it and holds until the next edge."""
    c = Cell(dut)
    await c.start()
    await c.release()
    for oe in [1, 1, 0, 0, 1, 0, 1, 1, 0] + [rnd() for _ in range(40)]:
        await c.cycle(rnd(), rnd(), oe)
    await c.cycle(0, 0, 0)
    await c.cycle(0, 0, 0)


@block_test
async def test_output_phases(dut):
    """pad_a carries o_rise for the high phase and o_fall for the low phase
    after the edge that samples them (DDR_OUT = 1); with DDR_OUT = 0 it
    carries o_rise for the whole cycle and o_fall is ignored."""
    c = Cell(dut)
    await c.start()
    await c.release()
    for r, f in [(0, 0), (1, 1), (0, 1), (1, 0), (0, 1), (0, 1), (1, 0), (1, 0), (1, 1), (0, 0)]:
        await c.cycle(r, f, 1)
    for _ in range(200):
        await c.cycle(rnd(), rnd(), rnd())
    await c.cycle(0, 0, 0)
    await c.cycle(0, 0, 0)


@block_test
async def test_glitch_free(dut):
    """pad_a changes only at a clock edge and at most once per edge, and
    its number of changes is the number of changes of the half-cycle data
    sequence (so DDR data at single rate toggles only when the data does)."""
    c = Cell(dut)
    await c.start()
    await c.release()
    changes = []

    async def watch():
        while True:
            await Edge(dut.pad_a)
            changes.append(get_sim_time("ns"))

    w = cocotb.start_soon(watch())
    stim = [(rnd(), rnd()) for _ in range(150)]
    seq = []
    for r, f in stim:
        await c.cycle(r, f, 1, check=False)
        seq += [r, f if DDR_OUT else r]
    await c.cycle(0, 0, 1, check=False)
    await c.cycle(0, 0, 1, check=False)
    w.cancel()
    assert changes
    for t in changes:
        assert t % HALF == 0, f"pad_a changed at {t} ns, off the clock edges"
    assert len(changes) == len(set(changes)), "pad_a changed twice at one edge"
    levels = [0] + seq + [0, 0]
    expected = sum(1 for a, b in zip(levels, levels[1:]) if a != b)
    assert len(changes) == expected, f"{len(changes)} pad_a changes, {expected} expected"
    cover_event("glitch_free")

    changes.clear()
    w = cocotb.start_soon(watch())
    data = [rnd() for _ in range(100)]
    for v in data:
        await c.cycle(v, v, 1, check=False)
    await c.cycle(data[-1], data[-1], 1, check=False)
    w.cancel()
    expected = sum(1 for a, b in zip([0] + data, data) if a != b)
    assert len(changes) == expected, f"{len(changes)} pad_a changes for {expected} data changes"
    cover_event("sdr_data_toggles")


@block_test
async def test_reset_in_run(dut):
    """Reset while driving clears pad_oe at once and pad_a by the next
    falling edge (ADR 0016: q_fall has no reset), and the cell drives again
    from the first rising edge after release."""
    c = Cell(dut)
    await c.start()
    await c.release()
    for _ in range(4):
        await c.cycle(1, 1, 1)
    dut.rst_n.value = 0
    await Timer(1, "ns")
    assert level(dut.pad_oe) == 0
    if not DDR_OUT:
        assert level(dut.pad_a) == 0
    await FallingEdge(dut.clk)
    await Timer(2, "ns")
    assert level(dut.pad_a) == 0 and level(dut.pad_oe) == 0
    await ClockCycles(dut.clk, 3)
    await Timer(2, "ns")
    assert level(dut.pad_a) == 0 and level(dut.pad_oe) == 0
    cover_event("reset_in_run")
    await c.release()
    for _ in range(3):
        await c.cycle(1, 1, 1)
    assert level(dut.pad_oe) == 1 and level(dut.pad_a) == 1


@block_test
async def test_input_capture(dut):
    """i_rise is pad_y at the rising edge; with DDR_IN, i_fall is pad_y at
    the falling edge before it, both visible from the rising edge for a
    full cycle; with DDR_IN = 0, i_fall follows i_rise."""
    c = Cell(dut)
    await c.start()
    await c.release()
    for yhi, ylo in [(0, 0), (1, 1), (0, 1), (1, 0), (1, 0), (0, 1)]:
        await c.cycle(0, 0, 0, yhi, ylo)
    for _ in range(200):
        await c.cycle(0, 0, 0, rnd(), rnd())
    await c.cycle(0, 0, 0)


@block_test
async def test_input_stable_between_edges(dut):
    """Pad changes between the edges do not reach i_rise or i_fall before
    the next rising edge: they are registered, not transparent."""
    c = Cell(dut)
    await c.start()
    await c.release()
    for _ in range(20):
        await c.cycle(0, 0, 0, rnd(), rnd())
        seen = (level(dut.i_rise), level(dut.i_fall))
        dut.pad_y.value = 1 - level(dut.pad_y)
        await Timer(2, "ns")
        assert (level(dut.i_rise), level(dut.i_fall)) == seen
    cover_event("input_stable_between_edges")
