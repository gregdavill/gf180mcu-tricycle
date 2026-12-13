# Serial peripheral bus

Replaces the 32-bit Wishbone crossbar between the cores and the peripherals.
Each core and each peripheral connects through a 1-bit lane in each
direction, plus a few control wires. The data is never parallel on the core
side: it is shifted straight out of and into SERV's own data buffer
(`bufreg2`, forked in `src/servile/serv_bufreg2.v`) while the core waits
for the access. On the peripheral side there is no parallel bus either:
each peripheral embeds an `sbus_port` (header register and beat counter)
and takes the data as a stream.

| Module | Where | State |
|---|---|---|
| `sbus_master` | per core, in `proc_wrapper` | FSM, 6-bit beat counter |
| `dma` | one more crossbar master (`src/dma`), after the cores | its own frame sequencer, no `sbus_master` |
| `dbg_sba` | the debug module's system bus access (`src/debug`), after the DMA | its own frame sequencer; frames flagged to targets (`s_dbg`) |
| `sbus_xbar` | once | per window: owner (one-hot), response flag |
| `sbus_port` | inside each peripheral, per window | 15/27-bit header, 6-bit beat counter, no data register |

## Windows

32 windows, numbered `{mem, idx}`:

| Kind | Windows | Addresses | Frame address |
|---|---|---|---|
| register | 0-15 | `0x4000_0000 + idx * 0x1000` (4 KB) | `adr[11:2]`, 10 bits |
| memory | 16-31 | `0x8000_0000 + idx * 0x0100_0000` (16 MB) | `adr[23:2]`, 22 bits |

Memory windows serve the PSM memory bridges (flash through PSM1 at
0x8000_0000, PSRAM through PSM0 at 0x8100_0000); a port's `AW` parameter sets which kind it is.

The core-local region, 0xC000_0000-0xC000_0FFF, is not a crossbar
window: the master flags it (`loc`) and `proc_wrapper` grants it at once
to its own target (each core's interrupt controller, `src/clic/clic.sv`),
so every core sees its own copy at the same address.

## Wires

| Signal | Dir | Width | |
|---|---|---|---|
| `req` | master → xbar | 1 | request pending |
| `idx` | master → xbar | 4 | window in its region: `adr[15:12]` (register) or `adr[27:24]` (memory) |
| `mem` | master → xbar | 1 | memory window (long address frame) |
| `gnt` | xbar → master | 1 | one-cycle pulse: start the frame |
| `err` | xbar → master | 1 | one-cycle pulse: no target in the window |
| `tx_vld`, `tx` | master → xbar → target | 2 | request frame |
| `rx_vld`, `rx` | target → xbar → master | 2 | response |
| `s_dbg` | xbar → target | 1 | the window's owner is a debug master (`DBG` mask): no read side effects |

## Transaction

1. The core's access (`stb`) raises `req` with `idx` and `mem`. An
   address outside both regions is answered by the master with `wb_err`; a window with no target gets `err` from the
   crossbar, also passed on as `wb_err`. The core takes an access-fault
   trap (mcause 5/7, `src/servile/README.md`).
2. The crossbar grants a free window to a master that wants it,
   round-robin per window (the first requester after the window's last
   owner), and connects their lanes until the response ends. A waiting
   master gets the window within N - 1 accesses by the others (N = 5
   in the chip: 3 cores, the DMA, the debug module; `test-sbus` runs 5).
3. The master streams the frame LSB first, one bit a beat, with `tx_vld`
   high:
   - read: `{we, sel[3:0], adr[11:2]}`, 15 beats (memory window:
     `adr[23:2]`, 27 beats), from the core's address and select;
   - write: the same, then `dat[31:0]`, 47 beats (memory: 59). The data
     is shifted out of SERV's `bufreg2` (bit 0 out, shift right).
4. The port shifts the header into a 15/27-bit register. The first DW
   data beats (`wbeat`, bit `d`, bit number `bidx`) go straight to the
   peripheral, which shifts or writes them into its registers as they
   arrive (GPIO its pin count, the UART 16, I2C 16, SPI 8, others
   32); the rest of the frame is ignored.
5. When `tx_vld` falls the port raises `stb` until the peripheral's `ack`.
6. The port answers with `rx_vld` high for 32 beats of read data, LSB
   first: for the first DW beats (`rbeat`, `bidx`) it sends the
   peripheral's `q`, then zeros; or one beat after a write. The master
   shifts read data straight into `bufreg2`; the core's ack then skips its
   parallel load (`i_dbus_ser`). The crossbar frees the window when
   `rx_vld` falls.
7. A target can fail an access (`sbus_port` `err` with its ack): the
   response is then a single beat with the bit set (a write's single beat
   is otherwise 0; a read ends after one beat instead of 32), and the
   master answers the core with `wb_err` (mcause 5/7, or 1 for a fetch).
   The PSM memory bridges use it when disabled or timed out, the PSMs'
   register and memory ports after 4095 clks without an ack (`src/psm`).
   Only those targets can hold off their ack indefinitely, so there is no
   general bus timeout.

Instruction fetches are read frames too: the master collects the
response in a 32-bit register for the core's instruction bus instead of
shifting the data buffer. A fetch from the core-local region is an
error. Measured fetch latency (request to ack, test_fetch): GRAM 57
clks, flash through PSM1 about 110-150 clks; the local SRAM 6 clks.

A core is reset (SYSCTL RUN, hart reset, MBIST) only when its master is
idle: a frame cut off would leave its window owned for good.

A register read takes 15 + 32 beats plus the peripheral, a write 47 + 1;
about one to one and a half SERV instructions. A memory window access
adds 12 beats, small next to the device transaction behind it. Targets work concurrently: a peripheral
that holds off its ack (a PSM memory bridge waiting for its PSM, PSM TXF
full) only blocks cores that want that same peripheral.

## Notes

- Register windows 0-15 in address order: 0 the boot ROM
  (`src/core/rom_sbus.sv`), 1 the global RAM (`src/gram`), 2 COREMEM,
  3/4 GPIO A/B, 5/6 PSM0 and its memory bridge, 7/8 PSM1 and its memory
  bridge, 9 TIMER0, 10 UART, 11 SPI, 12 I2C, 13 DMA, 14 MAILBOX,
  15 SYSCTL (`src/chip_core.sv`, `*_IDX`).
- The shared/broadcast read (`adr[31]`) of the old crossbar is gone.
- How peripherals take the stream:
  - GPIO: the frame shifts the pins' scan chain directly; one update or
    capture strobe at `stb`.
  - SYSCTL registers: write bits land in their register bit (`bidx`) as
    they arrive; reads select the register bit per beat.
  - Timer, interrupt controller: their registers rotate with their own
    timing, so they keep a small buffer (16 / 32 bits) that fills from
    the frame, swaps with a ring in one rotation and empties into the
    response.
  - COREMEM, GRAM, the PSMs and their memory bridges buffer the word (32-bit
    buffer per window): write data fills it from the frame, read data
    loads it at the ack and empties into the response.
