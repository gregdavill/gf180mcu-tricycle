# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import importlib
import os
import random
import sys
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cocotb_coverage.coverage import CoverCross, CoverPoint

from env import block_test

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
jtag = importlib.import_module("jtag")
Jtag, IR_DMI, IR_DTMCS, IR_IDCODE = jtag.Jtag, jtag.IR_DMI, jtag.IR_DTMCS, jtag.IR_IDCODE

VARIANT = os.environ.get("BLOCK_VARIANT", "chip")
IDCODE = int(os.environ.get("IDCODE", "268439553"))
IDLE = int(os.environ.get("IDLE", "2"))
IR_BYPASS, IR_WIR, IR_WDR, IR_CLK = 0x1F, 0x08, 0x09, 0x0A
TCK_NS = 100
CLK_NS = 20
STATES = ["TLR", "RTI", "SEL_DR", "CAP_DR", "SH_DR", "EX1_DR", "PA_DR", "EX2_DR", "UP_DR",
          "SEL_IR", "CAP_IR", "SH_IR", "EX1_IR", "PA_IR", "EX2_IR", "UP_IR"]


@CoverPoint("dtm.func.tap_state", xf=lambda s: STATES[s], bins=STATES)
def cover_state(s):
    pass


def ir_kind(ir):
    return {IR_IDCODE: "idcode", IR_BYPASS: "bypass", IR_DTMCS: "dtmcs", IR_DMI: "dmi",
            IR_WIR: "mbist_wir", IR_WDR: "mbist_wdr", IR_CLK: "mbist_clk"}.get(ir, "unused")


@CoverPoint("dtm.func.ir", xf=ir_kind,
            bins=["idcode", "bypass", "dtmcs", "dmi", "mbist_wir", "mbist_wdr", "mbist_clk",
                  "unused"])
def cover_ir(ir):
    pass


@CoverPoint("dtm.func.dmi_op", xf=lambda op, st: ["nop", "read", "write", "reserved"][op],
            bins=["nop", "read", "write", "reserved"])
@CoverPoint("dtm.func.dmi_status", xf=lambda op, st: "busy" if st == 3 else "ok",
            bins=["ok", "busy"])
@CoverCross("dtm.func.dmi_op_x_status", items=["dtm.func.dmi_op", "dtm.func.dmi_status"])
def cover_dmi(op, status):
    pass


EVENTS = ["sticky_set", "sticky_stays", "dropped_busy", "dropped_sticky", "dmireset",
          "dmihardreset", "dtmcs_write_ignored", "back_to_back", "pause_dr", "pause_ir",
          "tlr_from_shift", "trst_mid_scan", "tck_sel_set", "tck_sel_tlr", "long_idcode"]


@CoverPoint("dtm.func.event", bins=EVENTS)
def cover_event(e):
    pass


def iv(sig):
    v = sig.value
    return int(v) if v.is_resolvable else 0


class DmStub:
    """The debug module's side of the DMI toggle handshake on the core
    clock: req_tgl through two flops; after latency clocks the request is
    carried out on a register dict and ack_tgl is set to req_tgl. Checks
    that req_addr/req_data/req_op do not change while a request is
    pending."""

    def __init__(self, dut, latency=3):
        self.dut = dut
        self.latency = latency
        self.regs = {}
        self.log = []
        self.toggles = 0
        self.errors = []
        dut.ack_tgl.value = 0
        dut.rsp_data.value = 0
        self.ack = 0
        cocotb.start_soon(self._run())
        cocotb.start_soon(self._count())

    def value(self, addr):
        return self.regs.get(addr, 0xA500_0000 | addr * 0x0101)

    async def _count(self):
        while True:
            await self.dut.req_tgl.value_change
            self.toggles += 1

    async def _run(self):
        d = self.dut
        s1 = s2 = 0
        while True:
            await RisingEdge(d.clk)
            s2, s1 = s1, iv(d.req_tgl)
            if s2 == self.ack:
                continue
            req = (iv(d.req_addr), iv(d.req_data), iv(d.req_op))
            for _ in range(self.latency):
                await RisingEdge(d.clk)
                now = (iv(d.req_addr), iv(d.req_data), iv(d.req_op))
                if now != req:
                    self.errors.append(f"request changed while pending: {req} -> {now}")
            addr, data, op = req
            self.log.append(req)
            if op == 2:
                self.regs[addr] = data
            d.rsp_data.value = self.value(addr) if op == 1 else 0
            self.ack ^= 1
            d.ack_tgl.value = self.ack
            s1 = s2 = self.ack


def set_bit(dut, name, value):
    getattr(dut, name).value = value


def get_bit(dut, name):
    return getattr(dut, name).value


async def watch_states(dut):
    while True:
        await FallingEdge(dut.tck)
        cover_state(iv(dut.u_tap.st))


async def start(dut, latency=3):
    cocotb.start_soon(Clock(dut.clk, CLK_NS, unit="ns").start())
    dut.tck.value = 0
    dut.tms.value = 1
    dut.tdi.value = 0
    dut.wso.value = 0
    dut.trst_n.value = 0
    dut.por_n.value = 0
    dm = DmStub(dut, latency)
    await Timer(200, "ns")
    dut.trst_n.value = 1
    dut.por_n.value = 1
    jt = Jtag(dut, dut, "tck", "tms", "tdi", "tdo", set_bit, get_bit, period_ns=TCK_NS)
    await Timer(1, "ns")
    dm.toggles = 0
    await jt.start()
    cocotb.start_soon(watch_states(dut))
    await jt.reset()
    return jt, dm


async def select_ir(jt, ir):
    cap = await jt.shift_ir(ir)
    assert cap == 0b00001, f"IR capture {cap:#07b}"
    assert iv(jt.dut.ir) == ir
    cover_ir(ir)


async def dmi_scan(jt, addr, data, op, idle=0):
    r = await jt.shift_dr((addr << 34) | ((data & 0xFFFF_FFFF) << 2) | op, 41)
    await jt.idle(idle)
    status = r & 3
    cover_dmi(op, status)
    return r >> 34, (r >> 2) & 0xFFFF_FFFF, status


async def dtmcs(jt, write=0):
    await select_ir(jt, IR_DTMCS)
    return await jt.shift_dr(write, 32)


def dtmcs_value(dmistat=0):
    return 1 | 7 << 4 | dmistat << 10 | IDLE << 12


@block_test
async def test_idcode(dut):
    """After TAP reset IR = IDCODE (0x01) and a DR scan returns the IDCODE
    parameter; in a longer scan TDI follows the 32 bits. Five TMS = 1 from
    Shift-DR reach Test-Logic-Reset, which selects IDCODE again."""
    jt, dm = await start(dut)
    assert iv(dut.ir) == IR_IDCODE
    cover_ir(IR_IDCODE)
    assert await jt.shift_dr(0, 32) == IDCODE, "IDCODE"
    pat = random.getrandbits(32)
    got = await jt.shift_dr(pat, 64)
    assert got & 0xFFFF_FFFF == IDCODE and got >> 32 == pat, f"{got:#018x}"
    cover_event("long_idcode")
    await select_ir(jt, IR_BYPASS)
    await jt.clock(1)
    await jt.clock(0)
    await jt.clock(0)
    for _ in range(5):
        await jt.clock(1)
    await Timer(1, "ns")
    assert iv(dut.u_tap.st) == 0 and iv(dut.ir) == IR_IDCODE
    cover_event("tlr_from_shift")
    await jt.clock(0)
    assert await jt.shift_dr(0, 32) == IDCODE
    assert dm.toggles == 0


@block_test
async def test_ir_capture(dut):
    """Every IR scan captures 0b00001; the new instruction takes effect at
    Update-IR only (not while shifting or in Pause-IR)."""
    jt, _ = await start(dut)
    for ir in [IR_DTMCS, IR_DMI, IR_BYPASS, 0x00, 0x15, IR_IDCODE, IR_WIR]:
        assert await jt.shift_ir(ir) == 0b00001
        assert iv(dut.ir) == ir
    for b in [1, 1, 0, 0]:
        await jt.clock(b)
    out = 0
    for i in range(3):
        out |= await jt.clock(0, (IR_DMI >> i) & 1) << i
    assert iv(dut.ir) == IR_WIR
    await jt.clock(1, (IR_DMI >> 3) & 1)
    await jt.clock(0)
    await jt.clock(0)
    assert iv(dut.u_tap.st) == 13 and iv(dut.ir) == IR_WIR
    cover_event("pause_ir")
    await jt.clock(1)
    await jt.clock(0)
    out |= await jt.clock(1, (IR_DMI >> 4) & 1) << 4
    assert iv(dut.ir) == IR_WIR
    await jt.clock(1)
    await jt.clock(0)
    assert iv(dut.ir) == IR_DMI and out & 0b111 == 0b001


@block_test
async def test_bypass(dut):
    """BYPASS (0x1F) and every instruction with no register of its own is a
    one-bit register that captures 0: TDO is TDI one TCK later."""
    jt, _ = await start(dut)
    for ir in [IR_BYPASS, 0x00, 0x02, 0x0B, 0x12, 0x1E]:
        await select_ir(jt, ir)
        pat = random.getrandbits(16)
        got = await jt.shift_dr(pat, 17)
        assert got == pat << 1, f"IR {ir:#x}: {got:#x} for {pat:#x}"


@block_test
async def test_tdo_timing(dut):
    """TDO changes only on the falling edge of TCK, and tdo_oe is 1 only
    in Shift-IR and Shift-DR (set and cleared at falling edges)."""
    jt, _ = await start(dut)
    bad = []

    async def watch():
        while True:
            await dut.tdo.value_change
            if iv(dut.tck) != 0:
                bad.append("tdo changed with TCK high")

    async def watch_oe():
        while True:
            await FallingEdge(dut.tck)
            await Timer(1, "ns")
            st = iv(dut.u_tap.st)
            if iv(dut.tdo_oe) != (st in (4, 11)):
                bad.append(f"tdo_oe {iv(dut.tdo_oe)} in state {STATES[st]}")

    w1 = cocotb.start_soon(watch())
    w2 = cocotb.start_soon(watch_oe())
    await jt.shift_dr(0, 32)
    await select_ir(jt, IR_DMI)
    await dmi_scan(jt, 0x11, 0, 1, idle=4)
    await dmi_scan(jt, 0x11, 0, 0, idle=4)
    w1.cancel()
    w2.cancel()
    assert not bad, bad[:5]


@block_test
async def test_dtmcs(dut):
    """DTMCS reads version 1 (0.13/1.0), abits 7, the idle hint (IDLE
    parameter) and dmistat 0; a write without dmireset or dmihardreset
    changes nothing and makes no DMI request."""
    jt, dm = await start(dut)
    v = await dtmcs(jt)
    assert v == dtmcs_value(), f"DTMCS {v:#010x}, expected {dtmcs_value():#010x}"
    assert v & 0xF == 1 and (v >> 4) & 0x3F == 7 and (v >> 12) & 7 == IDLE
    if VARIANT == "chip":
        assert v == 0x0000_2071
    await jt.shift_dr(0xFFFC_FFFF, 32)
    assert await jt.shift_dr(0, 32) == dtmcs_value()
    cover_event("dtmcs_write_ignored")
    assert dm.toggles == 0


@block_test
async def test_dmi_access(dut):
    """DMI scans {address, data, op}: a read or write goes to the debug
    module with the scanned fields; the next scan captures the address of
    that request, the read data and status 0. op 0 (nop) and op 3 make no
    request and capture the same."""
    jt, dm = await start(dut)
    await select_ir(jt, IR_DMI)
    model = {}
    for _ in range(30):
        addr = random.randrange(128)
        op = random.choice([1, 2, 2])
        data = random.getrandbits(32)
        n = len(dm.log)
        await dmi_scan(jt, addr, data, op, idle=2)
        assert len(dm.log) == n + 1 and dm.log[-1] == (addr, data, op), dm.log[-1:]
        if op == 2:
            model[addr] = data
        a, d, st = await dmi_scan(jt, 0, 0, 0, idle=2)
        assert st == 0 and a == addr
        if op == 1:
            assert d == model.get(addr, dm.value(addr)), f"read {addr:#x}: {d:#x}"
    n = len(dm.log)
    last = dm.log[-1]
    a, d, st = await dmi_scan(jt, 0x55, 0x1234, 3, idle=2)
    a2, d2, st2 = await dmi_scan(jt, 0x22, 0, 0, idle=2)
    assert len(dm.log) == n and (a2, st2) == (last[0], 0) and (a, d, st) == (a2, d2, st2)
    assert dm.toggles == len(dm.log) and not dm.errors, dm.errors


@block_test
async def test_dmi_back_to_back(dut):
    """With a fast debug module the response is in the DTM about 2 TCK
    after Update-DR: back-to-back DMI scans with no Run-Test/Idle cycles
    each capture the previous request's result."""
    jt, dm = await start(dut, latency=2)
    await select_ir(jt, IR_DMI)
    prev = None
    for k in range(12):
        addr = random.randrange(128)
        a, d, st = await dmi_scan(jt, addr, 0, 1)
        assert st == 0, f"scan {k}: busy"
        if prev is not None:
            assert a == prev and d == dm.value(prev)
        prev = addr
    cover_event("back_to_back")
    assert not dm.errors, dm.errors


@block_test
async def test_dmi_busy(dut):
    """A DMI scan that starts while a request is still in flight captures
    op 3 and sets the sticky busy status; its own request is dropped. All
    later scans capture 3 and are dropped until DTMCS is written with
    dmireset (or dmihardreset); dmistat shows it. Afterwards the next scan
    captures the result of the request that was in flight."""
    jt, dm = await start(dut, latency=400)
    for clear, op2, op3 in ((1 << 16, 1, 0), (1 << 17, 3, 2)):
        await select_ir(jt, IR_DMI)
        n = len(dm.log)
        await dmi_scan(jt, 0x04, 0x1111, 2)
        _, _, st = await dmi_scan(jt, 0x05, 0x2222, op2)
        assert st == 3
        cover_event("sticky_set")
        cover_event("dropped_busy")
        await Timer(400 * CLK_NS * 2, "ns")
        assert iv(dut.req_tgl) == dm.ack and len(dm.log) == n + 1
        _, _, st = await dmi_scan(jt, 0x06, 0x3333, op3)
        assert st == 3 and len(dm.log) == n + 1
        cover_event("sticky_stays")
        cover_event("dropped_sticky")
        assert (await dtmcs(jt)) == dtmcs_value(3)
        await jt.shift_dr(0x0000_FFFF, 32)
        assert await jt.shift_dr(0, 32) == dtmcs_value(3)
        await jt.shift_dr(clear, 32)
        assert await jt.shift_dr(0, 32) == dtmcs_value(0)
        cover_event("dmireset" if clear == 1 << 16 else "dmihardreset")
        await select_ir(jt, IR_DMI)
        a, _, st = await dmi_scan(jt, 0x07, 0, 1)
        assert st == 0 and a == 0x04
        await Timer(400 * CLK_NS * 2, "ns")
        assert dm.log[n:] == [(0x04, 0x1111, 2), (0x07, 0, 1)], dm.log[n:]
    assert not dm.errors, dm.errors


@block_test
async def test_pause_dr(dut):
    """A DMI scan split by Pause-DR (Exit1, Pause, Exit2, Shift) shifts the
    same 41 bits as one continuous scan."""
    jt, dm = await start(dut)
    await select_ir(jt, IR_DMI)
    val = (0x3C << 34) | (0xDEAD_BEEF << 2) | 2
    for b in [1, 0, 0]:
        await jt.clock(b)
    for i in range(20):
        await jt.clock(1 if i == 19 else 0, (val >> i) & 1)
    for b in [0, 0, 0, 1, 0]:
        await jt.clock(b)
    for i in range(20, 41):
        await jt.clock(1 if i == 40 else 0, (val >> i) & 1)
    await jt.clock(1)
    await jt.clock(0)
    await jt.idle(4)
    assert dm.log[-1] == (0x3C, 0xDEAD_BEEF, 2), dm.log
    cover_event("pause_dr")


@block_test
async def test_mbist_ports(dut):
    """The IEEE 1500 wrapper port: WIR (0x08) and WDR (0x09) give
    capture/shift/update_wr in Capture/Shift/Update-DR (select_wir with
    WIR only), wsi = TDI, TDO = wso; other instructions give no strobes.
    MBIST_CLK (0x0A) is a one-bit register: Update-DR loads tck_sel, it
    captures tck_sel, Test-Logic-Reset clears it. wrstn is 0 in
    Test-Logic-Reset only; wrck is TCK."""
    jt, _ = await start(dut)
    seen = []

    async def watch():
        while True:
            await RisingEdge(dut.tck)
            await Timer(1, "ns")
            seen.append((iv(dut.u_tap.st), iv(dut.capture_wr), iv(dut.shift_wr),
                         iv(dut.update_wr), iv(dut.select_wir), iv(dut.wsi) == iv(dut.tdi),
                         iv(dut.wrck)))

    w = cocotb.start_soon(watch())
    for ir in (IR_WIR, IR_WDR, IR_DMI):
        await select_ir(jt, ir)
        seen.clear()
        pat = random.getrandbits(8)
        dut.wso.value = 1
        got = await jt.shift_dr(pat, 8)
        dut.wso.value = 0
        on = ir in (IR_WIR, IR_WDR)
        for st, c, s, u, sel, wsi_ok, ck in seen:
            assert c == (on and st == 3) and s == (on and st == 4) and u == (on and st == 8), seen
            assert sel == (ir == IR_WIR) and wsi_ok and ck == 1
        if on:
            assert got == 0xFF, f"TDO from wso: {got:#x}"
    w.cancel()
    assert iv(dut.wrstn) == 1
    await select_ir(jt, IR_CLK)
    assert await jt.shift_dr(1, 1) == 0
    await Timer(1, "ns")
    assert iv(dut.tck_sel) == 1
    cover_event("tck_sel_set")
    assert await jt.shift_dr(0, 1) == 1
    await Timer(1, "ns")
    assert iv(dut.tck_sel) == 0
    await jt.shift_dr(1, 1)
    await Timer(1, "ns")
    assert iv(dut.tck_sel) == 1
    for _ in range(5):
        await jt.clock(1)
    await Timer(1, "ns")
    assert iv(dut.tck_sel) == 0 and iv(dut.wrstn) == 0
    cover_event("tck_sel_tlr")
    await jt.clock(0)
    await Timer(1, "ns")
    assert iv(dut.wrstn) == 1


@block_test
async def test_trst(dut):
    """trst_n resets the TAP at once, in the middle of a scan: IR =
    IDCODE, Test-Logic-Reset, tck_sel 0, wrstn 0, the sticky busy status
    cleared."""
    jt, dm = await start(dut, latency=300)
    await select_ir(jt, IR_CLK)
    await jt.shift_dr(1, 1)
    await select_ir(jt, IR_DMI)
    await dmi_scan(jt, 0x10, 1, 2)
    await dmi_scan(jt, 0x10, 1, 2)
    for b in [1, 0, 0, 0, 0]:
        await jt.clock(b)
    dut.trst_n.value = 0
    await Timer(10, "ns")
    assert iv(dut.ir) == IR_IDCODE and iv(dut.u_tap.st) == 0
    assert iv(dut.tck_sel) == 0 and iv(dut.wrstn) == 0 and iv(dut.tdo_oe) == 0
    cover_event("trst_mid_scan")
    dut.trst_n.value = 1
    await Timer(300 * CLK_NS * 3, "ns")
    await jt.reset()
    assert await jt.shift_dr(0, 32) == IDCODE
    assert (await dtmcs(jt)) & (3 << 10) == 0


@block_test
async def test_trst_no_dmi_request(dut):
    """A TAP reset (trst_n: the cJTAG bridge holds it from a reset escape
    until activation) sends no DMI request: req_tgl and the ack
    synchroniser are reset only by por_n, like the debug module's side of
    the handshake, so the toggles still agree after trst_n. DMI accesses
    work normally afterwards."""
    jt, dm = await start(dut)
    await select_ir(jt, IR_DMI)
    await dmi_scan(jt, 0x3C, 0x55, 1, idle=4)
    await Timer(20 * CLK_NS, "ns")
    n = len(dm.log)
    assert n == 1 and iv(dut.req_tgl) == 1
    dut.trst_n.value = 0
    await Timer(TCK_NS, "ns")
    dut.trst_n.value = 1
    await Timer(40 * CLK_NS, "ns")
    assert len(dm.log) == n, f"DMI request after trst_n: {dm.log[n:]}"
    await jt.reset()
    await select_ir(jt, IR_DMI)
    await dmi_scan(jt, 0x10, 0x1234_5678, 2, idle=4)
    await Timer(20 * CLK_NS, "ns")
    assert len(dm.log) == n + 1 and dm.log[-1][0] == 0x10
