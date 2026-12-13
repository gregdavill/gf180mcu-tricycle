# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import random

import cocotb
from cocotb.triggers import ClockCycles, Edge, FallingEdge, RisingEdge, Timer, with_timeout
from cocotb.utils import get_sim_time
from cocotb_coverage.coverage import CoverCross, CoverPoint
from cocotbext.uart import UartSink, UartSource

import ral_tests
from env import PERIOD_NS, block_test, setup

FCLK = 1e9 / PERIOD_NS
DIVS = [0x0020, 0x0025, 0x00A8, 0x0123, 0x1B20, 0x1B27, 0x2F31, 0x2000]


def in_range(v, b):
    return b[0] <= v <= b[1]


@CoverPoint("uart.func.div_int", xf=lambda d: d >> 4, rel=in_range,
            bins=[(2, 2), (3, 15), (16, 0x1B1), (0x1B2, 0x1B2), (0x1B3, 0xFFF)],
            bins_labels=["min", "small", "mid", "reset", "large"])
@CoverPoint("uart.func.div_frac", xf=lambda d: "zero" if d & 15 == 0 else "frac",
            bins=["zero", "frac"])
@CoverCross("uart.func.div_x_frac", items=["uart.func.div_int", "uart.func.div_frac"])
def cover_div(d):
    pass


def byte_kind(b):
    return {0x00: "0x00", 0xFF: "0xff", 0x55: "0x55", 0xAA: "0xaa"}.get(b, "other")


@CoverPoint("uart.func.tx_byte", xf=byte_kind, bins=["0x00", "0xff", "0x55", "0xaa", "other"])
def cover_tx(b):
    pass


@CoverPoint("uart.func.rx_byte", xf=byte_kind, bins=["0x00", "0xff", "0x55", "0xaa", "other"])
def cover_rx(b):
    pass


EVENTS = ["tx_back_to_back", "tx_write_lost", "rx_overrun", "ovr_clear", "dbg_read",
          "false_start", "framing_error", "full_duplex", "irq_tx", "irq_rx", "byte_lanes"]


@CoverPoint("uart.func.event", bins=EVENTS)
def cover_event(e):
    pass


def baud(div):
    return FCLK * 16 / div


async def start(dut, div=None):
    dut.rxd.value = 1
    env = await setup(dut, "uart")
    if div is not None:
        await set_div(env, div)
    return env


async def set_div(env, div):
    await env.ral.div.set(div)
    cover_div(div)


async def tx_byte(env, b):
    await env.ral.stat.wait_for(txe=1)
    await env.ral.data.set(data=b)
    cover_tx(b)


@block_test
async def test_reset_values(dut):
    env = await start(dut)
    checked = await ral_tests.check_reset(env.ral)
    assert "uart.stat" in checked and "uart.div" in checked
    assert dut.txd.value == 1 and dut.irq_tx.value == 0 and dut.irq_rx.value == 0


@block_test
async def test_bit_bash(dut):
    env = await start(dut)
    bashed = await ral_tests.bit_bash(env.ral)
    assert set(bashed) == {"uart.ctrl", "uart.div"}, bashed


@block_test
async def test_tx_data(dut):
    """Divisors from the minimum up send bytes that a UART receiver at the
    matching baud rate decodes, and the line idles high between them. The
    reset and larger divisors are covered by test_tx_bit_timing."""
    env = await start(dut)
    for div in DIVS[:4]:
        await set_div(env, div)
        sink = UartSink(dut.txd, baud=baud(div), bits=8, stop_bits=1)
        data = [0x00, 0xFF, 0x55, 0xAA] + [random.randrange(256) for _ in range(4)]
        for b in data:
            await tx_byte(env, b)
        await env.ral.stat.wait_for(txbusy=0, timeout_clks=20 * div)
        got = sink.read_nowait(len(data))
        assert list(got) == data, f"div {div:#x}: sent {data}, line carried {list(got)}"
        assert dut.txd.value == 1


@block_test
async def test_tx_bit_timing(dut):
    """The fractional divider: bit k of a frame starts within one clock of
    k * DIV / 16 clocks after the start bit, and every bit is DIV[15:4] or
    DIV[15:4] + 1 clocks long."""
    env = await start(dut)
    for div in DIVS:
        await set_div(env, div)
        edges = []

        async def watch():
            while len(edges) < 10:
                await Edge(dut.txd)
                edges.append(get_sim_time("ns") / PERIOD_NS)

        w = cocotb.start_soon(watch())
        await tx_byte(env, 0x55)
        await with_timeout(w, 12 * div * PERIOD_NS, "ns")
        whole = div >> 4
        for k, t in enumerate(edges):
            ideal = k * div / 16
            assert abs((t - edges[0]) - ideal) <= 1.0, \
                f"div {div:#x}: edge {k} at {t - edges[0]:.1f} clks, ideal {ideal:.2f}"
            if k:
                n = round(t - edges[k - 1])
                assert n in (whole, whole + 1), f"div {div:#x}: bit {k} is {n} clks"


@block_test
async def test_tx_holding_byte(dut):
    """DATA is a holding byte in front of the shift register: two bytes
    written back to back both go out; a write while TXE = 0 is lost."""
    div = 0x400
    env = await start(dut, div)
    sink = UartSink(dut.txd, baud=baud(div))
    await env.ral.data.set(data=0x11)
    cover_tx(0x11)
    await env.ral.stat.wait_for(txe=1)
    await env.ral.stat.expect(txbusy=1)
    await env.ral.data.set(data=0x22)
    cover_tx(0x22)
    await env.ral.stat.expect(txe=0, txbusy=1)
    cover_event("tx_back_to_back")
    await env.ral.data.set(data=0x33)
    cover_event("tx_write_lost")
    await env.ral.stat.wait_for(txbusy=0, timeout_clks=40 * div)
    got = sink.read_nowait(2)
    assert list(got) == [0x11, 0x22]
    await ClockCycles(env.clk, 20 * div)
    assert sink.empty(), "the byte written while TXE = 0 was sent"


@block_test
async def test_rx_data(dut):
    """Bytes at the matching baud rate arrive in DATA with RXV; a DATA read
    clears RXV."""
    env = await start(dut)
    for div in DIVS[:4]:
        await set_div(env, div)
        src = UartSource(dut.rxd, baud=baud(div), bits=8, stop_bits=1)
        for b in [0x00, 0xFF, 0x55, 0xAA, random.randrange(256), random.randrange(256)]:
            await src.write([b])
            await env.ral.stat.wait_for(rxv=1, timeout_clks=20 * div)
            await env.ral.data.expect(data=b)
            cover_rx(b)
            await env.ral.stat.expect(rxv=0, ovr=0)
            await src.wait()


@block_test
async def test_rx_overrun(dut):
    """A second byte before DATA is read sets OVR and is lost; DATA keeps
    the first. OVR clears on a write of 1 only."""
    div = 0x40
    env = await start(dut, div)
    src = UartSource(dut.rxd, baud=baud(div))
    await src.write([0x5A, 0xC3])
    await src.wait()
    await ClockCycles(env.clk, 2 * div)
    await env.ral.stat.expect(rxv=1, ovr=1)
    cover_event("rx_overrun")
    await env.ral.stat.set(ovr=0)
    await env.ral.stat.expect(ovr=1)
    await env.ral.data.expect(data=0x5A)
    cover_rx(0x5A)
    await env.ral.stat.expect(rxv=0, ovr=1)
    await env.ral.stat.set(ovr=1)
    await env.ral.stat.expect(ovr=0)
    cover_event("ovr_clear")


@block_test
async def test_dbg_read_keeps_rxv(dut):
    """A DATA read flagged as a debug-module access returns the byte and
    leaves RXV set."""
    div = 0x30
    env = await start(dut, div)
    src = UartSource(dut.rxd, baud=baud(div))
    await src.write([0x9C])
    await env.ral.stat.wait_for(rxv=1, timeout_clks=20 * div)
    assert (await env.bus.read(0x00, dbg=True)) & 0xFF == 0x9C
    cover_event("dbg_read")
    await env.ral.stat.expect(rxv=1)
    await env.ral.data.expect(data=0x9C)
    await env.ral.stat.expect(rxv=0)


@block_test
async def test_interrupts(dut):
    """irq_tx = TXIE and TXE; irq_rx = RXIE and (RXV or OVR)."""
    div = 0x400
    env = await start(dut, div)
    src = UartSource(dut.rxd, baud=baud(div))
    assert dut.irq_tx.value == 0
    await env.ral.ctrl.set(txie=1)
    await ClockCycles(env.clk, 2)
    assert dut.irq_tx.value == 1
    await env.ral.data.set(data=0x01)
    await env.ral.data.set(data=0x02)
    assert dut.irq_tx.value == 0, "irq_tx with the holding byte full"
    await RisingEdge(dut.irq_tx)
    cover_event("irq_tx")
    await env.ral.ctrl.set(rxie=1)
    await src.write([0x77])
    await with_timeout(RisingEdge(dut.irq_rx), 20 * div * PERIOD_NS, "ns")
    await env.ral.data.get()
    await ClockCycles(env.clk, 2)
    assert dut.irq_rx.value == 0
    await src.write([0x78, 0x79])
    await src.wait()
    await ClockCycles(env.clk, 2 * div)
    await env.ral.data.get()
    await ClockCycles(env.clk, 2)
    assert dut.irq_rx.value == 1, "OVR alone must keep irq_rx"
    await env.ral.stat.set(ovr=1)
    await ClockCycles(env.clk, 2)
    assert dut.irq_rx.value == 0
    cover_event("irq_rx")
    await env.ral.ctrl.set(txie=0, rxie=0)
    await ClockCycles(env.clk, 2)
    assert dut.irq_tx.value == 0


@block_test
async def test_byte_lanes(dut):
    """A byte write changes only its lane; bits [31:16] are not stored and
    read 0."""
    env = await start(dut)
    await env.bus.write(0x0C, 0xFFFF_0045, sel=0b0001)
    await env.ral.div.expect(0x1B45)
    await env.bus.write(0x0C, 0x0000_2200, sel=0b0010)
    await env.ral.div.expect(0x2245)
    await env.bus.write(0x0C, 0xABCD_0000, sel=0b1100)
    assert await env.bus.read(0x0C) == 0x2245
    assert (await env.bus.read(0x0C, sel=0b0010)) & 0xFF00 == 0x2200
    assert (await env.bus.read(0x0C, sel=0b0011)) & 0xFFFF == 0x2245
    await env.bus.write(0x08, 0xFFFF_FFFF)
    assert await env.bus.read(0x08) == 0x3
    cover_event("byte_lanes")


@block_test
async def test_false_start(dut):
    """A low pulse shorter than half a bit is not a start bit; the next
    byte is received normally."""
    div = 0x40
    env = await start(dut, div)
    dut.rxd.value = 0
    await ClockCycles(env.clk, (div >> 5) - 4)
    dut.rxd.value = 1
    await ClockCycles(env.clk, 12 * div // 16)
    await env.ral.stat.expect(rxv=0, ovr=0)
    cover_event("false_start")
    src = UartSource(dut.rxd, baud=baud(div))
    await src.write([0xE1])
    await env.ral.stat.wait_for(rxv=1, timeout_clks=20 * div)
    await env.ral.data.expect(data=0xE1)


@block_test
async def test_framing_error(dut):
    """A frame whose stop bit is 0 is dropped: no RXV, no OVR."""
    div = 0x40
    env = await start(dut, div)
    bit = div * PERIOD_NS / 16
    for v in [0] + [(0xA5 >> i) & 1 for i in range(8)] + [0]:
        dut.rxd.value = v
        await Timer(bit, "ns")
    dut.rxd.value = 1
    await ClockCycles(env.clk, 3 * div // 16)
    await env.ral.stat.expect(rxv=0, ovr=0)
    cover_event("framing_error")
    src = UartSource(dut.rxd, baud=baud(div))
    await ClockCycles(env.clk, 2 * div // 16)
    await src.write([0x3C])
    await env.ral.stat.wait_for(rxv=1, timeout_clks=20 * div)
    await env.ral.data.expect(data=0x3C)


@block_test
async def test_full_duplex(dut):
    """Transmit and receive at the same time, at a fractional divisor, with
    the received bytes read as they arrive."""
    div = 0x0A23
    env = await start(dut, div)
    sink = UartSink(dut.txd, baud=baud(div))
    src = UartSource(dut.rxd, baud=baud(div))
    tx = [random.randrange(256) for _ in range(6)]
    rx = [random.randrange(256) for _ in range(6)]
    await src.write(rx)
    got = []
    for b in tx:
        await tx_byte(env, b)
        while (await env.ral.stat.get()).rxv:
            got.append((await env.ral.data.get()).data)
    while len(got) < len(rx):
        await env.ral.stat.wait_for(rxv=1, timeout_clks=20 * div)
        got.append((await env.ral.data.get()).data)
    for b in got:
        cover_rx(b)
    assert got == rx
    await env.ral.stat.wait_for(txbusy=0, timeout_clks=20 * div)
    assert list(sink.read_nowait(len(tx))) == tx
    await env.ral.stat.expect(ovr=0)
    cover_event("full_duplex")
