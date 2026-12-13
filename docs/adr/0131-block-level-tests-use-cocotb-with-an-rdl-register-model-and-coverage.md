# 0131. Block-level tests use cocotb with an RDL register model and functional coverage

Status: Accepted (2026-12-14)

## Context

The blocks had SystemVerilog unit testbenches in tb/ (one sbus_drv task, hand-coded register addresses and bit positions, PASS/FAIL by grep) and the chip-level cocotb tests. Neither reported what they covered, the register knowledge in each testbench was a private copy of the docs, and a new block meant a new testbench style. The register maps now exist as SystemRDL (ADR 0130).

## Decision

- Every block has a cocotb test in cocotb/blocks/<block>/: th_<block>.sv, a thin harness that flattens the ports (SBUS lanes named from the master's side: sbus_tx_*/sbus_rx_*), adds memory models and ties off the rest; cfg.py with the sources, parameters and variants (GPIO A/B, PSM0/1); test_<block>.py.
- Existing tools before our own code: cocotb-bus (driver and monitor base classes), peakrdl-python (the register model, async, generated from rdl/ at build time), cocotb-coverage (coverpoints, crosses, YAML export and merge), cocotbext-uart/spi/i2c (bus partners). flake.nix packages the ones nixpkgs lacks from their PyPI wheels.
- cocotb/lib holds the shared parts: sbus.py (SbusDriver, SbusMonitor, SbusTarget), ral.py (generation, the peakrdl-python model on the bus, and keyword-field helpers set/modify/expect/wait_for, with modify never re-writing W1C/W1S/W1T or write-only fields), ral_tests.py (reset values and bit bash, generated from the RDL properties, so the RTL is checked against the RDL), cov.py (register-field and bus coverage built from the RDL and the monitor), env.py (clock, reset, the block_test decorator that exports coverage).
- Block-specific coverage is plain cocotb-coverage under <block>.func; register coverage under <block>.regs and bus coverage under <block>.bus are automatic. cocotb/blocks/run.py builds every harness, runs each test in its own simulator process in parallel, merges the per-test databases and prints coverage per block and group with the unhit bins (make test-blocks, make coverage; cocotb/blocks/build/coverage.txt).
- Tests check behaviour against the TRM and the RTL, not only register access. Each block's tests were checked by planting bugs in a copy of its RTL and confirming a test fails.

## Consequences

A register change in the RTL fails check_reset or bit_bash until rdl/ follows it. Coverage holes are listed by name after every run; a hole is either a missing test or a bin that cannot be reached, and the report does not distinguish the two. The tests replace the tb/*.sv unit testbenches, which were removed (ADRs 0074-0083 are superseded). Icarus runs the block harnesses in about a second each, so make test-blocks is short enough to run before every commit.

## Source

cocotb/lib/*.py, cocotb/blocks/run.py, cocotb/blocks/*/, Makefile (test-blocks, coverage), flake.nix
