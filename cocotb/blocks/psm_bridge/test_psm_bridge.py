# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import random
from collections import deque

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly, Timer
from cocotb.utils import get_sim_time
from cocotb_coverage.coverage import CoverCross, CoverPoint

import ral_tests
from env import PERIOD_NS, block_test, setup
from sbus import SbusDriver

MEM_AW = 22
REL = 0x7000_0000
SIZES = {0b0001: "byte", 0b0010: "byte", 0b0100: "byte", 0b1000: "byte", 0b0011: "half",
         0b1100: "half", 0b1111: "word"}
EVENTS = ["sel0_write_en", "sel0_write_dis", "posted_write", "busy_seen", "rx_drain_disabled",
          "cmd_waits_mem", "mem_waits_cmd", "timeout_clear", "timeout_65536", "rsp_kept",
          "cmd_read_0", "reg_holes", "reg_byte_lanes", "backpressure", "recovery"]


@CoverPoint("psm_bridge.func.mem_op", xf=lambda t: t[0], bins=["rd", "wr"])
@CoverPoint("psm_bridge.func.mem_size", xf=lambda t: t[1], bins=["byte", "half", "word"])
@CoverPoint("psm_bridge.func.mem_lane", xf=lambda t: t[2], bins=[0, 1, 2, 3])
@CoverCross("psm_bridge.func.mem_op_x_size", items=["psm_bridge.func.mem_op",
                                                     "psm_bridge.func.mem_size"])
def cover_mem(t):
    pass


SEQ_KINDS = ["seq_rd", "seq_wr", "first", "dir_change", "gap", "page_256", "page_1k",
             "page_4k", "page_none", "cs_max", "seq_disabled", "after_cmd", "after_timeout"]


@CoverPoint("psm_bridge.func.seq", bins=SEQ_KINDS)
def cover_seq(k):
    pass


@CoverPoint("psm_bridge.func.cmd", xf=lambda t: (t[0], t[1]),
            bins=[(0, 0), (0, 1), (1, 0), (1, 1)], bins_labels=["plain", "cont", "hold",
                                                                  "hold_cont"])
@CoverPoint("psm_bridge.func.cmd_len", xf=lambda t: t[2], bins=["min", "mid", "max"])
def cover_cmd(t):
    pass


@CoverPoint("psm_bridge.func.error", bins=["disabled_rd", "disabled_wr", "disabled_cmd",
                                           "timeout_hdr", "timeout_data", "timeout_rsp",
                                           "timeout_rel", "timeout_cmd_hdr",
                                           "timeout_cmd_data", "timeout_cmd_rsp"])
def cover_error(e):
    pass


@CoverPoint("psm_bridge.func.event", bins=EVENTS)
def cover_event(e):
    pass


class PsmSide:
    """The PSM end of the bridge's stream ports, in place of a PSM program:
    takes TX words (txs_*) when `ready()` allows and answers on rxs_*.

    With a memory (dict byte address -> byte) it serves the requests like a
    device program: a read gets the aligned word, first byte in [31:24]; a
    write stores its bytes; a command (type 5) is answered by cmd_reply()
    after a release check. `respond` = False leaves the requests in self.tx
    for the test to answer with reply()."""

    def __init__(self, dut, clk, mem=None, ready=None, latency=None):
        self.dut = dut
        self.clk = clk
        self.mem = {} if mem is None else mem
        self.ready = ready or (lambda: True)
        self.latency = latency or (lambda: 0)
        self.respond = mem is not None
        self.tx = []
        self.rx = deque()
        self.popped = []
        self.reqs = []
        self.cmd_reply = lambda hdr, data: data ^ 0xFFFF_FFFF
        self._pending = None
        dut.txs_ready.value = 0
        dut.rxs_valid.value = 0
        dut.rxs_data.value = 0
        self.task = cocotb.start_soon(self._run())

    def reset(self):
        self._pending = None
        self.rx.clear()

    def accept(self, n):
        base = len(self.tx)
        return lambda: len(self.tx) < base + n

    def reply(self, word, delay=0):
        self.rx.append((delay, word))

    async def _run(self):
        while True:
            await FallingEdge(self.clk)
            ready = bool(self.ready())
            self.dut.txs_ready.value = int(ready)
            offer = None
            if self.rx:
                delay, word = self.rx[0]
                if delay > 0:
                    self.rx[0] = (delay - 1, word)
                else:
                    offer = word
            self.dut.rxs_valid.value = int(offer is not None)
            self.dut.rxs_data.value = 0 if offer is None else offer
            await ReadOnly()
            if ready and self.dut.txs_valid.value:
                w = int(self.dut.txs_data.value)
                self.tx.append(w)
                if self.respond:
                    self._serve(w)
            if offer is not None and self.dut.rxs_ready.value:
                self.popped.append(self.rx.popleft()[1])

    def _serve(self, w):
        if self._pending is not None:
            hdr = self._pending
            self._pending = None
            typ = (hdr >> 28) & 7
            if typ == 5:
                self.reply(self.cmd_reply(hdr, w), self.latency())
            else:
                addr = (hdr >> 4) & 0xFF_FFFF
                for i in range(typ):
                    self.mem[(addr + i) & 0xFF_FFFF] = (w >> (24 - 8 * i)) & 0xFF
            return
        typ = (w >> 28) & 7
        self.reqs.append(w)
        if typ == 0:
            addr = (w >> 4) & 0xFF_FFFF
            v = 0
            for i in range(4):
                v |= self.mem.get(addr + i, 0) << (24 - 8 * i)
            self.reply(v, self.latency())
        elif typ in (1, 2, 3, 4, 5):
            self._pending = w


def req_fields(w):
    return {"seq": w >> 31, "type": (w >> 28) & 7, "addr": (w >> 4) & 0xFF_FFFF, "low": w & 0xF}


async def start(dut, mem=None, ready=None, latency=None, en=True, **ctrl):
    env = await setup(dut, "psm_bridge", bus_errors=True)
    env.mem_bus = SbusDriver(dut, "mem", env.clk, aw=MEM_AW)
    env.psm = PsmSide(dut, env.clk, mem=mem, ready=ready, latency=latency)
    if en:
        await env.ral.ctrl.set(en=1, **ctrl)
    return env


async def mem_read(env, addr, sel=0xF):
    txn = await env.mem_bus.access(False, addr, sel=sel)
    cover_mem(("rd", SIZES[sel], (sel & -sel).bit_length() - 1))
    return txn


async def mem_write(env, addr, data, sel=0xF):
    txn = await env.mem_bus.access(True, addr, data, sel=sel)
    if sel:
        cover_mem(("wr", SIZES[sel], (sel & -sel).bit_length() - 1))
    return txn


def le_word(mem, a):
    return sum(mem.get(a + i, 0) << (8 * i) for i in range(4))


@block_test
async def test_reset_values(dut):
    """Every register reads its RDL reset value (TIMEOUT 1024, the rest 0);
    the bridge sends nothing to the PSM and drains nothing (EN = 0 takes RX
    words, so rxs_ready = 1)."""
    env = await start(dut, en=False)
    checked = await ral_tests.check_reset(env.ral)
    assert {"psm_bridge.ctrl", "psm_bridge.status", "psm_bridge.timeout",
            "psm_bridge.cs_max", "psm_bridge.cmd_data", "psm_bridge.rsp"} <= set(checked)
    assert dut.txs_valid.value == 0 and dut.rxs_ready.value == 1


@block_test
async def test_bit_bash(dut):
    """CTRL, TIMEOUT, CS_MAX and CMD_DATA hold every writable bit (EN as
    plain storage while no access comes)."""
    env = await start(dut, en=False)
    bashed = await ral_tests.bit_bash(env.ral)
    assert {"psm_bridge.ctrl", "psm_bridge.timeout", "psm_bridge.cs_max",
            "psm_bridge.cmd_data"} <= set(bashed), bashed


@block_test
async def test_reads(dut):
    """A read of any size sends one request word {SEQ 0, TYPE 0, aligned
    address} and returns the response word byte-swapped (first byte in
    [31:24] becomes byte 0, little endian); byte and half reads carry the
    selected bytes in their lanes."""
    mem = {a: random.randrange(256) for a in range(0x200)}
    mem.update({0xFF_FFF0 + i: random.randrange(256) for i in range(16)})
    env = await start(dut, mem=mem, latency=lambda: random.randrange(4))
    addrs = [0x000, 0x004, 0x0F8, 0x1FC, 0xFF_FFFC, 0x10] + \
        [random.randrange(0, 0x200, 4) for _ in range(6)]
    for i, a in enumerate(addrs):
        sel = [0xF, 0b0001, 0b0010, 0b0100, 0b1000, 0b0011, 0b1100][i % 7]
        txn = await mem_read(env, a + (sel & -sel).bit_length() - 1, sel)
        assert not txn.err
        want = le_word(mem, a)
        mask = sum(0xFF << 8 * b for b in range(4) if sel >> b & 1)
        assert txn.rdata & mask == want & mask, \
            f"read {a:#x} sel {sel:#x}: {txn.rdata:#010x}, memory {want:#010x}"
        r = req_fields(env.psm.reqs[-1])
        assert r == {"seq": 0, "type": 0, "addr": a, "low": 0}, (hex(a), r)
    assert env.psm.tx == env.psm.reqs, "a read sent a data word"


@block_test
async def test_writes(dut):
    """A write sends {SEQ, TYPE = byte count, address of the first byte}
    and a data word with the first byte in [31:24]; the device writes
    exactly the selected bytes. Writes are posted: the bus write ends when
    both words are in TX, before the device would answer anything."""
    mem = {}
    env = await start(dut, mem=mem)
    model = {}
    for sel in (0b0001, 0b0010, 0b0100, 0b1000, 0b0011, 0b1100, 0b1111):
        for a in (0x100, 0xFF_FFF0, random.randrange(0, 1 << 24, 4)):
            data = random.getrandbits(32)
            n0 = len(env.psm.tx)
            txn = await mem_write(env, a, data, sel)
            assert not txn.err
            k = (sel & -sel).bit_length() - 1
            n = bin(sel).count("1")
            for b in range(4):
                if sel >> b & 1:
                    model[a + b] = (data >> 8 * b) & 0xFF
            hdr, dw = env.psm.tx[n0:n0 + 2]
            assert req_fields(hdr) == {"seq": 0, "type": n, "addr": a + k, "low": 0}, \
                (hex(hdr), sel)
            assert dw >> 24 == (data >> 8 * k) & 0xFF, f"first byte not in [31:24]: {dw:#x}"
            assert mem == model, f"sel {sel:#x}"
    cover_event("posted_write")
    env.psm.ready = lambda: False
    t0 = get_sim_time("ns")
    task = cocotb.start_soon(mem_write(env, 0x40, 0x1234_5678))
    await ClockCycles(env.clk, 120)
    assert not task.done(), "a write completed before its words were taken"
    env.psm.ready = lambda: True
    txn = await task
    assert not txn.err
    assert (get_sim_time("ns") - t0) / PERIOD_NS > 120
    cover_event("backpressure")
    assert le_word(mem, 0x40) == 0x1234_5678


@block_test
async def test_sel_zero_and_disabled(dut):
    """EN = 0: every read and write ends at once with an error and sends
    nothing; a write with no byte lanes completes normally (EN 0 or 1) and
    sends nothing; a CMD write fails and sets RSP to 0xFFFF_FFFF; RX words
    are drained while disabled."""
    env = await start(dut, mem={}, en=False)
    for sel in (0xF, 0b0001):
        t0 = get_sim_time("ns")
        txn = await mem_read(env, 0x10, sel)
        assert txn.err and (get_sim_time("ns") - t0) / PERIOD_NS < 70
        txn = await mem_write(env, 0x10, 0xFFFF_FFFF, sel)
        assert txn.err
    cover_error("disabled_rd")
    cover_error("disabled_wr")
    txn = await mem_write(env, 0x10, 0x1234, 0)
    assert not txn.err
    cover_event("sel0_write_dis")
    await env.ral.cmd_data.set(cmd_data=0x9F00_0000)
    txn = await env.bus.access(True, env.ral.cmd.address, 0x0000_1007)
    assert txn.err, "CMD while disabled did not fail"
    await env.ral.rsp.expect(rsp=0xFFFF_FFFF)
    cover_error("disabled_cmd")
    assert env.psm.tx == []
    env.psm.reply(0xDEAD_0001)
    env.psm.reply(0xDEAD_0002)
    await ClockCycles(env.clk, 6)
    assert env.psm.popped == [0xDEAD_0001, 0xDEAD_0002]
    cover_event("rx_drain_disabled")
    await env.ral.ctrl.set(en=1)
    txn = await mem_write(env, 0x10, 0x1234, 0)
    assert not txn.err and env.psm.tx == []
    cover_event("sel0_write_en")
    await env.ral.status.expect(timeout=0, busy=0)


async def seq_of(env, op, addr, sel=0xF):
    n0 = len(env.psm.reqs)
    if op == "rd":
        txn = await mem_read(env, addr, sel)
    else:
        txn = await mem_write(env, addr, random.getrandbits(32), sel)
    assert not txn.err
    return req_fields(env.psm.reqs[n0])["seq"]


@block_test
async def test_sequential_runs(dut):
    """With SEQ_EN = 1 an access is sequential when it continues the last
    one (same direction, next byte), is not at a page start (PAGE 256 B,
    1 KB, 4 KB; none) and the run is younger than CS_MAX clocks; a command
    or a direction change or a gap ends the run; SEQ_EN = 0 never marks
    one."""
    env = await start(dut, mem={}, seq_en=1)
    assert await seq_of(env, "rd", 0x0F0) == 0
    cover_seq("first")
    for a in range(0x0F4, 0x120, 4):
        assert await seq_of(env, "rd", a) == 1, hex(a)
    cover_seq("seq_rd")
    assert await seq_of(env, "wr", 0x120) == 0
    cover_seq("dir_change")
    assert await seq_of(env, "wr", 0x124, 0b0001) == 1
    assert await seq_of(env, "wr", 0x125, 0b0010) == 1
    assert await seq_of(env, "wr", 0x126, 0b1100) == 1
    assert await seq_of(env, "wr", 0x128) == 1
    cover_seq("seq_wr")
    assert await seq_of(env, "wr", 0x130) == 0
    cover_seq("gap")
    assert await seq_of(env, "rd", 0x134) == 0
    assert await seq_of(env, "rd", 0x138) == 1
    sizes = {0: None, 1: 0x100, 2: 0x400, 3: 0x1000}
    kinds = {0: "page_none", 1: "page_256", 2: "page_1k", 3: "page_4k"}
    for page, size in sizes.items():
        await env.ral.ctrl.set(en=1, seq_en=1, page=page)
        for b in (0x5100, 0x5400, 0x6000):
            await seq_of(env, "rd", b - 8)
            assert await seq_of(env, "rd", b - 4) == 1
            want = 0 if size and b % size == 0 else 1
            assert await seq_of(env, "rd", b) == want, f"PAGE {page}, access at {b:#x}"
            assert await seq_of(env, "rd", b + 4) == 1
        cover_seq(kinds[page])
    await env.ral.ctrl.set(en=1, seq_en=1, page=0)
    assert await seq_of(env, "rd", 0x1FFC) == 0
    assert await seq_of(env, "rd", 0x2000) == 1
    env.psm.cmd_reply = lambda h, d: 0
    await env.ral.cmd.set(nout_m1=7, nin=0, hold=1)
    assert await seq_of(env, "rd", 0x2004) == 0, "a command did not end the run"
    cover_seq("after_cmd")
    await env.ral.ctrl.set(en=1, seq_en=0)
    for a in (0x2008, 0x200C, 0x2010):
        assert await seq_of(env, "rd", a) == 0
    cover_seq("seq_disabled")


@block_test
async def test_cs_max(dut):
    """CS_MAX: an access is sequential only while the run (counted from its
    first, non-sequential access) is younger than CS_MAX clocks; the next
    access then starts a new run. At the boundary: an access whose frame
    starts d clocks after the run's first frame is sequential for
    d <= CS_MAX (the run age, counted from the clock after the first
    strobe, is d - 1 < CS_MAX). CS_MAX = 0 means no limit."""
    env = await start(dut, mem={}, seq_en=1)
    await env.ral.cs_max.set(cs_max=300)
    t0 = get_sim_time("ns")
    assert await seq_of(env, "rd", 0x0) == 0
    a, seqs = 4, []
    while (get_sim_time("ns") - t0) / PERIOD_NS < 520:
        seqs.append(((get_sim_time("ns") - t0) / PERIOD_NS, await seq_of(env, "rd", a)))
        a += 4
    first_new = next(i for i, (_, s) in enumerate(seqs) if s == 0)
    assert all(s for _, s in seqs[:first_new]), seqs
    assert seqs[first_new][0] >= 298 and seqs[first_new - 1][0] < 302, seqs
    assert seqs[first_new + 1][1] == 1, "no new run after the CS_MAX break"
    cover_seq("cs_max")
    base = 0x10000
    for cs_max in (100, 237):
        await env.ral.cs_max.set(cs_max=cs_max)
        for d in (cs_max - 1, cs_max, cs_max + 1, cs_max + 2):
            base += 0x100
            first = await env.mem_bus.access(False, base)
            n0 = len(env.psm.reqs)
            wait = first.t_start + (d - 1) * PERIOD_NS - get_sim_time("ns")
            await Timer(wait + PERIOD_NS // 4, "ns")
            txn = await env.mem_bus.access(False, base + 4)
            gap = round((txn.t_start - first.t_start) / PERIOD_NS)
            assert gap == d, (gap, d)
            seq = req_fields(env.psm.reqs[n0])["seq"]
            assert seq == (d <= cs_max), f"CS_MAX {cs_max}: access {d} clocks after the " \
                f"run start has SEQ = {seq}"
    await env.ral.cs_max.set(cs_max=0)
    assert await seq_of(env, "rd", 0x8000) == 0
    for i in range(1, 12):
        assert await seq_of(env, "rd", 0x8000 + 4 * i) == 1


@block_test
async def test_commands(dut):
    """CMD sends {CONT, TYPE 5, NOUT-1, NIN} and CMD_DATA; the CMD write
    ends when the response is in RSP; without HOLD a release word
    0x7000_0000 follows the response; HOLD sends none; CMD reads 0."""
    env = await start(dut, mem={}, latency=lambda: 25)
    env.psm.cmd_reply = lambda h, d: (d >> 3) ^ h
    for hold, cont, nout, nin in ((0, 0, 0, 0), (1, 0, 31, 32), (0, 1, 7, 8), (1, 1, 255, 255),
                                  (0, 0, 15, 16)):
        data = random.getrandbits(32)
        await env.ral.cmd_data.set(cmd_data=data)
        n0 = len(env.psm.tx)
        t0 = get_sim_time("ns")
        await env.ral.cmd.set(nout_m1=nout, nin=nin, hold=hold, cont=cont)
        dt = (get_sim_time("ns") - t0) / PERIOD_NS
        assert dt > 25, f"CMD write ended after {dt} clocks, before the response"
        hdr = (cont << 31) | (5 << 28) | (nout << 16) | (nin << 8)
        words = env.psm.tx[n0:]
        await ClockCycles(env.clk, 3)
        words = env.psm.tx[n0:]
        want = [hdr, data] + ([] if hold else [REL])
        assert words == want, ([hex(w) for w in words], [hex(w) for w in want])
        await env.ral.rsp.expect(rsp=(data >> 3) ^ hdr)
        await env.ral.cmd_data.expect(cmd_data=data)
        cover_cmd((hold, cont, "min" if nout == 0 else ("max" if nout == 255 else "mid")))
    assert int(await env.ral.cmd.get()) == 0
    cover_event("cmd_read_0")
    rsp = int(await env.ral.rsp.get())
    txn = await mem_read(env, 0x0)
    assert not txn.err
    await env.ral.rsp.expect(rsp=rsp)
    cover_event("rsp_kept")


@block_test
async def test_cmd_and_memory_ordering(dut):
    """One request at a time: a CMD written while a memory read waits for
    its response waits, then runs; a memory access during a command waits
    for the command to end. STATUS.BUSY is 1 while a request is in
    progress."""
    mem = {i: i & 0xFF for i in range(64)}
    env = await start(dut, mem=mem, latency=lambda: 80)
    rd = cocotb.start_soon(mem_read(env, 0x20))
    await ClockCycles(env.clk, 40)
    await env.ral.status.expect(busy=1)
    cover_event("busy_seen")
    await env.ral.cmd_data.set(cmd_data=0x0600_0000)
    t0 = get_sim_time("ns")
    await env.ral.cmd.set(nout_m1=7, nin=0)
    assert rd.done(), "CMD ended before the pending read"
    assert (get_sim_time("ns") - t0) / PERIOD_NS > 80
    assert (await rd).rdata == le_word(mem, 0x20)
    assert req_fields(env.psm.tx[0])["type"] == 0 and env.psm.tx[1] >> 28 == 5
    cover_event("cmd_waits_mem")
    await env.ral.status.expect(busy=0)
    n0 = len(env.psm.tx)
    cmd = cocotb.start_soon(env.ral.cmd.set(nout_m1=7, nin=8, hold=1))
    await ClockCycles(env.clk, 40)
    txn = await mem_read(env, 0x24)
    assert cmd.done(), "the memory read ended before the command"
    assert env.psm.tx[n0] >> 28 == 5 and req_fields(env.psm.tx[n0 + 2])["addr"] == 0x24, \
        [hex(w) for w in env.psm.tx[n0:]]
    assert txn.rdata == le_word(mem, 0x24)
    cover_event("mem_waits_cmd")


async def timed(coro):
    t0 = get_sim_time("ns")
    r = await coro
    return r, (get_sim_time("ns") - t0) / PERIOD_NS


@block_test
async def test_timeout(dut):
    """A request that the PSM does not take or answer within TIMEOUT clocks
    ends with an error (reads return 0xFFFF_FFFF), sets STATUS.TIMEOUT and
    clears EN; this in each state (request word, data word, response,
    release word) and for commands (RSP = 0xFFFF_FFFF). STATUS.TIMEOUT
    clears on a write of 1; a later response word is drained."""
    env = await start(dut, mem=None)
    r = env.ral
    psm = env.psm
    await r.timeout.set(timeout=200)

    async def case(name, coro, ready, is_cmd=False):
        await r.ctrl.set(en=1)
        psm.reset()
        psm.ready = ready()
        txn, dt = await timed(coro())
        assert txn.err, f"{name}: no error"
        assert 200 <= dt <= 200 + 100, f"{name}: error after {dt} clocks"
        if not txn.we:
            assert txn.rdata == 0 and len(txn.beats) == 1
        await r.status.expect(timeout=1, busy=0)
        await r.ctrl.expect(en=0)
        if is_cmd:
            await r.rsp.expect(rsp=0xFFFF_FFFF)
        await r.status.set(timeout=0)
        await r.status.expect(timeout=1)
        await r.status.set(timeout=1)
        await r.status.expect(timeout=0)
        cover_event("timeout_clear")
        cover_error(name)

    def never():
        return lambda: False

    def always():
        return lambda: True

    await case("timeout_hdr", lambda: env.mem_bus.access(False, 0x10), never)
    await case("timeout_data", lambda: env.mem_bus.access(True, 0x10, 5), lambda: psm.accept(1))
    await case("timeout_rsp", lambda: env.mem_bus.access(False, 0x10), always)
    await r.cmd_data.set(cmd_data=0x1234)
    await case("timeout_cmd_hdr", lambda: env.bus.access(True, r.cmd.address, 0x0001_0007),
               never, is_cmd=True)
    await case("timeout_cmd_data", lambda: env.bus.access(True, r.cmd.address, 0x0001_0007),
               lambda: psm.accept(1), is_cmd=True)
    await case("timeout_cmd_rsp", lambda: env.bus.access(True, r.cmd.address, 0x0001_0007),
               always, is_cmd=True)
    await r.ctrl.set(en=1)
    psm.reset()
    psm.ready = psm.accept(2)
    psm.reply(0xABCD_EF01)
    txn, dt = await timed(env.bus.access(True, r.cmd.address, 0x0000_0807))
    assert txn.err and 200 <= dt <= 300
    await r.rsp.expect(rsp=0xFFFF_FFFF)
    cover_error("timeout_rel")
    await r.status.set(timeout=1)
    psm.ready = lambda: True
    psm.reply(0x5555_0000)
    await ClockCycles(env.clk, 5)
    assert 0x5555_0000 in psm.popped, "late response not drained while EN = 0"
    await r.ctrl.set(en=1, seq_en=1)
    psm.reset()
    psm.respond = True
    psm.mem.update({i: i for i in range(16)})
    txn = await env.mem_bus.access(False, 0x4)
    assert not txn.err and txn.rdata == le_word(psm.mem, 4)
    n0 = len(psm.reqs)
    txn = await env.mem_bus.access(False, 0x8)
    assert req_fields(psm.reqs[n0])["seq"] == 1
    psm.respond = False
    psm.ready = lambda: False
    await r.timeout.set(timeout=100)
    txn = await env.mem_bus.access(False, 0xC)
    assert txn.err
    await r.status.set(timeout=1)
    await r.ctrl.set(en=1, seq_en=1)
    psm.reset()
    psm.ready = lambda: True
    psm.respond = True
    n0 = len(psm.reqs)
    txn = await env.mem_bus.access(False, 0x10)
    assert not txn.err and req_fields(psm.reqs[n0])["seq"] == 0, "run kept after a timeout"
    cover_seq("after_timeout")
    cover_event("recovery")


@block_test
async def test_timeout_zero(dut):
    """TIMEOUT = 0 is the longest wait, 65536 clocks, not "no timeout"."""
    env = await start(dut, mem=None, ready=lambda: False)
    await env.ral.timeout.set(timeout=0)
    txn, dt = await timed(env.mem_bus.access(False, 0x0))
    assert txn.err and 65536 <= dt <= 65536 + 100, dt
    await env.ral.status.expect(timeout=1)
    cover_event("timeout_65536")


@block_test
async def test_reg_holes_and_lanes(dut):
    """Offsets 0x1C-0xFFC read 0 and ignore writes; registers are written as
    whole words whatever the byte selects."""
    env = await start(dut, en=False)
    for off in (0x1C, 0x20, 0x3C, 0x400, 0xFFC):
        await env.bus.write(off, 0xFFFF_FFFF)
        assert await env.bus.read(off) == 0, hex(off)
    await env.ral.ctrl.expect(en=0, seq_en=0, page=0)
    await env.ral.timeout.expect(timeout=1024)
    cover_event("reg_holes")
    await env.bus.write(env.ral.cs_max.address, 0x0000_1234, sel=0b0010)
    await env.ral.cs_max.expect(cs_max=0x1234)
    await env.bus.write(env.ral.timeout.address, 0xFFFF_0042, sel=0b1100)
    await env.ral.timeout.expect(timeout=0x0042)
    await env.bus.write(env.ral.cmd_data.address, 0xA1B2_C3D4, sel=0b0001)
    assert await env.bus.read(env.ral.cmd_data.address, sel=0b1100) == 0xA1B2_C3D4
    assert await env.bus.read(env.ral.cmd_data.address, sel=0b0001) == 0xA1B2_C3D4
    cover_event("reg_byte_lanes")


@block_test
async def test_random_traffic(dut):
    """Random reads and writes of every size against a memory model, with
    random ready, response latency and sequential detection: every read
    returns the model's data and the device memory ends equal to the
    model."""
    mem = {}
    rnd = random.Random(11)
    env = await start(dut, mem=mem, ready=lambda: rnd.random() < 0.7,
                      latency=lambda: rnd.randrange(6), seq_en=1, page=1)
    model = {}
    a = 0x3F0
    for _ in range(150):
        if rnd.random() < 0.3:
            a = rnd.randrange(0, 0x800, 4)
        sel = rnd.choice([0xF, 0xF, 0xF, 0b0001, 0b0010, 0b0100, 0b1000, 0b0011, 0b1100])
        if rnd.random() < 0.5:
            data = rnd.getrandbits(32)
            txn = await mem_write(env, a, data, sel)
            for b in range(4):
                if sel >> b & 1:
                    model[a + b] = (data >> 8 * b) & 0xFF
        else:
            txn = await mem_read(env, a, sel)
            mask = sum(0xFF << 8 * b for b in range(4) if sel >> b & 1)
            assert txn.rdata & mask == le_word(model, a) & mask, hex(a)
        assert not txn.err
        a = (a + 4) & 0xFFF
    await ClockCycles(env.clk, 10)
    assert mem == model
    await env.ral.status.expect(timeout=0, busy=0)
