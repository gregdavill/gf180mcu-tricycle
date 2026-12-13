DMA_RTL := $(ROOT)/src/dma/dma.sv $(ROOT)/src/sbus/sbus_xbar.sv \
	$(ROOT)/src/gram/gram.sv $(ROOT)/src/sbus/sbus_port.sv \
	$(addprefix $(ROOT)/src/mbist/,mbist_pkg.sv mbist_icg.sv mbist_clkor.sv mbist_sync.sv mbist_rst_sync.sv mbist_req_sync.sv \
	  mbist_clkmux.sv mbist_engine.sv mbist_1500.sv mbist_r1w.sv sram_r1w.sv mbist_r1w_wrap.sv) \
	$(ROOT)/ip/R1W8T_Block_512x8/verilog/R1W8T_Block_512x8.v
WAVES += dma-read.json dma-turn.json dma-write.json

build/dma.vcd: dma_tb.sv $(DMA_RTL)
	@mkdir -p build
	$(IV) -DVCD='"$@"' -s dma_tb -o build/dma.vvp $(DMA_RTL) $< && vvp -n build/dma.vvp >/dev/null

dma-read.json: build/dma.vcd gen_dma.py v2w.py
	python3 gen_dma.py

dma-turn.json dma-write.json: dma-read.json
