// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
module cjtag_bridge #(
  parameter int unsigned ESC_W = 4
) (
  input  logic rst_n,

  input  logic tckc,
  input  logic tmsc_i,
  output logic tmsc_o,
  output logic tmsc_oe,

  output logic tck,
  output logic tms,
  output logic tdi,
  output logic trst_n,
  input  logic tdo,

  output logic online
);

  localparam int unsigned ACT_CW = $clog2(cjtag_pkg::ACT_W);
  localparam logic [ACT_CW-1:0] ACT_LAST = ACT_CW'(cjtag_pkg::ACT_W - 1);

  localparam logic [1:0] ST_OFFLINE  = 2'd0,
                         ST_ACTIVATE = 2'd1,
                         ST_ONLINE   = 2'd2;

  logic [1:0]               st;
  logic [1:0]               slot;
  logic [ACT_CW-1:0]        act_cnt;
  logic                     act_ok;

  // -- Escape detection -------------------------------------------------------
  localparam logic [ESC_W:0] E_DESEL = (ESC_W+1)'(cjtag_pkg::ESC_DESEL),
                             E_SEL   = (ESC_W+1)'(cjtag_pkg::ESC_SEL),
                             E_RST   = (ESC_W+1)'(cjtag_pkg::ESC_RST);

  logic [ESC_W:0] edges, edges_live;
  logic           esc, esc_rst, esc_sel, esc_live;

  cjtag_esc #(.ESC_W(ESC_W)) u_esc (
    .rst_n      (rst_n),
    .tckc       (tckc),
    .tmsc       (tmsc_i),
    .edges      (edges),
    .edges_live (edges_live)
  );

  assign esc      = edges >= E_DESEL;
  assign esc_rst  = edges >= E_RST;
  assign esc_sel  = esc && !esc_rst && (edges >= E_SEL);
  assign esc_live = edges_live >= E_DESEL;

  // -- Protocol state machine -------------------------------------------------
  always_ff @(posedge tckc or negedge rst_n) begin
    if (!rst_n) begin
      st      <= ST_OFFLINE;
      slot    <= cjtag_pkg::SLOT_TDI;
      act_cnt <= '0;
      act_ok  <= 1'b0;
      tms     <= 1'b1;
      tdi     <= 1'b0;
      trst_n  <= 1'b0;
    end else if (esc) begin
      st      <= esc_sel ? ST_ACTIVATE : ST_OFFLINE;
      act_cnt <= ACT_CW'(1);
      act_ok  <= (tmsc_i == cjtag_pkg::ACT_OSCAN1[0]);
      if (esc_rst) trst_n <= 1'b0;
    end else begin
      case (st)
        ST_ACTIVATE: begin
          act_cnt <= act_cnt + 1'b1;
          act_ok  <= act_ok && (tmsc_i == cjtag_pkg::ACT_OSCAN1[act_cnt]);
          if (act_cnt == ACT_LAST) begin
            if (act_ok && (tmsc_i == cjtag_pkg::ACT_OSCAN1[cjtag_pkg::ACT_W-1])) begin
              st     <= ST_ONLINE;
              trst_n <= 1'b1;
            end else begin
              st     <= ST_OFFLINE;
            end
            slot <= cjtag_pkg::SLOT_TDI;
          end
        end
        ST_ONLINE: begin
          case (slot)
            cjtag_pkg::SLOT_TDI: begin
              tdi  <= !tmsc_i;
              slot <= cjtag_pkg::SLOT_TMS;
            end
            cjtag_pkg::SLOT_TMS: begin
              tms  <= tmsc_i;
              slot <= cjtag_pkg::SLOT_TDO;
            end
            default: slot <= cjtag_pkg::SLOT_TDI;
          endcase
        end
        default: ;
      endcase
    end
  end

  // -- TCK and TMSC output ----------------------------------------------------
  assign online = (st == ST_ONLINE);

  logic tck_en;
  assign tck_en = online && (slot == cjtag_pkg::SLOT_TDO) && !esc;

  cjtag_icg u_tck (
    .clk  (tckc),
    .en   (tck_en),
    .gclk (tck)
  );

  always_ff @(negedge tckc or negedge rst_n)
    if (!rst_n) begin
      tmsc_o  <= 1'b0;
      tmsc_oe <= 1'b0;
    end else begin
      tmsc_o  <= tdo;
      tmsc_oe <= online && (slot == cjtag_pkg::SLOT_TDO) && !esc_live;
    end

endmodule
