.DEFAULT_GOAL := all
PDK_ROOT ?= $(ROOT)/gf180mcu
PDK ?= gf180mcuD
IO_SCL_V := $(PDK_ROOT)/$(PDK)/libs.ref/gf180mcu_as_sc_mcu7t3v3/verilog/gf180mcu_as_sc_mcu7t3v3.v
WAVES += io-ddr.json

build/io.vcd: io_tb.sv $(ROOT)/src/io/io_cell.sv
	@mkdir -p build
	$(IV) -DVCD='"$@"' -s io_tb -o build/io.vvp $(ROOT)/src/io/io_cell.sv $(IO_SCL_V) $< && vvp -n build/io.vvp

io-ddr.json: build/io.vcd gen_io.py v2w.py
	python3 gen_io.py
