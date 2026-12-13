// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module dbg_dtm #(
  parameter int unsigned IDLE = 2
) (
  input wire tck,
  input wire trst_n,
  input wire por_n,

  input  wire [4:0] ir,
  input  wire       capture_dr,
  input  wire       shift_dr,
  input  wire       update_dr,
  input  wire       tdi,
  output wire       tdo,
  output wire       selected,

  output logic        req_tgl,
  output logic [ 6:0] req_addr,
  output logic [31:0] req_data,
  output logic [ 1:0] req_op,
  input  wire         ack_tgl,
  input  wire  [31:0] rsp_data
);

  localparam logic [4:0] IR_DTMCS = 5'h10;
  localparam logic [4:0] IR_DMI   = 5'h11;

  assign selected = (ir == IR_DTMCS) || (ir == IR_DMI);

  (* keep *) logic ack_s1;
  logic ack_s2;
  always_ff @(posedge tck or negedge por_n) begin
    if (!por_n) begin
      ack_s1 <= 1'b0;
      ack_s2 <= 1'b0;
    end else begin
      ack_s1 <= ack_tgl;
      ack_s2 <= ack_s1;
    end
  end

  wire pending = (req_tgl != ack_s2);

  logic sticky_busy;
  logic [40:0] sr;

  wire [31:0] dtmcs = {14'd0, 2'b00, 1'b0, 3'(IDLE), sticky_busy ? 2'd3 : 2'd0, 6'd7, 4'd1};

  wire dmi_go = (ir == IR_DMI) && update_dr && !sticky_busy && !pending &&
      (sr[1:0] == 2'd1 || sr[1:0] == 2'd2);

  always_ff @(posedge tck or negedge por_n) begin
    if (!por_n) begin
      req_tgl <= 1'b0;
    end else if (dmi_go) begin
      req_tgl <= !req_tgl;
    end
  end

  always_ff @(posedge tck or negedge trst_n) begin
    if (!trst_n) begin
      sticky_busy <= 1'b0;
    end else begin
      if (ir == IR_DTMCS && update_dr && (sr[16] || sr[17])) begin
        sticky_busy <= 1'b0;
      end
      if (ir == IR_DMI && capture_dr && pending) begin
        sticky_busy <= 1'b1;
      end
    end
  end

  always_ff @(posedge tck) begin
    if (ir == IR_DTMCS) begin
      if (capture_dr) begin
        sr <= {9'd0, dtmcs};
      end
      if (shift_dr) begin
        sr <= {9'd0, tdi, sr[31:1]};
      end
    end
    if (ir == IR_DMI) begin
      if (capture_dr) begin
        sr <= {req_addr, rsp_data, (sticky_busy || pending) ? 2'd3 : 2'd0};
      end
      if (shift_dr) begin
        sr <= {tdi, sr[40:1]};
      end
    end
    if (dmi_go) begin
      req_addr <= sr[40:34];
      req_data <= sr[33:2];
      req_op   <= sr[1:0];
    end
  end

  assign tdo = sr[0];

endmodule

`default_nettype wire
