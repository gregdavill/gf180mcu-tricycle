# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import random

import cocotb
from cocotb.triggers import ReadOnly, RisingEdge
from cocotb_coverage.coverage import CoverCross, CoverPoint

from env import block_test, setup

WORDS = 512
MASK = 0xFFFF_FFFF


@CoverPoint("gram.func.sel", bins=list(range(16)))
def cover_sel(sel):
    pass


def word_kind(w):
    if w == 0:
        return "first"
    if w == WORDS - 1:
        return "last"
    if w & (w - 1) == 0:
        return "pow2"
    return "other"


@CoverPoint("gram.func.word", xf=word_kind, bins=["first", "last", "pow2", "other"])
@CoverPoint("gram.func.window", xf=lambda w: "mirror" if w >= WORDS else "ram",
            bins=["ram", "mirror"])
def cover_word(w):
    pass


@CoverPoint("gram.func.op", xf=lambda t: t[0], bins=["rd", "wr"])
@CoverPoint("gram.func.region", xf=lambda t: t[1], bins=["ram", "mirror"])
@CoverCross("gram.func.op_x_region", items=["gram.func.op", "gram.func.region"])
def cover_access(t):
    pass


EVENTS = ["partial_keeps_bytes", "sel_zero_write", "neighbour_intact", "mirror_alias",
          "back_to_back", "read_ignores_sel", "wr_latency", "rd_latency"]


@CoverPoint("gram.func.event", bins=EVENTS)
def cover_event(e):
    pass


class Model:
    """Word-array reference model of the 2 KB RAM; byte lanes by sel."""

    def __init__(self, env):
        self.env = env
        self.mem = [None] * WORDS

    async def write(self, addr, data, sel=0xF):
        await self.env.bus.write(addr, data, sel=sel)
        w = (addr >> 2) % WORDS
        old = self.mem[w] or 0
        for b in range(4):
            if sel >> b & 1:
                old = (old & ~(0xFF << 8 * b)) | (data & (0xFF << 8 * b))
        self.mem[w] = old
        cover_sel(sel)
        cover_word(addr >> 2)
        cover_access(("wr", "mirror" if addr & 0x800 else "ram"))

    async def read(self, addr, sel=0xF):
        got = await self.env.bus.read(addr, sel=sel)
        w = (addr >> 2) % WORDS
        assert got == self.mem[w], f"read {addr:#x} sel={sel:x}: {got:#010x}, model {self.mem[w]:#010x}"
        cover_sel(sel)
        cover_word(addr >> 2)
        cover_access(("rd", "mirror" if addr & 0x800 else "ram"))
        return got

    async def fill(self, fn=lambda w: random.getrandbits(32)):
        for w in range(WORDS):
            await self.write(w * 4, fn(w))


async def start(dut):
    env = await setup(dut, "gram")
    return env, Model(env)


@block_test
async def test_word_rw(dut):
    """Every word of the 512 holds its own value: a word write of a value
    that depends on the address reads back the same, at both ends and at
    every power-of-two word, so no address bit is stuck or aliased."""
    env, m = await start(dut)
    await m.fill(lambda w: (w * 0x9E37_79B1 + 0x1234_5678) & MASK)
    for w in list(range(WORDS)):
        await m.read(w * 4)
    for k in range(9):
        await m.write(4 << k, ~(0x1111_1111 * (k + 1)) & MASK)
    for w in range(WORDS):
        await m.read(w * 4)
    cover_event("neighbour_intact")


@block_test
async def test_ral_memory(dut):
    """The RDL memory model reads and writes the RAM and its mirror: bulk
    writes through ram land in mirror and the other way round."""
    env, m = await start(dut)
    data = [random.getrandbits(32) for _ in range(WORDS)]
    await env.ral.ram.write(0, data)
    assert await env.ral.ram.read(0, WORDS) == data
    assert await env.ral.mirror.read(0, WORDS) == data
    data2 = [random.getrandbits(32) for _ in range(16)]
    await env.ral.mirror.write(100, data2)
    assert await env.ral.ram.read(100, 16) == data2
    cover_event("mirror_alias")


@block_test
async def test_byte_half_word(dut):
    """Byte writes change only their lane, half writes their two lanes,
    and a word write all four; the other bytes of the word keep their
    value in every case."""
    env, m = await start(dut)
    base = 0x44
    await m.write(base, 0xDDCC_BBAA)
    for lane in range(4):
        await m.write(base, 0x1122_3344, sel=1 << lane)
        await m.read(base)
    for sel in (0b0011, 0b1100):
        await m.write(base, 0xA5A5_5A5A, sel=sel)
        await m.read(base)
    await m.write(base, 0x0F0F_F0F0, sel=0b0110)
    await m.read(base)
    await m.write(base, 0xFFFF_FFFF, sel=0)
    await m.read(base)
    cover_event("sel_zero_write")
    cover_event("partial_keeps_bytes")


@block_test
async def test_read_returns_word(dut):
    """A read returns the whole word whatever its select, and does not
    change the stored data."""
    env, m = await start(dut)
    await m.write(0x10, 0xCAFE_F00D)
    for sel in range(16):
        await m.read(0x10, sel=sel)
    assert await env.bus.read(0x10, sel=0b0001) == 0xCAFE_F00D
    await m.read(0x10)
    cover_event("read_ignores_sel")


@block_test
async def test_mirror(dut):
    """Address bit 11 is not decoded: a write at offset o is read at o and
    o + 0x800 and the other way round, for every select."""
    env, m = await start(dut)
    await m.fill(lambda w: 0)
    for _ in range(40):
        off = random.randrange(WORDS) * 4
        hi = random.choice([0, 0x800])
        sel = random.randrange(16)
        data = random.getrandbits(32)
        await m.write(off | hi, data, sel)
        await m.read(off | (hi ^ 0x800))
        await m.read(off | hi)
    await m.write(0x000, 0x1111_2222)
    assert await env.bus.read(0x800) == 0x1111_2222
    await m.write(0x7FC, 0x3333_4444)
    assert await env.bus.read(0xFFC) == 0x3333_4444
    cover_event("mirror_alias")


@block_test
async def test_random_traffic(dut):
    """1500 random reads and writes (byte, half, word and odd selects, RAM
    and mirror, clustered addresses) agree with a Python model of the
    RAM."""
    env, m = await start(dut)
    await m.fill()
    hot = [random.randrange(WORDS) for _ in range(12)]
    for i in range(1500):
        w = random.choice(hot) if random.random() < 0.5 else random.randrange(WORDS)
        addr = w * 4 + (0x800 if random.random() < 0.3 else 0)
        if random.random() < 0.5:
            kind = random.choice(["byte", "half", "word", "any"])
            sel = {"byte": 1 << random.randrange(4), "half": random.choice([3, 0xC]),
                   "word": 0xF, "any": random.randrange(16)}[kind]
            await m.write(addr, random.getrandbits(32), sel)
        else:
            await m.read(addr, sel=random.choice([0xF, 1, 3, 0xC, random.randrange(16)]))


@block_test
async def test_back_to_back_and_latency(dut):
    """A response starts 3 clocks after the last request beat of a write
    and 4 after that of a read (a read is one clock slower than a write,
    as the macro read takes an extra cycle), every time, and accesses
    straight after a response work."""
    env, m = await start(dut)
    await m.fill(lambda w: w)
    lat = {}

    async def watch(kind):
        last_req = None
        cyc = 0
        while True:
            await RisingEdge(env.clk)
            await ReadOnly()
            cyc += 1
            if dut.sbus_tx_vld.value:
                last_req = cyc
            if dut.sbus_rx_vld.value and last_req is not None:
                lat[kind] = cyc - last_req
                return

    for kind in ("rd", "wr", "rd", "wr"):
        w = cocotb.start_soon(watch(kind))
        if kind == "wr":
            await m.write(0x20, random.getrandbits(32))
        else:
            await m.read(0x20)
        w.cancel()
        assert lat[kind] == (3 if kind == "wr" else 4), lat
    cover_event("wr_latency")
    cover_event("rd_latency")
    for i in range(8):
        await m.write(0x30 + 4 * i, i * 0x0101_0101)
        await m.read(0x30 + 4 * i)
    cover_event("back_to_back")
