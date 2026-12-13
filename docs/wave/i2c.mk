I2C_RTL := $(ROOT)/src/i2c/i2c.sv $(ROOT)/src/sbus/sbus_port.sv $(ROOT)/tb/sbus_drv.sv
WAVES += i2c-start.json i2c-stretch.json i2c-rstart.json i2c-stop.json

build/i2c.vcd: i2c_tb.sv $(I2C_RTL)
	@mkdir -p build
	$(IV) -DVCD='"$@"' -s i2c_tb -o build/i2c.vvp $(I2C_RTL) $< && vvp -n build/i2c.vvp >/dev/null

i2c-stretch.json i2c-rstart.json i2c-stop.json: i2c-start.json ;
i2c-start.json: build/i2c.vcd gen_i2c.py v2w.py
	python3 gen_i2c.py
