# 0015. GRAM access timing and MBIST-mode behaviour

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

2 KB RAM from four R1W8T_Block_512x8 macros, macro b holds byte b of each of 512 words; port 1 serves both directions; port 2 unused. A 4 KB window with the RAM aliased twice. MBIST instance IDs INST_ID to INST_ID + 3.

## Decision

After the frame a write takes one cycle (only the selected bytes' macros are enabled), a read two (address, then q1). A word buffer receives write data from the frame and captures read data for the response.

## Consequences

While a macro is in MBIST mode accesses still complete, but writes are lost and reads return what the harness left on q1.

## Source

src/gram/gram.sv
