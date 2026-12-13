# 0128. SystemVerilog is formatted and style-linted with Verible

Status: Accepted (2026-12-13)

## Context

The RTL and testbenches were written by several people and agents: half the files were indented with two spaces and half with four, alignment of ports and assignments varied, and 32 lines ran past 100 columns. Verilator lint (make lint) checks semantics, not layout or naming.

## Decision

Verible v0.0-4318-g18044dc8 formats and style-lints every SystemVerilog file under src/ and tb/, except src/servile (vendored), the generated src/core/boot_rom.sv, and src/io/io_cell.sv and src/psm/psm_ram.sv, which Verible cannot parse.

- Format (.verible-format) follows the lowRISC SystemVerilog style guide: 2-space indentation, 4-space wrap, 100 columns, aligned port, parameter, net and assignment groups, case items aligned. --max_search_states is raised so the long OR-reductions in chip_core and dbg_dm format.
- Lint (.rules.verible_lint): the default rules plus ALL_CAPS parameters, lowercase signal names (VDD, VSS, DVDD, DVSS allowed), required generate labels without a fixed prefix (g_ and gen_ labels appear in macro instance paths), always_comb and always_ff discipline, case defaults, typed parameters, one module per file, and no defparam or line continuations. explicit-begin is off: single-statement if bodies without begin/end are the house style.
- Findings in code written before the rules are waived per file and rule in .verible-waivers and listed in TODO.md; new files get no waivers.
- make format rewrites the files and re-pads section banners (ADR 0127) to column 80; make format-check and make lint-style fail on drift; the verible CI job runs both with the same Verible release.

## Consequences

Formatting is token-preserving (checked with verible-verilog-diff when introduced), so it does not change the netlist. A Verible upgrade can change formatter output: bump VERIBLE_TAG in CI together with a make format commit.

## Source

.verible-format, .rules.verible_lint, .verible-waivers, Makefile (format, format-check, lint-style), .github/workflows/ci.yml (verible)
