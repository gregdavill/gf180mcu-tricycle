"""JTAG / IEEE 1500 host driver for the SRAM and ROM MBIST harnesses.

Register layouts mirror rtl/mbist_pkg.sv, rtl/mbist_r1w.sv (Wrapper) and
rtl/mbist_rom.sv (RomWrapper). Both kinds of wrapper sit on one Chain.
"""

import re
from dataclasses import dataclass

from cocotb.triggers import Timer

IR_W = 5
I_IDCODE = 0b00001
I_MBIST_WIR = 0b01000
I_MBIST_WDR = 0b01001
I_MBIST_CLK = 0b01010
I_BYPASS = 0b11111

WIR_W = 3
WS_BYPASS, MB_CTRL, MB_STATUS, MB_INFO, MB_EXP = range(5)

CTRL_W = 13
CHK_P1, CHK_P2, CHK_BOTH = 1, 2, 3
ALG_MARCH_CM, ALG_MARCH_SS, ALG_WRITE, ALG_READ = range(4)

STAT_FIXED = 11
INFO_W = 20

ELEM_W = 16
MAX_OPS = 6
OPS = {"r0": 0b00, "r1": 0b01, "w0": 0b10, "w1": 0b11}

MARCH_CM = "B(w0); U(r0,w1); U(r1,w0); D(r0,w1); D(r1,w0); B(r0)"
MARCH_SS = ("B(w0); U(r0,r0,w0,r0,w1); U(r1,r1,w1,r1,w0); "
            "D(r0,r0,w0,r0,w1); D(r1,r1,w1,r1,w0); B(r0)")
ALGS = {ALG_MARCH_CM: MARCH_CM, ALG_MARCH_SS: MARCH_SS,
        ALG_WRITE: "B(w0)", ALG_READ: "B(r0)"}


def assemble(src: str) -> list[int]:
    """March notation -> element words. U up, D down, B either (runs up)."""
    words = []
    for e in (e.strip() for e in src.split(";") if e.strip()):
        m = re.fullmatch(r"([UDB])\s*\(([^)]*)\)", e)
        assert m, f"bad march element {e!r}"
        ops = [o.strip() for o in m.group(2).split(",")]
        assert 1 <= len(ops) <= MAX_OPS
        w = (1 << 15 if m.group(1) == "D" else 0) | (len(ops) << 12)
        for k, o in enumerate(ops):
            w |= OPS[o] << (2 * k)
        words.append(w)
    return words


def clog2(n: int) -> int:
    return (n - 1).bit_length()


@dataclass
class Status:
    done: int
    busy: int
    fail: int
    halted: int
    clk_ready: int
    elem: int
    op: int
    addr: int
    fail_bits: int


class Wrapper:
    """Register geometry of one mbist_r1w instance."""

    def __init__(self, depth: int, width: int, inst_id: int):
        self.depth, self.width, self.inst_id = depth, width, inst_id
        self.aw = clog2(depth)

    def length(self, instr: int) -> int:
        return {MB_CTRL: CTRL_W, MB_STATUS: STAT_FIXED + self.aw + self.width,
                MB_INFO: INFO_W}.get(instr, 1)

    @staticmethod
    def ctrl(en=1, start=0, resume=0, sof=0, chk=CHK_BOTH, alg=ALG_MARCH_CM,
             bg_sel=0, bg_col=0, bg_row=0) -> int:
        return (en | start << 1 | resume << 2 | sof << 3 | chk << 4 | alg << 6
                | bg_sel << 8 | bg_col << 11 | bg_row << 12)

    def status(self, v: int) -> Status:
        f = lambda lsb, n: (v >> lsb) & ((1 << n) - 1)  # noqa: E731
        return Status(done=f(0, 1), busy=f(1, 1), fail=f(2, 1), halted=f(3, 1),
                      clk_ready=f(4, 1), elem=f(5, 3), op=f(8, 3),
                      addr=f(11, self.aw), fail_bits=f(11 + self.aw, self.width))

    def info(self) -> int:
        return self.width | self.aw << 8 | self.inst_id << 12


class Jtag:
    def __init__(self, dut, period_ns: int = 100):
        self.dut = dut
        self.half = period_ns / 2
        self.ir = None
        self.ticks = 0

    async def tick(self, tms: int, tdi: int = 0):
        """One TCK cycle; returns TDO as sampled before the rising edge
        (it may be X outside the Shift states)."""
        d = self.dut
        d.tms.value = tms
        d.tdi.value = tdi
        await Timer(self.half, unit="ns")
        tdo = d.tdo.value
        d.tck.value = 1
        await Timer(self.half, unit="ns")
        d.tck.value = 0
        self.ticks += 1
        return tdo

    async def reset(self):
        d = self.dut
        d.tck.value = 0
        d.trst_n.value = 0
        await Timer(3 * self.half, unit="ns")
        d.trst_n.value = 1
        for _ in range(5):
            await self.tick(1)
        await self.tick(0)
        self.ir = I_IDCODE

    async def idle(self, n: int):
        for _ in range(n):
            await self.tick(0)

    async def _shift(self, value: int, n: int) -> int:
        out = 0
        for i in range(n):
            out |= int(await self.tick(1 if i == n - 1 else 0, (value >> i) & 1)) << i
        await self.tick(1)
        await self.tick(0)
        return out

    async def shift_ir(self, value: int) -> int:
        for tms in (1, 1, 0, 0):
            await self.tick(tms)
        self.ir = value
        return await self._shift(value, IR_W)

    async def shift_dr(self, value: int, n: int) -> int:
        for tms in (1, 0, 0):
            await self.tick(tms)
        return await self._shift(value, n)

    async def set_tck_clock(self, on: int):
        """MBIST_CLK: run the MBIST clock roots from TCK."""
        await self.shift_ir(I_MBIST_CLK)
        await self.shift_dr(on, 1)
        await self.idle(8)


class Chain:
    """IEEE 1500 chain, wrappers[0] nearest TDI (its bits shift in last)."""

    def __init__(self, jtag: Jtag, wrappers: list[Wrapper]):
        self.jtag = jtag
        self.wrappers = wrappers
        self.wir = [WS_BYPASS] * len(wrappers)

    async def _scan(self, ir: int, lengths: list[int], values: list[int]) -> list[int]:
        if self.jtag.ir != ir:
            await self.jtag.shift_ir(ir)
        offs, pos = [0] * len(lengths), 0
        for k in reversed(range(len(lengths))):
            offs[k] = pos
            pos += lengths[k]
        vec = sum((values[k] & ((1 << lengths[k]) - 1)) << offs[k] for k in range(len(lengths)))
        out = await self.jtag.shift_dr(vec, pos)
        return [(out >> offs[k]) & ((1 << lengths[k]) - 1) for k in range(len(lengths))]

    async def set_wir(self, instrs: list[int]) -> list[int]:
        """Load every WIR; returns the captured {ready, 0, 1} values."""
        cap = await self._scan(I_MBIST_WIR, [WIR_W] * len(instrs), instrs)
        self.wir = list(instrs)
        return cap

    async def poll(self) -> list[int]:
        return await self.set_wir(self.wir)

    async def wdr(self, values: list[int]) -> list[int]:
        lengths = [w.length(i) for w, i in zip(self.wrappers, self.wir)]
        return await self._scan(I_MBIST_WDR, lengths, values)

    async def access_reg(self, instr: int, values: list) -> list:
        """One value per wrapper (None: that wrapper is bypassed)."""
        instrs = [WS_BYPASS if v is None else instr for v in values]
        if instrs != self.wir:
            await self.set_wir(instrs)
        out = await self.wdr([0 if v is None else v for v in values])
        return [None if v is None else o for v, o in zip(values, out)]

    async def write_ctrl(self, ctrls: list):
        return await self.access_reg(MB_CTRL, ctrls)

    async def read_status(self, sel: list[bool]) -> list:
        out = await self.access_reg(MB_STATUS, [0 if s else None for s in sel])
        return [None if o is None else w.status(o) for w, o in zip(self.wrappers, out)]

    async def wait_ready(self, sel: list[bool], step: int = 32, timeout: int = 200000) -> int:
        """Poll the WIR capture until every selected wrapper is done or
        halted. Returns the TCK cycles spent."""
        t0 = self.jtag.ticks
        while True:
            cap = await self.poll()
            if all((c >> 2) & 1 for c, s in zip(cap, sel) if s):
                return self.jtag.ticks - t0
            assert self.jtag.ticks - t0 < timeout, f"MBIST not ready: {cap}"
            await self.jtag.idle(step)


SIG_W = 32
SIG_POLY = 0x04C1_1DB7
SIG_SEED = 0xFFFF_FFFF
RSTAT_FIXED = 3


def misr_step(sig: int, d: int, k: int = SIG_W, poly: int = SIG_POLY) -> int:
    """One MISR clock: shift with feedback, data into the low bits."""
    msb = (sig >> (k - 1)) & 1
    return ((sig << 1) & ((1 << k) - 1)) ^ (poly if msb else 0) ^ d


def hash32(x: int) -> int:
    m = 0xFFFF_FFFF
    h = ((x + 1) * 0x9E37_79B1) & m
    h ^= h >> 15
    h = (h * 0x85EB_CA6B) & m
    h ^= h >> 13
    return h


def rom_word(a: int, width: int) -> int:
    """Default content of models/rom_sync.sv (INIT_FILE empty)."""
    w = 0
    for j in range((width + 31) // 32):
        w |= hash32((a + j * 0x10000) & 0xFFFF_FFFF) << (32 * j)
    return w & ((1 << width) - 1)


def read_hex(fn: str) -> list[int]:
    """$readmemh subset: one hex word per line, // comments."""
    return [int(t, 16) for ln in open(fn) for t in ln.split("//")[0].split()]


@dataclass
class RomStatus:
    done: int
    busy: int
    fail: int
    sig: int


class RomWrapper:
    """Register geometry of one mbist_rom instance, plus the golden image
    the host uses to compute expected signatures."""

    def __init__(self, depth: int, width: int, inst_id: int, image: list[int],
                 sig_w: int = SIG_W, poly: int = SIG_POLY, seed: int = SIG_SEED):
        self.depth, self.width, self.inst_id = depth, width, inst_id
        self.aw = clog2(depth)
        self.image = image
        self.sig_w, self.poly, self.seed = sig_w, poly, seed
        self.ctrl_w = 3 + 2 * self.aw

    def length(self, instr: int) -> int:
        return {MB_CTRL: self.ctrl_w, MB_STATUS: RSTAT_FIXED + self.sig_w,
                MB_INFO: INFO_W, MB_EXP: self.sig_w}.get(instr, 1)

    def ctrl(self, en=1, start=0, ud=1, lo=0, hi=None) -> int:
        hi = self.depth - 1 if hi is None else hi
        return en | start << 1 | ud << 2 | lo << 3 | hi << (3 + self.aw)

    def status(self, v: int) -> RomStatus:
        return RomStatus(done=v & 1, busy=(v >> 1) & 1, fail=(v >> 2) & 1,
                         sig=(v >> 3) & ((1 << self.sig_w) - 1))

    def info(self) -> int:
        return self.width | self.aw << 8 | self.inst_id << 12

    def signature(self, lo: int = 0, hi: int | None = None, ud: int = 1,
                  image: list[int] | None = None) -> int:
        """Expected signature of a run over [lo, hi]."""
        hi = self.depth - 1 if hi is None else hi
        image = self.image if image is None else image
        order = list(range(lo, hi + 1))
        if ud:
            order += order[::-1]
        s = self.seed
        for a in order:
            s = misr_step(s, image[a], self.sig_w, self.poly)
        return s

    def word(self, sig: int) -> int:
        """Data of a one-address run (lo = hi, ud = 0)."""
        return sig ^ misr_step(self.seed, 0, self.sig_w, self.poly)


class RomHost:
    """Runs and diagnoses one ROM harness on a chain; the other wrappers are
    bypassed. Counts runs and TCK cycles for the test-time figures."""

    def __init__(self, chain: Chain, idx: int):
        self.chain, self.idx = chain, idx
        self.w: RomWrapper = chain.wrappers[idx]
        self.runs = 0

    def _sel(self, v):
        return [v if k == self.idx else None for k in range(len(self.chain.wrappers))]

    async def run(self, lo: int = 0, hi: int | None = None, ud: int = 1) -> RomStatus:
        """START over [lo, hi], wait for READY, read MB_STATUS."""
        self.runs += 1
        await self.chain.write_ctrl(self._sel(self.w.ctrl(start=1, ud=ud, lo=lo, hi=hi)))
        await self.chain.wait_ready(self._sel(True), step=4)
        return (await self.chain.read_status(self._sel(True)))[self.idx]

    async def set_exp(self, sig: int):
        await self.chain.access_reg(MB_EXP, self._sel(sig))

    async def read_word(self, a: int) -> int:
        """Direct word read: a one-address run returns the data in SIG."""
        return self.w.word((await self.run(a, a, ud=0)).sig)

    async def locate(self) -> list[tuple[int, int]]:
        """Binary search over address ranges. Returns [(addr, failing bits)]
        for every word that reads wrong, in address order."""
        w = self.w
        words: dict[int, int] = {}

        async def bad(lo: int, hi: int) -> bool:
            if lo == hi:
                words[lo] = await self.read_word(lo)
                return words[lo] != w.image[lo]
            return (await self.run(lo, hi)).sig != w.signature(lo, hi)

        async def search(lo: int, hi: int):
            """[lo, hi] is known to contain at least one failing word."""
            if lo == hi:
                if lo not in words:
                    await bad(lo, lo)
                return
            mid = (lo + hi) // 2
            left = await bad(lo, mid)
            if left:
                await search(lo, mid)
            if not left or await bad(mid + 1, hi):
                await search(mid + 1, hi)

        if await bad(0, w.depth - 1):
            await search(0, w.depth - 1)
        return [(a, d ^ w.image[a]) for a, d in sorted(words.items()) if d != w.image[a]]
