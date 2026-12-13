# 0021. Debug module DMI timing: two-stage request, one-hot flags, registered hart select

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

DMI requests arrive from dbg_dtm in the TCK domain through a synchroniser; req_* are stable while req_tgl != ack_tgl. The DTM waits for the acknowledge, so an extra cycle costs nothing.

## Decision

The request is decoded into one-hot register flags in the cycle after the synchroniser (dmi_req) and acted on and answered one cycle later (d_req): writes are enabled by those flags and the read data is an AND-OR of the registers under them. The req_* signals come from a flop that fans out to the decode and dbg_sba. req_data stays stable until the acknowledge (ack_tgl, at d_req). dbg_sba registers its register values at dmi_req, before that access's side effects, and dbg_dm reads them in the AND-OR at d_req. The selected hart is held as registered one-hot flags (sel_oh, registered with hartsel; sel and sel_oh are 0 if the hart does not exist), so the per-hart inputs go through AND-OR muxes on flops. The selected hart's pc is registered (sel_pc) and used only once the hart has halted and settled (dpc, program buffer checks and relays). A command starts one cycle after a command write or autoexec access so that data0, progbuf and command hold the values just written. While an abstract command runs, hartsel and haltreq/resumereq/ackhavereset/setresethaltreq/clrresethaltreq writes are ignored. Read data: registers not listed read 0 (hartinfo, command, ...); haltreq and the W1 bits of dmcontrol read 0, hasel 0, hartselhi 0.

## Consequences

Moving to a single-stage decode lengthens the path from the synchroniser through decode to the register enables and the read mux. The dbg_sba read data must stay registered at dmi_req.

## Source

src/debug/dbg_dm.sv (dbg_dm; dmi_req, d_req, sel_oh, sel_pc), src/debug/dbg_sba.sv (rdata)
