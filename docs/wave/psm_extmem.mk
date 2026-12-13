.DEFAULT_GOAL := all

EXTMEM_WAVES := extmem-flash-cmd.json extmem-flash-data.json \
	extmem-psram-wr-cmd.json extmem-psram-wr-data.json
WAVES += $(EXTMEM_WAVES)

build/flash.hex: $(ROOT)/fw/psm/flash.s
	@mkdir -p build
	$(PSM_ASM) $< -o $@ >/dev/null

build/extmem_fl.vcd: extmem_tb.sv $(PSM_RTL) build/flash.hex
	$(IV) -DSCEN_FL -DVCD='"$@"' -s extmem_tb -o build/extmem_fl.vvp $(PSM_RTL) $<
	vvp -n build/extmem_fl.vvp > build/extmem_fl.log
	test $$(grep -c '^PASS' build/extmem_fl.log) = 2

build/extmem_wr.vcd: extmem_tb.sv $(PSM_RTL) build/psram.hex
	$(IV) -DVCD='"$@"' -s extmem_tb -o build/extmem_wr.vvp $(PSM_RTL) $<
	vvp -n build/extmem_wr.vvp > build/extmem_wr.log
	test $$(grep -c '^PASS' build/extmem_wr.log) = 2

$(EXTMEM_WAVES) &: gen_extmem.py v2w.py build/extmem_fl.vcd build/extmem_wr.vcd
	python3 gen_extmem.py
