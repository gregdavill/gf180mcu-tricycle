// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module mbist_engine #(
  parameter  int unsigned DEPTH   = 16,
  parameter  int unsigned WIDTH   = 8,
  parameter  int unsigned ROW_LSB = 2,
  localparam int unsigned AW      = $clog2(DEPTH),
  localparam int unsigned WE_W    = (WIDTH + 7) / 8
) (
  input logic clk,
  input logic rst_n,

  input logic       en,
  input logic       start,
  input logic       resume,
  input logic       sof,
  input logic [1:0] chk,
  input logic [1:0] alg,
  input logic [2:0] bg_sel,
  input logic       bg_col,
  input logic       bg_row,

  output logic             busy,
  output logic             done,
  output logic             fail,
  output logic             halted,
  output logic [      2:0] elem,
  output logic [      2:0] opi,
  output logic [   AW-1:0] addr,
  output logic [WIDTH-1:0] fail_bits,

  output logic             sram_ce,
  output logic [   AW-1:0] sram_a,
  output logic [WIDTH-1:0] sram_d,
  output logic [ WE_W-1:0] sram_we,
  input  logic [WIDTH-1:0] sram_q1,
  input  logic [WIDTH-1:0] sram_q2
);

  // -- Parameters and state ---------------------------------------------------
  localparam int unsigned          RL       = (ROW_LSB < AW) ? ROW_LSB : 0;
  localparam logic        [AW-1:0] ADDR_MAX = AW'(DEPTH - 1);
  localparam int unsigned          MAX_OPS  = 6;

  typedef enum logic [2:0] {
    S_IDLE,
    S_INIT,
    S_ACC,
    S_CMP,
    S_HALT,
    S_DONE,
    S_WAIT
  } state_e;

  state_e st;

  // -- March algorithm table --------------------------------------------------
  function automatic logic [15:0] rom(input logic [1:0] a, input logic [2:0] i);
    logic [15:0] w;
    w = 16'h0000;
    case (a)
      2'd0: begin
        case (i)
          3'd0:    w = 16'h1002;
          3'd1:    w = 16'h200C;
          3'd2:    w = 16'h2009;
          3'd3:    w = 16'hA00C;
          3'd4:    w = 16'hA009;
          3'd5:    w = 16'h1000;
          default: w = 16'h0000;
        endcase
      end
      2'd1: begin
        case (i)
          3'd0:    w = 16'h1002;
          3'd1:    w = 16'h5320;
          3'd2:    w = 16'h5275;
          3'd3:    w = 16'hD320;
          3'd4:    w = 16'hD275;
          3'd5:    w = 16'h1000;
          default: w = 16'h0000;
        endcase
      end
      2'd2:    w = (i == 3'd0) ? 16'h1002 : 16'h0000;
      default: w = (i == 3'd0) ? 16'h1000 : 16'h0000;
    endcase
    rom = w;
  endfunction

  // -- Operation decode -------------------------------------------------------
  logic [15:0] cur;
  logic cur_dir, last_op, last_addr, prog_end, inv, mism;
  logic [2:0] cur_n;
  logic [1:0] cur_op;
  logic [WIDTH-1:0] bgv, data, x1, x2, xa;

  always_comb begin
    cur       = rom(alg, elem);
    cur_dir   = cur[15];
    cur_n     = (cur[14:12] > 3'(MAX_OPS)) ? 3'(MAX_OPS) : cur[14:12];
    cur_op    = cur[opi*2+:2];
    last_op   = (opi == cur_n - 3'd1);
    last_addr = cur_dir ? (addr == '0) : (addr == ADDR_MAX);
    prog_end  = (cur_n == 3'd0);

    for (int i = 0; i < WIDTH; i++) begin
      bgv[i] = (bg_sel == 3'd0) ? 1'b0 : 1'((i >> (bg_sel - 3'd1)) & 1);
    end
    inv  = (bg_col & addr[0]) ^ (bg_row & addr[RL]);
    data = bgv ^ {WIDTH{inv ^ cur_op[0]}};

    x1   = chk[0] ? (sram_q1 ^ data) : '0;
    x2   = chk[1] ? (sram_q2 ^ data) : '0;
    xa   = x1 | x2;
    mism = |xa;
  end

  // -- Sequencer advance ------------------------------------------------------
  logic [2:0] adv_opi, adv_elem;
  logic [AW-1:0] adv_addr;
  state_e adv_st;

  always_comb begin
    adv_opi  = last_op ? 3'd0 : opi + 3'd1;
    adv_addr = (last_op && !last_addr) ? (cur_dir ? addr - 1'b1 : addr + 1'b1) : addr;
    adv_elem = (last_op && last_addr) ? elem + 3'd1 : elem;
    if (last_op && last_addr) begin
      adv_st = S_INIT;
    end else begin
      adv_st = S_ACC;
    end
  end

  // -- March sequencer --------------------------------------------------------
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      st        <= S_IDLE;
      elem      <= '0;
      opi       <= '0;
      addr      <= '0;
      fail      <= 1'b0;
      fail_bits <= '0;
    end else if (!en) begin
      st <= S_IDLE;
    end else begin
      case (st)
        S_IDLE, S_DONE, S_HALT: begin
          if (start) begin
            if (st == S_HALT && resume) begin
              opi  <= adv_opi;
              addr <= adv_addr;
              elem <= adv_elem;
              st   <= adv_st;
            end else begin
              elem      <= '0;
              fail      <= 1'b0;
              fail_bits <= '0;
              st        <= S_INIT;
            end
          end
        end

        S_INIT: begin
          if (prog_end) begin
            st <= S_DONE;
          end else begin
            addr <= cur_dir ? ADDR_MAX : '0;
            opi  <= '0;
            st   <= S_ACC;
          end
        end

        S_ACC: begin
          if (cur_op[1]) begin
            opi  <= adv_opi;
            addr <= adv_addr;
            elem <= adv_elem;
            st   <= adv_st;
          end else if (chk[1]) begin
            st <= S_WAIT;
          end else begin
            st <= S_CMP;
          end
        end

        S_WAIT: st <= S_CMP;

        S_CMP: begin
          if (mism) begin
            fail      <= 1'b1;
            fail_bits <= sof ? xa : (fail_bits | xa);
          end
          if (mism && sof) begin
            st <= S_HALT;
          end else begin
            opi  <= adv_opi;
            addr <= adv_addr;
            elem <= adv_elem;
            st   <= adv_st;
          end
        end

        default: st <= S_IDLE;
      endcase
    end
  end

  // -- Outputs ----------------------------------------------------------------
  assign busy    = (st == S_INIT) || (st == S_ACC) || (st == S_WAIT) || (st == S_CMP);
  assign done    = (st == S_DONE);
  assign halted  = (st == S_HALT);

  assign sram_ce = (st == S_ACC);
  assign sram_a  = addr;
  assign sram_d  = data;
  assign sram_we = {WE_W{(st == S_ACC) && cur_op[1]}};

endmodule
