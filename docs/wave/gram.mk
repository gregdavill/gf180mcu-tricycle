GRAM_RTL := $(ROOT)/src/gram/gram.sv $(ROOT)/src/sbus/sbus_port.sv \
	$(addprefix $(ROOT)/src/mbist/,mbist_pkg.sv mbist_icg.sv mbist_clkor.sv mbist_sync.sv mbist_rst_sync.sv mbist_req_sync.sv \
	  mbist_clkmux.sv mbist_engine.sv mbist_1500.sv mbist_r1w.sv sram_r1w.sv mbist_r1w_wrap.sv) \
	$(ROOT)/ip/R1W8T_Block_512x8/verilog/R1W8T_Block_512x8.v
WAVES += gram-write.json gram-read.json

build/gram.vcd: gram_tb.sv $(GRAM_RTL)
	@mkdir -p build
	$(IV) -DVCD='"$@"' -s gram_tb -o build/gram.vvp $(GRAM_RTL) $< && vvp -n build/gram.vvp >/dev/null

gram-write.json: build/gram.vcd gen_gram.py v2w.py
	python3 gen_gram.py

gram-read.json: gram-write.json
