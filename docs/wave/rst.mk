PDK_ROOT ?= $(ROOT)/gf180mcu
PDK ?= gf180mcuD
SERV_RTL ?= $(ROOT)/ip/serv/rtl
RST_SRC := $(addprefix $(ROOT)/,src/chip_core.sv src/io/io_cell.sv \
    $(addprefix src/mbist/,mbist_pkg.sv mbist_icg.sv mbist_clkor.sv mbist_sync.sv mbist_rst_sync.sv mbist_req_sync.sv mbist_clkmux.sv mbist_1500.sv \
        mbist_engine.sv mbist_r1w.sv sram_r1w.sv mbist_r1w_wrap.sv mbist_rom_engine.sv mbist_rom.sv \
        rom_block.sv mbist_rom_wrap.sv) \
    $(addprefix src/cjtag/,cjtag_pkg.sv cjtag_icg.sv cjtag_esc.sv cjtag_bridge.sv) \
    $(addprefix src/psm/,psm_pkg.sv psm_ram.sv psm_fifo.sv psm_pin_in.sv psm_pin_out.sv \
        psm_in_line.sv psm_fetch.sv psm_sel.sv psm_core.sv psm_regs.sv psm.sv psm_sbus.sv) \
    src/jtag/jtag_tap.sv src/debug/dbg_dtm.sv src/debug/dbg_dm.sv src/debug/dbg_sba.sv src/core/proc_wrapper.sv \
    src/sbus/sbus_master.sv src/sbus/sbus_xbar.sv src/sbus/sbus_port.sv \
    src/psm/psm_mem_bridge.sv src/psm/psm_mem.sv src/gpio/gpio.sv src/gpio/gpio_cell.sv \
    $(addprefix src/servile/,servile_core.v servile.v servile_dbg.sv servile_mux.v \
        servile_arbiter.v servile_rf_mem_if.v serv_top.v serv_state.v serv_decode.v \
        serv_bufreg2.v serv_ctrl.v serv_csr.v) \
    src/core/boot_rom.sv src/core/rom_sbus.sv src/timer/timer.sv src/clic/clic.sv \
    src/sysctl/sysctl.sv src/sysctl/coremem.sv src/gram/gram.sv src/mailbox/mailbox.sv \
    src/uart/uart.sv src/spi/spi.sv src/i2c/i2c.sv src/dma/dma.sv \
    ip/R1W8T_Block_512x8/verilog/R1W8T_Block_512x8.v \
    ip/R1W8T_Block_128x32/verilog/R1W8T_Block_128x32.v \
    ip/R1W8T_Block_128x32_m2/verilog/R1W8T_Block_128x32_m2.v \
    ip/R1W8T_Block_128x32_m1/verilog/R1W8T_Block_128x32_m1.v \
    ip/ROM_2048x8/verilog/ROM_2048x8.v) \
    $(addprefix $(SERV_RTL)/,serv_rf_ram_if.v serv_aligner.v serv_compdec.v \
        serv_immdec.v serv_bufreg.v serv_alu.v serv_rf_if.v serv_mem_if.v) \
    $(PDK_ROOT)/$(PDK)/libs.ref/gf180mcu_as_sc_mcu7t3v3/verilog/gf180mcu_as_sc_mcu7t3v3.v
RST_WAVES := rst-seq.json
WAVES += $(RST_WAVES)

build/rst.vcd: rst_tb.sv $(RST_SRC)
	@mkdir -p build
	$(IV) -DVCD='"$@"' -DFUNCTIONAL -s rst_wave_tb -o build/rst.vvp $(RST_SRC) $< \
	    && vvp -n build/rst.vvp +ROM_2048x8_hex=$(ROOT)/src/core/boot_rom.hex >/dev/null

rst-seq.json: build/rst.vcd gen_rst.py v2w.py
	python3 gen_rst.py
