SYSCTL_RTL := $(ROOT)/src/sysctl/sysctl.sv $(ROOT)/src/sysctl/coremem.sv $(ROOT)/src/sbus/sbus_port.sv
WAVES += sysctl-run.json coremem-write.json coremem-read.json wdt-kick.json wdt-expire.json

build/sysctl.vcd: sysctl_tb.sv gpio_sbus.svh $(SYSCTL_RTL)
	@mkdir -p build
	$(IV) -DVCD='"$@"' -s wave_sysctl -o build/sysctl.vvp $(SYSCTL_RTL) $< && vvp -n build/sysctl.vvp >/dev/null

sysctl-run.json: build/sysctl.vcd gen_sysctl.py v2w.py
	python3 gen_sysctl.py
coremem-write.json coremem-read.json wdt-kick.json wdt-expire.json: sysctl-run.json
