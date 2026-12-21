# Line Code Atlas: run every coding table through the real line coder and decoder.
# Needs verilator, gcc and python3. About 10 minutes on 2 cores.
#   make          build, run, predict, classify (writes docs/atlas/ and docs/line-code-atlas.md)
#   make check    same runs, but only compare with the committed docs/atlas/summary.json
JOBS ?= $(shell nproc)
B := build
PARTS := $(shell seq 0 $$(( $(JOBS) - 1 )))

all: $(B)/rtl.csv $(B)/pred.csv
	python3 classify.py

check: $(B)/rtl.csv $(B)/pred.csv
	python3 classify.py --check

$(B)/atlas: atlas.cpp lineloop.v ../src/linecoder.v ../src/linedec.v
	mkdir -p $(B)
	verilator --cc --exe --build -O3 -CFLAGS "-O3" -Wall -Wno-fatal --top-module lineloop \
	  lineloop.v ../src/linecoder.v ../src/linedec.v $(CURDIR)/atlas.cpp \
	  -Mdir $(CURDIR)/$(B)/obj -o $(CURDIR)/$(B)/atlas

$(B)/rtl.csv: $(B)/atlas
	for p in $(PARTS); do ./$(B)/atlas 1 4 $$p $(JOBS) > $(B)/rtl.$$p.csv & done; wait
	cat $(B)/rtl.*.csv > $@
	test `wc -l < $@` -eq 139808

$(B)/predict: predict.c
	mkdir -p $(B)
	$(CC) -O3 -Wall -o $@ predict.c

$(B)/pred.csv: $(B)/predict
	./$(B)/predict > $@

clean:
	rm -rf $(B)

.PHONY: all check clean
