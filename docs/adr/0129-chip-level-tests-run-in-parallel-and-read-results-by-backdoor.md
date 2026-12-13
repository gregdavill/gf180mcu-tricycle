# 0129. Chip-level tests run in parallel and read results by backdoor

Status: Accepted (2026-12-13)

## Context

make sim ran the 39 chip-level cocotb tests one after another in a single Icarus process: 2 h 14 min on the M5 (15 cores), with test_openocd skipped for want of OpenOCD. Three tests took 76 % of it: test_rom_m_emul (45 min), test_rom_services (17 min) and test_c_runtime (13 min). Their time went to the testbench, not the logic under test: they polled for completion by halting a core over JTAG every 20 000 to 50 000 clocks and read every result word through a debug-module program buffer (about seven DMI transactions a word), and they repeated M-instruction cases across all three cores, including the slow XIP core. Each emulated M instruction costs about 50 000 clocks.

## Decision

- cocotb/parallel.py runs each test in its own simulator process from the one build, SIM_JOBS at a time (default: one a CPU; SIM_JOBS=1 is the old serial run), longest first by the times of the previous run (sim_build/test_times.json). Each test has its own directory under sim_build/tests with sim.log, results.xml and, with WAVES=1, its own waveform file.
- JTAG and the debug module are proven by the tests about them (test_debug, test_debug_blank, test_sba, test_cjtag, test_cjtag_debug, test_trigger_native, test_openocd with OpenOCD and GDB) and by the gate-level run. The ROM tests wait for and read their results in GRAM through gram_wait and gram_peek, which read the GRAM macros' arrays directly (RTL simulation only); test_rom_services still reads the ROM header over JTAG.
- test_rom_m_emul checks every M instruction on four operand pairs (a plain case, signed overflow, signed division by zero, large mixed-sign operands) split between the two SRAM cores; the XIP core runs the register cases (rd = x0, rs1 = rs2 = rd, registers in and out of the trap frame) and the timing. test_c_runtime and test_rom_services run two operand pairs through the C runtime.
- flake.nix provides OpenOCD and riscv64-none-elf-gdb, so test_openocd runs.

## Consequences

make sim takes about as long as its slowest test plus the build (14.6 minutes on 15 workers, against 2 h 14 min serially). A test's own log is sim_build/tests/<name>/sim.log; the console shows one line a test. gram_peek depends on the GRAM hierarchy (u_gram.g_mem[b].u_mem.u_mem.g_mem.u_mem.mem) and must change with it.

## Source

cocotb/parallel.py, cocotb/chip_top_tb.py (chip_top_runner, gram_peek, gram_wait, test_rom_m_emul, test_rom_services, test_c_runtime), Makefile (sim, sim-gl), flake.nix
