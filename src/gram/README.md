# Global RAM

`gram.sv`: 2 KB of RAM shared by all cores, on serial bus register window
1 (0x4000_1000; the 4 KB window holds the RAM twice). Word,
half-word and byte accesses; a core sees it like any other bus target
(`src/sbus`), so an access costs a bus frame, about one to one and a half
SERV instructions.

Four `R1W8T_Block_512x8` macros (`ip/R1W8T_Block_512x8`) side by side
make a 32-bit wide memory of 512 words: macro `g_mem[b]` holds byte b of
each word. Port 1 does the reads and writes, port 2 is unused. After the
frame a write takes one cycle (only the selected bytes' macros are
enabled), a read two. A core's load or store takes 55 clks (test_gram).

The four macros are in MBIST harnesses at the end of the IEEE 1500 chain,
after PSM1's RX FIFO (instance IDs cores + 7 to + 10). While one is in
MBIST mode accesses still complete, but writes are lost and reads return
whatever the harness left on the macro's output.
