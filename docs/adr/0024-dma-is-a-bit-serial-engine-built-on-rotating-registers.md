# 0024. DMA is a bit-serial engine built on rotating registers

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Two channels copy bytes, half-words or words. A serial bus master on the crossbar sits next to the cores and registers sit in a serial bus register window.

## Decision

SRC, DST (32 bits) and COUNT (16 bits) are rotating registers. The address goes onto the bus while the register rotates once (32 clks from frame beat 3; bits 1:0 pass during the select beats, bit 2 is out at beat 5), with a bit-serial adder (decrement for COUNT) in the loop; the increment enters at bit 0, 1 or 2 according to SIZE (inc_k). Bus reads and writes of these registers rotate them once too (ring step for a bus access: addresses 32 bits, COUNT bits 0-15); a bus read of a busy channel's SRC/DST/COUNT waits for the engine between words and holds it until the response ends. The word buffer (32 bits) shifts in the read data and rotates out the write data from tap 0, 8, 16 or 24 (the lane shift). Byte lanes of a frame (sel and lane shift) come from SRC[1:0] and DST[1:0], latched at the grants; the write data puts the source lane (f_sl) onto the destination lane (f_lo), i.e. the word rotated by SRC[1:0] - DST[1:0] bytes, other lanes carry don't-care data. Byte selects: word 0xF, half-word 0x3/0xC, byte 0x1/0x2/0x4/0x8; the read frame takes the whole word. A read frame advances SRC (SINC) as it goes out; the write frame advances DST (DINC) and COUNT. After a bus error the failed address is therefore SRC - SIZE (ERRW 0) or DST - SIZE (ERRW 1) if it increments. Whether the frame is for a memory window is latched at the grant, because the address rotates during the frame. Address range checks (aligned to SIZE, otherwise ERR with ALGN before any bus frame; in 0x4000_0000-0x4000_FFFF or 0x8000_0000-0x8FFF_FFFF; not in the DMA's own window) are done before the frame. An address that increments past the end of its window moves into the next window. Channel arbitration is round robin among enabled channels whose trigger is high, evaluated before each transfer (level triggers; COUNT 0 ends a channel without its trigger and sets DONE and clears EN). SRC, DST and COUNT take writes only while the channel is not busy; word accesses only (a byte write writes nothing outside its byte, the other bits rotate through).

## Consequences

The register rotation timing is tied to the frame beat numbering (beat 3 start, 32 steps). Changing the frame format or beat counts requires changing inc_k and the lane taps. The error-address rule (SRC - SIZE / DST - SIZE) depends on the increment happening as the frame goes out.

## Source

src/dma/dma.sv (dma; channel rings, engine, frame generation)
