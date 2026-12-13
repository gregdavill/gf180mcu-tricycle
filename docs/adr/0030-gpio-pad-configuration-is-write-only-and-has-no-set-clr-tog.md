# 0030. GPIO pad configuration is write-only and has no SET/CLR/TOG aliases

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Each pin has a capture mux that loads its scan flop on a read, and an operation mux (write, set, clear, toggle) on the update path. Both are replicated for every pin of a 32-pin port, so each added input costs area in every pin.

## Decision

PU, PD, SLEW and SCHMIT are write-only (read 0). This keeps the per-pin capture mux to OUT, DIR, IN, ALT and IRQ_PEND (IRQ_CFG is write-only for the same reason). The pad configuration also has no SET/CLR aliases: it is written by one owner (for example at boot), so atomic bit changes between cores are not needed, and aliases would add an operation mux per bit in every pin. OUT, DIR and ALT do have aliases (OUT/DIR: write, set, clear, toggle; ALT: write, set, clear) because several cores share them. Other offsets read 0 and ignore writes. GPIO_NUM is at most 32 because the port's data path is the 32-bit bus word (one chain position per bit).

## Consequences

Software that needs a read-back of the pad configuration must keep a shadow copy. Making a pad register readable or giving it aliases adds mux inputs to every pin cell (about 860 um2 per pin today, spec GPIO area figure).

## Source

src/gpio/gpio_cell.sv (capture mux and update logic), src/gpio/gpio.sv (module parameter GPIO_NUM)
