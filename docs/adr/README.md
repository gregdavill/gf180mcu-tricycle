# Architecture decision records

Decisions and constraints that used to live in code comments (removed on
2026-12-13, see `.claude/skills/delete-comment/SKILL.md`). Each record names
its source by file and module, function or signal. The chip specification and
TRM (`docs/spec`, `docs/trm`) remain the reference for behaviour and registers;
these records hold the reasons and the constraints behind the implementation.


## Chip top level, bus, core, I/O, debug transport

- [0001](0001-two-reset-domains-rst-n-por-for-the-debug-module-and-watchdo.md) Two reset domains: rst_n_por for the debug module and watchdog cause, rst_n_sync for everything else
- [0002](0002-mbist-chain-order-and-instance-ids-follow-a-fixed-order-the.md) MBIST chain order and instance IDs follow a fixed order; the boot ROM under MBIST holds every core
- [0003](0003-trst-n-is-tied-to-the-chip-reset-and-to-the-cjtag-bridge-onl.md) trst_n is tied to the chip reset and to the cJTAG bridge online state
- [0004](0004-the-debug-module-wins-the-shared-sram-byte-port-over-coremem.md) The debug module wins the shared SRAM byte port over COREMEM
- [0005](0005-boot-flash-and-psram-chip-select-pins-have-pull-ups-from-res.md) Boot flash and PSRAM chip-select pins have pull-ups from reset
- [0006](0006-interrupts-reach-each-core-as-a-32-clock-serial-snapshot.md) Interrupts reach each core as a 32-clock serial snapshot
- [0007](0007-i-o-cells-registered-pad-signals-ddr-only-for-psm-pins-stati.md) I/O cells: registered pad signals, DDR only for PSM pins, static pad controls
- [0008](0008-cjtag-pads-schmitt-inputs-tmsc-input-off-while-driven-tmsc-c.md) cJTAG pads: Schmitt inputs, TMSC input off while driven, TMSC changes at TCKC falling edges
- [0009](0009-alternate-function-inputs-read-idle-high-when-the-pin-is-not.md) Alternate-function inputs read idle-high when the pin is not in ALT mode
- [0010](0010-pad-ring-foundry-i-o-and-core-voltage-domains-are-shorted-id.md) Pad ring: foundry I/O and core voltage domains are shorted; ID cells are mandatory
- [0011](0011-boot-rom-is-a-generated-file-with-a-fixed-byte-budget-and-se.md) Boot ROM is a generated file with a fixed byte budget and self-timed read
- [0012](0012-core-reset-and-hold-policy-in-proc-wrapper.md) Core reset and hold policy in proc_wrapper
- [0013](0013-crossbar-arbitration-keeps-the-last-owner-per-window.md) Crossbar arbitration keeps the last owner per window
- [0014](0014-clic-is-bit-serial-with-rotation-based-pending-enable-logic.md) CLIC is bit-serial with rotation-based pending/enable logic
- [0015](0015-gram-access-timing-and-mbist-mode-behaviour.md) GRAM access timing and MBIST-mode behaviour
- [0016](0016-i-o-cell-structure-placed-at-the-pad-glitch-free-ddr-via-xor.md) I/O cell structure: placed at the pad, glitch-free DDR via XOR of two edge flops
- [0017](0017-jtag-tap-state-encoding-as-constants.md) JTAG TAP: state encoding as constants
- [0018](0018-mailbox-semaphores-are-test-and-set-at-the-read-ack-and-bit.md) Mailbox semaphores are test-and-set at the read ack and bit-serial

## Debug module, DMA, SYSCTL

- [0019](0019-debug-module-moves-registers-bit-serially-through-the-hart-s.md) Debug module moves registers bit-serially through the hart SRAM byte port
- [0020](0020-debug-module-sets-the-pc-through-x0-s-register-file-slot.md) Debug module sets the pc through x0's register file slot
- [0021](0021-debug-module-dmi-timing-two-stage-request-one-hot-flags-regi.md) Debug module DMI timing: two-stage request, one-hot flags, registered hart select
- [0022](0022-system-bus-access-is-a-serial-bus-master-with-a-rotating-dat.md) System bus access is a serial bus master with a rotating data register
- [0023](0023-debug-transport-hands-dmi-to-the-core-clock-with-a-toggle-ha.md) Debug transport hands DMI to the core clock with a toggle handshake
- [0024](0024-dma-is-a-bit-serial-engine-built-on-rotating-registers.md) DMA is a bit-serial engine built on rotating registers
- [0025](0025-coremem-steps-through-sram-bytes-and-replays-when-the-debug.md) COREMEM steps through SRAM bytes and replays when the debug module takes the port
- [0026](0026-sysctl-applies-core-run-changes-atomically-and-checks-watchd.md) SYSCTL applies core run changes atomically and checks watchdog writes bit by bit

## Peripherals and PSM memory bridge

- [0027](0027-psm-sram-macro-is-chosen-per-colmux-parameter-with-fixed-mac.md) PSM SRAM macro is chosen per COLMUX parameter, with fixed macro dimensions
- [0028](0028-the-memory-bridge-drains-the-psm-rx-stream-while-disabled.md) The memory bridge drains the PSM RX stream while disabled
- [0029](0029-the-memory-bridge-assumes-serv-byte-selects-are-contiguous.md) The memory bridge assumes SERV byte selects are contiguous
- [0030](0030-gpio-pad-configuration-is-write-only-and-has-no-set-clr-tog.md) GPIO pad configuration is write-only and has no SET/CLR/TOG aliases
- [0031](0031-spi-transmit-shift-register-has-a-reset.md) SPI transmit shift register has a reset
- [0032](0032-uart-bit-timing-uses-down-counters-compared-by-equality.md) UART bit timing uses down counters compared by equality
- [0033](0033-i2c-bus-busy-flag-is-updated-with-if-statements-not-a-condit.md) I2C bus-busy flag is updated with if statements, not a conditional expression

## Boot ROM and firmware

- [0034](0034-core-0-traps-go-to-blank-during-the-boot-to-trap-only-after.md) Core 0 traps go to `blank` during the boot, to `trap` only after it
- [0035](0035-boot-rom-loops-and-the-mtvec-target-are-word-aligned.md) Boot ROM loops and the mtvec target are word aligned
- [0036](0036-rom-flash-init-sets-psm1-stream-to-3-so-a-reload-works-after.md) rom_flash_init sets PSM1 STREAM to 3 so a reload works after firmware used the FIFOs directly
- [0037](0037-m-extension-emulation-frame-and-the-t0-hand-over.md) M-extension emulation frame and the t0 hand-over
- [0038](0038-rom-flash-cmd-packs-the-transaction-into-32-bit-bridge-comma.md) rom_flash_cmd packs the transaction into 32-bit bridge commands and keeps CS low across them
- [0039](0039-boot-rom-layout-origin-length-and-the-jump-table-offset.md) Boot ROM layout: origin, length and the jump table offset
- [0040](0040-soc-map-h-is-read-by-c-assembler-and-python.md) soc_map.h is read by C, assembler and Python
- [0041](0041-muldiv-s-supplies-the-libgcc-multiply-and-divide-routines-gc.md) muldiv.S supplies the libgcc multiply and divide routines GCC calls for rv32ic
- [0042](0042-psm-memory-programs-cs-and-y-state-and-the-seq-entry.md) PSM memory programs: CS and Y state, and the SEQ entry
- [0043](0043-psm-programs-send-their-opcode-bit-reversed-through-x.md) PSM programs send their opcode bit-reversed through X
- [0044](0044-psm-bridge-request-type-6-and-the-reserved-type-values-raise.md) PSM bridge request type 6 and the reserved TYPE values raise IRQ flag 7

## Physical design flow, constraints, build

- [0127](0127-long-rtl-files-are-split-by-section-banners.md) Long RTL files are split by section banners
- [0128](0128-systemverilog-is-formatted-and-style-linted-with-verible.md) SystemVerilog is formatted and style-linted with Verible
- [0130](0130-register-maps-are-described-in-systemrdl-one-file-per-block.md) Register maps are described in SystemRDL, one file per block
- [0131](0131-block-level-tests-use-cocotb-with-an-rdl-register-model-and-coverage.md) Block-level tests use cocotb with an RDL register model and functional coverage
- [0132](0132-releases-are-versioned-by-silicon-revision-with-semver-for-docs-and-firmware.md) Releases are versioned by silicon revision, with semver for docs and firmware
- [0045](0045-the-chip-sdc-constrains-the-design-wide-limits-and-pads-in-a.md) The chip SDC constrains the design-wide limits and pads in a fixed scheme (no global max capacitance)
- [0046](0046-qspi-pads-are-constrained-as-a-forwarded-inverted-clock-with.md) QSPI pads are constrained as a forwarded inverted clock with a per-PSM generated clock
- [0047](0047-the-sck-pads-own-delay-is-fixed-at-6-4-ns-when-clocks-are-id.md) The SCK pads' own delay is fixed at 6.4 ns when clocks are ideal
- [0048](0048-rst-n-pad-is-constrained-as-an-asynchronous-input-with-a-bou.md) rst_n_PAD is constrained as an asynchronous input with a bounded input delay
- [0049](0049-cjtag-tckc-and-tmsc-are-separate-asynchronous-clocks-tmsc-de.md) cJTAG TCKC and TMSC are separate asynchronous clocks, TMSC defined on the escape counters
- [0050](0050-pad-i-o-cells-are-placed-from-iob-placement-yaml-which-is-ge.md) Pad I/O cells are placed from iob_placement.yaml, which is generated and valid for slot 1x0p5 only
- [0051](0051-one-shared-tie-cell-per-bin-replaces-the-per-pin-tie-cells.md) One shared tie cell per bin replaces the per-pin tie cells
- [0052](0052-flow-config-choices-for-synthesis-lint-and-streamout.md) Flow config choices for synthesis, lint and streamout
- [0053](0053-placement-and-repair-margins-were-tuned-against-measured-vio.md) Placement and repair margins were tuned against measured violations
- [0054](0054-pdn-sparse-metal4-straps-core-ring-limited-to-25-um.md) PDN: sparse Metal4 straps, core ring limited to 25 um
- [0055](0055-macro-halos-work-around-an-openroad-row-cutting-issue.md) Macro halos work around an OpenROAD row-cutting issue
- [0056](0056-magic-drc-is-not-fatal-flattened-cell-patterns-avoid-false-d.md) Magic DRC is not fatal; flattened-cell patterns avoid false DRC errors
- [0057](0057-boot-rom-and-1r1w-sram-macros-provenance-placement-and-pdn-g.md) Boot ROM and 1R1W SRAM macros: provenance, placement and PDN grids
- [0058](0058-pad-cfg-tcl-replaces-place-io-fill-because-openroad-s-versio.md) pad_cfg.tcl replaces place_io_fill because OpenROAD's version miscomputes the gaps
- [0059](0059-slot-1x1-die-size-and-psm-jtag-pads-for-the-slots.md) Slot 1x1 die size, and PSM/jtag pads for the slots
- [0060](0060-makefile-selectable-libraries-sram-macro-choice-docs-toolcha.md) Makefile: selectable libraries, SRAM macro choice, docs toolchain
- [0061](0061-cocotb-and-pytest-are-only-offered-in-the-nix-shell-where-gh.md) cocotb and pytest are only offered in the nix shell where ghdl-bin supports the platform

## System tests and scripts

- [0062](0062-the-cocotb-mbist-driver-comes-from-gf180-sram-mbist-and-is-m.md) The cocotb MBIST driver comes from gf180-sram-mbist and is maintained here with the harness
- [0063](0063-psm0-test-program-listing.md) PSM0 test program listing
- [0064](0064-debug-module-test-details-that-depend-on-the-core-and-the-fi.md) Debug-module test details that depend on the core and the firmware
- [0065](0065-gate-level-and-x-handling-in-the-testbench.md) Gate-level and X handling in the testbench
- [0066](0066-timing-and-sizing-choices-in-the-system-tests.md) Timing and sizing choices in the system tests
- [0067](0067-helper-scripts-sweep-placement-and-analysis.md) Helper scripts: sweep, placement and analysis
- [0129](0129-chip-level-tests-run-in-parallel-and-read-results-by-backdoor.md) Chip-level tests run in parallel and read results by backdoor

## Unit testbenches and document tools

- [0068](0068-pdf-theme-and-diagrams-share-one-scale-headings-keep-room-fo.md) PDF theme and diagrams share one scale; headings keep room for a register block
- [0069](0069-wavedrom-diagrams-are-rendered-by-a-local-wavedrom-cli-repla.md) WaveDrom diagrams are rendered by a local wavedrom-cli replacement with a fixed geometry
- [0070](0070-draw-io-helper-module-logic-symbol-api-and-pin-naming.md) draw.io helper module: logic symbol API and pin naming
- [0071](0071-figure-checker-reads-the-whole-svg-file.md) Figure checker reads the whole SVG file
- [0072](0072-i-o-cell-figure-the-input-enable-inverter-is-in-chip-core.md) I/O cell figure: the input-enable inverter is in chip_core
- [0073](0073-rouge-lexer-rule-order-for-psm-assembly.md) Rouge lexer rule order for PSM assembly
- [0074](0074-coremem-testbench-sram-read-data-timing.md) Coremem testbench: SRAM read data timing
- [0075](0075-debug-module-system-bus-access-testbench-setup.md) Debug module system bus access testbench setup
- [0076](0076-dma-testbench-targets-and-trigger-model.md) DMA testbench targets and trigger model
- [0077](0077-gpio-testbench-input-timing.md) GPIO testbench input timing
- [0078](0078-i2c-testbench-bus-and-slave-models.md) I2C testbench bus and slave models
- [0079](0079-i-o-cell-testbench-checks.md) I/O cell testbench checks
- [0080](0080-serial-bus-randomised-testbench-fairness-bound-and-master-mo.md) Serial bus randomised testbench: fairness bound and master model
- [0081](0081-spi-testbench-slave-model.md) SPI testbench slave model
- [0082](0082-timer-testbench-expected-values.md) Timer testbench expected values
- [0083](0083-uart-testbench-fractional-divider-and-baud-error.md) UART testbench fractional divider and baud error
- [0084](0084-psm-psram-test-limits.md) PSM PSRAM test limits

## Waveform figure testbenches

- [0085](0085-wave-fragments-are-included-before-the-makefile-s-all-and-th.md) Wave fragments are included before the Makefile's `all` and the JSON outputs are committed
- [0086](0086-vcd-sampling-scripts-must-extend-short-vectors-and-treat-x-z.md) VCD sampling scripts must extend short vectors and treat x/z per bit
- [0087](0087-the-processor-clic-testbench-copies-chip-core-s-interrupt-se.md) The processor/CLIC testbench copies chip_core's interrupt serialiser and reset-time logic
- [0088](0088-the-cjtag-and-jtag-testbenches-follow-the-bridge-s-edge-timi.md) The cJTAG and JTAG testbenches follow the bridge's edge timing and a 10 ns grid
- [0089](0089-peripheral-testbenches-model-the-io-cell-flops-and-the-exter.md) Peripheral testbenches model the io_cell flops and the external devices at fixed timings
- [0090](0090-i2c-testbench-uses-div-1-because-div-0-samples-too-early.md) I2C testbench uses DIV = 1 because DIV = 0 samples too early
- [0091](0091-uart-and-spi-testbench-stimulus-choices-avoid-uninitialised.md) UART and SPI testbench stimulus choices avoid uninitialised receive state
- [0092](0092-sysctl-testbench-copies-chip-reset-logic-and-shortens-the-wa.md) SYSCTL testbench copies chip reset logic and shortens the watchdog tick
- [0093](0093-sbus-testbench-stands-in-for-serv-s-data-buffer.md) SBUS testbench stands in for SERV's data buffer
- [0094](0094-mbist-testbench-uses-a-60-ns-tck-and-a-chain-of-14-wrappers.md) MBIST testbench uses a 60 ns TCK and a chain of 14 wrappers
- [0095](0095-timer-figure-slots-are-8-clocks.md) Timer figure slots are 8 clocks

## PSM core

- [0096](0096-the-psm-core-decides-once-per-cycle-in-a-fixed-order-and-the.md) The PSM core decides once per cycle in a fixed order, and the resolve and the instruction execution are computed every cycle
- [0097](0097-psm-sel-makes-the-final-selects-for-the-fetch-address-and-th.md) psm_sel makes the final selects for the fetch address and the pin drive from its own flops
- [0098](0098-the-osr-and-isr-are-held-bit-reversed-when-the-shift-directi.md) The OSR and ISR are held bit-reversed when the shift direction is right
- [0099](0099-rx-writes-are-registered-and-rx-room-checks-use-flags-regist.md) RX writes are registered, and RX room checks use flags registered one cycle ahead
- [0100](0100-the-step-timing-is-counted-in-ticks-of-div-cycles-with-thres.md) The step timing is counted in ticks of DIV cycles, with thresholds registered
- [0101](0101-the-core-state-registers-fresh-q-forced-q-and-ppx-q-define-w.md) The core state registers fresh_q, forced_q and ppx_q define when an instruction begins
- [0102](0102-in-flight-in-samples-are-queued-in-a-4-stage-delay-line-and.md) In-flight IN samples are queued in a 4-stage delay line, and stage 0's control is prepared a cycle ahead
- [0103](0103-input-sampling-points-rstream-is-the-last-rising-edge-frot-t.md) Input sampling points: rstream is the last rising edge, frot the falling edge before it
- [0104](0104-instruction-fetch-resolves-jmp-at-fetch-so-a-taken-jmp-has-n.md) Instruction fetch resolves JMP at fetch, so a taken JMP has no penalty
- [0105](0105-psm-ram-macro-read-timing-and-same-edge-access.md) psm_ram: macro read timing and same-edge access
- [0106](0106-psm-fifo-reads-ahead-and-shows-the-write-pointer-to-the-read.md) psm_fifo reads ahead and shows the write pointer to the reader one cycle late
- [0107](0107-pin-write-folds-to-num-pins-and-the-drive-picks-halves-by-st.md) Pin write folds to NUM_PINS and the drive picks halves by step phase
- [0108](0108-the-psm-register-window-acks-combinationally-and-its-memory.md) The PSM register window acks combinationally and its memory window has a header mode
- [0109](0109-the-psm-bus-side-shares-one-timeout-counter-and-the-bus-port.md) The PSM bus side shares one timeout counter and the bus ports ignore the MBIST reset hold
- [0110](0110-the-psm-configuration-is-quasi-static.md) The PSM configuration is quasi-static
- [0111](0111-the-psm-pin-port-and-unused-ports-of-the-generic-psm.md) The PSM pin port and unused ports of the generic PSM

## MBIST harness

- [0112](0112-the-mbist-engines-run-on-the-memory-s-own-clock-tck-reaches.md) The MBIST engines run on the memory's own clock; TCK reaches them only through synchronisers and a clock mux at the clock root
- [0113](0113-the-march-engine-is-not-pipelined-and-q2-is-registered-once.md) The march engine is not pipelined, and q2 is registered once before the compare
- [0114](0114-q2-r-is-loaded-with-an-enable-bist2-not-through-a-clock-gate.md) q2_r is loaded with an enable (bist2), not through a clock gate
- [0115](0115-the-algorithms-are-a-small-rom-each-element-is-a-16-bit-word.md) The algorithms are a small ROM; each element is a 16-bit word
- [0116](0116-clock-gating-is-a-latch-plus-and-the-clock-switch-is-one-gat.md) Clock gating is a latch plus AND; the clock switch is one gate per branch plus an OR
- [0117](0117-rom-signature-misr-with-an-optional-second-down-pass-sampled.md) ROM signature: MISR with an optional second (down) pass, sampled half a cycle after the ROM's falling edge
- [0118](0118-memory-blocks-macro-cycle-behaviour-is-the-contract-the-fpga.md) Memory blocks: macro cycle behaviour is the contract, the FPGA model keeps the same cycles, unsupported sizes fail at elaboration

## cJTAG bridge and PSM tools

- [0119](0119-cjtag-bridge-scope-is-oscan1-only-on-tckc-alone-with-no-tap.md) cJTAG bridge scope is OScan1 only, on TCKC alone, with no TAP.7 controller
- [0120](0120-an-escape-acts-at-the-next-tckc-rising-edge-which-is-also-th.md) An escape acts at the next TCKC rising edge, which is also the first edge of the new state
- [0121](0121-escape-edges-are-counted-with-two-free-running-gray-counters.md) Escape edges are counted with two free-running Gray counters clocked by TMSC
- [0122](0122-escape-classes-4-5-deselect-6-7-select-8-or-more-reset.md) Escape classes: 4-5 deselect, 6-7 select, 8 or more reset
- [0123](0123-the-tck-gate-is-a-latch-plus-and-built-from-library-cells-th.md) The TCK gate is a latch plus AND built from library cells that must not be restructured
- [0124](0124-the-psm-reference-model-mirrors-rtl-fetch-and-rx-write-behav.md) The PSM reference model mirrors RTL fetch and RX write behaviour

## Physical design

- [0125](0125-tap-cells-one-site-off-a-tap-in-the-next-row-are-padded.md) Tap cells one site off a tap in the next row are padded so no logic cell abuts them
- [0126](0126-max-slew-and-cap-are-repaired-after-detailed-routing-with-extracted-parasitics.md) Max slew and max capacitance are repaired after detailed routing, with extracted parasitics
