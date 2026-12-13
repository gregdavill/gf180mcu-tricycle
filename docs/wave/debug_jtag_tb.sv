`timescale 1ns/1ps
module debug_jtag_tb;
  logic tck = 0, tms = 1, tdi = 0, trst_n = 1;
  logic tdo, tdo_oe;
  logic clk = 0, rst_n = 1;

  logic [4:0] ir;
  logic cap, sh, upd, sel, utdo;

  jtag_tap u_tap (
    .tck, .tms, .tdi, .trst_n, .tdo, .tdo_oe,
    .wrck (), .wrstn (), .select_wir (), .capture_wr (), .shift_wr (), .update_wr (),
    .wsi (), .wso (1'b0), .tck_sel (),
    .user_ir (ir), .user_capture_dr (cap), .user_shift_dr (sh), .user_update_dr (upd),
    .user_sel (sel), .user_tdo (utdo)
  );

  logic        req_tgl, ack_tgl;
  logic [ 6:0] req_addr;
  logic [31:0] req_data, rsp_data;
  logic [ 1:0] req_op;

  dbg_dtm u_dtm (
    .tck, .trst_n, .ir, .capture_dr (cap), .shift_dr (sh), .update_dr (upd),
    .tdi, .tdo (utdo), .selected (sel),
    .req_tgl, .req_addr, .req_data, .req_op, .ack_tgl, .rsp_data
  );

  logic [31:0] hart_pc[1];
  logic [7:0]  cm_rdat[1];
  assign hart_pc[0] = 32'h4000_0000;
  assign cm_rdat[0] = 8'h00;

  dbg_dm #(.NUM_HARTS(1), .MEMSIZE(512)) u_dm (
    .clk, .rst_n,
    .req_tgl, .req_addr, .req_data, .req_op, .ack_tgl, .rsp_data,
    .ndmreset (), .sys_rst_n (1'b1),
    .hart_dbg_rst (), .hart_reset (), .hart_haltreq (), .hart_resumereq (),
    .hart_resethaltreq (), .hart_halted (1'b0), .hart_in_reset (1'b0), .hart_pc,
    .hart_exec (), .hart_x0real (), .inj_rdt (), .hart_inj_beat2 (1'b0),
    .hart_csr_req (), .hart_csr_we (), .hart_csr_addr (), .hart_csr_pos (),
    .hart_csr_wbit (), .hart_csr_rbit (1'b0),
    .cm_req (), .cm_sel (), .cm_we (), .cm_adr (), .cm_wdat (), .cm_rdat
  );

  initial begin #10 clk = 1; forever #10 clk = ~clk; end

  task automatic tick(input logic m, input logic d);
    tms = m; tdi = d; #50; tck = 1; #50; tck = 0;
  endtask

  task automatic shift_ir(input logic [4:0] v);
    tick(1, 0); tick(1, 0); tick(0, 0); tick(0, 0);
    for (int i = 0; i < 5; i++) tick(i == 4, v[i]);
    tick(1, 0); tick(0, 0);
  endtask

  task automatic shift_dr(input logic [40:0] v, input int len);
    tick(1, 0); tick(0, 0); tick(0, 0);
    for (int i = 0; i < len; i++) tick(i == len - 1, v[i]);
    tick(1, 0); tick(0, 0);
  endtask

  function automatic logic [40:0] dmi(input logic [6:0] a, input logic [31:0] d,
                                      input logic [1:0] op);
    return {a, d, op};
  endfunction

  initial begin
    $dumpfile(`VCD);
    $dumpvars(0, debug_jtag_tb);
    #5 rst_n = 0; trst_n = 0;
    #95 rst_n = 1;
    #100 trst_n = 1;
    repeat (5) tick(1, 0);
    tick(0, 0);
    shift_ir(5'h10);
    shift_dr(0, 32);
    shift_ir(5'h11);
    shift_dr(dmi(7'h10, 32'h1, 2'd2), 41);
    repeat (2) tick(0, 0);
    shift_dr(dmi(7'h11, 32'h0, 2'd1), 41);
    repeat (2) tick(0, 0);
    shift_dr(dmi(7'h00, 32'h0, 2'd0), 41);
    repeat (2) tick(0, 0);
    $finish;
  end
endmodule
