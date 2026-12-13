# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import os
import random
import sys
from pathlib import Path

import cocotb
import pytest
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge, Timer
from cocotb_coverage.coverage import CoverCross, CoverPoint

sys.path.append(str(Path(__file__).resolve().parents[2]))

import mbist as M
from env import PERIOD_NS, block_test

VARIANT = os.environ["BLOCK_VARIANT"]
IS_ROM = VARIANT.startswith("rom")
DEPTH, WIDTH = {"sram8": (16, 8), "sram32": (16, 32), "rom32": (64, 32), "rom8": (2048, 8)}[VARIANT]
ROW_LSB = {"sram8": 2, "sram32": 1}.get(VARIANT, 0)
INST_ID = {"sram8": 5, "sram32": 9, "rom32": 3, "rom8": 13}[VARIANT]
AW = M.clog2(DEPTH)
WMASK = (1 << WIDTH) - 1
ALL_ONES = 0xFFFF_FFFF



def only_sram():
    if IS_ROM:
        pytest.skip("SRAM wrappers only")


def only_rom():
    if not IS_ROM:
        pytest.skip("ROM wrappers only")


@CoverPoint("mbist.func.alg", xf=lambda r: r["alg"], bins=[0, 1, 2, 3])
@CoverPoint("mbist.func.chk", xf=lambda r: r["chk"], bins=[0, 1, 2, 3])
@CoverCross("mbist.func.alg_x_chk", items=["mbist.func.alg", "mbist.func.chk"])
@CoverPoint("mbist.func.bg_sel", xf=lambda r: r["bg_sel"], bins=list(range(8)))
@CoverPoint("mbist.func.bg_col", xf=lambda r: r["bg_col"], bins=[0, 1])
@CoverPoint("mbist.func.bg_row", xf=lambda r: r["bg_row"], bins=[0, 1])
@CoverCross("mbist.func.bg_col_x_row", items=["mbist.func.bg_col", "mbist.func.bg_row"])
@CoverPoint("mbist.func.sof_resume", xf=lambda r: (r["sof"], r["resume"]),
            bins=[(0, 0), (1, 0), (1, 1)])
def cover_run(r):
    pass


FAULTS = ["sa0", "sa1", "tf_rise", "tf_fall", "cf_idempotent", "cf_inversion", "addr_alias"]


@CoverPoint("mbist.func.fault", xf=lambda r: r[0], bins=FAULTS)
@CoverPoint("mbist.func.fault_alg", xf=lambda r: r[1], bins=[0, 1])
@CoverCross("mbist.func.fault_x_alg", items=["mbist.func.fault", "mbist.func.fault_alg"])
@CoverPoint("mbist.func.fault_addr", xf=lambda r: r[2], bins=["first", "middle", "last"])
@CoverPoint("mbist.func.fault_bit", xf=lambda r: r[3], bins=["lsb", "middle", "msb"])
@CoverPoint("mbist.func.fault_sof", xf=lambda r: r[4], bins=[0, 1])
def cover_fault(r):
    pass


@CoverPoint("mbist.func.fault_port", bins=["port1_only", "port2_only", "both"])
def cover_port(p):
    pass


@CoverPoint("mbist.func.rom_run", xf=lambda r: r, bins=["full_two_pass", "up_only", "partial_two_pass",
                                                      "single_word", "last_word", "first_word"])
def cover_rom_run(r):
    pass


@CoverPoint("mbist.func.wir_code", bins=list(range(8)))
def cover_wir(c):
    pass


EVENTS = ["sof_halt", "resume_continue", "restart_clears", "en_clear_aborts", "start_en0_discarded",
          "start_with_en", "start_while_busy", "busy_capture", "ready_poll", "bypass_delay",
          "info", "mode_handover", "func_blocked", "bg_readback", "readout_resume",
          "reset_mid_run", "update_only_on_falling", "restart_after_done", "chk_none",
          "func_port2", "rom_full", "rom_partial", "rom_up_only", "rom_single_word",
          "rom_fail", "rom_locate", "rom_abort", "rom_exp_const", "rom_func_read",
          "rom_reset", "cycle_count", "shift_without_update"]


@CoverPoint("mbist.func.event", bins=EVENTS)
def cover_event(e):
    pass


class Wsp:
    """IEEE 1500 serial port driver with the interface of mbist.Jtag that
    mbist.Chain uses: a DR scan is Capture, n x Shift, Update."""

    def __init__(self, dut):
        self.dut = dut
        self.ir = None
        self.ticks = 0

    def quiet(self):
        d = self.dut
        d.select_wir.value = 0
        d.capture_wr.value = 0
        d.shift_wr.value = 0
        d.update_wr.value = 0
        d.wsi.value = 0

    async def tick(self):
        d = self.dut
        await Timer(20, "ns")
        wso = d.wso.value
        d.wrck.value = 1
        await Timer(30, "ns")
        d.wrck.value = 0
        await Timer(20, "ns")
        self.ticks += 1
        return wso

    async def reset(self):
        d = self.dut
        d.wrstn.value = 0
        await Timer(200, "ns")
        d.wrstn.value = 1
        await Timer(100, "ns")
        self.ir = None

    async def idle(self, n):
        self.quiet()
        for _ in range(n):
            await self.tick()

    async def shift_ir(self, value):
        self.ir = value

    async def shift_dr(self, value, n, update=True):
        d = self.dut
        d.select_wir.value = int(self.ir == M.I_MBIST_WIR)
        d.capture_wr.value = 1
        await self.tick()
        d.capture_wr.value = 0
        d.shift_wr.value = 1
        out = 0
        for i in range(n):
            d.wsi.value = (value >> i) & 1
            out |= int(await self.tick()) << i
        d.shift_wr.value = 0
        d.wsi.value = 0
        if update:
            d.update_wr.value = 1
            await self.tick()
            d.update_wr.value = 0
        d.select_wir.value = 0
        return out


FIELDS = {"sa_en": (0, 1), "sa_val": (1, 1), "sa_port": (2, 2), "sa_addr": (4, 8),
          "sa_bit": (12, 6), "tf_en": (18, 1), "tf_dir": (19, 1), "tf_addr": (20, 8),
          "tf_bit": (28, 6), "cf_en": (34, 1), "cf_trig": (35, 1), "cf_inv": (36, 1),
          "cf_val": (37, 1), "ag_addr": (38, 8), "ag_bit": (46, 6), "vi_addr": (52, 8),
          "vi_bit": (60, 6), "af_en": (66, 1), "af_a": (67, 8), "af_b": (75, 8)}


def pack_flt(f):
    v = 0
    for k, x in f.items():
        lsb, w = FIELDS[k]
        v |= (x & ((1 << w) - 1)) << lsb
    return v


def stuck(addr, bit, val, port=3):
    return {"sa_en": 1, "sa_val": val, "sa_port": port, "sa_addr": addr, "sa_bit": bit}


def transition(addr, bit, cannot_fall):
    return {"tf_en": 1, "tf_dir": cannot_fall, "tf_addr": addr, "tf_bit": bit}


def coupling(ag_addr, ag_bit, vi_addr, vi_bit, falling, invert, val=0):
    return {"cf_en": 1, "cf_trig": falling, "cf_inv": invert, "cf_val": val, "ag_addr": ag_addr,
            "ag_bit": ag_bit, "vi_addr": vi_addr, "vi_bit": vi_bit}


def alias(a, b):
    return {"af_en": 1, "af_a": a, "af_b": b}


def background(a, bg_sel, bg_col, bg_row):
    rl = ROW_LSB if ROW_LSB < AW else 0
    bgv = 0
    for i in range(WIDTH):
        if bg_sel and (i >> (bg_sel - 1)) & 1:
            bgv |= 1 << i
    inv = ((bg_col & a) & 1) ^ (bg_row & (a >> rl) & 1)
    return bgv, (WMASK if inv else 0)


class Ref:
    """Fault-free-or-faulty 1R1W memory: the python mirror of
    models.sv, and the march engine of the TRM (ELEM x ADDR x OP)."""

    def __init__(self, flt=None):
        self.f = flt or {}
        self.mem = [0] * DEPTH

    def ae(self, a):
        f = self.f
        return f["af_b"] if f.get("af_en") and a == f["af_a"] else a

    def read(self, a, port):
        f = self.f
        a = self.ae(a)
        v = self.mem[a]
        if f.get("sa_en") and (f["sa_port"] >> port) & 1 and a == f["sa_addr"]:
            v = (v & ~(1 << f["sa_bit"])) | (f["sa_val"] << f["sa_bit"])
        return v

    def write(self, a, d):
        f = self.f
        a = self.ae(a)
        old = new = self.mem[a]
        new = d
        if f.get("tf_en") and a == f["tf_addr"]:
            o, n = (old >> f["tf_bit"]) & 1, (new >> f["tf_bit"]) & 1
            if (not f["tf_dir"] and not o and n) or (f["tf_dir"] and o and not n):
                new = (new & ~(1 << f["tf_bit"])) | (o << f["tf_bit"])
        self.mem[a] = new
        if f.get("cf_en") and a == f["ag_addr"]:
            o, n = (old >> f["ag_bit"]) & 1, (new >> f["ag_bit"]) & 1
            if (not f["cf_trig"] and not o and n) or (f["cf_trig"] and o and not n):
                vi, vb = f["vi_addr"], f["vi_bit"]
                cur = (self.mem[vi] >> vb) & 1
                nv = 1 - cur if f["cf_inv"] else f["cf_val"]
                self.mem[vi] = (self.mem[vi] & ~(1 << vb)) | (nv << vb)

    def march(self, alg, chk=3, bg_sel=0, bg_col=0, bg_row=0):
        """Run the algorithm; returns every failing compare as
        (elem, op, addr, failing bits)."""
        events = []
        for elem, w in enumerate(M.assemble(M.ALGS[alg])):
            n = (w >> 12) & 7
            addrs = range(DEPTH - 1, -1, -1) if w >> 15 else range(DEPTH)
            for a in addrs:
                bgv, inv = background(a, bg_sel, bg_col, bg_row)
                for opi in range(n):
                    op = (w >> (2 * opi)) & 3
                    d = bgv ^ inv ^ (WMASK if op & 1 else 0)
                    if op & 2:
                        self.write(a, d)
                    else:
                        x = 0
                        if chk & 1:
                            x |= self.read(a, 0) ^ d
                        if chk & 2:
                            x |= self.read(a, 1) ^ d
                        if x:
                            events.append((elem, opi, a, x))
        return events


def n_elem(alg):
    return len(M.assemble(M.ALGS[alg]))


def expect_cycles(alg, chk):
    cyc = n_elem(alg) + 1
    for w in M.assemble(M.ALGS[alg]):
        for opi in range((w >> 12) & 7):
            op = (w >> (2 * opi)) & 3
            cyc += DEPTH * (1 if op & 2 else (3 if chk & 2 else 2))
    return cyc


def expect_done(events, alg, sof):
    bits = 0
    for e in events:
        bits = e[3] if sof else bits | e[3]
    return M.Status(done=1, busy=0, fail=int(bool(events)), halted=0, clk_ready=1,
                    elem=n_elem(alg), op=0, addr=DEPTH - 1, fail_bits=bits)


def expect_halt(e):
    return M.Status(done=0, busy=0, fail=1, halted=1, clk_ready=1, elem=e[0], op=e[1], addr=e[2],
                    fail_bits=e[3])


def expect_idle():
    return M.Status(done=0, busy=0, fail=0, halted=0, clk_ready=1, elem=0, op=0, addr=0, fail_bits=0)


class Host:
    """One wrapper behind a Wsp: control, status, runs and cycle counting."""

    def __init__(self, dut):
        self.dut = dut
        self.wsp = Wsp(dut)
        if IS_ROM:
            image = [M.rom_word(a, WIDTH) for a in range(DEPTH)]
            self.w = M.RomWrapper(DEPTH, WIDTH, INST_ID, image)
        else:
            self.w = M.Wrapper(DEPTH, WIDTH, INST_ID)
        self.chain = M.Chain(self.wsp, [self.w])
        self.cycles = None

    async def start(self):
        d = self.dut
        cocotb.start_soon(Clock(d.clk, PERIOD_NS, unit="ns").start())
        self.wsp.quiet()
        d.wrck.value = 0
        d.wrstn.value = 0
        d.f_ce1.value = 0
        d.f_a1.value = 0
        d.f_d1.value = 0
        d.f_we1.value = 0
        d.f_ce2.value = 0
        d.f_a2.value = 0
        d.flt.value = 0
        await Timer(100, "ns")
        d.wrstn.value = 1
        await Timer(100, "ns")
        await RisingEdge(d.clk)
        await Timer(1, "ns")
        cocotb.start_soon(self.counter())

    async def counter(self):
        d = self.dut
        n = None
        while True:
            await RisingEdge(d.clk)
            if int(d.mbist_mode.value) == 0:
                n = None
            elif int(d.eng_start.value) == 1 and n is None:
                n = 0
            elif n is not None:
                n += 1
                if int(d.eng_done.value) == 1:
                    self.cycles = n
                    n = None

    def inject(self, flt):
        self.dut.flt.value = pack_flt(flt)

    async def ctrl(self, **kw):
        await self.chain.write_ctrl([self.w.ctrl(**kw)])

    async def status(self):
        return (await self.chain.read_status([True]))[0]

    async def ready(self, step=8, timeout=200000):
        await self.chain.wait_ready([True], step=step, timeout=timeout)

    async def run(self, alg=0, chk=3, sof=0, resume=0, bg_sel=0, bg_col=0, bg_row=0, en=1):
        """START the algorithm, wait for READY, return MB_STATUS."""
        kw = dict(en=en, start=1, resume=resume, sof=sof, chk=chk, alg=alg, bg_sel=bg_sel,
                  bg_col=bg_col, bg_row=bg_row)
        cover_run({"alg": alg, "chk": chk, "bg_sel": bg_sel, "bg_col": bg_col, "bg_row": bg_row,
                   "sof": sof, "resume": resume})
        self.cycles = None
        await self.ctrl(**kw)
        await self.ready()
        return await self.status()

    async def f_write(self, a, d):
        dut = self.dut
        dut.f_ce1.value = 1
        dut.f_a1.value = a
        dut.f_d1.value = d
        dut.f_we1.value = 0xF
        await RisingEdge(dut.clk)
        await Timer(1, "ns")
        dut.f_ce1.value = 0
        dut.f_we1.value = 0

    async def f_read(self, a):
        dut = self.dut
        dut.f_ce1.value = 1
        dut.f_a1.value = a
        dut.f_we1.value = 0
        await RisingEdge(dut.clk)
        await Timer(1, "ns")
        dut.f_ce1.value = 0
        return int(dut.f_q1.value)

    async def f_read2(self, a):
        dut = self.dut
        dut.f_ce2.value = 1
        dut.f_a2.value = a
        await RisingEdge(dut.clk)
        await Timer(1, "ns")
        dut.f_ce2.value = 0
        await FallingEdge(dut.clk)
        await Timer(1, "ns")
        return int(dut.f_q2.value)

    async def clear(self):
        """Fault-free zero fill; returns the python mirror of the zeroed SRAM."""
        self.inject({})
        await self.run(alg=2, chk=0)
        return Ref()

    async def dump(self):
        return [await self.f_read(a) for a in range(DEPTH)]


async def setup(dut):
    h = Host(dut)
    await h.start()
    return h


def same(st, exp, what=""):
    assert st == exp, f"{what}\n got {st}\n exp {exp}"


def pos_kind(a):
    return "first" if a == 0 else "last" if a == DEPTH - 1 else "middle"


def bit_kind(b):
    return "lsb" if b == 0 else "msb" if b == WIDTH - 1 else "middle"


@block_test
async def test_wir_and_bypass(dut):
    """The WIR captures {READY, 0, 1}; every WIR code selects a register of
    exactly its documented width (codes without a register are the 1-bit
    bypass, which captures 0 and delays WSI by one TCK); INFO gives
    {INST_ID, AW, WIDTH}."""
    h = await setup(dut)
    c = h.chain
    assert await c.set_wir([M.WS_BYPASS]) == [0b001]
    exp_w = {M.MB_CTRL: h.w.ctrl_w if IS_ROM else M.CTRL_W,
             M.MB_STATUS: M.RSTAT_FIXED + 32 if IS_ROM else M.STAT_FIXED + AW + WIDTH,
             M.MB_INFO: M.INFO_W}
    if IS_ROM:
        exp_w[M.MB_EXP] = 32
    for code in range(8):
        cover_wir(code)
        await c.set_wir([code])
        n = exp_w.get(code, 1)
        pat = random.getrandbits(2 * n) | 1 << (2 * n - 1)
        await h.wsp.shift_ir(M.I_MBIST_WDR)
        out = await h.wsp.shift_dr(pat, 2 * n, update=False)
        assert (out >> n) == pat & ((1 << n) - 1), \
            f"WIR {code}: second half 0x{out >> n:x} is not the first half of 0x{pat:x}, width != {n}"
        if code == M.MB_INFO:
            assert out & ((1 << n) - 1) == h.w.info()
            cover_event("info")
        if code not in exp_w:
            assert out & 1 == 0
            cover_event("bypass_delay")
    await c.set_wir([M.WS_BYPASS])
    await h.wsp.shift_ir(M.I_MBIST_WDR)
    for _ in range(4):
        v = random.getrandbits(12)
        out = await h.wsp.shift_dr(v, 12)
        assert out == (v << 1) & 0xFFF, f"bypass: 0x{out:x} for 0x{v:x}"
    await c.set_wir([M.MB_INFO])
    assert (await c.wdr([0]))[0] == h.w.info()
    assert h.w.info() == WIDTH | AW << 8 | INST_ID << 12


@block_test
async def test_reset_and_ctrl(dut):
    """MB_CTRL resets to 0 and MB_STATUS to 0x10 (CLK_READY); an update
    loads MB_CTRL on the falling WRCK edge only (a scan without update
    leaves it); START is not stored; WRSTN clears the WIR and MB_CTRL."""
    only_sram()
    h = await setup(dut)
    c = h.chain
    assert (await c.access_reg(M.MB_CTRL, [0]))[0] == 0
    assert (await c.access_reg(M.MB_STATUS, [0]))[0] == 0x10
    assert int(dut.mbist_mode.value) == 0
    for _ in range(8):
        v = random.getrandbits(13) & ~(1 << 0) & ~(1 << 1)
        await h.ctrl(en=0, resume=(v >> 2) & 1, sof=(v >> 3) & 1, chk=(v >> 4) & 3, alg=(v >> 6) & 3,
                     bg_sel=(v >> 8) & 7, bg_col=(v >> 11) & 1, bg_row=(v >> 12) & 1)
        assert (await c.access_reg(M.MB_CTRL, [v]))[0] == v
        assert (await c.access_reg(M.MB_CTRL, [v]))[0] == v
    await c.set_wir([M.MB_CTRL])
    await c.wdr([0x1FFC])
    assert (await c.wdr([0x1FFC]))[0] == 0x1FFC
    await h.wsp.shift_ir(M.I_MBIST_WDR)
    await h.wsp.shift_dr(0, 13, update=False)
    assert (await c.wdr([0x1FFC]))[0] == 0x1FFC
    cover_event("shift_without_update")
    await h.wsp.reset()
    h.chain.wir = [M.WS_BYPASS]
    await h.wsp.shift_ir(M.I_MBIST_WDR)
    assert (await h.wsp.shift_dr(0b101, 3)) == 0b010
    assert (await c.access_reg(M.MB_CTRL, [0]))[0] == 0
    cover_event("update_only_on_falling")


@block_test
async def test_march_fault_free(dut):
    """Every algorithm with every compare-port setting on a fault-free
    SRAM: DONE and not FAIL, ELEM counts the elements, ADDR is the last
    address, and DONE comes after the cycle count of the TRM table
    (15N + 7 ... 3N + 2, counted from the edge after the start pulse to the edge that enters DONE;
    the ROM formula (1 + UD) N + 2 counts the start edge as well)."""
    only_sram()
    h = await setup(dut)
    for alg in range(4):
        for chk in range(4):
            st = await h.run(alg=alg, chk=chk)
            same(st, expect_done([], alg, 0), f"alg {alg} chk {chk}")
            assert h.cycles - 1 == expect_cycles(alg, chk), \
                f"alg {alg} chk {chk}: {h.cycles - 1} cycles, expected {expect_cycles(alg, chk)}"
    n = DEPTH
    assert expect_cycles(0, 1) == 15 * n + 7 and expect_cycles(0, 3) == 20 * n + 7
    assert expect_cycles(1, 1) == 35 * n + 7 and expect_cycles(1, 2) == 48 * n + 7
    assert expect_cycles(2, 3) == n + 2 and expect_cycles(3, 1) == 2 * n + 2
    assert expect_cycles(3, 3) == 3 * n + 2
    cover_event("cycle_count")


@block_test
async def test_faults_detected(dut):
    """Stuck-at, transition, coupling (idempotent, inversion) and address
    alias faults are found by March C- and March SS, with and without SOF:
    FAIL is set, and the failing op, address and data bits (the first
    failure with SOF, the OR over all failures without) equal the March
    reference model."""
    only_sram()
    h = await setup(dut)
    lo, hi, mid = 0, DEPTH - 1, DEPTH // 2 + 1
    b_lo, b_hi, b_mid = 0, WIDTH - 1, WIDTH // 2
    cases = [
        ("sa0", stuck(mid, b_mid, 0), mid, b_mid),
        ("sa1", stuck(mid, b_mid, 1), mid, b_mid),
        ("sa0", stuck(hi, b_hi, 0), hi, b_hi),
        ("sa1", stuck(lo, b_lo, 1), lo, b_lo),
        ("tf_rise", transition(3, b_mid, 0), 3, b_mid),
        ("tf_fall", transition(hi - 1, b_hi, 1), hi - 1, b_hi),
        ("cf_idempotent", coupling(2, b_lo, 9, b_mid, 0, 0, 0), 9, b_mid),
        ("cf_idempotent", coupling(9, b_hi, 2, b_lo, 1, 0, 1), 2, b_lo),
        ("cf_inversion", coupling(4, b_mid, 7, b_mid, 0, 1), 7, b_mid),
        ("cf_inversion", coupling(hi, b_lo, lo, b_hi, 1, 1), lo, b_hi),
        ("addr_alias", alias(5, 11), 5, b_lo),
        ("sa1", {**stuck(3, b_lo + 1, 1), **transition(8, b_hi, 0), **coupling(12, 0, 1, b_mid, 0, 1)},
         3, b_lo + 1),
    ]
    for kind, flt, a, b in cases:
        for alg in (0, 1):
            for sof in (0, 1):
                ref = await h.clear()
                h.inject(flt)
                ref.f = flt
                events = ref.march(alg)
                assert events, f"{kind}: the reference does not detect it"
                st = await h.run(alg=alg, sof=sof)
                if sof:
                    same(st, expect_halt(events[0]), f"{kind} {flt} alg {alg} SOF")
                    cover_event("sof_halt")
                else:
                    same(st, expect_done(events, alg, 0), f"{kind} {flt} alg {alg}")
                    assert st.fail == 1
                cover_fault((kind, alg, pos_kind(a), bit_kind(b), sof))
    h.inject({})
    same(await h.run(alg=0), expect_done([], 0, 0), "restart after the faults are gone")
    cover_event("restart_clears")


@block_test
async def test_first_failure_hand_check(dut):
    """Failures at known positions, derived from the TRM rather than from
    the reference: SA1 at (a, b) is first seen by the r0 of March C-
    element 1, op 0; SA0 first by the r1 of element 2, op 0."""
    only_sram()
    h = await setup(dut)
    a, b = 6, WIDTH - 2
    h.inject(stuck(a, b, 1))
    st = await h.run(alg=0, sof=1)
    assert (st.halted, st.fail, st.elem, st.op, st.addr, st.fail_bits) == (1, 1, 1, 0, a, 1 << b)
    await h.clear()
    h.inject(stuck(a, b, 0))
    st = await h.run(alg=0, sof=1)
    assert (st.halted, st.elem, st.op, st.addr, st.fail_bits) == (1, 2, 0, a, 1 << b)
    await h.clear()
    h.inject(stuck(a, b, 1))
    st = await h.run(alg=3, sof=1)
    assert (st.halted, st.elem, st.op, st.addr, st.fail_bits) == (1, 0, 0, a, 1 << b)
    st = await h.run(alg=3, sof=1, resume=1)
    assert (st.done, st.fail, st.elem, st.addr, st.fail_bits) == (1, 1, 1, DEPTH - 1, 1 << b)


@block_test
async def test_chk_ports(dut):
    """CHK selects the read ports that are compared: a fault on port 1
    only is seen with CHK = 1 or 3, port 2 only with 2 or 3, and with
    CHK = 0 nothing is compared."""
    only_sram()
    h = await setup(dut)
    for port, name in ((1, "port1_only"), (2, "port2_only"), (3, "both")):
        flt = stuck(4, WIDTH // 2, 1, port)
        for chk in range(4):
            h.inject(flt)
            ref = Ref(flt).march(0, chk=chk)
            seen = bool(chk & port)
            assert bool(ref) == seen
            st = await h.run(alg=0, chk=chk)
            same(st, expect_done(ref, 0, 0), f"port mask {port} chk {chk}")
            assert st.fail == int(seen)
            if chk == 0:
                cover_event("chk_none")
        cover_port(name)


@block_test
async def test_sof_resume(dut):
    """With SOF the engine halts at each failing compare (HALTED, READY,
    counters on the failing op, FAIL_BITS of that failure); START with
    RESUME continues after the failing op and FAIL stays; START without
    RESUME starts over and clears the result; clearing SOF reports the OR."""
    only_sram()
    h = await setup(dut)
    flt = stuck(3, 1, 1)
    flt.update({"tf_en": 1, "tf_dir": 0, "tf_addr": 8, "tf_bit": WIDTH - 1})
    h.inject(flt)
    events = Ref(flt).march(0)
    assert len(events) >= 3
    st = await h.run(alg=0, sof=1)
    same(st, expect_halt(events[0]), "first halt")
    assert (await h.chain.poll())[0] == 0b101
    for k, e in enumerate(events[1:], 1):
        st = await h.run(alg=0, sof=1, resume=1)
        if k == len(events) - 1 or True:
            same(st, expect_halt(e), f"halt {k}")
        cover_event("resume_continue")
    st = await h.run(alg=0, sof=1, resume=1)
    same(st, expect_done(events, 0, 1), "after the last resume")
    st = await h.run(alg=0, sof=1)
    same(st, expect_halt(events[0]), "START without RESUME starts over")
    cover_event("restart_clears")
    st = await h.run(alg=0, sof=0)
    same(st, expect_done(events, 0, 0), "OR of the failing bits")
    st = await h.run(alg=0, sof=0, resume=1)
    same(st, expect_done(events, 0, 0), "RESUME from DONE starts over")
    cover_event("restart_after_done")


@block_test
async def test_backgrounds(dut):
    """ALG = 2 writes the background BGV ^ column ^ row stripes (BGSEL,
    BGCOL, BGROW); the functional port reads it back after EN = 0; ALG = 3
    with the same background passes, with another background it fails
    where the data differ; with SOF and RESUME it reads the SRAM out."""
    only_sram()
    h = await setup(dut)
    combos = [(k, 0, 0) for k in range(8)] + [(0, 1, 0), (0, 0, 1), (0, 1, 1), (3, 1, 1), (1, 1, 0)]
    for bg_sel, bg_col, bg_row in combos:
        st = await h.run(alg=2, bg_sel=bg_sel, bg_col=bg_col, bg_row=bg_row)
        same(st, expect_done([], 2, 0))
        await h.ctrl(en=0)
        await ClockCycles(dut.clk, 4)
        content = await h.dump()
        for a in range(DEPTH):
            bgv, inv = background(a, bg_sel, bg_col, bg_row)
            assert content[a] == bgv ^ inv, f"bg {bg_sel}/{bg_col}/{bg_row}: [{a}] = 0x{content[a]:x}"
        cover_event("bg_readback")
        st = await h.run(alg=3, bg_sel=bg_sel, bg_col=bg_col, bg_row=bg_row)
        same(st, expect_done([], 3, 0), "same background reads clean")
    st = await h.run(alg=2, bg_sel=2, bg_col=0, bg_row=1)
    other = (1, 1, 0)
    ref = Ref()
    ref.mem = [sum(((background(a, 2, 0, 1)[0] ^ background(a, 2, 0, 1)[1]) >> i & 1) << i
                   for i in range(WIDTH)) for a in range(DEPTH)]
    events = ref.march(3, bg_sel=other[0], bg_col=other[1], bg_row=other[2])
    st = await h.run(alg=3, bg_sel=other[0], bg_col=other[1], bg_row=other[2])
    same(st, expect_done(events, 3, 0), "another background fails where the data differ")
    assert st.fail == 1
    seen = {}
    st = await h.run(alg=3, sof=1, bg_sel=other[0], bg_col=other[1], bg_row=other[2])
    while st.halted:
        seen[st.addr] = st.fail_bits
        st = await h.run(alg=3, sof=1, resume=1, bg_sel=other[0], bg_col=other[1], bg_row=other[2])
    assert seen == {e[2]: e[3] for e in events}
    for a, bits in seen.items():
        bgv, inv = other and background(a, *other)
        assert ref.mem[a] == (bgv ^ inv) ^ bits
    cover_event("readout_resume")


@block_test
async def test_en_start_control(dut):
    """EN = 0 stops a run (IDLE: not BUSY, not DONE); START with EN = 0 is
    discarded and not left pending; START in the scan that sets EN starts;
    a START while running does not restart; BUSY is captured in MB_CTRL
    (and the WIR READY is 0 while START is pending or the run busy)."""
    only_sram()
    h = await setup(dut)
    await h.ctrl(en=0, start=1)
    await h.wsp.idle(10)
    await ClockCycles(dut.clk, 10)
    same(await h.status(), expect_idle(), "START with EN = 0")
    assert (await h.chain.poll())[0] == 0b001
    cover_event("start_en0_discarded")
    assert int(dut.mbist_mode.value) == 0

    await h.ctrl(en=1, start=1, alg=1)
    cover_event("start_with_en")
    keep = h.w.ctrl(en=1, alg=1)
    assert (await h.chain.access_reg(M.MB_CTRL, [keep]))[0] & 0b10, "BUSY not captured in MB_CTRL"
    cover_event("busy_capture")
    assert (await h.chain.poll())[0] == 0b001
    await ClockCycles(dut.clk, 100)
    st = await h.status()
    assert st.busy == 1 and st.done == 0
    await h.ctrl(en=1, start=1, alg=1)
    cover_event("start_while_busy")
    await h.ready()
    cover_event("ready_poll")
    st = await h.status()
    same(st, expect_done([], 1, 0))
    assert (await h.chain.access_reg(M.MB_CTRL, [keep]))[0] & 0b10 == 0
    assert h.cycles - 1 == expect_cycles(1, 3), f"START while busy changed the run: {h.cycles}"

    await h.ctrl(en=1, start=1, alg=0)
    await ClockCycles(dut.clk, 60)
    await h.ctrl(en=0, alg=0)
    await ClockCycles(dut.clk, 20)
    st = await h.status()
    assert (st.busy, st.done, st.halted) == (0, 0, 0), st
    assert int(dut.mbist_mode.value) == 0
    cover_event("en_clear_aborts")
    st = await h.run(alg=0)
    same(st, expect_done([], 0, 0), "run after an abort")


@block_test
async def test_mbist_mode_handover(dut):
    """mbist_mode follows EN two clocks after the update. In functional
    mode both ports reach the SRAM; with EN = 1 the functional inputs are
    ignored (a functional write does not change the SRAM, which keeps the
    background written by ALG = 2) and port 1 shows the engine's last
    access."""
    only_sram()
    h = await setup(dut)
    pre = [random.getrandbits(WIDTH) for _ in range(DEPTH)]
    for a, d in enumerate(pre):
        await h.f_write(a, d)
    assert await h.dump() == pre
    for a in (0, 5, DEPTH - 1):
        assert await h.f_read2(a) == pre[a]
    cover_event("func_port2")
    await h.ctrl(en=1)
    await ClockCycles(dut.clk, 3)
    assert int(dut.mbist_mode.value) == 1
    cover_event("mode_handover")
    for a in range(DEPTH):
        await h.f_write(a, 0xFFFF_FFFF & WMASK)
    st = await h.status()
    same(st, expect_idle(), "EN = 1 alone starts nothing")
    await h.ctrl(en=0)
    await ClockCycles(dut.clk, 3)
    assert int(dut.mbist_mode.value) == 0
    assert await h.dump() == pre, "functional writes reached the SRAM in MBIST mode"
    cover_event("func_blocked")
    st = await h.run(alg=2, bg_sel=0)
    for a in range(DEPTH):
        await h.f_write(a, WMASK)
    st = await h.run(alg=3)
    same(st, expect_done([], 3, 0), "SRAM kept the background while EN = 1")
    await h.ctrl(en=0)
    await ClockCycles(dut.clk, 3)
    assert await h.dump() == [0] * DEPTH


@block_test
async def test_reset_mid_run(dut):
    """WRSTN in the middle of a run stops it and clears MB_CTRL, so MBIST
    mode ends and MB_STATUS is idle apart from the result counters."""
    only_sram()
    h = await setup(dut)
    await h.ctrl(en=1, start=1, alg=1)
    await ClockCycles(dut.clk, 80)
    assert int(dut.mbist_mode.value) == 1
    await h.wsp.reset()
    h.chain.wir = [M.WS_BYPASS]
    await ClockCycles(dut.clk, 4)
    assert int(dut.mbist_mode.value) == 0
    st = await h.status()
    assert (st.busy, st.done, st.halted, st.fail) == (0, 0, 0, 0), st
    assert (await h.chain.access_reg(M.MB_CTRL, [0]))[0] == 0
    st = await h.run(alg=0)
    same(st, expect_done([], 0, 0), "run after a reset")
    cover_event("reset_mid_run")


def rom_kind(lo, hi, ud):
    if lo == 0 and hi == DEPTH - 1:
        return "full_two_pass" if ud else "up_only"
    if lo == hi:
        return "first_word" if lo == 0 else "last_word" if lo == DEPTH - 1 else "single_word"
    return "partial_two_pass" if ud else "up_only"


def rom_cycles(lo, hi, ud):
    return (1 + ud) * (hi - lo + 1) + 2


async def rom_run(h, lo=0, hi=None, ud=1):
    hi = DEPTH - 1 if hi is None else hi
    h.cycles = None
    st = await M.RomHost(h.chain, 0).run(lo, hi, ud)
    await ClockCycles(h.dut.clk, 2)
    assert h.cycles == rom_cycles(lo, hi, ud), f"{lo}..{hi} ud {ud}: {h.cycles} cycles"
    cover_rom_run(rom_kind(lo, hi, ud))
    return st


@block_test
async def test_rom_reset_and_exp(dut):
    """After reset MB_CTRL = {HI = last, LO = 0, UD = 1, EN = 0} (0x01FF_C004 for the 2048-word
    ROM), MB_STATUS has SIG = 0xFFFF_FFFF and no flags, MB_EXP is the constant EXP_SIG
    (the signature of the full test of the image) and bits shifted into it are ignored."""
    only_rom()
    h = await setup(dut)
    c = h.chain
    exp = h.w.signature()
    ctrl = (await c.access_reg(M.MB_CTRL, [0]))[0]
    assert ctrl == h.w.ctrl(en=0, start=0, ud=1, lo=0, hi=DEPTH - 1)
    if DEPTH == 2048:
        assert ctrl == 0x01FF_C004
    st = h.w.status((await c.access_reg(M.MB_STATUS, [0]))[0])
    assert (st.done, st.busy, st.fail, st.sig) == (0, 0, 0, ALL_ONES)
    assert (await c.access_reg(M.MB_EXP, [0]))[0] == exp
    for v in (0, ALL_ONES, 0x1234_5678):
        assert (await c.access_reg(M.MB_EXP, [v]))[0] == exp
    cover_event("rom_exp_const")
    assert int(dut.mbist_mode.value) == 0
    assert (await c.poll())[0] == 0b001


@block_test
async def test_rom_signature(dut):
    """The full two-pass read (LO = 0, HI = last, UD = 1) ends with DONE, not FAIL and
    SIG = EXP_SIG, after (1 + UD) x N + 2 cycles; a second START re-seeds the MISR and
    gives the same signature; START loads the seed (BUSY with the partial value in between)."""
    only_rom()
    h = await setup(dut)
    exp = h.w.signature()
    st = await rom_run(h)
    assert (st.done, st.busy, st.fail, st.sig) == (1, 0, 0, exp), st
    assert (await h.chain.poll())[0] == 0b101
    cover_event("rom_full")
    st = await rom_run(h)
    assert (st.done, st.fail, st.sig) == (1, 0, exp)
    cover_event("restart_after_done")
    assert (await h.chain.access_reg(M.MB_EXP, [0]))[0] == st.sig
    await h.ctrl(en=1, start=1, ud=1)
    await ClockCycles(dut.clk, 3)
    st = await h.status()
    assert st.done == 0 and st.busy == 1
    await h.ready(step=4)


@block_test
async def test_rom_ranges(dut):
    """LO, HI and UD select the range: the signature equals the host's MISR over the
    same addresses (up only, or up and down with the turn word read twice); only the
    full test can match EXP_SIG, so FAIL is set for every other range."""
    only_rom()
    h = await setup(dut)
    n = DEPTH
    cases = [(0, n - 1, 0), (1, n - 2, 1), (3, 9, 1), (3, 9, 0), (0, 0, 0), (0, 0, 1),
             (n - 1, n - 1, 0), (n - 1, n - 1, 1), (n // 2, n // 2 + 1, 1), (2, 5, 1),
             (n // 3, n // 3, 1)]
    for lo, hi, ud in cases:
        st = await rom_run(h, lo, hi, ud)
        assert st.done == 1 and st.busy == 0
        assert st.sig == h.w.signature(lo, hi, ud), f"{lo}..{hi} ud {ud}: SIG 0x{st.sig:x}"
        assert st.fail == 1, f"{lo}..{hi} ud {ud} cannot have the full signature"
        if (lo, hi, ud) in ((3, 9, 1), (0, 0, 0)):
            cover_event("rom_partial" if hi > lo else "rom_single_word")
        if ud == 0 and hi > lo:
            cover_event("rom_up_only")
    st = await rom_run(h)
    assert st.fail == 0 and st.sig == h.w.signature()


@block_test
async def test_rom_fault_and_locate(dut):
    """A corrupted ROM word changes SIG and sets FAIL; the signature equals the host's
    for the corrupted image; the single-word reads and the binary search of the TRM
    (Diagnosis) find the word and its failing bits."""
    only_rom()
    h = await setup(dut)
    host = M.RomHost(h.chain, 0)
    for addr, xor in [(DEPTH // 3, 0x01), (DEPTH - 1, 0x80), (0, 0x41 & WMASK)]:
        flt = 1 | addr << 1 | xor << 12
        dut.flt.value = flt
        bad = list(h.w.image)
        bad[addr] ^= xor
        st = await rom_run(h)
        assert st.done == 1 and st.fail == 1
        assert st.sig == h.w.signature(image=bad)
        assert st.sig != h.w.signature()
        cover_event("rom_fail")
        if addr == DEPTH // 3:
            found = await host.locate()
            assert found == [(addr, xor)], found
            cover_event("rom_locate")
        assert await host.read_word(addr) == bad[addr]
        assert await host.read_word((addr + 1) % DEPTH) == h.w.image[(addr + 1) % DEPTH]
    dut.flt.value = 0
    st = await rom_run(h)
    assert st.fail == 0 and st.sig == h.w.signature()


@block_test
async def test_rom_en_and_abort(dut):
    """START with EN = 0 is discarded; a START while running does not restart; clearing EN
    in the middle of a run stops it (not BUSY, not DONE, SIG a partial value); a new run
    after the abort is complete; WRSTN in the middle of a run restores MB_CTRL."""
    only_rom()
    h = await setup(dut)
    exp = h.w.signature()
    await h.ctrl(en=0, start=1)
    await h.wsp.idle(10)
    await ClockCycles(dut.clk, 10)
    st = await h.status()
    assert (st.done, st.busy, st.sig) == (0, 0, ALL_ONES)
    cover_event("start_en0_discarded")

    await h.ctrl(en=1, start=1, ud=1)
    cover_event("start_with_en")
    await ClockCycles(dut.clk, 30)
    await h.ctrl(en=1, start=1, ud=1)
    cover_event("start_while_busy")
    await h.ready(step=4)
    st = await h.status()
    assert (st.done, st.fail, st.sig) == (1, 0, exp)
    assert h.cycles == rom_cycles(0, DEPTH - 1, 1)

    await h.ctrl(en=1, start=1, ud=1)
    await ClockCycles(dut.clk, 40)
    await h.ctrl(en=0, ud=1)
    await ClockCycles(dut.clk, 10)
    st = await h.status()
    assert (st.done, st.busy) == (0, 0)
    assert st.sig not in (exp, ALL_ONES), f"SIG 0x{st.sig:x} after an abort"
    assert (await h.chain.poll())[0] == 0b001
    cover_event("rom_abort")
    cover_event("en_clear_aborts")
    st = await rom_run(h)
    assert (st.done, st.fail, st.sig) == (1, 0, exp)

    await h.ctrl(en=1, start=1, ud=1, lo=2, hi=DEPTH - 3)
    await ClockCycles(dut.clk, 30)
    assert int(dut.mbist_mode.value) == 1
    await h.wsp.reset()
    h.chain.wir = [M.WS_BYPASS]
    await ClockCycles(dut.clk, 4)
    assert int(dut.mbist_mode.value) == 0
    assert (await h.chain.access_reg(M.MB_CTRL, [0]))[0] == h.w.ctrl(en=0, start=0)
    st = await h.status()
    assert (st.done, st.busy) == (0, 0)
    cover_event("rom_reset")
    cover_event("reset_mid_run")


@block_test
async def test_rom_mode_handover(dut):
    """The functional port reads the ROM (one word per rising edge, q holds); mbist_mode
    follows EN; in MBIST mode functional reads are ignored (q is not changed by them) and
    a run leaves q on its last read; the functional port works again with EN = 0."""
    only_rom()
    h = await setup(dut)
    img = h.w.image
    for a in (0, 3, DEPTH - 1, DEPTH // 2):
        assert await h.f_read(a) == img[a]
    cover_event("rom_func_read")
    await h.ctrl(en=1)
    await ClockCycles(dut.clk, 3)
    assert int(dut.mbist_mode.value) == 1
    cover_event("mode_handover")
    keep = int(dut.f_q1.value)
    assert await h.f_read(7) == keep, "functional read reached the ROM in MBIST mode"
    cover_event("func_blocked")
    await h.ctrl(en=0)
    await ClockCycles(dut.clk, 3)
    assert int(dut.mbist_mode.value) == 0
    assert await h.f_read(7) == img[7]
    st = await rom_run(h, 4, 6, 0)
    assert st.done == 1
    await h.ctrl(en=1)
    await ClockCycles(dut.clk, 3)
    assert int(dut.f_q1.value) == img[6]
    await h.ctrl(en=0)
    await ClockCycles(dut.clk, 3)
    assert await h.f_read(DEPTH - 2) == img[DEPTH - 2]
