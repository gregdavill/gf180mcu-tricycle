MBOX_RTL := $(ROOT)/src/mailbox/mailbox.sv $(ROOT)/src/sbus/sbus_port.sv
WAVES += mailbox-doorbell.json mailbox-sem.json

build/mailbox.vcd: mailbox_tb.sv $(MBOX_RTL)
	@mkdir -p build
	$(IV) -DVCD='"$@"' -s mailbox_tb -o build/mailbox.vvp $(MBOX_RTL) $< && vvp -n build/mailbox.vvp >/dev/null

mailbox-doorbell.json: build/mailbox.vcd gen_mailbox.py v2w.py
	python3 gen_mailbox.py

mailbox-sem.json: mailbox-doorbell.json
