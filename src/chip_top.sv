// SPDX-FileCopyrightText: © 2025 Project Template Contributors
// SPDX-License-Identifier: Apache-2.0

`default_nettype none

`include "generated_defines.svh"
`include "slot_defines.svh"

// -- Cell library selection ---------------------------------------------------
`ifdef PAD_gf180mcu_ocd_io
`define IO_VDD gf180mcu_ocd_io__vdd
`define IO_VSS gf180mcu_ocd_io__vss
`define IO_DVDD gf180mcu_ocd_io__dvdd
`define IO_DVSS gf180mcu_ocd_io__dvss
`define IO_IN_S gf180mcu_ocd_io__in_s
`define IO_IN_C gf180mcu_ocd_io__in_c
`define IO_BI_24T gf180mcu_ocd_io__bi_24t
`define IO_ASIG_5P0 gf180mcu_ocd_io__asig_5p0
`else
`define IO_VDD gf180mcu_fd_io__dvdd
`define IO_VSS gf180mcu_fd_io__dvss
`define IO_DVDD gf180mcu_fd_io__dvdd
`define IO_DVSS gf180mcu_fd_io__dvss
`define IO_IN_S gf180mcu_fd_io__in_s
`define IO_IN_C gf180mcu_fd_io__in_c
`define IO_BI_24T gf180mcu_fd_io__bi_24t
`define IO_ASIG_5P0 gf180mcu_fd_io__asig_5p0
`endif

module chip_top #(
  parameter int NUM_DVDD_PADS = `NUM_DVDD_PADS,
  parameter int NUM_DVSS_PADS = `NUM_DVSS_PADS,

  parameter int NUM_VDD_PADS = `NUM_VDD_PADS,
  parameter int NUM_VSS_PADS = `NUM_VSS_PADS,

  parameter int NUM_BIDIR_PADS = `NUM_BIDIR_PADS
) (
`ifdef USE_POWER_PINS
  inout wire VDD,
  inout wire VSS,
  inout wire DVDD,
  inout wire DVSS,
`endif

  inout wire clk_PAD,
  inout wire rst_n_PAD,

  inout wire [NUM_BIDIR_PADS-1:0] bidir_PAD
);

  // -- Pad nets ---------------------------------------------------------------
  wire                      clk_pad2core;
  wire                      rst_n_pad2core;

  wire [NUM_BIDIR_PADS-1:0] bidir_pad2core;
  wire [NUM_BIDIR_PADS-1:0] bidir_core2pad;
  wire [NUM_BIDIR_PADS-1:0] bidir_core2pad_oe;
  wire [NUM_BIDIR_PADS-1:0] bidir_core2pad_cs;
  wire [NUM_BIDIR_PADS-1:0] bidir_core2pad_sl;
  wire [NUM_BIDIR_PADS-1:0] bidir_core2pad_ie;
  wire [NUM_BIDIR_PADS-1:0] bidir_core2pad_pu;
  wire [NUM_BIDIR_PADS-1:0] bidir_core2pad_pd;

  // -- Power pads -------------------------------------------------------------
`ifdef USE_POWER_PINS
`ifdef PAD_gf180mcu_fd_io
  assign VDD = DVDD;
  assign VSS = DVSS;
`endif
`endif

  generate
    for (genvar i = 0; i < NUM_DVDD_PADS; i++) begin : dvdd_pads
      (* keep *)
      `IO_DVDD pad (
`ifdef USE_POWER_PINS
        .DVDD(DVDD),
        .DVSS(DVSS),
        .VDD (VDD),
        .VSS (VSS)
`endif
      );
    end
    for (genvar i = 0; i < NUM_DVSS_PADS; i++) begin : dvss_pads
      (* keep *)
      `IO_DVSS pad (
`ifdef USE_POWER_PINS
        .DVDD(DVDD),
        .DVSS(DVSS),
        .VDD (VDD),
        .VSS (VSS)
`endif
      );
    end
    for (genvar i = 0; i < NUM_VDD_PADS; i++) begin : vdd_pads
      (* keep *)
      `IO_VDD pad (
`ifdef USE_POWER_PINS
        .DVDD(DVDD),
        .DVSS(DVSS),
        .VDD (VDD),
        .VSS (VSS)
`endif
      );
    end
    for (genvar i = 0; i < NUM_VSS_PADS; i++) begin : vss_pads
      (* keep *)
      `IO_VSS pad (
`ifdef USE_POWER_PINS
        .DVDD(DVDD),
        .DVSS(DVSS),
        .VDD (VDD),
        .VSS (VSS)
`endif
      );
    end
  endgenerate

  // -- Clock and reset pads ---------------------------------------------------
  (* keep *)
  `IO_IN_S clk_pad (
`ifdef USE_POWER_PINS
    .DVDD(DVDD),
    .DVSS(DVSS),
    .VDD (VDD),
    .VSS (VSS),
`endif

    .Y  (clk_pad2core),
    .PAD(clk_PAD),

    .PU(1'b0),
    .PD(1'b0)
  );

  (* keep *)
  `IO_IN_C rst_n_pad (
`ifdef USE_POWER_PINS
    .DVDD(DVDD),
    .DVSS(DVSS),
    .VDD (VDD),
    .VSS (VSS),
`endif

    .Y  (rst_n_pad2core),
    .PAD(rst_n_PAD),

    .PU(1'b0),
    .PD(1'b0)
  );

  // -- Bidirectional pads -----------------------------------------------------
  generate
    for (genvar i = 0; i < NUM_BIDIR_PADS; i++) begin : bidir
      (* keep *)
      `IO_BI_24T pad (
`ifdef USE_POWER_PINS
        .DVDD(DVDD),
        .DVSS(DVSS),
        .VDD (VDD),
        .VSS (VSS),
`endif

        .A  (bidir_core2pad[i]),
        .OE (bidir_core2pad_oe[i]),
        .Y  (bidir_pad2core[i]),
        .PAD(bidir_PAD[i]),

        .CS(bidir_core2pad_cs[i]),
        .SL(bidir_core2pad_sl[i]),
        .IE(bidir_core2pad_ie[i]),

        .PU(bidir_core2pad_pu[i]),
        .PD(bidir_core2pad_pd[i])
      );
    end
  endgenerate

  // -- Core -------------------------------------------------------------------
  chip_core #(
    .NUM_BIDIR_PADS(NUM_BIDIR_PADS)
  ) u_chip_core (
`ifdef USE_POWER_PINS
    .VDD(VDD),
    .VSS(VSS),
`endif

    .clk  (clk_pad2core),
    .rst_n(rst_n_pad2core),

    .bidir_in (bidir_pad2core),
    .bidir_out(bidir_core2pad),
    .bidir_oe (bidir_core2pad_oe),
    .bidir_cs (bidir_core2pad_cs),
    .bidir_sl (bidir_core2pad_sl),
    .bidir_ie (bidir_core2pad_ie),
    .bidir_pu (bidir_core2pad_pu),
    .bidir_pd (bidir_core2pad_pd)
  );

  // -- Identification and logo macros -----------------------------------------
  (* keep *) gf180mcu_ws_ip__qrcode_id qrcode_id ();
  (* keep *) gf180mcu_ws_ip__shuttle_id shuttle_id ();
  (* keep *) gf180mcu_ws_ip__project_id project_id ();
  (* keep *) gf180mcu_ws_ip__marker marker ();

  (* keep *) gf180mcu_ws_ip__logo wafer_space_logo ();

  (* keep *)
  gf180mcu_gsd__logo gsd_logo ();

endmodule

`default_nettype wire
