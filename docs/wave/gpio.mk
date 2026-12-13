GPIO_RTL := $(ROOT)/src/gpio/gpio.sv $(ROOT)/src/gpio/gpio_cell.sv $(ROOT)/src/sbus/sbus_port.sv
GPIO_WAVES := gpio-write.json gpio-read.json
WAVES += $(GPIO_WAVES)

build/gpio.vcd: gpio_tb.sv gpio_sbus.svh $(GPIO_RTL)
	@mkdir -p build
	$(IV) -DVCD='"$@"' -s wave_gpio -o build/gpio.vvp $(GPIO_RTL) $< && vvp -n build/gpio.vvp >/dev/null

gpio-write.json: build/gpio.vcd gen_gpio.py v2w.py
	python3 gen_gpio.py
gpio-read.json: gpio-write.json
