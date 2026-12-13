# 0127. Long RTL files are split by section banners

Status: Accepted (2026-12-13)

## Context

The comment purge (ADR index, scripts/lint_comments.py) removed every free-form comment from the RTL. Files such as chip_core.sv (868 lines), psm_core.sv and dbg_dm.sv became one unbroken run of declarations, instances and processes, which is hard to navigate when reading or reviewing.

## Decision

A whole-line banner of the form

    // -- Register decoding --------------------------------------------------

marks the start of each part of a long RTL file: the indentation of the code below, `// -- `, a capitalised name without `-`, and dashes to column 80 (at least four). The ratchet does not count a comment that matches this form and is alone on its line; a banner after code, or any other comment text, still counts. Files of roughly 100 lines or more carry banners (chip_top, chip_core, the peripherals, PSM, debug, bus and MBIST blocks); shorter files and the vendored src/servile do not.

## Consequences

Banners name parts and carry no explanation; reasons still go to an ADR and known debt to TODO.md. The /delete-comment skill leaves banners in place.

## Source

scripts/lint_comments.py (SECTION); src/chip_top.sv, src/chip_core.sv and the other sectioned RTL
