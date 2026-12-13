ROOT := $(abspath ../..)
IV := iverilog -g2012 -Wno-sensitivity-entire-vector -Wno-sensitivity-entire-array
WAVES :=
.DEFAULT_GOAL := all

include $(sort $(wildcard *.mk))

.PHONY: all clean
all: $(WAVES)

clean:
	rm -rf build
