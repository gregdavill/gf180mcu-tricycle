# 0128. SystemVerilog is formatted and style-linted with Verible

Status: Accepted (2026-12-13)

## Context

The RTL and testbenches were written by several people and agents: half the files were indented with two spaces and half with four, alignment of ports and assignments varied, and 32 lines ran past 100 columns. Verilator lint (make lint) checks semantics, not layout or naming.

## Decision

Verible v0.0-4318-g18044dc8 formats and style-lints every SystemVerilog file under src/ and cocotb/, except src/servile (vendored) and the generated src/core/boot_rom.sv. Verible parses without the preprocessor, so a macro may stand only where a whole item, statement or expression can; macros that expand to part of a port list or to an instance without a trailing semicolon are written out instead (`ifdef blocks in port lists, one instance per generate branch).

- Format (.verible-format) follows the lowRISC SystemVerilog style guide: 2-space indentation, 4-space wrap, 100 columns, aligned port, parameter and assignment groups and case items. Declarations in a module body are not column-aligned (flush-left): Verible aligns every declaration from the first to the last non-declaration item as one group, ignoring blank lines and comments, so one wide type padded all the others and multi-name declarations were left out of the alignment. --max_search_states is raised so the long OR-reductions in chip_core and dbg_dm format.
- Lint (.rules.verible_lint): the default rules plus ALL_CAPS parameters, lowercase signal names (VDD, VSS, DVDD, DVSS allowed), required generate labels without a fixed prefix (g_ and gen_ labels appear in macro instance paths), always_comb and always_ff discipline, case defaults, typed parameters, one module per file, and no defparam or line continuations. always_ff blocking assignments are allowed only to variables declared in the block (waive_for_locals). Pad-pin ports of chip_top keep the template's `_PAD` suffix, which the signal rule allows. explicit-begin is on: every if, else, loop, always and initial body is a begin/end block (else if chains excepted), and so is a case item whose body is itself an if, case or loop. Verible reports the while of a do-while as a block without begin, so testbenches use while loops instead.
- There are no waivers: one module per file, typed parameters (INIT_FILE is `logic [8*1024-1:0]`, because Icarus Verilog 13 cannot pass a `string` parameter on to an instance), inline genvars, a default in every case, and seeded testbench randomness without $random (sbus_tb_pkg::xorshift).
- make format rewrites the files and re-pads section banners (ADR 0127) to column 80; make format-check and make lint-style fail on drift; the verible CI job runs both with the same Verible release.

## Consequences

Formatting is token-preserving (checked with verible-verilog-diff when introduced), so it does not change the netlist. A Verible upgrade can change formatter output: bump VERIBLE_TAG in CI together with a make format commit.

## Source

.verible-format, .rules.verible_lint, Makefile (format, format-check, lint-style), .github/workflows/ci.yml (verible)
