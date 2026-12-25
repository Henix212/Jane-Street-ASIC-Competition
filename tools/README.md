# Toolchain

Assemble, disassemble, and emit the SPEC §3.5 programming-SPI load sequence.

Files: [`asm.py`](asm.py), [`disasm.py`](disasm.py), [`upload.py`](upload.py). ISA encodings: [`../docs/isa.md`](../docs/isa.md). Host sequence: [`../docs/programming.md`](../docs/programming.md).

```
python3 tools/asm.py programs/blink_custom.asm -o /tmp/blink.hex
python3 tools/disasm.py /tmp/blink.hex
python3 tools/upload.py programs/blink_custom.asm
```

## Assembler syntax

Source is line-oriented. Labels, comments, directives, and one instruction per line.

| Item | Form |
| --- | --- |
| Comment | `;` to end of line |
| Label | `loop:` or `loop: SET X, 7` |
| Directives | `.clk_div N`, `.pinmode N` |
| Numbers | decimal or `0x` / `0b` via Python `int(token, 0)` |
| Delay suffix | `SET X, 7 DELAY 3` or `SET X, 7 DELAY=3` |
| Delay range | 0..31 |

Instructions:

| Mnemonic | Operands |
| --- | --- |
| `NOP` | optional `DELAY n` |
| `DELAY n` | NOP with DELAY=`n` |
| `JMP COND, label\|addr` | COND: `ALWAYS` `X_ZERO` `Y_ZERO` `DJNZ_X` `DJNZ` `DJNZ_Y` `PIN_HIGH` `PIN_LOW` `OSR_EMPTY` |
| `WAIT pol, pin` | `pol` 0 or 1; pin name `UIO0`..`UIO7`, `PROTO0`, `PROTO1`, or numeric |
| `IN src, count` | `UIO0` `UIO1` `UIO_Y` `PROTO0` `PROTO1` `UIO_X`, or numeric SRC |
| `OUT dst, count` | `UIO0` `UIO1` `UIO_Y` `OE0` `OE_Y` `UIO_X` `OE_X`, or numeric DST |
| `PUSH` | optional `IF` and/or `CLR` |
| `PULL` | `BLOCK` / `BLK`, `NOBLOCK` / `0`, or numeric |
| `SET dest, data` | `OUT_LO` `OE_LO` `OUT_HI` `OE_HI` `X` `Y` `JMP_PIN` `POKE`, or numeric DEST |
| `IRQ` | optional `SET` / `CLR`; index name `SOFT` `ERR` `RX` `TX` `IRQ`, or numeric |

`DJNZ` is an alias of `DJNZ_X`.

Images longer than 32 instructions are rejected. Unused slots are NOP `0xE000`. `asm.py` writes 32 hex words, one per line. stderr reports instruction count, `clk_div`, and `pinmode`.

### Assembler errors

| Condition | Result |
| --- | --- |
| DELAY outside 0..31 | `AsmError` |
| Missing operands | `AsmError` |
| Unknown JMP condition | `AsmError` |
| Unknown label | `AsmError` |
| Empty label | `AsmError` |
| More than 32 instructions | `AsmError` |
| Unknown opcode | `AsmError` |

## Example: `blink_custom.asm`

Assembled image:

```
C03F
C067
C015
C042
FF00
FF00
C00A
C045
FF00
FF00
0002
E000
...
E000
```

11 instructions, `clk_div=49`, `pinmode=0x00`. Remaining 21 words are `E000`.

## Disassembler

```
python3 tools/disasm.py /tmp/blink.hex
```

Reads 16-bit hex words and prints mnemonics from [`../sim/isa.py`](../sim/isa.py).

## Host upload frames

`upload.py` prints 24-bit Mode 0 frames as 6 hex digits:

1. Dummy `000000`
2. `SET_IMEM_PTR 0` (`300000`)
3. 32× `WRITE_IMEM`
4. `WRITE_CLK_DIV` from the source or `--clk-div`
5. optional `WRITE_X` / `WRITE_Y` / `WRITE_CTRL`
6. `WRITE_PINMODE` from the source or `--pinmode`
7. optional `--tx` words

Example start for `blink_custom.asm`:

```
000000
300000
10C03F
10C067
```

Keep `CORE_RUN=0` during the sequence, then drive `CORE_RUN=1`. `PROG_CLK` must be ≤ `clk/4`. MISO responses lag by one frame. The script prints frames. It does not drive an RP2350.

## Protocol packing

FIFO words are 16-bit. Hardware IN/OUT shift MSB-first.

| Program | Host TX word | Helper |
| --- | --- | --- |
| UART TX | `{rev8(byte)<<8}` | `test/prog.py` `uart_tx_word` |
| SPI master | `{byte<<8}` | `spi_tx_word` |
| I2C write | `{~byte<<8}` | `i2c_tx_word` |

UART RX FIFO low 8 bits are bit-reversed relative to the UART byte. Details: [`../docs/programming.md`](../docs/programming.md).
