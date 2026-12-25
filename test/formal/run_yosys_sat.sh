#!/bin/sh
# Equivalent SAT/assert check when SymbiYosys is not installed.
set -e
cd "$(dirname "$0")"
yosys -q -p '
read_verilog -formal ../../src/io_mux.v pinmode_od.v
hierarchy -top pinmode_od_formal
proc; flatten; opt
async2sync
sat -verify -prove-asserts -tempinduct -seq 2
'
yosys -q -p '
read_verilog -formal ../../src/fifo.v fifo_err.v
hierarchy -top fifo_err_formal
proc; flatten; opt
async2sync
sat -verify -prove-asserts -tempinduct -seq 8 -maxsteps 20
'
echo "Yosys SAT asserts held"
