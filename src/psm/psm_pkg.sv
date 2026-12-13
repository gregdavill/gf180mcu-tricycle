// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
package psm_pkg;
  /* verilator lint_off UNUSEDPARAM */

  // -- Instruction encoding ---------------------------------------------------
  localparam logic        [ 3:0] OP_JMP        = 4'h0;
  localparam logic        [ 3:0] OP_WAIT       = 4'h1;
  localparam logic        [ 3:0] OP_SHIFT      = 4'h2;
  localparam logic        [ 3:0] OP_FIFO       = 4'h3;
  localparam logic        [ 3:0] OP_MOV        = 4'h4;
  localparam logic        [ 3:0] OP_SET        = 4'h5;
  localparam logic        [ 3:0] OP_IRQ        = 4'h6;

  localparam logic        [ 1:0] WAIT_PIN      = 2'd0;
  localparam logic        [ 1:0] WAIT_EDGE     = 2'd1;
  localparam logic        [ 1:0] WAIT_IRQ      = 2'd2;

  localparam logic        [ 1:0] AUX_PINS      = 2'd0;
  localparam logic        [ 1:0] AUX_PINDIRS   = 2'd1;
  localparam logic        [ 1:0] AUX_X         = 2'd2;
  localparam logic        [ 1:0] AUX_NULL      = 2'd3;

  localparam logic        [ 2:0] MOV_PINS      = 3'd0;
  localparam logic        [ 2:0] MOV_PINDIRS   = 3'd1;
  localparam logic        [ 2:0] MOV_X         = 3'd1;
  localparam logic        [ 2:0] MOV_Y         = 3'd2;
  localparam logic        [ 2:0] MOV_NULL      = 3'd3;
  localparam logic        [ 2:0] MOV_ISR       = 3'd4;
  localparam logic        [ 2:0] MOV_OSR       = 3'd5;
  localparam logic        [ 2:0] MOV_PC        = 3'd6;
  localparam logic        [ 2:0] MOV_STATUS    = 3'd6;
  localparam logic        [ 2:0] MOV_IRQF      = 3'd7;

  // -- Flag bits --------------------------------------------------------------
  localparam int unsigned        F_TX_UNDERRUN = 0;
  localparam int unsigned        F_RX_OVERRUN  = 1;
  localparam int unsigned        F_PUSH_DROP   = 2;
  localparam int unsigned        F_PULL_EMPTY  = 3;
  localparam int unsigned        F_ILLEGAL     = 4;
  localparam int unsigned        F_CFG_LOCKED  = 5;

  // -- Register addresses -----------------------------------------------------
  localparam logic        [11:0] R_CTRL        = 12'h000;
  localparam logic        [11:0] R_CLKCTRL     = 12'h004;
  localparam logic        [11:0] R_STATUS      = 12'h008;
  localparam logic        [11:0] R_FLAGS       = 12'h00C;
  localparam logic        [11:0] R_IRQF        = 12'h010;
  localparam logic        [11:0] R_IRQF_SET    = 12'h014;
  localparam logic        [11:0] R_INTE        = 12'h018;
  localparam logic        [11:0] R_FIFOCTRL    = 12'h01C;
  localparam logic        [11:0] R_EXECCTRL    = 12'h020;
  localparam logic        [11:0] R_SHIFTCTRL   = 12'h024;
  localparam logic        [11:0] R_PINCTRL     = 12'h028;
  localparam logic        [11:0] R_SIDECTRL    = 12'h02C;
  localparam logic        [11:0] R_PIN_OD      = 12'h030;
  localparam logic        [11:0] R_TXF         = 12'h034;
  localparam logic        [11:0] R_RXF         = 12'h038;
  localparam logic        [11:0] R_EXEC        = 12'h03C;
  localparam logic        [11:0] R_DBG_XY      = 12'h040;
  localparam logic        [11:0] R_DBG_OSR     = 12'h044;
  localparam logic        [11:0] R_DBG_ISR     = 12'h048;
  localparam logic        [11:0] R_DBG_CNT     = 12'h04C;
  localparam logic        [11:0] R_MEMCTRL     = 12'h050;
  localparam logic        [11:0] R_SYNC_BYP    = 12'h054;
  localparam logic        [11:0] R_RSTCTRL     = 12'h058;
  localparam logic        [11:0] R_STREAM      = 12'h05C;
  localparam logic        [11:0] R_IMEM        = 12'h400;

  localparam logic        [ 1:0] M_HALT        = 2'd0, M_RUN = 2'd1, M_STALL = 2'd2;

  // -- Run modes and configuration --------------------------------------------
  typedef struct packed {
    logic [15:0] div;
    logic [6:0]  wrap_bot;
    logic [6:0]  wrap_top;
    logic [6:0]  start;
    logic [4:0]  jmp_pin;
    logic        out_left;
    logic        in_left;
    logic        autopull;
    logic        autopush;
    logic        tx_nostall;
    logic        rx_nostall;
    logic [5:0]  pull_thr;
    logic [5:0]  push_thr;
    logic [1:0]  in_dly;
    logic [1:0]  wide;
    logic [4:0]  out_base;
    logic [5:0]  out_count;
    logic [4:0]  in_base;
    logic [4:0]  set_base;
    logic [4:0]  set_count;
    logic [4:0]  rst_pin;
    logic        rst_en;
    logic        rst_pol;
    logic        rst_push;
    logic [19:0] lane_pin;
    logic [3:0]  lane_en;
    logic [3:0]  lane_idle;
    logic [31:0] od;
    logic [31:0] sync_bypass;
  } cfg_t;

  /* verilator lint_on UNUSEDPARAM */

  // -- Helper functions -------------------------------------------------------
  function automatic logic [5:0] width(input logic [1:0] code, input logic [1:0] wide);
    case (code)
      2'd0:    width = 6'd1;
      2'd1:    width = 6'd2;
      2'd2:    width = 6'd4;
      default: width = (wide == 2'd0) ? 6'd8 : (wide == 2'd1) ? 6'd16 : 6'd32;
    endcase
  endfunction

  function automatic logic [31:0] wmask(input logic [5:0] w);
    wmask = (w >= 6'd32) ? 32'hFFFF_FFFF : ((32'd1 << w) - 32'd1);
  endfunction

  function automatic logic bit_at(input logic [31:0] v, input logic [4:0] idx);
    bit_at = v[idx];
  endfunction

  function automatic logic [31:0] bitrev(input logic [31:0] v);
    for (int i = 0; i < 32; i++) begin
      bitrev[i] = v[31-i];
    end
  endfunction

  /* verilator lint_off UNUSEDSIGNAL */
  function automatic logic [31:0] shl(input logic [31:0] x, input logic [31:0] ins,
                                      input logic [1:0] code, input logic [1:0] wide);
    case (code)
      2'd0: shl = {x[30:0], ins[0]};
      2'd1: shl = {x[29:0], ins[1:0]};
      2'd2: shl = {x[27:0], ins[3:0]};
      default:
      shl = (wide == 2'd0) ? {x[23:0], ins[7:0]} : (wide == 2'd1) ? {x[15:0], ins[15:0]} : ins;
    endcase
  endfunction
  /* verilator lint_on UNUSEDSIGNAL */

  function automatic logic [31:0] top(input logic [31:0] x, input logic [1:0] code,
                                      input logic [1:0] wide);
    case (code)
      2'd0:    top = {31'd0, x[31]};
      2'd1:    top = {30'd0, x[31:30]};
      2'd2:    top = {28'd0, x[31:28]};
      default: top = (wide == 2'd0) ? {24'd0, x[31:24]} : (wide == 2'd1) ? {16'd0, x[31:16]} : x;
    endcase
  endfunction

  function automatic logic [6:0] seq(input logic [6:0] p, input logic [6:0] wtop,
                                     input logic [6:0] wbot);
    seq = (p == wtop) ? wbot : p + 7'd1;
  endfunction

  // -- Phase timing -----------------------------------------------------------
  function automatic logic [2:0] halves(
      input logic [3:0] k, input logic [15:0] j, input logic [3:0] dly, input logic is_wait,
      input logic [15:0] tm1, input logic [15:0] ta, input logic [15:0] tb, input logic [15:0] tc);
    logic [4:0] nt;
    logic [3:0] m;
    logic f, s, last;
    nt   = is_wait ? 5'(dly) : 5'(dly) + 5'd1;
    m    = nt[4:1];
    last = (5'(k) + 5'd1 == nt) && (j == tm1);
    if (k < m) begin
      f = 1'b1;
      s = !(is_wait && !nt[0] && k + 4'd1 == m && j == tm1);
    end else if (k > m || !nt[0]) begin
      f = 1'b0;
      s = 1'b0;
    end else begin
      f = is_wait ? j < tb : j < ta;
      s = is_wait ? j < tc : j < tb;
    end
    halves = {f, s, last};
  endfunction

  // -- Sample control ---------------------------------------------------------
  function automatic logic [13:0] smp_ctrl(
      input logic [5:0] icnt, input logic v0, input logic [5:0] w0, input logic v1,
      input logic [5:0] w1, input logic autopush, input logic [5:0] thr);
    logic [6:0] a, b;
    logic ap0, ap1;
    a        = 7'(icnt) + (v0 ? 7'(w0) : 7'd0);
    a        = (a > 7'd32) ? 7'd32 : a;
    b        = a + (v1 ? 7'(w1) : 7'd0);
    b        = (b > 7'd32) ? 7'd32 : b;
    ap0      = v0 && autopush && a >= 7'(thr);
    ap1      = v1 && autopush && (ap0 ? w1 >= thr : b >= 7'(thr));
    smp_ctrl = {ap0, ap1, ap0 ? 6'd0 : 6'(a), ap1 ? 6'd0 : ap0 ? (v1 ? w1 : 6'd0) : 6'(b)};
  endfunction
endpackage
