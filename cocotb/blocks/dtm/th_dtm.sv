// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module th_dtm #(
  parameter logic        [31:0] IDCODE = 32'h1000_1001,
  parameter int unsigned        IDLE   = 2
) (
  input  wire         clk,
  input  wire         tck,
  input  wire         tms,
  input  wire         tdi,
  input  wire         trst_n,
  input  wire         por_n,
  output logic        tdo,
  output logic        tdo_oe,
  output logic        wrck,
  output logic        wrstn,
  output logic        select_wir,
  output logic        capture_wr,
  output logic        shift_wr,
  output logic        update_wr,
  output logic        wsi,
  input  wire         wso,
  output logic        tck_sel,
  output logic [ 4:0] ir,
  output logic        dtm_sel,
  output logic        req_tgl,
  output logic [ 6:0] req_addr,
  output logic [31:0] req_data,
  output logic [ 1:0] req_op,
  input  wire         ack_tgl,
  input  wire  [31:0] rsp_data
);

  logic capture_dr, shift_dr, update_dr, user_tdo;

  jtag_tap #(
    .IDCODE(IDCODE)
  ) u_tap (
    .tck            (tck),
    .tms            (tms),
    .tdi            (tdi),
    .trst_n         (trst_n),
    .tdo            (tdo),
    .tdo_oe         (tdo_oe),
    .wrck           (wrck),
    .wrstn          (wrstn),
    .select_wir     (select_wir),
    .capture_wr     (capture_wr),
    .shift_wr       (shift_wr),
    .update_wr      (update_wr),
    .wsi            (wsi),
    .wso            (wso),
    .tck_sel        (tck_sel),
    .user_ir        (ir),
    .user_capture_dr(capture_dr),
    .user_shift_dr  (shift_dr),
    .user_update_dr (update_dr),
    .user_sel       (dtm_sel),
    .user_tdo       (user_tdo)
  );

  dbg_dtm #(
    .IDLE(IDLE)
  ) u_dtm (
    .tck       (tck),
    .trst_n    (trst_n),
    .por_n     (por_n),
    .ir        (ir),
    .capture_dr(capture_dr),
    .shift_dr  (shift_dr),
    .update_dr (update_dr),
    .tdi       (tdi),
    .tdo       (user_tdo),
    .selected  (dtm_sel),
    .req_tgl   (req_tgl),
    .req_addr  (req_addr),
    .req_data  (req_data),
    .req_op    (req_op),
    .ack_tgl   (ack_tgl),
    .rsp_data  (rsp_data)
  );

endmodule

`default_nettype wire
