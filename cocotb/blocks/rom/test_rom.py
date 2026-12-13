# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import random
from pathlib import Path

import cocotb
from cocotb.triggers import ReadOnly, RisingEdge
from cocotb_coverage.coverage import CoverCross, CoverPoint

from env import block_test, setup

HEX = Path(__file__).resolve().parents[3] / "src/core/boot_rom.hex"
BYTES = [int(line, 16) for line in HEX.read_text().splitlines()
         if line.strip() and not line.startswith("//")]
IMAGE = [sum(BYTES[4 * w + i] << 8 * i for i in range(4)) for w in range(512)]
MAGIC_ADDR, VERSION_ADDR, ENTRY_ADDR, FLASH_DEFAULT = 0x7A0, 0x7A4, 0x7A8, 0x78C
ENTRIES = 20


def word_kind(w):
    if w == 0:
        return "first"
    if w == 511:
        return "last"
    if MAGIC_ADDR // 4 <= w < 0x7FC // 4:
        return "header"
    return "other"


@CoverPoint("rom.func.word", xf=word_kind, bins=["first", "last", "header", "other"])
@CoverPoint("rom.func.window", xf=lambda w: "mirror" if w >= 512 else "image",
            bins=["image", "mirror"])
def cover_word(w):
    pass


@CoverPoint("rom.func.op", xf=lambda t: t[0], bins=["rd", "wr"])
@CoverPoint("rom.func.region", xf=lambda t: t[1], bins=["image", "mirror"])
@CoverCross("rom.func.op_x_region", items=["rom.func.op", "rom.func.region"])
def cover_access(t):
    pass


@CoverPoint("rom.func.sel", bins=[1, 2, 4, 8, 3, 0xC, 0xF, "other"],
            xf=lambda s: s if s in (1, 2, 4, 8, 3, 0xC, 0xF) else "other")
def cover_sel(s):
    pass


EVENTS = ["magic", "version", "entries", "write_ignored", "write_ack_ok", "rd_latency",
          "wr_latency", "back_to_back", "write_then_read", "full_image"]


@CoverPoint("rom.func.event", bins=EVENTS)
def cover_event(e):
    pass


async def rd(env, addr, sel=0xF):
    got = await env.bus.read(addr, sel=sel)
    cover_word(addr >> 2)
    cover_sel(sel)
    cover_access(("rd", "mirror" if addr & 0x800 else "image"))
    return got


async def wr(env, addr, data, sel=0xF):
    await env.bus.write(addr, data, sel=sel)
    cover_word(addr >> 2)
    cover_sel(sel)
    cover_access(("wr", "mirror" if addr & 0x800 else "image"))


async def start(dut):
    return await setup(dut, "rom")


@block_test
async def test_image(dut):
    """Every word of the 2 KB image, read through the RDL memory model,
    equals src/core/boot_rom.hex (the image the boot ROM is built from),
    and the mirror window returns the same words."""
    env = await start(dut)
    assert len(IMAGE) == 512
    assert await env.ral.image.read(0, 512) == IMAGE
    assert await env.ral.mirror.read(0, 512) == IMAGE
    for w in (0, 1, 255, 511):
        await rd(env, w * 4)
        await rd(env, 0x800 + w * 4)
    cover_event("full_image")


@block_test
async def test_header(dut):
    """The ROM services header: magic 0x4D4F_5254 at 0x7A0, version 1 and
    20 entries at 0x7A4, then 20 j instructions (jal x0) at 0x7A8 whose
    targets lie in the code below the header. The flash descriptor at
    0x78C is the 20 bytes of the image."""
    env = await start(dut)
    assert await rd(env, MAGIC_ADDR) == 0x4D4F_5254
    cover_event("magic")
    v = await rd(env, VERSION_ADDR)
    assert v >> 16 == 1 and v & 0xFFFF == ENTRIES, hex(v)
    cover_event("version")
    for i in range(ENTRIES):
        addr = ENTRY_ADDR + 4 * i
        ins = await rd(env, addr)
        assert ins & 0xFFF == 0x06F, f"entry {i}: {ins:#010x} is not j"
        imm = (((ins >> 31) & 1) << 20 | ((ins >> 12) & 0xFF) << 12
               | ((ins >> 20) & 1) << 11 | ((ins >> 21) & 0x3FF) << 1)
        if imm >= 1 << 20:
            imm -= 1 << 21
        assert 0 <= addr + imm < MAGIC_ADDR, f"entry {i} jumps to {addr + imm:#x}"
    cover_event("entries")
    for i in range(5):
        assert await rd(env, FLASH_DEFAULT + 4 * i) == IMAGE[FLASH_DEFAULT // 4 + i]
    assert await rd(env, 0x800 + MAGIC_ADDR) == 0x4D4F_5254


@block_test
async def test_writes_ignored(dut):
    """A write of any size to the image or the mirror is acknowledged
    without an error and changes nothing, also when read straight
    after."""
    env = await start(dut)
    for addr in (0x000, 0x004, 0x7A0, 0x7FC, 0x800, 0xFFC, 0x3A0):
        for sel in (0xF, 0x1, 0x2, 0x4, 0x8, 0x3, 0xC):
            txn = await env.bus.access(True, addr, data=0xFFFF_FFFF, sel=sel)
            assert not txn.err
            cover_access(("wr", "mirror" if addr & 0x800 else "image"))
            cover_sel(sel)
            cover_word(addr >> 2)
            cover_event("write_ack_ok")
            assert await rd(env, addr) == IMAGE[(addr >> 2) % 512]
            cover_event("write_then_read")
    await wr(env, 0x7A0, 0, 0xF)
    await wr(env, 0x7A0, 0, 0xF)
    for w in range(8):
        await wr(env, w * 4, 0)
    assert await env.ral.image.read(0, 512) == IMAGE
    cover_event("write_ignored")


@block_test
async def test_byte_half_reads(dut):
    """A read returns the whole image word whatever the byte select: each
    byte, half and odd select of a word gives the same 32 bits."""
    env = await start(dut)
    for w in (0, 1, 0x1E8, 0x1E9, 0x1FF):
        for sel in (1, 2, 4, 8, 3, 0xC, 0xF, 5, 0xA, 0):
            got = await rd(env, w * 4, sel)
            assert got == IMAGE[w], f"word {w:#x} sel {sel:x}: {got:#010x}"


@block_test
async def test_random_reads(dut):
    """1000 random reads of the image and of the mirror, any select,
    agree with boot_rom.hex."""
    env = await start(dut)
    for _ in range(1000):
        w = random.randrange(512)
        hi = 0x800 if random.random() < 0.4 else 0
        sel = random.choice([0xF, 1, 2, 4, 8, 3, 0xC, random.randrange(16)])
        assert await rd(env, w * 4 + hi, sel) == IMAGE[w], f"word {w:#x} hi {hi:#x}"
        if random.random() < 0.1:
            await wr(env, w * 4 + hi, random.getrandbits(32), random.randrange(16))


@block_test
async def test_latency(dut):
    """The response to a read starts the same number of clocks after the
    request every time, including on the second read of a word and on
    back-to-back reads (the read takes four bytes sequentially); a write
    answers faster than a read."""
    env = await start(dut)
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

    seen = {"rd": set(), "wr": set()}
    for kind in ("rd", "wr", "rd", "rd", "wr", "rd"):
        w = cocotb.start_soon(watch(kind))
        addr = random.randrange(512) * 4
        if kind == "wr":
            await wr(env, addr, 0)
        else:
            assert await rd(env, addr) == IMAGE[addr // 4]
        w.cancel()
        seen[kind].add(lat[kind])
    assert len(seen["rd"]) == 1 and len(seen["wr"]) == 1, seen
    assert max(seen["wr"]) < min(seen["rd"]), seen
    assert seen["rd"] == {8} and seen["wr"] == {3}, seen
    cover_event("rd_latency")
    cover_event("wr_latency")
    for w in range(8):
        assert await rd(env, w * 4) == IMAGE[w]
    cover_event("back_to_back")
