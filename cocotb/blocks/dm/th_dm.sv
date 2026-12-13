// SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
// SPDX-License-Identifier: BSD-3-Clause

`default_nettype none

module th_dm #(
  parameter int unsigned NUM_HARTS = 3,
  parameter int unsigned MEMSIZE   = 512
) (
  input  wire                        clk,
  input  wire                        rst_n,
  input  wire                        req_tgl,
  input  wire  [                6:0] req_addr,
  input  wire  [               31:0] req_data,
  input  wire  [                1:0] req_op,
  output logic                       ack_tgl,
  output logic [               31:0] rsp_data,
  output logic                       ndmreset,
  input  wire                        sys_rst_n,
  output logic                       hart_dbg_rst,
  output logic [      NUM_HARTS-1:0] hart_reset,
  output logic [      NUM_HARTS-1:0] hart_haltreq,
  output logic [      NUM_HARTS-1:0] hart_resumereq,
  output logic [      NUM_HARTS-1:0] hart_resethaltreq,
  input  wire  [      NUM_HARTS-1:0] hart_halted,
  input  wire  [      NUM_HARTS-1:0] hart_in_reset,
  input  wire  [               31:0] hart_pc_0,
  input  wire  [               31:0] hart_pc_1,
  input  wire  [               31:0] hart_pc_2,
  output logic [      NUM_HARTS-1:0] hart_exec,
  output logic [      NUM_HARTS-1:0] hart_x0real,
  output logic [               31:0] inj_rdt,
  input  wire  [      NUM_HARTS-1:0] hart_inj_beat2,
  output logic [      NUM_HARTS-1:0] hart_csr_req,
  output logic                       hart_csr_we,
  output logic [                3:0] hart_csr_addr,
  output logic [                4:0] hart_csr_pos,
  output logic                       hart_csr_wbit,
  input  wire  [      NUM_HARTS-1:0] hart_csr_rbit,
  output logic                       cm_req,
  output logic [      NUM_HARTS-1:0] cm_sel,
  output logic                       cm_we,
  output logic [$clog2(MEMSIZE)-1:0] cm_adr,
  output logic [                7:0] cm_wdat,
  input  wire  [                7:0] cm_rdat_0,
  input  wire  [                7:0] cm_rdat_1,
  input  wire  [                7:0] cm_rdat_2,
  output logic                       m_req,
  output logic [                3:0] m_idx,
  output logic                       m_mem,
  input  wire                        m_gnt,
  input  wire                        m_err,
  output logic                       reg_tx_vld,
  output logic                       reg_tx,
  input  wire                        reg_rx_vld,
  input  wire                        reg_rx,
  output logic                       mem_tx_vld,
  output logic                       mem_tx,
  input  wire                        mem_rx_vld,
  input  wire                        mem_rx
);

  logic [31:0] hart_pc[NUM_HARTS];
  logic [7:0] cm_rdat[NUM_HARTS];
  logic m_tx_vld, m_tx, m_rx_vld, m_rx;

  assign hart_pc[0] = hart_pc_0;
  assign hart_pc[1] = hart_pc_1;
  assign hart_pc[2] = hart_pc_2;
  assign cm_rdat[0] = cm_rdat_0;
  assign cm_rdat[1] = cm_rdat_1;
  assign cm_rdat[2] = cm_rdat_2;

  assign reg_tx_vld = m_tx_vld && !m_mem;
  assign reg_tx     = m_tx && !m_mem;
  assign mem_tx_vld = m_tx_vld && m_mem;
  assign mem_tx     = m_tx && m_mem;
  assign m_rx_vld   = m_mem ? mem_rx_vld : reg_rx_vld;
  assign m_rx       = m_mem ? mem_rx : reg_rx;

  dbg_dm #(
    .NUM_HARTS(NUM_HARTS),
    .MEMSIZE  (MEMSIZE)
  ) u_dut (
    .clk              (clk),
    .rst_n            (rst_n),
    .req_tgl          (req_tgl),
    .req_addr         (req_addr),
    .req_data         (req_data),
    .req_op           (req_op),
    .ack_tgl          (ack_tgl),
    .rsp_data         (rsp_data),
    .ndmreset         (ndmreset),
    .sys_rst_n        (sys_rst_n),
    .hart_dbg_rst     (hart_dbg_rst),
    .hart_reset       (hart_reset),
    .hart_haltreq     (hart_haltreq),
    .hart_resumereq   (hart_resumereq),
    .hart_resethaltreq(hart_resethaltreq),
    .hart_halted      (hart_halted),
    .hart_in_reset    (hart_in_reset),
    .hart_pc          (hart_pc),
    .hart_exec        (hart_exec),
    .hart_x0real      (hart_x0real),
    .inj_rdt          (inj_rdt),
    .hart_inj_beat2   (hart_inj_beat2),
    .hart_csr_req     (hart_csr_req),
    .hart_csr_we      (hart_csr_we),
    .hart_csr_addr    (hart_csr_addr),
    .hart_csr_pos     (hart_csr_pos),
    .hart_csr_wbit    (hart_csr_wbit),
    .hart_csr_rbit    (hart_csr_rbit),
    .cm_req           (cm_req),
    .cm_sel           (cm_sel),
    .cm_we            (cm_we),
    .cm_adr           (cm_adr),
    .cm_wdat          (cm_wdat),
    .cm_rdat          (cm_rdat),
    .sb_req           (m_req),
    .sb_idx           (m_idx),
    .sb_mem           (m_mem),
    .sb_gnt           (m_gnt),
    .sb_err           (m_err),
    .sb_tx_vld        (m_tx_vld),
    .sb_tx            (m_tx),
    .sb_rx_vld        (m_rx_vld),
    .sb_rx            (m_rx)
  );

endmodule

`default_nettype wire
