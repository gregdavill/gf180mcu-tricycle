# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import random

import cocotb
from cocotb.triggers import ClockCycles
from cocotb_coverage.coverage import CoverCross, CoverPoint

import ral_tests
from env import block_test, setup

MSG, PEND, SET, CLR, SEM = 0x00, 0x40, 0x44, 0x48, 0x80
N = 3


@CoverPoint("mailbox.func.msg_core", xf=lambda c, p: c, bins=[0, 1, 2])
@CoverPoint("mailbox.func.msg_pattern", xf=lambda c, p: p, bins=["zero", "ones", "walking", "random"])
@CoverCross("mailbox.func.msg_core_x_pattern",
            items=["mailbox.func.msg_core", "mailbox.func.msg_pattern"])
def cover_msg(core, pattern):
    pass


@CoverPoint("mailbox.func.msg_sel", bins=[0b0001, 0b0010, 0b0100, 0b1000, 0b0011, 0b1100,
                                          0b0101, 0b1010, 0b1111])
def cover_msg_sel(sel):
    pass


@CoverPoint("mailbox.func.bell_op", xf=lambda op, core, before: op, bins=["set", "clr"])
@CoverPoint("mailbox.func.bell_core", xf=lambda op, core, before: core, bins=[0, 1, 2])
@CoverPoint("mailbox.func.bell_edge", xf=lambda op, core, before: f"{op}_{'was1' if before else 'was0'}",
            bins=["set_was0", "set_was1", "clr_was0", "clr_was1"])
@CoverCross("mailbox.func.bell_op_x_core", items=["mailbox.func.bell_op", "mailbox.func.bell_core"])
def cover_bell(op, core, before):
    pass


@CoverPoint("mailbox.func.irq", bins=["rise0", "fall0", "rise1", "fall1", "rise2", "fall2"])
def cover_irq(e):
    pass


@CoverPoint("mailbox.func.sem_idx", xf=lambda i, o: i, bins=list(range(8)))
@CoverPoint("mailbox.func.sem_op", xf=lambda i, o: o, bins=["take_free", "take_busy", "dbg_free", "dbg_busy",
                                         "release", "set_by_write"])
@CoverCross("mailbox.func.sem_idx_x_op", items=["mailbox.func.sem_idx", "mailbox.func.sem_op"])
def cover_sem(idx, op):
    pass


EVENTS = ["bell_bit_ignored", "bell_zero_nop", "bell_no_lane0", "sem_no_lane0", "sem_bit0_only",
          "gap_read", "gap_write", "pend_ro", "set_clr_read0", "concurrent_takers",
          "mutual_exclusion", "reset_clears", "dbg_write", "dbg_msg_read", "dbg_pend_read"]


@CoverPoint("mailbox.func.event", bins=EVENTS)
def cover_event(e):
    pass


def pattern_kind(v):
    if v == 0:
        return "zero"
    if v == 0xFFFF_FFFF:
        return "ones"
    if v & (v - 1) == 0:
        return "walking"
    return "random"


async def msg_write(env, core, v):
    await env.bus.write(MSG + 4 * core, v)
    cover_msg(core, pattern_kind(v))


async def ring(env, op, bits, expect_pend):
    before = int(env.dut.irq.value)
    await env.bus.write(SET if op == "set" else CLR, bits)
    assert int(env.dut.irq.value) == expect_pend, \
        f"irq {int(env.dut.irq.value):03b}, expected {expect_pend:03b} after {op} {bits:#x}"
    for n in range(N):
        if bits >> n & 1:
            cover_bell(op, n, before >> n & 1)


async def take(env, k, dbg=False):
    if dbg:
        v = await env.bus.read(SEM + 4 * k, dbg=True)
    else:
        v = (await env.ral.sem[k].get()).sem
    assert v in (0, 1), f"semaphore read {v:#x}"
    return v


async def sem_set(env, k, v):
    await env.ral.sem[k].set(sem=v)


async def start(dut):
    dut.sbus_dbg.value = 0
    return await setup(dut, "mailbox")


async def irq_watch(dut, clk):
    last = int(dut.irq.value)
    while True:
        await ClockCycles(clk, 1)
        now = int(dut.irq.value)
        for n in range(N):
            if (now ^ last) >> n & 1:
                cover_irq(f"{'rise' if now >> n & 1 else 'fall'}{n}")
        last = now


@block_test
async def test_reset_values(dut):
    """Messages, doorbells and irq_o are 0 and every semaphore is free after
    reset; the registers read their RDL reset values."""
    env = await start(dut)
    checked = await ral_tests.check_reset(env.ral)
    assert "mailbox.pend" in checked and "mailbox.msg[2]" in checked
    assert int(dut.irq.value) == 0
    for k in range(8):
        assert await take(env, k, dbg=True) == 0


@block_test
async def test_bit_bash(dut):
    """The three message words are plain storage; every bit of each holds a
    written 0 and 1 independently."""
    env = await start(dut)
    bashed = await ral_tests.bit_bash(env.ral)
    assert set(bashed) == {"mailbox.msg[0]", "mailbox.msg[1]", "mailbox.msg[2]"}, bashed


@block_test
async def test_messages(dut):
    """Each core has its own message word: writes to one never disturb the
    others, and patterns read back whole."""
    env = await start(dut)
    for pat in [0xFFFF_FFFF, 0x5555_5555, 0xAAAA_AAAA, 0, 0x8000_0001, 0]:
        for n in range(N):
            await msg_write(env, n, (pat ^ (n * 0x1111_1111)) & 0xFFFF_FFFF)
        for n in range(N):
            await env.ral.msg[n].expect((pat ^ (n * 0x1111_1111)) & 0xFFFF_FFFF)
    vals = [random.getrandbits(32) for _ in range(N)]
    for n in range(N):
        await msg_write(env, n, vals[n])
    await msg_write(env, 1, 0)
    await env.ral.msg[0].expect(vals[0])
    await env.ral.msg[1].expect(0)
    await env.ral.msg[2].expect(vals[2])
    for n in range(N):
        await msg_write(env, n, 0)
    for n in range(N):
        await msg_write(env, n, 1 << (7 * n))
    for n in range(N):
        await env.ral.msg[n].expect(1 << (7 * n))
    await env.ral.pend.expect(0)
    assert int(dut.irq.value) == 0


@block_test
async def test_message_byte_lanes(dut):
    """Byte and half-word writes change only the selected lanes of a
    message word; reads honour the lane select too."""
    env = await start(dut)
    for core in range(N):
        a = MSG + 4 * core
        await msg_write(env, core, 0x1122_3344)
        for sel, data, want in [
                (0b0001, 0xFFFF_FFAA, 0x1122_33AA),
                (0b0010, 0xFFFF_BBFF, 0x1122_BBAA),
                (0b0100, 0xFFCC_FFFF, 0x11CC_BBAA),
                (0b1000, 0xDDFF_FFFF, 0xDDCC_BBAA),
                (0b0011, 0x0000_1234, 0xDDCC_1234),
                (0b1100, 0x5678_0000, 0x5678_1234),
                (0b0101, 0xA1B2_C3D4, 0x56B2_12D4),
                (0b1010, 0xE1F2_0304, 0xE1B2_03D4),
                (0b1111, 0x0F1E_2D3C, 0x0F1E_2D3C)]:
            await env.bus.write(a, data, sel=sel)
            cover_msg_sel(sel)
            assert await env.bus.read(a) == want, f"core {core} sel {sel:04b}"
    await env.bus.write(MSG, 0xFFFF_FFFF, sel=0)
    assert await env.bus.read(MSG) == 0x0F1E_2D3C
    await env.bus.write(MSG + 4, 0xABCD_1234)
    assert (await env.bus.read(MSG + 4, sel=0b0010)) & 0xFF00 == 0x1200
    assert (await env.bus.read(MSG + 4, sel=0b1100)) >> 16 == 0xABCD


@block_test
async def test_unmapped(dut):
    """Offsets between and after the registers read 0, writes there change
    nothing, and the 4 KB window has no aliases."""
    env = await start(dut)
    for n in range(N):
        await msg_write(env, n, 0xC0DE_0000 + n)
    await env.ral.set.set(pend=0b010)
    await env.bus.write(SEM + 4, 1)
    gaps = [0x0C, 0x10, 0x3C, 0x4C, 0x7C, 0xA0, 0xFC, 0x100, 0x440, 0x844, 0x880, 0xFFC]
    for a in gaps:
        assert await env.bus.read(a) == 0, f"read {a:#x}"
        cover_event("gap_read")
    for a in gaps:
        await env.bus.write(a, 0xFFFF_FFFF)
        cover_event("gap_write")
    for n in range(N):
        await env.ral.msg[n].expect(0xC0DE_0000 + n)
    await env.ral.pend.expect(p0=0, p1=1, p2=0)
    assert await take(env, 1, dbg=True) == 1
    assert await take(env, 0, dbg=True) == 0
    assert int(dut.irq.value) == 0b010


@block_test
async def test_doorbells(dut):
    """SET rings and CLR silences doorbells per core, PEND reads them, irq_o
    follows PEND per core by the time the write returns; zeros, set-twice and
    clear-while-idle do nothing, SET and CLR read 0 and PEND is read-only."""
    env = await start(dut)
    watch = cocotb.start_soon(irq_watch(dut, env.clk))
    await ring(env, "set", 0b001, 0b001)
    await env.ral.pend.expect(p0=1, p1=0, p2=0)
    await ring(env, "set", 0b100, 0b101)
    await ring(env, "set", 0b100, 0b101)
    await env.ral.pend.expect(p0=1, p1=0, p2=1)
    await ring(env, "set", 0b000, 0b101)
    cover_event("bell_zero_nop")
    await ring(env, "set", 0b010, 0b111)
    await ring(env, "clr", 0b001, 0b110)
    await ring(env, "clr", 0b001, 0b110)
    await ring(env, "clr", 0b000, 0b110)
    await ring(env, "clr", 0b110, 0b000)
    await ring(env, "set", 0b111, 0b111)
    await ring(env, "clr", 0b010, 0b101)
    await ring(env, "set", 0b010, 0b111)
    await env.ral.clr.set(pend=0b111)
    assert int(dut.irq.value) == 0
    await env.bus.write(SET, 0xFFFF_FFF8)
    await env.bus.write(SET, 0x0000_FF00)
    cover_event("bell_bit_ignored")
    await env.ral.pend.expect(0)
    await env.bus.write(SET, 0b111)
    await env.bus.write(CLR, 0xFFFF_FFF8)
    await env.ral.pend.expect(0b111)
    await env.bus.write(CLR, 0x0000_FFF0, sel=0b0011)
    await env.ral.pend.expect(0b111)
    await env.bus.write(PEND, 0)
    await env.bus.write(PEND, 0xFFFF_FFFF)
    await env.ral.pend.expect(0b111)
    cover_event("pend_ro")
    await env.ral.set.expect(pend=0)
    await env.ral.clr.expect(pend=0)
    cover_event("set_clr_read0")
    assert int(dut.irq.value) == 0b111
    assert await env.bus.read(PEND) == 0b111
    await env.bus.write(CLR, 0b111)
    assert int(dut.irq.value) == 0
    for n in range(N):
        await ring(env, "set", 1 << n, 1 << n)
        assert await env.bus.read(PEND) == 1 << n
        await ring(env, "clr", 1 << n, 0)
    watch.cancel()


@block_test
async def test_doorbell_byte_lanes(dut):
    """A SET or CLR bit takes effect only when byte lane 0 is selected;
    data in other lanes never rings a doorbell."""
    env = await start(dut)
    for reg, op in [(SET, "set"), (CLR, "clr")]:
        await env.bus.write(CLR, 0b111)
        if op == "clr":
            await env.bus.write(SET, 0b111)
        want = 0 if op == "set" else 0b111
        for sel in [0b1110, 0b0100, 0b0010, 0b1000, 0]:
            await env.bus.write(reg, 0b0111, sel=sel)
            cover_event("bell_no_lane0")
            await env.ral.pend.expect(want)
        await env.bus.write(reg, 0xFF07_0000 | 0b010, sel=0b0001)
        await env.ral.pend.expect(0b010 if op == "set" else 0b101)
        await env.bus.write(reg, 0b101, sel=0b0011)
        await env.ral.pend.expect(0b111 if op == "set" else 0b000)


@block_test
async def test_semaphores(dut):
    """A semaphore read returns the old value and sets it (test-and-set);
    writing bit 0 releases or takes it by hand, only with lane 0 selected;
    the eight semaphores are independent."""
    env = await start(dut)
    for k in range(8):
        assert await take(env, k) == 0
        cover_sem(k, "take_free")
        assert await take(env, k) == 1
        cover_sem(k, "take_busy")
        assert await take(env, k) == 1
        for j in range(8):
            if j > k:
                assert await take(env, j, dbg=True) == 0
            else:
                assert await take(env, j, dbg=True) == 1
    for k in range(8):
        await sem_set(env, k, 0)
        cover_sem(k, "release")
        assert await take(env, k, dbg=True) == 0
        assert await take(env, (k + 1) % 8, dbg=True) == 1
        await sem_set(env, k, 1)
        cover_sem(k, "set_by_write")
        assert await take(env, k) == 1
    await env.bus.write(SEM, 0xFFFF_FFFE)
    cover_event("sem_bit0_only")
    assert await take(env, 0, dbg=True) == 0
    await env.bus.write(SEM, 0xFFFF_FFFF)
    assert await take(env, 0, dbg=True) == 1
    await env.bus.write(SEM, 0, sel=0b1110)
    cover_event("sem_no_lane0")
    assert await take(env, 0, dbg=True) == 1
    await env.bus.write(SEM, 0, sel=0b0001)
    assert await take(env, 0, dbg=True) == 0
    await sem_set(env, 1, 0)
    await env.bus.write(SEM + 4, 0x0000_0101, sel=0b0010)
    assert await take(env, 1, dbg=True) == 0
    await sem_set(env, 2, 0)
    await env.bus.write(SEM + 8, 0x1, sel=0b0010)
    assert await take(env, 2, dbg=True) == 0
    await env.ral.msg[0].expect(0)
    await env.ral.pend.expect(0)


@block_test
async def test_semaphore_debug_read(dut):
    """A read flagged as a debug-module access returns the semaphore without
    taking it, whether free or taken; writes and other registers behave the
    same under dbg, and a normal read afterwards still finds it free."""
    env = await start(dut)
    for k in range(8):
        for _ in range(3):
            assert await take(env, k, dbg=True) == 0
            cover_sem(k, "dbg_free")
        assert await take(env, k) == 0
        for _ in range(3):
            assert await take(env, k, dbg=True) == 1
            cover_sem(k, "dbg_busy")
        assert await take(env, k) == 1
        await env.bus.write(SEM + 4 * k, 0, dbg=True)
        cover_event("dbg_write")
        assert await take(env, k, dbg=True) == 0
        assert await take(env, k) == 0
    for k in range(8):
        await env.bus.write(SEM + 4 * k, 0)
    await msg_write(env, 2, 0xCAFE_F00D)
    assert await env.bus.read(MSG + 8, dbg=True) == 0xCAFE_F00D
    cover_event("dbg_msg_read")
    await env.bus.write(SET, 0b100)
    assert await env.bus.read(PEND, dbg=True) == 0b100
    cover_event("dbg_pend_read")
    await env.bus.write(MSG, 0x1357_9BDF, dbg=True)
    assert await env.bus.read(MSG) == 0x1357_9BDF
    await env.bus.write(SET, 0b001, dbg=True)
    assert await env.bus.read(PEND) == 0b101


@block_test
async def test_concurrent_takers(dut):
    """Three cores race for the same semaphore: in every round exactly one
    read returns 0. Each then holds it in a critical section, with no second
    core ever inside, before releasing it."""
    env = await start(dut)
    for rnd in range(6):
        results = {}

        async def racer(c):
            await ClockCycles(env.clk, random.randrange(4))
            results[c] = await take(env, 5)

        tasks = [cocotb.start_soon(racer(c)) for c in range(N)]
        for t in tasks:
            await t
        winners = [c for c, v in results.items() if v == 0]
        assert len(winners) == 1, f"round {rnd}: winners {winners}"
        cover_sem(5, "take_free")
        cover_sem(5, "take_busy")
        cover_event("concurrent_takers")
        await env.bus.write(SEM + 20, 0)
    inside = []
    log = []

    async def core(c):
        for _ in range(5):
            while await take(env, 2):
                await ClockCycles(env.clk, random.randrange(1, 6))
            inside.append(c)
            assert inside == [c], f"critical section holders {inside}"
            await msg_write(env, c, random.getrandbits(32))
            await ClockCycles(env.clk, random.randrange(1, 20))
            inside.remove(c)
            log.append(c)
            await env.bus.write(SEM + 8, 0)

    tasks = [cocotb.start_soon(core(c)) for c in range(N)]
    for t in tasks:
        await t
    assert sorted(log) == sorted([0, 1, 2] * 5)
    cover_event("mutual_exclusion")
    assert await take(env, 2, dbg=True) == 0


@block_test
async def test_reset_clears_state(dut):
    """A reset clears the message words, the doorbells and irq_o and frees
    every semaphore."""
    env = await start(dut)
    for n in range(N):
        await msg_write(env, n, 0xFFFF_FFFF)
    await env.bus.write(SET, 0b111)
    for k in range(8):
        await take(env, k)
    assert int(dut.irq.value) == 0b111
    await env.reset()
    assert int(dut.irq.value) == 0
    for n in range(N):
        await env.ral.msg[n].expect(0)
    await env.ral.pend.expect(0)
    for k in range(8):
        assert await take(env, k, dbg=True) == 0
    cover_event("reset_clears")
