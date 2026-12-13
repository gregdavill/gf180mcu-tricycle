.DEFAULT_GOAL := all

PSM_RTL := $(ROOT)/src/psm/psm_pkg.sv \
	$(filter-out %/psm_pkg.sv %/psm_mem.sv %/psm_mem_bridge.sv,$(wildcard $(ROOT)/src/psm/*.sv)) \
	$(ROOT)/src/sbus/sbus_port.sv $(ROOT)/src/psm/psm_mem_bridge.sv $(ROOT)/src/psm/psm_mem.sv \
	$(addprefix $(ROOT)/src/mbist/,mbist_pkg.sv mbist_icg.sv mbist_clkor.sv mbist_sync.sv mbist_rst_sync.sv mbist_req_sync.sv mbist_clkmux.sv \
	  mbist_engine.sv mbist_1500.sv mbist_r1w.sv mbist_r1w_wrap.sv sram_r1w.sv) \
	$(ROOT)/ip/R1W8T_Block_128x32_m1/verilog/R1W8T_Block_128x32_m1.v \
	$(ROOT)/ip/R1W8T_Block_128x32_m2/verilog/R1W8T_Block_128x32_m2.v \
	$(ROOT)/tb/sbus_drv.sv
PSM_ASM := PYTHONPATH=$(ROOT)/src/psm/tools python3 -m psm.asm

PSM_WAVES := psm-exec.json psm-br-read.json psm-br-data.json psm-br-seq.json
WAVES += $(PSM_WAVES)

build/psm_demo.hex: psm_demo.s
	@mkdir -p build
	$(PSM_ASM) $< -o $@ >/dev/null

build/psram.hex: $(ROOT)/fw/psm/psram.s
	@mkdir -p build
	$(PSM_ASM) $< -o $@ >/dev/null

build/psm.vcd: psm_tb.sv $(PSM_RTL) build/psm_demo.hex
	$(IV) -DVCD='"$@"' -s psm_tb -o build/psm.vvp $(PSM_RTL) $<
	vvp -n build/psm.vvp > build/psm.log
	grep -q '^PASS' build/psm.log

build/psm_br.vcd: psm_tb.sv $(PSM_RTL) build/psram.hex
	$(IV) -DSCEN_BR -DVCD='"$@"' -s psm_tb -o build/psm_br.vvp $(PSM_RTL) $<
	vvp -n build/psm_br.vvp > build/psm_br.log
	test $$(grep -c '^PASS' build/psm_br.log) = 2

$(PSM_WAVES) &: gen_psm.py v2w.py build/psm.vcd build/psm_br.vcd
	python3 gen_psm.py
