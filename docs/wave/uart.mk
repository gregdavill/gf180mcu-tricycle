UART_RTL := $(ROOT)/src/uart/uart.sv $(ROOT)/src/sbus/sbus_port.sv $(ROOT)/tb/sbus_drv.sv
WAVES += uart-tx.json uart-rx.json

build/uart.vcd: uart_tb.sv $(UART_RTL)
	@mkdir -p build
	$(IV) -DVCD='"$@"' -s uart_tb -o build/uart.vvp $(UART_RTL) $< && vvp -n build/uart.vvp >/dev/null

uart-rx.json: uart-tx.json ;
uart-tx.json: build/uart.vcd gen_uart.py v2w.py
	python3 gen_uart.py
