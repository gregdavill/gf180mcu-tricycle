# 0016. I/O cell structure: placed at the pad, glitch-free DDR via XOR of two edge flops

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Clock-to-pad and pad-to-flop paths must not depend on where the logic driving the cell lands. The cell is placed next to its pad (librelane/iob_placement.yaml).

## Decision

Output: o_rise drives the pad for the high phase of clk after the rising edge that samples it, o_fall for the low phase that follows. With DDR_OUT the two phases are combined by an XOR of a rising and a falling edge flop, so only one XOR input changes at each edge: no glitches and no clock used as data. pad_a = q_rise ^ q_fall; rising edge: q_rise <= o_rise ^ q_fall, so pad_a = o_rise; falling edge: q_fall <= fall_r ^ q_rise, so pad_a = o_fall. q_fall has no reset; it settles to 0 at the first falling edge in reset (q_rise and fall_r are reset). The D-input XORs are instantiated library cells so they are placed with the flops. Input: i_rise is the pad sampled at the rising edge; with DDR_IN, i_fall is the pad sampled at the falling edge before it (retimed to the rising edge), so {i_fall, i_rise} is in time order. One flop only: users of asynchronous inputs must synchronise them. Everything is a library cell so names are stable for placement. The output enable resets to input.

## Consequences

Renaming instances breaks iob_placement.yaml. Asynchronous pad inputs need a synchroniser downstream.

## Source

src/io/io_cell.sv (u_oe, g_oddr, input flops)
