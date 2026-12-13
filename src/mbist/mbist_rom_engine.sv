// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module mbist_rom_engine #(
  parameter  int unsigned             DEPTH    = 16,
  parameter  int unsigned             WIDTH    = 8,
  parameter  int unsigned             SIG_W    = 32,
  parameter  logic        [SIG_W-1:0] SIG_POLY = 32'h04C1_1DB7,
  parameter  logic        [SIG_W-1:0] SIG_SEED = '1,
  localparam int unsigned             AW       = $clog2(DEPTH)
) (
  input logic clk,
  input logic rst_n,

  input logic          en,
  input logic          start,
  input logic          ud,
  input logic [AW-1:0] lo,
  input logic [AW-1:0] hi,

  output logic             busy,
  output logic             done,
  output logic [SIG_W-1:0] sig,

  output logic             rom_ce,
  output logic [   AW-1:0] rom_a,
  input  logic [WIDTH-1:0] rom_q
);

  typedef enum logic [1:0] {
    S_IDLE,
    S_RUN,
    S_FLUSH,
    S_DONE
  } state_e;

  state_e st;
  logic [AW-1:0] addr;
  logic down, vld;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      st   <= S_IDLE;
      addr <= '0;
      down <= 1'b0;
      vld  <= 1'b0;
      sig  <= SIG_SEED;
    end else if (!en) begin
      st  <= S_IDLE;
      vld <= 1'b0;
    end else begin
      vld <= (st == S_RUN);
      if (vld) begin
        sig <= {sig[SIG_W-2:0], 1'b0} ^ (sig[SIG_W-1] ? SIG_POLY : '0) ^ SIG_W'(rom_q);
      end

      case (st)
        S_IDLE, S_DONE: begin
          if (start) begin
            addr <= lo;
            down <= 1'b0;
            sig  <= SIG_SEED;
            st   <= S_RUN;
          end
        end

        S_RUN: begin
          if (addr == (down ? lo : hi)) begin
            if (ud && !down) begin
              down <= 1'b1;
            end else begin
              st <= S_FLUSH;
            end
          end else begin
            addr <= down ? addr - 1'b1 : addr + 1'b1;
          end
        end

        S_FLUSH: st <= S_DONE;

        default: st <= S_IDLE;
      endcase
    end
  end

  assign busy   = (st == S_RUN) || (st == S_FLUSH);
  assign done   = (st == S_DONE);
  assign rom_ce = (st == S_RUN);
  assign rom_a  = addr;

endmodule
