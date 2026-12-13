// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
`default_nettype none

module gpio #(
  parameter int                  GPIO_NUM = 8,
  parameter logic [GPIO_NUM-1:0] INIT_ALT = '0,
  parameter logic [GPIO_NUM-1:0] INIT_PU  = '0
) (
  input logic clk_i,
  input logic rst_n,

  input  logic rx_vld,
  input  logic rx,
  output logic tx_vld,
  output logic tx,

  output logic [GPIO_NUM-1:0] alt_in_o,
  input  logic [GPIO_NUM-1:0] alt_out_i,
  input  logic [GPIO_NUM-1:0] alt_dir_i,
  output logic [GPIO_NUM-1:0] io_alt_o,

  output logic [GPIO_NUM-1:0] io_out_o,
  output logic [GPIO_NUM-1:0] io_dir_o,
  input  logic [GPIO_NUM-1:0] io_in_i,
  output logic [GPIO_NUM-1:0] io_pu_o,
  output logic [GPIO_NUM-1:0] io_pd_o,
  output logic [GPIO_NUM-1:0] io_slew_o,
  output logic [GPIO_NUM-1:0] io_schmit_o,

  output logic [3:0] irq_o
);

  localparam int W = GPIO_NUM;

  // -- SBUS interface ---------------------------------------------------------
  logic stb_i, we_i, ack_o, wbeat, rbeat, s_d_i, s_q_o;
  logic [3:0] sel_i;
  logic [11:0] adr_i;
  logic [4:0] bidx;

  sbus_port #(
    .AW(10),
    .DW(W)
  ) u_port (
    .clk    (clk_i),
    .rst_n  (rst_n),
    .rx_vld (rx_vld),
    .rx     (rx),
    .tx_vld (tx_vld),
    .tx     (tx),
    .stb    (stb_i),
    .we     (we_i),
    .sel    (sel_i),
    .adr    (adr_i),
    .wbeat  (wbeat),
    .d      (s_d_i),
    .rbeat  (rbeat),
    .bidx   (bidx),
    .rsp_end(),
    .ack    (ack_o),
    .err    (1'b0),
    .q      (s_q_o)
  );
  wire s_sh_i = wbeat || rbeat;

  // -- Register decoding ------------------------------------------------------
  wire [9:0] word = adr_i[11:2];
  logic [3:0] rsel;
  logic known;
  always_comb begin
    known = 1'b1;
    rsel  = 4'd0;
    if (word[9:2] == 8'd0) begin
      rsel = 4'd0;
    end else if (word[9:2] == 8'd1) begin
      rsel = 4'd1;
    end else if (word[9:5] == 5'd2) begin
      rsel = 4'd9;
    end else begin
      case (word)
        10'h08:  rsel = 4'd2;
        10'h0c:  rsel = 4'd3;
        10'h10:  rsel = 4'd4;
        10'h20:  rsel = 4'd5;
        10'h21:  rsel = 4'd6;
        10'h22:  rsel = 4'd7;
        10'h23:  rsel = 4'd7;
        10'h24:  rsel = 4'd7;
        10'h28:  rsel = 4'd8;
        default: known = 1'b0;
      endcase
    end
  end
  wire [1:0] op = (word[9:3] == 7'd0) ?
      word[1:0] : (word == 10'h23) ? 2'd1 : (word == 10'h24) ? 2'd2 : 2'd0;

  wire go = stb_i && !ack_o;
  wire cap = go && !we_i && known;
  wire upd = go && we_i && known;

  always_ff @(posedge clk_i or negedge rst_n) begin
    if (!rst_n) begin
      ack_o <= 1'b0;
    end else begin
      ack_o <= go;
    end
  end

  // -- Capture chain ----------------------------------------------------------
  logic [W:0] chain;
  assign chain[W] = s_d_i;
  assign s_q_o    = known && chain[0];

  logic [W-1:0] pend;
  logic [1:0] line[W];

  generate
    for (genvar p = 0; p < W; p = p + 1) begin : gen_pin
      gpio_cell #(
        .INIT_ALT(INIT_ALT[p]),
        .INIT_PU (INIT_PU[p])
      ) u_cell (
        .clk    (clk_i),
        .rst_n  (rst_n),
        .shift  (s_sh_i),
        .cap    (cap),
        .upd    (upd && sel_i[p/8]),
        .rsel   (rsel),
        .op     (op),
        .si     (chain[p+1]),
        .so     (chain[p]),
        .alt_out(alt_out_i[p]),
        .alt_dir(alt_dir_i[p]),
        .pin_in (io_in_i[p]),
        .alt_in (alt_in_o[p]),
        .alt    (io_alt_o[p]),
        .out    (io_out_o[p]),
        .dir    (io_dir_o[p]),
        .pu     (io_pu_o[p]),
        .pd     (io_pd_o[p]),
        .slew   (io_slew_o[p]),
        .schmit (io_schmit_o[p]),
        .cfg    (word[4:0]),
        .pend   (pend[p]),
        .line   (line[p])
      );
    end
  endgenerate

  // -- Read data --------------------------------------------------------------
  always_comb begin
    irq_o = '0;
    for (int i = 0; i < W; i++) begin
      for (int k = 0; k < 4; k++) begin
        if (pend[i] && line[i] == 2'(k)) begin
          irq_o[k] = 1'b1;
        end
      end
    end
  end

  logic _unused;
  assign _unused = &{1'b0, bidx};

endmodule

`default_nettype wire
