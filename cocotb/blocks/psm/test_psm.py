# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import os
import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge, Timer
from cocotb.utils import get_sim_time
from cocotb_coverage.coverage import CoverCross, CoverPoint

import ral_tests
from env import PERIOD_NS, block_test, setup
from psm_ref import Config, assemble, isa, run_model

VARIANT = os.environ.get("BLOCK_VARIANT", "psm0")
NP = int(os.environ.get("PSM_PINS", "16"))
DBG = bool(int(os.environ.get("PSM_DBG", "1")))
PMASK = (1 << NP) - 1
WIDE = {8: 0, 16: 1, 32: 2}
WAIT_MAX = 4095
REF_OFFSET = 0


def word_of(src):
    return assemble(src).words[0]


OPS = ["jmp", "wait", "shift", "fifo", "mov", "set", "irq"]
JMP_CONDS = ["always", "!x", "x--", "!y", "y--", "x!=y", "pin", "!pin", "!osre", "txe",
             "!txe", "rxf", "illegal"]
SHIFT_KINDS = ["out pins", "out pindirs", "out x", "out null", "in pins", "in x", "in null",
               "out+in pins"]
FIFO_KINDS = [f"{op}{i}{b}" for op in ("push", "pull") for i in ("", " if")
              for b in ("", " noblock")]
MOV_DST = ["pins", "pindirs", "x", "y", "isr", "osr", "pc", "illegal"]
MOV_SRC = ["pins", "x", "y", "null", "isr", "osr", "status", "irqf"]
MOV_OP = ["none", "~", "::", "bswap"]
FLAGS = ["tx_underrun", "rx_overrun", "push_drop", "pull_empty", "illegal", "cfg_locked"]
EVENTS = ["exec_halted", "exec_jmp", "exec_running", "exec_pending_lock", "step",
          "restart_bit", "pin_restart", "rst_push", "halt_ill", "halt_ill_cleared",
          "tx_flush", "rx_flush", "flush_ignored_en", "stream_flush", "stream_lock",
          "txf_timeout", "rxf_timeout", "wait_completes", "timeout_clear", "txf_owned",
          "rxf_owned", "cfg_lock", "unlocked_while_en", "dbg_regs", "dbg_absent", "imem_rw",
          "byte_lanes", "undefined_offset", "txs_stream", "rxs_stream", "tx_dreq", "rx_dreq",
          "open_drain", "sync_bypass", "ctrl_owner_bits", "lane_idle_stop", "clk_src", "two_pushes"]


@CoverPoint("psm.func.op", xf=lambda w: OPS[w >> 28] if w >> 28 < 7 else "illegal",
            bins=OPS + ["illegal"])
@CoverPoint("psm.func.dly", xf=lambda w: "0" if (w >> 24) & 15 == 0 else
            ("15" if (w >> 24) & 15 == 15 else "1-14"), bins=["0", "1-14", "15"])
def cover_word(w):
    pass


@CoverPoint("psm.func.jmp_cond", bins=JMP_CONDS)
def cover_jmp(c):
    pass


@CoverPoint("psm.func.wait", xf=lambda t: t[0], bins=["pin", "edge", "irq"])
@CoverPoint("psm.func.wait_pol", xf=lambda t: t[1], bins=[0, 1])
@CoverCross("psm.func.wait_src_x_pol", items=["psm.func.wait", "psm.func.wait_pol"])
@CoverPoint("psm.func.wait_opt", xf=lambda t: t[2], bins=["plain", "clr", "late"])
def cover_wait(t):
    pass


@CoverPoint("psm.func.shift", xf=lambda t: t[0], bins=SHIFT_KINDS)
@CoverPoint("psm.func.shift_opt", xf=lambda t: t[1], bins=["x1", "xN", "xY", "ddr"])
def cover_shift(t):
    pass


@CoverPoint("psm.func.shift_w", bins=[1, 2, 4, 8, 16, 32])
def cover_shift_w(w):
    pass


@CoverPoint("psm.func.fifo", bins=FIFO_KINDS)
def cover_fifo(k):
    pass


@CoverPoint("psm.func.mov_dst", xf=lambda t: t[0], bins=MOV_DST)
@CoverPoint("psm.func.mov_src", xf=lambda t: t[1], bins=MOV_SRC)
@CoverPoint("psm.func.mov_op", xf=lambda t: t[2], bins=MOV_OP)
def cover_mov(t):
    pass


@CoverPoint("psm.func.set", bins=["pins", "pindirs", "x", "y"])
def cover_set(d):
    pass


@CoverPoint("psm.func.irq", bins=["set", "clear", "wait"])
def cover_irq(m):
    pass


@CoverPoint("psm.func.side", bins=["0", "1", "CLK", "NCLK"])
def cover_side(v):
    pass


@CoverPoint("psm.func.div", xf=lambda d: "1" if d <= 1 else ("2" if d == 2 else ">2"),
            bins=["1", "2", ">2"])
def cover_div(d):
    pass


@CoverPoint("psm.func.cfg", bins=["out_left", "in_left", "autopull", "autopush", "tx_nostall",
                                  "rx_nostall", "pull_thr", "push_thr", "in_dly", "in_base",
                                  "wrap", "start", "jmp_pin", "set_count", "out_count"])
def cover_cfg(k):
    pass


@CoverPoint("psm.func.flag", bins=FLAGS)
def cover_flag(f):
    pass


@CoverPoint("psm.func.irq_line", xf=lambda t: t[0], bins=[0, 1])
@CoverPoint("psm.func.irq_cause", xf=lambda t: t[1],
            bins=["irqf0", "irqf1", "tx_dreq", "rx_dreq", "flags"])
@CoverCross("psm.func.irq_line_x_cause", items=["psm.func.irq_line", "psm.func.irq_cause"])
def cover_irq_line(t):
    pass


@CoverPoint("psm.func.event", bins=EVENTS)
def cover_event(e):
    pass


@CoverPoint("psm.func.variant", bins=["psm0", "psm1"])
def cover_variant(v):
    pass


def cover_instr(w, wide=8):
    cover_word(w)
    op, a = w >> 28, w & 0xFFF
    for b in isa.decode_side(w).values():
        cover_side({(0, 0): "0", (1, 1): "1", (0, 1): "CLK", (1, 0): "NCLK"}[b])
    if op == isa.OP_JMP:
        cover_jmp(JMP_CONDS[min((a >> 8) & 15, 12)])
    elif op == isa.OP_WAIT:
        src = ["pin", "edge", "irq", "?"][(a >> 9) & 3]
        opt = "clr" if a >> 8 & 1 else ("late" if a >> 7 & 1 else "plain")
        cover_wait((src, a >> 11 & 1, opt))
    elif op == isa.OP_SHIFT:
        oe, ie, aux = a >> 11 & 1, a >> 10 & 1, (a >> 5) & 3
        d = "out+in" if oe and ie else ("out" if oe else "in")
        n, ddr = a & 31, a >> 7 & 1
        cover_shift((f"{d} {['pins', 'pindirs', 'x', 'null'][aux]}", "ddr" if ddr else
                     ("xY" if n == 0 else ("x1" if n == 1 else "xN"))))
        cover_shift_w((1, 2, 4, wide)[(a >> 8) & 3])
    elif op == isa.OP_FIFO:
        cover_fifo(("pull" if a >> 11 & 1 else "push") + (" if" if a >> 10 & 1 else "")
                   + ("" if a >> 9 & 1 else " noblock"))
    elif op == isa.OP_MOV:
        cover_mov((MOV_DST[(a >> 9) & 7], MOV_SRC[(a >> 4) & 7], MOV_OP[(a >> 7) & 3]))
    elif op == isa.OP_SET:
        cover_set(["pins", "pindirs", "x", "y"][(a >> 10) & 3])
    elif op == isa.OP_IRQ:
        cover_irq(["set", "clear", "wait", "?"][(a >> 10) & 3])


async def start(dut, ext=None):
    dut.pin_ext.value = PMASK if ext is None else ext
    dut.txs_valid.value = 0
    dut.txs_data.value = 0
    dut.rxs_ready.value = 0
    env = await setup(dut, "psm", bus_errors=True)
    cover_variant(VARIANT)
    return env


async def configure(env, cfg):
    r = env.ral
    await r.clkctrl.set(div=cfg.div & 0xFFFF)
    await r.execctrl.set(wrap_bot=cfg.wrap_bot, wrap_top=cfg.wrap_top, start=cfg.start,
                         jmp_pin=cfg.jmp_pin)
    await r.shiftctrl.set(out_left=int(cfg.out_left), in_left=int(cfg.in_left),
                          autopull=int(cfg.autopull), autopush=int(cfg.autopush),
                          tx_nostall=int(cfg.tx_nostall), rx_nostall=int(cfg.rx_nostall),
                          pull_thr=cfg.pull_thr & 31, push_thr=cfg.push_thr & 31,
                          in_dly=cfg.in_dly, wide=WIDE[cfg.wide])
    await r.pinctrl.set(out_base=cfg.out_base, out_count_m1=cfg.out_count - 1,
                        in_base=cfg.in_base, set_base=cfg.set_base,
                        set_count_m1=cfg.set_count - 1)
    lp = cfg.lane_pin
    await r.sidectrl.set(lane0_pin=lp[0], lane1_pin=lp[1], lane2_pin=lp[2], lane3_pin=lp[3],
                         lane_en=cfg.lane_en, lane_idle=cfg.lane_idle)
    await r.pin_od.set(pin_od=cfg.od)
    await r.sync_byp.set(sync_byp=cfg.sync_bypass)
    await r.rstctrl.set(rst_pin=cfg.rst_pin, rst_en=int(cfg.rst_en), rst_pol=cfg.rst_pol,
                        rst_push=int(cfg.rst_push))
    cover_div(cfg.div)
    for k, used in [("out_left", cfg.out_left), ("in_left", cfg.in_left),
                    ("autopull", cfg.autopull), ("autopush", cfg.autopush),
                    ("tx_nostall", cfg.tx_nostall), ("rx_nostall", cfg.rx_nostall),
                    ("pull_thr", cfg.pull_thr != 32), ("push_thr", cfg.push_thr != 32),
                    ("in_dly", cfg.in_dly), ("in_base", cfg.in_base),
                    ("wrap", cfg.wrap_bot or cfg.wrap_top != 127), ("start", cfg.start),
                    ("jmp_pin", cfg.jmp_pin), ("set_count", cfg.set_count > 1),
                    ("out_count", cfg.out_count > 1)]:
        if used:
            cover_cfg(k)
    if cfg.od:
        cover_event("open_drain")
    if cfg.sync_bypass:
        cover_event("sync_bypass")


async def load(env, words):
    await env.ral.imem.write(0, list(words))


async def stop_and_own(env):
    await env.ral.ctrl.set(en=0)
    await env.ral.stream.set(tx_src=0, rx_snk=0)


async def sample_flags(env):
    v = await env.ral.flags.get()
    for i, f in enumerate(FLAGS):
        if int(v) >> i & 1:
            cover_flag(f)
    return v


async def drain_rx(env):
    n = (await env.ral.status.get()).rx_avail
    return [int(await env.ral.rxf.get()) for _ in range(n)]


async def lockstep(env, prog, cfg, cycles, tx=(), execs=(), inputs=0, ext=None, idle=None):
    """Run prog on the DUT and on the reference model and compare the pin
    decisions (oe, rise, fall) of every cycle; then compare the end state:
    RX words, FLAGS, IRQF, PC and (PSM0) X, Y, OSR, ISR, OCNT, ICNT."""
    dut = env.dut
    ext = ext or (lambda c: 0)
    idle = PMASK if idle is None else idle
    psm, ref = run_model(prog, cfg, NP, cycles, tx=tx, execs=execs, inputs=inputs, ext=ext,
                         idle=idle)
    await stop_and_own(env)
    await load(env, prog.words)
    await configure(env, cfg)
    dut.pin_ext.value = idle & ~inputs & PMASK
    for w in execs:
        await env.ral.exec.set(w)
        cover_instr(w)
    for w in tx:
        await env.ral.txf.set(w)
    en_q = dut.u_dut.u_psm.u_regs.en_q
    trace = []
    state = {"t": None}

    async def drive():
        cyc = 0
        while True:
            await RisingEdge(env.clk)
            await Timer(1, "ns")
            cyc += 1
            if state["t"] is None and int(en_q.value):
                state["t"] = cyc
            if state["t"] is not None:
                c = cyc - state["t"] - 1
                v = ext(c) if c >= 0 else 0
                dut.pin_ext.value = (v & inputs) | (idle & ~inputs & PMASK)

    async def sample():
        while True:
            await FallingEdge(env.clk)
            if state["t"] is not None:
                trace.append((int(dut.pin_oe.value), int(dut.pin_o_rise.value),
                              int(dut.pin_o_fall.value)))

    d = cocotb.start_soon(drive())
    s = cocotb.start_soon(sample())
    await env.ral.ctrl.set(en=1)
    while len(trace) < cycles:
        await RisingEdge(env.clk)
    s.cancel()
    exp = ref[REF_OFFSET:cycles]
    got = trace[:len(exp)]
    for i, (a, b) in enumerate(zip(exp, got)):
        assert a == b, (f"cycle {i}: (oe, rise, fall) = {tuple(hex(x) for x in b)}, reference "
                        f"model {tuple(hex(x) for x in a)}; "
                        f"pc/mode {psm.trace[max(0, i - 2 + REF_OFFSET):i + 3 + REF_OFFSET]}; "
                        f"ref {exp[max(0, i - 3):i + 6]}, dut {got[max(0, i - 3):i + 6]}")
    for pc, mode in psm.trace:
        if mode != "halt":
            cover_instr(prog.words[pc], cfg.wide)
    await ClockCycles(env.clk, 20)
    d.cancel()
    st = await env.ral.status.get()
    assert st.pc == psm.pc, f"STATUS.PC {st.pc}, reference {psm.pc}"
    flags = await sample_flags(env)
    want = psm.flags
    assert int(flags) & 0x1F == want, f"FLAGS {int(flags):#x}, reference {want:#x} " \
        f"({psm.multi_push} cycles with two pushes)"
    if psm.multi_push:
        cover_event("two_pushes")
    await env.ral.irqf.expect(irqf=psm.irqf)
    if DBG:
        await env.ral.dbg_xy.expect(x=psm.x, y=psm.y)
        await env.ral.dbg_osr.expect(osr=psm.osr)
        await env.ral.dbg_isr.expect(isr=psm.isr)
        await env.ral.dbg_cnt.expect(ocnt=psm.ocnt, icnt=psm.icnt)
        cover_event("dbg_regs")
    rx = await drain_rx(env)
    assert rx == [w for _, w in psm.rx], f"RX {[hex(w) for w in rx]}, reference " \
        f"{[hex(w) for _, w in psm.rx]}"
    return psm, trace


def build(src, lanes=None, **kw):
    prog = assemble(src)
    cfg = Config.for_program(prog, lanes=lanes, **kw)
    return prog, cfg


@block_test
async def test_reset_values(dut):
    """Every register reads its RDL reset value (STREAM 0x3: the bridge owns
    both FIFOs; EXECCTRL WRAP_TOP 127; DBG_CNT OCNT 32, the OSR is empty);
    the PSM drives no pin."""
    env = await start(dut)
    checked = await ral_tests.check_reset(env.ral)
    assert "psm.stream" in checked and "psm.execctrl" in checked
    if DBG:
        await env.ral.dbg_cnt.expect(ocnt=32, icnt=0, steps=0)
    assert int(dut.pin_oe.value) == 0 and int(dut.irq.value) == 0
    assert int(dut.txs_ready.value) == 1 and int(dut.rxs_valid.value) == 0


@block_test
async def test_bit_bash(dut):
    """The plain configuration registers hold every writable bit (PIN_OD and
    SYNC_BYP: one bit per pin) while the PSM is stopped."""
    env = await start(dut)
    bashed = await ral_tests.bit_bash(env.ral)
    assert {"psm.clkctrl", "psm.execctrl", "psm.shiftctrl", "psm.pinctrl", "psm.sidectrl",
            "psm.pin_od", "psm.sync_byp", "psm.rstctrl", "psm.stream", "psm.inte",
            "psm.fifoctrl", "psm.memctrl"} <= set(bashed), bashed
    cover_event("clk_src")


@block_test
async def test_spi_transmitter(dut):
    """The TRM example: each TX word goes out as 32 bits MSB first on the OUT
    pin with one SCK pulse per bit (side-set CLK) and CS# low for the frame;
    cycle-exact against the reference model, ending in a PULL stall."""
    env = await start(dut)
    prog, cfg = build("""
.lane sck 0
.lane cs 1
start:  pull                    side(cs=1, sck=0)
        shift out pins w1 x16   side(cs=0, sck=CLK)
        shift out pins w1 x16   side(sck=CLK)
        jmp start               side(sck=0)
""", lanes={"sck": (1, 0), "cs": (0, 1)}, out_left=True, out_base=2, set_base=2)
    tx = [0xDEADBEEF, 0x12345678, 0xA5A5_0FF0]
    await lockstep(env, prog, cfg, 130, tx=tx, execs=[word_of("set pindirs 1")])


@block_test
async def test_set_mov_loops_div(dut):
    """SET and MOV to pins and pindirs, delays, X/Y loops with jmp x-- and
    y-- (wrapping X to 0xFFFF), at tick lengths DIV 1, 2 and 5."""
    src = """
start:  set pindirs 15
        set x 3
loop:   set pins 5 [2]
        set pins 10 [1]
        jmp x-- loop
        mov pins, ~null
        mov y, x
        mov pindirs, ::null [3]
        set y 2
l2:     jmp y-- l2 [1]
        set pindirs 3
        nop [15]
        irq wait 7
"""
    env = await start(dut)
    for div in (1, 2, 5):
        await env.reset()
        prog, cfg = build(src, div=div, set_base=4, set_count=4, out_base=4, out_count=4)
        await lockstep(env, prog, cfg, 60 + 50 * div)


@block_test
async def test_ddr_pindirs_od_autopull(dut):
    """DDR output (two chunks per step), shift to pindirs, NCLK and per-step
    CLK side-set with delay, open drain on a data pin and a lane pin, a
    program loop through WRAP_TOP/WRAP_BOT, and autopull at a 16-bit
    threshold until TX runs out (TX_UNDERRUN, stall)."""
    env = await start(dut)
    prog, cfg = build("""
.lane clk 0
.lane d 1
start:  set x 0
.wrap_target
        shift out pins w2 ddr x4  side(clk=NCLK, d=1)
        shift out pindirs w4 x2   side(clk=1)
        shift out pins w4 x2 [1]  side(d=CLK)
.wrap
        irq wait 7
""", lanes={"clk": (6, 0), "d": (7, 1)}, out_base=0, out_count=4, autopull=True, pull_thr=16,
        od=0b1000_0001, out_left=False)
    assert (cfg.wrap_bot, cfg.wrap_top) == (1, 3)
    await lockstep(env, prog, cfg, 160, tx=[0x1234_5678, 0x9ABC_DEF0, 0x0F0F_A5C3])


INPUT_SRC = """
.lane sck 0
start:  set y 5 [7]
        shift in pins w2 x4       side(sck=CLK)
        shift in pins w1 ddr x4   side(sck=NCLK)
        shift in x w4 x2
        shift in null w1 x3
        push if
        push if
        shift in pins w4 xY [1]   side(sck=CLK)
        push
        mov isr, null
        shift in pins w1 x7
        push noblock
        irq wait 7
"""


@block_test
async def test_shift_in_pins(dut):
    """IN from pins (rotated by IN_BASE), from X and from null, DDR input,
    xY step counts, PUSH IF, autopush at a threshold, IN_LEFT, IN_DLY 0-3 and
    the synchroniser bypass, against a random input pattern on pins 0-3."""
    env = await start(dut)
    rnd = random.Random(7)
    pat = [rnd.randrange(16) for _ in range(400)]

    def ext(c):
        return pat[c % len(pat)]

    for kw in [dict(in_left=False, in_dly=0, sync_bypass=0, in_base=0),
               dict(in_left=True, in_dly=1, sync_bypass=0b0101, in_base=1),
               dict(in_left=True, in_dly=2, sync_bypass=0b1111, in_base=0, autopush=True,
                    push_thr=8),
               dict(in_left=False, in_dly=3, sync_bypass=0b0011, in_base=2, autopush=True,
                    push_thr=5)]:
        await env.reset()
        prog, cfg = build(INPUT_SRC, lanes={"sck": (5, 0)}, **kw)
        await lockstep(env, prog, cfg, 140, inputs=0xF, ext=ext, execs=[word_of("set x 11")])


@block_test
async def test_wait_and_jmp_pin(dut):
    """WAIT on a pin level, on an edge (also with LATE side-set), on an IRQ
    flag with CLR; JMP PIN and !PIN on JMP_PIN; inputs toggling slowly."""
    env = await start(dut)
    prog, cfg = build("""
.lane s 0
start:  wait 1 pin 2
        set pins 1
        wait 0 pin 2              side(s=1)
        set pins 0
        wait 1 edge 3
        set pins 1
        wait 0 edge 3 late        side(s=0)
        jmp pin hi
        set pins 0
hi:     jmp !pin lo
        set x 1
lo:     irq set 2
        wait 1 irq 2 clr
        wait 0 irq 2
        set pins 1 [2]
        wait 1 pin 3 late         side(s=1)
        jmp y-- start
        irq wait 7
""", lanes={"s": (1, 0)}, set_base=0, jmp_pin=2)
    wave = [0b0000] * 5 + [0b0100] * 6 + [0b0000] * 4 + [0b1000] * 3 + [0b1100] * 4 + \
        [0b0100] * 5 + [0b1000] * 7 + [0b0000] * 9 + [0b1100] * 8

    def ext(c):
        return wave[c % len(wave)]

    await lockstep(env, prog, cfg, 400, inputs=0b1100, ext=ext,
                   execs=[word_of("set pindirs 1"), word_of("set y 2")])


def with_target(src, **targets):
    prog = assemble(src.format(**{k: 0 for k in targets}))
    return src.format(**{k: prog.labels[v] for k, v in targets.items()})


MOV_SRC_PROG = """
start:  pull
        mov x, ::osr
        mov y, bswap osr
        jmp x!=y ne
        set pins 1
ne:     mov isr, ~x
        mov osr, isr
        mov isr, ::osr
        push
        mov osr, status
        mov isr, osr
        push noblock
        irq set 1
        mov x, irqf
        mov isr, y
        push
        jmp txe e1
        set pins 2
e1:     jmp !txe e2
        set pins 3
e2:     jmp rxf e3
        set x 9
e3:     shift out null w4 x8
        jmp !osre e4
        pull noblock
e4:     mov isr, osr
        push
        jmp !osre e5
        pull noblock
e5:     jmp !x z1
        set y 0
z1:     jmp !y z2
        mov isr, x
z2:     set x {tgt}
        mov pc, x
        set pins 0
tgt:    mov pins, pins
        irq clear 1
        mov isr, pins
        push
        nop
        nop
        irq wait 7
"""


@block_test
async def test_mov_and_jmp_conditions(dut):
    """MOV with every source (pins, X, Y, null, ISR, OSR, STATUS levels,
    IRQF) and operation (invert, bit reverse, byte swap), MOV PC (with its
    extra cycle), and the JMP conditions x!=y, txe, !txe, rxf, !osre, !x, !y;
    then the illegal JMP condition 12 and MOV destination 7 set
    FLAGS.ILLEGAL without stopping the PSM."""
    env = await start(dut)
    src = with_target(MOV_SRC_PROG, tgt="tgt")
    prog, cfg = build(src, set_base=0, set_count=2, out_base=0, out_count=2)
    ill = len(prog.words) - 3
    prog.words[ill] = isa.encode(isa.OP_JMP, (12 << 8) | 0)
    prog.words[ill + 1] = isa.encode(isa.OP_MOV, (7 << 9) | (1 << 4))
    await lockstep(env, prog, cfg, 140, tx=[0x8040_2010, 0x0000_FFFF, 0x1234_5678],
                   execs=[word_of("set pindirs 3")])


@block_test
async def test_fifo_flags(dut):
    """PUSH NOBLOCK into a full RX drops the word (PUSH_DROP), PULL NOBLOCK
    from an empty TX loads X (PULL_EMPTY), PULL IF with a full OSR does
    nothing, autopush with RX full sets RX_OVERRUN and discards with
    RX_NOSTALL, autopull with TX_NOSTALL loads 0 (TX_UNDERRUN)."""
    env = await start(dut)
    prog, cfg = build("""
start:  set x 7
        pull if
        set y 31
fill:   mov isr, y
        push noblock
        mov isr, ~y
        push noblock
        jmp y-- fill
        set y 31
fill2:  mov isr, y
        push
        mov isr, ~y
        push noblock
        jmp y-- fill2
        pull noblock
        pull if noblock
        shift in x w4 x16
        shift out pins w4 x16
        mov isr, x
        push if noblock
        push noblock
        irq wait 7
""", autopush=True, push_thr=16, rx_nostall=True, autopull=True, pull_thr=8,
        tx_nostall=True, out_base=0, out_count=4)
    psm, _ = await lockstep(env, prog, cfg, 600, tx=[0x0BAD_F00D],
                            execs=[word_of("set pindirs 0")])
    assert psm.flags & 0b1111 == 0b1111, f"reference flags {psm.flags:#x}"


@block_test
async def test_autopush_stall(dut):
    """Autopush into a full RX without RX_NOSTALL sets RX_OVERRUN and holds
    the word: the next SHIFT stalls until the CPU reads RX, then the held
    word goes in and the program continues."""
    env = await start(dut)
    prog, cfg = build("""
start:  set y 31
fill:   push
        push
        push
        push
        jmp y-- fill
        shift in x w4 x8
        shift in x w4 x8
        set pins 1
        irq wait 7
""", autopush=True, push_thr=32, set_base=0)
    await stop_and_own(env)
    await load(env, prog.words)
    await configure(env, cfg)
    await env.ral.exec.set(word_of("set x 5"))
    await env.ral.exec.set(word_of("set pindirs 1"))
    await env.ral.ctrl.set(en=1)
    await ClockCycles(env.clk, 400)
    await env.ral.status.expect(rx_avail=128, stalled=1)
    await sample_flags(env)
    await env.ral.flags.expect(rx_overrun=1)
    assert int(dut.pin_o_rise.value) & 1 == 0
    assert int(await env.ral.rxf.get()) == 0
    await ClockCycles(env.clk, 40)
    await env.ral.status.expect(rx_avail=128)
    assert int(dut.pin_o_rise.value) & 1 == 1, "the program did not continue after the read"
    rx = await drain_rx(env)
    assert rx == [0] * 127 + [0x5555_5555], [hex(w) for w in rx[-4:]]
    assert await drain_rx(env) == [0x5555_5555], "the second held word was lost"


@block_test
async def test_wide_shifts(dut):
    """WIDE 8/16/32 shift widths (PSM1: 8 only): out to X and null, in from
    X, out+in on pins with autopull and autopush, xY step counts."""
    env = await start(dut)
    for wide in ((8, 16, 32) if NP == 16 else (8,)):
        await env.reset()
        prog, cfg = build(f"""
start:  pull
        shift out x w{wide}
        mov isr, x
        push
        shift out null w{wide}
        pull
        mov isr, null
        shift in x w{wide} x2
        push
        set y 3
        shift out+in pins w4 xY
        push if
        shift out+in pins w2 ddr x4
        push if
        irq wait 7
""", out_base=0, in_base=0, out_left=True, in_left=True, autopush=True, push_thr=12)
        tx = [0xCAFE_BABE, 0x0123_4567, 0x89AB_CDEF, 0x5A5A_F00F]
        await lockstep(env, prog, cfg, 120, tx=tx, execs=[word_of("set x 0x3A5")])


@block_test
async def test_pin_restart(dut):
    """RSTCTRL: while pin RST_PIN = RST_POL the PSM is held at START (OSR,
    ISR emptied, lanes idle); with RST_PUSH a partly filled ISR goes to RX
    when the restart begins. X keeps its value."""
    env = await start(dut)
    prog, cfg = build("""
.lane c 0
        irq set 4
start:  set x 5                   side(c=CLK)
loop:   shift in pins w1 x4       side(c=1)
        jmp x-- loop
        mov isr, x
        push
        wait 1 pin 7
        irq wait 7
""", lanes={"c": (3, 0)}, rst_en=True, rst_pin=6, rst_pol=1, rst_push=True, in_base=0)
    cfg.start = prog.labels["start"]
    wave = [0] * 9 + [0x41] * 4 + [0x01] * 30 + [0x40] * 3 + [0] * 200

    def ext(c):
        return wave[min(c, len(wave) - 1)]

    await lockstep(env, prog, cfg, 300, inputs=0b1100_0001, ext=ext)
    cover_event("pin_restart")
    cover_event("rst_push")


@block_test
async def test_exec_and_step(dut):
    """EXEC with EN = 0 runs one word without changing PC (except a JMP);
    RESTART goes to START; STEP advances one clock: a SET with DLY 3 needs
    four STEPs before the next instruction runs; EXEC with EN = 1 runs in
    place of the next instruction (it waits while the PSM stalls, BUSY = 1,
    and an L register or a second EXEC is refused meanwhile)."""
    env = await start(dut)
    prog, cfg = build("""
start:  set pins 1
        set pins 2 [3]
        set pins 3
        set pins 4
        wait 1 irq 5
        set pins 6
        jmp start
""", set_base=0, set_count=3)
    await stop_and_own(env)
    await load(env, prog.words)
    await configure(env, cfg)
    await env.ral.exec.set(word_of("set pindirs 7"))
    await env.ral.exec.set(word_of("set x 21"))
    await env.ral.exec.set(word_of("mov isr, x"))
    await env.ral.exec.set(word_of("push"))
    await env.ral.status.expect(pc=0)
    assert await drain_rx(env) == [21]
    cover_event("exec_halted")
    await env.ral.exec.set(word_of("jmp 3"))
    await env.ral.status.expect(pc=3)
    cover_event("exec_jmp")
    await env.ral.ctrl.set(restart=1)
    await env.ral.status.expect(pc=0, en=0)
    cover_event("restart_bit")
    pins = []
    for _ in range(7):
        await env.ral.ctrl.set(step=1)
        await ClockCycles(env.clk, 3)
        pins.append(int(dut.pin_o_rise.value) & 7)
        cover_event("step")
    assert pins == [1, 2, 2, 2, 2, 3, 4], pins
    await env.ral.ctrl.set(en=1)
    await ClockCycles(env.clk, 20)
    await env.ral.status.expect(pc=4, stalled=1)
    await env.ral.exec.set(word_of("set x 9"))
    await ClockCycles(env.clk, 4)
    await env.ral.status.expect(busy=1)
    await env.ral.exec.set(word_of("set x 10"))
    await sample_flags(env)
    await env.ral.flags.expect(cfg_locked=1)
    await env.ral.flags.set(cfg_locked=1)
    cover_event("exec_pending_lock")
    await env.ral.irqf_set.set(irqf=1 << 5)
    await ClockCycles(env.clk, 4)
    await env.ral.status.expect(busy=0)
    await env.ral.ctrl.set(en=0)
    await env.ral.exec.set(word_of("mov isr, x"))
    await env.ral.exec.set(word_of("push"))
    assert await drain_rx(env) == [9], "the EXEC that waited for the stall did not run"
    cover_event("exec_running")
    if DBG:
        await env.ral.dbg_xy.expect(x=9)


@block_test
async def test_illegal_opcode_halts(dut):
    """An opcode 7-15 stops the PSM: EN = 0, STATUS.HALT_ILL, FLAGS.ILLEGAL;
    the pins keep their values; EN 0 to 1 restarts at START and clears
    HALT_ILL (FLAGS stays until written 1)."""
    env = await start(dut)
    prog, cfg = build("""
start:  set pindirs 1
        set pins 1
        nop
        set pins 0
""", set_base=0)
    prog.words[2] = (random.choice(range(7, 16)) << 28) | random.getrandbits(28)
    await stop_and_own(env)
    await load(env, prog.words)
    await configure(env, cfg)
    await env.ral.ctrl.set(en=1)
    await ClockCycles(env.clk, 10)
    await env.ral.status.expect(en=0, halt_ill=1, pc=2)
    await env.ral.ctrl.expect(en=0)
    await sample_flags(env)
    await env.ral.flags.expect(illegal=1)
    cover_word(prog.words[2])
    cover_event("halt_ill")
    assert int(dut.pin_o_rise.value) & 1 == 1 and int(dut.pin_oe.value) & 1 == 1
    await load(env, [word_of("set pins 0"), word_of("wait 1 irq 0")])
    await env.ral.ctrl.set(en=1)
    await ClockCycles(env.clk, 4)
    await env.ral.status.expect(en=1, halt_ill=0, pc=1)
    await env.ral.flags.expect(illegal=1)
    await env.ral.flags.set(illegal=1)
    await env.ral.flags.expect(illegal=0)
    cover_event("halt_ill_cleared")
    assert int(dut.pin_o_rise.value) & 1 == 0


@block_test
async def test_config_lock(dut):
    """While EN = 1 every L register (CLKCTRL, EXECCTRL, SHIFTCTRL, PINCTRL,
    SIDECTRL, PIN_OD, MEMCTRL, SYNC_BYP, RSTCTRL, STREAM) ignores writes and
    sets FLAGS.CFG_LOCKED; INTE, FIFOCTRL and IRQF_SET stay writable;
    CFG_LOCKED clears on a write of 1."""
    env = await start(dut)
    await load(env, [word_of("wait 1 irq 0")])
    await env.ral.ctrl.set(en=1)
    r = env.ral
    locked = [(r.clkctrl, dict(div=3, clk_src=1)), (r.execctrl, dict(wrap_top=3, start=1)),
              (r.shiftctrl, dict(out_left=1, in_dly=2)), (r.pinctrl, dict(out_base=3)),
              (r.sidectrl, dict(lane_en=3)), (r.pin_od, dict(pin_od=1)),
              (r.memctrl, dict(mode=1)), (r.sync_byp, dict(sync_byp=2)),
              (r.rstctrl, dict(rst_en=1)), (r.stream, dict(tx_src=0, rx_snk=0))]
    for reg, fields in locked:
        before = await reg.get()
        await reg.set(**fields)
        assert int(await reg.get()) == int(before), f"{reg.name} changed while EN = 1"
        await sample_flags(env)
        await r.flags.expect(cfg_locked=1)
        await r.flags.set(cfg_locked=1)
        await r.flags.expect(cfg_locked=0)
    cover_event("cfg_lock")
    cover_event("stream_lock")
    await r.inte.set(line0=0x10, line1=0x01)
    await r.inte.expect(line0=0x10, line1=0x01)
    await r.fifoctrl.set(tx_thr=5, rx_thr=7)
    await r.fifoctrl.expect(tx_thr=5, rx_thr=7)
    await r.irqf_set.set(irqf=0x40)
    await r.irqf.expect(irqf=0x40)
    await r.flags.expect(cfg_locked=0)
    cover_event("unlocked_while_en")
    await r.ctrl.set(en=0)
    for reg, fields in locked[:-1]:
        await reg.set(**fields)
        await reg.expect(**fields)
    await r.flags.expect(cfg_locked=0)


@block_test
async def test_ctrl_actions_and_flush(dut):
    """CTRL reads only EN; RESTART, STEP and the flush bits read 0; TX_FLUSH
    and RX_FLUSH empty the FIFOs only with EN = 0 before and in the write;
    CTRL bits 13:12 (old FIFO owners) leave STREAM alone."""
    env = await start(dut)
    r = env.ral
    await stop_and_own(env)
    await r.ctrl.set(0x3000)
    await r.stream.expect(tx_src=0, rx_snk=0)
    await r.ctrl.expect(0)
    await r.stream.set(tx_src=1, rx_snk=1)
    await r.ctrl.set(0x3000)
    await r.stream.expect(tx_src=1, rx_snk=1)
    cover_event("ctrl_owner_bits")
    await stop_and_own(env)
    for i in range(5):
        await r.txf.set(i)
    await load(env, [word_of("pull"), word_of("mov isr, osr"), word_of("push"),
                     word_of("wait 1 irq 0")])
    await r.ctrl.set(en=1)
    await ClockCycles(env.clk, 10)
    await r.status.expect(tx_used=4, rx_avail=1)
    await r.ctrl.set(en=1, tx_flush=1, rx_flush=1)
    await r.status.expect(tx_used=4, rx_avail=1)
    await r.ctrl.expect(en=1)
    await r.ctrl.set(en=0, tx_flush=1, rx_flush=1)
    await r.status.expect(tx_used=4, rx_avail=1)
    cover_event("flush_ignored_en")
    await r.ctrl.set(tx_flush=1)
    await r.status.expect(tx_used=0, rx_avail=1)
    cover_event("tx_flush")
    await r.ctrl.set(rx_flush=1)
    await r.status.expect(tx_used=0, rx_avail=0)
    cover_event("rx_flush")
    await r.ctrl.set(restart=1, step=1)
    await r.ctrl.expect(0)


@block_test
async def test_bus_wait_timeout(dut):
    """A TXF write to a full TX and an RXF read from an empty RX wait for the
    PSM; one that is served in time completes, one that waits 4095 clocks
    ends with an error response, takes no effect and sets STATUS.TIMEOUT
    (write 1 to clear)."""
    env = await start(dut, ext=0)
    r = env.ral
    await stop_and_own(env)
    await load(env, [word_of("wait 1 pin 0"), word_of("pull"), word_of("wait 0 pin 0"),
                     word_of("jmp 0")])
    t0 = get_sim_time("ns")
    await r.txf.set(0x1000)
    base = (get_sim_time("ns") - t0) / PERIOD_NS
    for i in range(1, 128):
        await r.txf.set(0x1000 + i)
    await r.status.expect(tx_used=128)
    await r.ctrl.set(en=1)

    async def pulse(at):
        await ClockCycles(env.clk, at)
        dut.pin_ext.value = 1
        await ClockCycles(env.clk, 10)
        dut.pin_ext.value = 0

    cocotb.start_soon(pulse(3000))
    t0 = get_sim_time("ns")
    await r.txf.set(0xAAAA)
    dt = (get_sim_time("ns") - t0) / PERIOD_NS
    assert 3000 < dt < WAIT_MAX, f"TXF write took {dt} clocks"
    await r.status.expect(tx_used=128, timeout=0)
    cover_event("wait_completes")
    t0 = get_sim_time("ns")
    txn = await env.bus.access(True, r.txf.address, 0xBBBB)
    dt = (get_sim_time("ns") - t0) / PERIOD_NS
    assert txn.err, "TXF write to a full TX did not end with an error"
    assert dt - base == WAIT_MAX, f"error after {dt} clocks, a TXF write takes {base}"
    await r.status.expect(tx_used=128, timeout=1)
    cover_event("txf_timeout")
    await r.status.set(timeout=0)
    await r.status.expect(timeout=1)
    await r.status.set(timeout=1)
    await r.status.expect(timeout=0)
    cover_event("timeout_clear")
    await r.ctrl.set(en=0)
    await r.ctrl.set(tx_flush=1)
    await r.status.expect(tx_used=0)
    txn = await env.bus.access(False, r.rxf.address)
    assert txn.err, "RXF read from an empty RX did not end with an error"
    await r.status.expect(timeout=1, rx_avail=0)
    cover_event("rxf_timeout")
    await r.status.set(timeout=1)
    await load(env, [word_of("set x 3"), word_of("mov isr, x"), word_of("push"),
                     word_of("wait 1 irq 0")])
    await r.ctrl.set(en=1)
    assert int(await r.rxf.get()) == 3
    await r.status.expect(timeout=0, rx_avail=0)


@block_test
async def test_dreq_and_interrupts(dut):
    """TX_DREQ = TX_USED <= TX_THR and RX_DREQ = RX_AVAIL >= RX_THR at the
    threshold boundaries; each interrupt line is the OR of its INTE causes
    (IRQF[0], IRQF[1], TX_DREQ, RX_DREQ, any FLAGS bit); IRQF_SET sets and
    IRQF clears the flags from the bus."""
    env = await start(dut)
    r = env.ral
    await stop_and_own(env)
    await r.fifoctrl.set(tx_thr=2, rx_thr=3)
    assert dut.tx_dreq.value == 1 and dut.rx_dreq.value == 0
    for i in range(3):
        await r.txf.set(i)
        await ClockCycles(env.clk, 2)
        assert int(dut.tx_dreq.value) == (i + 1 <= 2), f"TX_DREQ at level {i + 1}"
    cover_event("tx_dreq")
    await load(env, [word_of("pull"), word_of("mov isr, osr"), word_of("push"),
                     word_of("jmp 0")])
    await r.ctrl.set(en=1)
    await ClockCycles(env.clk, 20)
    await r.ctrl.set(en=0)
    await r.status.expect(rx_avail=3, tx_used=0)
    assert dut.rx_dreq.value == 1
    await r.rxf.get()
    await ClockCycles(env.clk, 2)
    assert dut.rx_dreq.value == 0
    cover_event("rx_dreq")
    await load(env, [word_of("wait 1 irq 0")])
    causes = {"irqf0": 0, "irqf1": 1, "tx_dreq": 2, "rx_dreq": 3, "flags": 4}
    for line in (0, 1):
        for name, bit in causes.items():
            await r.ctrl.set(tx_flush=1, rx_flush=1)
            await r.txf.set(1)
            await r.fifoctrl.set(tx_thr=0, rx_thr=0xFF)
            await r.irqf.set(irqf=0xFF)
            await r.flags.set(0x3F)
            await r.inte.set(**{f"line{line}": 1 << bit})
            await ClockCycles(env.clk, 3)
            assert int(dut.irq.value) == 0, f"line {line} cause {name}: irq {dut.irq.value}"
            if name == "irqf0":
                await r.irqf_set.set(irqf=0b0000_0001)
            elif name == "irqf1":
                await r.irqf_set.set(irqf=0b0000_0010)
            elif name == "tx_dreq":
                await r.fifoctrl.set(tx_thr=1, rx_thr=0xFF)
            elif name == "rx_dreq":
                await r.fifoctrl.set(tx_thr=0, rx_thr=0)
            else:
                await r.ctrl.set(en=1)
                await r.clkctrl.set(div=1)
                await r.ctrl.set(en=0)
            await ClockCycles(env.clk, 3)
            assert int(dut.irq.value) == 1 << line, \
                f"line {line} cause {name}: irq {int(dut.irq.value):#b}"
            cover_irq_line((line, name))
        await r.inte.set(0)
    await r.irqf.set(irqf=0xFF)
    await r.irqf_set.set(irqf=0xA5)
    await r.irqf.expect(irqf=0xA5)
    await r.irqf.set(irqf=0x05)
    await r.irqf.expect(irqf=0xA0)


@block_test
async def test_stream_ports(dut):
    """With STREAM = 3 (reset) the stream ports own the FIFOs: words written
    on txs_* reach the program, its pushes come out on rxs_* in order under
    random valid/ready; TXF writes and RXF reads are refused (CFG_LOCKED,
    RXF reads 0); a STREAM write that changes an owner empties that FIFO."""
    env = await start(dut)
    r = env.ral
    await load(env, [word_of("pull"), word_of("mov isr, ::osr"), word_of("push"),
                     word_of("jmp 0")])
    await r.ctrl.set(en=1)
    rnd = random.Random(3)
    words = [rnd.getrandbits(32) for _ in range(200)]
    got = []

    async def produce():
        for w in words:
            await FallingEdge(env.clk)
            dut.txs_valid.value = 1
            dut.txs_data.value = w
            await RisingEdge(env.clk)
            while not dut.txs_ready.value:
                await RisingEdge(env.clk)
            await FallingEdge(env.clk)
            dut.txs_valid.value = 0
            for _ in range(rnd.choice([0, 0, 0, 1, 3])):
                await FallingEdge(env.clk)

    async def consume():
        while len(got) < len(words):
            await FallingEdge(env.clk)
            ready = rnd.random() < 0.6
            dut.rxs_ready.value = int(ready)
            await RisingEdge(env.clk)
            if ready and dut.rxs_valid.value:
                got.append(int(dut.rxs_data.value))
        await FallingEdge(env.clk)
        dut.rxs_ready.value = 0

    p = cocotb.start_soon(produce())
    c = cocotb.start_soon(consume())
    await r.txf.set(0x1234)
    await r.flags.expect(cfg_locked=1)
    await r.flags.set(cfg_locked=1)
    cover_event("txf_owned")
    await p
    await c
    rev = [int(f"{w:032b}"[::-1], 2) for w in words]
    assert got == rev, "stream data mismatch"
    cover_event("txs_stream")
    cover_event("rxs_stream")
    await r.ctrl.set(en=0)
    await FallingEdge(env.clk)
    dut.txs_valid.value = 1
    dut.txs_data.value = 0x55
    await FallingEdge(env.clk)
    dut.txs_valid.value = 0
    await r.exec.set(word_of("push"))
    await r.status.expect(rx_avail=1, tx_used=1)
    assert int(await r.rxf.get()) == 0
    await r.flags.expect(cfg_locked=1)
    await r.flags.set(cfg_locked=1)
    await r.status.expect(rx_avail=1)
    cover_event("rxf_owned")
    await r.stream.set(tx_src=1, rx_snk=0)
    await r.status.expect(tx_used=1, rx_avail=0)
    await r.exec.set(word_of("push"))
    await r.stream.set(tx_src=0, rx_snk=0)
    await r.status.expect(tx_used=0, rx_avail=1)
    cover_event("stream_flush")


@block_test
async def test_imem(dut):
    """IMEM: 128 words written through the RAL read back with EN = 0; the
    last write to a word wins."""
    env = await start(dut)
    words = [random.getrandbits(32) for _ in range(128)]
    await env.ral.imem.write(0, words)
    assert list(await env.ral.imem.read(0, 128)) == words
    await env.ral.imem.write(17, [0x1357_9BDF])
    assert list(await env.ral.imem.read(16, 3)) == [words[16], 0x1357_9BDF, words[18]]
    cover_event("imem_rw")


@block_test
async def test_byte_lanes_and_holes(dut):
    """Registers are written as whole words whatever the byte selects; other
    offsets (0x060-0x3FC) read 0; on PSM1 the DBG offsets read 0."""
    env = await start(dut)
    await env.bus.write(env.ral.fifoctrl.address, 0x0012_0034, sel=0b0001)
    await env.ral.fifoctrl.expect(tx_thr=0x34, rx_thr=0x12)
    await env.bus.write(env.ral.inte.address, 0x0000_1F1F, sel=0b1000)
    await env.ral.inte.expect(line0=0x1F, line1=0x1F)
    assert (await env.bus.read(env.ral.fifoctrl.address, sel=0b0100)) == 0x0012_0034
    await env.bus.write(env.ral.fifoctrl.address, 0x0056_0078, sel=0b1100)
    await env.ral.fifoctrl.expect(tx_thr=0x78, rx_thr=0x56)
    assert (await env.bus.read(env.ral.fifoctrl.address, sel=0b0011)) == 0x0056_0078
    cover_event("byte_lanes")
    for off in (0x060, 0x064, 0x100, 0x3FC):
        await env.bus.write(off, 0xFFFF_FFFF)
        assert await env.bus.read(off) == 0, f"offset {off:#x}"
    cover_event("undefined_offset")
    await env.ral.exec.set(word_of("set x 0x3FF"))
    await env.ral.exec.set(word_of("set y 0x155"))
    await env.ral.exec.set(word_of("mov osr, ~null"))
    if DBG:
        await env.ral.dbg_xy.expect(x=0x3FF, y=0x155)
        await env.ral.dbg_osr.expect(osr=0xFFFF_FFFF)
        await env.ral.dbg_cnt.expect(ocnt=0, icnt=0)
        cover_event("dbg_regs")
    else:
        assert not hasattr(env.ral.model, "dbg_xy")
        for off in (0x040, 0x044, 0x048, 0x04C):
            assert await env.bus.read(off) == 0, f"PSM1 DBG offset {off:#x}"
        cover_event("dbg_absent")


@block_test
async def test_lane_idle_when_stopped(dut):
    """A lane with R /= F goes to its LANE_IDLE level while EN = 0; a lane
    with R = F keeps its level; set pins keep their values when the PSM
    stops."""
    env = await start(dut)
    prog, cfg = build("""
.lane a 0
.lane b 1
start:  set pins 1                  side(a=CLK, b=1)
        jmp start                   side(a=NCLK, b=1)
""", lanes={"a": (2, 1), "b": (3, 0)}, set_base=0)
    await stop_and_own(env)
    await load(env, prog.words)
    await configure(env, cfg)
    await env.ral.exec.set(word_of("set pindirs 1"))
    await env.ral.ctrl.set(en=1)
    await ClockCycles(env.clk, 7)
    await env.ral.ctrl.set(en=0)
    await ClockCycles(env.clk, 2)
    r, f = int(dut.pin_o_rise.value), int(dut.pin_o_fall.value)
    assert (r >> 2 & 1, f >> 2 & 1) == (1, 1), "lane a (CLK) not at its idle level 1"
    assert (r >> 3 & 1, f >> 3 & 1) == (1, 1), "lane b (R = F = 1) did not keep its level"
    assert r & 1 == 1 and int(dut.pin_oe.value) & 0b1101 == 0b1101
    cover_event("lane_idle_stop")
