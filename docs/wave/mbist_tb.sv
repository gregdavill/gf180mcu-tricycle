`timescale 1ns/1ps
module mbist_tb;
  localparam int N = 14;
  localparam logic [4:0] MBIST_WIR = 5'b01000, MBIST_WDR = 5'b01001;
  localparam logic [2:0] WS_BYPASS = 3'd0, MB_CTRL = 3'd1, MB_STATUS = 3'd2;

  logic tck = 0, tms = 1, tdi = 0, trst_n = 1, tdo, tdo_oe;
  logic wrck, wrstn, swir, cap, sh, upd, tck_sel;
  logic clk = 0;
  logic flt = 0;
  logic ws [N+1];

  jtag_tap u_tap (
    .tck, .tms, .tdi, .trst_n, .tdo, .tdo_oe, .wrck, .wrstn,
    .select_wir (swir), .capture_wr (cap), .shift_wr (sh), .update_wr (upd),
    .wsi (ws[0]), .wso (ws[N]), .tck_sel,
    .user_ir (), .user_capture_dr (), .user_shift_dr (), .user_update_dr (),
    .user_sel (1'b0), .user_tdo (1'b0)
  );

  logic       c0_ce1, c0_clk2, c0_ce2, c0_mm;
  logic [0:0] c0_we1;
  logic [8:0] c0_a1, c0_a2;
  logic [7:0] c0_d1, c0_q1, c0_q2;

  mbist_r1w #(.DEPTH(512), .WIDTH(8), .ROW_LSB(2), .INST_ID(0), .P2_CLK_MUX(1'b0)) u_c0 (
    .wrck, .wrstn, .select_wir (swir), .capture_wr (cap), .shift_wr (sh),
    .update_wr (upd), .wsi (ws[0]), .wso (ws[1]),
    .clk, .f_ce1 (1'b0), .f_a1 ('0), .f_d1 ('0), .f_we1 ('0), .f_q1 (),
    .f_clk2 (1'b0), .f_rst2_n (1'b0), .f_ce2 (1'b0), .f_a2 ('0), .f_q2 (),
    .mbist_mode (c0_mm),
    .s_ce1 (c0_ce1), .s_a1 (c0_a1), .s_d1 (c0_d1), .s_we1 (c0_we1), .s_q1 (c0_q1),
    .s_clk2 (c0_clk2), .s_ce2 (c0_ce2), .s_a2 (c0_a2), .s_q2 (c0_q2)
  );

  R1W8T_Block_512x8 u_c0_mem (
    .a1 (c0_a1), .d1 (c0_d1), .we1 (c0_we1), .ce1 (c0_ce1), .clk1 (clk), .q1 (c0_q1),
    .a2 (c0_a2), .ce2 (c0_ce2), .clk2 (c0_clk2), .q2 (c0_q2)
  );

  always @(posedge clk) if (flt) #1 u_c0_mem.mem[1][0] = 1'b1;

  for (genvar i = 1; i < 3; i++) begin : g_core
    mbist_r1w_wrap #(.DEPTH(512), .WIDTH(8), .INST_ID(i), .P2_CLK_MUX(1'b0)) u (
      .wrck, .wrstn, .select_wir (swir), .capture_wr (cap), .shift_wr (sh),
      .update_wr (upd), .wsi (ws[i]), .wso (ws[i+1]),
      .clk, .f_ce1 (1'b0), .f_a1 ('0), .f_d1 ('0), .f_we1 ('0), .f_q1 (),
      .f_clk2 (1'b0), .f_rst2_n (1'b0), .f_ce2 (1'b0), .f_a2 ('0), .f_q2 (),
      .mbist_mode ()
    );
  end

  logic rom_mm;
  mbist_rom_wrap #(.DEPTH(2048), .WIDTH(8), .INST_ID(3), .INIT_FILE(`ROM_HEX),
                   .EXP_SIG(32'hda4cf1b3)) u_rom (
    .wrck, .wrstn, .select_wir (swir), .capture_wr (cap), .shift_wr (sh),
    .update_wr (upd), .wsi (ws[3]), .wso (ws[4]),
    .clk, .f_ce (1'b0), .f_a ('0), .f_q (), .mbist_mode (rom_mm)
  );

  for (genvar i = 4; i < 10; i++) begin : g_psm
    localparam int unsigned CM = ((i - 4) % 3 == 0) ? 2 : 1;
    mbist_r1w_wrap #(.DEPTH(128), .WIDTH(32), .ROW_LSB($clog2(CM)), .INST_ID(i),
                     .COLMUX(CM), .P2_CLK_MUX(1'b0)) u (
      .wrck, .wrstn, .select_wir (swir), .capture_wr (cap), .shift_wr (sh),
      .update_wr (upd), .wsi (ws[i]), .wso (ws[i+1]),
      .clk, .f_ce1 (1'b0), .f_a1 ('0), .f_d1 ('0), .f_we1 ('0), .f_q1 (),
      .f_clk2 (1'b0), .f_rst2_n (1'b0), .f_ce2 (1'b0), .f_a2 ('0), .f_q2 (),
      .mbist_mode ()
    );
  end

  for (genvar i = 10; i < 14; i++) begin : g_gram
    mbist_r1w_wrap #(.DEPTH(512), .WIDTH(8), .INST_ID(i), .P2_CLK_MUX(1'b0)) u (
      .wrck, .wrstn, .select_wir (swir), .capture_wr (cap), .shift_wr (sh),
      .update_wr (upd), .wsi (ws[i]), .wso (ws[i+1]),
      .clk, .f_ce1 (1'b0), .f_a1 ('0), .f_d1 ('0), .f_we1 ('0), .f_q1 (),
      .f_clk2 (1'b0), .f_rst2_n (1'b0), .f_ce2 (1'b0), .f_a2 ('0), .f_q2 (),
      .mbist_mode ()
    );
  end

  wire [15:0] rom_sig_lo = u_rom.u_bist.u_eng.sig[15:0];

  initial begin #5 clk = 1; forever #10 clk = ~clk; end

  logic [1023:0] tdo_v;
  int ticks = 0;
  logic tdo_s;
  task automatic tick(input logic m, input logic d);
    tms = m; tdi = d; #30; tdo_s = tdo; tck = 1; #30; tck = 0; ticks++;
  endtask

  task automatic shift_ir(input logic [4:0] v);
    tick(1, 0); tick(1, 0); tick(0, 0); tick(0, 0);
    for (int i = 0; i < 5; i++) tick(i == 4, v[i]);
    tick(1, 0); tick(0, 0);
  endtask

  task automatic shift_dr(input logic [1023:0] v, input int len);
    tick(1, 0); tick(0, 0); tick(0, 0);
    for (int i = 0; i < len; i++) begin
      tick(i == len - 1, v[i]);
      tdo_v[i] = tdo_s;
    end
    tick(1, 0); tick(0, 0);
  endtask

  int len [N];
  int off [N];
  int total;
  logic [63:0] val [N];
  typedef logic [N-1:0][2:0] wir_t;
  wir_t wir;

  function automatic int reglen(int p, logic [2:0] w);
    if (w == MB_CTRL)   return (p == 3) ? 25 : 13;
    if (w == MB_STATUS) return (p == 3) ? 35 : (p >= 4 && p < 10) ? 50 : 28;
    if (w == 3'd3)      return 20;
    if (w == 3'd4 && p == 3) return 32;
    return 1;
  endfunction

  task automatic layout(input bit wir_scan);
    logic [3*N-1:0] wf;
    wf = wir;
    total = 0;
    for (int p = N - 1; p >= 0; p--) begin
      len[p] = wir_scan ? 3 : reglen(p, (wf >> 3*p) & 3'h7);
      off[p] = total;
      total += len[p];
    end
  endtask

  task automatic scan(input bit wir_scan);
    logic [1023:0] v;
    logic [3*N-1:0] wf;
    wf = wir;
    layout(wir_scan);
    v = '0;
    for (int p = 0; p < N; p++)
      for (int b = 0; b < len[p]; b++) v[off[p] + b] = wir_scan ? wf[3*p + b] : val[p][b];
    shift_dr(v, total);
    for (int p = 0; p < N; p++) begin
      val[p] = '0;
      for (int b = 0; b < len[p]; b++) val[p][b] = tdo_v[off[p] + b];
    end
  endtask

  task automatic wir_scan(input wir_t w);
    wir = w;
    shift_ir(MBIST_WIR);
    scan(1);
    $display("WIR scan, %0d bits", total);
  endtask

  bit all_ready;
  task automatic poll(input wir_t w);
    logic [3*N-1:0] wf;
    shift_ir(MBIST_WIR);
    wir = w;
    scan(1);
    all_ready = 1;
    wf = w;
    for (int p = 0; p < N; p++) begin
      if (val[p][1:0] != 2'b01) $display("ERROR: WIR capture %0d = %b", p, val[p][2:0]);
      if (((wf >> 3*p) & 3'h7) != WS_BYPASS && !val[p][2]) all_ready = 0;
    end
  endtask

  int unsigned cyc = 0;
  always @(posedge clk) cyc++;
  int unsigned t_start [N], t_done [N];
  always @(posedge clk) begin
    if (u_c0.start) t_start[0] = cyc;
    if (u_c0.done && !t_done[0]) t_done[0] = cyc;
    if (u_rom.u_bist.start) t_start[3] = cyc;
    if (u_rom.u_bist.done && !t_done[3]) t_done[3] = cyc;
    if (g_psm[4].u.u_mbist.start) t_start[4] = cyc;
    if (g_psm[4].u.u_mbist.done && !t_done[4]) t_done[4] = cyc;
    if (g_psm[5].u.u_mbist.start) t_start[5] = cyc;
    if (g_psm[5].u.u_mbist.done && !t_done[5]) t_done[5] = cyc;
    if (g_gram[13].u.u_mbist.start) t_start[13] = cyc;
    if (g_gram[13].u.u_mbist.done && !t_done[13]) t_done[13] = cyc;
  end

  wir_t w_ctrl, w_stat, w_sel, w_selstat;
  int t_tck;

  initial begin
    $dumpfile(`VCD);
    $dumpvars(1, mbist_tb);
    $dumpvars(1, u_tap);
    $dumpvars(1, u_c0, u_c0.u_eng, u_c0.u_wsp, u_c0.u_start, u_c0_mem);
    $dumpvars(1, u_rom.u_bist, u_rom.u_bist.u_eng, u_rom.u_bist.u_wsp);
    $dumpvars(1, g_gram[13].u.u_mbist, g_gram[13].u.u_mbist.u_eng,
              g_gram[13].u.u_mbist.u_wsp, g_gram[13].u.u_mbist.u_start);
    for (int p = 0; p < N; p++) begin
      w_ctrl[p] = MB_CTRL; w_stat[p] = MB_STATUS;
      w_sel[p] = (p == 0 || p == 3) ? MB_CTRL : WS_BYPASS;
      w_selstat[p] = (p == 0 || p == 3) ? MB_STATUS : WS_BYPASS;
    end
    #5 trst_n = 0;
    #60 trst_n = 1;
    repeat (5) tick(1, 0);
    tick(0, 0);
`ifdef SCEN_TLR
    wir_scan(w_ctrl);
    for (int p = 0; p < N; p++) val[p] = (p == 3) ? 64'h01FF_C007 : 64'h033;
    shift_ir(MBIST_WDR);  scan(0);
    repeat (8) tick(0, 0);
    repeat (5) tick(1, 0);
    repeat (3) tick(0, 0);
`elsif SCEN_SOF
    flt = 1;
    wir_scan(w_sel);
    for (int p = 0; p < N; p++) val[p] = '0;
    val[0] = 64'h03B;
    val[3] = {11'd5, 11'd2, 1'b1, 2'b11};
    shift_ir(MBIST_WDR);  scan(0);
    $display("MB_CTRL scan (2 selected), %0d bits", total);
    repeat (220) tick(0, 0);
    poll(w_selstat);
    shift_ir(MBIST_WDR);  scan(0);
    $display("core 0: %0s DONE %0d BUSY %0d FAIL %0d HALTED %0d ELEM %0d OP %0d ADDR %0d FAIL_BITS %02h",
             all_ready ? "ready" : "not ready", val[0][0], val[0][1], val[0][2], val[0][3],
             val[0][7:5], val[0][10:8], val[0][19:11], val[0][27:20]);
    $display("ROM LO=2 HI=5 UD=1: DONE %0d FAIL %0d SIG %08h, %0d cycles from start to DONE",
             val[3][0], val[3][2], val[3][34:3], t_done[3] - t_start[3]);
`else
    wir_scan(w_ctrl);
    tick(0, 0);
    for (int p = 0; p < N; p++) val[p] = (p == 3) ? 64'h01FF_C007 : 64'h033;
    shift_ir(MBIST_WDR);  scan(0);
    $display("MB_CTRL scan (all), %0d bits", total);
    t_tck = ticks;
    poll(w_stat);
    $display("first poll: all ready = %0d", all_ready);
    $dumpoff;
    do begin
      repeat (200) tick(0, 0);
      poll(w_ctrl);
    end while (!all_ready);
    $dumpon;
    repeat (2) tick(0, 0);
    poll(w_stat);
    $display("ready after %0d TCK cycles from the MB_CTRL scan", ticks - t_tck);
    shift_ir(MBIST_WDR);  scan(0);
    $display("MB_STATUS scan (all), %0d bits", total);
    for (int p = 0; p < N; p++)
      if (p == 3)
        $display("pos %2d ROM : DONE %0d BUSY %0d FAIL %0d SIG %08h", p,
                 val[p][0], val[p][1], val[p][2], val[p][34:3]);
      else
        $display("pos %2d SRAM: DONE %0d BUSY %0d FAIL %0d HALTED %0d CLK_READY %0d ELEM %0d OP %0d ADDR %0d FB %0h",
                 p, val[p][0], val[p][1], val[p][2], val[p][3], val[p][4], val[p][7:5],
                 val[p][10:8], (p >= 4 && p < 10) ? val[p][17:11] : val[p][19:11],
                 (p >= 4 && p < 10) ? val[p][49:18] : val[p][27:20]);
    foreach (t_done[p])
      if (t_done[p]) $display("pos %2d: %0d clk cycles from start to DONE", p, t_done[p] - t_start[p]);
    wir_scan(w_ctrl);
    for (int p = 0; p < N; p++) val[p] = (p == 3) ? 64'h01FF_C004 : 64'h030;
    shift_ir(MBIST_WDR);  scan(0);
    repeat (4) tick(0, 0);
`endif
    $finish;
  end
endmodule
