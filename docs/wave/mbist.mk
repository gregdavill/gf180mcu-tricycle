MBIST_RTL := $(addprefix $(ROOT)/src/mbist/,mbist_pkg.sv mbist_icg.sv mbist_clkor.sv mbist_sync.sv mbist_rst_sync.sv mbist_req_sync.sv \
               mbist_clkmux.sv mbist_engine.sv mbist_1500.sv mbist_r1w.sv sram_r1w.sv \
               mbist_r1w_wrap.sv mbist_rom_engine.sv mbist_rom.sv rom_block.sv mbist_rom_wrap.sv) \
             $(ROOT)/src/jtag/jtag_tap.sv \
             $(ROOT)/ip/R1W8T_Block_512x8/verilog/R1W8T_Block_512x8.v \
             $(ROOT)/ip/R1W8T_Block_128x32_m1/verilog/R1W8T_Block_128x32_m1.v \
             $(ROOT)/ip/R1W8T_Block_128x32_m2/verilog/R1W8T_Block_128x32_m2.v \
             $(ROOT)/ip/ROM_2048x8/verilog/ROM_2048x8.v
MBIST_HEX := $(ROOT)/src/core/boot_rom.hex
.DEFAULT_GOAL := all
MBIST_JSON := $(addsuffix .json,$(addprefix mbist-,jtag-ir jtag-entry jtag-ctrl start-cdc jtag-poll \
                jtag-status exit-en exit-tlr engine-ops rom-engine))
WAVES += $(MBIST_JSON)

build/mbist-%.vcd: mbist_tb.sv $(MBIST_RTL) $(MBIST_HEX)
	@mkdir -p build
	$(IV) -DROM_HEX='"$(MBIST_HEX)"' -DVCD='"$@"' \
	  $(if $(filter sof,$*),-DSCEN_SOF) $(if $(filter tlr,$*),-DSCEN_TLR) \
	  -s mbist_tb -o build/mbist-$*.vvp $(MBIST_RTL) $< && vvp -n build/mbist-$*.vvp | tee build/mbist-$*.log

$(MBIST_JSON): build/mbist.stamp
build/mbist.stamp: build/mbist-main.vcd build/mbist-sof.vcd build/mbist-tlr.vcd gen_mbist.py v2w.py
	python3 gen_mbist.py
	touch $@
