# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

"""Models around the debug module (src/debug/dbg_dm.sv) for the block test:
the DTM side of the DMI toggle handshake (DmiBus, also the RAL's bus), the
harts behind the per-hart debug ports (Hart, after servile_dbg.sv: halt,
resume, reset, injected instructions, bit-serial CSRs, the register file
in the SRAM byte port) and the crossbar in front of the system bus
access master (Crossbar)."""

import random

import cocotb
from cocotb.triggers import FallingEdge, Lock

OP_NOP, OP_READ, OP_WRITE = 0, 1, 2
JALR_0 = 0x0000_0067
RESET_PC = 0x4000_0000
MEMSIZE = 512


def iv(sig):
    """A signal's value as an int, X and Z bits as 0."""
    v = sig.value
    if v.is_resolvable:
        return int(v)
    return int(str(v).lower().replace("x", "0").replace("z", "0"), 2)


class DmiBus:
    """The DTM side of the DMI: req_addr/req_data/req_op are set, then
    req_tgl toggles; the request is answered when ack_tgl equals req_tgl
    and rsp_data holds the read data. ral_read/ral_write take the RAL's
    byte addresses (DMI address x 4)."""

    def __init__(self, dut, clock, timeout=10_000):
        self.dut = dut
        self.clock = clock
        self.timeout = timeout
        self.lock = Lock()
        self.log = []
        self.tgl = 0
        dut.req_tgl.value = 0
        dut.req_addr.value = 0
        dut.req_data.value = 0
        dut.req_op.value = 0

    async def access(self, addr, data=0, op=OP_READ):
        async with self.lock:
            dut = self.dut
            await FallingEdge(self.clock)
            dut.req_addr.value = addr
            dut.req_data.value = data & 0xFFFF_FFFF
            dut.req_op.value = op
            await FallingEdge(self.clock)
            self.tgl ^= 1
            dut.req_tgl.value = self.tgl
            n = 0
            while iv(dut.ack_tgl) != self.tgl:
                await FallingEdge(self.clock)
                n += 1
                if n > self.timeout:
                    raise TimeoutError(f"no DMI acknowledge for {addr:#x}")
            rsp = iv(dut.rsp_data)
            self.log.append((op, addr, data, rsp, n))
            return rsp

    async def read(self, addr):
        return await self.access(addr, 0, OP_READ)

    async def write(self, addr, data):
        await self.access(addr, data, OP_WRITE)

    async def ral_read(self, addr, width, accesswidth):
        return await self.read(addr >> 2)

    async def ral_write(self, addr, width, accesswidth, data):
        await self.write(addr >> 2, data)


def sext(v, bits):
    return v - (1 << bits) if v >> (bits - 1) & 1 else v


def addi(rd, rs1, imm):
    return ((imm & 0xFFF) << 20) | (rs1 << 15) | (rd << 7) | 0x13


def jal(rd, off):
    o = off & 0x1FFFFF
    return (((o >> 20) & 1) << 31 | ((o >> 1) & 0x3FF) << 21 | ((o >> 11) & 1) << 20
            | ((o >> 12) & 0xFF) << 12 | rd << 7 | 0x6F)


ILLEGAL = 0x0000_0000
FENCE = 0x0FF0_000F
EBREAK = 0x0010_0073
C_EBREAK = 0x0000_9002
NOP = addi(0, 0, 0)

CSR_TSELECT, CSR_TDATA1, CSR_TDATA2, CSR_TINFO, CSR_TCONTROL, CSR_DCSR = 0, 1, 2, 4, 5, 8
RF_MSCRATCH, RF_MTVEC, RF_MEPC, RF_MTVAL = 32, 33, 34, 35


class Hart:
    """One hart as servile_dbg.sv presents it to the debug module. Its
    register file is in the SRAM model at the top: register slot s, byte b
    at address ~{0, s, b} (MEMSIZE - 1 - 4 s - b); slot 0 is x0's slot
    (the debug module's pc scratch). Runs by moving its pc on, halts a
    few clocks after haltreq, executes an injected word (one beat, or two
    half-word beats when pc[1] is set) and halts again."""

    CSR_RO = {CSR_TINFO: 0x0100_0040}
    CSR_MASK = {CSR_TSELECT: 0x1, CSR_TDATA1: 0xFFFF_FFFF, CSR_TDATA2: 0xFFFF_FFFF,
                CSR_TCONTROL: 0x88, CSR_DCSR: 0x0000_8004}
    DCSR_FIXED = 0x4000_0003

    def __init__(self, k):
        self.k = k
        self.mem = bytearray(random.randrange(256) for _ in range(MEMSIZE))
        self.mem[MEMSIZE - 4:] = bytes(4)
        self.pc = RESET_PC
        self.state = "run"
        self.held = False
        self.csr = {i: 0 for i in self.CSR_MASK}
        self.executed = []
        self.halt_delay = (1, 12)
        self.exec_clks = 4

    def reg(self, slot):
        return sum(self.mem[MEMSIZE - 1 - 4 * slot - b] << (8 * b) for b in range(4))

    def set_reg(self, slot, v):
        for b in range(4):
            self.mem[MEMSIZE - 1 - 4 * slot - b] = (v >> (8 * b)) & 0xFF

    def csr_read(self, i):
        if i in self.CSR_RO:
            return self.CSR_RO[i]
        if i == CSR_DCSR:
            return self.DCSR_FIXED | self.csr[i]
        return self.csr.get(i, 0)

    def csr_write(self, i, v):
        if i in self.CSR_MASK:
            self.csr[i] = v & self.CSR_MASK[i]

    def execute(self, insn, x0real):
        self.executed.append((self.pc, insn, x0real))
        op = insn & 0x7F
        if insn == JALR_0:
            self.pc = self.reg(0) if x0real else 0
        elif op == 0x13 and (insn >> 12) & 7 == 0:
            rd, rs1 = (insn >> 7) & 31, (insn >> 15) & 31
            v = (0 if rs1 == 0 else self.reg(rs1)) + sext(insn >> 20, 12)
            if rd:
                self.set_reg(rd, v & 0xFFFF_FFFF)
            self.pc += 4
        elif op == 0x6F:
            off = (((insn >> 31) & 1) << 20 | ((insn >> 12) & 0xFF) << 12
                   | ((insn >> 20) & 1) << 11 | ((insn >> 21) & 0x3FF) << 1)
            self.pc = (self.pc + sext(off, 21)) & 0xFFFF_FFFF
        elif insn == ILLEGAL:
            self.set_reg(RF_MEPC, self.pc)
            self.pc = self.reg(RF_MTVEC) & ~3
        else:
            self.pc += 4
        self.pc &= 0xFFFF_FFFF


class HartSystem:
    """The harts on the debug module's per-hart ports and their SRAM byte
    ports, driven at each falling clock edge from the debug module's
    outputs of the last rising edge. The system reset (sys_rst_n) follows
    ndmreset and is held sys_hold clocks longer."""

    def __init__(self, dut, clock, n=3):
        self.dut = dut
        self.clock = clock
        self.harts = [Hart(k) for k in range(n)]
        self.sys_hold = 20
        self.sys_cnt = 0
        self.csr_bits = []
        self.exec_pulses = []
        self.resumereqs = []
        self.events = []
        self._drive()
        dut.sys_rst_n.value = 1
        self.task = cocotb.start_soon(self._run())

    def _bits(self, sig):
        v = iv(sig)
        return [v >> k & 1 for k in range(len(self.harts))]

    def _drive(self):
        d = self.dut
        halted = in_reset = beat2 = 0
        for h in self.harts:
            halted |= (h.state == "halted") << h.k
            in_reset |= (h.state == "reset" or h.held) << h.k
            beat2 |= (h.state == "inj1") << h.k
            getattr(d, f"hart_pc_{h.k}").value = h.pc
        d.hart_halted.value = halted
        d.hart_in_reset.value = in_reset
        d.hart_inj_beat2.value = beat2

    async def _run(self):
        d = self.dut
        while True:
            await FallingEdge(self.clock)
            ndm = iv(d.ndmreset)
            if ndm:
                self.sys_cnt = self.sys_hold
            elif self.sys_cnt:
                self.sys_cnt -= 1
            sys_rst = ndm or self.sys_cnt > 0
            d.sys_rst_n.value = 0 if sys_rst else 1
            rst = self._bits(d.hart_reset)
            halt = self._bits(d.hart_haltreq)
            resume = self._bits(d.hart_resumereq)
            rhalt = self._bits(d.hart_resethaltreq)
            ex = self._bits(d.hart_exec)
            x0r = self._bits(d.hart_x0real)
            csr_req = self._bits(d.hart_csr_req)
            cm_sel = self._bits(d.cm_sel)
            cm_we = iv(d.cm_we)
            cm_adr = iv(d.cm_adr)
            cm_wdat = iv(d.cm_wdat)
            csr_we = iv(d.hart_csr_we)
            csr_addr = iv(d.hart_csr_addr)
            csr_pos = iv(d.hart_csr_pos)
            csr_wbit = iv(d.hart_csr_wbit)
            if iv(d.hart_dbg_rst):
                for h in self.harts:
                    h.csr[CSR_DCSR] = 0
            rbit = 0
            rdat = []
            for h in self.harts:
                k = h.k
                if resume[k]:
                    self.resumereqs.append((k, h.state))
                if ex[k]:
                    self.exec_pulses.append((k, h.state))
                if cm_sel[k]:
                    if cm_we:
                        h.mem[cm_adr] = cm_wdat
                    h.cm_rdat = h.mem[cm_adr]
                rdat.append(getattr(h, "cm_rdat", 0))
                if csr_req[k]:
                    self.csr_bits.append((k, csr_addr, csr_pos, csr_we))
                    if csr_we:
                        h._csr_shift = getattr(h, "_csr_shift", 0) & ~(1 << csr_pos)
                        h._csr_shift |= csr_wbit << csr_pos
                        if csr_pos == 31:
                            h.csr_write(csr_addr, h._csr_shift)
                            h._csr_shift = 0
                self._step(h, rst[k] or sys_rst, halt[k], resume[k], rhalt[k], ex[k], x0r[k])
            for h in self.harts:
                rbit |= (h.csr_read(csr_addr) >> csr_pos & 1) << h.k
            d.hart_csr_rbit.value = rbit
            for k, v in enumerate(rdat):
                getattr(d, f"cm_rdat_{k}").value = v
            self._drive()

    def _step(self, h, rst, halt, resume, rhalt, ex, x0r):
        if rst:
            if h.state != "reset":
                self.events.append((h.k, "reset"))
            h.state = "reset"
            h.pc = RESET_PC
            h.rhalt = rhalt
            return
        if h.held:
            return
        if h.state == "reset":
            h.state = "halted" if getattr(h, "rhalt", 0) else "run"
            h.cnt = 0
            return
        if h.state == "run":
            h.cnt = getattr(h, "cnt", 0) + 1
            if halt:
                h.wait = getattr(h, "wait", None)
                if h.wait is None:
                    h.wait = random.randint(*h.halt_delay)
                h.wait -= 1
                if h.wait <= 0:
                    h.wait = None
                    h.state = "halted"
                    return
            if h.cnt % 8 == 0:
                h.pc = (h.pc + 4) & 0xFFFF_FFFF
        elif h.state == "halted":
            if ex:
                h.state = "inj0"
                h.t = 0
            elif resume:
                h.state = "run"
                h.cnt = 0
        elif h.state == "inj0":
            h.t += 1
            if h.t == 2:
                h.beat1 = iv(self.dut.inj_rdt)
                if h.pc & 2:
                    h.state = "inj1"
                    h.t = 0
                else:
                    h.insn = h.beat1
                    h.state = "xrun"
                    h.t = 0
        elif h.state == "inj1":
            h.t += 1
            if h.t == 2:
                beat2 = iv(self.dut.inj_rdt)
                h.insn = (h.beat1 >> 16) | ((beat2 & 0xFFFF) << 16)
                h.split = (h.beat1, beat2)
                h.state = "xrun"
                h.t = 0
        elif h.state == "xrun":
            h.t += 1
            if h.t == h.exec_clks:
                h.execute(h.insn, x0r)
                h.state = "halted"


class IdxMem(dict):
    """Word store per crossbar window: the SbusTarget's word addresses are
    prefixed with the window index of the access in flight."""

    def __init__(self):
        super().__init__()
        self.idx = 0

    def get(self, key, default=None):
        return super().get((self.idx, key), default)

    def __getitem__(self, key):
        return super().__getitem__((self.idx, key))

    def __setitem__(self, key, value):
        super().__setitem__((self.idx, key), value)

    def __contains__(self, key):
        return super().__contains__((self.idx, key))


class Crossbar:
    """The crossbar arbiter for the system bus access master: m_req with
    m_mem/m_idx gets m_gnt after gnt_delay clocks if the window exists,
    else m_err (no target). The frame then goes to the register (aw 10)
    or the memory (aw 22) lanes, answered by an SbusTarget each."""

    def __init__(self, dut, clock, reg_target, mem_target, windows):
        self.dut = dut
        self.clock = clock
        self.reg = reg_target
        self.mem = mem_target
        self.windows = windows
        self.gnt_delay = 2
        self.grants = []
        dut.m_gnt.value = 0
        dut.m_err.value = 0
        self.task = cocotb.start_soon(self._run())

    async def _run(self):
        d = self.dut
        wait = 0
        while True:
            await FallingEdge(self.clock)
            d.m_gnt.value = 0
            d.m_err.value = 0
            if not iv(d.m_req):
                wait = 0
                continue
            mem, idx = iv(d.m_mem), iv(d.m_idx)
            if (mem, idx) not in self.windows:
                d.m_err.value = 1
                continue
            wait += 1
            if wait > self.gnt_delay:
                wait = 0
                (self.mem if mem else self.reg).mem.idx = idx
                self.grants.append((mem, idx))
                d.m_gnt.value = 1
