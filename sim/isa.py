# SPDX-License-Identifier: Apache-2.0
"""ISA and host-SPI constants locked by SPEC.md rev 0.5."""

# --- Instruction word: [15:13] OPCODE | [12:8] DELAY | [7:0] OPERANDS ---
OPCODE_SHIFT = 13
DELAY_SHIFT = 8
OPCODE_MASK = 0x7
DELAY_MASK = 0x1F
OPERAND_MASK = 0xFF
INSN_MASK = 0xFFFF
OP_JMP = 0b000
OP_WAIT = 0b001
OP_IN = 0b010
OP_OUT = 0b011
OP_PUSH = 0b100
OP_PULL = 0b101
OP_SET = 0b110
OP_IRQ = 0b111

# JMP COND [7:5], ADDR [4:0]
JMP_ALWAYS = 0b000
JMP_X_ZERO = 0b001
JMP_Y_ZERO = 0b010
JMP_DJNZ_X = 0b011
JMP_PIN_HIGH = 0b100
JMP_PIN_LOW = 0b101
JMP_OSR_EMPTY = 0b110
JMP_DJNZ_Y = 0b111
# WAIT: POL [7], PIN_SEL [6:3], RSV [2:0]

WAIT_PIN_UIO0 = 0x0
WAIT_PIN_UIO1 = 0x1
WAIT_PIN_UIO2 = 0x2
WAIT_PIN_UIO3 = 0x3
WAIT_PIN_UIO4 = 0x4
WAIT_PIN_UIO5 = 0x5
WAIT_PIN_UIO6 = 0x6
WAIT_PIN_UIO7 = 0x7
WAIT_PIN_PROTO0 = 0x8
WAIT_PIN_PROTO1 = 0x9
WAIT_PIN_RESERVED_MIN = 0xA
WAIT_PIN_RESERVED_MAX = 0xF

# IN SRC [7:5]
IN_UIO0 = 0b000
IN_UIO1 = 0b001
IN_UIO_Y = 0b010
IN_PROTO0 = 0b011
IN_PROTO1 = 0b100
IN_UIO_X = 0b101
IN_RESERVED_6 = 0b110
IN_RESERVED_7 = 0b111

# OUT DST [7:5]
OUT_UIO0 = 0b000
OUT_UIO1 = 0b001
OUT_UIO_Y = 0b010
OUT_OE0 = 0b011
OUT_OE_Y = 0b100
OUT_UIO_X = 0b101
OUT_OE_X = 0b110
OUT_RESERVED = 0b111

# SET DEST [7:5]
SET_OUT_LO = 0b000
SET_OE_LO = 0b001
SET_OUT_HI = 0b010
SET_OE_HI = 0b011
SET_X = 0b100
SET_Y = 0b101
SET_JMP_PIN = 0b110
SET_POKE = 0b111

# IRQ IDX [5:3]
IRQ_SOFT = 0b000
IRQ_ERR = 0b001
IRQ_CLR_RX = 0b010
IRQ_CLR_TX = 0b011
IRQ_CLR_IRQ = 0b100
IRQ_RESERVED_MIN = 0b101
IRQ_RESERVED_MAX = 0b111
NOP = 0xE000  # IRQ SET=CLR=0, DELAY=0
IMEM_WORDS = 32
FIFO_DEPTH = 4
OSR_WIDTH = 16
ISR_WIDTH = 16

# --- Host SPI frame: [23:20] CMD | [19:16] ADDR | [15:0] DATA ---
SPI_FRAME_BITS = 24
SPI_FRAME_MASK = 0xFFFFFF
SPI_DUMMY_FRAME = 0x000000
CMD_SHIFT = 20
SPI_ADDR_SHIFT = 16
CMD_STATUS = 0x0
CMD_WRITE_IMEM = 0x1
CMD_READ_IMEM = 0x2
CMD_SET_IMEM_PTR = 0x3
CMD_WRITE_CLK_DIV = 0x4
CMD_PUSH_TX = 0x5
CMD_POP_RX = 0x6
CMD_WRITE_CTRL = 0x7
CMD_READ_REG = 0x8
CMD_SOFT_RESET = 0x9
CMD_WRITE_X = 0xA
CMD_WRITE_Y = 0xB
CMD_WRITE_PINMODE = 0xC
CMD_RESERVED_MIN = 0xD
CMD_RESERVED_MAX = 0xF
RESP_ERR = 0xF
SOFT_RESET_MAGIC = 0xA5A5
REG_STATUS = 0x0
REG_CTRL = 0x1
REG_CLK_DIV = 0x2
REG_IMEM_PTR = 0x3
REG_PC = 0x4
REG_X = 0x5
REG_Y = 0x6
REG_OSR = 0x7
REG_ISR = 0x8
REG_PINMODE = 0x9

# STATUS bits
ST_TX_EMPTY = 0
ST_TX_FULL = 1
ST_RX_EMPTY = 2
ST_RX_FULL = 3
ST_BUSY = 4
ST_IRQ = 5
ST_ERR = 6
ST_RUNNING = 7

# CTRL bits
CTRL_IRQ_EN = 0
CTRL_ERR_IRQ_EN = 1
CTRL_FIFO_IRQ_EN = 2
CTRL_CLR_ERR = 3
CTRL_CLR_IRQ = 4


def encode_insn(opcode, delay, operands):
    return ((opcode & OPCODE_MASK) << OPCODE_SHIFT) | (
        (delay & DELAY_MASK) << DELAY_SHIFT) | (operands & OPERAND_MASK)


def decode_insn(word):
    word &= INSN_MASK
    return (
        (word >> OPCODE_SHIFT) & OPCODE_MASK,
        (word >> DELAY_SHIFT) & DELAY_MASK,
        word & OPERAND_MASK
    )


def encode_spi(cmd, addr, data):
    return ((cmd & 0xF) << CMD_SHIFT) | (
        (addr & 0xF) << SPI_ADDR_SHIFT) | (data & 0xFFFF)


def decode_spi(frame):
    frame &= SPI_FRAME_MASK
    return (
        (frame >> CMD_SHIFT) & 0xF,
        (frame >> SPI_ADDR_SHIFT) & 0xF,
        frame & 0xFFFF,
    )


def insn_jmp(cond, addr, delay=0):
    return encode_insn(OP_JMP, delay, ((cond & 0x7) << 5) | (addr & 0x1F))


def insn_wait(pol, pin_sel, delay=0):
    return encode_insn(OP_WAIT, delay, ((pol & 1) << 7) | ((pin_sel & 0xF) << 3))


def insn_in(src, count, delay=0):
    return encode_insn(OP_IN, delay, ((src & 0x7) << 5) | (count & 0x1F))


def insn_out(dst, count, delay=0):
    return encode_insn(OP_OUT, delay, ((dst & 0x7) << 5) | (count & 0x1F))


def insn_push(if_full=0, clr=0, delay=0):
    return encode_insn(OP_PUSH, delay, ((if_full & 1) << 7) | ((clr & 1) << 6))


def insn_pull(block=0, delay=0):
    return encode_insn(OP_PULL, delay, (block & 1) << 7)


def insn_set(dest, data, delay=0):
    return encode_insn(OP_SET, delay, ((dest & 0x7) << 5) | (data & 0x1F))


def insn_poke(index, value, delay=0):
    return insn_set(SET_POKE, ((value & 1) << 3) | (index & 0x7), delay)


def insn_irq(clr=0, set_=0, idx=0, delay=0):
    return encode_insn(
        OP_IRQ, delay, ((clr & 1) << 7) | (
            (set_ & 1) << 6) | ((idx & 0x7) << 3)
    )

def insn_nop(delay=0):
    return insn_irq(delay=delay)

def effective_count(count):
    """SPEC: COUNT 0 means 16; 17..31 saturate to 16."""
    count &= 0x1F 
    if count == 0 or count > 16:
        return 16
    return count