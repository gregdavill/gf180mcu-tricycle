SBUS_RTL := $(ROOT)/src/sbus/sbus_master.sv $(ROOT)/src/sbus/sbus_xbar.sv $(ROOT)/src/sbus/sbus_port.sv
SBUS_WAVES := sbus-read.json sbus-write.json sbus-write-byte.json sbus-wait.json \
              sbus-err-xbar.json sbus-err-target.json sbus-contend.json
WAVES += $(SBUS_WAVES)

build/sbus.vcd: sbus_tb.sv $(SBUS_RTL)
	@mkdir -p build
	$(IV) -DVCD='"$@"' -s sbus_wave_tb -o build/sbus.vvp $(SBUS_RTL) $< && vvp -n build/sbus.vvp >/dev/null

sbus-read.json: build/sbus.vcd gen_sbus.py sbus_frame.py v2w.py
	python3 gen_sbus.py

$(filter-out sbus-read.json,$(SBUS_WAVES)): sbus-read.json
