# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

from dataclasses import dataclass, field

import cocotb
from cocotb.triggers import FallingEdge, Lock, RisingEdge, ReadOnly
from cocotb.utils import get_sim_time
from cocotb_bus.drivers import BusDriver
from cocotb_bus.monitors import BusMonitor


class SbusError(Exception):
    pass


@dataclass
class SbusTxn:
    we: bool
    addr: int
    sel: int = 0xF
    wdata: int = 0
    rdata: int = 0
    err: bool = False
    dbg: bool = False
    t_start: int = 0
    t_end: int = 0
    beats: list = field(default_factory=list)

    @property
    def size(self):
        return {1: "byte", 3: "half", 0xC: "half", 0xF: "word"}.get(
            self.sel, "byte" if bin(self.sel).count("1") == 1 else "other")

    def __str__(self):
        op = "W" if self.we else "R"
        data = self.wdata if self.we else self.rdata
        e = " ERR" if self.err else ""
        return f"{op} {self.addr:#06x} sel={self.sel:x} {data:#010x}{e}"


def header_bits(we, addr, sel, aw):
    hdr = int(we) | (sel & 0xF) << 1 | ((addr >> 2) & ((1 << aw) - 1)) << 5
    return [(hdr >> i) & 1 for i in range(aw + 5)]


def decode_header(bits, aw):
    hdr = sum(b << i for i, b in enumerate(bits[:aw + 5]))
    return bool(hdr & 1), (hdr >> 1) & 0xF, ((hdr >> 5) & ((1 << aw) - 1)) << 2


class SbusDriver(BusDriver):
    """Master side of one SBUS frame lane pair, driving a target directly.

    Signals, named from the master: <name>_tx_vld/<name>_tx carry the request
    to the target, <name>_rx_vld/<name>_rx the response. <name>_dbg, if the
    harness has it, flags the frame as a debug-module access.
    """

    _signals = ["tx_vld", "tx", "rx_vld", "rx"]
    _optional_signals = ["dbg"]

    def __init__(self, entity, name, clock, aw=10, timeout=200_000, **kwargs):
        super().__init__(entity, name, clock, **kwargs)
        self.aw = aw
        self.timeout = timeout
        self.lock = Lock()
        self.bus.tx_vld.value = 0
        self.bus.tx.value = 0
        if hasattr(self.bus, "dbg"):
            self.bus.dbg.value = 0

    async def access(self, we, addr, data=0, sel=0xF, dbg=False):
        async with self.lock:
            return await self._access(we, addr, data, sel, dbg)

    async def _access(self, we, addr, data, sel, dbg):
        if dbg and not hasattr(self.bus, "dbg"):
            raise ValueError("this harness has no dbg input")
        txn = SbusTxn(we=we, addr=addr, sel=sel, wdata=data if we else 0, dbg=dbg)
        bits = header_bits(we, addr, sel, self.aw)
        if we:
            bits += [(data >> i) & 1 for i in range(32)]
        await FallingEdge(self.clock)
        txn.t_start = get_sim_time("ns")
        if hasattr(self.bus, "dbg"):
            self.bus.dbg.value = int(dbg)
        for b in bits:
            self.bus.tx_vld.value = 1
            self.bus.tx.value = b
            await FallingEdge(self.clock)
        self.bus.tx_vld.value = 0
        self.bus.tx.value = 0
        waited = 0
        while not self.bus.rx_vld.value:
            await FallingEdge(self.clock)
            waited += 1
            if waited > self.timeout:
                raise SbusError(f"no response to {txn} after {self.timeout} clocks")
        while self.bus.rx_vld.value:
            txn.beats.append(int(self.bus.rx.value))
            await FallingEdge(self.clock)
        if hasattr(self.bus, "dbg"):
            self.bus.dbg.value = 0
        txn.t_end = get_sim_time("ns")
        if len(txn.beats) == 1:
            txn.err = bool(txn.beats[0])
        else:
            txn.rdata = sum(b << i for i, b in enumerate(txn.beats[:32]))
        return txn

    async def read(self, addr, sel=0xF, dbg=False):
        txn = await self.access(False, addr, sel=sel, dbg=dbg)
        if txn.err:
            raise SbusError(f"error response to {txn}")
        return txn.rdata

    async def write(self, addr, data, sel=0xF, dbg=False):
        txn = await self.access(True, addr, data=data, sel=sel, dbg=dbg)
        if txn.err:
            raise SbusError(f"error response to {txn}")

    async def _driver_send(self, transaction, sync=True):
        await self.access(transaction.we, transaction.addr, transaction.wdata,
                          transaction.sel, transaction.dbg)

    async def ral_read(self, addr, width, accesswidth):
        return await self.read(addr)

    async def ral_write(self, addr, width, accesswidth, data):
        await self.write(addr, data)


class SbusMonitor(BusMonitor):
    """Passive SBUS monitor: rebuilds each frame and its response from the
    two lanes, sampled on the rising clock edge, and hands an SbusTxn to the
    callbacks (coverage, scoreboards, logging)."""

    _signals = ["tx_vld", "tx", "rx_vld", "rx"]
    _optional_signals = ["dbg"]

    def __init__(self, entity, name, clock, aw=10, **kwargs):
        self.aw = aw
        super().__init__(entity, name, clock, **kwargs)

    async def _monitor_recv(self):
        clk = RisingEdge(self.clock)
        while True:
            await clk
            await ReadOnly()
            if not self.bus.tx_vld.value:
                continue
            t0 = get_sim_time("ns")
            dbg = bool(self.bus.dbg.value) if hasattr(self.bus, "dbg") else False
            req = []
            while self.bus.tx_vld.value:
                req.append(int(self.bus.tx.value))
                await clk
                await ReadOnly()
            we, sel, addr = decode_header(req, self.aw)
            wdata = sum(b << i for i, b in enumerate(req[self.aw + 5:self.aw + 37])) if we else 0
            while not self.bus.rx_vld.value:
                await clk
                await ReadOnly()
            rsp = []
            while self.bus.rx_vld.value:
                rsp.append(int(self.bus.rx.value))
                await clk
                await ReadOnly()
            txn = SbusTxn(we=we, addr=addr, sel=sel, wdata=wdata, dbg=dbg,
                          t_start=t0, t_end=get_sim_time("ns"), beats=rsp)
            if len(rsp) == 1:
                txn.err = bool(rsp[0])
            else:
                txn.rdata = sum(b << i for i, b in enumerate(rsp[:32]))
            self._recv(txn)


class SbusTarget:
    """Target model for blocks that master the bus (the DMA, the crossbar's
    target side): takes request frames on <name>_tx_vld/<name>_tx (driven by
    the DUT) and answers on <name>_rx_vld/<name>_rx.

    mem is a dict of word address -> 32-bit value. latency is the number of
    clocks between the end of the request and the response, or a function
    of the transaction. error(txn) -> True answers with an error beat.
    """

    def __init__(self, entity, name, clock, aw=10, mem=None, latency=2, error=None):
        self.clock = clock
        self.tx_vld = getattr(entity, f"{name}_tx_vld")
        self.tx = getattr(entity, f"{name}_tx")
        self.rx_vld = getattr(entity, f"{name}_rx_vld")
        self.rx = getattr(entity, f"{name}_rx")
        self.aw = aw
        self.mem = {} if mem is None else mem
        self.latency = latency
        self.error = error
        self.log = []
        self.rx_vld.value = 0
        self.rx.value = 0
        self._task = cocotb.start_soon(self._run())

    def stop(self):
        self._task.cancel()

    def _merge(self, addr, data, sel):
        word = self.mem.get(addr >> 2, 0)
        for b in range(4):
            if sel >> b & 1:
                word = (word & ~(0xFF << 8 * b)) | (data & (0xFF << 8 * b))
        self.mem[addr >> 2] = word

    async def _run(self):
        clk = RisingEdge(self.clock)
        while True:
            await clk
            await ReadOnly()
            if not self.tx_vld.value:
                continue
            req = []
            while self.tx_vld.value:
                req.append(int(self.tx.value))
                await clk
                await ReadOnly()
            we, sel, addr = decode_header(req, self.aw)
            txn = SbusTxn(we=we, addr=addr, sel=sel, t_start=get_sim_time("ns"))
            if we:
                txn.wdata = sum(b << i for i, b in enumerate(req[self.aw + 5:self.aw + 37]))
            lat = self.latency(txn) if callable(self.latency) else self.latency
            await FallingEdge(self.clock)
            for _ in range(lat):
                await FallingEdge(self.clock)
            txn.err = bool(self.error and self.error(txn))
            if txn.err:
                beats = [1]
            elif we:
                self._merge(addr, txn.wdata, sel)
                beats = [0]
            else:
                txn.rdata = self.mem.get(addr >> 2, 0)
                beats = [(txn.rdata >> i) & 1 for i in range(32)]
            for b in beats:
                self.rx_vld.value = 1
                self.rx.value = b
                await FallingEdge(self.clock)
            self.rx_vld.value = 0
            self.rx.value = 0
            txn.t_end = get_sim_time("ns")
            self.log.append(txn)
