SPI_RTL := $(ROOT)/src/spi/spi.sv $(ROOT)/src/sbus/sbus_port.sv $(ROOT)/tb/sbus_drv.sv
WAVES += spi-xfer.json spi-modes.json

build/spi.vcd: spi_tb.sv $(SPI_RTL)
	@mkdir -p build
	$(IV) -DVCD='"$@"' -s spi_tb -o build/spi.vvp $(SPI_RTL) $< && vvp -n build/spi.vvp >/dev/null

spi-modes.json: spi-xfer.json ;
spi-xfer.json: build/spi.vcd gen_spi.py v2w.py
	python3 gen_spi.py
