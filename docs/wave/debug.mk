DEBUG_WAVES := debug-ir-scan.json debug-dtmcs-scan.json debug-dmi-cdc.json \
               debug-cjtag-act.json debug-oscan1.json debug-halt.json
WAVES += $(DEBUG_WAVES)

DEBUG_JTAG_RTL := $(ROOT)/src/jtag/jtag_tap.sv $(ROOT)/src/debug/dbg_dtm.sv $(ROOT)/src/debug/dbg_dm.sv $(ROOT)/src/debug/dbg_sba.sv

DEBUG_CHIP_RTL := \
  $(addprefix $(ROOT)/src/mbist/, mbist_pkg.sv mbist_icg.sv mbist_clkor.sv mbist_sync.sv mbist_rst_sync.sv mbist_req_sync.sv mbist_clkmux.sv \
    mbist_1500.sv mbist_engine.sv mbist_r1w.sv sram_r1w.sv mbist_r1w_wrap.sv \
    mbist_rom_engine.sv mbist_rom.sv rom_block.sv mbist_rom_wrap.sv) \
  $(addprefix $(ROOT)/src/cjtag/, cjtag_pkg.sv cjtag_icg.sv cjtag_esc.sv cjtag_bridge.sv) \
  $(addprefix $(ROOT)/src/psm/, psm_pkg.sv psm_ram.sv psm_fifo.sv psm_pin_in.sv psm_pin_out.sv \
    psm_in_line.sv psm_fetch.sv psm_sel.sv psm_core.sv psm_regs.sv psm.sv psm_sbus.sv) \
  $(addprefix $(ROOT)/src/, chip_core.sv jtag/jtag_tap.sv debug/dbg_dtm.sv debug/dbg_dm.sv debug/dbg_sba.sv \
    core/proc_wrapper.sv sbus/sbus_master.sv sbus/sbus_xbar.sv sbus/sbus_port.sv \
    psm/psm_mem_bridge.sv psm/psm_mem.sv gpio/gpio.sv gpio/gpio_cell.sv core/boot_rom.sv core/rom_sbus.sv \
    servile/servile_core.v servile/servile.v servile/servile_dbg.sv servile/servile_mux.v \
    servile/servile_arbiter.v servile/servile_rf_mem_if.v servile/serv_top.v \
    servile/serv_state.v servile/serv_decode.v servile/serv_bufreg2.v servile/serv_ctrl.v \
    servile/serv_csr.v timer/timer.sv clic/clic.sv sysctl/sysctl.sv sysctl/coremem.sv \
    gram/gram.sv mailbox/mailbox.sv uart/uart.sv spi/spi.sv i2c/i2c.sv dma/dma.sv) \
  $(addprefix $(ROOT)/ip/serv/rtl/, serv_rf_ram_if.v serv_aligner.v serv_compdec.v serv_immdec.v \
    serv_bufreg.v serv_alu.v serv_rf_if.v serv_mem_if.v) \
  $(ROOT)/ip/R1W8T_Block_512x8/verilog/R1W8T_Block_512x8.v \
  $(ROOT)/ip/R1W8T_Block_128x32/verilog/R1W8T_Block_128x32.v \
  $(ROOT)/ip/R1W8T_Block_128x32_m2/verilog/R1W8T_Block_128x32_m2.v \
  $(ROOT)/ip/R1W8T_Block_128x32_m1/verilog/R1W8T_Block_128x32_m1.v \
  $(ROOT)/ip/ROM_2048x8/verilog/ROM_2048x8.v

build/debug_jtag.vcd: debug_jtag_tb.sv $(DEBUG_JTAG_RTL)
	@mkdir -p build
	$(IV) -DVCD='"$@"' -s debug_jtag_tb -o build/debug_jtag.vvp $(DEBUG_JTAG_RTL) $< && vvp -n build/debug_jtag.vvp >/dev/null

build/debug_chip.vcd: debug_chip_tb.sv $(DEBUG_CHIP_RTL) $(ROOT)/src/core/boot_rom.hex
	@mkdir -p build
	$(IV) -DVCD='"$@"' -DNUM_PROC_CORES=3 -I$(ROOT)/src -s debug_chip_tb -o build/debug_chip.vvp \
	  $(DEBUG_CHIP_RTL) $< && vvp -n build/debug_chip.vvp +ROM_2048x8_hex=$(ROOT)/src/core/boot_rom.hex >/dev/null

$(DEBUG_WAVES): build/debug.stamp

build/debug.stamp: build/debug_jtag.vcd build/debug_chip.vcd gen_debug.py v2w.py
	python3 gen_debug.py
	touch $@
