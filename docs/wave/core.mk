SERV_RTL ?= $(ROOT)/ip/serv/rtl
CORE_RTL := $(ROOT)/src/core/proc_wrapper.sv $(ROOT)/src/clic/clic.sv \
    $(ROOT)/src/sbus/sbus_master.sv $(ROOT)/src/sbus/sbus_xbar.sv $(ROOT)/src/sbus/sbus_port.sv \
    $(addprefix $(ROOT)/src/servile/,servile_core.v servile.v servile_dbg.sv servile_mux.v \
        servile_arbiter.v servile_rf_mem_if.v serv_top.v serv_state.v serv_decode.v \
        serv_bufreg2.v serv_ctrl.v serv_csr.v) \
    $(addprefix $(SERV_RTL)/,serv_rf_ram_if.v serv_aligner.v serv_compdec.v \
        serv_immdec.v serv_bufreg.v serv_alu.v serv_rf_if.v serv_mem_if.v) \
    $(addprefix $(ROOT)/src/mbist/,mbist_pkg.sv mbist_icg.sv mbist_clkor.sv mbist_sync.sv mbist_rst_sync.sv mbist_req_sync.sv mbist_clkmux.sv \
        mbist_1500.sv mbist_engine.sv mbist_r1w.sv sram_r1w.sv mbist_r1w_wrap.sv) \
    $(ROOT)/ip/R1W8T_Block_512x8/verilog/R1W8T_Block_512x8.v
CORE_WAVES := core-load.json core-store.json clic-irq.json clic-claim.json clic-complete.json
WAVES += $(CORE_WAVES)

build/core_prog.hex: core_prog.py
	@mkdir -p build
	python3 core_prog.py

build/core.vcd: core_tb.sv build/core_prog.hex $(CORE_RTL)
	@mkdir -p build
	$(IV) -DVCD='"$@"' -DPROG='"build/core_prog.hex"' -s core_wave_tb -o build/core.vvp \
	    $(CORE_RTL) $< && vvp -n build/core.vvp >/dev/null

core-load.json: build/core.vcd gen_core.py sbus_frame.py v2w.py
	python3 gen_core.py

$(filter-out core-load.json,$(CORE_WAVES)): core-load.json
