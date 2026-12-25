# Programming

How to load, run, and reload the chip. Sequence locks: [`SPEC.md`](../SPEC.md) §3.5 and §5. ISA: [`isa.md`](isa.md). Toolchain: [`../tools/README.md`](../tools/README.md). Tests: [`../test/README.md`](../test/README.md).

## Host SPI

The programming port is a Mode 0 slave, distinct from any SPI master bit-banged on `uio`.

| Item | Value |
| --- | --- |
| Pins | `PROG_CLK`, `PROG_MOSI`, `PROG_CS_N`, `PROG_MISO` |
| Mode | CPOL=0, CPHA=0, MSB first |
| Frame | 24 bits: `[23:20] CMD \| [19:16] ADDR \| [15:0] DATA` |
| Max clock | `PROG_CLK <= clk/4` |
| Response | one-frame lag; first response after reset is 0 |

Dummy first frame is all zeros (`000000`). Do not use a dummy write.

Success: `RESP_CODE` echoes CMD. Error: `RESP_CODE=0xF`, `RESP_DATA={8'b0, STATUS}`.

## Load sequence

After select, cold power-up, or Tiny Tapeout reselection:

1. `CORE_RUN=0`. Pulse `rst_n`.
2. Dummy frame `000000`.
3. Optional `STATUS` / `READ_REG`.
4. `SET_IMEM_PTR 0`.
5. 32× `WRITE_IMEM`. Unused slots = NOP `0xE000`. `rst_n` does not clear IMEM.
6. `WRITE_CLK_DIV`. Optional `WRITE_X`, `WRITE_Y`, `WRITE_PINMODE`, `WRITE_CTRL`.
7. Optional `PUSH_TX`.
8. `CORE_RUN=1`.

`tools/upload.py` prints this sequence as hex frames. It does not drive a real RP2350.

## Halt versus run

| CORE_RUN | Allowed |
| --- | --- |
| 0 | IMEM, CLK_DIV, X, Y, IMEM_PTR, PINMODE, plus runtime commands |
| 1 | PUSH_TX, POP_RX, STATUS, READ_*, WRITE_CTRL, READ_IMEM |

Config writes while running set ERR and have no side effect.

To change protocol: `CORE_RUN=0`, rewrite all 32 IMEM words, update `CLK_DIV` and `PINMODE`, then run. After deselect, IMEM is gone. Repeat the full sequence.

## Commands

| CMD | Name | Halt required |
| ---: | --- | --- |
| 0 | STATUS | no |
| 1 | WRITE_IMEM | yes |
| 2 | READ_IMEM | no |
| 3 | SET_IMEM_PTR | yes |
| 4 | WRITE_CLK_DIV | yes |
| 5 | PUSH_TX | no |
| 6 | POP_RX | no |
| 7 | WRITE_CTRL | no |
| 8 | READ_REG | no |
| 9 | SOFT_RESET (`DATA=0xA5A5`) | no |
| A | WRITE_X | yes |
| B | WRITE_Y | yes |
| C | WRITE_PINMODE | yes |
| D–F | reserved → ERR | — |

IMEM commands ignore the 4-bit ADDR field. Use `IMEM_PTR`.

`READ_REG` ADDR: 0 STATUS, 1 CTRL, 2 CLK_DIV, 3 IMEM_PTR, 4 PC, 5 X, 6 Y, 7 OSR, 8 ISR, 9 PINMODE.

STATUS: TX_EMPTY, TX_FULL, RX_EMPTY, RX_FULL, BUSY, IRQ sticky, ERR, RUNNING.

CTRL: IRQ_EN, ERR_IRQ_EN, FIFO_IRQ_EN, CLR_ERR, CLR_IRQ.

Empty `POP_RX` returns ERR with `RESP_DATA={8'b0, STATUS}`. See SPEC 0.6 §5.4–§5.5.

## FIFO packing

FIFO words are 16-bit. Hardware IN/OUT are MSB-first.

| Program | Host TX word | RX word |
| --- | --- | --- |
| UART TX | `{rev8(byte)<<8}` | n/a |
| UART RX | n/a | low 8 bits bit-reversed |
| SPI master | `{byte<<8}` | MSB-first; reverse to recover the byte if needed by the checker |
| I2C write | `{~byte<<8}` | ACK sample bits in ISR |

Helpers live in [`test/prog.py`](../test/prog.py).

## Shipped images

| File | Pins | CLK_DIV | PINMODE | FIFO |
| --- | --- | ---: | ---: | --- |
| [`uart_8n1.asm`](../programs/uart_8n1.asm) | `uio[0]` TX | 433 at 115200 / 50 MHz; 49 at 1 Mbaud | 0 | TX words as above |
| [`uart_8n1_rx.asm`](../programs/uart_8n1_rx.asm) | `uio[1]` RX | 216 half-bit 115200; 24 at 1 Mbaud | 0 | RX words as above |
| [`spi_master_mode0.asm`](../programs/spi_master_mode0.asm) … `mode3.asm` | `uio[3:0]` | 3 | 0 | TX/RX as above |
| [`i2c_master_od.asm`](../programs/i2c_master_od.asm) | SDA `uio[0]`, SCL `uio[1]` | 7 | `0x03` | two TX words: addr+W, data |
| [`blink_custom.asm`](../programs/blink_custom.asm) | `uio[7:0]` | 49 | 0 | none |

UART TX and RX are separate reloads. Combined TX+RX is not shipped.

I2C demo is a master write: START, address, ACK, data, ACK, STOP, with WAIT for stretch. It does not implement read or NACK recovery.

## Reload example

1. Halt.
2. Load `uart_8n1.asm`, run, observe a start bit on `uio[0]`.
3. Halt.
4. Load `blink_custom.asm`, run, observe a non-serial pattern on `uio[7:0]`.

The cocotb test [`test/test_reload.py`](../test/test_reload.py) covers UART then blink, and power-down then full reload.

## Toolchain

From the repo root:

```
python3 tools/asm.py programs/blink_custom.asm -o /tmp/blink.hex
python3 tools/disasm.py /tmp/blink.hex
python3 tools/upload.py programs/blink_custom.asm
```

Images longer than 32 instructions are rejected. Unused slots are NOP.

## External hardware

- 3.3 V Tiny Tapeout demo board.
- Pmod with I2C pull-ups on SDA/SCL.
- Optional USB-SPI or RP2350 host on the programming pins.
- Logic analyzer on `uio` and `uo_out`.

No on-chip analog pads. No on-chip I2C pull-ups.
