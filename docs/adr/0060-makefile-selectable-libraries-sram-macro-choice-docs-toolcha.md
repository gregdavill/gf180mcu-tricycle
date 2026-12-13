# 0060. Makefile: selectable libraries, SRAM macro choice, docs toolchain

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

SCL libraries: gf180mcu_as_sc_mcu7t3v3 (default), gf180mcu_fd_sc_mcu7t5v0, gf180mcu_fd_sc_mcu9t5v0, gf180mcu_ocd_sc_rt12t3v3; gf180mcu_osu_sc_gp9t3v3 and gf180mcu_osu_sc_gp12t3v3 are broken. PAD libraries: gf180mcu_fd_io, gf180mcu_ocd_io (default). SRAM: gf180mcu_fd_ip_sram, gf180mcu_ocd_ip_sram, flexmem_r1w (c4m-flexmem 1R1W 3.3 V, ip/R1W8T_Block_512x8; default). The docs are AsciiDoc rendered to PDF with asciidoctor-pdf plus asciidoctor-diagram, node, from PATH or else from nixpkgs.

## Decision

SRAM selection sets MACROS (5v for gf180mcu_fd_ip_sram, 3v3_r1w for flexmem_r1w, else 3v3). Figures (docs/common/figures.adoc): draw.io SVGs in docs/diagrams are included as images; WaveDrom blocks and docs/wave/*.json are rendered by asciidoctor-diagram through docs/tools/wavedrom-cli into docs/build/gen. wavedrom-cli 3.2.0 and its modules are installed locally under docs/.node.

## Consequences

Choosing a broken osu library fails the flow.

## Source

Makefile (SCL, PAD, SRAM, MACROS, DOCS_TOOLS, ASCIIDOCTOR_PDF, docs rules)
