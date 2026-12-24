# SPDX-License-Identifier: Apache-2.0
"""Unit tests for sim/isa.py helpers. SPEC §4 / §5.2."""

from sim import isa


def test_encode_decode_roundtrip_all_opcodes():
    for opcode in range(8):
        word = isa.encode_insn(opcode, delay=0x15, operands=0xA5)
        assert isa.decode_insn(word) == (opcode, 0x15, 0xA5)


def test_instruction_field_placement():
    word = isa.encode_insn(isa.OP_OUT, delay=0x1F, operands=0x81)
    assert (word >> 13) & 0x7 == isa.OP_OUT
    assert (word >> 8) & 0x1F == 0x1F
    assert word & 0xFF == 0x81


def test_encode_masks_oversized_fields():
    word = isa.encode_insn(0x1F, delay=0x3F, operands=0x1FF)
    assert isa.decode_insn(word) == (0x7, 0x1F, 0xFF)
    assert isa.decode_insn(0x1FFFF) == isa.decode_insn(0xFFFF)


def test_spi_frame_pack_unpack():
    frame = isa.encode_spi(isa.CMD_WRITE_IMEM, 0xA, 0xBEEF)
    assert frame == ((0x1 << 20) | (0xA << 16) | 0xBEEF)
    assert isa.decode_spi(frame) == (0x1, 0xA, 0xBEEF)
    assert isa.decode_spi(frame | 0xFF000000) == (0x1, 0xA, 0xBEEF)


def test_effective_count_zero_and_saturate():
    assert isa.effective_count(0) == 16
    for n in range(1, 17):
        assert isa.effective_count(n) == n
    for n in range(17, 32):
        assert isa.effective_count(n) == 16
    assert isa.effective_count(32) == 16  # masked to 0, then 16


def test_nop_encoding_and_delay_n():
    assert isa.NOP == 0xE000
    assert isa.insn_nop() == 0xE000
    assert isa.insn_nop(delay=5) == isa.encode_insn(isa.OP_IRQ, 5, 0)
    assert isa.decode_insn(isa.NOP) == (isa.OP_IRQ, 0, 0)


def test_instruction_helpers_pack_operands():
    assert isa.insn_jmp(isa.JMP_DJNZ_X, 7, delay=2) == isa.encode_insn(
        isa.OP_JMP, 2, (isa.JMP_DJNZ_X << 5) | 7
    )
    assert isa.insn_wait(1, isa.WAIT_PIN_PROTO0) == isa.encode_insn(
        isa.OP_WAIT, 0, (1 << 7) | (isa.WAIT_PIN_PROTO0 << 3)
    )
    assert isa.insn_in(isa.IN_UIO_Y, 0) == isa.encode_insn(
        isa.OP_IN, 0, (isa.IN_UIO_Y << 5) | 0
    )
    assert isa.insn_out(isa.OUT_OE0, 8) == isa.encode_insn(
        isa.OP_OUT, 0, (isa.OUT_OE0 << 5) | 8
    )
    assert isa.insn_push(if_full=1, clr=1) == isa.encode_insn(
        isa.OP_PUSH, 0, (1 << 7) | (1 << 6)
    )
    assert isa.insn_pull(block=1) == isa.encode_insn(isa.OP_PULL, 0, 1 << 7)
    assert isa.insn_set(isa.SET_X, 31) == isa.encode_insn(
        isa.OP_SET, 0, (isa.SET_X << 5) | 31
    )
    assert isa.insn_poke(3, 1) == isa.insn_set(isa.SET_POKE, (1 << 3) | 3)
    assert isa.insn_irq(clr=1, set_=1, idx=isa.IRQ_SOFT) == isa.encode_insn(
        isa.OP_IRQ, 0, (1 << 7) | (1 << 6) | (isa.IRQ_SOFT << 3)
    )
