TIMER_RTL := $(ROOT)/src/timer/timer.sv $(ROOT)/src/sbus/sbus_port.sv
WAVES += timer-pwm.json timer-ring.json timer-capture.json timer-time.json

build/timer.vcd: timer_tb.sv gpio_sbus.svh $(TIMER_RTL)
	@mkdir -p build
	$(IV) -DVCD='"$@"' -s wave_timer -o build/timer.vvp $(TIMER_RTL) $< && vvp -n build/timer.vvp >/dev/null

timer-pwm.json: build/timer.vcd gen_timer.py v2w.py
	python3 gen_timer.py
timer-ring.json timer-capture.json timer-time.json: timer-pwm.json
