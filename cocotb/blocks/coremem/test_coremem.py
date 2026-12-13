# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge
from cocotb_coverage.coverage import CoverCross, CoverPoint

import ral_tests
from env import block_test, setup

NCORES = 3
CORE_SIZE = 0x200


def sel_size(s):
    return "byte" if bin(s).count("1") == 1 else "half" if s in (3, 0xC) else \
        "word" if s == 0xF else "multi"


@CoverPoint("coremem.func.op", xf=lambda op, c, off, held: op, bins=["rd", "wr"])
@CoverPoint("coremem.func.core", xf=lambda op, c, off, held: c, bins=[0, 1, 2])
@CoverPoint("coremem.func.offset", xf=lambda op, c, off, held: (
    "first" if off < 4 else "last" if off >= CORE_SIZE - 4 else
    "top_half" if off >= 0x170 else "mid"), bins=["first", "mid", "top_half", "last"])
@CoverPoint("coremem.func.held", xf=lambda op, c, off, held: "held" if held else "running",
            bins=["held", "running"])
@CoverCross("coremem.func.op_x_held", items=["coremem.func.op", "coremem.func.held"])
@CoverCross("coremem.func.core_x_held", items=["coremem.func.core", "coremem.func.held"])
def cover_access(op, core, off, held):
    pass


@CoverPoint("coremem.func.wr_sel", bins=list(range(1, 16)))
def cover_wr_sel(s):
    pass


@CoverPoint("coremem.func.rd_sel", xf=sel_size, bins=["byte", "half", "word", "multi"])
def cover_rd_sel(s):
    pass


@CoverPoint("coremem.func.byte_offset", xf=lambda off: off & 3, bins=[0, 1, 2, 3])
def cover_byte_offset(off):
    pass


@CoverPoint("coremem.func.held_pattern", bins=list(range(8)))
def cover_held_pattern(p):
    pass


@CoverPoint("coremem.func.empty", bins=["core3", "core4", "core7", "last_word", "rd", "wr",
                                        "all_held_rd"])
def cover_empty(e):
    pass


@CoverPoint("coremem.func.hold_at", xf=lambda op, at, ln: at, bins=[0, 1, 2, 3, 4])
@CoverPoint("coremem.func.hold_len", xf=lambda op, at, ln: ln, bins=[1, 2, 3])
@CoverPoint("coremem.func.hold_op", xf=lambda op, at, ln: op, bins=["rd", "wr"])
@CoverCross("coremem.func.hold_op_x_at", items=["coremem.func.hold_op", "coremem.func.hold_at"],
            ign_bins=[("wr", 4)])
@CoverCross("coremem.func.hold_op_x_len", items=["coremem.func.hold_op", "coremem.func.hold_len"])
def cover_hold(op, at, ln):
    pass


@CoverPoint("coremem.func.event", bins=["random_hold", "ral_window", "mem_isolation",
                                        "write_cycles_4", "read_cycles_5", "hold_during_not_held",
                                        "release_then_access", "reset_between"])
def cover_event(e):
    pass


class Mon:
    """Counts the busy cycles that are not held and records every core the
    block selects."""

    def __init__(self, dut):
        self.dut = dut
        self.cycles = 0
        self.sel = 0
        self.task = cocotb.start_soon(self.run())

    async def run(self):
        while True:
            await FallingEdge(self.dut.clk)
            if self.dut.busy.value and not self.dut.hold.value:
                self.cycles += 1
            self.sel |= int(self.dut.cm_sel.value)

    def clear(self):
        self.cycles = 0
        self.sel = 0


class Hold:
    """Drives the hold input at negedge like the debug module taking the
    SRAM port: mode "at" holds for len cycles from busy cycle at, mode
    "rand" holds with a probability. dbg_adr changes every clock."""

    def __init__(self, dut):
        self.dut = dut
        self.mode = None
        self.at = self.ln = 0
        self.pct = 30
        self.since = 0
        self.task = cocotb.start_soon(self.run())

    async def run(self):
        while True:
            await FallingEdge(self.dut.clk)
            busy = bool(self.dut.busy.value)
            if self.mode == "at":
                h = busy and self.at <= self.since < self.at + self.ln
            elif self.mode == "rand":
                h = busy and random.randrange(100) < self.pct
            else:
                h = False
            self.dut.hold.value = int(h)
            self.dut.dbg_adr.value = random.randrange(512)
            self.since = self.since + 1 if busy else 0


def peek(dut, core, a):
    return int(dut.mem[core * CORE_SIZE + a].value)


def poke(dut, core, a, v):
    dut.mem[core * CORE_SIZE + a].value = v


def word(dut, core, off):
    off &= ~3
    return sum(peek(dut, core, off + i) << (8 * i) for i in range(4))


def merge(old, data, sel):
    for b in range(4):
        if sel >> b & 1:
            old = (old & ~(0xFF << 8 * b)) | (data & (0xFF << 8 * b))
    return old


class Model:
    """The expected contents of the three SRAMs."""

    def __init__(self, dut):
        self.dut = dut
        self.mem = [[random.randrange(256) for _ in range(CORE_SIZE)] for _ in range(NCORES)]
        for c in range(NCORES):
            for a in range(CORE_SIZE):
                poke(dut, c, a, self.mem[c][a])

    def word(self, core, off):
        off &= ~3
        return sum(self.mem[core][off + i] << (8 * i) for i in range(4))

    def write(self, core, off, data, sel):
        off &= ~3
        for b in range(4):
            if sel >> b & 1:
                self.mem[core][off + b] = (data >> 8 * b) & 0xFF

    def check(self, what=""):
        for c in range(NCORES):
            got = [peek(self.dut, c, a) for a in range(CORE_SIZE)]
            bad = [a for a in range(CORE_SIZE) if got[a] != self.mem[c][a]]
            assert not bad, f"{what}: core {c} SRAM differs at {bad[:8]}"


async def start(dut):
    dut.core_held.value = 0b111
    dut.hold.value = 0
    dut.dbg_adr.value = 0
    env = await setup(dut, "coremem")
    env.model = Model(dut)
    env.mon = Mon(dut)
    env.hold = Hold(dut)
    await ClockCycles(env.clk, 1)
    return env


def addr(core, off):
    return core * CORE_SIZE + off


async def wr(env, core, off, data, sel=0xF):
    held = bool(int(env.dut.core_held.value) >> core & 1) if core < NCORES else False
    await env.bus.write(addr(core, off), data, sel=sel)
    if core < NCORES:
        cover_access("wr", core, off & ~3, held)
        cover_wr_sel(sel)
        if held:
            env.model.write(core, off, data, sel)


async def rd(env, core, off, sel=0xF):
    held = bool(int(env.dut.core_held.value) >> core & 1) if core < NCORES else False
    v = await env.bus.read(addr(core, off), sel=sel)
    if core < NCORES:
        cover_access("rd", core, off & ~3, held)
        cover_rd_sel(sel)
    return v


@block_test
async def test_no_registers(dut):
    """COREMEM has no registers: the RDL walk finds none and reads and writes
    of the window never touch a register."""
    env = await start(dut)
    assert await ral_tests.check_reset(env.ral) == []
    assert await ral_tests.bit_bash(env.ral) == []
    assert not env.ral.regs


@block_test
async def test_word_access(dut):
    """Every word of every core's 512 bytes written and read back through the
    window, the SRAM holds exactly the written data, other cores and words
    are untouched, a write takes 4 busy clocks and a read 5."""
    env = await start(dut)
    for core in range(NCORES):
        for off in range(0, CORE_SIZE, 4):
            d = random.getrandbits(32)
            env.mon.clear()
            await wr(env, core, off, d)
            assert env.mon.cycles == 4, f"write took {env.mon.cycles} clocks"
            assert env.mon.sel == 1 << core
            env.mon.clear()
            got = await rd(env, core, off)
            assert env.mon.cycles == 5, f"read took {env.mon.cycles} clocks"
            assert env.mon.sel == 1 << core
            assert got == d, f"core {core} off {off:#x}: {got:#x} != {d:#x}"
            assert word(dut, core, off) == d
    cover_event("write_cycles_4")
    cover_event("read_cycles_5")
    env.model.check("after the sweep")
    cover_event("mem_isolation")


@block_test
async def test_write_byte_lanes(dut):
    """A write changes exactly the bytes selected by sel, whatever the
    combination, at every core and with byte, half-word and word sizes."""
    env = await start(dut)
    for core in range(NCORES):
        for sel in range(1, 16):
            off = 4 * random.randrange(CORE_SIZE // 4)
            d = random.getrandbits(32)
            before = word(dut, core, off)
            await wr(env, core, off, d, sel)
            assert word(dut, core, off) == merge(before, d, sel), \
                f"core {core} sel {sel:#x}"
    env.model.check("byte lanes")
    for off in (0, 1, 2, 3, 0x100, 0x1FD, 0x1FE, 0x1FF):
        d = random.getrandbits(32) | 0x0101_0101
        sel = 1 << (off & 3)
        before = word(dut, 1, off)
        await wr(env, 1, off, d, sel)
        cover_byte_offset(off)
        assert word(dut, 1, off) == merge(before, d, sel)
    for off, sel in ((0x20, 0b0011), (0x22, 0b1100), (0x1FC, 0b0011), (0x1FE, 0b1100)):
        d = random.getrandbits(32)
        before = word(dut, 2, off)
        await wr(env, 2, off, d, sel)
        assert word(dut, 2, off) == merge(before, d, sel)


@block_test
async def test_read_sizes(dut):
    """A read returns the whole aligned word whatever sel and the low address
    bits are; the neighbouring words are not disturbed."""
    env = await start(dut)
    for core in range(NCORES):
        for sel in range(1, 16):
            off = 4 * random.randrange(CORE_SIZE // 4)
            lo = random.randrange(4)
            before = env.model.word(core, off)
            got = await rd(env, core, off + lo, sel)
            assert got == before, f"core {core} sel {sel:#x} off {off + lo:#x}"
    for b in range(4):
        cover_byte_offset(b)
    env.model.check("reads")


@block_test
async def test_ral_window(dut):
    """The RDL memory objects (core[n], 128 words at 0x200 x n) read and
    write the same SRAM as the bus."""
    env = await start(dut)
    for core in range(NCORES):
        data = [random.getrandbits(32) for _ in range(16)]
        await env.ral.core[core].write(0x40, data)
        got = await env.ral.core[core].read(0x40, 16)
        assert list(got) == data
        for i, d in enumerate(data):
            assert word(dut, core, 4 * (0x40 + i)) == d
            env.model.write(core, 4 * (0x40 + i), d, 0xF)
    env.model.check("ral")
    cover_event("ral_window")


@block_test
async def test_not_held(dut):
    """An access to a core that is not held reads 0, changes nothing and
    never selects the SRAM; for every held pattern exactly the held cores
    answer; a core released between accesses stops answering."""
    env = await start(dut)
    for pat in range(8):
        dut.core_held.value = pat
        cover_held_pattern(pat)
        await ClockCycles(env.clk, 2)
        for core in range(NCORES):
            is_held = bool(pat >> core & 1)
            off = 4 * random.randrange(CORE_SIZE // 4)
            d = random.getrandbits(32)
            env.mon.clear()
            before = env.model.word(core, off)
            await wr(env, core, off, d)
            got = await rd(env, core, off)
            if is_held:
                assert got == d and env.mon.sel == 1 << core
            else:
                assert got == 0, f"pattern {pat:#x} core {core} read {got:#x}"
                assert env.mon.sel == 0
                assert word(dut, core, off) == before
    env.model.check("held patterns")
    dut.core_held.value = 0b010
    await ClockCycles(env.clk, 2)
    d = random.getrandbits(32)
    await wr(env, 1, 0x70, d)
    assert await rd(env, 1, 0x70) == d
    dut.core_held.value = 0b000
    await ClockCycles(env.clk, 2)
    assert await rd(env, 1, 0x70) == 0
    await wr(env, 1, 0x70, ~d & 0xFFFF_FFFF)
    dut.core_held.value = 0b010
    await ClockCycles(env.clk, 2)
    assert await rd(env, 1, 0x70) == d, "a write while not held was lost"
    cover_event("release_then_access")
    env.model.check("release")


@block_test
async def test_empty_range(dut):
    """Offsets 0x600-0xFFF (cores 3-7) read 0 and ignore writes, even with
    every core held, and never select an SRAM."""
    env = await start(dut)
    dut.core_held.value = 0b111
    for core, label in ((3, "core3"), (4, "core4"), (7, "core7")):
        for off in (0, 4, 0x1FC):
            env.mon.clear()
            await wr(env, core, off, 0xFFFF_FFFF)
            cover_empty("wr")
            assert await rd(env, core, off) == 0
            cover_empty("rd")
            assert env.mon.sel == 0
        cover_empty(label)
    assert await env.bus.read(0xFFC) == 0
    cover_empty("last_word")
    await env.bus.write(0xFFC, 0xFFFF_FFFF)
    for a in range(0x600, 0x1000, 0x7C):
        await env.bus.write(a, 0xA5A5_A5A5)
        assert await env.bus.read(a) == 0
    cover_empty("all_held_rd")
    env.model.check("empty range")


@block_test
async def test_hold_positions(dut):
    """A hold of 1-3 clocks starting at each busy clock stalls the access
    without changing its result, for reads and writes of every core, while the
    other user of the SRAM port changes the address."""
    env = await start(dut)
    h = env.hold
    for ln in (1, 2, 3):
        for at in range(5):
            for core in range(NCORES):
                h.mode = "at"
                h.at, h.ln = at, ln
                off = 4 * random.randrange(CORE_SIZE // 4)
                exp = env.model.word(core, off)
                got = await rd(env, core, off)
                assert got == exp, f"read hold at {at} len {ln} core {core}: {got:#x} != {exp:#x}"
                cover_hold("rd", at, ln)
                d = random.getrandbits(32)
                sel = random.choice([0xF, 0xB, 0x5, 0x2])
                await wr(env, core, off, d, sel)
                if at < 4:
                    cover_hold("wr", at, ln)
                h.mode = None
                assert await rd(env, core, off) == env.model.word(core, off)
    env.model.check("hold positions")


@block_test
async def test_hold_random(dut):
    """Reads and writes with a random hold at 10, 50 and 90 percent of the
    clocks give the same data as without hold, and the SRAM ends as the
    model says; accesses to a core that is not held complete under hold."""
    env = await start(dut)
    h = env.hold
    h.mode = "rand"
    for pct in (10, 50, 90):
        h.pct = pct
        for i in range(120):
            core = random.randrange(NCORES)
            off = 4 * random.randrange(CORE_SIZE // 4)
            if i % 3 == 0:
                d = random.getrandbits(32)
                sel = random.randrange(1, 16)
                await wr(env, core, off, d, sel)
            exp = env.model.word(core, off)
            assert await rd(env, core, off) == exp, f"hold {pct}% core {core} off {off:#x}"
    cover_event("random_hold")
    h.mode = None
    env.model.check("random hold")
    dut.core_held.value = 0b001
    h.mode = "rand"
    for i in range(30):
        core = random.randrange(NCORES)
        off = 4 * random.randrange(CORE_SIZE // 4)
        exp = env.model.word(core, off) if core == 0 else 0
        got = await rd(env, core, off)
        await wr(env, core, off, random.getrandbits(32))
        assert got == exp
    h.mode = None
    cover_event("hold_during_not_held")
    env.model.check("hold, not held")


@block_test
async def test_reset_between(dut):
    """After a reset in the middle of an access the block answers the next
    access normally."""
    env = await start(dut)
    d = random.getrandbits(32)
    await wr(env, 0, 0x10, d)
    t = cocotb.start_soon(env.bus.read(addr(0, 0x10)))
    await ClockCycles(env.clk, 25)
    t.cancel()
    await env.reset()
    assert await rd(env, 0, 0x10) == d
    await wr(env, 2, 0x1FC, 0x1234_5678)
    assert await rd(env, 2, 0x1FC) == 0x1234_5678
    cover_event("reset_between")
