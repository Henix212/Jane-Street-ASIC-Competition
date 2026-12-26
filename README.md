# LUMEN-4

Jane Street / Tiny Tapeout ASIC entry. IHP 130nm CMOS5L, 8x4 tiles. Top: `tt_um_Henix212_lumen`. Clock target: 50 MHz on the current RTL; SPEC rev 1.0 locks 60 MHz.

A 32-word sequencer runs reloaded 16-bit microcode. UART, SPI, I2C, and custom pin timing are IMEM images. Changing protocol means halt, reload, run.

## Quickstart

```
pip install -r test/requirements.txt
PYTHONPATH=. pytest -q test/python
cd test && make
```

Requires `iverilog` and cocotb.

```
python3 tools/asm.py programs/blink_custom.asm -o /tmp/blink.hex
python3 tools/disasm.py /tmp/blink.hex
python3 tools/upload.py programs/blink_custom.asm
```

Formal SAT (SymbiYosys optional):

```
test/formal/run_yosys_sat.sh
```

## Documentation

| Document | Role |
| --- | --- |
| [`RULES.md`](RULES.md) | Contest rules and local file map |
| [`SPEC.md`](SPEC.md) | Implementation lock, rev 1.0 LUMEN-4 |
| [`docs/info.md`](docs/info.md) | Tiny Tapeout datasheet |
| [`docs/architecture.md`](docs/architecture.md) | Blocks, clock, memories, pins |
| [`docs/isa.md`](docs/isa.md) | Instruction set |
| [`docs/programming.md`](docs/programming.md) | Host load, packing, demos |
| [`docs/verification.md`](docs/verification.md) | Verification write-up |
| [`tools/README.md`](tools/README.md) | Assembler and upload frames |
| [`test/README.md`](test/README.md) | How to run tests |

## Demo images

| Program | Role |
| --- | --- |
| [`programs/uart_8n1.asm`](programs/uart_8n1.asm) | UART 8N1 TX, 7 instructions |
| [`programs/uart_8n1_rx.asm`](programs/uart_8n1_rx.asm) | UART 8N1 RX, 8 instructions |
| [`programs/spi_master_mode0.asm`](programs/spi_master_mode0.asm) … `mode3.asm` | SPI master, 4 modes, 14 instructions each |
| [`programs/i2c_master_od.asm`](programs/i2c_master_od.asm) | I2C master write + stretch, 32 instructions |
| [`programs/blink_custom.asm`](programs/blink_custom.asm) | Non-serial pin pattern, 11 instructions |

Each image is a separate reload and is at most 32 instructions.

## Status

Local remeasure, 25 December 2026:

| Item | Result |
| --- | --- |
| RTL | Present in `src/` |
| Golden pytest | 74 passed |
| cocotb RTL | 63/63 passed |
| Yosys SAT k-induction | Held for OD clamp and FIFO overflow/underflow |
| Generic Yosys `synth` | 6719 cells, 1004 sequential cells. Not IHP mapped area |
| SymbiYosys (`sby`) | Not installed |
| GDS / precheck | Not present locally. `PDK_ROOT` unset |
| Gate-level simulation | Not run. No `test/gate_level_netlist.v` |

`src/config.json` keeps `CLOCK_PERIOD: 20` (50 MHz target). GitHub Actions `.github/workflows/gds.yaml` is the Tiny Tapeout GDS path.
