# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import importlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RDL = ROOT / "rdl"


def generate(block, out_dir, params=None):
    """Elaborate rdl/<block>.rdl with systemrdl-compiler and export it with
    peakrdl-python (async callbacks) to out_dir/ral_<block>, plus
    out_dir/ral_<block>.json with the SystemRDL properties of every field
    that the generated model does not carry (onwrite, hw, swmod, ...)."""
    from systemrdl import RDLCompiler
    from systemrdl.node import FieldNode, RegNode
    from peakrdl_python import PythonExporter

    rdlc = RDLCompiler()
    rdlc.compile_file(str(RDL / f"{block}.rdl"), incl_search_paths=[str(RDL)])
    top = rdlc.elaborate(top_def_name=block, inst_name=block, parameters=params or {}).top
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    pkg = f"ral_{block}"
    PythonExporter().export(top, str(out_dir / pkg), asyncoutput=True,
                            skip_test_case_generation=True)

    def name(p):
        return p.name if p is not None and hasattr(p, "name") else p

    props = {}
    for reg in top.descendants(unroll=True):
        if not isinstance(reg, RegNode):
            continue
        for f in reg.fields():
            props[f.get_path()] = {
                "lsb": f.lsb,
                "msb": f.msb,
                "sw": f.get_property("sw").name,
                "hw": f.get_property("hw").name,
                "onwrite": name(f.get_property("onwrite")),
                "onread": name(f.get_property("onread")),
                "swmod": bool(f.get_property("swmod")),
                "swacc": bool(f.get_property("swacc")),
                "hwset": bool(f.get_property("hwset")),
                "hwclr": bool(f.get_property("hwclr")),
                "reset": f.get_property("reset") if isinstance(f.get_property("reset"), int) else None,
            }
    (out_dir / f"{pkg}.json").write_text(json.dumps(props, indent=1))
    return pkg


def _walk(node):
    yield from node.get_registers(unroll=True)
    for sec in node.get_sections(unroll=True):
        yield from _walk(sec)


class Ral:
    """The peakrdl-python model of one block, wired to a bus, with the
    keyword-field helpers that peakrdl-python does not have.

    Attribute access goes to the generated model, so everything it offers
    works unchanged (ral.ctrl.read_fields(), ral.ctrl.write_fields(txie=1)
    as a read-modify-write, ral.ch[1].cfg.mode.write(2), ral.imem.write()).
    Registers reached through the Ral are wrapped in Reg, which adds:

      await ral.ctrl.set(txie=1)             write, no read; other fields 0
      await ral.stat.expect(txe=1, rxv=0)    read, check the named fields
      await ral.stat.wait_for(rxv=1)         poll until the fields match
      v = await ral.stat.get()               read; v.txe, v["txe"], int(v)
      await ral.div.set(0x45, sel=0b0001)    byte-lane write (get takes sel too)

    peakrdl-python renames registers whose name is a Python keyword: a
    register "in" is ral.register_in.
    """

    def __init__(self, block, bus, path=None, cov=None, clock=None):
        path = Path(path or os.environ["RAL_PATH"])
        if str(path / f"ral_{block}") not in sys.path:
            sys.path.insert(0, str(path / f"ral_{block}"))
        reg_model = importlib.import_module(f"{block}.reg_model.{block}")
        lib = importlib.import_module(f"{block}.lib")
        self.props = json.loads((path / f"ral_{block}.json").read_text())
        self.block = block
        self.bus = bus
        self.cov = cov
        self.clock = clock
        callbacks = lib.AsyncCallbackSet(read_callback=self._read, write_callback=self._write)
        self.model = getattr(reg_model, f"{block}_cls")(callbacks=callbacks)
        self.regs = {r.address: r for r in _walk(self.model)}

    def __getattr__(self, name):
        return _wrap(getattr(self.model, name), self)

    def __getitem__(self, idx):
        return _wrap(self.model[idx], self)

    def registers(self):
        for r in self.regs.values():
            yield Reg(r, self)

    def field_props(self, reg, field):
        return self.props[f"{reg.full_inst_name}.{field.inst_name}"]

    async def _read(self, addr, width, accesswidth, sel=0xF):
        if sel == 0xF:
            data = await self.bus.ral_read(addr, width, accesswidth)
        else:
            data = await self.bus.read(addr, sel=sel)
        if self.cov:
            self.cov.sample_reg(self, addr, "rd", data)
        return data

    async def _write(self, addr, width, accesswidth, data, sel=0xF):
        if sel == 0xF:
            await self.bus.ral_write(addr, width, accesswidth, data)
        else:
            await self.bus.write(addr, data, sel=sel)
        if self.cov:
            self.cov.sample_reg(self, addr, "wr", data)


def _wrap(obj, ral):
    if isinstance(obj, (Reg, _Array, _Section)):
        return obj
    if hasattr(obj, "fields") and hasattr(obj, "address"):
        return Reg(obj, ral)
    if hasattr(obj, "get_registers") and not hasattr(obj, "read"):
        return _Section(obj, ral)
    if hasattr(obj, "__getitem__") and not hasattr(obj, "fields") and not hasattr(obj, "read"):
        return _Array(obj, ral)
    return obj


class _Section:
    def __init__(self, sec, ral):
        self._sec = sec
        self._ral = ral

    def __getattr__(self, name):
        return _wrap(getattr(self._sec, name), self._ral)

    def __getitem__(self, idx):
        return _wrap(self._sec[idx], self._ral)


class _Array:
    def __init__(self, arr, ral):
        self._arr = arr
        self._ral = ral

    def __getitem__(self, idx):
        return _wrap(self._arr[idx], self._ral)

    def __len__(self):
        return len(self._arr)

    def __iter__(self):
        for i in range(len(self._arr)):
            yield self[i]

    def __getattr__(self, name):
        return getattr(self._arr, name)


class Value(int):
    """A register value with its fields as attributes."""

    def __new__(cls, value, reg):
        v = super().__new__(cls, value)
        v._fields = {f.inst_name: (value >> f.lsb) & ((1 << f.width) - 1) for f in reg.fields}
        v._name = reg.full_inst_name
        return v

    def __getattr__(self, name):
        try:
            return self._fields[name]
        except KeyError:
            raise AttributeError(f"{self._name} has no field {name}") from None

    def __getitem__(self, name):
        return self._fields[name]

    def __repr__(self):
        inner = ", ".join(f"{k}={v:#x}" for k, v in self._fields.items())
        return f"{self._name}({inner})"


class Reg:
    def __init__(self, reg, ral):
        self._reg = reg
        self._ral = ral

    def __getattr__(self, name):
        return getattr(self._reg, name)

    @property
    def name(self):
        return self._reg.full_inst_name

    def field(self, name):
        for f in self._reg.fields:
            if f.inst_name == name:
                return f
        names = ", ".join(f.inst_name for f in self._reg.fields)
        raise AttributeError(f"{self.name} has no field {name} (fields: {names})")

    def props(self, name):
        return self._ral.field_props(self._reg, self.field(name))

    def pack(self, **fields):
        value = 0
        for k, v in fields.items():
            f = self.field(k)
            v = int(v)
            if v < 0 or v >> f.width:
                raise ValueError(f"{self.name}.{k} = {v:#x} does not fit in {f.width} bits")
            value |= v << f.lsb
        return value

    def reset_value(self):
        value, mask = 0, 0
        for f in self._reg.fields:
            p = self._ral.field_props(self._reg, f)
            if p["reset"] is not None:
                value |= p["reset"] << f.lsb
                mask |= ((1 << f.width) - 1) << f.lsb
        return value, mask

    async def get(self, sel=0xF):
        return Value(await self._ral._read(self._reg.address, self._reg.width,
                                           self._reg.accesswidth, sel), self._reg)

    async def set(self, value=None, /, sel=0xF, **fields):
        if value is not None and fields:
            raise ValueError("give a raw value or fields, not both")
        data = int(value) if value is not None else self.pack(**fields)
        await self._ral._write(self._reg.address, self._reg.width, self._reg.accesswidth,
                               data, sel)

    async def modify(self, **fields):
        """Read-modify-write that leaves write-1-to-clear/set/toggle and
        write-only fields at 0 unless named, so it has no side effect on
        fields it was not asked to change."""
        cur = await self.get()
        value = 0
        for f in self._reg.fields:
            p = self._ral.field_props(self._reg, f)
            if f.inst_name in fields:
                v = fields[f.inst_name]
            elif p["onwrite"] is None and p["sw"] == "rw":
                v = cur[f.inst_name]
            else:
                v = 0
            value |= int(v) << f.lsb
        unknown = set(fields) - {f.inst_name for f in self._reg.fields}
        if unknown:
            self.field(unknown.pop())
        await self.set(value)

    async def expect(self, value=None, /, mask=None, **fields):
        got = await self.get()
        if value is not None:
            m = ((1 << self._reg.width) - 1) if mask is None else mask
            assert (got & m) == (int(value) & m), \
                f"{self.name} = {int(got):#010x}, expected {int(value):#010x} (mask {m:#010x})"
        bad = []
        for k, v in fields.items():
            self.field(k)
            if got[k] != int(v):
                bad.append(f"{k}={got[k]:#x} (expected {int(v):#x})")
        assert not bad, f"{self.name}: " + ", ".join(bad) + f"; read {got!r}"
        return got

    async def wait_for(self, timeout_clks=100_000, poll_clks=0, **fields):
        from cocotb.triggers import ClockCycles
        from cocotb.utils import get_sim_time
        clock = self._ral.clock
        t0 = get_sim_time("ns")
        while True:
            got = await self.get()
            if all(got[k] == int(v) for k, v in fields.items()):
                return got
            if clock is not None and poll_clks:
                await ClockCycles(clock, poll_clks)
            if clock is not None and get_sim_time("ns") - t0 > timeout_clks * self._period():
                want = ", ".join(f"{k}={int(v):#x}" for k, v in fields.items())
                raise AssertionError(f"{self.name}: timed out waiting for {want}; last {got!r}")

    def _period(self):
        return getattr(self._ral, "period_ns", 20)

    def __repr__(self):
        return f"Reg({self.name} @ {self._reg.address:#x})"
