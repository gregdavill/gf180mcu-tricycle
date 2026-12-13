# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import re


def _skipped(name, skip):
    return any(re.fullmatch(s, name) for s in skip)


def _read_side_effect(reg, ral):
    return any(ral.field_props(reg, f)["onread"] or ral.field_props(reg, f)["swacc"]
               for f in reg.fields)


def _bashable(reg, ral):
    for f in reg.fields:
        p = ral.field_props(reg, f)
        if p["sw"] == "rw" and (p["onwrite"] or p["swmod"] or p["swacc"] or p["hwset"]
                                or p["hwclr"] or p["hw"] not in ("r", "na")):
            return False
    return any(ral.field_props(reg, f)["sw"] == "rw" for f in reg.fields)


async def check_reset(ral, skip=()):
    """Read every readable register without read side effects and compare
    each field that has a reset value in the RDL. skip: regexes on the
    register path (e.g. "uart.data")."""
    checked = []
    errors = []
    for reg in ral.registers():
        if _skipped(reg.name, skip) or _read_side_effect(reg, ral):
            continue
        readable = [f for f in reg.fields if ral.field_props(reg, f)["sw"] in ("r", "rw")]
        if not any(ral.field_props(reg, f)["reset"] is not None for f in readable):
            continue
        got = await reg.get()
        for f in readable:
            want = ral.field_props(reg, f)["reset"]
            if want is not None and got[f.inst_name] != want:
                errors.append(f"{reg.name}.{f.inst_name} = {got[f.inst_name]:#x}, reset {want:#x}")
        checked.append(reg.name)
    assert not errors, "reset values:\n  " + "\n  ".join(errors)
    return checked


def _patterns(width):
    full = (1 << width) - 1
    pats = [0, full, 0x55555555 & full, 0xAAAAAAAA & full]
    pats += [1 << i for i in range(width)]
    return list(dict.fromkeys(pats))


async def bit_bash(ral, skip=()):
    """For every register whose read-write fields are plain storage (no
    write side effects, no hardware write), write walking ones and fixed
    patterns into those fields and read them back; read-only fields of the
    same register must not change. Restores the reset value afterwards."""
    bashed = []
    errors = []
    for reg in ral.registers():
        if _skipped(reg.name, skip) or not _bashable(reg, ral) or _read_side_effect(reg, ral):
            continue
        rw = [f for f in reg.fields if ral.field_props(reg, f)["sw"] == "rw"]
        ro = [f for f in reg.fields if ral.field_props(reg, f)["sw"] == "r"]
        before = await reg.get()
        for f in rw:
            for pat in _patterns(f.width):
                value = 0
                for g in rw:
                    value |= (pat if g is f else 0) << g.lsb
                await reg.set(value)
                got = await reg.get()
                for g in rw:
                    want = pat if g is f else 0
                    if got[g.inst_name] != want:
                        errors.append(f"{reg.name}.{g.inst_name} = {got[g.inst_name]:#x} after "
                                      f"writing {want:#x} to it ({f.inst_name} = {pat:#x})")
                for g in ro:
                    if got[g.inst_name] != before[g.inst_name]:
                        errors.append(f"{reg.name}.{g.inst_name} (read-only) changed to "
                                      f"{got[g.inst_name]:#x} on a write")
        reset, _ = reg.reset_value()
        await reg.set(reset)
        bashed.append(reg.name)
    assert not errors, "bit bash:\n  " + "\n  ".join(errors[:40])
    return bashed
