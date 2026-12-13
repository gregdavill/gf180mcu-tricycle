# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import importlib
import random
import sys
from pathlib import Path

import cocotb
from cocotb.triggers import RisingEdge, Timer
from cocotb_coverage.coverage import CoverCross, CoverPoint

from env import block_test

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
jtag = importlib.import_module("jtag")

IDCODE = 0x1000_1001
TCKC_NS = 100
ACT = 0b0000_1000_1100
TLR, RTI = 0, 1
BR_OFFLINE, BR_ACTIVATE, BR_ONLINE = 0, 1, 2
BR_STATES = ["offline", "activate", "online"]


def edge_bin(n):
    return "0-3" if n < 4 else str(n) if n < 9 else "9+"


@CoverPoint("cjtag.func.escape", xf=lambda n, st: edge_bin(n),
            bins=["0-3", "4", "5", "6", "7", "8", "9+"])
@CoverPoint("cjtag.func.escape_from", xf=lambda n, st: BR_STATES[st], bins=BR_STATES)
@CoverCross("cjtag.func.escape_x_from", items=["cjtag.func.escape", "cjtag.func.escape_from"],
            ign_bins=[("0-3", "offline"), ("0-3", "activate")])
def cover_escape(n, st):
    pass


@CoverPoint("cjtag.func.activation",
            bins=["ok", "bad_first", "bad_mid", "bad_last", "escape_aborts"])
def cover_act(a):
    pass


EVENTS = ["offline_ignores_tckc", "tck_per_bit", "tdo_window", "esc_live_release",
          "tap_kept_deselect", "reset_mid_scan", "rst_n_online", "idcode", "bypass",
          "ir_capture", "no_tck_on_escape", "short_escape_is_a_bit"]


@CoverPoint("cjtag.func.event", bins=EVENTS)
def cover_event(e):
    pass


def iv(sig):
    v = sig.value
    return int(v) if v.is_resolvable else 0


def set_bit(dut, name, value):
    if name == "tckc":
        dut.tckc.value = value
    elif value == "z":
        dut.tmsc_host_oe.value = 0
    else:
        dut.tmsc_host_oe.value = 1
        dut.tmsc_host.value = value


def get_bit(dut, name):
    return dut.tmsc.value


class Watch:
    """Counts TCK pulses and checks that the bridge and the host never
    drive TMSC at the same time."""

    def __init__(self, dut):
        self.dut = dut
        self.tck = 0
        self.contention = []
        cocotb.start_soon(self._tck())
        cocotb.start_soon(self._cont())

    async def _tck(self):
        while True:
            await RisingEdge(self.dut.tck)
            self.tck += 1

    async def _cont(self):
        while True:
            await self.dut.contention.value_change
            await Timer(1, "ns")
            if iv(self.dut.contention):
                self.contention.append(cocotb.utils.get_sim_time("ns"))


async def start(dut):
    dut.tckc.value = 0
    dut.tmsc_host.value = 1
    dut.tmsc_host_oe.value = 1
    dut.rst_n.value = 0
    await Timer(300, "ns")
    dut.rst_n.value = 1
    jt = jtag.CJtag(dut, dut, "tckc", "tmsc", set_bit, get_bit, period_ns=TCKC_NS)
    await jt.start()
    return jt, Watch(dut)


def bridge_state(dut):
    return iv(dut.u_dut.st)


async def escape(dut, jt, n, v=0):
    cover_escape(n, bridge_state(dut))
    await jt.escape(n, v)


async def settle():
    await Timer(1, "ns")


def done(w):
    assert not w.contention, f"TMSC driven by both sides at {w.contention[:4]} ns"


@block_test
async def test_offline_after_reset(dut):
    """After the chip reset the bridge is offline: TAP in reset (trst_n 0),
    TMS 1, no TCK, TMSC not driven, whatever TCKC and TMSC do (without
    escapes)."""
    jt, w = await start(dut)
    assert (iv(dut.online), iv(dut.trst_n), iv(dut.tmsc_oe), iv(dut.tms)) == (0, 0, 0, 1)
    for _ in range(60):
        r = await jt.cycle(random.choice([0, 1, None]))
        assert iv(dut.tmsc_oe) == 0 and r in ("0", "1")
    await settle()
    assert w.tck == 0 and iv(dut.online) == 0 and iv(dut.trst_n) == 0
    assert iv(dut.u_tap.st) == TLR
    cover_event("offline_ignores_tckc")
    done(w)


@block_test
async def test_activation(dut):
    """OpenOCD's activation (reset escape, three cycles, selection escape,
    the OScan1 code 0b0000_1000_1100 bit 0 first) brings the bridge
    online and releases trst_n; the TAP is in Test-Logic-Reset with
    IDCODE. Then IDCODE, BYPASS and the IR capture value through OScan1."""
    jt, w = await start(dut)
    await escape(dut, jt, 8)
    for _ in range(3):
        await jt.cycle(0)
    await escape(dut, jt, 6)
    assert iv(dut.online) == 0
    for i in range(12):
        await jt.cycle((ACT >> i) & 1)
    await settle()
    assert iv(dut.online) == 1 and iv(dut.trst_n) == 1
    assert iv(dut.u_tap.st) == TLR and iv(dut.ir) == jtag.IR_IDCODE
    assert w.tck == 0
    cover_act("ok")
    for _ in range(6):
        await jt.clock(1)
    await jt.clock(0)
    assert await jt.shift_dr(0, 32) == IDCODE
    cover_event("idcode")
    assert await jt.shift_ir(0x1F) == 0b00001
    cover_event("ir_capture")
    pat = random.getrandbits(12)
    assert await jt.shift_dr(pat, 13) == pat << 1
    cover_event("bypass")
    done(w)


@block_test
async def test_bad_activation(dut):
    """An activation code with any one bit wrong leaves the bridge offline
    with the TAP in reset; an escape during the code aborts it. The right
    code then works."""
    jt, w = await start(dut)
    await escape(dut, jt, 8)
    for i in range(12):
        await escape(dut, jt, 6)
        code = ACT ^ (1 << i)
        for k in range(12):
            await jt.cycle((code >> k) & 1)
        await settle()
        assert bridge_state(dut) == BR_OFFLINE, f"bit {i} wrong: still {bridge_state(dut)}"
        assert iv(dut.online) == 0 and iv(dut.trst_n) == 0
        cover_act("bad_first" if i == 0 else "bad_last" if i == 11 else "bad_mid")
    await escape(dut, jt, 6)
    for k in range(5):
        await jt.cycle((ACT >> k) & 1)
    await escape(dut, jt, 4)
    await jt.cycle(0)
    await settle()
    assert bridge_state(dut) == BR_OFFLINE
    cover_act("escape_aborts")
    await escape(dut, jt, 7)
    for k in range(12):
        await jt.cycle((ACT >> k) & 1)
    await settle()
    assert iv(dut.online) == 1 and iv(dut.trst_n) == 1
    assert w.tck == 0
    done(w)


async def bit_with_glitches(jt, v, n):
    """One TCKC cycle driving v at the rising edge, then n TMSC edges with
    TCKC high (fewer than 4: not an escape)"""
    jt._drive(v)
    await Timer(jt.half, "ns")
    jt.set_bit(jt.pads, jt.tckc, value=1)
    q = jt.half / 4
    await Timer(q, "ns")
    for _ in range(n):
        v ^= 1
        jt._drive(v)
        await Timer(q, "ns")
    await Timer(q, "ns")
    jt.set_bit(jt.pads, jt.tckc, value=0)


async def online_rti(dut, jt):
    await jt.reset()
    await settle()
    assert iv(dut.online) == 1 and iv(dut.u_tap.st) == RTI


@block_test
async def test_short_escapes(dut):
    """0-3 TMSC edges while TCKC is high are not an escape: the bridge
    takes the value at the rising edge as the bit, so a whole IDCODE scan
    with up to three edges in every nTDI and TMS cycle still works."""
    jt, w = await start(dut)
    await online_rti(dut, jt)
    await jt.clock(1)
    await jt.clock(0)
    await jt.clock(0)
    out = 0
    for i in range(32):
        tms = 1 if i == 31 else 0
        await bit_with_glitches(jt, 1, random.randrange(4))
        n = random.randrange(4)
        cover_escape(n, bridge_state(dut))
        await bit_with_glitches(jt, tms, n)
        out |= (1 if await jt.cycle(None) == "1" else 0) << i
    await jt.clock(1)
    await jt.clock(0)
    assert out == IDCODE, f"{out:#x}"
    assert iv(dut.online) == 1
    cover_event("short_escape_is_a_bit")
    done(w)


@block_test
async def test_deselect_keeps_tap(dut):
    """A deselection escape (4 or 5 edges) takes the bridge offline but
    keeps the TAP out of reset and in its state: TCKC cycles while offline
    give no TCK; after a selection escape and the activation code the IR
    still holds BYPASS."""
    jt, w = await start(dut)
    for n in (4, 5):
        await online_rti(dut, jt)
        assert await jt.shift_ir(0x1F) == 1
        await jt.cycle(1)
        t = w.tck
        await escape(dut, jt, n)
        for _ in range(20):
            await jt.cycle(random.randrange(2))
        await settle()
        assert iv(dut.online) == 0 and iv(dut.trst_n) == 1
        assert w.tck == t and iv(dut.u_tap.st) == RTI and iv(dut.ir) == 0x1F
        await escape(dut, jt, 6)
        for k in range(12):
            await jt.cycle((ACT >> k) & 1)
        await settle()
        assert iv(dut.online) == 1 and iv(dut.ir) == 0x1F
        pat = random.getrandbits(8)
        assert await jt.shift_dr(pat, 9) == pat << 1
        cover_event("tap_kept_deselect")
    done(w)


@block_test
async def test_escapes_online(dut):
    """Escapes from the online state, sent in the TMS cycle (just before
    the TDO cycle): no TCK pulse at that cycle, and the bridge does not
    start driving TMSC (esc_live); 4-5 edges: offline, TAP kept; 6-7:
    selection (the code follows); 8 or more: offline with the TAP held in
    Test-Logic-Reset."""
    jt, w = await start(dut)
    for n in (4, 5, 6, 7, 8, 9, 12):
        await online_rti(dut, jt)
        assert await jt.shift_ir(0x1F) == 1
        await jt.cycle(1)
        t = w.tck
        await escape(dut, jt, n)
        await settle()
        assert iv(dut.tmsc_oe) == 0
        cover_event("esc_live_release")
        await jt.cycle(0)
        await settle()
        assert w.tck == t, f"{n} edges: TCK pulsed"
        cover_event("no_tck_on_escape")
        assert iv(dut.tmsc_oe) == 0 and iv(dut.online) == 0
        if n < 6:
            assert bridge_state(dut) == BR_OFFLINE and iv(dut.trst_n) == 1
        elif n < 8:
            assert bridge_state(dut) == BR_ACTIVATE and iv(dut.trst_n) == 1
            for k in range(1, 12):
                await jt.cycle((ACT >> k) & 1)
            await settle()
            assert iv(dut.online) == 1 and iv(dut.ir) == 0x1F
        else:
            assert bridge_state(dut) == BR_OFFLINE and iv(dut.trst_n) == 0
            assert iv(dut.u_tap.st) == TLR and iv(dut.ir) == jtag.IR_IDCODE
    done(w)


@block_test
async def test_escapes_offline(dut):
    """Escapes while offline: deselection keeps it offline, selection
    starts the activation, reset keeps the TAP in reset. An escape during
    the activation code restarts per its own edge count."""
    jt, w = await start(dut)
    for n in (4, 5, 8, 9):
        await escape(dut, jt, n)
        await jt.cycle(0)
        await settle()
        assert bridge_state(dut) == BR_OFFLINE and iv(dut.trst_n) == 0
    for n in (6, 7):
        await escape(dut, jt, n)
        await jt.cycle(0)
        await settle()
        assert bridge_state(dut) == BR_ACTIVATE
        await escape(dut, jt, 4)
        await jt.cycle(0)
    for n in (5, 6, 7, 8, 10):
        await escape(dut, jt, 6)
        await jt.cycle(0)
        await escape(dut, jt, n)
        await jt.cycle(ACT & 1)
        await settle()
        assert bridge_state(dut) == (BR_ACTIVATE if n in (6, 7) else BR_OFFLINE), n
        if n in (6, 7):
            for k in range(1, 12):
                await jt.cycle((ACT >> k) & 1)
            await settle()
            assert iv(dut.online) == 1
            await escape(dut, jt, 8)
    done(w)


@block_test
async def test_oscan1_timing(dut):
    """One JTAG bit is three TCKC cycles: nTDI, TMS, TDO. TCK pulses once,
    in the TDO cycle, with the TAP's TDI = not nTDI and TMS as sent. The
    bridge drives TMSC (with TDO) from the falling edge before the TDO
    cycle's rising edge to the falling edge after it, and at no other
    time."""
    jt, w = await start(dut)
    await online_rti(dut, jt)
    assert await jt.shift_dr(0, 32) == IDCODE
    log = []

    async def at_tck():
        while True:
            await RisingEdge(dut.tck)
            log.append((iv(dut.tdi), iv(dut.tms)))

    t = cocotb.start_soon(at_tck())
    sent = []
    oe_bad = []
    for b in range(40):
        tdi, tms = random.randrange(2), int(b % 7 == 6)
        sent.append((tdi, tms))
        n0 = w.tck
        await jt.cycle(tdi ^ 1)
        await settle()
        assert iv(dut.tmsc_oe) == 0 and w.tck == n0
        await jt.cycle(tms)
        c = cocotb.start_soon(jt.cycle(None))
        await settle()
        if not iv(dut.tmsc_oe):
            oe_bad.append(b)
        tdo = iv(dut.tdo)
        assert w.tck == n0
        r = await c
        assert r == str(tdo), f"bit {b}: TMSC {r}, TAP TDO {tdo}"
        assert w.tck == n0 + 1
        await settle()
        assert iv(dut.tmsc_oe) == 0
    t.cancel()
    assert not oe_bad, f"TMSC not driven before the TDO cycle in bits {oe_bad}"
    assert log == sent, "TAP TDI/TMS differ from the OScan1 bits"
    cover_event("tck_per_bit")
    cover_event("tdo_window")
    done(w)


@block_test
async def test_reset_mid_scan(dut):
    """A reset escape in the middle of Shift-DR resets the TAP (IDCODE in
    IR again) and takes the bridge offline; after activation IDCODE reads
    correctly."""
    jt, w = await start(dut)
    await online_rti(dut, jt)
    assert await jt.shift_ir(0x1F) == 1
    for b in (1, 0, 0, 0, 0):
        await jt.clock(b)
    await settle()
    assert iv(dut.u_tap.st) == 4
    await escape(dut, jt, 8)
    await jt.cycle(0)
    await settle()
    assert iv(dut.online) == 0 and iv(dut.trst_n) == 0 and iv(dut.ir) == jtag.IR_IDCODE
    cover_event("reset_mid_scan")
    await jt.activate()
    await jt.clock(0)
    assert await jt.shift_dr(0, 32) == IDCODE
    done(w)


@block_test
async def test_rst_n_online(dut):
    """The chip reset takes an online bridge offline and holds the TAP in
    reset; it stays offline until activated again."""
    jt, w = await start(dut)
    await online_rti(dut, jt)
    assert await jt.shift_ir(0x1F) == 1
    dut.rst_n.value = 0
    await Timer(50, "ns")
    assert (iv(dut.online), iv(dut.trst_n), iv(dut.tmsc_oe)) == (0, 0, 0)
    assert iv(dut.ir) == jtag.IR_IDCODE
    dut.rst_n.value = 1
    for _ in range(10):
        await jt.cycle(0)
    await settle()
    assert iv(dut.online) == 0
    cover_event("rst_n_online")
    await online_rti(dut, jt)
    assert await jt.shift_dr(0, 32) == IDCODE
    done(w)
