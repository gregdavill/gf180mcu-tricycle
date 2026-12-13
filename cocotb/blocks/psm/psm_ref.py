# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause
"""The PSM assembler and reference model (src/psm/tools/psm), loaded as the
package psmtools: the generated RAL of this block is a package named psm.
Run a program on the reference model, cycle by cycle, against a stimulus."""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TOOLS = ROOT / "src/psm/tools/psm"


def _load():
    if "psmtools" in sys.modules:
        return sys.modules["psmtools"]
    spec = importlib.util.spec_from_file_location(
        "psmtools", TOOLS / "__init__.py", submodule_search_locations=[str(TOOLS)])
    mod = importlib.util.module_from_spec(spec)
    sys.modules["psmtools"] = mod
    spec.loader.exec_module(mod)
    return mod


_load()
isa = importlib.import_module("psmtools.isa")
assemble = importlib.import_module("psmtools.asm").assemble
_sim = importlib.import_module("psmtools.sim")
RX_OVERRUN, Config, Psm, World = _sim.RX_OVERRUN, _sim.Config, _sim.Psm, _sim.World

__all__ = ["isa", "assemble", "Config", "Psm", "World", "Stim", "run_model"]


class Stim:
    """Device model for the reference World: drives the pins in `pins` with
    fn(c) (one value for the whole cycle c, bit n = pin n)."""

    def __init__(self, nets, pins, fn):
        self.nets = nets
        self.pins = pins
        self.fn = fn

    def drive(self, h, w):
        v = self.fn(h // 2)
        return {self.nets[p]: (v >> p) & 1 for p in self.pins}

    def observe(self, h, w):
        pass


def run_model(prog, cfg, num_pins, cycles, tx=(), execs=(), inputs=0, ext=None, idle=None):
    """Run prog on the reference model for `cycles` cycles after EN. Pins in
    the mask `inputs` follow ext(c); the other undriven pins read the
    matching bit of `idle`. Returns (psm, [(oe, rise, fall)] per cycle).

    The model pushes both words when two pushes come in one cycle (an
    autopush and a PUSH) and only counts them in multi_push; the RTL has
    one RX write port and keeps the first (psm.rdl FLAGS.RX_OVERRUN: set
    when two pushes come in the same cycle). run_model does the same: the
    second word goes to psm.dropped and RX_OVERRUN is set. The model's
    check that WIDE fits the pins is skipped: a program may use w32 on X
    and null with 16 pins."""
    psm = Psm(num_pins=num_pins)
    psm.load(prog)
    psm.cfg = cfg
    for w in execs:
        psm.exec_now(w)
    psm.now = -psm.tx_lat
    for w in tx:
        psm.host_push(w)
    psm.now = 0
    idle = ((1 << num_pins) - 1) if idle is None else idle
    world = World()
    nets = {}
    for p in range(num_pins):
        nets[p] = world.net(f"p{p}", pull=None if inputs >> p & 1 else (idle >> p) & 1)
    world.attach(psm, nets)
    pins = [p for p in range(num_pins) if inputs >> p & 1]
    if pins:
        world.add(Stim(nets, pins, ext))
    outs = []
    orig = psm.outputs

    def rec(c):
        r = orig(c)
        outs.append(r)
        return r

    psm.outputs = rec
    push = psm._rx_push
    psm.dropped = []

    def rx_push(word, c):
        if getattr(psm, "pushes", 0) >= 1:
            psm.pushes += 1
            psm.multi_push += 1
            psm.flags |= RX_OVERRUN
            psm.dropped.append(word)
            return
        push(word, c)

    psm._rx_push = rx_push
    psm.now = world.c
    psm.enable()
    world.run(cycles)
    return psm, outs
