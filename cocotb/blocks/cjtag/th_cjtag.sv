// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module th_cjtag (
  input  wire        rst_n,
  input  wire        tckc,
  input  wire        tmsc_host,
  input  wire        tmsc_host_oe,
  output logic       tmsc,
  output logic       tmsc_oe,
  output logic       contention,
  output logic       online,
  output logic       tck,
  output logic       tms,
  output logic       tdi,
  output logic       trst_n,
  output logic       tdo,
  output logic [4:0] ir
);

  logic tmsc_o;

  assign tmsc       = tmsc_oe ? tmsc_o : tmsc_host_oe ? tmsc_host : 1'b1;
  assign contention = tmsc_oe && tmsc_host_oe;

  cjtag_bridge u_dut (
    .rst_n  (rst_n),
    .tckc   (tckc),
    .tmsc_i (tmsc),
    .tmsc_o (tmsc_o),
    .tmsc_oe(tmsc_oe),
    .tck    (tck),
    .tms    (tms),
    .tdi    (tdi),
    .trst_n (trst_n),
    .tdo    (tdo),
    .online (online)
  );

  jtag_tap u_tap (
    .tck            (tck),
    .tms            (tms),
    .tdi            (tdi),
    .trst_n         (trst_n),
    .tdo            (tdo),
    .tdo_oe         (),
    .wrck           (),
    .wrstn          (),
    .select_wir     (),
    .capture_wr     (),
    .shift_wr       (),
    .update_wr      (),
    .wsi            (),
    .wso            (1'b0),
    .tck_sel        (),
    .user_ir        (ir),
    .user_capture_dr(),
    .user_shift_dr  (),
    .user_update_dr (),
    .user_sel       (1'b0),
    .user_tdo       (1'b0)
  );

endmodule

`default_nettype wire
