# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import functools
import os
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge

import cov
from ral import Ral
from sbus import SbusDriver, SbusMonitor

PERIOD_NS = 20


class Env:
    """One block harness: clock, reset, an SBUS driver and monitor on the
    harness's sbus_* lanes, the block's RAL and its coverage."""

    def __init__(self, dut, block, prefix="sbus", aw=10, clk="clk", bus_errors=False):
        self.dut = dut
        self.block = block
        self.clk = getattr(dut, clk)
        self.bus = SbusDriver(dut, prefix, self.clk, aw=aw)
        self.ral = Ral(block, self.bus, clock=self.clk)
        self.ral.period_ns = PERIOD_NS
        self.cov = cov.BlockCoverage(block, self.ral, bus_errors=bus_errors)
        self.ral.cov = self.cov
        self.mon = SbusMonitor(dut, prefix, self.clk, aw=aw, callback=self.cov.sample_bus)
        self.log = dut._log

    async def clocks(self, n):
        await ClockCycles(self.clk, n)

    async def reset(self, cycles=10, signals=("rst_n",)):
        for s in signals:
            getattr(self.dut, s).value = 0
        await ClockCycles(self.clk, cycles)
        await FallingEdge(self.clk)
        for s in signals:
            getattr(self.dut, s).value = 1
        await ClockCycles(self.clk, 2)


async def setup(dut, block, *, reset=True, rst=("rst_n",), period_ns=PERIOD_NS, **kwargs):
    """Start the clock, build the Env and (by default) reset the block."""
    cocotb.start_soon(Clock(getattr(dut, kwargs.get("clk", "clk")), period_ns, unit="ns").start())
    env = Env(dut, block, **kwargs)
    env.ral.period_ns = period_ns
    if reset:
        await env.reset(signals=rst)
    return env


def block_test(*dargs, **dkwargs):
    """cocotb.test that exports the coverage database when the test ends
    (pass or fail) to coverage.yml in the test's directory, for the runner
    to merge."""

    def deco(f):
        @functools.wraps(f)
        async def wrapped(dut):
            try:
                await f(dut)
            finally:
                cov.export(Path(os.environ.get("COV_DIR", ".")) / f"coverage_{f.__name__}.yml")
        return cocotb.test(*dargs, **dkwargs)(wrapped)

    if len(dargs) == 1 and callable(dargs[0]) and not dkwargs:
        f, dargs = dargs[0], ()
        return deco(f)
    return deco
