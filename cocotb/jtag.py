# SPDX-FileCopyrightText: © 2026 XXX Authors
# SPDX-License-Identifier: Apache-2.0

"""JTAG and cJTAG bit-bang drivers, RISC-V DMI access and debug operations for the
chip's TAP (src/jtag/jtag_tap.sv, src/debug/dbg_dtm.sv, dbg_dm.sv)."""

from cocotb.handle import Force, Release
from cocotb.triggers import Timer

IR_IDCODE = 0x01
IR_DTMCS = 0x10
IR_DMI = 0x11

DATA0, DATA1 = 0x04, 0x05
DMCONTROL, DMSTATUS, HARTINFO = 0x10, 0x11, 0x12
ABSTRACTCS, COMMAND, ABSTRACTAUTO = 0x16, 0x17, 0x18
SBCS, SBADDRESS0, SBDATA0, HALTSUM0 = 0x38, 0x39, 0x3C, 0x40
SB_BUSYERROR, SB_BUSY, SB_READONADDR = 1 << 22, 1 << 21, 1 << 20
SB_AUTOINCREMENT, SB_READONDATA, SB_ERROR = 1 << 16, 1 << 15, 7 << 12
SB_SIZE = {1: 0 << 17, 2: 1 << 17, 4: 2 << 17}
SBERROR_NAMES = {0: "none", 1: "timeout", 2: "bad address", 3: "alignment",
                 4: "size", 7: "other"}

GPR = 0x1000
DCSR, DPC = 0x7B0, 0x7B1
TSELECT, TDATA1, TDATA2, TINFO, TCONTROL = 0x7A0, 0x7A1, 0x7A2, 0x7A4, 0x7A5
MISA, MHARTID = 0x301, 0xF14
MSCRATCH, MTVEC, MEPC, MTVAL = 0x340, 0x305, 0x341, 0x343

CMDERR_NAMES = {0: "none", 1: "busy", 2: "not supported", 3: "exception",
                4: "halt/resume", 5: "bus", 7: "other"}


class DebugError(Exception):
    pass


class Jtag:
    """Bit-bang JTAG on four pads of a packed inout"""

    def __init__(self, dut, pads, tck, tms, tdi, tdo, set_bit, get_bit, period_ns=100):
        self.dut = dut
        self.pads = pads
        self.tck, self.tms, self.tdi, self.tdo = tck, tms, tdi, tdo
        self.set_bit = set_bit
        self.get_bit = get_bit
        self.half = period_ns / 2

    async def start(self):
        self.set_bit(self.pads, self.tck, value=0)
        self.set_bit(self.pads, self.tms, value=1)
        self.set_bit(self.pads, self.tdi, value=0)
        await Timer(self.half, "ns")

    async def clock(self, tms, tdi=0):
        """One TCK cycle; returns TDO sampled before the rising edge"""
        self.set_bit(self.pads, self.tms, value=tms)
        self.set_bit(self.pads, self.tdi, value=tdi)
        await Timer(self.half, "ns")
        tdo = str(self.get_bit(self.pads, self.tdo))
        self.set_bit(self.pads, self.tck, value=1)
        await Timer(self.half, "ns")
        self.set_bit(self.pads, self.tck, value=0)
        return 1 if tdo == "1" else 0

    async def reset(self):
        """Test-Logic-Reset, then Run-Test/Idle"""
        for _ in range(6):
            await self.clock(1)
        await self.clock(0)

    async def idle(self, n):
        for _ in range(n):
            await self.clock(0)

    async def _shift(self, value, n):
        out = 0
        for i in range(n):
            last = i == n - 1
            bit = await self.clock(1 if last else 0, (value >> i) & 1)
            out |= bit << i
        await self.clock(1)
        await self.clock(0)
        return out

    async def shift_ir(self, ir, n=5):
        """From Run-Test/Idle"""
        await self.clock(1)
        await self.clock(1)
        await self.clock(0)
        await self.clock(0)
        return await self._shift(ir, n)

    async def shift_dr(self, value, n):
        """From Run-Test/Idle; returns the captured value"""
        await self.clock(1)
        await self.clock(0)
        await self.clock(0)
        return await self._shift(value, n)


class TapJtag(Jtag):
    """Four-wire JTAG straight into the TAP, behind the cJTAG bridge: forces
    the bridge's outputs (chip_core jtag_tck/tms/tdi/trst_n) and reads the
    TAP's jtag_tdo. A third of the simulated time of the bridge's OScan1
    bits, for tests of what is behind the TAP; test_cjtag covers the
    bridge. RTL simulation only (internal nets)."""

    def __init__(self, core, period_ns=100):
        self.core = core
        self.half = period_ns / 2

    async def start(self):
        c = self.core
        c.jtag_tck.value = Force(0)
        c.jtag_tms.value = Force(1)
        c.jtag_tdi.value = Force(0)
        await Timer(self.half, "ns")

    def release(self):
        """Back to the bridge. A released variable keeps the forced value
        until its driver changes, so copy the bridge's outputs back."""
        c = self.core
        for net, port in (("jtag_tck", "tck"), ("jtag_tms", "tms"),
                          ("jtag_tdi", "tdi"), ("jtag_trst_n", "trst_n")):
            getattr(c, net).value = Release()
            getattr(c, net).value = getattr(c.u_cjtag, port).value

    async def clock(self, tms, tdi=0):
        c = self.core
        c.jtag_tms.value = Force(tms)
        c.jtag_tdi.value = Force(tdi)
        await Timer(self.half, "ns")
        tdo = str(c.jtag_tdo.value)
        c.jtag_tck.value = Force(1)
        await Timer(self.half, "ns")
        c.jtag_tck.value = Force(0)
        return 1 if tdo == "1" else 0

    async def reset(self):
        """TAP out of reset (the bridge holds trst_n until it is online),
        Test-Logic-Reset, Run-Test/Idle"""
        self.core.jtag_trst_n.value = Force(1)
        await super().reset()


class CJtag(Jtag):
    """cJTAG (IEEE 1149.7 OScan1) host on two pads of a packed inout, in
    front of the chip's bridge (src/cjtag). One JTAG bit is three TCKC
    cycles: the host drives nTDI, then TMS, then releases TMSC and samples
    TDO from the chip. Activation is OpenOCD's (ftdi oscan1_mode): reset
    escape, three cycles, selection escape, the OScan1 activation code.
    Same interface as Jtag; period_ns is the TCKC period."""

    ESC_SEL, ESC_RST = 6, 8
    ACT_W, ACT_OSCAN1 = 12, 0b0000_1000_1100

    def __init__(self, dut, pads, tckc, tmsc, set_bit, get_bit, period_ns=100):
        self.dut = dut
        self.pads = pads
        self.tckc, self.tmsc = tckc, tmsc
        self.set_bit = set_bit
        self.get_bit = get_bit
        self.half = period_ns / 2

    def _drive(self, v):
        self.set_bit(self.pads, self.tmsc, value="z" if v is None else v)

    async def start(self):
        self.set_bit(self.pads, self.tckc, value=0)
        self._drive(1)
        await Timer(self.half, "ns")

    async def cycle(self, v):
        """One TCKC cycle with TMSC = v (None: released); returns TMSC
        sampled before the rising edge"""
        self._drive(v)
        await Timer(self.half, "ns")
        tmsc = str(self.get_bit(self.pads, self.tmsc))
        self.set_bit(self.pads, self.tckc, value=1)
        await Timer(self.half, "ns")
        self.set_bit(self.pads, self.tckc, value=0)
        return tmsc

    async def escape(self, edges, v=0):
        """TMSC edges while TCKC is high"""
        q = self.half / 4
        self._drive(v)
        await Timer(self.half, "ns")
        self.set_bit(self.pads, self.tckc, value=1)
        await Timer(q, "ns")
        for _ in range(edges):
            v ^= 1
            self._drive(v)
            await Timer(q, "ns")
        await Timer(q, "ns")
        self.set_bit(self.pads, self.tckc, value=0)

    async def activate(self):
        await self.escape(self.ESC_RST)
        for _ in range(3):
            await self.cycle(0)
        await self.escape(self.ESC_SEL)
        for i in range(self.ACT_W):
            await self.cycle((self.ACT_OSCAN1 >> i) & 1)

    async def clock(self, tms, tdi=0):
        """One JTAG bit; returns TDO"""
        await self.cycle(tdi ^ 1)
        await self.cycle(tms)
        tdo = await self.cycle(None)
        return 1 if tdo == "1" else 0

    async def reset(self):
        """Activation, then Test-Logic-Reset and Run-Test/Idle"""
        await self.activate()
        for _ in range(6):
            await self.clock(1)
        await self.clock(0)


class Dmi:
    """DMI accesses through the DTM, with busy retry"""

    def __init__(self, jtag, idle=4):
        self.jtag = jtag
        self.idle = idle
        self.ir = None
        self.busy_retries = 0

    async def _select(self, ir):
        if self.ir != ir:
            await self.jtag.shift_ir(ir)
            self.ir = ir

    async def dtmcs(self, write=0):
        await self._select(IR_DTMCS)
        return await self.jtag.shift_dr(write, 32)

    async def _scan(self, addr, data, op):
        await self._select(IR_DMI)
        r = await self.jtag.shift_dr((addr << 34) | ((data & 0xFFFFFFFF) << 2) | op, 41)
        await self.jtag.idle(self.idle)
        return (r >> 2) & 0xFFFFFFFF, r & 3

    async def access(self, addr, data, op):
        for _ in range(20):
            _, status = await self._scan(addr, data, op)
            if status == 3:
                raise DebugError("DMI busy before the request")
            rdata, status = await self._scan(addr, 0, 0)
            if status == 0:
                return rdata
            if status == 3:
                self.busy_retries += 1
                await self.dtmcs(1 << 16)
                self.idle += 2
                continue
            raise DebugError(f"DMI op failed (status {status})")
        raise DebugError("DMI stays busy")

    async def read(self, addr):
        return await self.access(addr, 0, 1)

    async def write(self, addr, data):
        await self.access(addr, data, 2)


class Debugger:
    """RISC-V debug operations on one DM (RISC-V Debug Specification 1.0)"""

    def __init__(self, dmi):
        self.dmi = dmi
        self.hart = 0

    async def activate(self):
        await self.dmi.write(DMCONTROL, 0)
        await self.dmi.write(DMCONTROL, 1)

    def _ctl(self, **bits):
        v = 1 | (self.hart << 16)
        names = {"haltreq": 31, "resumereq": 30, "hartreset": 29, "ackhavereset": 28,
                 "setresethaltreq": 3, "clrresethaltreq": 2, "ndmreset": 1}
        for k, on in bits.items():
            if on:
                v |= 1 << names[k]
        return v

    async def select(self, hart):
        self.hart = hart
        await self.dmi.write(DMCONTROL, self._ctl())

    async def status(self):
        return await self.dmi.read(DMSTATUS)

    async def wait_status(self, bit, value=1, tries=200):
        for _ in range(tries):
            s = await self.status()
            if ((s >> bit) & 1) == value:
                return s
        raise DebugError(f"dmstatus bit {bit} never became {value} (0x{s:08x})")

    async def halt(self):
        await self.dmi.write(DMCONTROL, self._ctl(haltreq=1))
        await self.wait_status(9)
        await self.dmi.write(DMCONTROL, self._ctl())

    async def resume(self):
        await self.dmi.write(DMCONTROL, self._ctl(resumereq=1))
        await self.wait_status(17)
        await self.dmi.write(DMCONTROL, self._ctl())

    async def control(self, **bits):
        await self.dmi.write(DMCONTROL, self._ctl(**bits))

    async def command(self, cmd):
        """Run an abstract command; returns cmderr (cleared)"""
        await self.dmi.write(COMMAND, cmd)
        for _ in range(200):
            cs = await self.dmi.read(ABSTRACTCS)
            if not (cs >> 12) & 1:
                break
        else:
            raise DebugError("abstract command stays busy")
        err = (cs >> 8) & 7
        if err:
            await self.dmi.write(ABSTRACTCS, 7 << 8)
        return err

    async def read_reg(self, regno):
        err = await self.command((2 << 20) | (1 << 17) | regno)
        if err:
            raise DebugError(f"read reg 0x{regno:x}: cmderr {CMDERR_NAMES.get(err, err)}")
        return await self.dmi.read(DATA0)

    async def write_reg(self, regno, value):
        await self.dmi.write(DATA0, value)
        err = await self.command((2 << 20) | (1 << 17) | (1 << 16) | regno)
        if err:
            raise DebugError(f"write reg 0x{regno:x}: cmderr {CMDERR_NAMES.get(err, err)}")

    async def read_mem(self, addr, size=4):
        await self.dmi.write(DATA1, addr)
        err = await self.command((2 << 24) | ({1: 0, 2: 1, 4: 2}[size] << 20))
        if err:
            raise DebugError(f"read mem 0x{addr:x}: cmderr {CMDERR_NAMES.get(err, err)}")
        return await self.dmi.read(DATA0)

    async def write_mem(self, addr, value, size=4):
        await self.dmi.write(DATA1, addr)
        await self.dmi.write(DATA0, value)
        err = await self.command((2 << 24) | ({1: 0, 2: 1, 4: 2}[size] << 20) | (1 << 16))
        if err:
            raise DebugError(f"write mem 0x{addr:x}: cmderr {CMDERR_NAMES.get(err, err)}")


class SbaError(DebugError):
    def __init__(self, err, what):
        super().__init__(f"{what}: sberror {SBERROR_NAMES.get(err, err)}")
        self.err = err


async def sba_wait(dbg, tries=200):
    """Wait for sbbusy to clear; returns sbcs"""
    for _ in range(tries):
        cs = await dbg.dmi.read(SBCS)
        if not cs & SB_BUSY:
            return cs
    raise DebugError("sbbusy stays set")


async def sba_check(dbg, what):
    cs = await sba_wait(dbg)
    err = (cs >> 12) & 7
    if err or cs & SB_BUSYERROR:
        await dbg.dmi.write(SBCS, SB_BUSYERROR | SB_ERROR)
        raise SbaError(err, what)
    return cs


async def sba_read(dbg, addr, size=4):
    await dbg.dmi.write(SBCS, SB_SIZE[size] | SB_READONADDR)
    await dbg.dmi.write(SBADDRESS0, addr)
    await sba_check(dbg, f"SBA read 0x{addr:08x}")
    v = await dbg.dmi.read(SBDATA0)
    return v & ((1 << (8 * size)) - 1)


async def sba_write(dbg, addr, value, size=4):
    await dbg.dmi.write(SBCS, SB_SIZE[size])
    await dbg.dmi.write(SBADDRESS0, addr)
    await dbg.dmi.write(SBDATA0, value)
    await sba_check(dbg, f"SBA write 0x{addr:08x}")


async def sba_read_block(dbg, addr, n):
    """n words from addr: sbautoincrement and sbreadondata"""
    await dbg.dmi.write(SBCS, SB_SIZE[4] | SB_READONADDR | SB_READONDATA | SB_AUTOINCREMENT)
    await dbg.dmi.write(SBADDRESS0, addr)
    out = []
    for k in range(n):
        await sba_check(dbg, f"SBA block read 0x{addr + 4 * k:08x}")
        if k == n - 1:
            await dbg.dmi.write(SBCS, SB_SIZE[4])
        out.append(await dbg.dmi.read(SBDATA0))
    return out


async def sba_write_block(dbg, addr, words):
    await dbg.dmi.write(SBCS, SB_SIZE[4] | SB_AUTOINCREMENT)
    await dbg.dmi.write(SBADDRESS0, addr)
    for k, w in enumerate(words):
        await dbg.dmi.write(SBDATA0, w)
        await sba_check(dbg, f"SBA block write 0x{addr + 4 * k:08x}")


PROGBUF0, PROGBUF1 = 0x20, 0x21
EBREAK = 0x00100073
S0, S1 = GPR + 8, GPR + 9


def load(rd, rs1, imm=0, f3=2):
    return ((imm & 0xFFF) << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | 0x03


def store(rs2, rs1, imm=0, f3=2):
    return (((imm >> 5) & 0x7F) << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12) | ((imm & 0x1F) << 7) | 0x23


def lw(rd, rs1, imm=0):
    return load(rd, rs1, imm, 2)


def sw(rs2, rs1, imm=0):
    return store(rs2, rs1, imm, 2)


def csrr(rd, csr):
    return (csr << 20) | (2 << 12) | (rd << 7) | 0x73


async def run_progbuf(dbg, *words):
    """Execute up to two words; returns cmderr"""
    words = list(words) + [EBREAK] * (2 - len(words))
    await dbg.dmi.write(PROGBUF0, words[0])
    await dbg.dmi.write(PROGBUF1, words[1])
    return await dbg.command((2 << 20) | (1 << 18))


async def with_saved(dbg, regs, fn):
    saved = [await dbg.read_reg(r) for r in regs]
    try:
        return await fn()
    finally:
        for r, v in zip(regs, saved):
            await dbg.write_reg(r, v)


async def read_mem_pb(dbg, addr, size=4):
    """Read through the hart's own load (any address)"""
    async def go():
        await dbg.write_reg(S0, addr)
        err = await run_progbuf(dbg, load(9, 8, 0, {1: 4, 2: 5, 4: 2}[size]))
        if err:
            raise DebugError(f"progbuf lw 0x{addr:x}: cmderr {CMDERR_NAMES.get(err, err)}")
        return await dbg.read_reg(S1)
    return await with_saved(dbg, (S0, S1), go)


async def write_mem_pb(dbg, addr, value, size=4):
    async def go():
        await dbg.write_reg(S0, addr)
        await dbg.write_reg(S1, value)
        err = await run_progbuf(dbg, store(9, 8, 0, {1: 0, 2: 1, 4: 2}[size]))
        if err:
            raise DebugError(f"progbuf sw 0x{addr:x}: cmderr {CMDERR_NAMES.get(err, err)}")
    await with_saved(dbg, (S0, S1), go)


async def read_csr_pb(dbg, csr):
    async def go():
        err = await run_progbuf(dbg, csrr(8, csr))
        if err:
            raise DebugError(f"progbuf csrr 0x{csr:x}: cmderr {CMDERR_NAMES.get(err, err)}")
        return await dbg.read_reg(S0)
    return await with_saved(dbg, (S0,), go)
