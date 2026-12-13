# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause
"""Cycle-accurate model of one PSM instance and a pad-level world to run it in
(src/psm/SPEC.md sections 5-10).

Time is counted in psm_clk cycles c; each cycle has two halves, h = 2c
(high phase, after the rising edge c) and h = 2c + 1 (low phase). An
output launched at an edge is visible during the half that follows it; a
sample taken at edge h sees the level of half h - 1 (the io_cell model
with zero pad delay; device models add their own delays in halves).

Decisions for cycle c (the step that occupies cycle c at the pads) use
state as of edge c and pin samples up to the rising edge c - 1, as the
hardware does with its half-cycle IMEM read (SPEC 5.1).
"""

from collections import deque
from dataclasses import dataclass, field

from . import isa

M32 = 0xFFFFFFFF


class SimError(Exception):
    pass


@dataclass
class Config:
    """Configuration registers (SPEC 11), as plain fields."""
    div: int = 1
    wrap_bot: int = 0
    wrap_top: int = 127
    start: int = 0
    jmp_pin: int = 0
    out_left: bool = False
    in_left: bool = False
    autopull: bool = False
    autopush: bool = False
    tx_nostall: bool = False
    rx_nostall: bool = False
    pull_thr: int = 32
    push_thr: int = 32
    in_dly: int = 0
    wide: int = 8
    out_base: int = 0
    out_count: int = 1
    in_base: int = 0
    set_base: int = 0
    set_count: int = 1
    rst_pin: int = 0
    rst_en: bool = False
    rst_pol: int = 1
    rst_push: bool = False
    rst_async: bool = False
    lane_pin: list = field(default_factory=lambda: [0, 0, 0, 0])
    lane_en: int = 0
    lane_idle: int = 0
    od: int = 0
    sync_bypass: int = 0

    @classmethod
    def for_program(cls, prog, lanes=None, **kw):
        """Wrap and WIDE from the program; lanes: {lane name: (pin, idle)}."""
        cfg = cls(wrap_bot=prog.wrap_bot, wrap_top=prog.wrap_top, **kw)
        if prog.wide:
            cfg.wide = prog.wide
        for name, (pin, idle) in (lanes or {}).items():
            n = prog.lanes[name]
            cfg.lane_pin[n] = pin
            cfg.lane_en |= 1 << n
            cfg.lane_idle |= idle << n
        return cfg


TX_UNDERRUN, RX_OVERRUN, PUSH_DROP, PULL_EMPTY, ILLEGAL = (1 << i for i in range(5))


def _bitrev32(v):
    return int(f"{v & M32:032b}"[::-1], 2)


def _bswap32(v):
    return int.from_bytes((v & M32).to_bytes(4, "little"), "big")


class _Ctx:
    """The instruction being executed."""

    def __init__(self, word, pc):
        self.word = word
        self.pc = pc
        self.op = isa.field(word, 31, 28)
        self.dly = isa.field(word, 27, 24)
        self.args = isa.field(word, 11, 0)
        self.steps_total = 1
        self.steps_done = 0
        self.done = False
        self.next_pc = None
        self.wait_armed = False
        self.irq_set = False

@dataclass
class _Sample:
    edge: int
    aux: int
    width: int
    xval: int


class Psm:
    def __init__(self, num_pins=16, imem_depth=128, fifo_depth=128, xy_width=16,
                 tx_lat=1, rx_lat=1, name="psm", fetch_ir=True):
        assert num_pins in (8, 16, 32)
        self.np = num_pins
        self.pmask = (1 << num_pins) - 1
        self.imem_depth = imem_depth
        self.fifo_depth = fifo_depth
        self.xmask = (1 << xy_width) - 1
        self.tx_lat, self.rx_lat = tx_lat, rx_lat
        self.name = name
        self.fetch_ir = fetch_ir
        self.cfg = Config()
        self.imem = [0] * imem_depth
        self.tx = deque()
        self.rx = deque()
        self.lv = []
        self.now = 0
        self.flags = 0
        self.irqf = 0
        self.en = False
        self.pin_r = self.pin_f = 0
        self.pindir = 0
        self.x = self.y = 0
        self.trace = []
        self.multi_push = 0
        self._reset_sm()

    def load(self, prog, cfg=None):
        words = prog.words if hasattr(prog, "words") else list(prog)
        if len(words) > self.imem_depth:
            raise SimError(f"{len(words)} words do not fit IMEM ({self.imem_depth})")
        self.imem = list(words) + [0] * (self.imem_depth - len(words))
        if cfg is not None:
            self.configure(cfg)

    def configure(self, cfg):
        if self.en:
            raise SimError("configuration is locked while EN = 1")
        if cfg.wide not in (8, 16, 32) or cfg.wide > self.np:
            raise SimError(f"WIDE {cfg.wide} not possible with {self.np} pins")
        self.cfg = cfg

    def enable(self, on=True):
        if on and not self.en:
            self._reset_sm()
        self.en = on

    def restart(self):
        self._reset_sm()

    def host_push(self, word):
        """TXF write. False if the TX FIFO is full (the bus would hold the ack)."""
        if len(self.tx) >= self.fifo_depth:
            return False
        self.tx.append((self.now + self.tx_lat, word & M32))
        return True

    def host_pop(self):
        """RXF read. None if nothing is visible yet (the bus would hold the ack)."""
        if self.rx and self.rx[0][0] <= self.now:
            return self.rx.popleft()[1]
        return None

    def host_rx_level(self):
        return sum(1 for t, _ in self.rx if t <= self.now)

    def exec_now(self, word):
        """EXEC while halted: run one instruction functionally (no timing)."""
        if self.en:
            raise SimError("exec_now is for a halted SM")
        ctx = _Ctx(word, self.pc)
        self.pushes = 0
        self._rxf0 = self._rx_full()
        self._begin(ctx)
        saved = self.pc
        self.cur = ctx
        self._start_step(self.now)
        jumps = ctx.op == isa.OP_JMP or (
            ctx.op == isa.OP_MOV and isa.field(word, 11, 9) == isa.MOV_DST["pc"])
        self.pc = ctx.next_pc if jumps else saved
        self.cur = None
        self.step_rem = 0
        self.bubble = False
        self.pin_r = self.pin_f

    def outputs(self, c):
        """Decide cycle c; returns (oe, rise, fall) pin masks for it."""
        self.now = c
        self._decide(c)
        self.trace.append((self.pc if self.cur is None else self.cur.pc, self.mode))
        return self._drive()

    def capture(self, c, lv_high, lv_low):
        """Pad levels during the two halves of cycle c."""
        if len(self.lv) != 2 * c:
            raise SimError("capture out of order")
        self.lv += [lv_high, lv_low]

    def _reset_sm(self):
        """Soft restart (SPEC 3.3)."""
        self.pc = self.cfg.start % self.imem_depth if hasattr(self, "cfg") else 0
        self.cur = None
        self.step_rem = 0
        self.pos = 0
        self.L = 1
        self.mode = "halt"
        self.osr, self.ocnt = 0, 32
        self.isr, self.icnt = 0, 0
        self.pending = []
        self.push_pending = None
        self.in_rst = False
        self.bubble = False
        cfg = getattr(self, "cfg", None)
        idle = cfg.lane_idle if cfg else 0
        self.lanes = [((idle >> i) & 1, (idle >> i) & 1) for i in range(4)]

    def _lvh(self, h):
        if h < 0:
            return 0
        if h >= len(self.lv):
            raise SimError(f"level of half {h} not known yet")
        return self.lv[h]

    def _sample_vec(self, edge):
        """Pins as sampled at a half-cycle edge. A synchronised pin is 1 clock
        late: the io_cell input flop is the first synchroniser stage."""
        byp = self.cfg.sync_bypass
        return (self._lvh(edge - 1) & byp) | (self._lvh(edge - 3) & ~byp & self.pmask)

    def _obs(self, c):
        """Pins as seen by the decision for cycle c (io_cell rising-edge flop at c - 1)."""
        return self._sample_vec(2 * (c - 1))

    def _seq(self, pc):
        if pc == self.cfg.wrap_top:
            return self.cfg.wrap_bot % self.imem_depth
        return (pc + 1) % self.imem_depth

    def _tx_empty(self, c):
        return not (self.tx and self.tx[0][0] <= c)

    def _rx_full(self):
        return len(self.rx) >= self.fifo_depth

    def _width(self, code):
        return (1, 2, 4, self.cfg.wide)[code]

    def _rst_asserted(self, c):
        p = self.cfg.rst_pin
        v = (self._lvh(2 * c - 1) if self.cfg.rst_async else self._obs(c)) >> p & 1
        return v == self.cfg.rst_pol

    def _decide(self, c):
        if not self.en:
            self.mode = "halt"
            return
        self.pushes = 0
        self._rxf0 = self._rx_full()
        if self.push_pending is not None and not self._rx_full():
            self._rx_push(self.push_pending, c)
            self.push_pending = None
        self._resolve_samples(c)
        if self.cfg.rst_en and self._rst_asserted(c):
            if not self.in_rst and self.cfg.rst_push and not self.cfg.rst_async \
                    and self.icnt and not self._rx_full():
                self._rx_push(self.isr, c)
            self._reset_sm()
            self.in_rst = True
            return
        self.in_rst = False
        if self.step_rem > 0:
            self.step_rem -= 1
            self.pos += 1
            self.mode = "run"
            return
        self.pin_r = self.pin_f
        if self.cur is not None and self.cur.done:
            self.pc = self.cur.next_pc
            self.cur = None
        if self.bubble:
            self.bubble = False
            self.mode = "stall"
            return
        if self.cur is None:
            ctx = _Ctx(self.imem[self.pc % self.imem_depth], self.pc)
            if ctx.op > isa.OP_IRQ:
                self.flags |= ILLEGAL
                self.en = False
                self.mode = "halt"
                return
            self._begin(ctx)
            self.cur = ctx
        if self._blocked(c):
            self.mode = "stall"
            return
        self._start_step(c)
        self.mode = "run"
        self.pos = 0
        self.step_rem = self.L - 1

    def _late(self, ctx):
        return ctx.op == isa.OP_WAIT and ctx.args >> 7 & 1

    def _begin(self, ctx):
        """Instruction start: side-set lanes take effect (WAIT late: when the
        condition is met), step count is fixed."""
        if not self._late(ctx):
            for lane, rf in isa.decode_side(ctx.word).items():
                self.lanes[lane] = rf
        if ctx.op == isa.OP_SHIFT:
            n = isa.field(ctx.args, 4, 0)
            ctx.steps_total = n if n else self.y + 1

    def _blocked(self, c):
        ctx, a = self.cur, self.cur.args
        if ctx.op == isa.OP_WAIT:
            return not self._wait_cond(ctx, c)
        if ctx.op == isa.OP_SHIFT:
            if self.push_pending is not None:
                return True
            if a >> 11 & 1 and self.cfg.autopull and self.ocnt >= self.cfg.pull_thr \
                    and self._tx_empty(c):
                self.flags |= TX_UNDERRUN
                return not self.cfg.tx_nostall
            return False
        if ctx.op == isa.OP_FIFO:
            pull, f_if, blk = a >> 11 & 1, a >> 10 & 1, a >> 9 & 1
            if not pull:
                if self.pending:
                    return True
                if f_if and self.icnt == 0:
                    return False
                return bool(blk and self._rx_full())
            if f_if and self.ocnt < self.cfg.pull_thr:
                return False
            return bool(blk and self._tx_empty(c))
        if ctx.op == isa.OP_MOV:
            uses_isr = isa.field(a, 6, 4) == isa.MOV_SRC["isr"] or \
                isa.field(a, 11, 9) == isa.MOV_DST["isr"]
            return bool(uses_isr and self.pending)
        if ctx.op == isa.OP_IRQ and isa.field(a, 11, 10) == isa.IRQ_WAIT:
            bit = 1 << isa.field(a, 2, 0)
            if not ctx.irq_set:
                self.irqf |= bit
                ctx.irq_set = True
            return bool(self.irqf & bit)
        return False

    def _wait_cond(self, ctx, c):
        a = ctx.args
        pol, src, idx = a >> 11 & 1, isa.field(a, 10, 9), isa.field(a, 4, 0)
        if src == isa.WAIT_IRQ:
            return (self.irqf >> (idx & 7) & 1) == pol
        v = self._obs(c) >> idx & 1
        if src == isa.WAIT_PIN:
            return v == pol
        if v != pol:
            ctx.wait_armed = True
            return False
        return ctx.wait_armed

    def _jmp_cond(self, cond, c):
        x, y = self.x, self.y
        if cond == 0:
            return True
        if cond == 1:
            return x == 0
        if cond == 2:
            self.x = (x - 1) & self.xmask
            return x != 0
        if cond == 3:
            return y == 0
        if cond == 4:
            self.y = (y - 1) & self.xmask
            return y != 0
        if cond == 5:
            return x != y
        if cond in (6, 7):
            v = self._obs(c - 1 if self.fetch_ir else c) >> self.cfg.jmp_pin & 1
            return v == (cond == 6)
        if cond == 8:
            return self.ocnt < self.cfg.pull_thr
        if cond == 9:
            return self._tx_empty(c)
        if cond == 10:
            return not self._tx_empty(c)
        if cond == 11:
            return self._rxf0 if self.fetch_ir else self._rx_full()
        self.flags |= ILLEGAL
        return False

    def _start_step(self, c):
        ctx, a, cfg = self.cur, self.cur.args, self.cfg
        op = ctx.op
        self.L = 1 + ctx.dly * cfg.div if op == isa.OP_WAIT else (1 + ctx.dly) * cfg.div
        next_pc = self._seq(ctx.pc)
        if op == isa.OP_JMP:
            if self._jmp_cond(isa.field(a, 11, 8), c):
                next_pc = isa.field(a, 6, 0) % self.imem_depth
        elif op == isa.OP_WAIT:
            if self._late(ctx):
                for lane, rf in isa.decode_side(ctx.word).items():
                    self.lanes[lane] = rf
            if isa.field(a, 10, 9) == isa.WAIT_IRQ and a >> 8 & 1:
                self.irqf &= ~(1 << (a & 7))
        elif op == isa.OP_SHIFT:
            self._shift_step(a, c)
            ctx.steps_done += 1
            if ctx.steps_done < ctx.steps_total:
                return
        elif op == isa.OP_FIFO:
            self._fifo(a, c)
        elif op == isa.OP_MOV:
            next_pc = self._mov(a, c, next_pc)
        elif op == isa.OP_SET:
            self._set(isa.field(a, 11, 10), isa.field(a, 9, 0))
        elif op == isa.OP_IRQ:
            mode, bit = isa.field(a, 11, 10), 1 << isa.field(a, 2, 0)
            if mode == isa.IRQ_SET:
                self.irqf |= bit
            elif mode == isa.IRQ_CLEAR:
                self.irqf &= ~bit
        ctx.done = True
        ctx.next_pc = next_pc

    def _write_pins(self, base, count, value, value_f=None, dirs=False):
        if value_f is None:
            value_f = value
        for i in range(count):
            p = (base + i) % self.np
            m = 1 << p
            if dirs:
                self.pindir = (self.pindir & ~m) | ((value >> i & 1) << p)
            else:
                self.pin_r = (self.pin_r & ~m) | ((value >> i & 1) << p)
                self.pin_f = (self.pin_f & ~m) | ((value_f >> i & 1) << p)

    def _set(self, dst, v):
        if dst == 0:
            self._write_pins(self.cfg.set_base, self.cfg.set_count, v)
        elif dst == 1:
            self._write_pins(self.cfg.set_base, self.cfg.set_count, v, dirs=True)
        elif dst == 2:
            self.x = v & self.xmask
        else:
            self.y = v & self.xmask

    def _out_bits(self, n):
        m = (1 << n) - 1
        if self.cfg.out_left:
            v = (self.osr >> (32 - n)) & m
            self.osr = (self.osr << n) & M32
        else:
            v = self.osr & m
            self.osr = self.osr >> n if n < 32 else 0
        self.ocnt = min(self.ocnt + n, 32)
        return v

    def _shift_step(self, a, c):
        cfg = self.cfg
        oe, ie, ddr = a >> 11 & 1, a >> 10 & 1, a >> 7 & 1
        w, aux = self._width(isa.field(a, 9, 8)), isa.field(a, 6, 5)
        if oe:
            if cfg.autopull and self.ocnt >= cfg.pull_thr:
                if self._tx_empty(c):
                    self.osr = 0
                else:
                    self.osr = self.tx.popleft()[1]
                self.ocnt = 0
            v0 = self._out_bits(w)
            v1 = self._out_bits(w) if ddr else v0
            if aux == isa.AUX_PINS:
                self._write_pins(cfg.out_base, w, v0, v1)
            elif aux == isa.AUX_PINDIRS:
                self._write_pins(cfg.out_base, w, v1, dirs=True)
            elif aux == isa.AUX_X:
                self.x = v1 & self.xmask
        if ie:
            mid = 2 * c + self.L + cfg.in_dly
            self.pending.append(_Sample(mid, aux, w, self.x))
            if ddr:
                self.pending.append(_Sample(mid + self.L, aux, w, self.x))

    def _resolve_samples(self, c):
        avail = 2 * (c - 1)
        while self.pending and self.pending[0].edge <= avail:
            s = self.pending.pop(0)
            m = (1 << s.width) - 1
            if s.aux == isa.AUX_PINS:
                vec = self._sample_vec(s.edge)
                b = self.cfg.in_base
                vec = ((vec >> b) | (vec << (self.np - b))) & self.pmask if b else vec
                v = vec & m
            elif s.aux == isa.AUX_X:
                v = s.xval & m
            else:
                v = 0
            if self.cfg.in_left:
                self.isr = ((self.isr << s.width) | v) & M32
            else:
                self.isr = (self.isr >> s.width) | (v << (32 - s.width)) \
                    if s.width < 32 else v
            self.icnt = min(self.icnt + s.width, 32)
            if self.cfg.autopush and self.icnt >= self.cfg.push_thr:
                word, self.isr, self.icnt = self.isr, 0, 0
                if not self._rx_full():
                    self._rx_push(word, c)
                elif self.cfg.rx_nostall or self.push_pending is not None:
                    self.flags |= RX_OVERRUN
                else:
                    self.flags |= RX_OVERRUN
                    self.push_pending = word
                    self.pushes = getattr(self, "pushes", 0) + 1
                    if self.pushes == 2:
                        self.multi_push += 1

    def _rx_push(self, word, c):
        self.pushes = getattr(self, "pushes", 0) + 1
        if self.pushes == 2:
            self.multi_push += 1
        self.rx.append((c + self.rx_lat, word & M32))

    def _fifo(self, a, c):
        pull, f_if = a >> 11 & 1, a >> 10 & 1
        if not pull:
            if f_if and self.icnt == 0:
                return
            if self._rx_full():
                self.flags |= PUSH_DROP
            else:
                self._rx_push(self.isr, c)
            self.isr, self.icnt = 0, 0
        else:
            if f_if and self.ocnt < self.cfg.pull_thr:
                return
            if self._tx_empty(c):
                self.osr = self.x
                self.flags |= PULL_EMPTY
            else:
                self.osr = self.tx.popleft()[1]
            self.ocnt = 0

    def _mov(self, a, c, next_pc):
        dst, mop, src = isa.field(a, 11, 9), isa.field(a, 8, 7), isa.field(a, 6, 4)
        if src == 0:
            vec, b = self._obs(c), self.cfg.in_base
            v = ((vec >> b) | (vec << (self.np - b))) & self.pmask if b else vec
        elif src == 1:
            v = self.x
        elif src == 2:
            v = self.y
        elif src == 3:
            v = 0
        elif src == 4:
            v = self.isr
        elif src == 5:
            v = self.osr
        elif src == 6:
            txl = sum(1 for t, _ in self.tx if t <= c)
            v = (min(len(self.rx), 255) << 8) | min(txl, 255)
        else:
            v = self.irqf
        if mop == isa.MOV_OP_INV:
            v = ~v & M32
        elif mop == isa.MOV_OP_REV:
            v = _bitrev32(v)
        elif mop == isa.MOV_OP_BSWAP:
            v = _bswap32(v)
        if dst == 0:
            self._write_pins(self.cfg.out_base, self.cfg.out_count, v)
        elif dst == 1:
            self._write_pins(self.cfg.out_base, self.cfg.out_count, v, dirs=True)
        elif dst == 2:
            self.x = v & self.xmask
        elif dst == 3:
            self.y = v & self.xmask
        elif dst == 4:
            self.isr, self.icnt = v & M32, 0
        elif dst == 5:
            self.osr, self.ocnt = v & M32, 0
        elif dst == 6:
            if self.fetch_ir and self.L == 1:
                self.bubble = True
            return v % self.imem_depth
        else:
            self.flags |= ILLEGAL
        return next_pc

    def _drive(self):
        cfg = self.cfg
        run = self.mode == "run"
        p2, L = 2 * self.pos, self.L
        if run:
            rise = self.pin_r if p2 < L else self.pin_f
            fall = self.pin_r if p2 + 1 < L else self.pin_f
        else:
            rise = fall = self.pin_f
        oe = self.pindir
        for i in range(4):
            if not cfg.lane_en >> i & 1:
                continue
            p = 1 << cfg.lane_pin[i]
            r, f = self.lanes[i]
            if run:
                lr, lf = (r if p2 < L else f), (r if p2 + 1 < L else f)
            elif r != f:
                lr = lf = cfg.lane_idle >> i & 1
            else:
                lr = lf = r
            rise = (rise & ~p) | (p if lr else 0)
            fall = (fall & ~p) | (p if lf else 0)
            oe |= p
        if cfg.od:
            oe = (oe & ~cfg.od) | (~rise & cfg.od)
            rise &= ~cfg.od
            fall &= ~cfg.od
        return oe & self.pmask, rise & self.pmask, fall & self.pmask


class World:
    """Nets, PSM instances and device models, stepped half a cycle at a time."""

    def __init__(self, strict=True):
        self.nets = {}
        self.levels = {}
        self.psms = []
        self.devices = []
        self.c = 0
        self.strict = strict
        self.contention = []

    def net(self, name, pull=None, wired_and=False, init=0):
        self.nets[name] = (pull, wired_and)
        self.levels[name] = []
        self._init = getattr(self, "_init", {})
        self._init[name] = init if pull is None else pull
        return name

    def attach(self, psm, pins):
        for n in pins.values():
            if n not in self.nets:
                self.net(n)
        self.psms.append((psm, dict(pins)))
        return psm

    def add(self, dev):
        self.devices.append(dev)
        return dev

    def level(self, net, h):
        lv = self.levels[net]
        if h < 0:
            return self._init[net]
        return lv[h]

    def run(self, cycles, until=None, hook=None):
        for _ in range(cycles):
            c = self.c
            outs = [(psm.outputs(c), pins) for psm, pins in self.psms]
            for half in (0, 1):
                h = 2 * c + half
                drv = {}
                for (oe, r, f), pins in outs:
                    v = r if half == 0 else f
                    for pin, n in pins.items():
                        if oe >> pin & 1:
                            drv.setdefault(n, []).append(v >> pin & 1)
                for d in self.devices:
                    for n, v in d.drive(h, self).items():
                        if v is not None:
                            drv.setdefault(n, []).append(v)
                for n, (pull, wand) in self.nets.items():
                    vals = drv.get(n)
                    if not vals:
                        lvl = pull if pull is not None else self.level(n, h - 1)
                    elif all(v == vals[0] for v in vals):
                        lvl = vals[0]
                    elif wand:
                        lvl = 0
                    else:
                        self.contention.append((n, h))
                        if self.strict:
                            raise SimError(f"contention on {n} at half {h}")
                        lvl = 0
                    self.levels[n].append(lvl)
                for d in self.devices:
                    d.observe(h, self)
            for psm, pins in self.psms:
                lv = [0, 0]
                for half in (0, 1):
                    for pin, n in pins.items():
                        lv[half] |= self.levels[n][2 * c + half] << pin
                psm.capture(c, *lv)
            self.c += 1
            for psm, _ in self.psms:
                psm.now = self.c
            if hook:
                hook(self)
            if until and until(self):
                return True
        return False

    def wave(self, net, h0=0, h1=None):
        lv = self.levels[net]
        return lv[h0:h1]
