// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
`default_nettype none

module gpio_cell #(
  parameter bit INIT_ALT = 1'b0,
  parameter bit INIT_PU  = 1'b0
) (
  input  wire        clk,
  input  wire        rst_n,
  input  wire        shift,
  input  wire        cap,
  input  wire        upd,
  input  wire  [3:0] rsel,
  input  wire  [1:0] op,
  input  wire        si,
  output logic       so,
  input  wire        alt_out,
  input  wire        alt_dir,
  input  wire        pin_in,
  output logic       alt_in,
  output logic       alt,
  output logic       out,
  output logic       dir,
  output logic       pu,
  output logic       pd,
  output logic       slew,
  output logic       schmit,
  input  wire  [4:0] cfg,
  output logic       pend,
  output logic [1:0] line
);

  // -- Output and direction ---------------------------------------------------
  logic r_out, r_dir;

  function automatic logic apply(input logic r, input logic d, input logic [1:0] o);
    case (o)
      2'd0:    return d;
      2'd1:    return r | d;
      2'd2:    return r & !d;
      default: return r ^ d;
    endcase
  endfunction

  logic sel_bit;
  always_comb begin
    case (rsel)
      4'd0:    sel_bit = r_out;
      4'd1:    sel_bit = r_dir;
      4'd4:    sel_bit = pin_in;
      4'd7:    sel_bit = alt;
      4'd8:    sel_bit = pend;
      default: sel_bit = 1'b0;
    endcase
  end

  always_ff @(posedge clk) begin
    if (cap) begin
      so <= sel_bit;
    end else if (shift) begin
      so <= si;
    end
  end

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      r_out  <= 1'b0;
      r_dir  <= 1'b0;
      pu     <= INIT_PU;
      pd     <= 1'b0;
      slew   <= 1'b1;
      schmit <= 1'b1;
      alt    <= INIT_ALT;
    end else if (upd) begin
      case (rsel)
        4'd0:    r_out <= apply(r_out, so, op);
        4'd1:    r_dir <= apply(r_dir, so, op);
        4'd2:    pu <= so;
        4'd3:    pd <= so;
        4'd5:    slew <= so;
        4'd6:    schmit <= so;
        4'd7:    alt <= apply(alt, so, op);
        default: ;
      endcase
    end
  end

  // -- Interrupt detect -------------------------------------------------------
  logic [1:0] mode;
  logic inv, prev;
  wire cfg_wr = upd && so && (rsel == 4'd9);
  wire clr = upd && so && (rsel == 4'd8);
  wire lvl = pin_in ^ inv;
  wire edge_ev = mode[0] ? (pin_in ^ prev) : (lvl && (prev == inv));

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      mode <= 2'd0;
      pend <= 1'b0;
    end else begin
      if (cfg_wr) begin
        mode <= cfg[1:0];
      end
      pend <= !cfg_wr && ((mode == 2'd1) ? lvl : (mode[1] && ((pend && !clr) || edge_ev)));
    end
  end

  always_ff @(posedge clk) begin
    prev <= pin_in;
    if (cfg_wr) begin
      inv  <= cfg[2];
      line <= cfg[4:3];
    end
  end

  // -- Pad control ------------------------------------------------------------
  assign out    = alt ? alt_out : r_out;
  assign dir    = alt ? alt_dir : r_dir;
  assign alt_in = alt && pin_in;

endmodule

`default_nettype wire
