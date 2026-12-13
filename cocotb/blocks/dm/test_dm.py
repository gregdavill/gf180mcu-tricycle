# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge
from cocotb_coverage.coverage import CoverCross, CoverPoint

import cov
import ral_tests
from dm_model import (C_EBREAK, CSR_DCSR, CSR_TCONTROL, CSR_TDATA1, CSR_TDATA2, CSR_TINFO,
                      CSR_TSELECT, EBREAK, FENCE, ILLEGAL, JALR_0, NOP, RESET_PC,
                      RF_MEPC, RF_MSCRATCH, RF_MTVAL, RF_MTVEC, Crossbar, DmiBus, HartSystem,
                      IdxMem, addi, jal)
from env import PERIOD_NS, block_test
from ral import Ral
from sbus import SbusMonitor, SbusTarget

NUM_HARTS = 3
GPR = 0x1000
REGNO_CSR = {0x07A0: CSR_TSELECT, 0x07A1: CSR_TDATA1, 0x07A2: CSR_TDATA2, 0x07A4: CSR_TINFO,
             0x07A5: CSR_TCONTROL, 0x07B0: CSR_DCSR}
REGNO_RF = {0x0340: RF_MSCRATCH, 0x0305: RF_MTVEC, 0x0341: RF_MEPC, 0x0343: RF_MTVAL}
DPC, MISA, MHARTID = 0x07B1, 0x0301, 0x0F14
MISA_VALUE = 0x4000_0104
ERR_NONE, ERR_BUSY, ERR_NOTSUP, ERR_EXC, ERR_HALTRESUME = 0, 1, 2, 3, 4
REG_WINDOWS = {(0, 0x0), (0, 0x3), (0, 0xF)}
MEM_WINDOWS = {(1, 0x0), (1, 0x1)}


def regno_kind(regno):
    if regno == GPR:
        return "x0"
    if GPR < regno < GPR + 32:
        return "gpr"
    if regno in REGNO_RF:
        return "rf_csr"
    if regno in REGNO_CSR:
        return "hart_csr"
    return {DPC: "dpc", MISA: "misa", MHARTID: "mhartid"}.get(regno, "bad")


KINDS = ["x0", "gpr", "rf_csr", "hart_csr", "dpc", "misa", "mhartid", "bad"]


@CoverPoint("dm.func.cmd_reg", xf=lambda r, w: regno_kind(r), bins=KINDS)
@CoverPoint("dm.func.cmd_dir", xf=lambda r, w: "write" if w else "read", bins=["read", "write"])
@CoverCross("dm.func.cmd_reg_x_dir", items=["dm.func.cmd_reg", "dm.func.cmd_dir"])
def cover_access(regno, write):
    pass


@CoverPoint("dm.func.cmderr", bins=["none", "busy", "not_supported", "exception", "halt_resume"])
def cover_cmderr(e):
    pass


CMDERR_CAUSES = ["busy_data0_read", "busy_data0_write", "busy_progbuf", "busy_command",
                 "busy_abstractcs", "busy_abstractauto", "cmdtype", "aarsize", "running",
                 "unavailable", "bad_regno", "pb_trap", "pb_jump_away", "sticky_no_start"]


@CoverPoint("dm.func.cmderr_cause", bins=CMDERR_CAUSES)
def cover_cause(c):
    pass


@CoverPoint("dm.func.autoexec", bins=["data0_read", "data0_write", "progbuf0", "progbuf1",
                                       "postincrement"])
def cover_autoexec(a):
    pass


@CoverPoint("dm.func.pb_pc", xf=lambda pc, r: "zero" if pc == 0 else "half" if pc & 2 else "word",
            bins=["zero", "word", "half"])
@CoverPoint("dm.func.pb_result", xf=lambda pc, r: r,
            bins=["two_words", "one_word", "c_ebreak_end", "empty", "fence", "trap", "jump_away"])
@CoverCross("dm.func.pb_pc_x_result", items=["dm.func.pb_pc", "dm.func.pb_result"],
            ign_bins=[(p, r) for p in ["zero", "half"] for r in ["c_ebreak_end", "fence", "jump_away"]])
def cover_pb(pc, result):
    pass


HART_EVENTS = ["halt", "resume", "resume_running", "halt_and_resume", "resumeack_cleared",
               "hartreset", "resethalt", "clrresethalt", "ndmreset", "ackhavereset",
               "nonexistent", "unavailable", "haltsum_all", "dpc_write", "dpc_write_split",
               "busy_ignores_dmcontrol", "deactivate", "inactive_writes_ignored"]


@CoverPoint("dm.func.hart", bins=HART_EVENTS)
def cover_hart(e):
    pass


@CoverPoint("dm.func.hartsel", bins=[0, 1, 2, "nonexistent"])
def cover_hartsel(h):
    pass


@CoverPoint("dm.func.sba_size", xf=lambda s, w, a: s, bins=[0, 1, 2])
@CoverPoint("dm.func.sba_dir", xf=lambda s, w, a: "write" if w else "read", bins=["read", "write"])
@CoverPoint("dm.func.sba_window", xf=lambda s, w, a: "mem" if a >> 31 else "reg",
            bins=["reg", "mem"])
@CoverCross("dm.func.sba_size_x_dir", items=["dm.func.sba_size", "dm.func.sba_dir"])
@CoverCross("dm.func.sba_dir_x_window", items=["dm.func.sba_dir", "dm.func.sba_window"])
def cover_sba(size, write, addr):
    pass


@CoverPoint("dm.func.sba_lane", xf=lambda s, a: (s, a & 3),
            bins=[(0, 0), (0, 1), (0, 2), (0, 3), (1, 0), (1, 2), (2, 0)])
def cover_lane(size, addr):
    pass


SBERR = ["size", "align", "addr", "no_target", "target_error", "sys_reset_start",
         "sys_reset_during", "busyerror_addr", "busyerror_data_write", "busyerror_data_read"]


@CoverPoint("dm.func.sberror", bins=SBERR)
def cover_sberr(e):
    pass


@CoverPoint("dm.func.sba_mode", bins=["readonaddr", "readondata", "autoincrement", "busy_read",
                                       "deactivate", "error_blocks", "write_while_busy_cfg"])
def cover_sba_mode(m):
    pass


class DmEnv:
    """The pieces of env.Env the debug module needs: the DMI as the RAL's
    bus, the hart models, the crossbar model with an SBUS target on each
    lane, and BlockCoverage with SBUS monitors on the system bus access
    master's lanes."""

    def __init__(self, dut):
        self.dut = dut
        self.clk = dut.clk
        self.dmi = DmiBus(dut, self.clk)
        self.ral = Ral("dm", self.dmi, clock=self.clk)
        self.ral.period_ns = PERIOD_NS
        self.cov = cov.BlockCoverage("dm", self.ral, bus_errors=True,
                                    ign_bus=[("rd", "byte"), ("rd", "half")])
        self.ral.cov = self.cov
        self.harts = HartSystem(dut, self.clk, NUM_HARTS)
        self.reg_t = SbusTarget(dut, "reg", self.clk, aw=10, mem=IdxMem())
        self.mem_t = SbusTarget(dut, "mem", self.clk, aw=22, mem=IdxMem())
        self.xbar = Crossbar(dut, self.clk, self.reg_t, self.mem_t, REG_WINDOWS | MEM_WINDOWS)
        self.mons = [SbusMonitor(dut, "reg", self.clk, aw=10, callback=self.cov.sample_bus),
                     SbusMonitor(dut, "mem", self.clk, aw=22, callback=self.cov.sample_bus)]
        self.hart = 0

    def h(self, k=None):
        return self.harts.harts[self.hart if k is None else k]

    async def clocks(self, n):
        await ClockCycles(self.clk, n)

    async def ctl(self, **fields):
        """dmcontrol write with dmactive = 1 and the current hart selected"""
        fields.setdefault("dmactive", 1)
        fields.setdefault("hartsello", self.hart)
        await self.ral.dmcontrol.set(**fields)

    async def select(self, k):
        self.hart = k
        await self.ctl()
        cover_hartsel(k if k < NUM_HARTS else "nonexistent")

    async def halt(self, k=None):
        if k is not None:
            await self.select(k)
        await self.ctl(haltreq=1)
        await self.ral.dmstatus.wait_for(allhalted=1, timeout_clks=2000)
        await self.ctl()
        assert self.h().state == "halted"

    async def resume(self):
        await self.ctl(resumereq=1)
        await self.ral.dmstatus.wait_for(allresumeack=1, timeout_clks=2000)
        await self.ctl()

    async def command(self, regno=0, write=0, transfer=1, postexec=0, aarsize=2, postinc=0,
                      cmdtype=0, wait=True):
        if transfer:
            cover_access(regno, write)
        await self.ral.command.set(cmdtype=cmdtype, aarsize=aarsize, aarpostincrement=postinc,
                                   postexec=postexec, transfer=transfer, write=write, regno=regno)
        if not wait:
            return None
        return await self.wait_cmd()

    async def wait_cmd(self):
        v = await self.ral.abstractcs.wait_for(busy=0, timeout_clks=5000)
        cover_cmderr(["none", "busy", "not_supported", "exception", "halt_resume"][v.cmderr])
        return v.cmderr

    async def clear_cmderr(self):
        await self.ral.abstractcs.set(cmderr=7)
        await self.ral.abstractcs.expect(cmderr=0)

    async def wait_sba(self, timeout_clks=5000):
        return await self.ral.sbcs.wait_for(sbbusy=0, timeout_clks=timeout_clks)

    async def read_reg(self, regno):
        err = await self.command(regno)
        assert err == 0, f"read {regno:#x}: cmderr {err}"
        return int(await self.ral.data0.get())

    async def write_reg(self, regno, value):
        await self.ral.data0.set(value)
        err = await self.command(regno, write=1)
        assert err == 0, f"write {regno:#x}: cmderr {err}"


async def start(dut, active=True):
    cocotb.start_soon(Clock(dut.clk, PERIOD_NS, unit="ns").start())
    dut.rst_n.value = 0
    env = DmEnv(dut)
    await ClockCycles(dut.clk, 10)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 2)
    if active:
        await env.ral.dmcontrol.set(dmactive=1)
    return env


@block_test
async def test_reset_values(dut):
    """After the power-on reset every readable register without read side
    effects has its RDL reset value: hart 0 selected, running, havereset,
    dmactive 0; the harts' debug configuration is held in reset
    (hart_dbg_rst) while dmactive = 0."""
    env = await start(dut, active=False)
    checked = await ral_tests.check_reset(env.ral)
    assert "dm.dmstatus" in checked and "dm.sbcs" in checked and "dm.haltsum0" in checked
    assert int(dut.hart_dbg_rst.value) == 1
    await env.ral.dmcontrol.set(dmactive=1)
    await env.clocks(2)
    assert int(dut.hart_dbg_rst.value) == 0
    for _, _, _, _, n in env.dmi.log:
        assert n <= 6, f"DMI acknowledge after {n} clocks"


@block_test
async def test_bit_bash(dut):
    """abstractauto is the only plain read-write register. dmcontrol is
    skipped: a write of dmactive = 0 resets the debug module, and its
    fields have side effects on the harts (test_dmactive, test_hartsel,
    test_havereset_hartreset, test_ndmreset check them)."""
    env = await start(dut)
    bashed = await ral_tests.bit_bash(env.ral, skip=[r"dm\.dmcontrol"])
    assert set(bashed) == {"dm.abstractauto"}, bashed


@block_test
async def test_dmactive(dut):
    """With dmactive = 0 writes to data0, the program buffer, abstractauto,
    command and sbcs are ignored. A write of dmactive = 0 clears data0, the
    program buffer, abstractauto, cmderr, hartsel, haltreq and the system
    bus access registers, and resets the harts' debug configuration."""
    env = await start(dut, active=False)
    await env.ral.data0.set(0x1234_5678)
    await env.ral.progbuf0.set(0x1111_1111)
    await env.ral.abstractauto.set(autoexecdata=1)
    await env.ral.sbcs.set(sbaccess=0, sbreadonaddr=1)
    await env.ral.command.set(regno=GPR + 1, transfer=1, aarsize=2)
    await env.ral.data0.expect(0)
    await env.ral.progbuf0.expect(0)
    await env.ral.abstractauto.expect(0)
    await env.ral.sbcs.expect(sbaccess=2, sbreadonaddr=0)
    await env.ral.abstractcs.expect(busy=0, cmderr=0)
    cover_hart("inactive_writes_ignored")

    await env.ral.dmcontrol.set(dmactive=1)
    env.hart = 1
    await env.halt()
    await env.ral.data0.set(0xCAFE_F00D)
    await env.ral.progbuf0.set(0x2222_2222)
    await env.ral.progbuf1.set(0x3333_3333)
    await env.ral.abstractauto.set(autoexecdata=1, autoexecprogbuf=3)
    await env.ral.sbcs.set(sbaccess=1, sbautoincrement=1)
    await env.ral.sbaddress0.set(0x4000_0010)
    await env.ral.sbdata0.set(0xABCD)
    await env.wait_sba()
    await env.command(cmdtype=1)
    await env.ral.abstractcs.expect(cmderr=ERR_NOTSUP)
    await env.ctl(haltreq=1, hartreset=0)
    assert int(dut.hart_haltreq.value) == 0b010
    await env.ral.dmcontrol.set(dmactive=0, hartsello=1, haltreq=1)
    await env.clocks(2)
    assert int(dut.hart_dbg_rst.value) == 1
    assert int(dut.hart_haltreq.value) == 0
    await env.ral.dmcontrol.expect(dmactive=0, hartsello=0)
    await env.ral.dmcontrol.set(dmactive=1)
    await env.ral.dmcontrol.expect(dmactive=1, hartsello=0, ndmreset=0)
    await env.ral.data0.expect(0)
    await env.ral.progbuf0.expect(0)
    await env.ral.progbuf1.expect(0)
    await env.ral.abstractauto.expect(0)
    await env.ral.abstractcs.expect(cmderr=0)
    await env.ral.sbcs.expect(sbaccess=2, sbautoincrement=0, sberror=0, sbbusyerror=0)
    await env.ral.sbaddress0.expect(0)
    await env.ral.sbdata0.expect(0)
    cover_hart("deactivate")
    cover_sba_mode("deactivate")


@block_test
async def test_unimplemented_read_zero(dut):
    """command, hartinfo, haltsum1-3, authdata, dmcs2 and every DMI address
    the debug module does not decode read 0 and ignore writes."""
    env = await start(dut)
    known = {0x04, 0x10, 0x11, 0x16, 0x17, 0x18, 0x20, 0x21, 0x38, 0x39, 0x3C, 0x40}
    for a in range(0x80):
        if a in known - {0x17}:
            continue
        await env.dmi.write(a, 0xFFFF_FFFF if a != 0x17 else 0x0100_0000)
        assert await env.dmi.read(a) == 0, f"DMI {a:#04x} reads non-zero"
    await env.clear_cmderr()
    for reg in ("hartinfo", "haltsum1", "authdata", "dmcs2", "haltsum2", "haltsum3"):
        await getattr(env.ral, reg).expect(0)
    await env.ral.dmcontrol.expect(dmactive=1, hartsello=0)
    await env.ral.data0.expect(0)


@block_test
async def test_hartsel(dut):
    """hartsello holds 10 bits (all ones reads back 0x3FF); harts 0-2 exist,
    other numbers are nonexistent in dmstatus and abstract commands to them
    give cmderr 4. mhartid reads the selected hart's number, and haltsum0
    has one bit per halted hart."""
    env = await start(dut)
    await env.ctl(hartsello=0x3FF)
    await env.ral.dmcontrol.expect(hartsello=0x3FF)
    await env.ral.dmstatus.expect(allnonexistent=1, anynonexistent=1, allrunning=0,
                                  allhalted=0, allunavail=0)
    cover_hartsel("nonexistent")
    await env.ctl(hartsello=3, haltreq=1)
    assert int(dut.hart_haltreq.value) == 0
    assert await env.command(MHARTID) == ERR_HALTRESUME
    cover_cause("running")
    await env.clear_cmderr()
    cover_hart("nonexistent")
    for k in [2, 0, 1]:
        await env.halt(k)
        assert await env.read_reg(MHARTID) == k
        assert await env.read_reg(MISA) == MISA_VALUE
        await env.ral.dmstatus.expect(allnonexistent=0, allhalted=1, anyhalted=1)
    await env.ral.haltsum0.expect(0b111)
    cover_hart("haltsum_all")
    env.hart = 1
    await env.resume()
    await env.ral.haltsum0.expect(0b101)
    await env.select(2)
    await env.ral.dmstatus.expect(allhalted=1)
    await env.select(1)
    await env.ral.dmstatus.expect(allhalted=0, allrunning=1)


@block_test
async def test_halt_resume(dut):
    """haltreq halts the selected hart only and reads 0; the hart stays
    halted after haltreq is cleared. resumereq sends exactly one resume to
    the halted hart and sets resumeack once it runs; the next resumereq
    clears resumeack. resumereq with haltreq = 1 is ignored; resumereq to a
    running hart only sets resumeack."""
    env = await start(dut)
    await env.select(1)
    await env.ral.dmstatus.expect(allrunning=1, anyrunning=1, allhalted=0, allresumeack=0)
    await env.ctl(haltreq=1)
    assert int(dut.hart_haltreq.value) == 0b010
    await env.ral.dmcontrol.expect(dmactive=1, hartsello=1)
    await env.ral.dmstatus.wait_for(allhalted=1, anyhalted=1, allrunning=0)
    await env.ctl()
    await env.clocks(30)
    await env.ral.dmstatus.expect(allhalted=1)
    assert [h.state for h in env.harts.harts] == ["run", "halted", "run"]
    cover_hart("halt")

    env.harts.resumereqs.clear()
    await env.ctl(resumereq=1)
    await env.ral.dmstatus.wait_for(allresumeack=1, anyresumeack=1, allrunning=1)
    await env.ctl()
    await env.clocks(20)
    assert env.harts.resumereqs == [(1, "halted")], env.harts.resumereqs
    assert env.h().state == "run"
    cover_hart("resume")

    await env.halt()
    await env.ral.dmstatus.expect(allresumeack=1)
    env.harts.resumereqs.clear()
    await env.ctl(haltreq=1, resumereq=1)
    await env.clocks(20)
    await env.ral.dmstatus.expect(allhalted=1, allresumeack=1)
    assert env.harts.resumereqs == [], "resumereq with haltreq = 1 reached the hart"
    cover_hart("halt_and_resume")
    await env.ctl()
    env.h().halt_delay = (300, 300)
    env.harts.resumereqs.clear()
    await env.ctl(resumereq=1)
    v = await env.ral.dmstatus.get()
    assert v.allresumeack == 0 or v.allrunning == 1, v
    cover_hart("resumeack_cleared")
    await env.ral.dmstatus.wait_for(allresumeack=1)
    await env.ctl()
    env.harts.resumereqs.clear()
    await env.ctl(resumereq=1)
    await env.ral.dmstatus.wait_for(allresumeack=1)
    await env.ctl()
    await env.clocks(10)
    assert env.harts.resumereqs == [], "resumereq pulse to a running hart"
    cover_hart("resume_running")


@block_test
async def test_havereset_hartreset(dut):
    """Every hart has havereset after the power-on reset; ackhavereset
    clears it for the selected hart only. hartreset holds the selected hart
    in reset (unavailable, not running) and reads back; the reset sets
    havereset again."""
    env = await start(dut)
    for k in range(NUM_HARTS):
        await env.select(k)
        await env.ral.dmstatus.expect(allhavereset=1, anyhavereset=1)
    await env.select(1)
    await env.ctl(ackhavereset=1)
    await env.ral.dmstatus.expect(allhavereset=0, anyhavereset=0)
    cover_hart("ackhavereset")
    await env.select(0)
    await env.ral.dmstatus.expect(allhavereset=1)
    await env.select(2)
    await env.ral.dmstatus.expect(allhavereset=1)
    await env.select(1)
    await env.ctl(hartreset=1)
    await env.ral.dmcontrol.expect(hartreset=1)
    assert int(dut.hart_reset.value) == 0b010
    await env.ral.dmstatus.expect(allunavail=1, anyunavail=1, allrunning=0, allhalted=0,
                                  allhavereset=1)
    cover_hart("unavailable")
    await env.ctl(hartreset=1, ackhavereset=1)
    await env.ral.dmstatus.expect(allhavereset=1)
    await env.ctl(hartreset=0)
    await env.ral.dmcontrol.expect(hartreset=0)
    await env.ral.dmstatus.wait_for(allrunning=1, allunavail=0)
    assert env.h().pc >= RESET_PC
    await env.ctl(ackhavereset=1)
    await env.ral.dmstatus.expect(allhavereset=0)
    cover_hart("hartreset")
    env.harts.harts[1].held = True
    await env.ral.dmstatus.wait_for(allunavail=1, allhavereset=1)
    env.harts.harts[1].held = False
    await env.ral.dmstatus.wait_for(allunavail=0)


@block_test
async def test_resethaltreq(dut):
    """setresethaltreq makes the selected hart halt at its first instruction
    after each reset (hartreset and ndmreset); clrresethaltreq stops that.
    Other harts run on after their reset."""
    env = await start(dut)
    await env.select(2)
    await env.ctl(setresethaltreq=1)
    assert int(dut.hart_resethaltreq.value) == 0b100
    await env.ctl(hartreset=1)
    await env.ctl(hartreset=0)
    await env.ral.dmstatus.wait_for(allhalted=1)
    assert env.h().pc == RESET_PC
    assert await env.read_reg(DPC) == RESET_PC
    cover_hart("resethalt")
    await env.resume()
    await env.ctl(ndmreset=1)
    await env.ctl(ndmreset=0)
    await env.ral.dmstatus.wait_for(ndmresetpending=0, allhalted=1)
    assert [h.state for h in env.harts.harts] == ["run", "run", "halted"]
    await env.resume()
    await env.ctl(clrresethaltreq=1)
    assert int(dut.hart_resethaltreq.value) == 0
    await env.ctl(hartreset=1)
    await env.ctl(hartreset=0)
    await env.ral.dmstatus.wait_for(allrunning=1)
    await env.clocks(20)
    await env.ral.dmstatus.expect(allhalted=0, allrunning=1)
    cover_hart("clrresethalt")


@block_test
async def test_ndmreset(dut):
    """ndmreset resets the system (every hart) and reads back; dmstatus
    ndmresetpending is 1 while ndmreset is 1 and until the system reset it
    started has ended; every hart has havereset afterwards. The debug
    module keeps its own state (data0, hartsel)."""
    env = await start(dut)
    for k in range(NUM_HARTS):
        await env.select(k)
        await env.ctl(ackhavereset=1)
    await env.ral.data0.set(0x5A5A_0001)
    await env.ctl(ndmreset=1)
    await env.ral.dmcontrol.expect(ndmreset=1, hartsello=2)
    await env.ral.dmstatus.expect(ndmresetpending=1, allunavail=1)
    assert int(dut.sys_rst_n.value) == 0
    env.harts.sys_hold = 200
    await env.ctl(ndmreset=0)
    await env.ral.dmcontrol.expect(ndmreset=0)
    await env.ral.dmstatus.expect(ndmresetpending=1)
    assert int(dut.sys_rst_n.value) == 0
    await env.ral.dmstatus.wait_for(ndmresetpending=0, timeout_clks=1000)
    assert int(dut.sys_rst_n.value) == 1
    await env.ral.data0.expect(0x5A5A_0001)
    for k in range(NUM_HARTS):
        await env.select(k)
        await env.ral.dmstatus.expect(allhavereset=1, allrunning=1)
    cover_hart("ndmreset")


@block_test
async def test_abstract_gpr(dut):
    """Access Register moves x1-x31 and mscratch/mtvec/mepc/mtval between
    data0 and the hart's register file slots in the SRAM (byte port,
    address ~{slot, byte}); x0 reads 0 and a write to it changes nothing.
    Other harts' SRAMs are not touched."""
    env = await start(dut)
    await env.halt(1)
    h = env.h()
    others = [bytes(env.harts.harts[k].mem) for k in (0, 2)]
    for r in range(1, 32):
        assert await env.read_reg(GPR + r) == h.reg(r), f"x{r}"
    for regno, slot in REGNO_RF.items():
        assert await env.read_reg(regno) == h.reg(slot), f"{regno:#x}"
    vals = {}
    for r in random.sample(range(1, 32), 12) + [31]:
        vals[r] = random.getrandbits(32)
        await env.write_reg(GPR + r, vals[r])
        assert h.reg(r) == vals[r], f"x{r} = {h.reg(r):#x}, wrote {vals[r]:#x}"
    for regno, slot in REGNO_RF.items():
        v = random.getrandbits(32)
        await env.write_reg(regno, v)
        assert h.reg(slot) == v
        assert await env.read_reg(regno) == v
    for r, v in vals.items():
        assert await env.read_reg(GPR + r) == v
    slot0 = h.reg(0)
    await env.write_reg(GPR, 0xFFFF_FFFF)
    assert h.reg(0) == slot0
    h.set_reg(0, 0x1234_5678)
    assert await env.read_reg(GPR) == 0
    assert [bytes(env.harts.harts[k].mem) for k in (0, 2)] == others
    assert h.state == "halted" and not h.executed


@block_test
async def test_abstract_csr(dut):
    """dcsr, tselect, tdata1, tdata2, tinfo and tcontrol are moved bit
    serially: 32 cycles on the hart's CSR port, positions 0-31, LSB first,
    with the hart's index. Reads return the hart's value; writes deliver
    data0's bits."""
    env = await start(dut)
    await env.halt(2)
    h = env.h()
    for regno, idx in REGNO_CSR.items():
        env.harts.csr_bits.clear()
        assert await env.read_reg(regno) == h.csr_read(idx), f"{regno:#x}"
        bits = env.harts.csr_bits
        assert [b[2] for b in bits] == list(range(32)), bits
        assert all(b[0] == 2 and b[1] == idx and b[3] == 0 for b in bits)
    for regno, idx in REGNO_CSR.items():
        v = random.getrandbits(32)
        env.harts.csr_bits.clear()
        await env.write_reg(regno, v)
        bits = env.harts.csr_bits
        assert [b[2] for b in bits] == list(range(32)) and all(b[3] for b in bits)
        assert await env.read_reg(regno) == h.csr_read(idx)
        if idx in h.CSR_MASK:
            assert h.csr[idx] == v & h.CSR_MASK[idx], f"{regno:#x}"
    assert await env.read_reg(0x07A4) == 0x0100_0040
    assert (await env.read_reg(0x07B0)) >> 28 == 4


@block_test
async def test_dpc(dut):
    """dpc reads the halted hart's pc. A dpc write puts the value into x0's
    slot and injects jalr x0, 0(x0) with x0real so the hart jumps to it; as
    two half-word beats when the pc has bit 1 set. No GPR changes."""
    env = await start(dut)
    await env.halt(0)
    h = env.h()
    assert await env.read_reg(DPC) == h.pc
    gprs = [h.reg(r) for r in range(1, 36)]
    for target, split in [(0x8000_1234, False), (0x2002_0012, False), (0x0000_0100, True)]:
        h.executed.clear()
        await env.write_reg(DPC, target)
        assert h.pc == target, f"pc {h.pc:#x}, wrote {target:#x}"
        assert h.executed[-1][1] == JALR_0 and h.executed[-1][2] == 1, h.executed
        assert len(h.executed) == 1
        assert await env.read_reg(DPC) == target
        cover_hart("dpc_write_split" if split else "dpc_write")
    assert h.reg(0) == 0x0000_0100
    assert [h.reg(r) for r in range(1, 36)] == gprs
    h.split = None
    h.pc = 0x0000_0102
    await env.write_reg(DPC, 0x4000_0040)
    assert h.pc == 0x4000_0040
    assert h.split == (0x0067_0000, 0x0000_0000), h.split
    assert h.state == "halted"


@block_test
async def test_cmderr(dut):
    """cmderr: 2 for cmdtype != 0 and for aarsize != 2 with transfer, 4 when
    the hart is not halted (running or unavailable), 3 for an unknown
    register; while cmderr != 0 no command starts. cmderr clears only by
    writing 1s to its bits. aarsize is ignored without transfer."""
    env = await start(dut)
    await env.select(0)
    assert await env.command(GPR + 1) == ERR_HALTRESUME
    cover_cause("running")
    await env.ral.abstractcs.set(cmderr=3)
    await env.ral.abstractcs.expect(cmderr=ERR_HALTRESUME)
    await env.ral.abstractcs.set(cmderr=4)
    await env.ral.abstractcs.expect(cmderr=0)
    await env.ctl(hartreset=1)
    assert await env.command(GPR + 1) == ERR_HALTRESUME
    cover_cause("unavailable")
    await env.clear_cmderr()
    await env.ctl(hartreset=0)
    await env.halt()
    for ct in (1, 2, 0x80):
        assert await env.command(GPR + 1, cmdtype=ct) == ERR_NOTSUP
        await env.clear_cmderr()
    cover_cause("cmdtype")
    for sz in (0, 1, 3, 4):
        assert await env.command(GPR + 1, aarsize=sz) == ERR_NOTSUP
        await env.clear_cmderr()
    cover_cause("aarsize")
    assert await env.command(GPR + 1, aarsize=3, transfer=0) == ERR_NONE
    for regno in (GPR + 32, 0x07A3, 0x0300, 0x0342, 0xC000, 0x07B2):
        assert await env.command(regno) == ERR_EXC, f"{regno:#x}"
        await env.clear_cmderr()
    cover_cause("bad_regno")
    assert await env.command(0x07B2, write=1) == ERR_EXC
    await env.clear_cmderr()
    for regno, want in [(MISA, MISA_VALUE), (MHARTID, 0)]:
        await env.write_reg(regno, 0x5555_AAAA)
        assert await env.read_reg(regno) == want
    assert await env.command(0x07A3) == ERR_EXC
    h = env.h()
    h.set_reg(5, 0x1111_2222)
    await env.ral.data0.set(0x7777)
    assert await env.command(GPR + 5, write=1) == ERR_EXC
    assert h.reg(5) == 0x1111_2222
    cover_cause("sticky_no_start")
    await env.clear_cmderr()
    await env.write_reg(GPR + 5, 0x7777)
    assert h.reg(5) == 0x7777


@block_test
async def test_busy(dut):
    """While a command runs (busy = 1) a read or write of data0 or the
    program buffer, and a write of command, abstractcs or abstractauto
    sets cmderr 1 and has no effect; dmcontrol writes to hartsel, haltreq,
    resumereq and ackhavereset are ignored. The command completes."""
    env = await start(dut)
    await env.halt(1)
    h = env.h()
    await env.ral.abstractauto.set(autoexecprogbuf=1)
    await env.ral.abstractauto.set(0)

    async def run_and(op, cause):
        h.set_reg(3, 0xAAAA_0003)
        await env.command(GPR + 3, wait=False)
        await op()
        assert (await env.ral.abstractcs.get()).busy == 1 or cause == "busy_command"
        err = await env.wait_cmd()
        assert err == ERR_BUSY, f"{cause}: cmderr {err}"
        cover_cause(cause)
        await env.clear_cmderr()

    await run_and(lambda: env.ral.data0.get(), "busy_data0_read")
    assert int(await env.ral.data0.get()) == 0xAAAA_0003
    await run_and(lambda: env.ral.data0.set(0x1234), "busy_data0_write")
    assert int(await env.ral.data0.get()) == 0xAAAA_0003
    await env.ral.progbuf0.set(0x5555)
    await run_and(lambda: env.ral.progbuf0.set(0x6666), "busy_progbuf")
    await env.ral.progbuf0.expect(0x5555)
    await run_and(lambda: env.ral.progbuf1.get(), "busy_progbuf")
    await run_and(lambda: env.command(GPR + 4, write=1, wait=False), "busy_command")
    await run_and(lambda: env.ral.abstractcs.set(cmderr=7), "busy_abstractcs")
    await run_and(lambda: env.ral.abstractauto.set(autoexecdata=1), "busy_abstractauto")
    await env.ral.abstractauto.expect(0)

    await env.command(GPR + 3, wait=False)
    await env.ral.dmcontrol.set(dmactive=1, hartsello=2, haltreq=1, ackhavereset=1)
    await env.wait_cmd()
    await env.ral.dmcontrol.expect(hartsello=1)
    assert int(dut.hart_haltreq.value) == 0
    await env.ral.dmstatus.expect(allhavereset=1, allhalted=1)
    cover_hart("busy_ignores_dmcontrol")


async def run_pb(env, words, cmd_write=None):
    await env.ral.progbuf0.set(words[0])
    await env.ral.progbuf1.set(words[1])
    if cmd_write is None:
        return await env.command(transfer=0, postexec=1)
    await env.ral.data0.set(cmd_write[1])
    return await env.command(cmd_write[0], write=1, postexec=1)


@block_test
async def test_progbuf(dut):
    """Program buffer: the pc is saved in x0's slot, the hart is moved to 0
    (jalr x0 without x0real; none when the pc is 0; split beats when pc[1]
    is set), progbuf0 and progbuf1 run at 0 and 4 up to the first ebreak or
    c.ebreak (or the implicit one), fences are skipped, then the hart goes
    back to the saved pc (jalr with x0real). Ending anywhere else (a trap,
    a jump) gives cmderr 3; the remaining word still runs (at the new pc)
    and the hart still goes back. mepc shows the trap."""
    env = await start(dut)
    await env.halt(1)
    h = env.h()
    cases = [
        ([addi(5, 5, 1), addi(6, 6, -2)], "two_words", 8),
        ([addi(5, 5, 3), EBREAK], "one_word", 4),
        ([addi(5, 5, 3), C_EBREAK], "c_ebreak_end", 4),
        ([EBREAK, addi(5, 5, 7)], "empty", 0),
        ([FENCE, addi(5, 5, 9)], "fence", 4),
        ([ILLEGAL, NOP], "trap", None),
        ([jal(0, 0x40), NOP], "jump_away", None),
    ]
    for pc in [0x8000_0010, 0x4000_0102, 0]:
        for words, result, end in cases:
            if pc != 0x8000_0010 and result in ("c_ebreak_end", "fence", "jump_away"):
                continue
            h.pc = pc
            h.set_reg(RF_MTVEC, 0x0000_0200)
            x5, x6 = h.reg(5), h.reg(6)
            h.executed.clear()
            err = await run_pb(env, words)
            ran = [e[1] for e in h.executed]
            assert h.pc == pc, f"{result} at {pc:#x}: pc {h.pc:#x}"
            assert FENCE not in ran
            relay = [] if pc == 0 or result == "empty" else [JALR_0]
            back = [] if result == "empty" else [JALR_0]
            if end is None:
                assert err == ERR_EXC, f"{result}: cmderr {err}"
                cover_cause("pb_trap" if result == "trap" else "pb_jump_away")
                await env.clear_cmderr()
                assert ran == relay + words + back, [hex(i) for i in ran]
            else:
                assert err == ERR_NONE, f"{result} at {pc:#x}: cmderr {err}"
                body = [w for w in words[:end // 4 + (result == "fence")] if w != FENCE]
                assert ran == relay + body + back, (result, [hex(i) for i in ran])
                if result == "two_words":
                    assert h.reg(5) == (x5 + 1) & 0xFFFF_FFFF and h.reg(6) == (x6 - 2) & 0xFFFF_FFFF
            if relay:
                assert h.executed[0][2] == 0, "relay to 0 with x0real"
            if back:
                assert h.executed[-1][2] == 1, "return without x0real"
            if result == "trap":
                assert h.reg(RF_MEPC) == 0
            cover_pb(pc, result)
    h.pc = 0x8000_0020
    err = await run_pb(env, [addi(7, 7, 5), EBREAK], cmd_write=(GPR + 7, 100))
    assert err == 0 and h.reg(7) == 105 and h.pc == 0x8000_0020


@block_test
async def test_abstractauto(dut):
    """autoexecdata: a data0 read or write runs the last command again
    (with aarpostincrement the register number steps: x1, x2, x3);
    autoexecprogbuf bit k: an access to progbuf k runs it. No autoexec
    while cmderr != 0."""
    env = await start(dut)
    await env.halt(0)
    h = env.h()
    await env.ral.abstractauto.set(autoexecdata=1)
    await env.command(GPR + 1, postinc=1)
    got = [int(await env.ral.data0.get())]
    for _ in range(4):
        await env.wait_cmd()
        got.append(int(await env.ral.data0.get()))
    await env.wait_cmd()
    assert got == [h.reg(r) for r in range(1, 6)], [hex(g) for g in got]
    cover_autoexec("data0_read")
    cover_autoexec("postincrement")
    await env.ral.abstractauto.set(0)
    await env.command(GPR + 10, write=1, postinc=1)
    await env.ral.abstractauto.set(autoexecdata=1)
    for k in range(3):
        await env.ral.data0.set(0x100 + k)
        await env.wait_cmd()
    assert [h.reg(r) for r in (10, 11, 12, 13)][1:] == [0x100, 0x101, 0x102]
    cover_autoexec("data0_write")
    await env.ral.abstractauto.set(0)
    await env.write_reg(GPR + 30, 5)
    await env.command(GPR + 31, postinc=1)
    await env.ral.abstractauto.set(autoexecdata=1)
    await env.ral.data0.get()
    await env.wait_cmd()
    assert int(await env.ral.data0.get()) == h.reg(31)
    await env.wait_cmd()
    await env.ral.abstractauto.set(0)

    h.pc = 0x8000_0000
    await env.ral.progbuf0.set(addi(8, 8, 1))
    await env.ral.progbuf1.set(EBREAK)
    await env.command(transfer=0, postexec=1)
    x8 = h.reg(8)
    await env.ral.abstractauto.set(autoexecprogbuf=1)
    await env.ral.progbuf0.get()
    await env.wait_cmd()
    assert h.reg(8) == x8 + 1
    await env.ral.progbuf1.get()
    await env.wait_cmd()
    assert h.reg(8) == x8 + 1
    cover_autoexec("progbuf0")
    await env.ral.abstractauto.set(autoexecprogbuf=2)
    await env.ral.progbuf1.set(EBREAK)
    await env.wait_cmd()
    assert h.reg(8) == x8 + 2
    cover_autoexec("progbuf1")
    await env.ral.abstractauto.set(autoexecdata=1)
    await env.command(0x07A3)
    await env.ral.abstractcs.expect(cmderr=ERR_EXC)
    await env.command(transfer=0, postexec=1)
    await env.ral.data0.get()
    await env.wait_cmd()
    assert h.reg(8) == x8 + 2
    await env.clear_cmderr()


async def sba_start(env, size, addr, write=False, data=0, **cs):
    await env.ral.sbcs.set(sbaccess=size, sbreadonaddr=int(not write), **cs)
    await env.ral.sbaddress0.set(addr)
    if write:
        await env.ral.sbdata0.set(data)
    cover_sba(size, write, addr)
    cover_lane(size, addr)


def target(env, addr):
    t = env.mem_t if addr >> 31 else env.reg_t
    idx = (addr >> 24) & 15 if addr >> 31 else (addr >> 12) & 15
    local = (addr & 0xFF_FFFF) if addr >> 31 else (addr & 0xFFF)
    return t, idx, local >> 2


def peek(env, addr):
    t, idx, w = target(env, addr)
    return dict.get(t.mem, (idx, w), 0)


def poke(env, addr, v):
    t, idx, w = target(env, addr)
    dict.__setitem__(t.mem, (idx, w), v)


@block_test
async def test_sba_rw(dut):
    """System bus access: 8/16/32-bit reads (word frames; the byte or half
    is rotated down to bits 0 up) and writes (byte selects, data repeated
    on every lane) to the register window (0x4000_xxxx, crossbar index
    addr[15:12], 10-bit frame address) and the memory window (0x8xxx_xxxx,
    index addr[27:24], 22-bit address)."""
    env = await start(dut)
    for addr in [0x4000_0010, 0x4000_3FFC, 0x4000_F00C, 0x8000_0100, 0x81FF_FFF0]:
        for size in (0, 1, 2):
            for off in range(0, 4, 1 << size):
                a = addr + off
                w = random.getrandbits(32)
                poke(env, a & ~3, w)
                await sba_start(env, size, a)
                await env.wait_sba()
                await env.ral.sbcs.expect(sberror=0, sbbusyerror=0)
                mask = (1 << (8 << size)) - 1
                got = int(await env.ral.sbdata0.get()) & mask
                want = (w >> (8 * off)) & mask
                assert got == want, f"read{8 << size} {a:#x}: {got:#x}, memory {want:#x}"
                d = random.getrandbits(32)
                await sba_start(env, size, a, write=True, data=d)
                await env.wait_sba()
                await env.ral.sbcs.expect(sberror=0)
                lanes = mask << (8 * off)
                exp = (w & ~lanes) | ((d & mask) << (8 * off) & lanes)
                assert peek(env, a & ~3) == exp, f"write{8 << size} {a:#x}: {peek(env, a & ~3):#x}"
                last = env.mem_t.log[-1] if a >> 31 else env.reg_t.log[-1]
                assert last.sel == sum(1 << b for b in range(4) if lanes >> 8 * b & 0xFF)
                rep = {0: (d & 0xFF) * 0x0101_0101, 1: (d & 0xFFFF) * 0x0001_0001, 2: d}[size]
                assert last.wdata == rep, f"{last.wdata:#x} {rep:#x}"
    assert set(env.xbar.grants) == {(0, 0), (0, 3), (0, 15), (1, 0), (1, 1)}
    await env.ral.sbaddress0.expect(0x81FF_FFF0)
    cover_sba_mode("readonaddr")


@block_test
async def test_sba_block(dut):
    """sbautoincrement adds the access size to sbaddress0 after each access
    that succeeds; sbreadondata starts the next read with each sbdata0
    read; the TRM block-read procedure reads consecutive words. sbaddress0
    reads while busy; a config write while busy takes effect."""
    env = await start(dut)
    base = 0x8100_0040
    words = [random.getrandbits(32) for _ in range(6)]
    for k, w in enumerate(words):
        poke(env, base + 4 * k, w)
    await env.ral.sbcs.set(sbaccess=2, sbreadonaddr=1, sbreadondata=1, sbautoincrement=1)
    await env.ral.sbaddress0.set(base)
    got = []
    for k in range(len(words)):
        await env.wait_sba()
        if k == len(words) - 1:
            await env.ral.sbcs.set(sbaccess=2)
        got.append(int(await env.ral.sbdata0.get()))
    await env.ral.sbcs.expect(sberror=0, sbbusyerror=0, sbbusy=0)
    assert got == words, [hex(g) for g in got]
    await env.ral.sbaddress0.expect(base + 4 * len(words))
    cover_sba_mode("readondata")
    cover_sba_mode("autoincrement")
    await env.ral.sbcs.set(sbaccess=0, sbautoincrement=1)
    await env.ral.sbaddress0.set(0x4000_0101)
    for k, b in enumerate([0x11, 0x22, 0x33]):
        await env.ral.sbdata0.set(b)
        cover_sba(0, True, 0x4000_0101)
        await env.wait_sba()
    assert peek(env, 0x4000_0100) & 0xFFFF_FF00 == 0x3322_1100
    await env.ral.sbaddress0.expect(0x4000_0104)
    env.reg_t.latency = 200
    await env.ral.sbcs.set(sbaccess=2, sbreadonaddr=1)
    await env.ral.sbaddress0.set(0x4000_0200)
    v = await env.ral.sbcs.expect(sbbusy=1)
    await env.ral.sbaddress0.expect(0x4000_0200)
    cover_sba_mode("busy_read")
    await env.ral.sbcs.set(sbaccess=0, sbautoincrement=1, sbreadonaddr=1)
    await env.ral.sbcs.expect(sbbusy=1, sbaccess=0, sbautoincrement=1)
    cover_sba_mode("write_while_busy_cfg")
    await env.wait_sba(timeout_clks=2000)
    await env.ral.sbcs.expect(sberror=0, sbbusyerror=0)
    assert v.sbbusy == 1


@block_test
async def test_sba_errors(dut):
    """sberror: 4 for sbaccess 3-7, 3 for a misaligned half or word, 2 for
    an address outside both windows and for a window without a crossbar
    target, 7 for a target error response and while the system is in reset
    (at the start and during an access). Checked in that order; while
    sberror != 0 no access starts; it clears by writing 1s."""
    env = await start(dut)

    async def expect_err(e, cause):
        await env.wait_sba()
        await env.ral.sbcs.expect(sberror=e)
        cover_sberr(cause)
        await env.ral.sbcs.set(sberror=7)
        await env.ral.sbcs.expect(sberror=0)

    n = len(env.xbar.grants)
    for sz in (3, 4, 7):
        await env.ral.sbcs.set(sbaccess=sz, sbreadonaddr=1)
        await env.ral.sbaddress0.set(0x1000_0003)
        await expect_err(4, "size")
    for sz, a in [(1, 0x4000_0001), (2, 0x4000_0002), (2, 0x8000_0003), (1, 0x0000_0003)]:
        await sba_start(env, sz, a)
        await expect_err(3, "align")
    for a in [0x0000_0000, 0x4001_0000, 0xC000_0000, 0x9000_0000, 0x3FFF_FFFC]:
        await sba_start(env, 2, a)
        await expect_err(2, "addr")
    assert len(env.xbar.grants) == n
    for a in [0x4000_E000, 0x8F00_0000]:
        await sba_start(env, 2, a, write=True, data=1)
        await expect_err(2, "no_target")
    env.reg_t.error = lambda t: t.addr == 0x0F0
    await sba_start(env, 2, 0x4000_00F0)
    await expect_err(7, "target_error")
    await sba_start(env, 2, 0x4000_00F0, write=True, data=5)
    await expect_err(7, "target_error")
    env.reg_t.error = None

    await sba_start(env, 2, 0x4000_00F0)
    await env.wait_sba()
    await env.ral.sbcs.set(sberror=0, sbaccess=2, sbreadonaddr=1)
    poke(env, 0x4000_0010, 0x1234)
    await env.ral.sbaddress0.set(0x8000_0003)
    await env.ral.sbcs.expect(sberror=3)
    n = len(env.xbar.grants)
    await env.ral.sbaddress0.set(0x4000_0010)
    await env.ral.sbdata0.set(9)
    await env.clocks(100)
    assert len(env.xbar.grants) == n, "an access started with sberror set"
    cover_sba_mode("error_blocks")
    await env.ral.sbcs.set(sberror=1, sbaccess=2)
    await env.ral.sbcs.expect(sberror=2)
    await env.ral.sbcs.set(sberror=2, sbaccess=2)
    await env.ral.sbcs.expect(sberror=0)

    env.harts.sys_hold = 100
    await env.ctl(ndmreset=1)
    await sba_start(env, 2, 0x4000_0010)
    await expect_err(7, "sys_reset_start")
    await env.ctl(ndmreset=0)
    await env.ral.dmstatus.wait_for(ndmresetpending=0)
    env.reg_t.latency = 100
    await sba_start(env, 2, 0x4000_0010)
    await env.ctl(ndmreset=1)
    await expect_err(7, "sys_reset_during")
    await env.ctl(ndmreset=0)
    await env.ral.dmstatus.wait_for(ndmresetpending=0)
    await env.clocks(150)
    env.reg_t.latency = 2
    await sba_start(env, 2, 0x4000_0010)
    await env.wait_sba()
    await env.ral.sbcs.expect(sberror=0)
    assert int(await env.ral.sbdata0.get()) == 0x1234


@block_test
async def test_sba_busyerror(dut):
    """A write of sbaddress0 or sbdata0, or a read of sbdata0, while sbbusy
    = 1 sets sbbusyerror and has no effect; no access starts until it is
    cleared. The TRM recovery: wait for sbbusy = 0, clear sbbusyerror and
    read sbdata0 again for the word the early read missed."""
    env = await start(dut)
    poke(env, 0x8000_0000, 0x1111_1111)
    poke(env, 0x8000_0004, 0x2222_2222)
    env.mem_t.latency = 80
    await sba_start(env, 2, 0x8000_0000, sbreadondata=1, sbautoincrement=1)
    await env.ral.sbaddress0.set(0x8000_0100)
    await env.ral.sbcs.expect(sbbusyerror=1, sbbusy=1)
    cover_sberr("busyerror_addr")
    await env.wait_sba()
    await env.ral.sbaddress0.expect(0x8000_0004)
    await env.ral.sbcs.set(sbbusyerror=1, sbaccess=2, sbreadondata=1, sbautoincrement=1)
    assert int(await env.ral.sbdata0.get()) == 0x1111_1111
    v = await env.ral.sbdata0.get()
    await env.ral.sbcs.expect(sbbusyerror=1)
    cover_sberr("busyerror_data_read")
    await env.wait_sba()
    await env.ral.sbcs.set(sbbusyerror=1, sbaccess=2)
    await env.ral.sbcs.expect(sbbusyerror=0)
    assert int(await env.ral.sbdata0.get()) == 0x2222_2222, f"{int(v):#x}"
    await env.ral.sbcs.set(sbaccess=2)
    await env.ral.sbaddress0.set(0x8000_0010)
    await env.ral.sbdata0.set(0xAAAA)
    await env.ral.sbdata0.set(0xBBBB)
    await env.ral.sbcs.expect(sbbusyerror=1)
    cover_sberr("busyerror_data_write")
    await env.wait_sba()
    assert peek(env, 0x8000_0010) == 0xAAAA
    n = len(env.xbar.grants)
    await env.ral.sbdata0.set(0xCCCC)
    await env.clocks(200)
    assert len(env.xbar.grants) == n and peek(env, 0x8000_0010) == 0xAAAA
    await env.ral.sbcs.set(sbbusyerror=1, sbaccess=2)
    await env.ral.sbdata0.set(0xCCCC)
    await env.wait_sba()
    assert peek(env, 0x8000_0010) == 0xCCCC
