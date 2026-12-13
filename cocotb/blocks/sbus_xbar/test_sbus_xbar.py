# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import random
from types import SimpleNamespace

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge, ReadOnly, with_timeout
from cocotb.utils import get_sim_time
from cocotb_coverage.coverage import CoverCross, CoverPoint

from env import PERIOD_NS, block_test
from sbus import SbusTarget, header_bits

N = 5
DBG_M = 4
PRESENT = [0, 1, 2, 5, 15, 17, 25]
ABSENT_REG = [3, 4, 7, 12]
ABSENT_MEM = [16, 24, 31]
DBG_MASK = 1 << DBG_M


def aw_of(win):
    return 22 if win >= 16 else 10


def now():
    return int(get_sim_time("ns") // PERIOD_NS)


@CoverPoint("sbus_xbar.func.master", xf=lambda m, w, we: m, bins=list(range(N)))
@CoverPoint("sbus_xbar.func.window", xf=lambda m, w, we: w, bins=PRESENT)
@CoverPoint("sbus_xbar.func.kind", xf=lambda m, w, we: "mem" if w >= 16 else "reg",
            bins=["reg", "mem"])
@CoverPoint("sbus_xbar.func.op", xf=lambda m, w, we: "wr" if we else "rd", bins=["rd", "wr"])
@CoverCross("sbus_xbar.func.master_x_kind", items=["sbus_xbar.func.master", "sbus_xbar.func.kind"])
@CoverCross("sbus_xbar.func.master_x_op", items=["sbus_xbar.func.master", "sbus_xbar.func.op"])
def cover_access(m, w, we):
    pass


@CoverPoint("sbus_xbar.func.contenders", bins=[1, 2, 3, 4, 5])
def cover_contenders(n):
    pass


@CoverPoint("sbus_xbar.func.concurrent_windows", bins=[1, 2, 3, 4, 5])
def cover_concurrent(n):
    pass


@CoverPoint("sbus_xbar.func.dbg_flag", xf=lambda m, v: (m == DBG_M, v), bins=[(True, 1), (False, 0)],
            bins_labels=["dbg_master_flagged", "other_master_clear"])
def cover_dbg(m, v):
    pass


@CoverPoint("sbus_xbar.func.err_kind", bins=["reg", "mem"])
def cover_err(k):
    pass


@CoverPoint("sbus_xbar.func.rsp", bins=["ok_read", "ok_write", "target_err_read",
                                        "target_err_write"])
def cover_rsp(r):
    pass


@CoverPoint("sbus_xbar.func.grant_order", bins=["next_higher", "wrap_to_lower"])
def cover_order(o):
    pass


EVENTS = ["interleave_checked", "gnt_waits_for_busy", "err_single_pulse", "err_repeat_while_held",
          "fair_hammer", "reset_midframe", "back_to_back_same_master", "route_no_cross_talk",
          "absent_no_activity", "same_cycle_requests"]


@CoverPoint("sbus_xbar.func.event", bins=EVENTS)
def cover_event(e):
    pass


class Result(SimpleNamespace):
    pass


class Bench:
    """Five Python masters on the m_ side, SbusTarget models on the
    present windows and a cycle-by-cycle checker that the lanes of the
    crossbar follow the masters' windows."""

    def __init__(self, dut, latency=2):
        self.dut = dut
        self.clk = dut.clk
        self.state = [SimpleNamespace(win=None, tx=False, wait=False, active=False)
                      for _ in range(N)]
        self.targets = {}
        self.grants = []
        self.idx = 0
        self.reqwin = [None] * N
        self.owner = {}
        self.checks = 0
        for w in PRESENT:
            ns = SimpleNamespace(**{
                f"s{w}_tx_vld": dut.s_tx_vld[w], f"s{w}_tx": dut.s_tx[w],
                f"s{w}_rx_vld": dut.s_rx_vld[w], f"s{w}_rx": dut.s_rx[w]})
            self.targets[w] = SbusTarget(ns, f"s{w}", self.clk, aw=aw_of(w), latency=latency)
        for m in range(N):
            dut.m_req[m].value = 0
            dut.m_tx_vld[m].value = 0
            dut.m_tx[m].value = 0
        dut.m_idx.value = 0
        self.checker = cocotb.start_soon(self.check())

    def stop(self):
        self.checker.cancel()
        for t in self.targets.values():
            t.stop()

    async def check(self):
        """Every cycle: the request lane of window w is high exactly when
        a master addressing w drives tx_vld, at most one master does, a
        waiting master sees exactly its window's response lane, and
        nobody else sees a response."""
        dut = self.dut
        while True:
            await RisingEdge(self.clk)
            await ReadOnly()
            if not dut.rst_n.value:
                continue
            drivers = {}
            for m, st in enumerate(self.state):
                if st.tx and st.win is not None:
                    drivers.setdefault(st.win, []).append(m)
            for w, ms in drivers.items():
                assert len(ms) == 1, f"masters {ms} drive window {w} at once"
            tvld = int(dut.s_tx_vld.value)
            for w in range(32):
                want = w in drivers
                assert bool(tvld >> w & 1) == want, f"s_tx_vld[{w}] = {tvld >> w & 1}, want {int(want)}"
                if want:
                    m = drivers[w][0]
                    assert int(dut.s_tx.value) >> w & 1 == int(dut.m_tx[m].value)
            svld = int(dut.s_rx_vld.value)
            srx = int(dut.s_rx.value)
            for m, st in enumerate(self.state):
                got = int(dut.m_rx_vld[m].value)
                if st.wait:
                    assert got == svld >> st.win & 1, f"m{m} rx_vld {got}, window {st.win}"
                    if got:
                        assert int(dut.m_rx[m].value) == srx >> st.win & 1
                else:
                    assert got == 0, f"m{m} sees a response while not waiting"
                    assert int(dut.m_rx[m].value) == 0
            for m in range(N):
                if dut.m_gnt[m].value:
                    self.owner[self.reqwin[m]] = m
            sdbg = int(dut.s_dbg.value)
            for w in range(32):
                if sdbg >> w & 1:
                    assert w in PRESENT
                    assert self.owner.get(w) == DBG_M, f"s_dbg[{w}] with owner m{self.owner.get(w)}"
            for w in ABSENT_REG + ABSENT_MEM:
                assert not (tvld >> w & 1)
            active = {st.win for st in self.state if st.active}
            if active:
                cover_concurrent(len(active))
            self.checks += 1

    async def access(self, m, win, we, addr=0, data=0, sel=0xF, hold_req=0):
        """One frame by master m the way sbus_master drives it: req and
        idx/mem until gnt (or err), then the request beats, then wait for
        the response. Returns a Result."""
        dut = self.dut
        st = self.state[m]
        r = Result(m=m, win=win, we=we, err_pulses=0, gnt=None, rdata=None, rsp=[],
                   dbg=[], t_req=None, t_end=None, bus_err=False, absent=False)
        mem = win >= 16
        idx = win & 15
        await FallingEdge(self.clk)
        r.t_req = now()
        self.reqwin[m] = win
        dut.m_req[m].value = 1
        self.set_idx(m, idx)
        dut.m_mem[m].value = int(mem)
        waited = 0
        while True:
            await FallingEdge(self.clk)
            waited += 1
            if dut.m_gnt[m].value:
                r.gnt = now()
                break
            if dut.m_err[m].value:
                r.absent = True
                r.err_pulses += 1
                break
            assert waited < 20000, f"m{m} waited {waited} clocks for window {win}"
        if r.absent:
            for _ in range(hold_req):
                await FallingEdge(self.clk)
                r.err_pulses += int(dut.m_err[m].value)
            await FallingEdge(self.clk)
            dut.m_req[m].value = 0
            return r
        self.grants.append((r.gnt, m, win))
        st.win = win
        st.active = True
        bits = header_bits(we, addr, sel, aw_of(win))
        if we:
            bits += [(data >> i) & 1 for i in range(32)]
        await FallingEdge(self.clk)
        dut.m_req[m].value = 0
        st.tx = True
        for b in bits:
            dut.m_tx_vld[m].value = 1
            dut.m_tx[m].value = b
            r.dbg.append(int(dut.s_dbg[win].value))
            await FallingEdge(self.clk)
        dut.m_tx_vld[m].value = 0
        dut.m_tx[m].value = 0
        st.tx = False
        st.wait = True
        waited = 0
        while not dut.m_rx_vld[m].value:
            await FallingEdge(self.clk)
            waited += 1
            assert waited < 5000, f"m{m} no response from window {win}"
        while dut.m_rx_vld[m].value:
            r.rsp.append(int(dut.m_rx[m].value))
            r.dbg.append(int(dut.s_dbg[win].value))
            await FallingEdge(self.clk)
        st.wait = False
        r.t_end = now()
        await FallingEdge(self.clk)
        st.active = False
        st.win = None
        if len(r.rsp) == 1:
            r.bus_err = bool(r.rsp[0])
        else:
            assert len(r.rsp) == 32, f"response of {len(r.rsp)} beats"
            r.rdata = sum(b << i for i, b in enumerate(r.rsp))
        cover_access(m, win, we)
        if r.bus_err:
            cover_rsp("target_err_write" if we else "target_err_read")
        else:
            cover_rsp("ok_write" if we else "ok_read")
        for v in r.dbg:
            cover_dbg(m, v)
        return r

    def set_idx(self, m, idx):
        self.idx = (self.idx & ~(0xF << 4 * m)) | (idx << 4 * m)
        self.dut.m_idx.value = self.idx

    async def rd(self, m, win, addr, **kw):
        r = await self.access(m, win, False, addr, **kw)
        return r

    async def wr(self, m, win, addr, data, **kw):
        return await self.access(m, win, True, addr, data, **kw)


async def start(dut, latency=2):
    cocotb.start_soon(Clock(dut.clk, PERIOD_NS, unit="ns").start())
    dut.rst_n.value = 0
    dut.m_req.value = 0
    dut.m_idx.value = 0
    dut.m_mem.value = 0
    dut.m_tx_vld.value = 0
    dut.m_tx.value = 0
    dut.s_rx_vld.value = 0
    dut.s_rx.value = 0
    await ClockCycles(dut.clk, 5)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 2)
    return Bench(dut, latency)


def expect_word(r, want):
    assert r.rdata == want, f"m{r.m} win {r.win}: {r.rdata:#010x}, expected {want:#010x}"


@block_test
async def test_routing(dut):
    """Each master reaches each present window, register and memory: a
    write then a read of its own word comes back from the window it
    addressed and not from another one (windows hold distinct data at the
    same address), with 32 read beats and a 1 beat write response."""
    b = await start(dut)
    for m in range(N):
        for w in PRESENT:
            addr = 0x40 + 4 * m
            data = random.getrandbits(32)
            r = await b.wr(m, w, addr, data)
            assert len(r.rsp) == 1 and not r.bus_err
            assert r.gnt - r.t_req <= 3
            cover_contenders(1)
            r = await b.rd(m, w, addr)
            expect_word(r, data)
    for w in PRESENT:
        r = await b.rd(0, w, 0x40)
        assert r.rdata == b.targets[w].mem[0x40 >> 2]
    seen = {w: len(b.targets[w].log) for w in PRESENT}
    assert all(n == 2 * N + 1 for n in seen.values()), seen
    cover_event("route_no_cross_talk")
    b.stop()


@block_test
async def test_absent_windows(dut):
    """A window with no target answers with a one-cycle err pulse and no
    grant, the request never reaches a target, and held requests repeat
    the pulse every other cycle."""
    b = await start(dut)
    before = {w: len(b.targets[w].log) for w in PRESENT}
    for m in range(N):
        for w in ABSENT_REG + ABSENT_MEM:
            r = await b.rd(m, w, 0x10)
            assert r.absent and r.gnt is None and r.err_pulses == 1
            cover_err("mem" if w >= 16 else "reg")
    cover_event("err_single_pulse")
    r = await b.access(1, ABSENT_REG[0], True, 0x10, 5, hold_req=5)
    assert r.err_pulses == 3, r.err_pulses
    cover_event("err_repeat_while_held")
    assert all(len(b.targets[w].log) == before[w] for w in PRESENT)
    assert int(dut.s_tx_vld.value) == 0
    cover_event("absent_no_activity")
    r = await b.wr(2, 1, 0x20, 0x1234)
    assert not r.absent and not r.bus_err
    b.stop()


@block_test
async def test_absent_does_not_block(dut):
    """A master asking for an absent window while another master is mid
    frame on a present window gets its err and the other access
    completes unharmed."""
    b = await start(dut, latency=30)
    t = cocotb.start_soon(b.wr(0, 1, 0x30, 0xABCD_0123))
    await ClockCycles(dut.clk, 20)
    errs = await b.rd(3, 3, 0)
    assert errs.absent
    r = await t
    assert not r.bus_err
    r = await b.rd(4, 1, 0x30)
    expect_word(r, 0xABCD_0123)
    b.stop()


@block_test
async def test_concurrent_windows(dut):
    """Five masters on five different windows at once: all frames overlap
    in time (up to 5 windows busy), every master gets its own response
    and its own data, and none waits for another."""
    b = await start(dut, latency=25)
    wins = [0, 1, 2, 17, 25]
    for w in PRESENT:
        for k in range(8):
            b.targets[w].mem[k] = random.getrandbits(32)
    for rnd in range(3):
        random.shuffle(wins)
        tasks = [cocotb.start_soon(b.rd(m, wins[m], 4 * m)) for m in range(N)]
        rs = [await t for t in tasks]
        for m, r in enumerate(rs):
            expect_word(r, b.targets[wins[m]].mem[m])
            assert r.gnt - r.t_req <= 3, f"m{m} waited {r.gnt - r.t_req}"
        assert max(r.t_end for r in rs) - min(r.t_req for r in rs) < 180
    tasks = [cocotb.start_soon(b.wr(m, wins[m], 0x80, 0xF000 + m)) for m in range(N)]
    for t in tasks:
        await t
    for m in range(N):
        assert b.targets[wins[m]].mem[0x80 >> 2] == 0xF000 + m
    b.stop()


@block_test
async def test_dbg_flag(dut):
    """s_dbg of a window is high through the frame and response of the
    debug master (master 4) and low for the other masters, per window,
    also while two windows are busy at once."""
    b = await start(dut, latency=10)
    for m in range(N):
        for w in (1, 17):
            r = await b.rd(m, w, 0x44)
            assert set(r.dbg) == {1 if m == DBG_M else 0}, (m, w, r.dbg)
            assert len(r.dbg) > 30
    t0 = cocotb.start_soon(b.rd(0, 2, 0))
    t4 = cocotb.start_soon(b.rd(4, 5, 0))
    r0, r4 = await t0, await t4
    assert set(r0.dbg) == {0} and set(r4.dbg) == {1}
    assert int(dut.s_dbg.value) == 0
    b.stop()


@block_test
async def test_target_error_passthrough(dut):
    """A target's single error beat reaches the requesting master as a
    1-beat response for a read as well as a write, and the window is
    free for the next access afterwards."""
    b = await start(dut)
    b.targets[1].error = lambda t: t.addr == 0x7C
    b.targets[17].error = lambda t: t.addr == 0x7C
    for w in (1, 17):
        r = await b.rd(2, w, 0x7C)
        assert r.bus_err and len(r.rsp) == 1
        r = await b.wr(3, w, 0x7C, 5)
        assert r.bus_err and len(r.rsp) == 1
        r = await b.wr(3, w, 0x78, 0x77)
        assert not r.bus_err and len(r.rsp) == 1
        expect_word(await b.rd(0, w, 0x78), 0x77)
    b.stop()


def next_owner(last, req):
    """Reference round-robin: the first requester after the last owner,
    wrapping to the lowest index."""
    higher = [m for m in sorted(req) if last is not None and m > last]
    if higher:
        cover_order("next_higher")
        return higher[0]
    cover_order("wrap_to_lower")
    return min(req)


@block_test
async def test_round_robin_order(dut):
    """With a blocker holding a window while others request at the same
    time, the grants follow the first-requester-after-the-last-owner
    order over many random request sets."""
    b = await start(dut, latency=30)
    for rnd in range(24):
        blk = random.randrange(N)
        task = cocotb.start_soon(b.rd(blk, 1, 0x0))
        while not (b.grants and b.grants[-1][1] == blk and b.grants[-1][0] >= now() - 2):
            await FallingEdge(dut.clk)
        others = random.sample([m for m in range(N) if m != blk], random.randint(1, N - 1))
        n0 = len(b.grants)
        tasks = [cocotb.start_soon(b.rd(m, 1, 4 * m)) for m in others]
        cover_contenders(len(others) + 1)
        await task
        for t in tasks:
            await t
        order = [g[1] for g in b.grants[n0:] if g[2] == 1]
        want = []
        pend = set(others)
        last = blk
        while pend:
            last = next_owner(last, pend)
            want.append(last)
            pend.discard(last)
        assert order == want, f"round {rnd}: granted {order}, round robin {want}"
    cover_event("same_cycle_requests")
    b.stop()


@block_test
async def test_fairness_hammer(dut):
    """Five masters hammer one window back to back: grants rotate in
    strict order, every master gets the same share (within one), and a
    waiting master gets the window within N-1 accesses of the others."""
    b = await start(dut, latency=2)
    log = []
    stop = False

    async def hammer(m):
        k = 0
        while not stop:
            r = await b.rd(m, 1, 0)
            log.append(r)
            k += 1

    tasks = [cocotb.start_soon(hammer(m)) for m in range(N)]
    await ClockCycles(dut.clk, 6000)
    stop = True
    for t in tasks:
        await t
    grants = [g for g in b.grants if g[2] == 1]
    order = [g[1] for g in grants]
    assert len(order) > 100
    for a, c in zip(order[N:], order[:-N]):
        assert a == c, f"order not periodic: {order[:20]}"
    counts = [order.count(m) for m in range(N)]
    assert max(counts) - min(counts) <= 1, counts
    worst = 0
    for r in log:
        others = sum(1 for g in grants if r.t_req <= g[0] < r.gnt and g[1] != r.m)
        worst = max(worst, others)
    assert worst <= N - 1, f"a master waited out {worst} accesses"
    cover_event("fair_hammer")
    b.stop()


@block_test
async def test_gnt_waits_for_response(dut):
    """A second master asking for a busy window is not granted before the
    first master's response has ended, then is granted within a few
    clocks; the same master can go again at once."""
    b = await start(dut, latency=40)
    t1 = cocotb.start_soon(b.rd(0, 5, 0x10))
    await ClockCycles(dut.clk, 25)
    t2 = cocotb.start_soon(b.rd(3, 5, 0x14))
    r1 = await t1
    r2 = await t2
    assert r2.gnt > r1.t_end, (r1.t_end, r2.gnt)
    assert r2.gnt - r1.t_end <= 6, (r1.t_end, r2.gnt)
    cover_event("gnt_waits_for_busy")
    for _ in range(3):
        r = await b.rd(2, 5, 0x10)
        assert r.gnt - r.t_req <= 3
    cover_event("back_to_back_same_master")
    b.stop()


@block_test
async def test_random_traffic(dut):
    """Five masters issue 80 random reads and writes each, to random
    present windows (and now and then an absent one), concurrently with
    random target latencies. Each master owns its own words, so a read
    must return what that master wrote, whatever the other masters do:
    this fails on any misrouted frame or response or interleaved
    frame."""
    b = await start(dut, latency=lambda t: random.randint(1, 8))
    done = [0] * N

    async def worker(m):
        shadow = {}
        for i in range(80):
            await ClockCycles(dut.clk, random.choice([0, 0, 1, 3, 9]))
            if random.random() < 0.06:
                w = random.choice(ABSENT_REG + ABSENT_MEM)
                r = await b.rd(m, w, 0)
                assert r.absent
                continue
            w = random.choice(PRESENT)
            addr = (m * 16 + random.randrange(16)) * 4
            if random.random() < 0.5:
                data = random.getrandbits(32)
                sel = random.choice([0xF, 0x1, 0x2, 0x4, 0x8, 0x3, 0xC])
                r = await b.wr(m, w, addr, data, sel=sel)
                assert not r.bus_err
                old = shadow.get((w, addr), 0)
                for k in range(4):
                    if sel >> k & 1:
                        old = (old & ~(0xFF << 8 * k)) | (data & (0xFF << 8 * k))
                shadow[(w, addr)] = old
            else:
                r = await b.rd(m, w, addr)
                if (w, addr) in shadow:
                    expect_word(r, shadow[(w, addr)])
            done[m] += 1
        return shadow

    tasks = [cocotb.start_soon(worker(m)) for m in range(N)]
    for t in tasks:
        await with_timeout(t, 4_000_000, "ns")
    assert min(done) > 60
    assert b.checks > 1000
    cover_event("interleave_checked")
    b.stop()


@block_test
async def test_reset_midframe(dut):
    """A reset in the middle of a frame frees every window and drops all
    grants: after it the same window is granted at once and answers
    normally."""
    b = await start(dut, latency=40)
    task = cocotb.start_soon(b.rd(1, 2, 0x20))
    await ClockCycles(dut.clk, 30)
    task.cancel()
    b.stop()
    await FallingEdge(dut.clk)
    dut.rst_n.value = 0
    dut.m_req.value = 0
    dut.m_tx_vld.value = 0
    dut.m_tx.value = 0
    await ClockCycles(dut.clk, 3)
    dut.s_rx_vld.value = 0
    dut.s_rx.value = 0
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 2)
    assert int(dut.m_gnt.value) == 0 and int(dut.s_tx_vld.value) == 0
    b = Bench(dut, latency=2)
    r = await b.wr(3, 2, 0x20, 0xBEEF)
    assert r.gnt - r.t_req <= 3 and not r.bus_err
    expect_word(await b.rd(0, 2, 0x20), 0xBEEF)
    cover_event("reset_midframe")
    b.stop()
