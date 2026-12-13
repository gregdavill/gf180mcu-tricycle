# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import os
import random

import cocotb
from cocotb.triggers import ClockCycles, ReadOnly, RisingEdge
from cocotb_coverage.coverage import CoverCross, CoverPoint

import ral_tests
from env import block_test, setup

W = int(os.environ["GPIO_NUM"])
ALT0 = int(os.environ["GPIO_ALT"])
PU0 = int(os.environ["GPIO_PU"])
MASK = (1 << W) - 1
LANES = (W + 7) // 8
EDGE_PINS = [0, 7, 8, 15, 16, W - 1, 3, 11]

OPS = {
    "out": [("assign", 0x00), ("set", 0x04), ("clr", 0x08), ("tog", 0x0C)],
    "dir": [("assign", 0x10), ("set", 0x14), ("clr", 0x18), ("tog", 0x1C)],
    "alt": [("assign", 0x88), ("set", 0x8C), ("clr", 0x90)],
}
OP_REGS = {
    "out": ("out", "out_set", "out_clr", "out_tog"),
    "dir": ("dir", "dir_set", "dir_clr", "dir_tog"),
    "alt": ("alt", "alt_set", "alt_clr"),
}
PAD_ADDR = {"pu": 0x20, "pd": 0x30, "slew": 0x80, "schmit": 0x84}
KNOWN = ({a for ops in OPS.values() for _, a in ops} | set(PAD_ADDR.values())
         | {0x40, 0xA0} | {0x100 + 4 * c for c in range(32)})


@CoverPoint("gpio.func.reg_op", bins=[f"{r}.{o}" for r, ops in OPS.items() for o, _ in ops])
def cover_op(name):
    pass


@CoverPoint("gpio.func.lane_sel", bins=[1, 2, 4, 8, 3, 12, 15])
def cover_sel(sel):
    pass


@CoverPoint("gpio.func.pin", xf=lambda p: "first" if p == 0 else "last" if p == W - 1 else "mid",
            bins=["first", "mid", "last"])
def cover_pin(p):
    pass


@CoverPoint("gpio.func.irq_mode", xf=lambda m, i, ln: m, bins=["off", "level", "edge", "both"])
@CoverPoint("gpio.func.irq_inv", xf=lambda m, i, ln: i, bins=[0, 1])
@CoverPoint("gpio.func.irq_line", xf=lambda m, i, ln: ln, bins=[0, 1, 2, 3])
@CoverCross("gpio.func.irq_mode_x_inv", items=["gpio.func.irq_mode", "gpio.func.irq_inv"])
@CoverCross("gpio.func.irq_mode_x_line", items=["gpio.func.irq_mode", "gpio.func.irq_line"])
def cover_cfg(mode, inv, line):
    pass


PAD_BINS = [f"{k}_{s}_{v}" for k in ("out", "dir") for s in ("gpio", "alt") for v in (0, 1)]
PAD_BINS += ["alt_in_0", "alt_in_1", "alt_in_blocked"]


@CoverPoint("gpio.func.pad_source", bins=PAD_BINS)
def cover_pad(name):
    pass


EVENTS = ["wo_read", "pend_w1c_level_noop", "pend_w1c_edge", "edge_wrong_ignored",
          "cfg_clears_pend", "off_clears", "multi_pin_or", "cfg_other_unchanged",
          "unmapped_read", "unmapped_write", "reset_mid", "irq_race", "in_write_ignored",
          "upper_bits_ignored", "alias_reads_base", "pu_reset", "cfg_lanes", "pend_lanes"]


@CoverPoint("gpio.func.event", bins=EVENTS)
def cover_event(e):
    pass


class Pins:
    def __init__(self, dut):
        self.dut = dut
        self.v = 0
        dut.pin_in.value = 0
        dut.alt_out.value = 0
        dut.alt_dir.value = 0

    def set(self, p, level):
        self.v = (self.v | (1 << p)) if level else (self.v & ~(1 << p))
        self.dut.pin_in.value = self.v

    def put(self, v):
        self.v = v & MASK
        self.dut.pin_in.value = self.v


async def start(dut):
    pins = Pins(dut)
    env = await setup(dut, "gpio")
    return env, pins


def val(sig):
    return int(sig.value)


def apply(op, old, data):
    if op == "assign":
        return data
    if op == "set":
        return old | data
    if op == "clr":
        return old & ~data
    return old ^ data


def lane_mask(sel):
    m = 0
    for i in range(4):
        if sel >> i & 1:
            m |= 0xFF << (8 * i)
    return m & MASK


async def clocks(env, n=4):
    await ClockCycles(env.clk, n)


@block_test
async def test_reset_values(dut):
    """Registers read their RDL reset values (OUT, DIR, ALT = ALT_RESET,
    IRQ_PEND = 0) and the pad outputs idle at the variant's reset: PU =
    PU_RESET, PD = 0, slew and Schmitt trigger on for every pin, nothing
    driven, no interrupt, io_alt = ALT_RESET. Write-only registers read 0."""
    env, pins = await start(dut)
    checked = await ral_tests.check_reset(env.ral)
    assert {"gpio.out", "gpio.dir", "gpio.alt", "gpio.irq_pend"} <= set(checked)
    assert val(dut.pad_pu) == PU0 and val(dut.pad_pd) == 0
    assert val(dut.pad_slew) == MASK and val(dut.pad_schmit) == MASK
    assert val(dut.pad_out) == 0 and val(dut.pad_dir) == 0
    assert val(dut.alt) == ALT0 and val(dut.irq) == 0
    assert val(dut.alt_in) == 0
    for r in ("pu", "pd", "slew", "schmit"):
        assert await env.bus.read(PAD_ADDR[r]) == 0
    cover_event("wo_read")
    cover_event("pu_reset")


@block_test
async def test_bit_bash(dut):
    """OUT, DIR and ALT hold every walking-one and pattern for all pins of
    the variant, with bits above the last pin reading 0."""
    env, pins = await start(dut)
    bashed = await ral_tests.bit_bash(env.ral)
    assert set(bashed) == {"gpio.out", "gpio.dir", "gpio.alt"}, bashed


@block_test
async def test_out_dir_ops(dut):
    """OUT and DIR: a write assigns, _SET sets, _CLR clears and _TOG
    inverts only the bits written as 1 (random sequences against a model);
    all four read back the register and OUT/DIR reach the pads when ALT =
    0. Bits above the last pin are not stored."""
    env, pins = await start(dut)
    await env.ral.alt.set(0)
    for name, pad in (("out", dut.pad_out), ("dir", dut.pad_dir)):
        base = getattr(env.ral, OP_REGS[name][0])
        model = 0
        for step in range(60):
            op = ("assign", "set", "clr", "tog")[step % 4 if step < 8 else random.randrange(4)]
            data = random.getrandbits(32)
            if step == 0:
                data = 0xFFFF_FFFF
            reg = getattr(env.ral, OP_REGS[name][("assign", "set", "clr", "tog").index(op)])
            await reg.set(data)
            model = apply(op, model, data & MASK) & MASK
            await base.expect(model)
            assert val(pad) == model, f"{name} {op}: pad {val(pad):#x}, model {model:#x}"
            cover_op(f"{name}.{op}")
            if step % 9 == 0:
                for alias in OP_REGS[name][1:]:
                    await getattr(env.ral, alias).expect(model)
                cover_event("alias_reads_base")
        await base.set(0xFFFF_FFFF)
        await base.expect(MASK)
        cover_event("upper_bits_ignored")
        await base.set(0)
    await env.ral.out_set.set(0)
    await env.ral.out.expect(0)
    await env.ral.dir_clr.set(0xFFFF_FFFF)
    await env.ral.dir.expect(0)
    for p in (0, W - 1, W // 2):
        await env.ral.out_tog.set(1 << p)
        await env.ral.out.expect(1 << p)
        await env.ral.out_tog.set(1 << p)
        await env.ral.out.expect(0)
        cover_pin(p)
    await env.ral.out_clr.set(0xFFFF_FFFF)


@block_test
async def test_byte_lanes(dut):
    """Writes to OUT, DIR and ALT and their SET, CLR and TOG aliases change
    only the pins in the written byte lanes: every lane mask against a model,
    including lanes above the last pin of the variant."""
    env, pins = await start(dut)
    await env.ral.alt.set(0)
    sels = list(range(1, 16))
    for name in ("out", "dir", "alt"):
        base = getattr(env.ral, name)
        model = 0
        for rep in range(2):
            for sel in sels:
                op, addr = random.choice(OPS[name])
                data = random.getrandbits(32)
                await env.bus.write(addr, data, sel=sel)
                lm = lane_mask(sel)
                model = (model & ~lm | data & lm) if op == "assign" else apply(op, model, data & lm)
                model &= MASK
                got = (await base.get()).__int__()
                assert got == model, f"{name} {op} sel {sel:#x} data {data:#x}: {got:#x}, model {model:#x}"
                cover_sel(sel)
                cover_op(f"{name}.{op}")
        await base.set(0)
        if name == "alt":
            await base.set(0)
    await env.ral.out.set(0x00C3_A55A & MASK)
    assert await env.bus.read(0x00, sel=0b0001) & 0xFF == 0x5A
    assert await env.bus.read(0x00, sel=0b0010) & 0xFF00 == 0xA500
    assert await env.bus.read(0x00, sel=0b0011) & 0xFFFF == 0xA55A
    await env.ral.out.set(0)
    await env.bus.write(0x00, 0xFFFF_FFFF, sel=0b0001)
    await env.ral.out.expect(0xFF & MASK)
    await env.bus.write(0x00, 0xFFFF_FFFF, sel=0b1000)
    await env.ral.out.expect((0xFF | 0xFF00_0000) & MASK)
    await env.bus.write(0x00, 0, sel=0b1111)
    await env.bus.write(0x04, 0x0A0B_0C0D, sel=0b0110)
    await env.ral.out.expect(0x000B_0C00 & MASK)
    await env.bus.write(0x0C, 0xFFFF_FFFF, sel=0b0010)
    await env.ral.out.expect(0x000B_F300 & MASK)
    await env.bus.write(0x08, 0xFFFF_FFFF, sel=0b0100)
    await env.ral.out.expect(0x0000_F300 & MASK)
    await env.ral.out.set(0)


@block_test
async def test_pad_config(dut):
    """PU, PD, SLEW and SCHMIT are write-only registers that drive the pad
    configuration outputs: a write sets the selected byte lanes of exactly
    that output, reads return 0 and the other outputs do not change."""
    env, pins = await start(dut)
    model = {"pu": PU0, "pd": 0, "slew": MASK, "schmit": MASK}
    pads = {"pu": dut.pad_pu, "pd": dut.pad_pd, "slew": dut.pad_slew, "schmit": dut.pad_schmit}
    changes = {k: 0 for k in pads}

    async def watch(k):
        last = val(pads[k])
        while True:
            await RisingEdge(env.clk)
            v = val(pads[k])
            if v != last:
                changes[k] += 1
            last = v

    for k in pads:
        cocotb.start_soon(watch(k))
    for name in pads:
        reg = getattr(env.ral, name)
        for pat in (0xFFFF_FFFF, 0x5555_5555, 0xAAAA_AAAA, 0):
            await reg.set(pat)
            model[name] = pat & MASK
            assert {k: val(p) for k, p in pads.items()} == model, name
        cover_event("wo_read")
        assert await env.bus.read(PAD_ADDR[name]) == 0
        for sel in range(1, 16):
            data = random.getrandbits(32)
            await env.bus.write(PAD_ADDR[name], data, sel=sel)
            m = lane_mask(sel)
            model[name] = (model[name] & ~m | data & m) & MASK
            assert {k: val(p) for k, p in pads.items()} == model, f"{name} sel {sel:#x}"
            assert await env.bus.read(PAD_ADDR[name]) == 0
            cover_sel(sel)
    await env.ral.pu.set(PU0)
    await env.ral.pd.set(0)
    await env.ral.slew.set(MASK)
    await env.ral.schmit.set(MASK)
    assert {k: val(p) for k, p in pads.items()} == {"pu": PU0, "pd": 0, "slew": MASK, "schmit": MASK}
    before = dict(changes)
    await env.ral.out.set(0xFFFF_FFFF)
    await env.ral.dir.set(0xFFFF_FFFF)
    await env.ral.alt.set(0)
    await env.ral.irq_cfg[3].set(0xFFFF_FFFF)
    await ClockCycles(env.clk, 4)
    assert changes == before, "pad configuration changed by an unrelated write"
    await env.ral.out.set(0)
    await env.ral.dir.set(0)


@block_test
async def test_input_sampling(dut):
    """IN shows the level of every pin (walking ones, patterns, random)
    as it was at the read, bits above the last pin read 0, and a write to
    IN changes nothing."""
    env, pins = await start(dut)
    pats = [0, MASK, 0x5555_5555 & MASK, 0xAAAA_AAAA & MASK]
    pats += [1 << i for i in range(W)] + [random.getrandbits(W) for _ in range(6)]
    for pat in pats:
        pins.put(pat)
        await clocks(env, 3)
        assert await env.bus.read(0x40) == pat, f"IN for pins {pat:#x}"
    pins.put(0x1234_5678)
    await clocks(env, 3)
    pad_before = (val(dut.pad_out), val(dut.pad_dir), val(dut.pad_pu), val(dut.alt))
    await env.bus.write(0x40, 0xFFFF_FFFF)
    await env.ral.out.expect(0)
    assert (val(dut.pad_out), val(dut.pad_dir), val(dut.pad_pu), val(dut.alt)) == pad_before
    await env.ral.register_in.expect(0x1234_5678 & MASK)
    cover_event("in_write_ignored")
    pins.put(0)
    await clocks(env, 3)
    await env.ral.register_in.expect(0)
    pins.put(1 << (W - 1))
    await clocks(env, 3)
    await env.ral.register_in.expect(1 << (W - 1))
    cover_pin(W - 1)


@block_test
async def test_alt_functions(dut):
    """ALT = 1 hands a pin to its alternate function: the pad output and
    direction come from alt_out and alt_dir, ALT = 0 from OUT and DIR;
    alt_in follows the pin only while ALT = 1; io_alt is ALT. Random
    vectors cover every combination on every pin. ALT_SET and ALT_CLR
    change only the bits written as 1."""
    env, pins = await start(dut)
    for it in range(24):
        alt = random.getrandbits(W) if it > 3 else (0, MASK, 0x5555_5555 & MASK, 0xAAAA_AAAA & MASK)[it]
        out, dr = random.getrandbits(W), random.getrandbits(W)
        ao, ad, pin = random.getrandbits(W), random.getrandbits(W), random.getrandbits(W)
        await env.ral.alt.set(alt)
        await env.ral.out.set(out)
        await env.ral.dir.set(dr)
        dut.alt_out.value = ao
        dut.alt_dir.value = ad
        pins.put(pin)
        await clocks(env, 2)
        assert val(dut.alt) == alt
        assert val(dut.pad_out) == (alt & ao | ~alt & out) & MASK
        assert val(dut.pad_dir) == (alt & ad | ~alt & dr) & MASK
        assert val(dut.alt_in) == alt & pin
        for p in range(W):
            a = alt >> p & 1
            cover_pad(f"out_{'alt' if a else 'gpio'}_{(ao if a else out) >> p & 1}")
            cover_pad(f"dir_{'alt' if a else 'gpio'}_{(ad if a else dr) >> p & 1}")
            if a:
                cover_pad(f"alt_in_{pin >> p & 1}")
            elif pin >> p & 1:
                cover_pad("alt_in_blocked")
    await env.ral.alt.set(0x0000_00F0 & MASK)
    await env.ral.alt_set.set(0x0000_0F0F)
    await env.ral.alt.expect(0xFFF & MASK)
    cover_op("alt.set")
    await env.ral.alt_clr.set(0x0000_00FF)
    await env.ral.alt.expect(0xF00 & MASK)
    await env.ral.alt_clr.set(0x0000_000F)
    await env.ral.alt.expect(0xF00 & MASK)
    await env.ral.alt_set.expect(0xF00 & MASK)
    await env.ral.alt_clr.expect(0xF00 & MASK)
    cover_op("alt.clr")
    assert val(dut.alt) == 0xF00 & MASK
    dut.alt_out.value = 0
    dut.alt_dir.value = 0
    await env.ral.alt.set(0)
    await env.ral.out.set(0)
    await env.ral.dir.set(0)


async def irq_sweep_case(env, pins, c, p):
    mode, inv, line = c & 3, c >> 2 & 1, c >> 3
    dut = env.dut
    bit = 1 << p
    want_line = 1 << line
    idle = 0 if mode == 3 else inv
    pins.set(p, idle)
    await clocks(env)
    await env.ral.irq_cfg[c].set(bit)
    await clocks(env)
    await env.ral.irq_pend.expect(0)
    assert val(dut.irq) == 0
    active = 1 - idle
    if mode == 0:
        for lvl in (active, idle, active, idle):
            pins.set(p, lvl)
            await clocks(env)
            assert val(dut.irq) == 0
        await env.ral.irq_pend.expect(0)
    elif mode == 1:
        pins.set(p, active)
        await clocks(env)
        await env.ral.irq_pend.expect(bit)
        assert val(dut.irq) == want_line
        await env.ral.irq_pend.set(bit)
        await clocks(env)
        await env.ral.irq_pend.expect(bit)
        assert val(dut.irq) == want_line
        cover_event("pend_w1c_level_noop")
        pins.set(p, idle)
        await clocks(env)
        await env.ral.irq_pend.expect(0)
        assert val(dut.irq) == 0
    elif mode == 2:
        pins.set(p, active)
        await clocks(env)
        pins.set(p, idle)
        await clocks(env)
        await env.ral.irq_pend.expect(bit)
        assert val(dut.irq) == want_line
        await env.ral.irq_pend.set(bit)
        await clocks(env)
        await env.ral.irq_pend.expect(0)
        assert val(dut.irq) == 0
        cover_event("pend_w1c_edge")
        pins.set(p, active)
        await clocks(env)
        await env.ral.irq_pend.set(bit)
        pins.set(p, idle)
        await clocks(env)
        await env.ral.irq_pend.expect(0)
        assert val(dut.irq) == 0
        cover_event("edge_wrong_ignored")
    else:
        for lvl in (1, 0):
            pins.set(p, lvl)
            await clocks(env)
            await env.ral.irq_pend.expect(bit)
            assert val(dut.irq) == want_line
            await env.ral.irq_pend.set(bit)
            await clocks(env)
            await env.ral.irq_pend.expect(0)
            assert val(dut.irq) == 0
        cover_event("pend_w1c_edge")
    cover_cfg(("off", "level", "edge", "both")[mode], inv, line)
    cover_pin(p)
    await env.ral.irq_cfg[0].set(bit)
    pins.set(p, 0)
    await clocks(env)


@block_test
async def test_irq_configurations(dut):
    """Each of the 32 IRQ_CFG registers: MODE = c[1:0] (off, level, edge,
    both), INV = c[2] (level: low; edge: falling; none for both) and LINE =
    c[4:3] select the behaviour of the pin written as 1: level pins follow
    the input and ignore a write of 1 to IRQ_PEND, edge pins latch, hold
    after the input returns, clear on a write of 1 and ignore the opposite
    edge, and the interrupt appears only on the pin's line."""
    env, pins = await start(dut)
    for c in range(32):
        await irq_sweep_case(env, pins, c, EDGE_PINS[c % len(EDGE_PINS)])
    for c in (1, 5, 2, 6, 3, 7):
        for p in (0, W - 1):
            await irq_sweep_case(env, pins, c, p)


@block_test
async def test_irq_lines(dut):
    """Pins on one line are ORed: the line stays high until all are
    cleared, and the four lines are independent of each other."""
    env, pins = await start(dut)
    a, b, c3 = 2, 9, W - 1
    await env.ral.irq_cfg[0b00_010].set(1 << a | 1 << b)
    await env.ral.irq_cfg[0b11_010].set(1 << c3)
    await clocks(env)
    pins.set(a, 1)
    await clocks(env)
    assert val(dut.irq) == 0b0001
    pins.set(b, 1)
    pins.set(c3, 1)
    await clocks(env)
    assert val(dut.irq) == 0b1001
    await env.ral.irq_pend.expect(1 << a | 1 << b | 1 << c3)
    await env.ral.irq_pend.set(1 << a)
    await clocks(env)
    assert val(dut.irq) == 0b1001
    cover_event("multi_pin_or")
    await env.ral.irq_pend.set(1 << b)
    await clocks(env)
    assert val(dut.irq) == 0b1000
    await env.ral.irq_pend.set(1 << c3)
    await clocks(env)
    assert val(dut.irq) == 0
    for line in range(4):
        await env.ral.irq_cfg[line << 3 | 0b001].set(1 << (line + 12))
    pins.put(0xF << 12)
    await clocks(env)
    assert val(dut.irq) == 0xF
    pins.put(0b0101 << 12)
    await clocks(env)
    assert val(dut.irq) == 0b0101
    pins.put(0)
    await env.ral.irq_cfg[0].set(MASK)
    await clocks(env)
    assert val(dut.irq) == 0


@block_test
async def test_irq_cfg_scope(dut):
    """An IRQ_CFG write configures only the pins written as 1 and clears
    only their pending bits: other pins keep configuration and pending
    state. Byte lanes of the write and of IRQ_PEND select pins likewise."""
    env, pins = await start(dut)
    a, b = 4, 5
    await env.ral.irq_cfg[0b01_010].set(1 << a | 1 << b)
    pins.set(a, 1)
    pins.set(b, 1)
    await clocks(env)
    await env.ral.irq_pend.expect(1 << a | 1 << b)
    await env.ral.irq_cfg[0b10_010].set(1 << a)
    await clocks(env)
    await env.ral.irq_pend.expect(1 << b)
    assert val(dut.irq) == 0b0010
    cover_event("cfg_clears_pend")
    pins.set(a, 0)
    pins.set(b, 0)
    await clocks(env)
    pins.set(a, 1)
    pins.set(b, 1)
    await clocks(env)
    assert val(dut.irq) == 0b0110, "pin a on line 2, pin b still on line 1"
    cover_event("cfg_other_unchanged")
    await env.ral.irq_cfg[0].set(1 << b)
    await clocks(env)
    assert val(dut.irq) == 0b0100
    await env.ral.irq_pend.expect(1 << a)
    cover_event("off_clears")
    await env.ral.irq_cfg[0].set(MASK)
    pins.put(0)

    lo, hi = 1, 12
    await env.ral.irq_cfg[0b00_010].set(1 << lo | 1 << hi)
    pins.set(lo, 1)
    pins.set(hi, 1)
    await clocks(env)
    await env.ral.irq_pend.expect(1 << lo | 1 << hi)
    await env.bus.write(0xA0, 0xFFFF_FFFF, sel=0b0001)
    await env.ral.irq_pend.expect(1 << hi)
    await env.bus.write(0xA0, 0xFFFF_FFFF, sel=0b0100)
    await env.ral.irq_pend.expect(1 << hi)
    cover_event("pend_lanes")
    await env.bus.write(0xA0, 0xFFFF_FFFF, sel=0b0010)
    await env.ral.irq_pend.expect(0)
    pins.put(0)
    await env.ral.irq_cfg[0].set(MASK)
    await clocks(env)
    await env.bus.write(0x100 + 4 * 0b00_010, 1 << 8 | 1 << 2, sel=0b0001)
    pins.set(8, 1)
    pins.set(2, 1)
    await clocks(env)
    await env.ral.irq_pend.expect(1 << 2)
    pins.put(0)
    await env.bus.write(0x100 + 4 * 0b00_010, 1 << 8 | 1 << 2, sel=0b0010)
    await clocks(env)
    await env.ral.irq_pend.expect(1 << 2)
    pins.set(8, 1)
    await clocks(env)
    await env.ral.irq_pend.expect(1 << 2 | 1 << 8)
    cover_event("cfg_lanes")
    await env.ral.irq_cfg[0].set(MASK)
    pins.put(0)
    await clocks(env)
    await env.ral.irq_pend.expect(0)


@block_test
async def test_irq_edge_clear_race(dut):
    """An edge in the same clock as the write that clears IRQ_PEND wins:
    the pin stays pending. Edges one clock before the clear are cleared
    with it and edges after it stay pending. The clear clock is taken from
    the cell."""
    env, pins = await start(dut)
    p = 5
    cell = dut.u_dut.gen_pin[p].u_cell
    await env.ral.irq_cfg[0b00_010].set(1 << p)
    hit = set()
    for d in range(28, 72):
        pins.set(p, 1)
        await clocks(env)
        pins.set(p, 0)
        await clocks(env)
        await env.ral.irq_pend.expect(1 << p)
        marks = {}
        state = {"n": 0}

        async def monitor():
            while True:
                await RisingEdge(env.clk)
                await ReadOnly()
                state["n"] += 1
                if val(cell.clr) and "clr" not in marks:
                    marks["clr"] = state["n"]
                if val(cell.edge_ev) and "edge" not in marks:
                    marks["edge"] = state["n"]

        async def edge():
            await ClockCycles(env.clk, d)
            pins.set(p, 1)

        m = cocotb.start_soon(monitor())
        e = cocotb.start_soon(edge())
        await env.bus.write(0xA0, 1 << p)
        await e
        await clocks(env, 6)
        m.cancel()
        pend = (await env.ral.irq_pend.get()).pend >> p & 1
        assert "clr" in marks, "no clear seen"
        pins.set(p, 0)
        await clocks(env)
        if "edge" in marks:
            want = int(marks["edge"] >= marks["clr"])
            assert pend == want, f"edge at {marks['edge']}, clear at {marks['clr']}: pend {pend}"
            if marks["edge"] == marks["clr"]:
                hit.add(d)
        await env.ral.irq_pend.set(1 << p)
    assert hit, "no trial put the edge in the clock of the clear"
    cover_event("irq_race")


@block_test
async def test_unmapped(dut):
    """Offsets with no register read 0 and writes to them change nothing;
    this includes the gaps between registers, the unused words of the
    register groups, everything above IRQ_CFG and the whole 4 KB window
    (no aliases)."""
    env, pins = await start(dut)
    await env.ral.alt.set(0)
    await env.ral.out.set(0x1234_5678 & MASK)
    await env.ral.dir.set(0x0F0F_0F0F & MASK)
    await env.ral.pu.set(0xDEAD_BEEF & MASK)
    await env.ral.pd.set(0x1357_9BDF & MASK)
    await env.ral.slew.set(0x00FF_0F0F & MASK)
    await env.ral.schmit.set(0xF0F0_0FF0 & MASK)
    await env.ral.irq_cfg[0b01_010].set(1 << 6)
    pins.set(6, 1)
    await clocks(env)
    snap = lambda: (val(dut.pad_out), val(dut.pad_dir), val(dut.pad_pu), val(dut.pad_pd),
                    val(dut.pad_slew), val(dut.pad_schmit), val(dut.alt), val(dut.irq))
    before = snap()
    pend = await env.ral.irq_pend.get()
    assert pend.pend == 1 << 6
    for a in range(0, 0x1000, 4):
        if a in KNOWN:
            continue
        got = await env.bus.read(a)
        assert got == 0, f"offset {a:#x} reads {got:#x}"
    cover_event("unmapped_read")
    for a in range(0, 0x1000, 4):
        if a in KNOWN:
            continue
        await env.bus.write(a, 0xFFFF_FFFF)
    cover_event("unmapped_write")
    assert snap() == before
    await env.ral.out.expect(0x1234_5678 & MASK)
    await env.ral.dir.expect(0x0F0F_0F0F & MASK)
    await env.ral.alt.expect(0)
    await env.ral.irq_pend.expect(1 << 6)
    pins.set(6, 0)
    await env.ral.irq_cfg[0].set(MASK)


@block_test
async def test_reset_mid_operation(dut):
    """A reset after the registers, pads and interrupts were changed
    returns everything to the reset values of the variant."""
    env, pins = await start(dut)
    await env.ral.out.set(MASK)
    await env.ral.dir.set(MASK)
    await env.ral.alt.set(MASK)
    await env.ral.pu.set(0)
    await env.ral.pd.set(MASK)
    await env.ral.slew.set(0)
    await env.ral.schmit.set(0)
    await env.ral.irq_cfg[0b11_010].set(MASK)
    pins.put(MASK)
    await clocks(env)
    pins.put(0)
    await clocks(env)
    assert val(dut.irq) == 0b1000
    await env.reset()
    assert val(dut.irq) == 0
    assert val(dut.pad_pu) == PU0 and val(dut.pad_pd) == 0
    assert val(dut.pad_slew) == MASK and val(dut.pad_schmit) == MASK
    assert val(dut.pad_out) == 0 and val(dut.pad_dir) == 0 and val(dut.alt) == ALT0
    await env.ral.irq_pend.expect(0)
    await env.ral.out.expect(0)
    await env.ral.dir.expect(0)
    await env.ral.alt.expect(ALT0)
    pins.put(MASK)
    await clocks(env)
    pins.put(0)
    await clocks(env)
    assert val(dut.irq) == 0, "interrupt configuration survived the reset"
    cover_event("reset_mid")
