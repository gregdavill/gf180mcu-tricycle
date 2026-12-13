# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import cocotb
from cocotb.triggers import RisingEdge

ROTATION = 32


class IrqSerial:
    """Driver for the serial interrupt snapshot (docs/adr/0006): what
    chip_core.sv sends to every core's CLIC on irq_ser / irq_sof.

    A rotation is 32 clocks long. Source i is on irq_ser while the rotation
    index is i, irq_sof is high at index 0. The 32 source bits (sources) are
    sampled once, at index 0, so a source that changes during a rotation shows
    up in the next one. The index runs from the reset release like chip_core's
    counter: index 0 in the first clock after the reset and while the reset is
    low.

      irq = IrqSerial(dut.irq_ser, dut.irq_sof, dut.clk, dut.rst_n)
      irq.raise_(5)            # source 5 high from the next rotation
      irq.clear(5)
      irq.sources = 0x8000_0020
      await irq.rotations(2)   # let two whole rotations go by
      irq.index                # index of the current clock
    """

    def __init__(self, ser, sof, clock, rst_n):
        self.ser = ser
        self.sof = sof
        self.clock = clock
        self.rst_n = rst_n
        self.sources = 0
        self.index = 0
        self.snapshot = 0
        self.rotation = 0
        self._drive()
        self._task = cocotb.start_soon(self._run())

    def stop(self):
        self._task.cancel()

    def raise_(self, *srcs):
        for s in srcs:
            self.sources |= 1 << s

    def clear(self, *srcs):
        for s in srcs:
            self.sources &= ~(1 << s)

    def _drive(self):
        if self.index == 0:
            self.snapshot = self.sources
        self.ser.value = (self.snapshot >> self.index) & 1
        self.sof.value = int(self.index == 0)

    async def _run(self):
        while True:
            await RisingEdge(self.clock)
            if self.rst_n.value == 0:
                self.index = 0
                self.rotation = 0
            else:
                self.index = (self.index + 1) % ROTATION
                if self.index == 0:
                    self.rotation += 1
            self._drive()

    async def rotations(self, n=1):
        target = self.rotation + n
        while self.rotation < target:
            await RisingEdge(self.clock)

    async def until_index(self, idx):
        while True:
            await RisingEdge(self.clock)
            if self.index == idx:
                return
