// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module psm_fetch #(
  parameter  int unsigned IMEM_DEPTH = 128,
  parameter  int unsigned XY_WIDTH   = 16,
  localparam int unsigned PCW        = $clog2(IMEM_DEPTH),
  localparam int unsigned XW         = XY_WIDTH
) (
  input  logic           clk,
  input  logic           rst_n,
  /* verilator lint_off UNUSEDSIGNAL */
  input  psm_pkg::cfg_t  cfg,
  /* verilator lint_on UNUSEDSIGNAL */

  input  logic           en,
  input  logic           restart,
  input  logic           soft_rst,
  input  logic [PCW-1:0] pc,
  input  logic [PCW-1:0] pc_next,
  input  logic           mov_pc,

  input  logic [XW-1:0]  fw_x,
  input  logic [XW-1:0]  fw_y,
  input  logic [5:0]     fw_ocnt,
  input  logic           fw_txe,
  input  logic           fw_rxf,
  input  logic           fw_pin,

  output logic [PCW-1:0] imem_a2,
  input  logic [31:0]    imem_q2,
  input  logic           imem_bus,
  input  logic           imem_we,
  input  logic [PCW-1:0] imem_wa,

  output logic [31:0]    ir_next,
  output logic           ir_v,
  output logic           jpin
);

  // -- State registers --------------------------------------------------------
  logic [31:0]    ir_q, start_ir_q;
  logic           ir_v_q, start_v_q, a2_ok_q, we_q, jpin_q;
  logic [PCW-1:0] start_pc_q, a2_q, wa_q;

  logic [PCW-1:0] start, t_pc, nxt;
  logic [31:0]    n_ir;
  logic           n_ir_v, take, rd_ok, start_rd;

  assign start    = cfg.start[PCW-1:0];
  assign rd_ok    = a2_ok_q && !(we_q && wa_q == a2_q);
  assign start_rd = !en && rd_ok && a2_q == start;

  // -- Instruction fetch ------------------------------------------------------
  always_comb begin
    t_pc   = soft_rst ? start : pc_next;
    n_ir   = ir_q;
    n_ir_v = ir_v_q;
    if (soft_rst) begin
      n_ir   = start_ir_q;
      n_ir_v = start_v_q && start_pc_q == start;
    end else if (!(t_pc == pc && ir_v_q)) begin
      n_ir   = imem_q2;
      n_ir_v = rd_ok && a2_q == t_pc;
    end
    if (!soft_rst && ((imem_we && imem_wa == t_pc) || mov_pc)) n_ir_v = 1'b0;

    case (n_ir[11:8])
      4'd0:    take = 1'b1;
      4'd1:    take = (fw_x == '0);
      4'd2:    take = (fw_x != '0);
      4'd3:    take = (fw_y == '0);
      4'd4:    take = (fw_y != '0);
      4'd5:    take = (fw_x != fw_y);
      4'd6:    take = fw_pin;
      4'd7:    take = !fw_pin;
      4'd8:    take = fw_ocnt < cfg.pull_thr;
      4'd9:    take = fw_txe;
      4'd10:   take = !fw_txe;
      4'd11:   take = fw_rxf;
      default: take = 1'b0;
    endcase
    nxt = (n_ir[31:28] == psm_pkg::OP_JMP && take)
        ? n_ir[PCW-1:0] : PCW'(psm_pkg::seq(7'(t_pc), cfg.wrap_top, cfg.wrap_bot));

    if (!n_ir_v)            imem_a2 = t_pc;
    else if (en || restart) imem_a2 = nxt;
    else                    imem_a2 = start;
  end

  // -- Register update --------------------------------------------------------
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      ir_v_q    <= 1'b0;
      start_v_q <= 1'b0;
      a2_ok_q   <= 1'b0;
      a2_q      <= '0;
      we_q      <= 1'b0;
      jpin_q    <= 1'b0;
    end else begin
      ir_v_q  <= n_ir_v;
      a2_q    <= imem_a2;
      a2_ok_q <= !imem_bus;
      we_q    <= imem_we;
      jpin_q  <= fw_pin;
      if (imem_we && (imem_wa == start_pc_q || imem_wa == start)) start_v_q <= 1'b0;
      else if (start_rd)                                          start_v_q <= 1'b1;
    end
  end

  always_ff @(posedge clk) begin
    wa_q <= imem_wa;
    ir_q <= n_ir;
    if (start_rd) begin
      start_ir_q <= imem_q2;
      start_pc_q <= a2_q;
    end
  end

  assign ir_next = n_ir;
  assign ir_v = ir_v_q;
  assign jpin = jpin_q;

endmodule
