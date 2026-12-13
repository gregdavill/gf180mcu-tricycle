// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause
package mbist_pkg;

  /* verilator lint_off UNUSEDPARAM */

  localparam int unsigned             WIR_W        = 3;

  localparam logic        [WIR_W-1:0] WS_BYPASS    = 3'd0;
  localparam logic        [WIR_W-1:0] MB_CTRL      = 3'd1;
  localparam logic        [WIR_W-1:0] MB_STATUS    = 3'd2;
  localparam logic        [WIR_W-1:0] MB_INFO      = 3'd3;

  localparam int unsigned             CTRL_EN      = 0;
  localparam int unsigned             CTRL_START   = 1;
  localparam int unsigned             CTRL_RESUME  = 2;
  localparam int unsigned             CTRL_SOF     = 3;
  localparam int unsigned             CTRL_CHK     = 4;
  localparam int unsigned             CTRL_ALG     = 6;
  localparam int unsigned             CTRL_BGSEL   = 8;
  localparam int unsigned             CTRL_BGCOL   = 11;
  localparam int unsigned             CTRL_BGROW   = 12;
  localparam int unsigned             CTRL_W       = 13;

  localparam logic        [      1:0] ALG_MARCH_CM = 2'd0;
  localparam logic        [      1:0] ALG_MARCH_SS = 2'd1;
  localparam logic        [      1:0] ALG_WRITE    = 2'd2;
  localparam logic        [      1:0] ALG_READ     = 2'd3;

  localparam int unsigned             STAT_FIXED   = 11;

  localparam int unsigned             INFO_W       = 20;

  localparam logic        [WIR_W-1:0] MB_EXP       = 3'd4;

  localparam int unsigned             RCTRL_EN     = 0;
  localparam int unsigned             RCTRL_START  = 1;
  localparam int unsigned             RCTRL_UD     = 2;
  localparam int unsigned             RCTRL_LO     = 3;

  localparam int unsigned             RSTAT_FIXED  = 3;

  /* verilator lint_on UNUSEDPARAM */

endpackage
