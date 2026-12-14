# SPDX-FileCopyrightText: © 2025 Project Template Contributors
# SPDX-License-Identifier: Apache-2.0

import os
import re
import sys
import random
import logging
from pathlib import Path

import cocotb
from cocotb.types import LogicArray
from cocotb.handle import *
from cocotb.clock import Clock
from cocotb.utils import get_sim_time
from cocotb.triggers import Timer, Edge, RisingEdge, FallingEdge, ClockCycles, First, ValueChange, with_timeout
from cocotb_tools.runner import get_runner
import tempfile
import subprocess
import shutil

sim = os.getenv("SIM", "icarus")
gl = os.getenv("GL", False)
pdk_root = os.getenv("PDK_ROOT", Path(__file__).resolve().parent / "../gf180mcu")
pdk = os.getenv("PDK", "gf180mcuD")
scl = os.getenv("SCL", "gf180mcu_as_sc_mcu7t3v3")
pad = os.getenv("PAD", "gf180mcu_ocd_io")
sram = os.getenv("SRAM", "flexmem_r1w")
slot = os.getenv("SLOT", "1x0p5")
num_cores = int(os.getenv("NUM_PROC_CORES", "3"))
GDB = os.getenv("GDB") or next(
    (g for g in ("riscv64-none-elf-gdb", "riscv64-unknown-elf-gdb", "gdb-multiarch")
     if shutil.which(g)), "gdb")

hdl_toplevel = "chip_top"

class _GLVector:
    """A vector of the flat gate-level netlist, from its bit nets (MSB first)"""

    def __init__(self, bits):
        self.bits = bits

    @property
    def value(self):
        return LogicArray("".join(str(b.value) for b in self.bits))

    def __len__(self):
        return len(self.bits)


def net(dut, path, width=None):
    """A signal by its RTL path below chip_top ("u_chip_core.u_sysctl.booted",
    "u_chip_core.gen_proc_wrapper[0].u_proc_wrapper..."). RTL: the handle.
    Gate level: the netlist is flat, with the RTL paths kept in escaped net
    names, vectors one net a bit: the net of that name, or a vector of its
    bits [width-1:0] (width: as many bits as found from 0). None if
    synthesis removed or renamed it."""
    if not gl:
        h = dut
        for part in path.split("."):
            m = re.fullmatch(r"(\w+)\[(\d+)\]", part)
            h = getattr(h, m[1])[int(m[2])] if m else getattr(h, part)
        return h

    def get(name):
        try:
            return dut[f"\\{name} "]
        except (KeyError, AttributeError):
            return None

    h = get(path)
    if h is not None:
        return h
    bits = []
    while width is None or len(bits) < width:
        b = get(f"{path}[{len(bits)}]")
        if b is None:
            break
        bits.append(b)
    if not bits or (width is not None and len(bits) < width):
        return None
    return _GLVector(bits[::-1])


def get_packed_field(handle, start, stop=None):
    full_value = handle.value
    if stop is None:
        return full_value[start]
    else:
        return full_value[start:stop]
    
_driven = {}


def set_packed_field(handle, start, stop=None, *, value):
    """Drive bits of a packed inout; other driven bits keep their value"""
    bits = _driven.setdefault(handle._path, {})
    if stop is None:
        bits[start] = value
    else:
        v = LogicArray(value, abs(start - stop) + 1) if isinstance(value, int) else LogicArray(value)
        for i, b in zip(range(min(start, stop), max(start, stop) + 1), reversed(str(v))):
            bits[i] = b
    full_value = LogicArray('z' * len(handle))
    for i, b in bits.items():
        full_value[i] = b
    handle.value = full_value

async def value_change_packed_field(handle, start, stop=None):
    value_changed = False
    while not value_changed:
        old_value = get_packed_field(handle, start, stop)
        await ValueChange(handle)
        new_value = get_packed_field(handle, start, stop)
        value_changed = new_value != old_value

async def gl_reset_done(dut):
    """Gate level: until the reset pad is released. The flops start with
    the GL_INITREG values, so before the reset (it starts once the test
    has set up its models) the pads drive what those say; the bus models
    ignore that (RTL: X, which they ignore anyway)."""
    if gl:
        while str(dut.rst_n_PAD.value) != "1":
            await ValueChange(dut.rst_n_PAD)


async def wait_level(handle, bit, level):
    """Wait until one bit of a packed signal is at a level (0/1)"""
    while str(get_packed_field(handle, bit)) != str(level):
        await ValueChange(handle)

RV_PREFIX = os.environ.get("RV_PREFIX") or next(
    (p for p in ("riscv64-unknown-elf-", "riscv64-none-elf-") if shutil.which(p + "gcc")),
    "riscv64-unknown-elf-")


FW = Path(__file__).resolve().parent.parent / "fw"


def gcc_compile_c(c_src: str, ld="sram", defines=None, rom=False, march="rv32ic"):
    """A C program with fw/link/crt0.S and fw/lib/muldiv.S, linked with
    fw/link/<ld>.ld, for rv32ic. rom: the boot ROM's routines instead of
    muldiv.S (fw/link/rom_syms.ld, fw/lib/rom.h). Returns (binary,
    {symbol: (addr, size)})."""
    tmp = tempfile.TemporaryDirectory()
    try:
        work = Path(tmp.name)
        src, elf, out = work / "prog.c", work / "prog.elf", work / "prog.bin"
        src.write_text(c_src)
        cmd = [RV_PREFIX + "gcc", f"-march={march}", "-mabi=ilp32", "-Os", "-fomit-frame-pointer",
               "-ffreestanding", "-I", str(FW / "lib"),
               "-nostdlib", "-ffunction-sections", "-fdata-sections", "-Wl,--gc-sections",
               "-Wl,--no-warn-rwx-segments", "-T", str(FW / f"link/{ld}.ld"), "-o", str(elf),
               str(FW / "link/crt0.S"), str(src)]
        cmd += [str(FW / "link/rom_syms.ld")] if rom else [str(FW / "lib/muldiv.S")]
        cmd += [f"-D{k}={v}" for k, v in (defines or {}).items()]
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode != 0:
            raise RuntimeError(f"compile failed: {p.stderr.strip()}")
        subprocess.run([RV_PREFIX + "objcopy", "-O", "binary", str(elf), str(out)], check=True)
        p = subprocess.run([RV_PREFIX + "nm", "-S", str(elf)], capture_output=True, text=True, check=True)
        syms = {}
        for line in p.stdout.splitlines():
            f = line.split()
            if len(f) == 4:
                syms[f[3]] = (int(f[0], 16), int(f[1], 16))
            elif len(f) == 3:
                syms[f[2]] = (int(f[0], 16), 0)
        return out.read_bytes(), syms
    finally:
        tmp.cleanup()


def gcc_compile(asm: str, march="rv32i", info=False, elf=None, ld="sram"):
    tmp = tempfile.TemporaryDirectory()
    try:
        work = Path(tmp.name)
        src = work / "prog.S"
        obj = work / "prog.o"
        out = work / "prog.bin"
        link = FW / f"link/{ld}.ld"
        src.write_text(asm)

        p = subprocess.run([RV_PREFIX + "gcc", "-nostartfiles", f"-march={march}", "-mabi=ilp32", "-I", str(FW / "lib"),
                            "-T", str(link), "-o", str(obj), str(src)],
                            capture_output=True, text=True)
        if p.returncode != 0:
            raise RuntimeError(f"compile failed: {p.stderr.strip()}")

        p = subprocess.run([RV_PREFIX + "objcopy", "-O", "binary", str(obj), str(out)],
                            capture_output=True, text=True)
        if p.returncode != 0:
            raise RuntimeError(f"objcopy failed: {p.stderr.strip()}")
        if elf is not None:
            shutil.copy(obj, elf)
        if not info:
            return out.read_bytes()
        p = subprocess.run([RV_PREFIX + "objdump", "-d", "-M", "no-aliases", str(obj)],
                           capture_output=True, text=True, check=True)
        syms, insns = {}, {}
        for line in p.stdout.splitlines():
            m = re.match(r"^([0-9a-f]+) <(\w+)>:", line)
            if m:
                syms[m.group(2)] = int(m.group(1), 16)
            m = re.match(r"^\s+([0-9a-f]+):\s+([0-9a-f]+)\s+(.*)$", line)
            if m:
                insns[int(m.group(1), 16)] = (int(m.group(2), 16), len(m.group(2)) // 2, m.group(3))
        return out.read_bytes(), syms, insns
    finally:
        tmp.cleanup()

async def set_defaults(dut):
    set_packed_field(dut.bidir_PAD, 35, value = 0b1)

async def enable_power(dut):
    dut.VDD.value = 1
    dut.VSS.value = 0

async def start_clock(clock, freq=50):
    """Start the clock @ freq MHz"""
    c = Clock(clock, 1 / freq * 1000, "ns")
    cocotb.start_soon(c.start())


async def reset(reset, active_low=True, time_ns=1000):
    """Reset dut"""
    cocotb.log.info("Reset asserted...")

    reset.value = not active_low
    await Timer(time_ns, "ns")
    reset.value = active_low

    cocotb.log.info("Reset deasserted.")


async def start_up(dut):
    """Startup sequence"""
    await set_defaults(dut)
    if gl:
        await enable_power(dut)
    await start_clock(dut.clk_PAD)
    await reset(dut.rst_n_PAD)


PAD_CS, PAD_SCK, PAD_IO0, PAD_IO1 = 2, 3, 4, 5
PAD_CS1 = 30
def soc_map():
    """Base addresses from fw/lib/soc_map.h ({"GRAM_BASE": 0x40001000, ...})"""
    text = (Path(__file__).resolve().parent.parent / "fw/lib/soc_map.h").read_text()
    return {m[1]: int(m[2], 16) for m in re.finditer(r"^#define\s+(\w+_BASE)\s+(0x[0-9A-Fa-f]+)", text, re.M)}


SOC = soc_map()
ROM = SOC["ROM_BASE"]
IDCODE = 0x1000_1001



def rom_word(off):
    """A word of the boot ROM image (src/core/boot_rom.hex)"""
    hexf = Path(__file__).resolve().parent.parent / "src/core/boot_rom.hex"
    b = [int(ln.split("//")[0], 16) for ln in hexf.read_text().splitlines() if ln.split("//")[0].strip()]
    return int.from_bytes(bytes(b[off:off + 4]), "little")

async def boot_wait(dut, extra=0):
    """Until the boot ROM has set SYSCTL BOOT.BOOTED (just before it writes
    the run mask to RUN and jumps to core 0's image), then 2000 + extra
    clks"""
    booted = net(dut, "u_chip_core.u_sysctl.booted")
    for _ in range(1000):
        if str(booted.value) == "1":
            break
        await ClockCycles(dut.clk_PAD, 500)
    else:
        raise AssertionError("boot: BOOTED not set")
    if 2000 + extra > 0:
        await ClockCycles(dut.clk_PAD, 2000 + extra)


def gram_peek(dut, addr):
    """A GRAM word read straight from the four byte macros' arrays (RTL
    simulation only), in zero simulated time; None while any bit is X"""
    assert not gl, "gram_peek needs the RTL hierarchy"
    i = ((addr - SOC["GRAM_BASE"]) >> 2) & 0x1FF
    g = dut.u_chip_core.u_gram.g_mem
    v = [g[b].u_mem.u_mem.g_mem.u_mem.mem[i].value for b in range(4)]
    if not all(x.is_resolvable for x in v):
        return None
    return sum(int(x) << (8 * b) for b, x in enumerate(v))


async def gram_wait(dut, addr, value, clks=4_000_000, step=1000):
    """Until GRAM word addr reads value (RTL simulation), polled every step
    clks; the clks waited"""
    for n in range(0, clks, step):
        if gram_peek(dut, addr) == value:
            return n
        await ClockCycles(dut.clk_PAD, step)
    raise AssertionError(f"GRAM {addr:#x} != {value:#x} after {clks} clks")


async def blank_wait(dut):
    """Blank flash (or a fault): until core 0 waits in its ROM loop (the
    same fetch address over 1000 clks); BOOTED stays 0"""
    for _ in range(400):
        await ClockCycles(dut.clk_PAD, 500)
        pcs = []
        for _ in range(3):
            pcs.append(await fetch_pc(dut, 0))
            await ClockCycles(dut.clk_PAD, 333)
        if len(set(pcs)) == 1 and ROM <= pcs[0] < ROM + 0x800:
            return pcs[0]
    raise AssertionError("core 0 did not reach the ROM wait loop")


def boot_monitor(dut):
    """Boot time from now (the reset release), in clks: the cores released
    (the RUN write after BOOTED is set) and core 0's first fetch from its
    image (SRAM, local address < 0x170); with core 0's ROM fetch
    latencies. Returns (marks, latencies), filled as the boot goes on.
    Gate level: core 0's bus is not in the netlist; nothing is measured
    (marks stays empty)."""
    marks, rom_lat = {}, []
    if gl:
        return marks, rom_lat
    run = dut.u_chip_core.core_run
    booted = dut.u_chip_core.u_sysctl.booted
    core0 = dut.u_chip_core.gen_proc_wrapper[0].u_proc_wrapper.u_proc.servile

    async def boot_time():
        n, t, run0 = 0, None, None
        while "first" not in marks:
            await RisingEdge(dut.clk_PAD)
            n += 1
            stb, ack = int(core0.wb_ibus_stb.value), int(core0.wb_ibus_ack.value)
            if stb and t is None:
                t, adr = 0, int(core0.wb_ibus_adr.value)
            if t is not None:
                t += 1
                if ack:
                    if adr >> 12 == ROM >> 12:
                        rom_lat.append(t)
                    t = None
            r = int(run.value)
            if str(booted.value) == "1" and "released" not in marks:
                run0 = r if run0 is None else run0
                if r != run0 or (stb and int(core0.wb_ibus_adr.value) < 0x170):
                    marks["released"] = n
            if "released" in marks and stb and int(core0.wb_ibus_adr.value) < 0x170:
                marks["first"] = n

    cocotb.start_soon(boot_time())
    return marks, rom_lat


FLASH_ID = 0xEF4018
FLASH_T_PP_NS, FLASH_T_SE_NS, FLASH_T_BE_NS = 10_000, 50_000, 100_000


async def spi_flash(dut, image, base=PAD_CS, log=None, state=None):
    """SPI flash, single lane, mode 0, zero delay, modelled on a W25Q128JV:
    READ 03h, RDID 9Fh, RDSR 05h (WIP bit 0, WEL bit 1), WREN 06h, WRDI
    04h, PAGE PROGRAM 02h (needs WEL; bits only go 1 -> 0; the address
    wraps in its 256-byte page), SECTOR ERASE 20h (4 KB), BLOCK ERASE 52h
    (32 KB) and D8h (64 KB), each needing WEL. Program and erase start at
    CS high and keep WIP set for FLASH_T_*_NS; only RDSR works meanwhile.
    Bytes past the image read 0xFF. With a bytearray image it is a RAM (an
    SPI PSRAM): 02h writes it at once, no WEL, addresses wrap. log
    collects (command, address); state (a dict) exposes the memory as
    state["mem"]."""
    cs, sck_pad, io0, io1 = base, base + 1, base + 2, base + 3
    ram = isinstance(image, bytearray)
    mem = image if ram else bytearray(image)
    st = {"wel": False, "busy_until": 0}
    if state is not None:
        state["mem"] = mem

    def pad(bit):
        return str(get_packed_field(dut.bidir_PAD, bit))

    async def sck(level):
        """Wait for SCK at a level; False if CS goes high first"""
        while True:
            if pad(cs) != "0":
                return False
            if pad(sck_pad) == str(level):
                return True
            await ValueChange(dut.bidir_PAD)

    async def rx(n):
        """n bits in on IO0, MSB first; None if CS goes high first"""
        v = 0
        for _ in range(n):
            if not await sck(1):
                return None
            v = (v << 1) | (pad(io0) == "1")
            if not await sck(0):
                return None
        return v

    async def tx(b):
        """A byte out on IO1, MSB first; False if CS goes high"""
        for i in range(8):
            set_packed_field(dut.bidir_PAD, io1, value=(b >> (7 - i)) & 1)
            if not (await sck(1)) or not (await sck(0)):
                return False
        return True

    def rd(a):
        return mem[a % len(mem)] if ram else (mem[a] if a < len(mem) else 0xFF)

    def wr(a, b):
        if ram:
            mem[a % len(mem)] = b
            return
        if a >= len(mem):
            mem.extend(b"\xff" * (a + 1 - len(mem)))
        mem[a] &= b

    def busy():
        return get_sim_time("ns") < st["busy_until"]

    set_packed_field(dut.bidir_PAD, io1, value=1)
    await gl_reset_done(dut)
    while True:
        await wait_level(dut.bidir_PAD, cs, 0)
        op = await rx(8)
        start = None
        if op is not None and busy() and op != 0x05:
            op = None
        if op in (0x03, 0x02, 0x20, 0x52, 0xD8):
            addr = await rx(24)
            if addr is not None and log is not None:
                log.append((op, addr))
            if addr is None:
                op = None
        elif op is not None and log is not None:
            log.append((op, None))
        if op == 0x03:
            while await tx(rd(addr)):
                addr += 1
        elif op == 0x9F:
            for b in FLASH_ID.to_bytes(3, "big"):
                if not await tx(b):
                    break
        elif op == 0x05:
            while await tx(int(busy()) | int(st["wel"]) << 1):
                pass
        elif op == 0x06:
            st["wel"] = True
        elif op == 0x04:
            st["wel"] = False
        elif op == 0x02 and (ram or st["wel"]):
            data = []
            while (b := await rx(8)) is not None:
                data.append(b)
            if ram:
                for k, b in enumerate(data):
                    wr(addr + k, b)
            else:
                page = addr & ~0xFF
                for k, b in enumerate(data[-256:]):
                    wr(page | ((addr + k) & 0xFF), b)
                start = FLASH_T_PP_NS
        elif op in (0x20, 0x52, 0xD8) and not ram and st["wel"]:
            size = {0x20: 4096, 0x52: 32768, 0xD8: 65536}[op]
            a0 = addr & ~(size - 1)
            if a0 < len(mem):
                end = min(a0 + size, len(mem))
                mem[a0:end] = b"\xff" * (end - a0)
            start = FLASH_T_SE_NS if op == 0x20 else FLASH_T_BE_NS
        set_packed_field(dut.bidir_PAD, io1, value=1)
        await wait_level(dut.bidir_PAD, cs, 1)
        if start is not None:
            st["wel"] = False
            st["busy_until"] = get_sim_time("ns") + start


def blink(core):
    """Core program: toggle GPIO B pin 7 + core"""
    return f"""
#define GPIO_BASE 0x40004000
.globl _start
_start: li	a0, GPIO_BASE
        li	t0, {1 << (7 + core)}
        sw	t0, 0x14(a0)    # DIR_SET
bl1:    sw	t0, 0x0c(a0)    # OUT_TOG
        li	t2, 3
time1:	addi	t2, t2, -1
        bnez	t2, time1
        j	bl1
"""


@cocotb.test()
async def test_boot(dut):
    """Boot ROM loads every core from SPI flash; each toggles its GPIO"""

    logger = logging.getLogger("my_testbench")
    logger.setLevel(logging.INFO)

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    images = [(k, gcc_compile(blink(k))) for k in range(num_cores)]
    flash = mkflash.build(images)
    logger.info(f"{num_cores} cores, flash image {len(flash)} bytes")
    cocotb.start_soon(spi_flash(dut, flash))

    await start_up(dut)

    edges = [0] * num_cores

    async def count(k):
        while True:
            await value_change_packed_field(dut.bidir_PAD, 39 + k)
            edges[k] += 1

    for k in range(num_cores):
        cocotb.start_soon(count(k))

    marks, rom_lat = boot_monitor(dut)
    t0 = get_sim_time("ns")
    await boot_wait(dut, -2000)
    if gl:
        logger.info(f"boot: BOOTED set within {(get_sim_time('ns') - t0) / 20:.0f} clks "
                    "(500 clk polling) of the reset release")
    else:
        while "first" not in marks:
            await ClockCycles(dut.clk_PAD, 100)
        sizes = [len(d) for _, d in images]
        logger.info(f"boot ({num_cores} images of {sizes} bytes): every core released "
                    f"{marks['released']} clks after reset, core 0's first fetch from its "
                    f"image at {marks['first']} clks")
        logger.info(f"fetch latency ROM (core 0, boot): {len(rom_lat)} fetches, min {min(rom_lat)}, "
                    f"mean {sum(rom_lat) / len(rom_lat):.1f}, max {max(rom_lat)} clks")
    await ClockCycles(dut.clk_PAD, 8000)

    logger.info(f"GPIO B pin 7+k edges at the pads: {edges}")
    run = net(dut, "u_chip_core.core_run", num_cores)
    assert int(run.value) == (1 << num_cores) - 1, f"not every core released: RUN {run.value}"
    for k in range(num_cores):
        assert edges[k] >= 5, f"core {k}: GPIO B pin {7 + k} toggled {edges[k]} times"
    assert str(get_packed_field(dut.bidir_PAD, PAD_CS)) == "1", "flash CS left asserted"

    logger.info("Done!")


@cocotb.test()
async def test_blank_flash(dut):
    """Blank flash: core 0 waits in the boot ROM, the other cores stay held,
    BOOTED stays 0, CS is released, nothing else runs"""

    logger = logging.getLogger("my_testbench")
    logger.setLevel(logging.INFO)

    cocotb.start_soon(spi_flash(dut, b"\xff" * 64))
    await start_up(dut)

    edges = 0

    async def count():
        nonlocal edges
        while True:
            await value_change_packed_field(dut.bidir_PAD, 39)
            edges += 1

    cocotb.start_soon(count())
    pc = await blank_wait(dut)
    await ClockCycles(dut.clk_PAD, 20000)
    logger.info(f"core 0 waits at {pc:08x}")
    assert await fetch_pc(dut, 0) == pc, "core 0 left its wait loop"
    assert int(dut.u_chip_core.core_run.value) == 1, "other cores released"
    assert str(dut.u_chip_core.u_sysctl.booted.value) == "0", "BOOTED set"
    assert str(get_packed_field(dut.bidir_PAD, PAD_CS)) == "1", "flash CS left asserted"
    assert edges == 0



@cocotb.test()
async def test_flash_fault(dut):
    """The flash bridge never gets an answer (PSM1's RX stream forced
    empty): the magic read times out into an access fault, and the ROM's
    trap handler leaves core 0 waiting in the ROM, the others held"""
    cocotb.start_soon(spi_flash(dut, b"\xff" * 64))
    br = dut.u_chip_core.u_psm1.u_bridge
    br.rxs_valid.value = Force(0)
    await start_up(dut)
    await blank_wait(dut)
    assert int(br.timeout_f.value), "no bridge timeout"
    assert int(dut.u_chip_core.core_run.value) == 1, "other cores released"
    core = dut.u_chip_core.gen_proc_wrapper[0].u_proc_wrapper.u_proc.servile
    assert int(core.cpu.gen_csr.csr.mcause3_0.value) == 5, "core 0 mcause: load fault"
    br.rxs_valid.value = Release()


async def fetch_pc(dut, k):
    """Core k's pc at its next fetch (the fetch address is only the pc
    while a fetch is in progress)"""
    core = dut.u_chip_core.gen_proc_wrapper[k].u_proc_wrapper.u_proc.servile
    await RisingEdge(dut.clk_PAD)
    for _ in range(20000):
        if int(core.wb_ibus_stb.value):
            return int(core.wb_ibus_adr.value)
        await RisingEdge(dut.clk_PAD)
    raise AssertionError(f"core {k}: no fetch in 20000 clks (dbus adr "
                         f"{int(core.wb_dbus_adr.value):08x}, stb {core.wb_dbus_stb.value})")


PARK_START = """
#include "soc_map.h"
#define GPIO_BASE GPIOB_BASE
.globl _start
_start: li      t0, 400       /* about 30000 clks */
1:      addi    t0, t0, -1
        bnez    t0, 1b
        li      a1, SYSCTL_BASE
        li      t0, 4
        sw      t0, 0x08(a1)    /* RUN_SET: release core 2 */
        li      a0, GPIO_BASE
        li      t0, 0x80
        sw      t0, 0x14(a0)
2:      sw      t0, 0x0c(a0)
        j       2b
"""


@cocotb.test()
async def test_boot_park(dut):
    """Boot records with entries: core 1 runs in place from flash (XIP
    entry), core 2 is loaded but outside the run mask: it stays held until
    core 0 releases it (RUN_SET), then goes straight to MSG[2]"""
    if num_cores < 3:
        return
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    xip = 0x400
    images = [(0, gcc_compile(PARK_START)),
              (1, b"", 0x8000_0000 + xip),
              (2, gcc_compile(blink(2)))]
    flash = mkflash.build(images, run=0b011, blobs={xip: gcc_compile(blink(1))})
    cocotb.start_soon(spi_flash(dut, flash))
    await start_up(dut)

    edges = [0] * 3

    async def count(k):
        while True:
            await value_change_packed_field(dut.bidir_PAD, 39 + k)
            edges[k] += 1

    for k in range(3):
        cocotb.start_soon(count(k))
    await boot_wait(dut, 8000)
    dut._log.info(f"RUN {int(dut.u_chip_core.core_run.value):03b}, edges {edges}")
    assert int(dut.u_chip_core.core_run.value) == 0b011, "core 2 not held"
    assert edges[2] == 0, "core 2 ran before its release"
    assert (await fetch_pc(dut, 1)) >> 28 == 8, "core 1 not running from flash"
    await ClockCycles(dut.clk_PAD, 60000)
    dut._log.info(f"edges {edges}")
    assert edges[0] >= 5 and edges[1] >= 5, f"cores 0/1: {edges}"
    assert edges[2] >= 5, f"core 2 not started by RUN_SET: {edges}"
    assert (await fetch_pc(dut, 2)) < 0x200, "core 2 not in its SRAM"


DEBUG_PROG = """
#define GPIO_BASE 0x40004000
.globl _start
_start: li	a0, GPIO_BASE
        li	t0, 0x80
        sw	t0, 0x14(a0)    # DIR_SET pin 7
        li	s1, 0
loop:   addi	s1, s1, 1
        sw	t0, 0x0c(a0)    # OUT_TOG
        c.nop
odd:    c.addi	s1, 2           # compressed, pc[1] = 1
al32:   lui	t1, 0x12345     # 32-bit, word aligned
        c.nop
mis32:  lui	t2, 0x54321     # 32-bit at a pc[1] = 1 address
        j	loop
"""


PAD_TCKC, PAD_TMSC = 52, 53


def cjtag_pads(dut):
    """cJTAG host on the chip's TCKC/TMSC pads"""
    from jtag import CJtag, TapJtag, Dmi, Debugger
    if not gl:
        TapJtag(dut.u_chip_core).release()
    j = CJtag(dut, dut.bidir_PAD, PAD_TCKC, PAD_TMSC, set_packed_field, get_packed_field)
    return j, Debugger(Dmi(j))


def jtag_pads(dut):
    """JTAG for the tests of what is behind the TAP: four-wire straight
    into the TAP (forcing the cJTAG bridge's outputs) in RTL simulation,
    the cJTAG pads at gate level. test_cjtag covers the bridge."""
    from jtag import TapJtag, Dmi, Debugger
    if gl:
        return cjtag_pads(dut)
    j = TapJtag(dut.u_chip_core)
    return j, Debugger(Dmi(j))


@cocotb.test()
async def test_debug(dut):
    """RISC-V debug over JTAG: run control, registers, memory, triggers"""
    import jtag as J

    logger = logging.getLogger("my_testbench")
    logger.setLevel(logging.INFO)

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    prog, syms, insns = gcc_compile(DEBUG_PROG, march="rv32ic", info=True)
    lui_odd, al32 = syms["mis32"], syms["al32"]
    assert syms["odd"] & 2 and insns[syms["odd"]][1] == 2, f"layout: {syms}"
    assert insns[lui_odd][1] == 4 and lui_odd & 2, f"layout: {syms}"
    assert insns[al32][1] == 4 and not al32 & 2, f"layout: {syms}"
    images = [(0, prog)] + [(k, gcc_compile(blink(k))) for k in range(1, num_cores)]
    flash = mkflash.build(images)
    cocotb.start_soon(spi_flash(dut, flash))

    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await boot_wait(dut)

    await jt.reset()
    await jt.shift_ir(J.IR_IDCODE)
    idcode = await jt.shift_dr(0, 32)
    assert idcode == IDCODE, f"IDCODE {idcode:08x}"
    dtmcs = await dbg.dmi.dtmcs()
    assert dtmcs & 0xF == 1 and (dtmcs >> 4) & 0x3F == 7, f"DTMCS {dtmcs:08x}"

    await dbg.activate()
    st = await dbg.status()
    assert st & 0xF == 3 and st & (1 << 7), f"dmstatus {st:08x}"
    assert (st >> 23) & 3 == 0, f"ndmresetpending/stickyunavail {st:08x}"
    assert st & (1 << 11), "hart 0 not running"
    assert await dbg.dmi.read(J.SBCS) >> 29 == 1
    ctl = await dbg.dmi.read(J.DMCONTROL)
    assert ctl == dbg._ctl(), f"dmcontrol {ctl:08x}"
    await dbg.dmi.write(J.DMCONTROL, dbg._ctl() | (1 << 27) | (1 << 26) | (1 << 5) | (1 << 4))
    assert await dbg.dmi.read(J.DMCONTROL) == ctl, "dmcontrol W1 bits changed something"
    await dbg.dmi.write(J.DMCONTROL, dbg._ctl() | (1 << 5))
    assert await dbg.dmi.read(J.DMCONTROL) == ctl
    st2 = await dbg.status()
    assert st2 == st, f"dmstatus after W1 bits {st2:08x} (was {st:08x})"

    await dbg.halt()
    dcsr = await dbg.read_reg(J.DCSR)
    assert (dcsr >> 28) == 4 and (dcsr >> 6) & 7 == 3 and dcsr & 3 == 3, f"dcsr {dcsr:08x}"
    hw0 = 0x0FFF_7E38
    assert dcsr & hw0 == 0, f"dcsr {dcsr:08x}"
    await dbg.write_reg(J.DCSR, (dcsr | hw0) & ~3)
    assert await dbg.read_reg(J.DCSR) == dcsr, "dcsr hard-wired bits"
    pc = await dbg.read_reg(J.DPC)
    assert pc in insns, f"dpc {pc:x} not an instruction"
    logger.info(f"hart 0 halted at {pc:x}")
    assert await dbg.read_reg(J.MISA) == 0x40000104
    assert await dbg.read_reg(J.MHARTID) == 0

    assert await dbg.read_reg(J.GPR + 10) == 0x40004000
    assert await dbg.read_reg(J.GPR + 5) == 0x80
    assert await dbg.read_reg(J.GPR + 0) == 0
    await dbg.write_reg(J.GPR + 31, 0xDEADBEEF)
    assert await dbg.read_reg(J.GPR + 31) == 0xDEADBEEF
    await dbg.write_reg(J.MSCRATCH, 0x1234_5678)
    assert await dbg.read_reg(J.MSCRATCH) == 0x1234_5678
    assert await dbg.read_reg(J.GPR + 31) == 0xDEADBEEF
    assert await dbg.command((2 << 20) | (1 << 17) | 0x300) == 3, "mstatus: progbuf only"
    assert await dbg.command((2 << 20) | (1 << 17) | 0x342) == 3, "mcause: progbuf only"
    assert await dbg.command((3 << 20) | (1 << 17) | 0x1000) == 2, "64-bit should fail"

    assert await dbg.command((2 << 24) | (2 << 20)) == 2, "abstract memory: not supported"
    assert await dbg.dmi.read(J.DATA1) == 0
    assert (await dbg.dmi.read(J.ABSTRACTCS)) & 0x1F00000F == 0x02000001, "progbufsize 2, datacount 1"
    word0 = int.from_bytes(prog[0:4], "little")
    assert await J.read_mem_pb(dbg, 0) == word0
    await J.write_mem_pb(dbg, 0x100, 0x11223344)
    assert await J.read_mem_pb(dbg, 0x100) == 0x11223344
    await J.write_mem_pb(dbg, 0x101, 0xAA, size=1)
    await J.write_mem_pb(dbg, 0x102, 0xBBCC, size=2)
    assert await J.read_mem_pb(dbg, 0x100) == 0xBBCCAA44
    assert await J.read_mem_pb(dbg, 0x103, size=1) == 0xBB
    assert await J.read_mem_pb(dbg, 0x102, size=2) == 0xBBCC
    await J.write_mem_pb(dbg, 0x104, 0x55667788)

    pc_before = await dbg.read_reg(J.DPC)
    assert await J.read_mem_pb(dbg, ROM) == rom_word(0), "boot ROM word 0"
    assert await J.read_mem_pb(dbg, 0x4000F004) == num_cores, "SYSCTL INFO"
    assert await J.read_mem_pb(dbg, 0x40004010) & 0x80, "GPIO B DIR"
    await J.write_mem_pb(dbg, 0x108, 0xA5A5_5A5A)
    assert await J.read_mem_pb(dbg, 0x108) == 0xA5A5_5A5A
    assert await J.run_progbuf(dbg, 0x0FF0000F, 0x0000100F) == 0, "fence; fence.i"
    mstatus = await J.read_csr_pb(dbg, 0x300)
    assert mstatus & 0x1800 == 0x1800, f"mstatus {mstatus:08x}"
    assert await J.read_csr_pb(dbg, 0xF14) == 0, "mhartid via csrr"
    assert await dbg.read_reg(J.DPC) == pc_before, "progbuf moved the pc"
    s0, s1 = await dbg.read_reg(J.S0), await dbg.read_reg(J.S1)
    await dbg.write_reg(J.MTVEC, 0x00F0_0000)
    await dbg.write_reg(J.S0, 0x100)
    assert await J.run_progbuf(dbg, J.lw(9, 8, 1)) == 3, "trap should give cmderr 3"
    assert await dbg.read_reg(J.DPC) == pc_before
    assert await J.read_csr_pb(dbg, 0x342) == 4, "mcause: load address misaligned"
    assert await dbg.read_reg(J.MTVAL) == 0x101, "mtval"
    for addr, store, what in ((0x82000000, False, "empty memory window (crossbar)"),
                              (0x82000004, True, "empty memory window (crossbar)"),
                              (0x83000000, False, "empty memory window (crossbar)"),
                              (0xC0011000, False, "outside the regions (master)"),
                              (0x40011000, True, "adr[29:16] != 0 (master)")):
        await dbg.write_reg(J.S0, addr)
        insn = J.sw(9, 8) if store else J.lw(9, 8)
        assert await J.run_progbuf(dbg, insn) == 3, f"access fault at {addr:08x} ({what})"
        mcause = await J.read_csr_pb(dbg, 0x342)
        assert mcause == (7 if store else 5), f"mcause {mcause} at {addr:08x} ({what})"
        assert await dbg.read_reg(J.MTVAL) == addr, f"mtval at {addr:08x}"
        assert await dbg.read_reg(J.DPC) == pc_before
    assert await J.read_mem_pb(dbg, 0x4000F004) == num_cores, "bus still works"
    await dbg.write_reg(J.S0, s0)
    await dbg.write_reg(J.S1, s1)
    await dbg.dmi.write(J.PROGBUF0, J.lw(9, 8))
    await dbg.dmi.write(J.PROGBUF1, J.EBREAK)
    await dbg.dmi.write(J.DATA0, 0x104)
    assert await dbg.command((2 << 20) | (1 << 18) | (1 << 17) | (1 << 16) | J.S0) == 0
    assert await dbg.read_reg(J.S1) == 0x55667788
    await dbg.write_reg(J.S0, s0)
    await dbg.write_reg(J.S1, s1)

    await dbg.write_reg(J.DCSR, (await dbg.read_reg(J.DCSR)) | 4)
    seen = []
    for _ in range(14):
        await dbg.resume()
        await dbg.wait_status(9)
        dcsr = await dbg.read_reg(J.DCSR)
        assert (dcsr >> 6) & 7 == 4, f"step cause {dcsr:08x}"
        seen.append(await dbg.read_reg(J.DPC))
    logger.info("steps: " + " ".join(f"{a:x}" for a in seen))
    loop_body = [a for a in sorted(insns) if syms["loop"] <= a <= al32 + 4]
    assert all(a in insns for a in seen)
    assert set(loop_body) <= set(seen), "step missed instructions"
    s1 = await dbg.read_reg(J.GPR + 9)
    await dbg.write_reg(J.DCSR, (await dbg.read_reg(J.DCSR)) & ~4)

    assert await dbg.read_reg(J.TINFO) == 0x0100_0040
    await dbg.write_reg(J.TSELECT, 2)
    assert await dbg.read_reg(J.TSELECT) != 2, "only two triggers"
    await dbg.write_reg(J.TSELECT, 1)
    assert await dbg.read_reg(J.TINFO) == 0x0100_0040
    tdata1 = (6 << 28) | (1 << 27) | (1 << 12) | (1 << 6) | (1 << 2)
    off = (6 << 28) | (1 << 27)
    await dbg.write_reg(J.TDATA1, 0)
    assert await dbg.read_reg(J.TDATA1) == 6 << 28, "tdata1 = 0"
    await dbg.write_reg(J.TDATA2, 0x1234_5679)
    assert await dbg.read_reg(J.TDATA2) == 0x1234_5679, "tdata2 holds 32 bits"
    for wr, rd, what in (
            (tdata1, tdata1, "supported"),
            (tdata1 | (1 << 22), tdata1 | (1 << 22), "hit0"),
            (tdata1 | (1 << 26) | (1 << 25) | (3 << 23) | (1 << 11) | (7 << 3), tdata1,
             "uncertain, hit1, vs, vu, chain, uncertainen, s, u: 0"),
            (tdata1 | (2 << 7), off, "match 2"),
            (tdata1 | (1 << 0), off, "load"),
            (tdata1 | (1 << 1), off, "store"),
            (tdata1 | (1 << 21), off, "select 1"),
            (tdata1 | (3 << 16), off, "size 3"),
            (tdata1 | (2 << 12), off, "action 3"),
            ((tdata1 & ~(0xF << 12)) | (8 << 12), off, "action 8"),
            (tdata1 ^ (6 << 28) ^ (2 << 28), off, "type 2"),
            (tdata1 | (15 << 28), off, "type 15"),
            (tdata1 & ~(1 << 27), 6 << 28, "action 1 needs dmode 1"),
            ((6 << 28) | (1 << 6) | (1 << 2), (6 << 28) | (1 << 6) | (1 << 2), "action 0")):
        await dbg.write_reg(J.TDATA1, wr)
        got = await dbg.read_reg(J.TDATA1)
        assert got == rd, f"tdata1 {what}: wrote {wr:08x} read {got:08x}, want {rd:08x}"
    assert await dbg.read_reg(J.TDATA2) == 0x1234_5679, "tdata1 writes changed tdata2"
    await dbg.write_reg(J.TDATA1, 0)
    await dbg.write_reg(J.TSELECT, 0)
    await dbg.write_reg(J.TCONTROL, 0xFFFF_FFFF)
    assert await dbg.read_reg(J.TCONTROL) == 0x88
    await dbg.write_reg(J.TCONTROL, 0)
    assert await dbg.read_reg(J.TCONTROL) == 0
    assert await dbg.command((2 << 20) | (1 << 17) | 0x7A3) == 3, "tdata3: not implemented"
    assert await dbg.command((2 << 20) | (1 << 17) | 0x7B2) == 3, "dscratch0: not implemented"

    for t, adr in ((0, lui_odd), (1, al32)):
        await dbg.write_reg(J.TSELECT, t)
        await dbg.write_reg(J.TDATA1, tdata1)
        await dbg.write_reg(J.TDATA2, adr)
        assert await dbg.read_reg(J.TDATA1) == tdata1
    await dbg.write_reg(J.DPC, syms["loop"])
    for want in (al32, lui_odd, al32):
        await dbg.resume()
        await dbg.wait_status(9)
        dcsr = await dbg.read_reg(J.DCSR)
        pc = await dbg.read_reg(J.DPC)
        assert (dcsr >> 6) & 7 == 2 and pc == want, f"trigger: cause {(dcsr >> 6) & 7} pc {pc:x}"
    await dbg.write_reg(J.TSELECT, 0)
    assert (await dbg.read_reg(J.TDATA1)) & (3 << 22) == 1 << 22, "hit0 (before)"
    for t in (0, 1):
        await dbg.write_reg(J.TSELECT, t)
        await dbg.write_reg(J.TDATA1, 0)

    await dbg.write_reg(J.DCSR, (await dbg.read_reg(J.DCSR)) | (1 << 15))
    for adr, size, insn in ((syms["odd"], 2, 0x9002), (al32, 4, 0x00100073)):
        orig = await J.read_mem_pb(dbg, adr, size)
        await J.write_mem_pb(dbg, adr, insn, size)
        await dbg.resume()
        await dbg.wait_status(9)
        dcsr = await dbg.read_reg(J.DCSR)
        pc = await dbg.read_reg(J.DPC)
        assert (dcsr >> 6) & 7 == 1 and pc == adr, f"ebreak: cause {(dcsr >> 6) & 7} pc {pc:x}"
        await J.write_mem_pb(dbg, adr, orig, size)

    for start, stop in ((0, syms["loop"]), (lui_odd, al32)):
        await dbg.write_reg(J.DPC, start)
        await dbg.write_reg(J.TSELECT, 0)
        await dbg.write_reg(J.TDATA1, tdata1)
        await dbg.write_reg(J.TDATA2, stop)
        await dbg.resume()
        await dbg.wait_status(9)
        pc = await dbg.read_reg(J.DPC)
        assert pc == stop, f"dpc write {start:x}: stopped at {pc:x}, wanted {stop:x}"
        await dbg.write_reg(J.TDATA1, 0)

    await dbg.resume()
    assert await dbg.command((2 << 20) | (1 << 17) | 0x1000) == 4

    if num_cores > 1:
        await dbg.select(1)
        st = await dbg.status()
        assert st & (1 << 11), "hart 1 not running"
        await dbg.halt()
        assert await dbg.read_reg(J.MHARTID) == 1
        assert await dbg.read_reg(J.GPR + 10) == 0x40004000
        await dbg.resume()
    await dbg.select(num_cores)
    assert (await dbg.status()) & (1 << 14), "nonexistent hart"
    await dbg.select(0)

    await dbg.control(setresethaltreq=1)
    await dbg.control(hartreset=1)
    assert (await dbg.status()) & (1 << 12), "unavailable in reset"
    await dbg.control()
    await dbg.wait_status(9)
    st = await dbg.status()
    assert st & (1 << 18), "havereset"
    await dbg.control(ackhavereset=1, clrresethaltreq=1)
    dcsr = await dbg.read_reg(J.DCSR)
    pc = await dbg.read_reg(J.DPC)
    assert (dcsr >> 6) & 7 == 5 and pc == ROM, f"reset halt: cause {(dcsr >> 6) & 7} pc {pc:x}"
    await dbg.resume()

    await dbg.control(ndmreset=1)
    st = await dbg.status()
    assert st & (1 << 24) and st & (1 << 12), f"ndmresetpending {st:08x}"
    await dbg.control()
    st = await dbg.wait_status(24, 0)
    assert st & 0xF == 3, f"dmstatus after ndmreset {st:08x}"
    edges = 0

    async def count():
        nonlocal edges
        while True:
            await value_change_packed_field(dut.bidir_PAD, 39)
            edges += 1

    cocotb.start_soon(count())
    await boot_wait(dut, 10000)
    assert edges >= 4, f"no toggles after ndmreset ({edges})"
    logger.info(f"debug test done, {dbg.dmi.busy_retries} DMI busy retries, s1 {s1}")


TRIG_PROG = """
#define TSELECT  0x7a0
#define TDATA1   0x7a1
#define TDATA2   0x7a2
#define TINFO    0x7a4
#define TCONTROL 0x7a5
#define BP       ((6 << 28) | (1 << 6) | (1 << 2))  /* mcontrol6, m, execute, action 0 */
.globl _start
_start: li      s1, 0x40001300
        la      t0, handler
        csrw    mtvec, t0
        li      s2, 0               /* func runs */
        li      s3, 0               /* breakpoint traps */
        addi    s4, s1, 0x40        /* mcause of other traps */
        csrr    t0, TINFO
        sw      t0, 0(s1)
        csrr    t0, TCONTROL
        sw      t0, 4(s1)
        csrw    TSELECT, zero
        li      t0, BP | (1 << 27) | (1 << 12)  /* dmode, action 1: not from M-mode */
        csrw    TDATA1, t0
        csrr    t0, TDATA1
        sw      t0, 8(s1)
        csrw    TDATA1, zero
        la      t0, func
        csrw    TDATA2, t0
        li      t0, BP
        csrw    TDATA1, t0
        csrr    t0, TDATA1
        sw      t0, 12(s1)
        csrr    t0, TDATA2
        sw      t0, 16(s1)
        call    func                /* mte = 0 (reset): no trap */
        sw      s3, 20(s1)
        csrsi   TCONTROL, 8         /* mte */
        call    func                /* breakpoint */
        call    func                /* again: mret gave mte back */
        csrr    t0, TCONTROL
        sw      t0, 24(s1)
again:  csrw    TDATA1, zero
        call    func                /* disabled */
        csrr    t0, 0x7b0           /* dcsr outside Debug Mode: illegal */
        csrr    t0, 0x7a3           /* tdata3: illegal */
        sw      s2, 28(s1)
        sw      s3, 32(s1)
        li      t0, 1
        sw      t0, 60(s1)
1:      j       1b

        .option push
        .option norvc
func:   addi    zero, zero, 0       /* 4 bytes: the handler skips it */
        .option pop
        addi    s2, s2, 1
        ret

handler:
        csrr    t1, mcause
        li      t2, 3
        bne     t1, t2, 2f
        addi    s3, s3, 1
        csrr    t1, TCONTROL
        sw      t1, 36(s1)
        csrr    t1, mepc
        sw      t1, 40(s1)
        csrr    t1, mtval
        sw      t1, 44(s1)
        mv      s5, ra
        call    func                /* mte = 0 in the handler: no trap */
        mv      ra, s5
        sw      s3, 48(s1)
        j       3f
2:      sw      t1, 0(s4)
        addi    s4, s4, 4
3:      csrr    t1, mepc
        addi    t1, t1, 4
        csrw    mepc, t1
        mret
"""


@cocotb.test()
async def test_trigger_native(dut):
    """Sdtrig 1.0 from M-mode: trigger CSRs, tdata1 WARL, an action 0
    breakpoint taken once per call (tcontrol.mte/mpte), illegal debug CSRs;
    then havereset after a watchdog reset and after ndmreset"""
    import jtag as J

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    prog, syms, _ = gcc_compile(TRIG_PROG, march="rv32ic_zicsr", info=True)
    func = syms["func"]
    images = [(0, prog)] + [(k, gcc_compile(blink(k))) for k in range(1, num_cores)]
    cocotb.start_soon(spi_flash(dut, mkflash.build(images)))
    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await boot_wait(dut)

    await jt.reset()
    await dbg.activate()
    G = 0x4000_1300
    for _ in range(20):
        await dbg.halt()
        if await J.read_mem_pb(dbg, G + 60) == 1:
            break
        await dbg.resume()
        await ClockCycles(dut.clk_PAD, 5000)
    else:
        raise AssertionError("trigger program did not finish")
    r = {o: await J.read_mem_pb(dbg, G + o) for o in range(0, 0x48, 4)}
    dut._log.info(" ".join(f"{o:x}:{v:x}" for o, v in r.items()))
    assert r[0] == 0x0100_0040, f"tinfo {r[0]:08x}"
    assert r[4] == 0, f"tcontrol after reset {r[4]:x}"
    assert r[8] == 6 << 28, f"M-mode dmode/action 1 write: tdata1 {r[8]:08x}"
    assert r[12] == (6 << 28) | (1 << 6) | (1 << 2), f"tdata1 {r[12]:08x}"
    assert r[16] == func, f"tdata2 {r[16]:x}"
    assert r[20] == 0, "breakpoint with mte = 0"
    assert r[32] == 2, f"{r[32]} breakpoint traps, want 2"
    assert r[36] == 0x80, f"tcontrol in the handler {r[36]:x} (mpte 1, mte 0)"
    assert r[40] == func and r[44] in (0, func), f"mepc {r[40]:x} mtval {r[44]:x}"
    assert r[48] == 2, "the trigger fired again inside the handler"
    assert r[24] == 0x88, f"tcontrol after mret {r[24]:x}"
    assert r[28] == 6, f"func ran {r[28]} times"
    assert (r[0x40], r[0x44]) == (2, 2), f"illegal debug CSRs: mcause {r[0x40]}, {r[0x44]}"
    assert await dbg.read_reg(J.TCONTROL) == 0x88

    await dbg.write_reg(J.TSELECT, 0)
    assert await dbg.read_reg(J.TDATA1) == 6 << 28
    assert await dbg.read_reg(J.TDATA2) == func
    await dbg.write_reg(J.TSELECT, 1)
    t1 = (6 << 28) | (1 << 27) | (1 << 12) | (1 << 6) | (1 << 2)
    await dbg.write_reg(J.TDATA1, t1)
    await dbg.write_reg(J.TDATA2, 0x4000_0000)
    await J.write_mem_pb(dbg, G + 60, 0)
    await dbg.write_reg(J.DPC, syms["again"])
    await dbg.resume()
    await ClockCycles(dut.clk_PAD, 20000)
    await dbg.halt()
    assert await J.read_mem_pb(dbg, G + 60) == 1, "program did not finish again"
    assert await dbg.read_reg(J.TSELECT) == 1
    assert await dbg.read_reg(J.TDATA1) == t1, "M-mode wrote a dmode 1 trigger"
    save = await dbg.read_reg(J.S0)
    await dbg.write_reg(J.S0, 0)
    await dbg.write_reg(J.TSELECT, 1)
    assert await J.run_progbuf(dbg, 0x7A141073) == 0
    assert await dbg.read_reg(J.TDATA1) == 6 << 28, "csrw tdata1 in the program buffer"
    await dbg.write_reg(J.TDATA1, t1)
    await dbg.write_reg(J.S0, save)
    assert await J.read_csr_pb(dbg, 0x7A1) == t1, "csrr tdata1 in the program buffer"
    assert await J.read_csr_pb(dbg, 0x7B0) >> 28 == 4, "csrr dcsr in the program buffer"
    await dbg.write_reg(J.TDATA1, 0)
    await dbg.write_reg(J.TSELECT, 0)

    sc = dut.u_chip_core.u_sysctl
    await dbg.control(ackhavereset=1)
    st = await dbg.status()
    assert not st & (1 << 18), f"havereset after ack {st:08x}"
    SYS = 0x4000_F000
    assert int(sc.cause.value) == 0
    await J.write_mem_pb(dbg, SYS + 0x24, 100)
    await J.write_mem_pb(dbg, SYS + 0x20, 0x5A00_0001)
    await dbg.resume()
    assert not int(sc.wdt_rst.value) and int(sc.cause.value) == 0, "watchdog reset too early"
    await with_timeout(RisingEdge(sc.wdt_rst), 2, "ms")
    await ClockCycles(dut.clk_PAD, 50)
    st = await dbg.status()
    assert st & (1 << 18) and st & (1 << 19), f"havereset after a watchdog reset {st:08x}"
    assert not st & (1 << 24), "ndmresetpending after a watchdog reset"
    await dbg.control(ackhavereset=1)
    assert not (await dbg.status()) & (1 << 18)
    await dbg.control(ndmreset=1)
    await dbg.control()
    st = await dbg.wait_status(24, 0)
    assert st & (1 << 18), f"havereset after ndmreset {st:08x}"


@cocotb.test()
async def test_flash_mem(dut):
    """Flash at 0x8000_0000 through PSM1 and its bridge (set up by the boot
    ROM): word, byte and halfword reads, dropped writes, a READ command"""
    import jtag as J

    logger = logging.getLogger("my_testbench")
    logger.setLevel(logging.INFO)

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    flash = mkflash.build([(k, gcc_compile(blink(k))) for k in range(num_cores)])
    flash_log = []
    cocotb.start_soon(spi_flash(dut, flash, log=flash_log))

    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await boot_wait(dut)
    await jt.reset()
    await dbg.activate()
    await dbg.halt()

    def le(buf, off, n=4):
        return int.from_bytes(buf[off:off + n], "little")

    for off in (0, 4, 0x40, len(flash) - 4):
        got = await J.read_mem_pb(dbg, 0x8000_0000 + off)
        assert got == le(flash, off), f"flash +{off:x}: {got:08x}, commands {flash_log[-4:]}"
    assert await J.read_mem_pb(dbg, 0x8000_0007, size=1) == flash[7]
    assert await J.read_mem_pb(dbg, 0x8000_0006, size=2) == le(flash, 6, 2)
    await J.write_mem_pb(dbg, 0x8000_0000, 0)
    assert await J.read_mem_pb(dbg, 0x8000_0000) == le(flash, 0)
    await J.write_mem_pb(dbg, 0x4000_8010, 0x0300_0010)
    await J.write_mem_pb(dbg, 0x4000_8014, 32 << 8 | 31)
    got = await J.read_mem_pb(dbg, 0x4000_8018)
    assert got == int.from_bytes(flash[0x10:0x14], "big"), f"READ command {got:08x}"
    assert flash_log[-1] == (0x03, 0x10), flash_log[-1]

    await dbg.resume()


async def psram(dut, mem, base=PAD_CS1, log=None, ident=b"\x0d\x5d"):
    """Quad SPI PSRAM (APS6404-class, SPI mode 0) on CS, SCK, IO0-IO3 from
    pad base: 0xEB quad read (6 wait clocks), 0x38 quad write, 0x9F read
    ID (on SO = IO1); other commands are only logged. Outputs change on
    SCK falling. log collects (command, address)."""
    cs, sck = base, base + 1
    io = [base + 2 + i for i in range(4)]

    def pad(bit):
        return str(get_packed_field(dut.bidir_PAD, bit))

    def drive(nib):
        for i in range(4):
            set_packed_field(dut.bidir_PAD, io[i], value="z" if nib is None else (nib >> i) & 1)

    def nibble():
        return sum((pad(io[i]) == "1") << i for i in range(4))

    drive(None)
    await gl_reset_done(dut)
    while True:
        await wait_level(dut.bidir_PAD, cs, 0)
        n, op, addr, prev = 0, 0, 0, pad(sck)
        while pad(cs) == "0":
            await ValueChange(dut.bidir_PAD)
            cur = pad(sck)
            if pad(cs) != "0":
                break
            if prev == "0" and cur == "1":
                if n < 8:
                    op = (op << 1) | (pad(io[0]) == "1")
                elif op in (0xEB, 0x38) and n < 14:
                    addr = (addr << 4) | nibble()
                elif op == 0x9F and n < 32:
                    addr = (addr << 1) | (pad(io[0]) == "1")
                elif op == 0x38:
                    k = n - 14
                    a = (addr + k // 2) % len(mem)
                    mem[a] = ((nibble() << 4) | (mem[a] & 0xF)) if k % 2 == 0 else \
                        ((mem[a] & 0xF0) | nibble())
                n += 1
                if log is not None and (n == 8 and op not in (0xEB, 0x38, 0x9F) or
                                        n == 14 and op in (0xEB, 0x38) or n == 32 and op == 0x9F):
                    log.append((op, addr))
            elif prev == "1" and cur == "0":
                if op == 0xEB and n >= 20:
                    k = n - 20
                    b = mem[(addr + k // 2) % len(mem)]
                    drive(b >> (4 if k % 2 == 0 else 0) & 0xF)
                elif op == 0x9F and n >= 32:
                    k = n - 32
                    bit = ident[(k // 8) % len(ident)] >> (7 - k % 8) & 1
                    set_packed_field(dut.bidir_PAD, io[1], value=bit)
            prev = cur
        drive(None)


def psm_psram_setup(prog, flash_off, in_dly):
    """Core 0 program: copy the PSM program from flash (PSM1's memory window)
    into PSM0's IMEM, configure PSM0 for fw/psm/psram.s and the bridge,
    then run bursts on 0x8100_0000 (sequential writes and reads, a burst
    across a 1 KB page, a burst with CS_MAX = 1) and park. Read results go
    to SRAM 0x150 (above the code), a done flag to 0x160."""
    start = prog.labels["start"]
    execctrl = 127 << 8 | start << 16
    shiftctrl = 0b11 | in_dly << 24
    pinctrl = 2 | 3 << 5 | 2 << 10 | 2 << 15 | 3 << 20
    sidectrl = 1 | 0 << 5 | 0b11 << 20 | 0b10 << 24
    return f"""
#define PSM   0x40005000
#define BR    0x40006000
#define RAM   0x81000000
.globl _start
_start: li      a0, 0x80000000 + {flash_off}
        li      a1, PSM + 0x400
        li      a2, {len(prog.words)}
copy:   lw      t0, 0(a0)
        sw      t0, 0(a1)
        addi    a0, a0, 4
        addi    a1, a1, 4
        addi    a2, a2, -1
        bnez    a2, copy
        li      a1, PSM
        li      t0, {execctrl}
        sw      t0, 0x20(a1)
        li      t0, {shiftctrl}
        sw      t0, 0x24(a1)
        li      t0, {pinctrl}
        sw      t0, 0x28(a1)
        li      t0, {sidectrl}
        sw      t0, 0x2C(a1)
        li      t0, 0x3C                /* sync bypass: IO0-IO3 */
        sw      t0, 0x54(a1)
        li      t0, 1                   /* CTRL.EN (STREAM: the bridge, reset) */
        sw      t0, 0x00(a1)
        li      a1, 0x40003000          /* GPIO A ALT: PSM1 pins 0-5, PSM0 pins 0-1 */
        li      t0, 0xC00000FC
        sw      t0, 0x88(a1)
        li      a1, 0x40004000          /* GPIO B ALT: PSM0 pins 2-5 */
        li      t0, 0xF
        sw      t0, 0x88(a1)
        li      a1, BR
        li      t0, 0xB                 /* EN, SEQ_EN, PAGE 1 KB */
        sw      t0, 0x00(a1)
        li      a0, RAM + 0x200         /* 4 sequential writes, read back */
        li      t0, 0x01020304
        li      t1, 0x01020304
        li      a2, 4
wr:     sw      t0, 0(a0)
        add     t0, t0, t1
        addi    a0, a0, 4
        addi    a2, a2, -1
        bnez    a2, wr
        li      a0, RAM + 0x200
        li      a3, 0x150
        li      a2, 4
rd:     lw      t0, 0(a0)
        sw      t0, 0(a3)
        addi    a0, a0, 4
        addi    a3, a3, 4
        addi    a2, a2, -1
        bnez    a2, rd
        li      a0, RAM + 0x3F8         /* across the 1 KB page */
        li      a2, 4
pg:     lw      t0, 0(a0)
        addi    a0, a0, 4
        addi    a2, a2, -1
        bnez    a2, pg
        li      t0, 1                   /* CS_MAX 1: every access a new run */
        sw      t0, 0x0C(a1)
        li      a0, RAM + 0x200
        lw      t0, 0(a0)
        lw      t0, 4(a0)
        sw      zero, 0x0C(a1)
        li      t0, 1                   /* done flag */
        sw      t0, 0x160(zero)
done:   j       done
"""


@cocotb.test()
async def test_psm_psram(dut):
    """PSRAM at 0x8100_0000 through the PSM memory bridge and fw/psm/psram.s
    on PSM0: core 0 loads and configures it from flash and runs bursts
    (sequential runs, page break, CS_MAX), then over JTAG: byte and
    halfword writes, reads, a read ID command, and the timeout with the
    PSM stopped"""
    import jtag as J

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src/psm/tools"))
    import mkflash
    from psm.asm import assemble

    src = (Path(__file__).resolve().parent.parent / "fw/psm/psram.s").read_text()
    prog = assemble(re.sub(r"\.define IDLE \d+", ".define IDLE 1023", src))
    in_dly = int(os.getenv("PSM_IN_DLY", "1"))
    off = 0x400
    flash = mkflash.build([(0, gcc_compile(psm_psram_setup(prog, off, in_dly)))])
    assert len(flash) <= off
    flash += bytes(off - len(flash)) + b"".join(w.to_bytes(4, "little") for w in prog.words)
    cocotb.start_soon(spi_flash(dut, flash))
    rng = random.Random(2)
    ram = bytearray(rng.randrange(256) for _ in range(4096))
    log = []
    cocotb.start_soon(psram(dut, ram, log=log))

    def le(off, n=4):
        return int.from_bytes(ram[off:off + n], "little")

    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)

    for _ in range(60):
        await ClockCycles(dut.clk_PAD, 5000)
        if log[-1:] == [(0xEB, 0x204)] and len(log) > 2:
            break
    await ClockCycles(dut.clk_PAD, 3000)
    await jt.reset()
    await dbg.activate()
    await dbg.halt()
    assert await J.read_mem_pb(dbg, 0x160) == 1, f"setup did not finish, PSRAM commands {log}"

    words = [0x0102_0304 * (k + 1) & 0xFFFF_FFFF for k in range(4)]
    assert [le(0x200 + 4 * k) for k in range(4)] == words, ram[0x200:0x210].hex()
    got = [await J.read_mem_pb(dbg, 0x150 + 4 * k) for k in range(4)]
    assert got == words, [hex(v) for v in got]
    assert log == [(0x38, 0x200), (0xEB, 0x200), (0xEB, 0x3F8), (0xEB, 0x400),
                   (0xEB, 0x200), (0xEB, 0x204)], log

    B = 0x4000_6000
    assert await J.read_mem_pb(dbg, 0x8100_0010) == le(0x10)
    await J.write_mem_pb(dbg, 0x8100_0100, 0x1122_3344)
    await J.write_mem_pb(dbg, 0x8100_0105, 0xAB, size=1)
    await J.write_mem_pb(dbg, 0x8100_010A, 0xCDEF, size=2)
    assert le(0x100) == 0x1122_3344 and ram[0x105] == 0xAB and le(0x10A, 2) == 0xCDEF, \
        ram[0x100:0x10C].hex()
    assert await J.read_mem_pb(dbg, 0x8100_0104) == le(0x104)
    assert await J.read_mem_pb(dbg, 0x8100_0109, size=1) == ram[0x109]
    await J.read_mem_pb(dbg, 0x81AB_CDE4)
    assert log[-1] == (0xEB, 0xABCDE4), log[-1]

    await J.write_mem_pb(dbg, B + 0x10, 0x9F00_0000)
    await J.write_mem_pb(dbg, B + 0x14, 16 << 8 | 31)
    raw = await J.read_mem_pb(dbg, B + 0x18)
    so = 0
    for k in range(16):
        so = so << 1 | (raw >> (31 - 2 * k) & 1)
    assert so == 0x0D5D, f"read ID {so:04x} (raw {raw:08x})"

    def jal0(off):
        o = off & 0x1F_FFFF
        return ((o >> 20 & 1) << 31 | (o >> 1 & 0x3FF) << 21 | (o >> 11 & 1) << 20
                | (o >> 12 & 0xFF) << 12 | 0x6F)

    code = [0x0012_8293] * 6 + [jal0(-24)]
    ram[0x300:0x300 + 4 * len(code)] = b"".join(w.to_bytes(4, "little") for w in code)
    core = None if gl else dut.u_chip_core.gen_proc_wrapper[0].u_proc_wrapper.u_proc.servile
    T0 = J.GPR + 5
    t0_save, dpc_save = await dbg.read_reg(T0), await dbg.read_reg(J.DPC)
    cs_max = await J.read_mem_pb(dbg, B + 0x0C)
    for cm in (0, 1):
        await J.write_mem_pb(dbg, B + 0x0C, cm)
        await dbg.write_reg(J.DPC, 0x8100_0300)
        lat, t, run = [], None, [True]

        async def monitor():
            nonlocal t
            while run[0]:
                await RisingEdge(dut.clk_PAD)
                stb, ack = int(core.wb_ibus_stb.value), int(core.wb_ibus_ack.value)
                if stb and t is None:
                    t = 0
                if t is not None:
                    t += 1
                    if ack:
                        if int(core.wb_ibus_adr.value) >> 24 == 0x81:
                            lat.append(t)
                        t = None

        if gl:
            await dbg.write_reg(T0, 0)
            await dbg.resume()
            await ClockCycles(dut.clk_PAD, 20000)
            await dbg.halt()
            n = await dbg.read_reg(T0)
            dut._log.info(f"PSRAM code (CS_MAX {cm}): {n} instructions in 20000 clks")
            assert n > 10, f"PSRAM code: {n} instructions"
            continue
        await dbg.resume()
        mon = cocotb.start_soon(monitor())
        await ClockCycles(dut.clk_PAD, 20000)
        run[0] = False
        await mon
        await dbg.halt()
        assert len(lat) > 10, f"PSRAM fetches: {lat}"
        dut._log.info(f"fetch latency PSRAM (CS_MAX {cm}): {len(lat)} fetches, min {min(lat)}, "
                      f"mean {sum(lat) / len(lat):.1f}, max {max(lat)} clks")
    await J.write_mem_pb(dbg, B + 0x0C, cs_max)
    await dbg.write_reg(T0, t0_save)
    await dbg.write_reg(J.DPC, dpc_save)

    await J.write_mem_pb(dbg, 0x4000_5000, 0x3000)
    for _ in range(2):
        try:
            await J.read_mem_pb(dbg, 0x8100_0000)
            raise AssertionError("no bus error from the stopped/disabled bridge")
        except J.DebugError:
            pass
        assert await J.read_mem_pb(dbg, B + 0x04) & 1, "STATUS.TIMEOUT"
        assert await J.read_mem_pb(dbg, B + 0x00) & 1 == 0, "CTRL.EN cleared"
    await J.write_mem_pb(dbg, B + 0x04, 1)
    assert await J.read_mem_pb(dbg, B + 0x04) & 1 == 0, "TIMEOUT cleared"


@cocotb.test()
async def test_timer(dut):
    """Bit-serial timer: PWM on GPIO A10 (ALT), ring registers, wrap flag"""
    import jtag as J

    cocotb.start_soon(spi_flash(dut, b"\xff" * 64))
    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await ClockCycles(dut.clk_PAD, 3000)
    await jt.reset()
    await dbg.activate()
    await dbg.halt()

    T = 0x4000_9000
    for c in range(4):
        await J.write_mem_pb(dbg, T + 0x10 * (c + 1) + 0xC, 0x100 + c)
    for c in range(4):
        assert await J.read_mem_pb(dbg, T + 0x10 * (c + 1) + 0xC) == 0x100 + c
    await J.write_mem_pb(dbg, T + 0x18, 9)
    await J.write_mem_pb(dbg, T + 0x1C, 3)
    await J.write_mem_pb(dbg, T + 0x14, 9)
    await J.write_mem_pb(dbg, T + 0x00, 1)
    await J.write_mem_pb(dbg, 0x4000_3088, 0xFC | 1 << 10)

    async def edge(level):
        await wait_level(dut.bidir_PAD, 10, 1 - level)
        await wait_level(dut.bidir_PAD, 10, level)
        return get_sim_time("ns")

    t0 = await with_timeout(edge(1), 50, "us")
    t1 = await with_timeout(edge(0), 50, "us")
    t2 = await with_timeout(edge(1), 50, "us")
    period, high = round((t2 - t0) / 20), round((t1 - t0) / 20)
    assert (period, high) == (160, 48), f"period {period}, high {high} clks"
    assert await J.read_mem_pb(dbg, T + 0x04) & 1, "wrap flag"
    assert 0 <= await J.read_mem_pb(dbg, T + 0x14) <= 9, "CNT in range"


GRAM_FILL = """
#define GRAM  0x40001000
.globl _start
_start: li      s1, GRAM
        li      s2, GRAM + 0x800
        li      s3, 0x9E3779B9  /* pattern: address * 0x10001 ^ s3 */
        mv      a0, s1
1:      slli    t0, a0, 16
        add     t0, t0, a0
        xor     t0, t0, s3
        sw      t0, 0(a0)
        addi    a0, a0, 4
        bne     a0, s2, 1b
        mv      a0, s1
        li      a1, 0           /* mismatches */
2:      slli    t0, a0, 16
        add     t0, t0, a0
        xor     t0, t0, s3
        lw      t1, 0(a0)
        beq     t0, t1, 3f
        addi    a1, a1, 1
3:      addi    a0, a0, 4
        bne     a0, s2, 2b
        li      a0, GRAM + 4
        jal     lanes
        li      a0, GRAM + 0x7F8
        jal     lanes
        li      t0, 0x0BADCAFE  /* through the alias */
        li      a2, GRAM + 0xC00
        sw      t0, 0(a2)
        lw      t1, 0x400(s1)
        beq     t0, t1, 4f
        addi    a1, a1, 1
4:      li      t0, 0x600D0000
        or      t0, t0, a1
        sw      t0, 0(s1)
5:      j       5b

/* Byte lanes of the word at a0: sb and lbu per lane, sh and lhu */
lanes:  li      t0, 0x76543210
        li      t4, 0
6:      sw      t0, 0(a0)
        add     t5, a0, t4
        li      t6, 0xA5
        sb      t6, 0(t5)
        slli    t2, t4, 3
        li      t3, 0xFF
        sll     t3, t3, t2
        not     t3, t3
        and     t3, t0, t3
        sll     t6, t6, t2
        or      t3, t3, t6
        lw      t1, 0(a0)
        beq     t1, t3, 7f
        addi    a1, a1, 1
7:      sw      t0, 0(a0)
        lbu     t1, 0(t5)
        srl     t3, t0, t2
        andi    t3, t3, 0xFF
        beq     t1, t3, 8f
        addi    a1, a1, 1
8:      addi    t4, t4, 1
        li      t6, 4
        bne     t4, t6, 6b
        li      t6, 0xBEEF
        sh      t6, 2(a0)
        lw      t1, 0(a0)
        li      t3, 0xBEEF3210
        beq     t1, t3, 9f
        addi    a1, a1, 1
9:      lhu     t1, 2(a0)
        bne     t1, t6, 10f
        lhu     t1, 0(a0)
        li      t3, 0x3210
        beq     t1, t3, 11f
10:     addi    a1, a1, 1
11:     ret
"""


@cocotb.test()
async def test_gram(dut):
    """Global RAM (0x4000_1000, 2 KB, 32 bits wide in four byte macros):
    a core fills and checks all 512 words, byte and half-word accesses in
    every byte lane at both ends, a write through the alias; from the
    debugger: a word at each end, the alias at +2 KB, a byte write. Logs
    the core's load and store latency."""
    import jtag as J

    logger = logging.getLogger("my_testbench")
    logger.setLevel(logging.INFO)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    images = [(0, gcc_compile(GRAM_FILL))] + [(k, gcc_compile(blink(k))) for k in range(1, num_cores)]
    cocotb.start_soon(spi_flash(dut, mkflash.build(images)))
    G = 0x4000_1000

    lat = {}
    done = [False]

    async def monitor():
        core = dut.u_chip_core.gen_proc_wrapper[0].u_proc_wrapper.u_proc.servile
        while True:
            await RisingEdge(core.o_wb_ext_stb)
            t0 = get_sim_time("ns")
            adr, we = int(core.o_wb_ext_adr.value), int(core.o_wb_ext_we.value)
            fetch = int(core.o_wb_ext_ifetch.value)
            await RisingEdge(core.i_wb_ext_ack)
            if adr >> 12 == G >> 12 and not fetch:
                lat.setdefault("store" if we else "load", []).append(round((get_sim_time("ns") - t0) / 20) + 1)
                if we and adr == G:
                    done[0] = True

    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await boot_wait(dut)
    if gl:
        await jt.reset()
        await dbg.activate()
        for _ in range(20):
            await ClockCycles(dut.clk_PAD, 100000)
            await dbg.halt()
            r = await J.read_mem_pb(dbg, G)
            if r >> 16 == 0x600D:
                break
            await dbg.resume()
        else:
            raise AssertionError(f"core fill/check did not finish: {r:08x}")
    else:
        mon = cocotb.start_soon(monitor())
        for _ in range(100):
            await ClockCycles(dut.clk_PAD, 10000)
            if done[0] and len(lat.get("load", [])) > 512:
                break
        await ClockCycles(dut.clk_PAD, 1000)
        mon.cancel()
        for kind, v in sorted(lat.items()):
            logger.info(f"GRAM {kind} latency: {len(v)} accesses, min {min(v)}, "
                        f"mean {sum(v) / len(v):.1f}, max {max(v)} clks")
        await jt.reset()
        await dbg.activate()
        await dbg.halt()

    r = await J.read_mem_pb(dbg, G)
    assert r == 0x600D_0000, f"core fill/check: {r:08x}"
    await J.write_mem_pb(dbg, G + 0x7FC, 0xFEED_F00D)
    assert await J.read_mem_pb(dbg, G + 0x7FC) == 0xFEED_F00D, "last word"
    assert await J.read_mem_pb(dbg, G + 0xFFC) == 0xFEED_F00D, "alias of the last word"
    await J.write_mem_pb(dbg, G + 0x7FD, 0x11, 1)
    assert await J.read_mem_pb(dbg, G + 0x7FC) == 0xFEED_110D, "byte write"
    assert await J.read_mem_pb(dbg, G + 0x7FE, 2) == 0xFEED, "half-word read"


GPIOB_HI_PROG = """
#define GPIOB 0x40004000
.globl _start
_start: li      s0, GPIOB
        li      s1, 0x30000     /* B16, B17 */
        li      s2, 0xC0000     /* B18, B19 */
        li      s3, 0x8000      /* B15 */
        li      t0, 0xF0000
        sw      t0, 0x30(s0)    /* PD: B16-B19 */
1:      lw      t0, 0x40(s0)    /* IN */
        and     t1, t0, s3
        bnez    t1, 2f
        sw      s1, 0x10(s0)    /* DIR */
        and     t2, t0, s2
        srli    t2, t2, 2
        sw      t2, 0x00(s0)    /* OUT */
        j       1b
2:      sw      s2, 0x10(s0)
        and     t2, t0, s1
        slli    t2, t2, 2
        sw      t2, 0x00(s0)
        j       1b
"""


@cocotb.test()
async def test_gpio_b(dut):
    """GPIO B16-B19 on pads 48-51 (the former DFT pads): outputs follow
    inputs through core 0's firmware, both directions"""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    images = [(0, gcc_compile(GPIOB_HI_PROG))] + [(k, gcc_compile(blink(k))) for k in range(1, num_cores)]
    cocotb.start_soon(spi_flash(dut, mkflash.build(images)))
    set_packed_field(dut.bidir_PAD, 47, value=0)
    set_packed_field(dut.bidir_PAD, 50, 51, value=0)
    await start_up(dut)
    await boot_wait(dut)

    def pads(lo):
        return [str(get_packed_field(dut.bidir_PAD, lo + k)) for k in range(2)]

    for mode, src, dst in ((0, 50, 48), (1, 48, 50)):
        if mode:
            set_packed_field(dut.bidir_PAD, 50, 51, value="zz")
            set_packed_field(dut.bidir_PAD, 47, value=1)
            await ClockCycles(dut.clk_PAD, 2000)
        for v in (1, 2, 3, 0):
            set_packed_field(dut.bidir_PAD, src, src + 1, value=v)
            await ClockCycles(dut.clk_PAD, 2000)
            exp = [str(v & 1), str(v >> 1)]
            assert pads(dst) == exp, f"mode {mode}: pads {dst}-{dst + 1} {pads(dst)}, driven {v}"



GPIO_IRQ_PROG = """
#include "gpio.h"
#define CLIC  0xC0000000
.globl _start
_start: li      s0, CLIC
        li      s1, GRAM_BASE
        li      s2, GPIOB_BASE
        li      s3, GPIOA_BASE
        sw      zero, 0x700(s1) /* interrupt count */
        la      t0, handler
        csrw    mtvec, t0
        li      t0, 1 << 18     /* B18: rising edge, line 1 */
        sw      t0, GPIO_IRQ_CFG(1, GPIO_IRQ_RISE)(s2)
        li      t0, 1 << 24     /* A24: falling edge, line 3 */
        sw      t0, GPIO_IRQ_CFG(3, GPIO_IRQ_FALL)(s3)
        li      t0, (1 << GPIOB_IRQ(1)) | (1 << GPIOA_IRQ(3))
        sw      t0, 0x80(s0)    /* CLIC IE */
        li      t0, 0x80        /* mie.MTIE, mstatus.MIE */
        csrs    mie, t0
        csrsi   mstatus, 8
        li      t0, 1 << 19     /* B19 high: ready */
        sw      t0, GPIO_OUT_SET(s2)
        sw      t0, GPIO_DIR_SET(s2)
1:      j       1b

        .align  2
handler:
        lw      t0, 0x700(s1)
        slli    t1, t0, 4
        add     t1, t1, s1
        csrr    t2, mcause
        sw      t2, 0x704(t1)
        lw      t2, 0x88(s0)    /* NEXT */
        sw      t2, 0x708(t1)
        lw      t3, GPIO_IRQ_PEND(s2)
        sw      t3, 0x70C(t1)
        sw      t3, GPIO_IRQ_PEND(s2)   /* clear */
        lw      t3, GPIO_IRQ_PEND(s3)
        sw      t3, 0x710(t1)
        sw      t3, GPIO_IRQ_PEND(s3)
        addi    t0, t0, 1
        sw      t0, 0x700(s1)
        lw      t2, 0x88(s0)    /* NEXT: a fresh rotation, the line too */
        mret
"""


@cocotb.test()
async def test_gpio_irq(dut):
    """GPIO pin interrupts: one-clock pulses on B18 (rising edge, GPIO B
    line 1) and A24 (falling edge, GPIO A line 3) reach core 0 through the
    CLIC; IRQ_PEND write-1-to-clear"""
    import jtag as J

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    images = [(0, gcc_compile(GPIO_IRQ_PROG, march="rv32ic_zicsr"))] + \
        [(k, gcc_compile(blink(k))) for k in range(1, num_cores)]
    cocotb.start_soon(spi_flash(dut, mkflash.build(images)))
    PAD_B18, PAD_B19, PAD_A24 = 50, 51, 24
    set_packed_field(dut.bidir_PAD, PAD_B18, value=0)
    set_packed_field(dut.bidir_PAD, PAD_A24, value=1)
    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await boot_wait(dut, -2000)
    await with_timeout(wait_level(dut.bidir_PAD, PAD_B19, 1), 2, "ms")

    async def pulse(pads, v):
        """One clk at level v on the pads"""
        await FallingEdge(dut.clk_PAD)
        for p in pads:
            set_packed_field(dut.bidir_PAD, p, value=v)
        await FallingEdge(dut.clk_PAD)
        for p in pads:
            set_packed_field(dut.bidir_PAD, p, value=1 - v)
        await ClockCycles(dut.clk_PAD, 4000)

    await pulse([PAD_B18], 1)
    await pulse([PAD_A24], 0)
    set_packed_field(dut.bidir_PAD, PAD_A24, value=1)
    await FallingEdge(dut.clk_PAD)
    set_packed_field(dut.bidir_PAD, PAD_B18, value=1)
    set_packed_field(dut.bidir_PAD, PAD_A24, value=0)
    await FallingEdge(dut.clk_PAD)
    set_packed_field(dut.bidir_PAD, PAD_B18, value=0)
    set_packed_field(dut.bidir_PAD, PAD_A24, value=1)
    await ClockCycles(dut.clk_PAD, 4000)

    await jt.reset()
    await dbg.activate()
    await dbg.halt()
    G = SOC["GRAM_BASE"]
    n = await J.read_mem_pb(dbg, G + 0x700)
    log = [[await J.read_mem_pb(dbg, G + 0x704 + 16 * k + 4 * i) for i in range(4)] for k in range(min(n, 4))]
    dut._log.info("gpio irq log (mcause, NEXT, PEND B, PEND A): " +
                  "; ".join(" ".join(f"{v:x}" for v in e) for e in log))
    assert n == 3, f"{n} interrupts"
    assert log[0] == [0x8000_0007, 21, 1 << 18, 0], "B18 rising edge"
    assert log[1] == [0x8000_0007, 19, 0, 1 << 24], "A24 falling edge"
    assert log[2] == [0x8000_0007, 21, 1 << 18, 1 << 24], "both"
    B, A = SOC["GPIOB_BASE"], SOC["GPIOA_BASE"]
    assert await J.read_mem_pb(dbg, B + 0xA0) == 0 and await J.read_mem_pb(dbg, A + 0xA0) == 0, "PEND cleared"
    assert (await J.read_mem_pb(dbg, 0xC000_0084)) >> 16 & 0xFF == 0, "CLIC GPIO sources clear"
    set_packed_field(dut.bidir_PAD, PAD_B18, value=1)
    await ClockCycles(dut.clk_PAD, 2)
    set_packed_field(dut.bidir_PAD, PAD_B18, value=0)
    await ClockCycles(dut.clk_PAD, 200)
    assert await J.read_mem_pb(dbg, B + 0xA0) == 1 << 18, "PEND while halted"
    assert (await J.read_mem_pb(dbg, 0xC000_0084)) >> 21 & 1, "CLIC source 21 pending"
    await J.write_mem_pb(dbg, B + 0xA0, 1 << 18)
    assert (await J.read_mem_pb(dbg, 0xC000_0084)) >> 21 & 1 == 0, "CLIC source 21 cleared"


CLIC_PROG = """
#define CLIC  0xC0000000
#define TIMER 0x40009000
.globl _start
_start: la      t0, handler
        csrw    mtvec, t0
        li      s0, CLIC
        li      s1, TIMER
        li      s2, 0x154       /* handler log, 0x154-0x16B */
        li      t0, 3           /* timer channel 0: TOP 3, CMP 0, CNT 3, run */
        sw      t0, 0x18(s1)
        sw      zero, 0x1C(s1)
        sw      t0, 0x14(s1)
        li      t0, 1
        sw      t0, 0x00(s1)
        li      t0, 3           /* enable sources 0 (SWI) and 1 (timer 0) */
        sw      t0, 0x80(s0)
        li      t0, 1           /* own software interrupt */
        sw      t0, 0x8C(s0)
wrap:   lw      t0, 0x04(s1)    /* wait for the timer wrap flag */
        andi    t0, t0, 1
        beqz    t0, wrap
        sw      zero, 0x00(s1)  /* stop the timer (the flag stays) */
        lw      t0, 0x88(s0)    /* NEXT with both pending */
        sw      t0, 0x150(zero)
        li      t0, 0x80        /* mie.MTIE, mstatus.MIE */
        csrs    mie, t0
        csrsi   mstatus, 8
done:   j       done

        .align  2               /* mtvec[1:0] is the mode */
handler:
        csrr    t1, mcause
        lw      t0, 0x88(s0)    /* NEXT */
        sw      t0, 0(s2)
        sw      t1, 4(s2)
        addi    s2, s2, 8
        bnez    t0, h_timer
        sw      zero, 0x8C(s0)  /* clear SWI */
        j       h_ret
h_timer:
        li      t1, 0x11        /* clear timer 0 wrap/capture flags */
        sw      t1, 0x04(s1)
h_ret:  mret
"""


@cocotb.test()
async def test_clic(dut):
    """Interrupt controller: level sources into SERV, NEXT, highest first"""
    import jtag as J

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    prog = gcc_compile(CLIC_PROG, march="rv32ic_zicsr")
    assert len(prog) <= 0x150, f"CLIC_PROG ({len(prog)} bytes) overlaps its log"
    images = [(0, prog)] + [(k, gcc_compile(blink(k))) for k in range(1, num_cores)]
    cocotb.start_soon(spi_flash(dut, mkflash.build(images)))
    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await boot_wait(dut, 3000)
    await jt.reset()
    await dbg.activate()
    await dbg.halt()

    C = 0xC000_0000
    assert await J.read_mem_pb(dbg, 0x150) == 1, "NEXT with SWI and timer pending"
    log = [await J.read_mem_pb(dbg, 0x154 + 4 * k) for k in range(5)]
    assert log[:4] == [1, 0x8000_0007, 0, 0x8000_0007], [hex(v) for v in log]
    assert await J.read_mem_pb(dbg, C + 0x88) == 0xFFFF_FFFF, "nothing pending"
    assert await J.read_mem_pb(dbg, C + 0x80) == 3, "IE bitmap"
    assert await J.read_mem_pb(dbg, C + 0x04) == 0xFFC0_0100
    await J.write_mem_pb(dbg, C + 0x8C, 1)
    assert (await J.read_mem_pb(dbg, C + 0x84)) & 1
    assert await J.read_mem_pb(dbg, C + 0x00) == 0xFFC0_0101, "source 0 word"
    if num_cores > 1:
        await dbg.select(1)
        await dbg.halt()
        assert not (await J.read_mem_pb(dbg, C + 0x84)) & 1, "core 1 sees core 0's SWI"
        await dbg.select(0)
    await J.write_mem_pb(dbg, C + 0x8C, 0)
    await J.write_mem_pb(dbg, C + 0x81, 0xA5, size=1)
    assert await J.read_mem_pb(dbg, C + 0x80) == 0xA503



def csr_prog(full):
    prog = """
#define CLIC  0xC0000000
#define GRAM  0x40001000
.globl _start
_start: csrr    t0, mhartid
        slli    t1, t0, 8
        li      s1, GRAM
        add     s1, s1, t1
        sw      t0, 0x00(s1)
        csrr    t0, misa
        sw      t0, 0x04(s1)
"""
    if not full:
        return prog + "done:   j       done\n"
    return prog + """
        la      t0, handler
        csrw    mtvec, t0
        li      s0, CLIC
        csrr    t0, mvendorid
        sw      t0, 0x08(s1)
        csrr    t0, marchid
        sw      t0, 0x0C(s1)
        csrr    t0, mimpid
        sw      t0, 0x10(s1)
        csrr    t0, cycle       /* 0xC00-0xC02: 0, no side effects */
        sw      t0, 0x14(s1)
        csrr    t0, time
        sw      t0, 0x18(s1)
        csrr    t0, instret
        sw      t0, 0x1C(s1)
        csrr    t0, mstatus
        sw      t0, 0x20(s1)
        li      t0, -1
        .word   0xF1429073      /* csrrw x0, mhartid, t0: ignored */
        csrr    t1, mhartid
        sw      t1, 0x24(s1)
        csrw    misa, t0        /* ignored */
        csrr    t1, misa
        sw      t1, 0x28(s1)
        li      t1, 0x5A
        csrw    mscratch, t1
        csrw    mip, t0         /* ignored; was an alias of mscratch */
        csrr    t1, mscratch
        sw      t1, 0x2C(s1)
        li      t0, 1           /* CLIC: enable source 0 (SWI) */
        sw      t0, 0x80(s0)
        csrr    t1, mip
        sw      t1, 0x30(s1)
        sw      t0, 0x8C(s0)    /* SWI pending */
        li      t2, 20
1:      addi    t2, t2, -1
        bnez    t2, 1b
        csrr    t1, mip
        sw      t1, 0x34(s1)
        li      t0, 0x80        /* mie.MTIE reads back, a read keeps it */
        csrs    mie, t0
        csrr    t1, mie
        sw      t1, 0x38(s1)
        csrr    t1, mie
        sw      t1, 0x3C(s1)
        li      s2, 0
        csrsi   mstatus, 8      /* the pending SWI interrupts */
2:      beqz    s2, 2b
        sw      s2, 0x40(s1)
        csrr    t1, mip
        sw      t1, 0x48(s1)
        csrr    t1, mie
        sw      t1, 0x4C(s1)
done:   j       done

        .align  2
handler:
        csrr    t1, mcause
        sw      t1, 0x44(s1)
        sw      zero, 0x8C(s0)  /* clear SWI */
        lw      t1, 0x88(s0)    /* NEXT: a fresh rotation */
        addi    s2, s2, 1
        mret
"""


@cocotb.test()
async def test_csr(dut):
    """mhartid per core, misa, mvendorid/marchid/mimpid and the counters
    read 0 without side effects, writes to read-only CSRs ignored, mip
    follows the CLIC line, mie reads back and interrupts still fire"""
    import jtag as J

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    images = [(k, gcc_compile(csr_prog(k == 0), march="rv32ic_zicsr")) for k in range(num_cores)]
    cocotb.start_soon(spi_flash(dut, mkflash.build(images)))
    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await boot_wait(dut, 20000)
    await jt.reset()
    await dbg.activate()
    await dbg.halt()

    G = 0x4000_1000
    for k in range(num_cores):
        assert await J.read_mem_pb(dbg, G + 0x100 * k) == k, f"mhartid core {k}"
        assert await J.read_mem_pb(dbg, G + 0x100 * k + 4) == 0x4000_0104, f"misa core {k}"
    r = [await J.read_mem_pb(dbg, G + 4 * i) for i in range(0x50 // 4)]
    logging.getLogger("my_testbench").info("csr results: " + " ".join(f"{v:x}" for v in r))
    assert r[2:8] == [0] * 6, "mvendorid, marchid, mimpid, cycle, time, instret"
    assert r[8] == 0x1800, f"mstatus {r[8]:08x} after the counter reads"
    assert r[9] == 0 and r[10] == 0x4000_0104, "writes to mhartid/misa ignored"
    assert r[11] == 0x5A, "mip write changed mscratch"
    assert r[12] == 0 and r[13] == 0x80, f"mip before/after SWI: {r[12]:x} {r[13]:x}"
    assert r[14] == 0x80 and r[15] == 0x80, "mie read back"
    assert r[16] == 1 and r[17] == 0x8000_0007, f"interrupt: count {r[16]}, mcause {r[17]:08x}"
    assert r[18] == 0 and r[19] == 0x80, f"mip after clear {r[18]:x}, mie {r[19]:x}"
    assert await J.read_csr_pb(dbg, 0xF14) == 0
    assert await J.read_csr_pb(dbg, 0x301) == 0x4000_0104
    assert await J.read_csr_pb(dbg, 0x304) == 0x80
    if num_cores > 1:
        await dbg.select(1)
        await dbg.halt()
        assert await J.read_csr_pb(dbg, 0xF14) == 1
        await dbg.select(0)


FETCH_FLASH_OFF = 0x400
FETCH_PROG = f"""
#define GRAM  0x40001000
#define FLASH (0x80000000 + {FETCH_FLASH_OFF})
.globl _start
_start: la      t0, handler
        csrw    mtvec, t0
        li      s1, GRAM
        li      s3, 0
        la      a0, ext_start   /* the external block -> GRAM + 0x200 */
        la      a1, ext_end
        addi    a2, s1, 0x200
1:      lw      t0, 0(a0)
        sw      t0, 0(a2)
        addi    a0, a0, 4
        addi    a2, a2, 4
        bltu    a0, a1, 1b
        mv      a3, s1          /* run it from GRAM */
        addi    t0, s1, 0x200
        jalr    ra, 0(t0)
        addi    a3, s1, 8       /* and from flash */
        li      t0, FLASH
        jalr    ra, 0(t0)
        li      t0, 0x82000000  /* fetch faults: empty window, */
        jalr    ra, 0(t0)
        li      t0, 0xC0000000  /* core-local region, */
        jalr    ra, 0(t0)
        li      t0, 0x50000000  /* outside the regions */
        jalr    ra, 0(t0)
        sw      s3, 0xFC(s1)
        la      t0, ext_spin    /* spin in GRAM */
        la      t1, ext_start
        sub     t0, t0, t1
        add     t0, t0, s1
        addi    t0, t0, 0x200
        jr      t0

        .align  2
handler:
        slli    t2, s3, 4
        add     t2, t2, s1
        csrr    t1, mcause
        sw      t1, 0x100(t2)
        csrr    t1, mepc
        sw      t1, 0x104(t2)
        csrr    t1, mtval
        sw      t1, 0x108(t2)
        addi    s3, s3, 1
        csrw    mepc, ra
        mret

        .align  2
ext_start:                      /* position independent */
        li      t1, 0
        li      t2, 10
2:      c.addi  t1, 1
        addi    t2, t2, -1
        bnez    t2, 2b
        sw      t1, 0(a3)
        c.nop
ext_mis:
        lui     t3, 0x12345     /* 32-bit, pc[1] = 1 */
        sw      t3, 4(a3)
        ret
        .align  2
ext_spin:
        addi    s5, s5, 1
ext_spin_c:
        c.addi  s5, 1
        j       ext_spin
        .align  2
ext_end:
"""


@cocotb.test()
async def test_fetch(dut):
    """Instruction fetch over the serial bus: code in GRAM and in flash (in
    place, through the PSM1 bridge), compressed and misaligned 32-bit
    instructions, instruction access faults (mcause 1), and debug with the
    pc outside the SRAM: halt, step, trigger, ebreak, dpc writes, program
    buffer"""
    import jtag as J

    logger = logging.getLogger("my_testbench")
    logger.setLevel(logging.INFO)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    prog, syms, insns = gcc_compile(FETCH_PROG, march="rv32ic_zicsr", info=True)
    ext0, ext1 = syms["ext_start"], syms["ext_end"]
    assert syms["ext_mis"] & 2 and insns[syms["ext_mis"]][1] == 4, f"layout {syms}"
    spin, spin_c = syms["ext_spin"] - ext0, syms["ext_spin_c"] - ext0
    images = [(0, prog)] + [(k, gcc_compile(blink(k))) for k in range(1, num_cores)]
    flash = mkflash.build(images, blobs={FETCH_FLASH_OFF: prog[ext0:ext1]})
    cocotb.start_soon(spi_flash(dut, flash))

    G, F = 0x4000_1000, 0x8000_0000 + FETCH_FLASH_OFF
    GX = G + 0x200

    core = dut.u_chip_core.gen_proc_wrapper[0].u_proc_wrapper.u_proc.servile
    lat = {}

    async def monitor():
        t = None
        while True:
            await RisingEdge(dut.clk_PAD)
            stb, ack = int(core.wb_ibus_stb.value), int(core.wb_ibus_ack.value)
            if stb and t is None:
                t, adr = 0, int(core.wb_ibus_adr.value)
            if t is not None:
                t += 1
                if ack:
                    region = {0: "SRAM", 4: "GRAM", 8: "flash"}.get(adr >> 28, "other")
                    lat.setdefault(region, []).append(t)
                    t = None

    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await boot_wait(dut)
    mon = cocotb.start_soon(monitor())
    await ClockCycles(dut.clk_PAD, 40000)
    mon.cancel()
    for region, v in sorted(lat.items()):
        logger.info(f"fetch latency {region}: {len(v)} fetches, min {min(v)}, "
                    f"mean {sum(v) / len(v):.1f}, max {max(v)} clks")

    await jt.reset()
    await dbg.activate()
    await dbg.halt()
    pc = await dbg.read_reg(J.DPC)
    assert GX + spin <= pc < GX + ext1 - ext0, f"core 0 at {pc:x}, not in the GRAM loop"

    r = [await J.read_mem_pb(dbg, G + 4 * i) for i in range(4)]
    assert r == [10, 0x1234_5000] * 2, f"GRAM/flash results {[hex(v) for v in r]}"
    assert await J.read_mem_pb(dbg, G + 0xFC) == 3, "three fetch faults"
    for k, target in enumerate((0x8200_0000, 0xC000_0000, 0x5000_0000)):
        cause, epc, tval = [await J.read_mem_pb(dbg, G + 0x100 + 16 * k + 4 * i) for i in range(3)]
        logger.info(f"fetch fault at {target:08x}: mcause {cause}, mepc {epc:08x}, mtval {tval:08x}")
        assert cause == 1 and epc == target, f"fault {k}: mcause {cause}, mepc {epc:08x}"
        assert tval == target, f"fault {k}: mtval {tval:08x}"

    s5 = await dbg.read_reg(J.GPR + 21)
    await dbg.write_reg(J.DCSR, (await dbg.read_reg(J.DCSR)) | 4)
    for _ in range(3):
        await dbg.resume()
        await dbg.wait_status(9)
        pc = await dbg.read_reg(J.DPC)
        assert pc in (GX + spin, GX + spin_c, GX + spin_c + 2), f"step to {pc:x}"
    await dbg.write_reg(J.DCSR, (await dbg.read_reg(J.DCSR)) & ~4)
    assert await dbg.read_reg(J.GPR + 21) != s5, "s5 did not move"

    tdata1 = (6 << 28) | (1 << 27) | (1 << 12) | (1 << 6) | (1 << 2)
    await dbg.write_reg(J.TSELECT, 0)
    await dbg.write_reg(J.TDATA1, tdata1)
    for target in (GX + spin_c, F + spin_c):
        await dbg.write_reg(J.TDATA2, target)
        assert await dbg.read_reg(J.TDATA2) == target
        await dbg.write_reg(J.DPC, target - spin_c + spin)
        assert await dbg.read_reg(J.DPC) == target - spin_c + spin
        await dbg.resume()
        await dbg.wait_status(9)
        dcsr, pc = await dbg.read_reg(J.DCSR), await dbg.read_reg(J.DPC)
        assert (dcsr >> 6) & 7 == 2 and pc == target, f"trigger: cause {(dcsr >> 6) & 7} pc {pc:x}"
        assert await J.read_mem_pb(dbg, G) == 10, "program buffer with the pc outside"
        assert await dbg.read_reg(J.DPC) == target, "program buffer moved the pc"
    await dbg.write_reg(J.TDATA1, 0)

    await dbg.write_reg(J.DCSR, (await dbg.read_reg(J.DCSR)) | (1 << 15))
    orig = await J.read_mem_pb(dbg, GX + spin_c, 2)
    await J.write_mem_pb(dbg, GX + spin_c, 0x9002, 2)
    await dbg.write_reg(J.DPC, GX + spin)
    await dbg.resume()
    await dbg.wait_status(9)
    dcsr, pc = await dbg.read_reg(J.DCSR), await dbg.read_reg(J.DPC)
    assert (dcsr >> 6) & 7 == 1 and pc == GX + spin_c, f"ebreak: cause {(dcsr >> 6) & 7} pc {pc:x}"
    await J.write_mem_pb(dbg, GX + spin_c, orig, 2)
    await dbg.write_reg(J.DCSR, (await dbg.read_reg(J.DCSR)) & ~(1 << 15))
    await dbg.resume()


MBOX_WAIT = """
#define CLIC  0xC0000000
#define GRAM  0x40001000
#define MBOX  0x4000E000
.globl _start
_start: csrr    s4, mhartid
        li      s0, CLIC
        li      s1, GRAM
        li      s2, MBOX
        slli    t0, s4, 4
        add     s3, s1, t0
        sw      zero, 0x308(s3) /* interrupt count */
        la      t0, handler
        csrw    mtvec, t0
        li      t0, 1           /* own doorbell: source 13 + hartid */
        addi    t1, s4, 13
        sll     t0, t0, t1
        sw      t0, 0x80(s0)
        li      t0, 0x80
        csrs    mie, t0
        csrsi   mstatus, 8
1:      addi    s5, s5, 1
        j       1b

        .align  2
handler:
        slli    t0, s4, 2       /* MSG[hartid] */
        add     t0, t0, s2
        lw      t0, 0(t0)
        sw      t0, 0x300(s3)
        csrr    t0, mcause
        sw      t0, 0x304(s3)
        li      t0, 1           /* clear own PEND */
        sll     t0, t0, s4
        sw      t0, 0x48(s2)
        lw      t0, 0x88(s0)    /* NEXT: a fresh rotation */
        lw      t0, 0x308(s3)
        addi    t0, t0, 1
        sw      t0, 0x308(s3)
        mret
"""

MBOX_RING = """
#define GRAM  0x40001000
#define MBOX  0x4000E000
.globl _start
_start: li      s1, GRAM
        li      s2, MBOX
        li      t0, 300
1:      addi    t0, t0, -1      /* let the others set up */
        bnez    t0, 1b
        li      t0, 0xC0DE0001
        sw      t0, 0x04(s2)    /* MSG[1] */
        li      t0, 2
        sw      t0, 0x44(s2)    /* SET: core 1's doorbell */
2:      lw      t0, 0x40(s2)    /* until core 1 clears it */
        andi    t0, t0, 2
        bnez    t0, 2b
        lw      t0, 0x40(s2)
        sw      t0, 0x3F0(s1)
        li      t0, 1
        sw      t0, 0x3F4(s1)
3:      j       3b
"""


@cocotb.test()
async def test_mailbox(dut):
    """Mailbox: MSG words, doorbell from core 0 to core 1 through the CLIC
    (source 14), PEND set/clear; core 2's doorbell stays quiet"""
    import jtag as J

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    wait = gcc_compile(MBOX_WAIT, march="rv32ic_zicsr")
    images = [(0, gcc_compile(MBOX_RING, march="rv32ic_zicsr"))] + [(k, wait) for k in range(1, num_cores)]
    cocotb.start_soon(spi_flash(dut, mkflash.build(images)))
    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await boot_wait(dut, 80000)
    await jt.reset()
    await dbg.activate()
    await dbg.halt()

    G, M = 0x4000_1000, 0x4000_E000
    assert await J.read_mem_pb(dbg, G + 0x3F4) == 1, "core 0 did not finish"
    assert await J.read_mem_pb(dbg, G + 0x3F0) == 0, "PEND after core 1's clear"
    assert await J.read_mem_pb(dbg, G + 0x310) == 0xC0DE_0001, "core 1 read its MSG"
    assert await J.read_mem_pb(dbg, G + 0x314) == 0x8000_0007, "core 1 mcause"
    assert await J.read_mem_pb(dbg, G + 0x318) == 1, "core 1: one interrupt"
    if num_cores > 2:
        assert await J.read_mem_pb(dbg, G + 0x328) == 0, "core 2 interrupted"
    await J.write_mem_pb(dbg, M + 0x08, 0x1234_5678)
    assert await J.read_mem_pb(dbg, M + 0x08) == 0x1234_5678
    await J.write_mem_pb(dbg, M + 0x44, 1)
    assert await J.read_mem_pb(dbg, M + 0x40) == 1
    assert (await J.read_mem_pb(dbg, 0xC000_0084)) >> 13 & 7 == 1, "CLIC source 13 pending"
    await J.write_mem_pb(dbg, M + 0x48, 1)
    assert await J.read_mem_pb(dbg, M + 0x40) == 0


UART_DIV = 0x0208
UART_PROG = f"""
#define CLIC  0xC0000000
#define GRAM  0x40001000
#define UART  0x4000A000
#define GPIOA 0x40003000
.globl _start
_start: li      s0, CLIC
        li      s1, GRAM
        li      s2, UART
        sw      zero, 0x3FC(s1) /* received count */
        li      t0, GPIOA       /* A0/A1 to the UART */
        lw      t1, 0x88(t0)
        ori     t1, t1, 3
        sw      t1, 0x88(t0)
        li      t0, {UART_DIV}
        sw      t0, 0x0C(s2)
        la      t0, handler
        csrw    mtvec, t0
        li      t0, 1 << 5      /* source 5: UART RX */
        sw      t0, 0x80(s0)
        li      t0, 2           /* RXIE */
        sw      t0, 0x08(s2)
        la      a0, msg
1:      lbu     a1, 0(a0)
        beqz    a1, 3f
2:      lw      t0, 0x04(s2)    /* TXE */
        andi    t0, t0, 1
        beqz    t0, 2b
        sw      a1, 0(s2)
        addi    a0, a0, 1
        j       1b
3:      li      t0, 0x80
        csrs    mie, t0
        csrsi   mstatus, 8
4:      j       4b

        .align  2
handler:
        lw      t0, 0(s2)       /* DATA: clears RXV */
        lw      t1, 0x3FC(s1)
        add     t2, s1, t1
        sw      t0, 0x380(t2)
        addi    t1, t1, 4
        sw      t1, 0x3FC(s1)
        addi    t0, t0, 1
5:      lw      t1, 0x04(s2)
        andi    t1, t1, 1
        beqz    t1, 5b
        sw      t0, 0(s2)
        lw      t0, 0x88(s0)    /* NEXT */
        mret
msg:    .asciz  "Hi!"
"""


@cocotb.test()
async def test_uart(dut):
    """UART: TX on A0 at a fractional divisor, RX on A1 with the RX
    interrupt, echo"""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    bit = UART_DIV / 16
    period = 20

    async def uart_rx_byte():
        """Decode one byte at pad 0 (start edge, then mid-bit samples)"""
        await wait_level(dut.bidir_PAD, 0, 0)
        t0 = get_sim_time("ns")
        v = 0
        for i in range(9):
            await Timer(round(t0 + (1.5 + i) * bit * period - get_sim_time("ns")), "ns")
            b = int(str(get_packed_field(dut.bidir_PAD, 0)))
            if i < 8:
                v |= b << i
            else:
                assert b == 1, "stop bit"
        await wait_level(dut.bidir_PAD, 0, 1)
        return v

    async def uart_tx_byte(v):
        for b in [0] + [(v >> i) & 1 for i in range(8)] + [1]:
            set_packed_field(dut.bidir_PAD, 1, value=b)
            await Timer(round(bit * period), "ns")

    images = [(0, gcc_compile(UART_PROG, march="rv32ic_zicsr"))] + \
        [(k, gcc_compile(blink(k))) for k in range(1, num_cores)]
    cocotb.start_soon(spi_flash(dut, mkflash.build(images)))
    set_packed_field(dut.bidir_PAD, 1, value=1)
    await start_up(dut)
    rx = []
    for _ in range(3):
        rx.append(await with_timeout(uart_rx_byte(), 5, "ms"))
    assert bytes(rx) == b"Hi!", f"TX {bytes(rx)}"
    await ClockCycles(dut.clk_PAD, 200)
    for v in (0x55, 0xA3, 0x00):
        await uart_tx_byte(v)
        echo = await with_timeout(uart_rx_byte(), 200, "us")
        assert echo == (v + 1) & 0xFF, f"echo {echo:02x} for {v:02x}"


SPI_PROG = """
#define GRAM  0x40001000
#define SPI   0x4000B000
#define GPIOA 0x40003000
.globl _start
_start: li      s1, GRAM
        li      s2, SPI
        li      t0, GPIOA       /* A26-A29 to the SPI */
        li      t1, 0x3C000000
        sw      t1, 0x8C(t0)    /* ALT_SET */
        li      t0, 2           /* SCK = clk / 6 */
        sw      t0, 0x0C(s2)
        li      a0, 0x600
        li      a2, 0x08        /* mode 0, AUTOCS */
        jal     xfer4
        li      a2, 0x0B        /* mode 3, AUTOCS */
        jal     xfer4
        li      t0, 1 << 26     /* CLIC source 26 enabled */
        li      t1, 0xC0000000
        sw      t0, 0x80(t1)
        li      t0, 0x18        /* AUTOCS, IE */
        sw      t0, 0x08(s2)
        li      t0, 0x5A
        sw      t0, 0(s2)
1:      lw      t0, 0x04(s2)
        andi    t0, t0, 1
        bnez    t0, 1b
        li      t2, 40
2:      addi    t2, t2, -1      /* the CLIC snapshot: < 64 clks */
        bnez    t2, 2b
        lw      t0, 0x84(t1)    /* IP */
        sw      t0, 0x620(s1)
        li      t0, 2           /* DONE clear */
        sw      t0, 0x04(s2)
        li      t2, 40
3:      addi    t2, t2, -1
        bnez    t2, 3b
        lw      t0, 0x84(t1)
        sw      t0, 0x624(s1)
        li      t0, 1
        sw      t0, 0x628(s1)
4:      j       4b

/* CTRL a2, bytes 0xA1 + k * 0x11, received to GRAM a0.. */
xfer4:  sw      a2, 0x08(s2)
        li      a1, 0xA1
        li      a3, 4
5:      sw      a1, 0(s2)
6:      lw      t0, 0x04(s2)    /* BUSY */
        andi    t0, t0, 1
        bnez    t0, 6b
        lw      t0, 0(s2)
        add     t1, s1, a0
        sw      t0, 0(t1)
        addi    a0, a0, 4
        addi    a1, a1, 0x11
        addi    a3, a3, -1
        bnez    a3, 5b
        ret
"""


async def spi_slave(dut, replies, got, modes):
    """SPI slave on pads 26-29 (SCK, MOSI, MISO, CS#) in mode modes[k] for
    the k-th transfer: answers replies[k], records the byte received"""
    SCK, MOSI, MISO, CS = 26, 27, 28, 29

    def lvl(b):
        return str(get_packed_field(dut.bidir_PAD, b))

    k = 0
    set_packed_field(dut.bidir_PAD, MISO, value=0)
    await gl_reset_done(dut)
    while k < len(replies):
        await wait_level(dut.bidir_PAD, CS, 0)
        cpol, cpha = modes[k] >> 1, modes[k] & 1
        out, rx, n = replies[k], 0, 0
        if not cpha:
            set_packed_field(dut.bidir_PAD, MISO, value=out >> 7 & 1)
        sck = lvl(SCK)
        while lvl(CS) == "0":
            await ValueChange(dut.bidir_PAD)
            s = lvl(SCK)
            if s == sck or lvl(CS) != "0":
                continue
            sck = s
            leading = s != str(cpol)
            if leading != bool(cpha):
                assert lvl(MOSI) in "01", f"SPI transfer {k}: MOSI {lvl(MOSI)} at bit {n}, " \
                    f"pads 26-29 {[lvl(p) for p in range(26, 30)]}, rx {got}" + ("" if gl else
                    f", sr {dut.u_chip_core.u_spi.sr.value} mosi {dut.u_chip_core.u_spi.mosi.value} "
                    f"alt {dut.u_chip_core.gpio_a_alt.value} out {dut.u_chip_core.bidir_out.value}")
                rx = rx << 1 | int(lvl(MOSI))
                n += 1
            else:
                if cpha:
                    set_packed_field(dut.bidir_PAD, MISO, value=out >> 7 & 1)
                    out = out << 1 & 0xFF
                else:
                    out = out << 1 & 0xFF
                    set_packed_field(dut.bidir_PAD, MISO, value=out >> 7 & 1)
        assert n == 8, f"SPI transfer {k}: {n} bits"
        got.append(rx)
        k += 1


@cocotb.test()
async def test_spi(dut):
    """SPI master on GPIO A26-A29 against a slave model: modes 0 and 3
    with AUTOCS, full duplex, the interrupt (CLIC source 26)"""
    import jtag as J

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    images = [(0, gcc_compile(SPI_PROG))] + [(k, gcc_compile(blink(k))) for k in range(1, num_cores)]
    cocotb.start_soon(spi_flash(dut, mkflash.build(images)))
    replies = [0x3C, 0x5A, 0x96, 0xE1, 0x0F, 0xF0, 0x81, 0x7E, 0x00]
    got = []
    cocotb.start_soon(spi_slave(dut, replies, got, [0] * 4 + [3] * 4 + [0]))
    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await boot_wait(dut)
    for _ in range(40):
        await ClockCycles(dut.clk_PAD, 2000)
        if len(got) == 9:
            break
    await ClockCycles(dut.clk_PAD, 12000)
    assert got[:8] == [(0xA1 + 0x11 * k) & 0xFF for k in range(4)] * 2, [hex(v) for v in got]
    assert got[8] == 0x5A, f"IE transfer {got[8]:02x}"
    assert str(get_packed_field(dut.bidir_PAD, 29)) == "1", "CS# released"
    await jt.reset()
    await dbg.activate()
    await dbg.halt()
    G = 0x4000_1000
    assert await J.read_mem_pb(dbg, G + 0x628) == 1, "program did not finish"
    rx = [await J.read_mem_pb(dbg, G + 0x600 + 4 * k) for k in range(8)]
    assert rx == replies[:8], f"master received {[hex(v) for v in rx]}"
    assert await J.read_mem_pb(dbg, G + 0x620) >> 26 & 1 == 1, "CLIC source 26 pending"
    assert await J.read_mem_pb(dbg, G + 0x624) >> 26 & 1 == 0, "source 26 after the DONE clear"


I2C_PROG = """
#define GRAM  0x40001000
#define I2C   0x4000C000
#define GPIOB 0x40004000
#define S     0x100
#define W     0x200
#define R     0x400
#define P     0x800
#define N     0x1000
.globl _start
_start: li      s1, GRAM
        li      s2, I2C
        li      t0, GPIOB
        li      t1, 0xC000      /* B14, B15: pull-ups, ALT */
        sw      t1, 0x20(t0)
        sw      t1, 0x8C(t0)
        li      t0, 9           /* SCL = clk / 40 */
        sw      t0, 0x0C(s2)
        li      a0, S | W | 0xA0
        jal     cmd
        li      a0, W | 0x10
        jal     cmd
        li      a0, W | 0x11
        jal     cmd
        li      a0, W | 0x22
        jal     cmd
        li      a0, W | P | 0x33
        jal     cmd
        li      a0, S | W | 0xA0
        jal     cmd
        li      a0, W | 0x10
        jal     cmd
        li      a0, S | W | 0xA1
        jal     cmd
        li      s3, 0x640
        li      a0, R
        jal     cmd
        jal     store
        li      a0, R
        jal     cmd
        jal     store
        li      a0, R | N | P
        jal     cmd
        jal     store
        li      a0, S | W | 0xB0
        jal     cmd
        sw      a0, 0x64C(s1)
        li      a0, P
        jal     cmd
        sw      a0, 0x654(s1)
        li      t0, 1
        sw      t0, 0x650(s1)
1:      j       1b

/* CMD a0, wait while BUSY; returns STAT */
cmd:    sw      a0, 0(s2)
2:      lw      a0, 0x04(s2)
        andi    t0, a0, 1
        bnez    t0, 2b
        ret
/* DATA to GRAM s3, s3 += 4 */
store:  lw      t0, 0(s2)
        add     t1, s1, s3
        sw      t0, 0(t1)
        addi    s3, s3, 4
        ret
"""


async def i2c_eeprom(dut, mem, addr=0x50, stretch=200, log=None):
    """I2C EEPROM model on pads 46 (SCL) and 47 (SDA): a pointer set by
    the first written byte, auto-increment; holds SCL low for stretch ns
    after each ACK bit (clock stretching). The lines are open drain: the
    model drives 0 or releases (z); the pad pull-ups pull them up."""
    SCL, SDA = 46, 47

    def lvl(b):
        return 1 if str(get_packed_field(dut.bidir_PAD, b)) in "1H" else 0

    def sda_drive(low):
        set_packed_field(dut.bidir_PAD, SDA, value=0 if low else "z")

    async def hold_scl():
        set_packed_field(dut.bidir_PAD, SCL, value=0)
        await Timer(stretch, "ns")
        set_packed_field(dut.bidir_PAD, SCL, value="z")

    set_packed_field(dut.bidir_PAD, SCL, value="z")
    set_packed_field(dut.bidir_PAD, SDA, value="z")
    st, ptr, sh, bits, rw, first = "idle", 0, 0, 0, 0, False
    scl, sda = lvl(SCL), lvl(SDA)
    while True:
        await ValueChange(dut.bidir_PAD)
        nscl, nsda = lvl(SCL), lvl(SDA)
        if nscl == scl and nsda == sda:
            continue
        if scl and nscl and sda != nsda:
            if nsda == 0:
                st, bits, sh = "addr", 0, 0
            else:
                st = "idle"
                if log is not None:
                    log.append("P")
            sda_drive(False)
        elif nscl and not scl:
            if st in ("addr", "wr"):
                sh = (sh << 1 | nsda) & 0xFF
                bits += 1
            elif st == "mack":
                rw = nsda
        elif scl and not nscl:
            if st == "addr" and bits == 8:
                if sh >> 1 == addr:
                    rw = sh & 1
                    sda_drive(True)
                    st = "ack_a"
                else:
                    st = "idle"
            elif st == "ack_a":
                bits = 0
                if rw:
                    sh = mem[ptr]
                    ptr = (ptr + 1) % len(mem)
                    sda_drive(not sh >> 7 & 1)
                    st = "tx"
                else:
                    sda_drive(False)
                    first, st = True, "wr"
                cocotb.start_soon(hold_scl())
            elif st == "wr" and bits == 8:
                sda_drive(True)
                st = "ack_w"
            elif st == "ack_w":
                sda_drive(False)
                if first:
                    ptr = sh
                else:
                    mem[ptr] = sh
                    ptr = (ptr + 1) % len(mem)
                    if log is not None:
                        log.append(sh)
                first, bits, st = False, 0, "wr"
                cocotb.start_soon(hold_scl())
            elif st == "tx":
                bits += 1
                if bits == 8:
                    sda_drive(False)
                    st = "mack"
                else:
                    sh = sh << 1 & 0xFF
                    sda_drive(not sh >> 7 & 1)
            elif st == "mack":
                if not rw:
                    sh = mem[ptr]
                    ptr = (ptr + 1) % len(mem)
                    bits = 0
                    sda_drive(not sh >> 7 & 1)
                    st = "tx"
                    cocotb.start_soon(hold_scl())
                else:
                    st = "idle"
                    sda_drive(False)
        scl, sda = nscl, nsda


@cocotb.test()
async def test_i2c(dut):
    """I2C master on GPIO B14/B15 (open drain, pad pull-ups) against an
    EEPROM model with clock stretching: byte writes, a random read with
    repeated START and NACK, a NACK from an absent address"""
    import jtag as J

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    images = [(0, gcc_compile(I2C_PROG))] + [(k, gcc_compile(blink(k))) for k in range(1, num_cores)]
    cocotb.start_soon(spi_flash(dut, mkflash.build(images)))
    mem = bytearray(256)
    log = []
    cocotb.start_soon(i2c_eeprom(dut, mem, log=log))
    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await boot_wait(dut)
    for _ in range(40):
        await ClockCycles(dut.clk_PAD, 5000)
        if log.count("P") >= 3:
            break
    await ClockCycles(dut.clk_PAD, 2000)
    assert mem[0x10:0x13] == b"\x11\x22\x33", mem[0x10:0x13].hex()
    assert str(get_packed_field(dut.bidir_PAD, 46)) in "1H", "SCL released (pull-up)"
    assert str(get_packed_field(dut.bidir_PAD, 47)) in "1H", "SDA released (pull-up)"
    await jt.reset()
    await dbg.activate()
    await dbg.halt()
    G = 0x4000_1000
    assert await J.read_mem_pb(dbg, G + 0x650) == 1, f"program did not finish, log {log}"
    rd = [await J.read_mem_pb(dbg, G + 0x640 + 4 * k) for k in range(3)]
    assert rd == [0x11, 0x22, 0x33], f"read {[hex(v) for v in rd]}"
    st = await J.read_mem_pb(dbg, G + 0x64C)
    assert st & 0x5A == 0x5A, f"STAT after address 0x58: {st:x} (NACK, DONE, HELD, BBUSY)"
    st = await J.read_mem_pb(dbg, G + 0x654)
    assert st & 0x58 == 0x08, f"STAT after the last STOP: {st:x} (DONE; HELD, BBUSY clear)"


DMA_PROG = f"""
#define GRAM  0x40001000
#define DMA   0x4000D000
#define TIME  0x40009080
.globl _start
_start: li      s1, GRAM
        li      s2, DMA
        li      s3, TIME
        mv      a0, s1          /* source words 0x000-0x0FC */
        li      t1, 0x01030507
1:      sw      t1, 0(a0)
        add     t1, t1, t1
        addi    t1, t1, 0x5B
        addi    a0, a0, 4
        andi    t0, a0, 0x100
        beqz    t0, 1b
        li      a3, 0
        mv      a1, s1          /* DMA: 0x000 -> 0x100 */
        addi    a2, s1, 0x100
        li      a4, 7           /* EN, SINC, DINC */
        jal     run0
        sw      a0, 0x7C4(s1)
        lw      t2, 0(s3)       /* SERV: 0x000 -> 0x200 */
        mv      a0, s1
        addi    a1, s1, 0x200
        addi    a2, s1, 0x100
2:      lw      t0, 0(a0)
        sw      t0, 0(a1)
        addi    a0, a0, 4
        addi    a1, a1, 4
        bne     a0, a2, 2b
        lw      t0, 0(s3)
        sub     t0, t0, t2
        sw      t0, 0x7C8(s1)
        mv      a0, s1          /* check both copies */
        li      a3, 0
3:      lw      t0, 0(a0)
        lw      t1, 0x100(a0)
        lw      t2, 0x200(a0)
        beq     t0, t1, 4f
        addi    a3, a3, 1
4:      beq     t0, t2, 5f
        addi    a3, a3, 1
5:      addi    a0, a0, 4
        bne     a0, a2, 3b
        sw      a3, 0x7C0(s1)
        li      t0, 0x40003000  /* UART: A0, fast */
        li      t1, 1
        sw      t1, 0x8C(t0)
        li      t0, 0x4000A000
        li      t1, {UART_DIV}
        sw      t1, 0x0C(t0)
        li      t1, 0x44        /* "DMA!" */
        sw      t1, 0x300(s1)
        li      t1, 0x4D
        sw      t1, 0x304(s1)
        li      t1, 0x41
        sw      t1, 0x308(s1)
        li      t1, 0x21
        sw      t1, 0x30C(s1)
        addi    t1, s1, 0x300
        sw      t1, 0x20(s2)
        sw      t0, 0x24(s2)
        li      t1, 4
        sw      t1, 0x28(s2)
        li      t1, 0x13        /* EN, SINC, TRIG 2 */
        sw      t1, 0x2C(s2)
6:      lw      t1, 0x30(s2)
        andi    t1, t1, 1
        bnez    t1, 6b
        li      t0, 1 << 28     /* CLIC source 28 */
        li      t1, 0xC0000000
        sw      t0, 0x80(t1)
        mv      a1, s1          /* error: to an empty memory window */
        li      a2, 0x82000000
        li      a3, 2
        li      a4, 0x47        /* EN, SINC, DINC, IE */
        jal     run0
        lw      t0, 0x10(s2)
        sw      t0, 0x7CC(s1)
        li      t1, 0xC0000000
        lw      t0, 0x84(t1)
        sw      t0, 0x7D0(s1)
        li      t0, 1
        sw      t0, 0x7D4(s1)
7:      j       7b

/* Channel 0: SRC a1, DST a2, 64 words (a3 = 64 unless the caller set
   it: error case), CTRL a4; waits; returns the clks in a0 */
run0:   sw      a1, 0x00(s2)
        sw      a2, 0x04(s2)
        li      t0, 64
        bnez    a3, 8f
        mv      a3, t0
8:      sw      a3, 0x08(s2)
        li      a3, 0
        lw      t2, 0(s3)
        sw      a4, 0x0C(s2)
9:      lw      t0, 0x10(s2)
        andi    t0, t0, 1
        bnez    t0, 9b
        lw      a0, 0(s3)
        sub     a0, a0, t2
        ret
"""


@cocotb.test()
async def test_dma(dut):
    """DMA from core 0: 64 words GRAM -> GRAM against a SERV copy loop
    (both checked, clocks logged), a UART-TX-paced copy checked on the TX
    pin, and an error: a copy to a window without a target sets ERR and
    ERRW and interrupts (CLIC source 28)"""
    import jtag as J

    logger = logging.getLogger("my_testbench")
    logger.setLevel(logging.INFO)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    bit = UART_DIV / 16
    period = 20

    async def uart_rx_byte():
        await wait_level(dut.bidir_PAD, 0, 0)
        t0 = get_sim_time("ns")
        v = 0
        for i in range(9):
            await Timer(round(t0 + (1.5 + i) * bit * period - get_sim_time("ns")), "ns")
            b = int(str(get_packed_field(dut.bidir_PAD, 0)))
            if i < 8:
                v |= b << i
            else:
                assert b == 1, "stop bit"
        await wait_level(dut.bidir_PAD, 0, 1)
        return v

    images = [(0, gcc_compile(DMA_PROG, march="rv32ic"))] + \
        [(k, gcc_compile(blink(k))) for k in range(1, num_cores)]
    cocotb.start_soon(spi_flash(dut, mkflash.build(images)))
    set_packed_field(dut.bidir_PAD, 1, value=1)
    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await boot_wait(dut)
    rx = []
    for _ in range(4):
        try:
            rx.append(await with_timeout(uart_rx_byte(), 5, "ms"))
        except Exception:
            if gl:
                raise AssertionError(f"UART: {bytes(rx)}")
            d = dut.u_chip_core.u_dma
            raise AssertionError(f"UART: {bytes(rx)}; DMA state {d.state.value} en {d.en.value} "
                                 f"done {d.done.value} err {d.err.value} cur {d.cur.value} "
                                 f"cnt0 {d.cnt[0].value} cnt1 {d.cnt[1].value} tsel1 {d.tsel[1].value} "
                                 f"trig {d.trig.value} pad0 {get_packed_field(dut.bidir_PAD, 0)}")
    assert bytes(rx) == b"DMA!", f"UART {bytes(rx)}"
    await ClockCycles(dut.clk_PAD, 5000)
    await jt.reset()
    await dbg.activate()
    await dbg.halt()
    G = 0x4000_1000
    assert await J.read_mem_pb(dbg, G + 0x7D4) == 1, "program did not finish"
    assert await J.read_mem_pb(dbg, G + 0x7C0) == 0, "copy mismatches"
    t_dma = await J.read_mem_pb(dbg, G + 0x7C4)
    t_serv = await J.read_mem_pb(dbg, G + 0x7C8)
    logger.info(f"64 words GRAM -> GRAM: DMA {t_dma} clks ({t_dma / 64:.1f} a word, "
                f"{64 / t_dma:.4f} words a clk), SERV loop {t_serv} clks ({t_serv / 64:.1f} a word)")
    st = await J.read_mem_pb(dbg, G + 0x7CC)
    assert st == 0xC, f"STATUS after the error {st:x} (ERR, ERRW)"
    assert await J.read_mem_pb(dbg, G + 0x7D0) >> 28 & 1, "CLIC source 28 pending"


DMA_BYTES_PROG = f"""
#include "dma.h"
.globl _start
_start: li      s1, GRAM_BASE
        li      s2, DMA_BASE
        mv      a0, s1          /* source bytes 0x000-0x03F: 7 * i + 3 */
        li      t1, 3
1:      sb      t1, 0(a0)
        addi    t1, t1, 7
        addi    a0, a0, 1
        andi    t0, a0, 0x40
        beqz    t0, 1b
        addi    a0, s1, 0x100   /* destinations 0x100-0x2FF: 0xEE */
        addi    a2, s1, 0x300
        li      t1, 0xEEEEEEEE
2:      sw      t1, 0(a0)
        addi    a0, a0, 4
        bne     a0, a2, 2b
        addi    a1, s1, 3       /* bytes */
        addi    a2, s1, 0x101
        li      a3, 45
        li      a4, DMA_CTRL_EN | DMA_CTRL_SINC | DMA_CTRL_DINC | DMA_CTRL_SIZE_BYTE
        jal     run0
        sw      a0, 0x7CC(s1)
        addi    a1, s1, 2       /* half-words */
        addi    a2, s1, 0x206
        li      a3, 10
        li      a4, DMA_CTRL_EN | DMA_CTRL_SINC | DMA_CTRL_DINC | DMA_CTRL_SIZE_HALF
        jal     run0
        li      a5, 0           /* check: mismatches in a5 */
        mv      a0, s1
        addi    a2, s1, 45
3:      lbu     t0, 3(a0)
        lbu     t1, 0x101(a0)
        beq     t0, t1, 4f
        addi    a5, a5, 1
4:      addi    a0, a0, 1
        bne     a0, a2, 3b
        mv      a0, s1
        addi    a2, s1, 20
5:      lbu     t0, 2(a0)
        lbu     t1, 0x206(a0)
        beq     t0, t1, 6f
        addi    a5, a5, 1
6:      addi    a0, a0, 1
        bne     a0, a2, 5b
        li      t2, 0xEE        /* neighbours */
        lbu     t0, 0x100(s1)
        bne     t0, t2, 7f
        lbu     t0, 0x12E(s1)
        bne     t0, t2, 7f
        lbu     t0, 0x205(s1)
        bne     t0, t2, 7f
        lbu     t0, 0x21A(s1)
        beq     t0, t2, 8f
7:      addi    a5, a5, 1
8:      sw      a5, 0x7C0(s1)
        li      t0, GPIOA_BASE  /* UART: A0, fast */
        li      t1, 1
        sw      t1, 0x8C(t0)
        li      t0, UART_BASE
        li      t1, {UART_DIV}
        sw      t1, 0x0C(t0)
        li      t1, 0x54594278  /* "xBYTES!\\n" at 0x300 */
        sw      t1, 0x300(s1)
        li      t1, 0x0A215345
        sw      t1, 0x304(s1)
        addi    t1, s1, 0x301
        sw      t1, DMA_SRC + 0x20(s2)
        sw      t0, DMA_DST + 0x20(s2)
        li      t1, 7
        sw      t1, DMA_COUNT + 0x20(s2)
        li      t1, DMA_CTRL_EN | DMA_CTRL_SINC | DMA_CTRL_TRIG(DMA_TRIG_UART_TXE) | DMA_CTRL_SIZE_BYTE
        sw      t1, DMA_CTRL + 0x20(s2)
        mv      a1, s1          /* misaligned: word from 0x002 */
        addi    a1, a1, 2
        addi    a2, s1, 0x400
        li      a3, 4
        li      a4, DMA_CTRL_EN | DMA_CTRL_SINC | DMA_CTRL_DINC
        jal     run0
        sw      a0, 0x7C4(s1)
        li      t0, DMA_STATUS_ERR
        sw      t0, DMA_STATUS(s2)
        mv      a1, s1          /* half-word to 0x401 */
        addi    a2, s1, 0x401
        li      a3, 4
        li      a4, DMA_CTRL_EN | DMA_CTRL_SINC | DMA_CTRL_DINC | DMA_CTRL_SIZE_HALF
        jal     run0
        sw      a0, 0x7C8(s1)
9:      lw      t1, DMA_STATUS + 0x20(s2)
        andi    t1, t1, DMA_STATUS_BUSY
        bnez    t1, 9b
        li      t0, 1
        sw      t0, 0x7D4(s1)
10:     j       10b

/* Channel 0: SRC a1, DST a2, COUNT a3, CTRL a4; waits; returns STATUS */
run0:   sw      a1, DMA_SRC(s2)
        sw      a2, DMA_DST(s2)
        sw      a3, DMA_COUNT(s2)
        sw      a4, DMA_CTRL(s2)
11:     lw      a0, DMA_STATUS(s2)
        andi    t0, a0, DMA_STATUS_BUSY
        bnez    t0, 11b
        ret
"""


@cocotb.test()
async def test_dma_bytes(dut):
    """DMA SIZE byte and half-word: unaligned GRAM -> GRAM copies checked
    byte by byte (neighbours untouched), bytes to the UART paced by TX
    empty checked on the TX pin, misaligned word / half-word copies end
    with ERR and ALGN"""
    import jtag as J

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    bit = UART_DIV / 16
    period = 20

    async def uart_rx_byte():
        await wait_level(dut.bidir_PAD, 0, 0)
        t0 = get_sim_time("ns")
        v = 0
        for i in range(9):
            await Timer(round(t0 + (1.5 + i) * bit * period - get_sim_time("ns")), "ns")
            b = int(str(get_packed_field(dut.bidir_PAD, 0)))
            if i < 8:
                v |= b << i
            else:
                assert b == 1, "stop bit"
        await wait_level(dut.bidir_PAD, 0, 1)
        return v

    images = [(0, gcc_compile(DMA_BYTES_PROG, march="rv32ic"))] + \
        [(k, gcc_compile(blink(k))) for k in range(1, num_cores)]
    cocotb.start_soon(spi_flash(dut, mkflash.build(images)))
    set_packed_field(dut.bidir_PAD, 1, value=1)
    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await boot_wait(dut)
    rx = []
    for _ in range(7):
        try:
            rx.append(await with_timeout(uart_rx_byte(), 5, "ms"))
        except Exception:
            raise AssertionError(f"UART: {bytes(rx)}")
    assert bytes(rx) == b"BYTES!\n", f"UART {bytes(rx)}"
    await ClockCycles(dut.clk_PAD, 5000)
    await jt.reset()
    await dbg.activate()
    await dbg.halt()
    G = 0x4000_1000
    assert await J.read_mem_pb(dbg, G + 0x7D4) == 1, "program did not finish"
    assert await J.read_mem_pb(dbg, G + 0x7C0) == 0, "byte / half-word copy mismatches"
    st = await J.read_mem_pb(dbg, G + 0x7CC)
    assert st == 0x2, f"STATUS after the byte copy {st:x} (DONE)"
    st = await J.read_mem_pb(dbg, G + 0x7C4)
    assert st == 0x14, f"STATUS after a word copy from +2 {st:x} (ERR, ALGN)"
    st = await J.read_mem_pb(dbg, G + 0x7C8)
    assert st == 0x1C, f"STATUS after a half-word copy to an odd address {st:x} (ERR, ERRW, ALGN)"


def dma_psram_prog(prog, flash_off, in_dly):
    start = prog.labels["start"]
    execctrl = 127 << 8 | start << 16
    shiftctrl = 0b11 | in_dly << 24
    pinctrl = 2 | 3 << 5 | 2 << 10 | 2 << 15 | 3 << 20
    sidectrl = 1 | 0 << 5 | 0b11 << 20 | 0b10 << 24
    return f"""
#define PSM   0x40005000
#define BR    0x40006000
#define RAM   0x81000000
#define GRAM  0x40001000
#define DMA   0x4000D000
#define TIME  0x40009080
.globl _start
_start: li      a0, 0x80000000 + {flash_off}
        li      a1, PSM + 0x400
        li      a2, {len(prog.words)}
1:      lw      t0, 0(a0)
        sw      t0, 0(a1)
        addi    a0, a0, 4
        addi    a1, a1, 4
        addi    a2, a2, -1
        bnez    a2, 1b
        li      a1, PSM
        li      t0, {execctrl}
        sw      t0, 0x20(a1)
        li      t0, {shiftctrl}
        sw      t0, 0x24(a1)
        li      t0, {pinctrl}
        sw      t0, 0x28(a1)
        li      t0, {sidectrl}
        sw      t0, 0x2C(a1)
        li      t0, 0x3C
        sw      t0, 0x54(a1)
        li      t0, 1
        sw      t0, 0x00(a1)
        li      a1, 0x40003000
        li      t0, 0xC00000FC
        sw      t0, 0x88(a1)
        li      a1, 0x40004000
        li      t0, 0xF
        sw      t0, 0x88(a1)
        li      a1, BR
        li      t0, 0xB
        sw      t0, 0x00(a1)
        li      s1, GRAM
        li      s2, DMA
        li      s3, TIME
        mv      a0, s1          /* source: 32 words at GRAM 0x000 */
        li      t1, 0x13579BDF
2:      sw      t1, 0(a0)
        slli    t0, t1, 1
        srli    t1, t1, 31
        or      t1, t1, t0
        addi    t1, t1, 3
        addi    a0, a0, 4
        andi    t0, a0, 0x80
        beqz    t0, 2b
        mv      a1, s1          /* GRAM -> PSRAM 0x800, channel 0 */
        li      a2, RAM + 0x800
        li      a3, 0
        jal     run
        sw      a0, 0x7E0(s1)
        li      a1, RAM + 0x800 /* PSRAM -> GRAM 0x400, channel 1 */
        addi    a2, s1, 0x400
        li      a3, 0x20
        jal     run
        sw      a0, 0x7E4(s1)
        mv      a0, s1
        li      a3, 0
3:      lw      t0, 0(a0)
        lw      t1, 0x400(a0)
        beq     t0, t1, 4f
        addi    a3, a3, 1
4:      addi    a0, a0, 4
        andi    t0, a0, 0x80
        beqz    t0, 3b
        sw      a3, 0x7E8(s1)
        li      t0, 1
        sw      t0, 0x7EC(s1)
5:      j       5b

/* Channel at DMA + a3: SRC a1, DST a2, 32 words, EN SINC DINC; waits;
   returns the clks in a0 */
run:    add     a3, a3, s2
        sw      a1, 0x00(a3)
        sw      a2, 0x04(a3)
        li      t0, 32
        sw      t0, 0x08(a3)
        lw      t2, 0(s3)
        li      t0, 7
        sw      t0, 0x0C(a3)
6:      lw      t0, 0x10(a3)
        andi    t0, t0, 1
        bnez    t0, 6b
        lw      a0, 0(s3)
        sub     a0, a0, t2
        ret
"""


@cocotb.test()
async def test_dma_psram(dut):
    """DMA between GRAM and the PSRAM behind PSM0's memory bridge: 32
    words each way, checked in the PSRAM model and in GRAM, clocks logged"""
    import jtag as J

    logger = logging.getLogger("my_testbench")
    logger.setLevel(logging.INFO)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src/psm/tools"))
    import mkflash
    from psm.asm import assemble

    src = (Path(__file__).resolve().parent.parent / "fw/psm/psram.s").read_text()
    prog = assemble(re.sub(r"\.define IDLE \d+", ".define IDLE 1023", src))
    off = 0x400
    flash = mkflash.build([(0, gcc_compile(dma_psram_prog(prog, off, 1), march="rv32ic"))])
    assert len(flash) <= off
    flash += bytes(off - len(flash)) + b"".join(w.to_bytes(4, "little") for w in prog.words)
    cocotb.start_soon(spi_flash(dut, flash))
    ram = bytearray(4096)
    log = []
    cocotb.start_soon(psram(dut, ram, log=log))
    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    exp = []
    v = 0x13579BDF
    for _ in range(32):
        exp.append(v)
        v = ((v << 1 | v >> 31) + 3) & 0xFFFF_FFFF
    for _ in range(80):
        await ClockCycles(dut.clk_PAD, 5000)
        if len(log) > 1 and log[-1][0] == 0xEB:
            break
    await ClockCycles(dut.clk_PAD, 40000)
    got = [int.from_bytes(ram[0x800 + 4 * k:0x804 + 4 * k], "little") for k in range(32)]
    assert got == exp, f"PSRAM {[hex(w) for w in got[:4]]}..."
    await jt.reset()
    await dbg.activate()
    await dbg.halt()
    G = 0x4000_1000
    assert await J.read_mem_pb(dbg, G + 0x7EC) == 1, f"program did not finish, PSRAM commands {log}"
    assert await J.read_mem_pb(dbg, G + 0x7E8) == 0, "PSRAM -> GRAM mismatches"
    t_w = await J.read_mem_pb(dbg, G + 0x7E0)
    t_r = await J.read_mem_pb(dbg, G + 0x7E4)
    logger.info(f"32 words GRAM -> PSRAM: {t_w} clks ({t_w / 32:.1f} a word); "
                f"PSRAM -> GRAM: {t_r} clks ({t_r / 32:.1f} a word); PSRAM commands {len(log)}")


TIMEBASE_PROG = """
#define CLIC  0xC0000000
#define GRAM  0x40001000
#define T0    0x40009000
.globl _start
_start: li      s0, CLIC
        li      s1, GRAM
        li      s2, T0
        sw      zero, 0x214(s1) /* interrupt count */
        lw      t0, 0x80(s2)    /* TIME twice */
        lw      t1, 0x80(s2)
        sw      t0, 0x200(s1)
        sw      t1, 0x204(s1)
        la      t0, handler
        csrw    mtvec, t0
        li      t0, 1 << 7      /* source 7: TIMECMP */
        sw      t0, 0x80(s0)
        lw      t0, 0x80(s2)
        li      t1, 3000
        add     s3, t0, t1
        sw      s3, 0x84(s2)    /* TIMECMP = TIME + 3000 */
        sw      s3, 0x208(s1)
        li      t0, 0x80
        csrs    mie, t0
        csrsi   mstatus, 8
1:      j       1b

        .align  2
handler:
        lw      t0, 0x80(s2)
        sw      t0, 0x20C(s1)   /* TIME at entry */
        csrr    t0, mcause
        sw      t0, 0x210(s1)
        li      t0, -1
        sw      t0, 0x84(s2)    /* TIMECMP write clears the flag */
        lw      t0, 0x88(s0)    /* NEXT */
        lw      t0, 0x214(s1)
        addi    t0, t0, 1
        sw      t0, 0x214(s1)
        mret
"""


@cocotb.test()
async def test_timebase(dut):
    """TIMER0 TIME counts every clk; TIME == TIMECMP interrupts through the
    CLIC (source 7) once until TIMECMP is written"""
    import jtag as J

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    images = [(0, gcc_compile(TIMEBASE_PROG, march="rv32ic_zicsr"))] + \
        [(k, gcc_compile(blink(k))) for k in range(1, num_cores)]
    cocotb.start_soon(spi_flash(dut, mkflash.build(images)))
    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await boot_wait(dut, 20000)
    await jt.reset()
    await dbg.activate()
    await dbg.halt()
    G = 0x4000_1000
    t0, t1, cmp_, tirq, cause, n = [await J.read_mem_pb(dbg, G + 0x200 + 4 * k) for k in range(6)]
    dut._log.info(f"TIME {t0} then {t1}; TIMECMP {cmp_}, irq at TIME {tirq}")
    assert t0 > 50000 and 0 < t1 - t0 < 200, "TIME reads"
    assert cause == 0x8000_0007, f"mcause {cause:x}"
    assert n == 1, f"{n} interrupts"
    assert 0 < tirq - cmp_ < 400, "interrupt latency"
    T = await J.read_mem_pb(dbg, 0x4000_9080)
    assert T > tirq, "TIME from the debugger"


C_MULDIV = r"""
#define GRAM ((volatile int *)0x40001000)
#if N > 4
int a[N] = {1234567, 0x7FFFFFFF, -2147483647 - 1, 100, 13};
int b[N] = {-321, 65535, -1, 0, -13};
#elif N > 1
int a[N] = {1234567, -2147483647 - 1};
int b[N] = {-321, -1};
#else
int a[N] = {-98765};
int b[N] = {77};
#endif
int seen;

int main(void)
{
    volatile int *out = GRAM + OUT;
    for (int i = 0; i < N; i++) {
        int x = a[i], y = b[i];
        out[0] = x * y;
        out[1] = x / y;
        out[2] = x % y;
#if N > 1  /* the SRAM version (N = 1) leaves these out to fit */
        out[3] = (int)((unsigned)x / (unsigned)y);
        out[4] = (int)((unsigned)x % (unsigned)y);
#endif
        out += 5;
        seen++;
    }
    GRAM[OUT - 1] = seen;
    return 0;
}
"""


def c_muldiv_ref(x, y):
    """C results on rv32 (and fw/lib/muldiv.S for y = 0)"""
    m = 0xFFFF_FFFF
    ux, uy = x & m, y & m
    if y == 0:
        q = -1 if x >= 0 else 1
        return [(x * y) & m, q & m, x & m, m, ux]
    q = abs(x) // abs(y)
    if (x < 0) != (y < 0):
        q = -q
    return [(x * y) & m, q & m, (x - q * y) & m, ux // uy, ux % uy]


@cocotb.test()
async def test_c_runtime(dut):
    """C with the repo's run time: core 0 from its SRAM (fw/link/sram.ld),
    core 1 in place from the flash (fw/link/xip.ld, .data copied by
    crt0), multiply and divide through fw/lib/muldiv.S (rv32ic)"""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    sram_bin, sram_syms = gcc_compile_c(C_MULDIV, "sram", {"N": 1, "OUT": 0x41})
    xip_bin, xip_syms = gcc_compile_c(C_MULDIV, "xip", {"N": 2, "OUT": 0x81})
    sizes = {k: v[1] for k, v in xip_syms.items() if k.startswith("__") and k.endswith("si3")}
    bss_end = sram_syms["__bss_end"][0]
    dut._log.info(f"SRAM image {len(sram_bin)} B (.bss ends at {bss_end:#x}, stack above), "
                  f"XIP image {len(xip_bin)} B; routines {sizes}")
    assert bss_end <= 0x170 - 48, "no room for the stack"
    images = [(0, sram_bin), (1, b"", 0x8000_0400)]
    images += [(k, gcc_compile(blink(k))) for k in range(2, num_cores)]
    cocotb.start_soon(spi_flash(dut, mkflash.build(images, blobs={0x400: xip_bin})))
    await start_up(dut)
    marks, _ = boot_monitor(dut)
    await boot_wait(dut)
    dut._log.info(f"boot (images of {[len(i[1]) for i in images]} bytes): every core released "
                  f"{marks['released']} clks after reset, core 0's first fetch from its "
                  f"image at {marks['first']} clks")

    async def word(i):
        return gram_peek(dut, 0x4000_1000 + 4 * i)

    for out, n, a, b in ((0x41, 1, [-98765], [77]),
                         (0x81, 2, [1234567, -2**31], [-321, -1])):
        await gram_wait(dut, 0x4000_1000 + 4 * (out - 1), n, clks=10_000_000)
        dut._log.info(f"results at GRAM word {out:#x} at {get_sim_time('ns') / 20:.0f} clks")
        for i in range(n):
            k = 5 if n > 1 else 3
            got = [await word(out + 5 * i + j) for j in range(k)]
            exp = c_muldiv_ref(a[i], b[i])[:k]
            assert got == exp, f"{a[i]} op {b[i]}: {[hex(v) for v in got]} != {[hex(v) for v in exp]}"


ILLEGAL_PROG = """
#define GRAM  0x40001000
.globl _start
.option norvc
_start: li      s1, GRAM
        addi    s2, s1, 0x240   /* trap record pointer */
        mv      t0, s2          /* clear the records */
        addi    t1, s1, 0x300
0:      sw      zero, 0(t0)
        addi    t0, t0, 4
        bne     t0, t1, 0b
        li      a0, 0
        la      t0, handler
        csrw    mtvec, t0
        li      a1, 7
        li      a2, 6
m1:     mul     a0, a1, a2      /* traps; a0 unchanged */
        sw      a0, 0x2C0(s1)
        add     a3, a1, a2      /* 13 */
        sw      a3, 0x2C4(s1)
        wfi                     /* nop */
        sub     a3, a1, a2      /* 1 */
        sw      a3, 0x2C8(s1)
.option rvc
        c.mv    a4, a1
        c.add   a4, a2          /* 13 */
        c.nop
.option norvc
        sw      a4, 0x2CC(s1)
m2:     divu    a0, a1, a2
m3:     remu    a0, a1, a2
        xor     a5, a1, a2      /* 1 */
        sw      a5, 0x2D0(s1)
e1:     ebreak
        la      t0, m1
        sw      t0, 0x2E0(s1)
        la      t0, m2
        sw      t0, 0x2E4(s1)
        la      t0, m3
        sw      t0, 0x2E8(s1)
        la      t0, e1
        sw      t0, 0x2EC(s1)
        li      t0, 1
        sw      t0, 0x2FC(s1)
1:      j       1b

        .align  2
handler:
        csrr    t0, mcause
        sw      t0, 0(s2)
        csrr    t0, mepc
        sw      t0, 4(s2)
        addi    s2, s2, 8
        addi    t0, t0, 4
        csrw    mepc, t0
        mret
"""


@cocotb.test()
async def test_illegal(dut):
    """mul/divu/remu trap as illegal instructions (mcause 2); wfi is a nop;
    ebreak still traps (mcause 3); ALU and RVC unaffected"""
    import jtag as J

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    images = [(0, gcc_compile(ILLEGAL_PROG, march="rv32imc_zicsr"))] + \
        [(k, gcc_compile(blink(k))) for k in range(1, num_cores)]
    cocotb.start_soon(spi_flash(dut, mkflash.build(images)))
    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await boot_wait(dut, 60000)
    await jt.reset()
    await dbg.activate()
    await dbg.halt()
    G = 0x4000_1000

    async def rd(o):
        return await J.read_mem_pb(dbg, G + o)

    assert await rd(0x2FC) == 1, "program did not finish"
    m1, m2, m3, e1 = [await rd(0x2E0 + 4 * k) for k in range(4)]
    traps = [(await rd(0x240 + 8 * k), await rd(0x244 + 8 * k)) for k in range(5)]
    dut._log.info(f"traps {[(hex(c), hex(p)) for c, p in traps]}")
    assert traps[:4] == [(2, m1), (2, m2), (2, m3), (3, e1)], "trap records"
    assert traps[4] == (0, 0), "a fifth trap (wfi?)"
    assert [await rd(0x2C0 + 4 * k) for k in range(5)] == [0, 13, 1, 13, 1], "ALU results"


WDT_PROG = """
#define CLIC   0xC0000000
#define GRAM   0x40001000
#define SYS    0x4000F000
#define CTRL   0x20
#define LOAD   0x24
#define KICK   0x28
#define CAUSE  0x30
#define KEY    0x5A000000
.globl _start
_start: li      s0, CLIC
        li      s1, GRAM
        li      s2, SYS
        lw      s3, CAUSE(s2)
        lw      s4, 0x3B0(s1)
        beqz    s3, por
        andi    t0, s3, 2
        bnez    t0, dbg
        li      t0, 1
        beq     s4, t0, stage1
        li      t0, 2
        beq     s4, t0, stage2
        j       .

por:    li      t0, 1
        sw      t0, 0x3B0(s1)
        sw      zero, 0x3A0(s1)
        la      t0, handler
        csrw    mtvec, t0
        li      t0, 1 << 8
        sw      t0, 0x80(s0)
        li      t0, 0x80
        csrs    mie, t0
        csrsi   mstatus, 8
        li      t0, 200
        sw      t0, LOAD(s2)
        li      t0, KEY | 5     /* EN, IRQ_EN */
        sw      t0, CTRL(s2)
        j       .

        .align  2
handler:
        lw      t0, 0x3A0(s1)
        addi    t0, t0, 1
        sw      t0, 0x3A0(s1)
        li      t1, 4
        bgeu    t0, t1, 1f
        li      t0, 0xA5C3
        sw      t0, KICK(s2)
        mret
1:      sw      zero, 0x80(s0)  /* no more warnings: let it expire */
        mret

stage1: sw      s3, 0x3A4(s1)
        sw      s3, CAUSE(s2)   /* W1C */
        lw      t0, CAUSE(s2)
        sw      t0, 0x3A8(s1)
        li      t0, 2
        sw      t0, 0x3B0(s1)
        li      t0, KEY | 1
        sw      t0, CTRL(s2)
        li      t0, 0xBAD
        sw      t0, 0x3AC(s1)
        li      t0, 0x1234      /* bad kick */
        sw      t0, KICK(s2)
        j       .

stage2: sw      s3, 0x3B4(s1)
        sw      s3, CAUSE(s2)
        li      t0, 3
        sw      t0, 0x3B0(s1)
        li      t0, 300
        sw      t0, LOAD(s2)
        li      t0, KEY | 3     /* EN, LOCK */
        sw      t0, CTRL(s2)
        li      t0, KEY         /* disable: ignored */
        sw      t0, CTRL(s2)
        lw      t0, CTRL(s2)
        sw      t0, 0x3B8(s1)
        li      t0, 5
        sw      t0, LOAD(s2)
        lw      t0, LOAD(s2)
        sw      t0, 0x3BC(s1)
        li      t0, 1
        sw      t0, 0x3C4(s1)
        li      t1, 0xA5C3
1:      sw      t1, KICK(s2)
        j       1b

dbg:    sw      s3, 0x3C0(s1)
        li      t0, 4
        sw      t0, 0x3B0(s1)
        j       .
"""


@cocotb.test()
async def test_watchdog(dut):
    """Watchdog: early warning, kicks, expiry and RSTCAUSE.WDT (W1C), bad
    kick, LOCK, pause while halted, ndmreset sets RSTCAUSE.DBG, a pad reset
    clears RSTCAUSE"""
    import jtag as J

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    sc = dut.u_chip_core.u_sysctl
    cocotb.start_soon(spi_flash(dut, mkflash.build([(0, gcc_compile(WDT_PROG, march="rv32ic_zicsr"))])))
    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    resets = 0

    async def count_resets():
        nonlocal resets
        while True:
            await RisingEdge(sc.wdt_rst)
            resets += 1

    cocotb.start_soon(count_resets())
    for _ in range(1000):
        await ClockCycles(dut.clk_PAD, 1000)
        if int(sc.wd_lock.value):
            break
    else:
        raise AssertionError(f"stage 3 not reached ({resets} watchdog resets)")
    assert resets == 2, f"{resets} watchdog resets"

    await jt.reset()
    await dbg.activate()
    await dbg.halt()
    c0, p0 = int(sc.wd_cnt.value), int(sc.pre.value)
    await ClockCycles(dut.clk_PAD, 3000)
    assert (int(sc.wd_cnt.value), int(sc.pre.value)) == (c0, p0), "counting while halted"
    G = 0x4000_1000
    r = {o: await J.read_mem_pb(dbg, G + o) for o in range(0x3A0, 0x3C8, 4)}
    dut._log.info(" ".join(f"{o:x}:{v:x}" for o, v in r.items()))
    assert r[0x3A0] >= 4, f"early warnings {r[0x3A0]}"
    assert r[0x3A4] == 1 and r[0x3A8] == 0, "RSTCAUSE.WDT, then cleared"
    assert r[0x3AC] == 0xBAD and r[0x3B4] == 1, "bad kick reset"
    assert r[0x3B8] == 3, f"CTRL after a locked disable: {r[0x3B8]:x}"
    assert r[0x3BC] == 300, f"LOAD after a locked write: {r[0x3BC]}"
    assert r[0x3C4] == 1
    await dbg.resume()
    await ClockCycles(dut.clk_PAD, 200)
    assert int(sc.pre.value) != p0 or int(sc.wd_cnt.value) != c0, "not counting after resume"
    await ClockCycles(dut.clk_PAD, 20000)
    assert resets == 2, "reset while kicked"

    await dbg.control(ndmreset=1)
    await dbg.control()
    await boot_wait(dut, 3000)
    await dbg.halt()
    assert await J.read_mem_pb(dbg, G + 0x3C0) == 2, "RSTCAUSE after ndmreset"
    assert await J.read_mem_pb(dbg, 0x4000_F030) == 2
    assert int(sc.wd_lock.value) == 0, "LOCK survived a reset"
    await dbg.resume()

    await reset(dut.rst_n_PAD)
    assert int(sc.cause.value) == 0, "RSTCAUSE after a pad reset"



@cocotb.test()
async def test_psm_fault(dut):
    """PSM faults end in access faults, not hangs: a disabled or timed-out
    memory bridge (load, store and fetch; TIMEOUT = 0 is the longest
    timeout), a PSM register read that waits too long (STATUS.TIMEOUT);
    recovery of the flash bridge without a chip reset; PSM0's register
    window while PSM0 is held for MBIST"""
    import jtag as J

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    cocotb.start_soon(spi_flash(dut, mkflash.build([(k, gcc_compile(blink(k))) for k in range(num_cores)])))
    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await boot_wait(dut)
    await jt.reset()
    await dbg.activate()
    await dbg.halt()
    s0, s1 = await dbg.read_reg(J.S0), await dbg.read_reg(J.S1)

    async def fault(addr, store, cause, what):
        await dbg.write_reg(J.S0, addr)
        insn = J.sw(9, 8) if store else J.lw(9, 8)
        assert await J.run_progbuf(dbg, insn) == 3, f"no fault at {addr:08x} ({what})"
        mcause = await J.read_csr_pb(dbg, 0x342)
        assert mcause == cause, f"mcause {mcause} at {addr:08x} ({what})"
        assert await dbg.read_reg(J.MTVAL) == addr

    P0, P1, BR1 = 0x4000_5000, 0x4000_7000, 0x4000_8000
    await fault(0x8100_0000, False, 5, "disabled bridge")
    await fault(0x8100_0004, True, 7, "disabled bridge")
    BR0 = 0x4000_6000
    await J.write_mem_pb(dbg, BR0 + 0x08, 0)
    await J.write_mem_pb(dbg, BR0 + 0x00, 1)
    br0 = dut.u_chip_core.u_psm0.u_bridge

    async def busy_clks():
        while not int(br0.busy.value):
            await RisingEdge(dut.clk_PAD)
        n = 0
        while int(br0.busy.value):
            await RisingEdge(dut.clk_PAD)
            n += 1
        return n

    busy = cocotb.start_soon(busy_clks())
    await fault(0x8100_0000, False, 5, "bridge TIMEOUT = 0")
    clks = await busy
    dut._log.info(f"bridge TIMEOUT = 0: request abandoned after {clks} clks")
    assert 65536 <= clks <= 65540, f"TIMEOUT = 0: busy {clks} clks"
    assert await J.read_mem_pb(dbg, BR0 + 0x04) & 1, "bridge STATUS.TIMEOUT"
    assert await J.read_mem_pb(dbg, BR0 + 0x00) & 1 == 0, "bridge EN cleared"
    await J.write_mem_pb(dbg, BR0 + 0x04, 1)
    await J.write_mem_pb(dbg, BR0 + 0x08, 1024)
    assert await J.read_mem_pb(dbg, P0 + 0x5C) == 3, "PSM0 STREAM reset value"
    st = await J.read_mem_pb(dbg, P0 + 0x08)
    assert (st >> 16) & 0xFF == 1, f"PSM0 TX level {(st >> 16) & 0xFF} (STATUS {st:08x})"
    await J.write_mem_pb(dbg, P0 + 0x5C, 0)
    assert await J.read_mem_pb(dbg, P0 + 0x5C) == 0
    st = await J.read_mem_pb(dbg, P0 + 0x08)
    assert (st >> 16) & 0xFF == 0, f"TX not flushed by the owner change (STATUS {st:08x})"
    t0 = get_sim_time("ns")
    await fault(P0 + 0x38, False, 5, "RXF empty")
    dut._log.info(f"RXF timeout after {(get_sim_time('ns') - t0) / 20:.0f} clks")
    assert await J.read_mem_pb(dbg, P0 + 0x08) & (1 << 12), "PSM STATUS.TIMEOUT"
    await J.write_mem_pb(dbg, P0 + 0x08, 1 << 12)
    assert not await J.read_mem_pb(dbg, P0 + 0x08) & (1 << 12), "STATUS.TIMEOUT cleared"

    assert await J.read_mem_pb(dbg, 0x8000_0000) == 0x5443_4230, "flash magic"
    await J.write_mem_pb(dbg, P1 + 0x00, 0)
    await fault(0x8000_0000, False, 5, "bridge timeout")
    st = await J.read_mem_pb(dbg, BR1 + 0x04)
    assert st & 1, f"bridge STATUS.TIMEOUT ({st:x})"
    assert await J.read_mem_pb(dbg, BR1 + 0x00) & 1 == 0, "bridge EN cleared"
    dcsr = await dbg.read_reg(J.DCSR)
    await dbg.write_reg(J.DCSR, dcsr | (1 << 15))
    await J.write_mem_pb(dbg, 0x100, J.EBREAK)
    await dbg.write_reg(J.MTVEC, 0x100)
    await dbg.write_reg(J.DPC, 0x8000_0010)
    await dbg.resume()
    await dbg.wait_status(9)
    assert await dbg.read_reg(J.DPC) == 0x100
    assert await J.read_csr_pb(dbg, 0x342) == 1, "mcause: fetch fault"
    assert await dbg.read_reg(J.MEPC) == 0x8000_0010
    await dbg.write_reg(J.DCSR, dcsr)

    await J.write_mem_pb(dbg, BR1 + 0x04, 1)
    await J.write_mem_pb(dbg, P1 + 0x00, 0x18)
    await J.write_mem_pb(dbg, P1 + 0x00, 1)
    await J.write_mem_pb(dbg, BR1 + 0x00, 0x3)
    assert await J.read_mem_pb(dbg, BR1 + 0x04) & 1 == 0
    assert await J.read_mem_pb(dbg, 0x8000_0000) == 0x5443_4230, "flash after recovery"
    assert await J.read_mem_pb(dbg, 0x8000_0008) == (1 << num_cores) - 1, "flash word 2"

    import mbist as M
    chain = M.Chain(_MbistJtag(jt), _mbist_wrappers())
    imem0 = num_cores + 1
    await chain.write_ctrl([w.ctrl(en=int(k == imem0)) for k, w in enumerate(chain.wrappers)])
    dbg.dmi.ir = None
    await ClockCycles(dut.clk_PAD, 10)
    assert int(dut.u_chip_core.u_psm0.mbist.value) == 1, "PSM0 not in MBIST mode"
    sb0 = dut.u_chip_core.u_psm0.u_sbus
    stb_max = [0]

    async def stb_len():
        n = 0
        while True:
            await RisingEdge(dut.clk_PAD)
            n = n + 1 if int(sb0.r_stb.value) else 0
            stb_max[0] = max(stb_max[0], n)

    mon = cocotb.start_soon(stb_len())
    await fault(P0 + 0x08, False, 5, "PSM0 in MBIST")
    await fault(P0 + 0x10, True, 7, "PSM0 in MBIST")
    await fault(P0 + 0x38, False, 5, "PSM0 in MBIST, RXF")
    mon.cancel()
    dut._log.info(f"PSM0 register accesses under MBIST: strobe {stb_max[0]} clks")
    assert 0 < stb_max[0] <= 2, f"MBIST access strobe {stb_max[0]} clks"
    assert int(dut.u_chip_core.u_psm0.u_sbus.to_f.value) == 0, "TIMEOUT set by MBIST"
    chain.jtag.ir = None
    await chain.write_ctrl([w.ctrl(en=0) for w in chain.wrappers])
    dbg.dmi.ir = None
    await ClockCycles(dut.clk_PAD, 10)
    assert int(dut.u_chip_core.u_psm0.mbist.value) == 0
    st = await J.read_mem_pb(dbg, P0 + 0x08)
    assert st & ((1 << 12) | (1 << 8)) == 0, f"PSM0 STATUS after MBIST {st:x}"
    assert await J.read_mem_pb(dbg, P0 + 0x5C) == 3, "PSM0 STREAM reset by the MBIST hold"

    await dbg.write_reg(J.S0, s0)
    await dbg.write_reg(J.S1, s1)

@cocotb.test()
async def test_psm_stream(dut):
    """PSM STREAM (FIFO owners) is apart from CTRL: stopping the flash PSM
    (PSM1) with CTRL = 0 leaves both FIFOs with its bridge, which works
    again after a restart (CTRL = 1); STREAM is locked while the PSM runs,
    and a change of owner flushes the FIFO"""
    import jtag as J

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    cocotb.start_soon(spi_flash(dut, mkflash.build([(k, gcc_compile(blink(k))) for k in range(num_cores)])))
    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await boot_wait(dut)
    await jt.reset()
    await dbg.activate()
    await dbg.halt()

    P1, MAGIC = 0x4000_7000, 0x5443_4230
    CTRL, STATUS, FLAGS, TXF, STREAM = 0x00, 0x08, 0x0C, 0x34, 0x5C
    CFG_LOCKED = 1 << 5

    async def rd(off):
        return await J.read_mem_pb(dbg, P1 + off)

    async def wr(off, v):
        await J.write_mem_pb(dbg, P1 + off, v)

    async def tx_level():
        return (await rd(STATUS) >> 16) & 0xFF

    async def flash_ok(what):
        assert await J.read_mem_pb(dbg, 0x8000_0000) == MAGIC, f"flash magic ({what})"
        assert await J.read_mem_pb(dbg, 0x8000_0008) == (1 << num_cores) - 1, f"flash word 2 ({what})"

    await flash_ok("after boot")
    assert await rd(STREAM) == 3, "STREAM after boot"
    assert await rd(CTRL) == 1, "CTRL after boot: EN only"

    await wr(FLAGS, CFG_LOCKED)
    await wr(STREAM, 0)
    assert await rd(STREAM) == 3, "STREAM written while EN = 1"
    assert await rd(FLAGS) & CFG_LOCKED, "CFG_LOCKED after a STREAM write while EN = 1"
    await wr(FLAGS, CFG_LOCKED)
    await flash_ok("after the locked STREAM write")

    await wr(CTRL, 0)
    assert await rd(CTRL) == 0
    assert await rd(STREAM) == 3, "STREAM changed by CTRL = 0"
    await wr(TXF, 0x1234_5678)
    assert await tx_level() == 0, "TXF write reached TX while the bridge owns it"
    assert await rd(FLAGS) & CFG_LOCKED, "CFG_LOCKED after a TXF write to a bridge-owned TX"
    await wr(FLAGS, CFG_LOCKED)
    await wr(CTRL, 1)
    await flash_ok("after CTRL = 0, CTRL = 1")
    assert await rd(FLAGS) & CFG_LOCKED == 0

    await wr(CTRL, 0)
    await wr(STREAM, 2)
    assert await rd(STREAM) == 2
    await wr(TXF, 0x1234_5678)
    assert await tx_level() == 1, "TXF write with TX_SRC = 0"
    await wr(STREAM, 3)
    assert await tx_level() == 0, "TX not flushed by the change of owner"
    await wr(CTRL, 1)
    await flash_ok("after the owner round trip")
    assert await rd(FLAGS) & CFG_LOCKED == 0

    await wr(CTRL, 0)
    await wr(STREAM, 0)
    assert await rd(STREAM) == 0
    LOOP = 0x4000_1000 + 0x7F0
    await J.write_mem_pb(dbg, LOOP, 0x0000_006F)
    await dbg.write_reg(0x1001, LOOP)
    await dbg.write_reg(J.DPC, 0x4000_07C8)
    await dbg.resume()
    for _ in range(100):
        await ClockCycles(dut.clk_PAD, 1000)
        await dbg.halt()
        if await dbg.read_reg(J.DPC) == LOOP:
            break
        await dbg.resume()
    else:
        raise AssertionError("rom_flash_init did not return")
    assert await rd(STREAM) == 3, "STREAM after rom_flash_init"
    assert await rd(CTRL) == 1, "CTRL after rom_flash_init"
    await flash_ok("after rom_flash_init")


PSM_PROG = [0x5000_0101, 0x5000_0000, 0x2000_0701, 0x3000_0200, 0x6000_0000]
PSM_SET_PINDIRS = 0x5000_0501
PSM_PADS = [30 + n for n in range(16)]


@cocotb.test()
async def test_psm(dut):
    """PSM0 on pads 30-45: program and configuration over the serial bus,
    outputs on pins 0/8 at their pads, inputs from the other 14 pads into
    the RX FIFO, IRQ flag 0 to the CLIC (source 9)"""
    import jtag as J

    cocotb.start_soon(spi_flash(dut, b"\xff" * 64))
    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await ClockCycles(dut.clk_PAD, 3000)
    await jt.reset()
    await dbg.activate()
    await dbg.halt()

    pattern = 0b1010_0101_1100_0011 & ~0x0101
    for n in range(16):
        if n not in (0, 8):
            set_packed_field(dut.bidir_PAD, PSM_PADS[n], value=(pattern >> n) & 1)

    P = 0x4000_5000
    await J.write_mem_pb(dbg, 0x4000_3088, 0xC000_00FC)
    await J.write_mem_pb(dbg, 0x4000_4088, 0x3FFF)
    await J.write_mem_pb(dbg, P + 0x20, 4 << 8)
    await J.write_mem_pb(dbg, P + 0x24, 1 << 26 | 1 << 1)
    await J.write_mem_pb(dbg, P + 0x28, 8 << 20)
    await J.write_mem_pb(dbg, P + 0x18, 1)
    assert await J.read_mem_pb(dbg, P + 0x5C) == 3, "STREAM reset: the bridge owns the FIFOs"
    await J.write_mem_pb(dbg, P + 0x5C, 0)
    for k, w in enumerate(PSM_PROG):
        await J.write_mem_pb(dbg, P + 0x400 + 4 * k, w)
    for k, w in enumerate(PSM_PROG):
        assert await J.read_mem_pb(dbg, P + 0x400 + 4 * k) == w, f"IMEM[{k}]"
    await J.write_mem_pb(dbg, P + 0x3C, PSM_SET_PINDIRS)

    edges = [0, 0]

    async def count(k, pad):
        while True:
            await value_change_packed_field(dut.bidir_PAD, pad)
            edges[k] += 1

    for k, pad in enumerate((PSM_PADS[0], PSM_PADS[8])):
        cocotb.start_soon(count(k, pad))

    await J.write_mem_pb(dbg, P + 0x00, 1)
    status = await J.read_mem_pb(dbg, P + 0x08)
    assert status >> 24 == 128, f"RX level {status >> 24} (STATUS {status:08x})"
    assert edges[0] >= 100 and edges[1] >= 100, f"pin 0/8 pad edges {edges}"
    for _ in range(3):
        w = await J.read_mem_pb(dbg, P + 0x38)
        assert w & ~0x0101 == pattern, f"RXF {w:08x}, pads {pattern:04x}"
    assert await J.read_mem_pb(dbg, P + 0x10) & 1, "IRQF[0]"
    assert (await J.read_mem_pb(dbg, 0xC000_0084)) >> 9 & 1, "CLIC source 9 pending"
    await J.write_mem_pb(dbg, P + 0x00, 0)


@cocotb.test()
async def test_debug_blank(dut):
    """Blank flash: load and start the cores over JTAG; a held core, a
    held core started with MSG and RUN_SET"""
    import jtag as J

    logger = logging.getLogger("my_testbench")
    logger.setLevel(logging.INFO)

    cocotb.start_soon(spi_flash(dut, b"\xff" * 64))
    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await blank_wait(dut)
    await jt.reset()
    await dbg.activate()

    async def load(prog):
        for i in range(0, len(prog), 4):
            await J.write_mem_pb(dbg, i, int.from_bytes(prog[i:i + 4].ljust(4, b"\0"), "little"))
        for i in range(0, len(prog), 4):
            assert await J.read_mem_pb(dbg, i) == int.from_bytes(prog[i:i + 4].ljust(4, b"\0"), "little")

    SYS, MB = 0x4000_F000, 0x4000_E000
    await dbg.halt()
    pc = await dbg.read_reg(J.DPC)
    assert ROM <= pc < ROM + 0x300, f"core 0 at {pc:x}"
    await load(gcc_compile(blink(0)))

    for k in range(1, num_cores):
        if k == 1:
            await J.write_mem_pb(dbg, SYS + 0x0C, 2)
        assert await J.read_mem_pb(dbg, SYS + 0x10) & (1 << k), "HELD"
        await dbg.select(k)
        assert (await dbg.status()) & (1 << 12), "held core should be unavailable"
        await dbg.halt()
        assert await dbg.read_reg(J.DPC) == ROM
        await load(gcc_compile(blink(k)))
        await dbg.control(resumereq=1)
        await dbg.control()
        await dbg.wait_status(12)
        await dbg.select(0)
        await J.write_mem_pb(dbg, MB + 4 * k, 0)
        await J.write_mem_pb(dbg, SYS + 0x08, 1 << k)
        assert await J.read_mem_pb(dbg, SYS + 0x10) & (1 << k) == 0, "HELD after RUN_SET"

    await dbg.select(0)
    await dbg.write_reg(J.DPC, 0)
    await dbg.resume()

    edges = [0] * num_cores

    async def count(k):
        while True:
            await value_change_packed_field(dut.bidir_PAD, 39 + k)
            edges[k] += 1

    for k in range(num_cores):
        cocotb.start_soon(count(k))
    await ClockCycles(dut.clk_PAD, 12000)
    logger.info(f"JTAG-loaded cores, GPIO edges {edges}")
    assert all(e >= 4 for e in edges), edges


@cocotb.test()
async def test_sba(dut):
    """System bus access over JTAG while the cores run: GRAM and
    peripheral registers, 8/16/32-bit, block transfers, the flash window,
    sberror codes, sbbusyerror, side-effect-free reads (MAILBOX SEM), a
    halted core, a core held by SYSCTL RUN, ndmreset"""
    import jtag as J

    logger = logging.getLogger("my_testbench")
    logger.setLevel(logging.INFO)

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    flash = mkflash.build([(k, gcc_compile(blink(k))) for k in range(num_cores)])
    cocotb.start_soon(spi_flash(dut, flash))
    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await boot_wait(dut)
    await jt.reset()
    await dbg.activate()

    edges = [0] * num_cores

    async def count(k):
        while True:
            await value_change_packed_field(dut.bidir_PAD, 39 + k)
            edges[k] += 1

    for k in range(num_cores):
        cocotb.start_soon(count(k))

    G, SYS, MB = SOC["GRAM_BASE"] + 0x600, 0x4000_F000, 0x4000_E000
    PSM0 = 0x4000_5000

    cs = await dbg.dmi.read(J.SBCS)
    assert cs == 0x2004_0407, f"sbcs {cs:08x}"

    assert (await dbg.status()) & (1 << 11), "hart 0 running"
    await J.sba_write(dbg, G, 0x1122_3344)
    assert await J.sba_read(dbg, G) == 0x1122_3344
    assert await J.sba_read(dbg, SYS + 0x04) == num_cores, "SYSCTL INFO"
    await J.sba_write(dbg, MB + 4 * 2, 0xA5A5_0002)
    assert await J.sba_read(dbg, MB + 4 * 2) == 0xA5A5_0002
    await J.sba_write(dbg, G + 1, 0xAA, size=1)
    await J.sba_write(dbg, G + 2, 0xBBCC, size=2)
    assert await J.sba_read(dbg, G) == 0xBBCC_AA44
    for b in range(4):
        assert await J.sba_read(dbg, G + b, size=1) == (0xBBCC_AA44 >> (8 * b)) & 0xFF
    assert await J.sba_read(dbg, G + 2, size=2) == 0xBBCC
    assert await J.sba_read(dbg, G, size=2) == 0xAA44
    words = [0x5BA0_0000 + 0x1111 * k for k in range(16)]
    await J.sba_write_block(dbg, G + 0x10, words)
    assert await dbg.dmi.read(J.SBADDRESS0) == G + 0x10 + 4 * 16
    assert await J.sba_read_block(dbg, G + 0x10, 16) == words
    def le(buf, off, n=4):
        return int.from_bytes(buf[off:off + n], "little")
    assert await J.sba_read(dbg, 0x8000_0000) == le(flash, 0)
    assert await J.sba_read(dbg, 0x8000_0007, size=1) == flash[7]
    assert await J.sba_read_block(dbg, 0x8000_0040, 4) == [le(flash, 0x40 + 4 * k) for k in range(4)]
    assert (await dbg.status()) & (1 << 11), "hart 0 still running"

    async def fails(addr, size, err, write=False):
        try:
            if write:
                await J.sba_write(dbg, addr, 0, size)
            else:
                await J.sba_read(dbg, addr, size)
        except J.SbaError as e:
            assert e.err == err, f"{addr:08x}: sberror {e.err}, expected {err}"
        else:
            assert False, f"{addr:08x}: no sberror"
    await fails(0x8200_0000, 4, 2)
    await fails(0x8200_0000, 4, 2, write=True)
    await fails(0xC000_0000, 4, 2)
    await fails(0x2000_0000, 4, 2)
    await fails(G + 2, 4, 3)
    await fails(G + 1, 2, 3, write=True)
    await dbg.dmi.write(J.SBCS, 3 << 17 | J.SB_READONADDR)
    await dbg.dmi.write(J.SBADDRESS0, G)
    cs = await J.sba_wait(dbg)
    assert (cs >> 12) & 7 == 4, f"sbcs {cs:08x}"
    await dbg.dmi.write(J.SBADDRESS0, G)
    assert await J.sba_wait(dbg) == cs
    await dbg.dmi.write(J.SBCS, J.SB_ERROR | J.SB_SIZE[4])
    assert await J.sba_read(dbg, G) == 0xBBCC_AA44

    await J.sba_write(dbg, PSM0 + 0x5C, 0)
    await dbg.dmi.write(J.SBCS, J.SB_SIZE[4] | J.SB_READONADDR)
    await dbg.dmi.write(J.SBADDRESS0, PSM0 + 0x38)
    cs = await dbg.dmi.read(J.SBCS)
    assert cs & J.SB_BUSY, f"sbcs {cs:08x}"
    assert await dbg.dmi.read(J.SBADDRESS0) == PSM0 + 0x38
    await dbg.dmi.write(J.SBADDRESS0, G)
    await dbg.dmi.read(J.SBDATA0)
    cs = await dbg.dmi.read(J.SBCS)
    assert cs & J.SB_BUSYERROR and cs & J.SB_BUSY, f"sbcs {cs:08x}"
    t0 = get_sim_time("ns")
    cs = await J.sba_wait(dbg, tries=2000)
    logger.info(f"SBA read of an empty PSM FIFO: sbbusy for ~{(get_sim_time('ns') - t0) / 20:.0f} clks more")
    assert (cs >> 12) & 7 == 7 and cs & J.SB_BUSYERROR, f"sbcs {cs:08x}"
    assert await dbg.dmi.read(J.SBADDRESS0) == PSM0 + 0x38
    await dbg.dmi.write(J.SBCS, J.SB_ERROR | J.SB_BUSYERROR | J.SB_SIZE[4])
    await J.sba_write(dbg, PSM0 + 0x08, 1 << 12)

    SEM3 = MB + 0x80 + 4 * 3
    assert await J.sba_read(dbg, SEM3) == 0
    assert await J.sba_read(dbg, SEM3) == 0, "SBA read took the semaphore"

    await dbg.halt()
    assert await J.read_mem_pb(dbg, SEM3) == 0, "hart takes SEM[3]"
    assert await J.sba_read(dbg, SEM3) == 1
    assert await J.read_mem_pb(dbg, G + 0x10 + 4 * 5) == words[5]
    await J.sba_write(dbg, G + 0x20, 0x600D_CAFE)
    assert await J.read_mem_pb(dbg, G + 0x20) == 0x600D_CAFE
    await J.sba_write(dbg, SEM3, 0)
    await dbg.resume()

    if num_cores > 1:
        k = num_cores - 1
        await J.sba_write(dbg, SYS + 0x0C, 1 << k)
        assert await J.sba_read(dbg, SYS + 0x10) & (1 << k), "HELD"
        await dbg.select(k)
        assert (await dbg.status()) & (1 << 12), "held core unavailable"
        await dbg.select(0)
        await J.sba_write(dbg, G + 0x24, 0x4E1D_0000 + k)
        assert await J.sba_read(dbg, G + 0x24) == 0x4E1D_0000 + k
        img = gcc_compile(blink(k))
        assert await J.sba_read(dbg, 0x4000_2000 + 0x200 * k) == le(img, 0), "SRAM via COREMEM"

    e0 = list(edges)
    await ClockCycles(dut.clk_PAD, 3000)
    assert edges[0] > e0[0] and edges[0] >= 4, f"core 0 GPIO edges {edges}"

    await dbg.control(ndmreset=1)
    await dbg.dmi.write(J.SBCS, J.SB_SIZE[4] | J.SB_READONADDR)
    await dbg.dmi.write(J.SBADDRESS0, G)
    cs = await J.sba_wait(dbg)
    assert (cs >> 12) & 7 == 7, f"SBA in ndmreset: sbcs {cs:08x}"
    await dbg.dmi.write(J.SBCS, J.SB_ERROR | J.SB_SIZE[4])
    await dbg.control()
    await dbg.wait_status(24, 0)
    assert await J.sba_read(dbg, SYS + 0x04) == num_cores
    logger.info(f"SBA done; core GPIO edges {edges}")


async def remote_bitbang(dut, conn, half_ns=50):
    """Serve OpenOCD's remote_bitbang protocol (four-wire JTAG). RTL: straight
    into the TAP (the cJTAG bridge's outputs, forced). Gate level: through
    the cJTAG pads, each JTAG bit (TCK rising edge) one OScan1 bit; OpenOCD
    reads TDO ('R') with TCK low before the rising edge, so a read runs the
    bit there and the rising edge that follows is not run again."""
    if gl:
        jt, _ = cjtag_pads(dut)
        await jt.start()
        await jt.activate()
    else:
        core = dut.u_chip_core
        core.jtag_trst_n.value = Force(1)
    tck, tms, tdi, done = 0, 1, 0, False
    conn.setblocking(True)
    while True:
        data = conn.recv(65536)
        if not data:
            return
        out = bytearray()
        for c in data:
            if 0x30 <= c <= 0x37:
                v = c - 0x30
                tms, tdi = (v >> 1) & 1, v & 1
                if gl:
                    if (v >> 2) & 1 and not tck and not done:
                        await jt.clock(tms, tdi)
                    if (v >> 2) & 1 and not tck:
                        done = False
                else:
                    core.jtag_tms.value = Force(tms)
                    core.jtag_tdi.value = Force(tdi)
                    core.jtag_tck.value = Force((v >> 2) & 1)
                    await Timer(half_ns, "ns")
                tck = (v >> 2) & 1
            elif c == ord("R"):
                if gl:
                    tdo = await jt.clock(tms, tdi)
                    done = True
                else:
                    tdo = str(core.jtag_tdo.value) == "1"
                out += b"1" if tdo else b"0"
            elif c == ord("Q"):
                conn.sendall(out)
                return
        if out:
            conn.sendall(out)


OPENOCD_CFG = """
adapter driver remote_bitbang
remote_bitbang host 127.0.0.1
remote_bitbang port {port}
transport select jtag
jtag newtap tricycle cpu -irlen 5 -expected-id 0x10001001
{targets}
riscv set_command_timeout_sec 120
telnet_port disabled
tcl_port disabled
gdb_port {gdb_port}
init
"""

OPENOCD_TEST = """
proc check {{name value}} {{ echo "CHECK $name [string trim $value]" }}
targets tricycle.cpu0
mww 0x40001700 0x5ba0cafe
check sba_run [mdw 0x40001700]
check sba_rom [mdw 0x40000000 2]
halt
check pc [reg pc]
check rom [mdw 0x40000000 2]
mww 0x100 0xcafef00d
check mem [mdw 0x100]
check a0 [reg a0]
bp {bp:#x} 2 hw
resume
wait_halt 120000
check bp_pc [reg pc]
rbp {bp:#x}
step
check step_pc [reg pc]
reset halt
check reset_pc [reg pc]
resume
shutdown
"""

GDB_TEST = """
set architecture riscv:rv32
set remotetimeout 600
set pagination off
file {elf}
target extended-remote :{port}
monitor halt
load
set $pc = 0
break *odd
continue
printf "CHECK sw_bp %x\\n", $pc
stepi
stepi
printf "CHECK stepi %x\\n", $pc
delete
hbreak *mis32
continue
printf "CHECK hw_bp %x\\n", $pc
printf "CHECK a0 %x\\n", $a0
delete
detach
"""


async def run_openocd(dut, cfg_text, logfile, gdb_script=None, gdb_port=None):
    """Run OpenOCD (and optionally GDB) against the sim; returns their output"""
    import socket

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    cfg = Path(logfile).with_suffix(".cfg")
    cfg.write_text(cfg_text.replace("{port}", str(port)))
    log = open(logfile, "w")
    ocd = subprocess.Popen(["openocd", "-f", str(cfg)], stdout=log, stderr=subprocess.STDOUT)
    srv.settimeout(60)
    conn, _ = srv.accept()
    gdb = []
    if gdb_script:
        import threading
        import time

        gdb_file = Path(logfile).with_suffix(".gdb")
        gdb_file.write_text(gdb_script)

        def gdb_thread():
            deadline = time.time() + 600
            while f"Listening on port {gdb_port} for gdb" not in Path(logfile).read_text():
                if time.time() > deadline or ocd.poll() is not None:
                    ocd.terminate()
                    return
                time.sleep(0.2)
            with open(Path(logfile).with_suffix(".gdblog"), "w") as gdb_log:
                p = subprocess.Popen([GDB, "--batch", "-x", str(gdb_file)],
                                     stdout=gdb_log, stderr=subprocess.STDOUT)
                gdb.append(p)
                try:
                    p.wait(timeout=1800)
                except subprocess.TimeoutExpired:
                    p.kill()
            ocd.terminate()

        threading.Thread(target=gdb_thread, daemon=True).start()
    try:
        await remote_bitbang(dut, conn)
    finally:
        conn.close()
        srv.close()
        for p in gdb:
            if p.poll() is None:
                p.kill()
        if ocd.poll() is None:
            ocd.terminate()
        ocd.wait(timeout=60)
        log.close()
    out = Path(logfile).read_text()
    if gdb_script and gdb:
        gdb[0].wait(timeout=60)
        out += Path(logfile).with_suffix(".gdblog").read_text()
    return out


def checks(text):
    return dict(re.findall(r"CHECK (\S+) (.*)", text))


@cocotb.test(skip=shutil.which("openocd") is None)
async def test_openocd(dut):
    """OpenOCD and GDB over remote_bitbang: memory by system bus access while
    the core runs, halt, memory, breakpoints, step"""
    logger = logging.getLogger("my_testbench")
    logger.setLevel(logging.INFO)

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    build = Path(__file__).resolve().parent / "sim_build"
    elf = build / "debug_prog.elf"
    prog, syms, insns = gcc_compile(DEBUG_PROG, march="rv32ic", info=True, elf=elf)
    images = [(0, prog)] + [(k, gcc_compile(blink(k))) for k in range(1, num_cores)]
    cocotb.start_soon(spi_flash(dut, mkflash.build(images)))
    await start_up(dut)
    await boot_wait(dut)

    targets = "\n".join(
        f"target create tricycle.cpu{k} riscv -chain-position tricycle.cpu -coreid {k}"
        + (" -gdb-port disabled" if k else "") + "\n"
        f"tricycle.cpu{k} riscv set_mem_access sysbus progbuf"
        for k in range(num_cores))

    cfg = OPENOCD_CFG.format(port="{port}", targets=targets, gdb_port="disabled")
    cfg += OPENOCD_TEST.format(bp=syms["al32"])
    out = await run_openocd(dut, cfg, build / "openocd.log")
    c = checks(out)
    logger.info(f"OpenOCD: {c}")
    assert "5ba0cafe" in c.get("sba_run", ""), out[-3000:]
    assert f"{rom_word(0):08x}" in c.get("sba_rom", ""), out[-3000:]
    assert f"{rom_word(0):08x}" in c.get("rom", ""), out[-3000:]
    assert "cafef00d" in c.get("mem", ""), out[-3000:]
    assert "0x40004000" in c.get("a0", ""), out[-3000:]
    assert f"{syms['al32']:#010x}" in c.get("bp_pc", ""), out[-3000:]
    step_pc = int(c["step_pc"].split()[-1], 16)
    assert step_pc in insns and step_pc != syms["al32"], out[-3000:]
    assert "0x40000000" in c.get("reset_pc", ""), out[-3000:]

    if shutil.which(GDB) is None:
        logger.warning(f"{GDB} not found: GDB stage skipped (set GDB=...)")
        return
    import socket
    with socket.socket() as tmp:
        tmp.bind(("127.0.0.1", 0))
        gdb_port = tmp.getsockname()[1]
    cfg = OPENOCD_CFG.format(port="{port}", targets=targets, gdb_port=gdb_port)
    gdb_script = GDB_TEST.format(port=gdb_port, elf=elf)
    out = await run_openocd(dut, cfg, build / "openocd_gdb.log", gdb_script, gdb_port)
    c = checks(out)
    logger.info(f"GDB: {c}")
    assert c.get("sw_bp") == f"{syms['odd']:x}", out[-3000:]
    assert int(c["stepi"], 16) in insns, out[-3000:]
    assert c.get("hw_bp") == f"{syms['mis32']:x}", out[-3000:]
    assert c.get("a0") == "40004000", out[-3000:]


@cocotb.test()
async def test_cjtag(dut):
    """cJTAG bridge on the TCKC/TMSC pads in front of the TAP: the TAP is
    held in reset until activation; OScan1 bits reach the TAP (IDCODE,
    BYPASS, DTMCS, a debug halt); a reset escape resets the TAP"""
    import jtag as J

    cocotb.start_soon(spi_flash(dut, b"\xff" * 64))
    jt, dbg = cjtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await ClockCycles(dut.clk_PAD, 3000)
    core = None if gl else dut.u_chip_core

    for _ in range(9):
        await jt.cycle(0)
    if core is not None:
        st = (str(core.jtag_online.value), str(core.jtag_trst_n.value),
              str(core.u_cjtag.trst_n.value), str(core.jtag_tmsc_oe.value))
        assert st == ("0", "0", "0", "0"), f"offline: online, trst_n, bridge trst_n, tmsc_oe {st}"

    await jt.reset()
    if core is not None:
        assert core.jtag_online.value == 1 and core.jtag_trst_n.value == 1
    idcode = await jt.shift_dr(0, 32)
    assert idcode == IDCODE, f"IDCODE {idcode:08x}"

    await jt.shift_ir(0x1F)
    assert await jt.shift_dr(0b1011, 5) == 0b10110

    assert (await dbg.dmi.dtmcs()) & 0xF == 1, "DTMCS version 0.13"
    await dbg.activate()
    await dbg.halt()
    pc = await dbg.read_reg(J.DPC)
    assert ROM <= pc < ROM + 0x200, f"core 0 at {pc:x}"
    await dbg.resume()

    await jt.shift_ir(0x1F)
    await jt.escape(jt.ESC_RST)
    await jt.cycle(0)
    if core is not None:
        assert core.jtag_online.value == 0 and core.jtag_trst_n.value == 0
    await jt.activate()
    await jt.clock(0)
    idcode = await jt.shift_dr(0, 32)
    assert idcode == IDCODE, f"after reset escape: {idcode:08x}"


def _mbist_wrappers():
    """The 1500 chain from TDI: the cores' SRAMs, the boot ROM, PSM0's and
    PSM1's IMEM, TX and RX FIFO, then GRAM's four SRAMs"""
    import mbist as M
    hexf = Path(__file__).resolve().parent.parent / "src/core/boot_rom.hex"
    image = M.read_hex(str(hexf))
    image += [0] * (2048 - len(image))
    wr = [M.Wrapper(512, 8, k) for k in range(num_cores)]
    wr += [M.RomWrapper(2048, 8, num_cores, image)]
    wr += [M.Wrapper(128, 32, num_cores + 1 + k) for k in range(6)]
    wr += [M.Wrapper(512, 8, num_cores + 7 + k) for k in range(4)]
    return wr


class _MbistJtag:
    """The chip's JTAG driver with the interface mbist.Chain expects"""

    def __init__(self, jt):
        self.jt, self.ir, self.ticks = jt, None, 0

    async def shift_ir(self, value):
        self.ir = value
        self.ticks += 11
        return await self.jt.shift_ir(value)

    async def shift_dr(self, value, n):
        self.ticks += n + 5
        return await self.jt.shift_dr(value, n)

    async def idle(self, n):
        self.ticks += n
        await self.jt.idle(n)


@cocotb.test()
async def test_mbist(dut):
    """MBIST over JTAG: March C- on every core's SRAM, the PSMs' six
    memories and GRAM's four SRAMs, and the boot ROM's signature against the expected one
    (EXP_SIG, from the image)"""
    import mbist as M

    cocotb.start_soon(spi_flash(dut, b"\xff" * 64))
    jt, _ = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await jt.reset()

    wr = _mbist_wrappers()
    rom = wr[num_cores]
    chain = M.Chain(_MbistJtag(jt), wr)
    every = [True] * len(wr)

    info = await chain.access_reg(M.MB_INFO, [0] * len(wr))
    assert info == [w.info() for w in wr], [hex(i) for i in info]
    exp = await chain.access_reg(M.MB_EXP, [0 if w is rom else None for w in wr])
    assert exp[num_cores] == rom.signature(), f"EXP_SIG {exp[num_cores]:x}, image {rom.signature():x}"

    await chain.write_ctrl([w.ctrl(start=1) for w in wr])
    await chain.wait_ready(every)
    st = await chain.read_status(every)
    for k, s in enumerate(st):
        assert s.done and not s.fail, f"wrapper {k}: {s}"
    assert st[num_cores].sig == rom.signature(), f"ROM signature {st[num_cores].sig:x}"

    await chain.write_ctrl([w.ctrl(en=0) for w in wr])


@cocotb.test()
async def test_cjtag_mbist(dut):
    """MBIST through the cJTAG (OScan1) pads end to end: March C- on GRAM's
    first SRAM with the other wrappers bypassed, then INFO of every wrapper"""
    import mbist as M

    cocotb.start_soon(spi_flash(dut, b"\xff" * 64))
    jt, _ = cjtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await jt.reset()

    wr = _mbist_wrappers()
    k = num_cores + 7
    chain = M.Chain(_MbistJtag(jt), wr)
    sel = [i == k for i in range(len(wr))]

    await chain.write_ctrl([wr[k].ctrl(start=1) if s else None for s in sel])
    ticks = await chain.wait_ready(sel)
    st = await chain.read_status(sel)
    assert st[k].done and not st[k].fail, f"GRAM SRAM 0: {st[k]}"
    assert all(s is None for i, s in enumerate(st) if i != k)
    await chain.write_ctrl([wr[k].ctrl(en=0) if s else None for s in sel])
    info = await chain.access_reg(M.MB_INFO, [0] * len(wr))
    assert info == [w.info() for w in wr], [hex(i) for i in info]
    dut._log.info(f"March C- through cJTAG: ready after {ticks} TCK")


CJTAG_DEBUG_PROG = """
.globl _start
_start: li      s1, 0
1:      addi    s1, s1, 1
        j       1b
"""


@cocotb.test()
async def test_cjtag_debug(dut):
    """RISC-V debug through the cJTAG (OScan1) pads end to end: halt and
    resume a running core, abstract register reads and a write"""
    import jtag as J

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    images = [(0, gcc_compile(CJTAG_DEBUG_PROG))] + \
        [(k, gcc_compile(blink(k))) for k in range(1, num_cores)]
    cocotb.start_soon(spi_flash(dut, mkflash.build(images)))
    jt, dbg = cjtag_pads(dut)
    await jt.start()
    await start_up(dut)
    await boot_wait(dut)
    await jt.reset()
    await dbg.activate()

    await dbg.halt()
    pc = await dbg.read_reg(J.DPC)
    assert pc < 0x170, f"core 0 at {pc:x}, not in its SRAM"
    assert (await dbg.read_reg(J.DCSR)) >> 28 == 4, "dcsr.debugver"
    assert await dbg.read_reg(J.MHARTID) == 0
    n0 = await dbg.read_reg(J.S1)
    assert n0 > 0, "core 0 counter"
    assert await dbg.read_reg(J.S1) == n0, "counter moved while halted"
    await dbg.write_reg(J.GPR + 10, 0x1234_5678)
    assert await dbg.read_reg(J.GPR + 10) == 0x1234_5678

    await dbg.resume()
    await ClockCycles(dut.clk_PAD, 2000)
    await dbg.halt()
    n1 = await dbg.read_reg(J.S1)
    assert n1 > n0, f"counter {n0} -> {n1} across resume"
    assert await dbg.read_reg(J.GPR + 10) == 0x1234_5678, "a0 after resume"

    if num_cores > 1:
        await dbg.select(1)
        await dbg.halt()
        assert await dbg.read_reg(J.MHARTID) == 1
        await dbg.resume()
        await dbg.select(0)
    await dbg.resume()


HOLD_NEW0 = """
#include "soc_map.h"
.globl _start
_start: li      s0, GRAM_BASE
        li      s2, SYSCTL_BASE
        li      s1, 0
1:      addi    s1, s1, 1
        sw      s1, 0x3F0(s0)   /* count */
        li      t0, 50
        bne     s1, t0, 1b
        sw      zero, 0(s2)     /* RUN = 0: would hold every core */
2:      addi    s1, s1, 1
        sw      s1, 0x3F0(s0)
        j       2b
"""

HOLD_CORE1 = """
#include "soc_map.h"
.globl _start
_start: li      s0, GRAM_BASE
        li      s2, SYSCTL_BASE
        lw      t0, 0(s2)
        sw      t0, 0x3E0(s0)   /* RUN as core 1 starts */
        lw      t0, 0x10(s2)
        sw      t0, 0x3E4(s0)   /* HELD */
        li      t0, COREMEM_BASE  /* core 0's SRAM at offset 0 */
        la      t1, new0
        la      t2, new0_end
1:      lw      a0, 0(t1)
        sw      a0, 0(t0)
        addi    t0, t0, 4
        addi    t1, t1, 4
        bltu    t1, t2, 1b
        li      t0, MBOX_BASE
        sw      zero, 0(t0)     /* MSG[0]: the new code at 0 */
        li      t0, 1
        sw      t0, 0x08(s2)    /* RUN_SET: release core 0 */
        sw      t0, 0x3E8(s0)
2:      j       2b
        .balign 4
new0:
NEW0
new0_end:
"""


@cocotb.test()
async def test_core0_hold(dut):
    """SYSCTL RUN: core 0 holds itself (run mask without bit 0), core 1
    rewrites core 0's SRAM through COREMEM and releases it (BOOTED: straight
    to MSG[0]); a RUN write of 0 releases core 0 (it keeps running) and
    holds the others"""
    if num_cores < 2:
        return
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash
    import jtag as J

    new0 = gcc_compile(HOLD_NEW0)
    words = "\n".join(f"        .word   {int.from_bytes(new0[i:i + 4].ljust(4, b'\0'), 'little'):#010x}"
                      for i in range(0, len(new0), 4))
    core1 = gcc_compile(HOLD_CORE1.replace("NEW0", words))
    images = [(0, gcc_compile(blink(0))), (1, core1)]
    cocotb.start_soon(spi_flash(dut, mkflash.build(images, run=0b010)))
    edges = 0

    async def count():
        nonlocal edges
        while True:
            await value_change_packed_field(dut.bidir_PAD, 39)
            edges += 1

    await start_up(dut)
    sc = dut.u_chip_core.u_sysctl
    run_seen = set()

    async def watch_run():
        while True:
            await RisingEdge(dut.clk_PAD)
            run_seen.add(int(sc.core_run.value))

    await boot_wait(dut, -2000)
    cocotb.start_soon(watch_run())
    cocotb.start_soon(count())
    await ClockCycles(dut.clk_PAD, 60000)
    jt, dbg = jtag_pads(dut)
    await jt.start()
    await jt.reset()
    await dbg.activate()
    await dbg.halt()
    G = SOC["GRAM_BASE"]
    r = [await J.read_mem_pb(dbg, G + o) for o in (0x3E0, 0x3E4, 0x3E8, 0x3F0)]
    dut._log.info(f"core 1 saw RUN {r[0]:03b} HELD {r[1]:03b}, done {r[2]}; core 0 count {r[3]}; "
                  f"RUN values {sorted(run_seen)}; core 0 blink edges {edges}")
    assert r[0] & 1 == 0 and r[1] & 1, "core 0 not held after the boot"
    assert r[2] == 1, "core 1 did not finish"
    assert r[3] > 50, f"core 0's new code: count {r[3]}"
    assert edges == 0, "core 0 ran its boot image"
    assert int(sc.core_run.value) == 1, f"RUN {int(sc.core_run.value):03b} after RUN = 0"
    assert 0 not in run_seen, "RUN was 0"
    pc = await dbg.read_reg(J.DPC)
    assert pc < 0x170, f"core 0 at {pc:x}, not in its SRAM"
    await dbg.resume()
    await ClockCycles(dut.clk_PAD, 5000)
    await dbg.halt()
    assert await J.read_mem_pb(dbg, G + 0x3F0) > r[3], "core 0 stopped after RUN = 0"


M_PAIRS = [(-98765, 77), (-2**31, -1), (-7, 0), (0x12345678, -0x6543210F)]
M_OPS = ["mul", "mulh", "mulhsu", "mulhu", "div", "divu", "rem", "remu"]
M_EMUL_PROG = """
#include "soc_map.h"
#define GRAM  GRAM_BASE
#define TIME  (TIMER0_BASE + 0x80)
.globl _start
_start: li      sp, 0x170
        li      s1, GRAM + OUT
        sw      zero, 0(s1)
        li      a5, 0x12345678  /* sentinels: unchanged */
        li      t6, 0x0BADF00D
        li      s11, -3
#if PART & 1
        la      s0, pairs
        li      s2, NPAIRS
        addi    s1, s1, 4
1:      lw      a1, 0(s0)
        lw      a2, 4(s0)
OPS
        addi    s1, s1, 32
        addi    s0, s0, 8
        addi    s2, s2, -1
        bnez    s2, 1b
#endif
#if PART & 2
        li      s1, GRAM + OUT + 4 + 32 * NPAIRS
        li      s3, -7          /* registers outside the frame */
        li      s4, 3
        mul     s5, s3, s4      /* -21 */
        div     s6, s3, s4      /* -2 */
        li      a3, -5
        mul     a3, a3, a3      /* rs1 = rs2 = rd: 25 */
        li      s7, 0x10000
        mulhu   s7, s7, s7      /* 1 */
        li      t1, 9
        mul     x0, t1, t1      /* rd = x0 */
        li      t0, 6
        mul     t0, t0, t1      /* rd = t0: 54 */
        li      ra, 3
        mul     ra, ra, ra      /* 9 */
        li      a1, 5
        div     a4, a1, x0      /* -1 */
        remu    a1, a1, x0      /* 5 */
        sw      s5, 0(s1)
        sw      s6, 4(s1)
        sw      a3, 8(s1)
        sw      s7, 12(s1)
        sw      x0, 16(s1)
        sw      t1, 20(s1)
        sw      t0, 24(s1)
        sw      ra, 28(s1)
        sw      a4, 32(s1)
        sw      a1, 36(s1)
        sw      a5, 40(s1)
        sw      t6, 44(s1)
        sw      s11, 48(s1)
        sw      sp, 52(s1)
#endif
#if PART & 8
        li      s1, GRAM        /* the other programs done: ROM uncontended */
3:      lw      t0, WAIT0(s1)
        lw      t1, WAIT1(s1)
        and     t0, t0, t1
        beqz    t0, 3b
#endif
#if PART & 4
        li      s1, GRAM + OUT + 4 + 32 * NPAIRS + 56
        li      s3, TIME        /* timings: none, mul, mulh, div, remu */
        li      a1, 12345
        li      a2, -6789
        lw      t3, 0(s3)
        lw      t4, 0(s3)
        sub     t4, t4, t3
        sw      t4, 0(s1)
        lw      t3, 0(s3)
        mul     a0, a1, a2
        lw      t4, 0(s3)
        sub     t4, t4, t3
        sw      t4, 4(s1)
        lw      t3, 0(s3)
        mulh    a0, a1, a2
        lw      t4, 0(s3)
        sub     t4, t4, t3
        sw      t4, 8(s1)
        lw      t3, 0(s3)
        div     a0, a2, a1
        lw      t4, 0(s3)
        sub     t4, t4, t3
        sw      t4, 12(s1)
        lw      t3, 0(s3)
        remu    a0, a2, a1
        lw      t4, 0(s3)
        sub     t4, t4, t3
        sw      t4, 16(s1)
#endif
        li      s1, GRAM + OUT
        li      t0, 1
        sw      t0, 0(s1)
2:      j       2b
#if PART & 1
        .balign 4
pairs:
PAIRS
#endif
"""


def m_ref(op, x, y):
    """RV32 M results (32-bit words)"""
    m = 0xFFFF_FFFF
    ux, uy = x & m, y & m
    sx = ux - (1 << 32) if ux >> 31 else ux
    sy = uy - (1 << 32) if uy >> 31 else uy
    if op == "mul":
        return (sx * sy) & m
    if op == "mulh":
        return ((sx * sy) >> 32) & m
    if op == "mulhsu":
        return ((sx * uy) >> 32) & m
    if op == "mulhu":
        return ((ux * uy) >> 32) & m
    if op in ("div", "rem"):
        if sy == 0:
            return m if op == "div" else ux
        if sx == -2**31 and sy == -1:
            return ux if op == "div" else 0
        q = abs(sx) // abs(sy) * (1 if (sx < 0) == (sy < 0) else -1)
        return (q if op == "div" else sx - q * sy) & m
    if uy == 0:
        return m if op == "divu" else ux
    return (ux // uy if op == "divu" else ux % uy) & m


def m_emul_prog(out, part=7, wait=(0, 0), m_pairs=M_PAIRS):
    ops = "\n".join(f"        {op:<8}a0, a1, a2\n        sw      a0, {4 * i}(s1)" for i, op in enumerate(M_OPS))
    pairs = "\n".join(f"        .word   {x & 0xFFFFFFFF:#x}, {y & 0xFFFFFFFF:#x}" for x, y in m_pairs)
    return (M_EMUL_PROG.replace("NPAIRS", str(len(m_pairs))).replace("OPS", ops)
            .replace("PAIRS", pairs).replace("OUT", str(out)).replace("PART", str(part))
            .replace("WAIT0", str(wait[0])).replace("WAIT1", str(wait[1])))


@cocotb.test()
async def test_rom_m_emul(dut):
    """M extension emulated by the boot ROM's trap handler: rv32imc code
    from core 0's SRAM and from the flash (core 1, XIP), every M
    instruction with edge cases (split over cores 0 and 2), rd = x0,
    rs1 = rs2 = rd, registers in and out of the handler's frame; clocks
    per emulated instruction"""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash

    outs = (0x000, 0x280, 0x140)
    parts = (1, 2 | 4, 1 | 4 | 8)
    h = len(M_PAIRS) // 2
    pairs = (M_PAIRS[:h], [], M_PAIRS[h:])
    bins = [gcc_compile(m_emul_prog(o, p, (outs[0], outs[1]), pr), march="rv32imc_zicsr",
                        ld="xip" if core == 1 else "sram")
            for core, (o, p, pr) in enumerate(zip(outs, parts, pairs))]
    dut._log.info(f"programs {[len(b) for b in bins]} B")
    for b in (bins[0], bins[2]):
        assert len(b) <= 0x170 - 64, "no room for the trap frame below sp"
    images = [(0, bins[0]), (1, b"", SOC["FLASH_BASE"] + 0x400), (2, bins[2])]
    cocotb.start_soon(spi_flash(dut, mkflash.build(images, blobs={0x400: bins[1]})))
    await start_up(dut)
    await boot_wait(dut, 20000)

    async def word(a):
        return gram_peek(dut, SOC["GRAM_BASE"] + a)

    exp_special = [(-21) & 0xFFFFFFFF, (-2) & 0xFFFFFFFF, 25, 1, 0, 9, 54, 9, 0xFFFFFFFF, 5,
                   0x12345678, 0x0BADF00D, (-3) & 0xFFFFFFFF, 0x170]
    names = ["s5 mul", "s6 div", "a3 mul rs1=rs2=rd", "s7 mulhu", "x0", "t1", "t0 = rd",
             "ra = rd", "div by x0", "remu by x0", "a5", "t6", "s11", "sp"]
    for core, (out, part, pr) in enumerate(zip(outs, parts, pairs)):
        await gram_wait(dut, SOC["GRAM_BASE"] + out, 1)
        a = out + 4
        for x, y in pr:
            for op in M_OPS:
                got, exp = await word(a), m_ref(op, x, y)
                assert not part & 1 or got == exp, f"core {core}: {op} {x:#x}, {y:#x}: {got:#x} != {exp:#x}"
                a += 4
        for n, e in zip(names, exp_special):
            got = await word(a)
            assert not part & 2 or got == e, f"core {core}: {n}: {got:#x} != {e:#x}"
            a += 4
        if not part & 4:
            continue
        t = [await word(a + 4 * i) for i in range(5)]
        cost = {op: t[i + 1] - t[0] for i, op in enumerate(("mul", "mulh", "div", "remu"))}
        dut._log.info(f"core {core} ({'flash XIP' if core == 1 else 'SRAM, others idle'}): emulated clocks "
                      f"(12345 x -6789, -6789 / 12345) {cost}, TIME read pair {t[0]}")


ROM_FLASH_C = r"""
#include "rom.h"                /* with soc_map.h */
#define G   ((volatile int *)GRAM_BASE)
#define BUF ((unsigned char *)(GRAM_BASE + 0x340))
int main(void)
{
    G[0xC2] = rom_flash_erase(0, 0x10000, 12);
    G[0xC3] = rom_flash_erase(0, 0x10100, 12);  /* not aligned */
    G[0xC4] = rom_flash_erase(0, 0x10000, 13);  /* no such size */
    memset(BUF, 0xA5, 0x40);
    for (int i = 0; i < 0x20; i++)
        BUF[i] = i * 7;
    G[0xC5] = rom_flash_program(0, 0x100F0, BUF, 0x40);  /* across a page */
    ((void (*)(void))(FLASH_BASE + 0x400))();   /* ROM_XIP_C */
    return 0;
}
"""

ROM_XIP_C = r"""
#include "rom.h"                /* with soc_map.h */
#define G   ((volatile int *)GRAM_BASE)
#define BUF ((unsigned char *)(GRAM_BASE + 0x340))
#define XIP ((volatile unsigned char *)FLASH_BASE)
int main(void)
{
    G[0xC1] = rom_flash_read_id(0);         /* from code in the flash */
    G[0xC6] = rom_flash_read_status(0);
    G[0xC7] = rom_flash_cmd(0x9F, 0, 0, 0, 0, 3, 0, 0);
    int bad = 0;
    for (int i = 0; i < 0x40; i++)
        bad += XIP[0x100F0 + i] != BUF[i];
    G[0xC8] = bad;
    G[0xC9] = *(volatile int *)(FLASH_BASE + 0x10200);
    G[0xCA] = 0x600D;
    G[0xC0] = 1;
    return 0;
}
"""

ROM_UART_C = r"""
#include "rom.h"                /* with soc_map.h */
#define G ((volatile int *)GRAM_BASE)
static const char msg[] = "ROM ok\n";
int main(void)
{
    char *g = (char *)(GRAM_BASE + 0x210);
    rom_uart_init(DIV);
    memset(g, 'x', 12);
    G[0x81] = memcpy(g + 2, msg, 3) == g + 2;
    G[0x82] = rom_getc_nb();    /* nothing yet: the test sends after the message */
    rom_puts(msg);
    int c = rom_getc();
    rom_putc(c + 1);
    G[0x83] = c;
    G[0x80] = 1;
    return 0;
}
"""


@cocotb.test()
async def test_rom_services(dut):
    """Boot ROM services from C through fw/link/rom_syms.ld (rv32ic, no
    muldiv.S): the header, multiply and divide, memcpy, memset, the UART,
    and the SPI flash helpers (read ID, erase, program across a page from
    GRAM, the errors) with XIP reads and code from the flash afterwards"""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import mkflash
    import jtag as J

    flash_bin, fsyms = gcc_compile_c(ROM_FLASH_C, "sram", rom=True)
    xip_bin, _ = gcc_compile_c(ROM_XIP_C, "xip", rom=True)
    mul_bin, msyms = gcc_compile_c(C_MULDIV, "sram", {"N": 2, "OUT": 0x41}, rom=True)
    uart_bin, usyms = gcc_compile_c(ROM_UART_C, "sram", {"DIV": UART_DIV}, rom=True)
    dut._log.info(f"programs: flash {len(flash_bin)} B, muldiv {len(mul_bin)} B, uart {len(uart_bin)} B")
    for syms in (fsyms, msyms, usyms):
        assert syms["__bss_end"][0] <= 0x170 - 48, "no room for the stack"
    images = [(0, flash_bin), (1, mul_bin), (2, uart_bin)]
    old = bytes((i * 3) & 0xFF for i in range(0x1000))
    st = {}
    flog = []
    cocotb.start_soon(spi_flash(dut, mkflash.build(images, blobs={0x400: xip_bin, 0x10000: old}),
                                log=flog, state=st))
    bit = UART_DIV / 16 * 20
    set_packed_field(dut.bidir_PAD, 1, value=1)

    async def uart_rx_byte():
        await wait_level(dut.bidir_PAD, 0, 0)
        t0 = get_sim_time("ns")
        v = 0
        for i in range(9):
            await Timer(round(t0 + (1.5 + i) * bit - get_sim_time("ns")), "ns")
            b = int(str(get_packed_field(dut.bidir_PAD, 0)))
            if i < 8:
                v |= b << i
            else:
                assert b == 1, "stop bit"
        await wait_level(dut.bidir_PAD, 0, 1)
        return v

    async def uart_tx_byte(v):
        for b in [0] + [(v >> i) & 1 for i in range(8)] + [1]:
            set_packed_field(dut.bidir_PAD, 1, value=b)
            await Timer(round(bit), "ns")

    jt, dbg = jtag_pads(dut)
    await jt.start()
    await start_up(dut)
    rx = bytes([await with_timeout(uart_rx_byte(), 30, "ms") for _ in range(7)])
    assert rx == b"ROM ok\n", f"TX {rx}"
    await ClockCycles(dut.clk_PAD, 200)
    await uart_tx_byte(0x5A)
    echo = await with_timeout(uart_rx_byte(), 2, "ms")
    assert echo == 0x5B, f"echo {echo:02x}"

    async def word(i):
        return gram_peek(dut, SOC["GRAM_BASE"] + 4 * i)

    for i, n in ((0xC0, 1), (0x40, 2), (0x80, 1)):
        await gram_wait(dut, SOC["GRAM_BASE"] + 4 * i, n, clks=5_000_000)
    await jt.reset()
    await dbg.activate()
    await dbg.halt()
    assert await J.read_mem_pb(dbg, SOC["ROM_BASE"] + 0x7A0) == 0x4D4F5254
    ver = await J.read_mem_pb(dbg, SOC["ROM_BASE"] + 0x7A4)
    dut._log.info(f"ROM header: version {ver >> 16}, {ver & 0xFFFF} entries")
    assert ver >> 16 == 1
    m = 0xFFFF_FFFF
    got = [await word(0xC1 + i) for i in range(10)]
    exp = [FLASH_ID, 0, -2 & m, -2 & m, 0, 0, FLASH_ID, 0, m, 0x600D]
    assert got == exp, f"flash results {[hex(v) for v in got]} != {[hex(v) for v in exp]}"
    buf = bytes((i * 7) & 0xFF for i in range(0x20)) + b"\xa5" * 0x20
    mem = st["mem"]
    assert mem[0x100F0:0x10130] == buf, "programmed bytes"
    bad = [hex(a) for a in range(0x10000, 0x11000)
           if not 0x100F0 <= a < 0x10130 and a < len(mem) and mem[a] != 0xFF]
    if bad:
        raise AssertionError(f"not erased (len {len(mem):#x}): {len(bad)} bytes, first {bad[:8]}, "
                             f"{bytes(mem[int(bad[0], 16):int(bad[0], 16) + 8]).hex()}")
    ops = [c for c, _ in flog]
    dut._log.info(f"flash commands: {[hex(c) for c in ops if c != 0x03][:40]}")
    assert (0x20, 0x10000) in flog and (0x02, 0x100F0) in flog and (0x02, 0x10100) in flog
    for i, (x, y) in enumerate(zip([1234567, -2**31], [-321, -1])):
        got = [await word(0x41 + 5 * i + j) for j in range(5)]
        assert got == c_muldiv_ref(x, y), f"{x} op {y}: {[hex(v) for v in got]}"
    g = b"".join([(await word(0x84 + i)).to_bytes(4, "little") for i in range(3)])
    assert g == b"xxROMxxxxxxx", f"memset/memcpy {g}"
    got = [await word(0x81 + i) for i in range(3)]
    assert got == [1, m, 0x5A], f"uart results {[hex(v) for v in got]}"
    await dbg.resume()


GL_TESTS = ["test_boot", "test_debug", "test_uart", "test_gram", "test_spi", "test_dma",
            "test_mbist", "test_psm_psram"]


GL_INITREG = os.getenv("GL_INITREG", "random")


def scl_initreg(model, build_dir):
    """A copy of the standard cell models whose flops and latches take an
    initial value from +GL_INITREG=0/1/2 (2: $urandom); without the
    plusarg they start X as before"""
    build_dir.mkdir(parents=True, exist_ok=True)
    out = build_dir / f"{model.stem}_initreg.v"
    text = model.read_text()
    init = ("reg state;\n"
            "initial begin : initreg\n"
            "  integer m;\n"
            "  if ($value$plusargs(\"GL_INITREG=%d\", m)) state = m == 2 ? $urandom : m[0];\n"
            "end\n")
    assert "reg state;" in text
    out.write_text(text.replace("reg state;\n", init))
    return out.resolve()


def chip_top_runner():

    proj_path = Path(__file__).resolve().parent

    sources = []
    defines = {f"SLOT_{slot.upper()}": True}
    includes = [proj_path / "../src/"]

    defines[f"PDK_{pdk.replace('-','_')}"] = True
    defines[f"SCL_{scl}"] = True
    defines[f"PAD_{pad}"] = True
    defines[f"SRAM_{sram}"] = True

    if gl:
        sources.append(scl_initreg(Path(pdk_root) / pdk / "libs.ref" / scl / "verilog" / f"{scl}.v",
                                   Path(os.getenv("SIM_BUILD", "sim_build_gl"))))
        if scl != "gf180mcu_as_sc_mcu7t3v3":
            sources.append(Path(pdk_root) / pdk / "libs.ref" / scl / "verilog" / "primitives.v")
        sources.append(proj_path / f"../final/pnl/{hdl_toplevel}.pnl.v")

        defines.update({"FUNCTIONAL": True, "USE_POWER_PINS": True})
    else:
        defines["NUM_PROC_CORES"] = num_cores
        defines["WDT_PRE_BITS"] = 6
        sources.append(proj_path / "../src/chip_top.sv")
        sources.append(proj_path / "../src/chip_core.sv")
        sources.append(proj_path / "../src/io/io_cell.sv")
        sources.append(Path(pdk_root) / pdk / "libs.ref" / scl / "verilog" / f"{scl}.v")
        sources.append(proj_path / "../src/mbist/mbist_pkg.sv")
        sources.append(proj_path / "../src/mbist/mbist_icg.sv")
        sources.append(proj_path / "../src/mbist/mbist_clkor.sv")
        sources.append(proj_path / "../src/mbist/mbist_sync.sv")
        sources.append(proj_path / "../src/mbist/mbist_rst_sync.sv")
        sources.append(proj_path / "../src/mbist/mbist_req_sync.sv")
        sources.append(proj_path / "../src/mbist/mbist_clkmux.sv")
        sources.append(proj_path / "../src/mbist/mbist_1500.sv")
        sources.append(proj_path / "../src/mbist/mbist_engine.sv")
        sources.append(proj_path / "../src/mbist/mbist_r1w.sv")
        sources.append(proj_path / "../src/mbist/sram_r1w.sv")
        sources.append(proj_path / "../src/mbist/mbist_r1w_wrap.sv")
        sources.append(proj_path / "../src/mbist/mbist_rom_engine.sv")
        sources.append(proj_path / "../src/mbist/mbist_rom.sv")
        sources.append(proj_path / "../src/mbist/rom_block.sv")
        sources.append(proj_path / "../src/mbist/mbist_rom_wrap.sv")
        sources.append(proj_path / "../src/cjtag/cjtag_pkg.sv")
        sources.append(proj_path / "../src/cjtag/cjtag_icg.sv")
        sources.append(proj_path / "../src/cjtag/cjtag_esc.sv")
        sources.append(proj_path / "../src/cjtag/cjtag_bridge.sv")
        sources.append(proj_path / "../src/psm/psm_pkg.sv")
        sources.append(proj_path / "../src/psm/psm_ram.sv")
        sources.append(proj_path / "../src/psm/psm_fifo.sv")
        sources.append(proj_path / "../src/psm/psm_pin_in.sv")
        sources.append(proj_path / "../src/psm/psm_pin_out.sv")
        sources.append(proj_path / "../src/psm/psm_in_line.sv")
        sources.append(proj_path / "../src/psm/psm_fetch.sv")
        sources.append(proj_path / "../src/psm/psm_sel.sv")
        sources.append(proj_path / "../src/psm/psm_core.sv")
        sources.append(proj_path / "../src/psm/psm_regs.sv")
        sources.append(proj_path / "../src/psm/psm.sv")
        sources.append(proj_path / "../src/psm/psm_sbus.sv")
        sources.append(proj_path / "../src/jtag/jtag_tap.sv")
        sources.append(proj_path / "../src/debug/dbg_dtm.sv")
        sources.append(proj_path / "../src/debug/dbg_sba.sv")
        sources.append(proj_path / "../src/debug/dbg_dm.sv")
        sources.append(proj_path / "../src/core/proc_wrapper.sv")
        sources.append(proj_path / "../src/sbus/sbus_master.sv")
        sources.append(proj_path / "../src/sbus/sbus_xbar.sv")
        sources.append(proj_path / "../src/sbus/sbus_port.sv")
        sources.append(proj_path / "../src/psm/psm_mem_bridge.sv")
        sources.append(proj_path / "../src/psm/psm_mem.sv")
        sources.append(proj_path / "../src/gpio/gpio.sv")
        sources.append(proj_path / "../src/gpio/gpio_cell.sv")
        sources.append(proj_path / "../src/servile/servile_core.v")
        sources.append(proj_path / "../src/core/boot_rom.sv")
        sources.append(proj_path / "../src/core/rom_sbus.sv")
        sources.append(proj_path / "../src/servile/servile.v")
        sources.append(proj_path / "../src/servile/servile_dbg.sv")
        sources.append(proj_path / "../src/servile/servile_mux.v")
        sources.append(proj_path / "../src/servile/servile_arbiter.v")
        sources.append(proj_path / "../src/servile/servile_rf_mem_if.v")
        sources.append(proj_path / "../ip/serv/rtl/serv_rf_ram_if.v")
        sources.append(proj_path / "../src/servile/serv_top.v")
        sources.append(proj_path / "../src/servile/serv_state.v")
        sources.append(proj_path / "../ip/serv/rtl/serv_aligner.v")
        sources.append(proj_path / "../ip/serv/rtl/serv_compdec.v")
        sources.append(proj_path / "../src/servile/serv_decode.v")
        sources.append(proj_path / "../ip/serv/rtl/serv_immdec.v")
        sources.append(proj_path / "../ip/serv/rtl/serv_bufreg.v")
        sources.append(proj_path / "../src/servile/serv_bufreg2.v")
        sources.append(proj_path / "../src/servile/serv_ctrl.v")
        sources.append(proj_path / "../ip/serv/rtl/serv_alu.v")
        sources.append(proj_path / "../ip/serv/rtl/serv_rf_if.v")
        sources.append(proj_path / "../ip/serv/rtl/serv_mem_if.v")
        sources.append(proj_path / "../src/servile/serv_csr.v")
        sources.append(proj_path / "../src/timer/timer.sv")
        sources.append(proj_path / "../src/clic/clic.sv")
        sources.append(proj_path / "../src/sysctl/sysctl.sv")
        sources.append(proj_path / "../src/sysctl/coremem.sv")
        sources.append(proj_path / "../src/gram/gram.sv")
        sources.append(proj_path / "../src/mailbox/mailbox.sv")
        sources.append(proj_path / "../src/uart/uart.sv")
        sources.append(proj_path / "../src/spi/spi.sv")
        sources.append(proj_path / "../src/i2c/i2c.sv")
        sources.append(proj_path / "../src/dma/dma.sv")


    sources += [
        Path(pdk_root) / pdk / f"libs.ref/{pad}/verilog/{pad}.v",
        
        
        proj_path / "../ip/gf180mcu_ws_ip__logo/vh/gf180mcu_ws_ip__logo.v",

        proj_path / "../ip/gf180mcu_gsd__logo/vh/gf180mcu_gsd__logo.v",
        proj_path / "../ip/gf180mcu_ws_ip__marker/vh/gf180mcu_ws_ip__marker.v",
        proj_path / "../ip/gf180mcu_ws_ip__qrcode_id/vh/gf180mcu_ws_ip__qrcode_id.v",
        proj_path / "../ip/gf180mcu_ws_ip__shuttle_id/vh/gf180mcu_ws_ip__shuttle_id.v",
        proj_path / "../ip/gf180mcu_ws_ip__project_id/vh/gf180mcu_ws_ip__project_id.v",
    ]

    if sram == "flexmem_r1w":
        sources.append(proj_path / "../ip/R1W8T_Block_512x8/verilog/R1W8T_Block_512x8.v")
    else:
        sources.append(Path(pdk_root) / pdk / f"libs.ref/{sram}/verilog/{sram}__sram512x8m8wm1.v")

    sources.append(proj_path / "../ip/R1W8T_Block_128x32/verilog/R1W8T_Block_128x32.v")
    sources.append(proj_path / "../ip/R1W8T_Block_128x32_m2/verilog/R1W8T_Block_128x32_m2.v")
    sources.append(proj_path / "../ip/R1W8T_Block_128x32_m1/verilog/R1W8T_Block_128x32_m1.v")

    sources.append(proj_path / "../ip/ROM_2048x8/verilog/ROM_2048x8.v")

    build_args = []

    if sim == "icarus":
        build_args = ["-g2012"] if gl else ["-Winfloop", "-Wall", "-g2012"]

    if sim == "verilator":
        build_args = ["--timing", "--trace", "--trace-fst", "--trace-structs"]

    waves = os.getenv("WAVES", "0" if gl else "1") == "1"
    test_filter = None
    if gl and not os.getenv("COCOTB_TEST_FILTER"):
        test_filter = r"\.(" + "|".join(GL_TESTS) + ")$"

    runner = get_runner(sim)
    build_dir = os.getenv("SIM_BUILD", "sim_build_gl" if gl else "sim_build")
    runner.build(
        sources=sources,
        hdl_toplevel=hdl_toplevel,
        defines=defines,
        always=True,
        includes=includes,
        build_args=build_args,
        waves=waves,
        build_dir=build_dir,
    )

    plusargs = [f"+ROM_2048x8_hex={(proj_path / '../src/core/boot_rom.hex').resolve()}"]
    if gl and GL_INITREG != "x":
        plusargs.append(f"+GL_INITREG={ {'0': 0, '1': 1, 'random': 2}[GL_INITREG] }")

    jobs = int(os.getenv("SIM_JOBS") or os.cpu_count() or 1)
    if jobs > 1:
        import parallel
        parallel.run(runner, jobs, __file__, hdl_toplevel, build_dir, plusargs, waves,
                     test_filter or os.getenv("COCOTB_TEST_FILTER"))
        return

    xml = runner.test(
        hdl_toplevel=hdl_toplevel,
        test_module="chip_top_tb,",
        plusargs=plusargs,
        waves=waves,
        build_dir=build_dir,
        test_filter=test_filter,
    )
    from cocotb_tools.runner import get_results
    tests, failed = get_results(xml)
    if failed or not tests:
        sys.exit(1)


if __name__ == "__main__":
    chip_top_runner()
