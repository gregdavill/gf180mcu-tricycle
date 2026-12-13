// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
package cjtag_pkg;

  localparam int unsigned ESC_DESEL = 4;
  localparam int unsigned ESC_SEL   = 6;
  localparam int unsigned ESC_RST   = 8;

  localparam int unsigned ACT_W = 12;
  localparam logic [ACT_W-1:0] ACT_OSCAN1 = {4'b0000, 4'b1000, 4'b1100};

  localparam logic [1:0] SLOT_TDI = 2'd0;
  localparam logic [1:0] SLOT_TMS = 2'd1;
  localparam logic [1:0] SLOT_TDO = 2'd2;

endpackage
