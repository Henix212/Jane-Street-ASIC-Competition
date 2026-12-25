# SPDX-License-Identifier: Apache-2.0
"""Load assembled demo images into DutHost."""

from pathlib import Path

from tools.asm import assemble_file

ROOT = Path(__file__).resolve().parents[1]
PROGRAMS = ROOT / "programs"


def rev8(value):
    value &= 0xFF
    return int(f"{value:08b}"[::-1], 2)


def uart_tx_word(byte):
    """Place a bit-reversed UART byte in OSR[15:8] for LSB-first OUT 8."""
    return (rev8(byte) & 0xFF) << 8


def spi_tx_word(byte):
    return (byte & 0xFF) << 8


def i2c_tx_word(byte):
    """Invert bits so OUT OE0 pulls the line low for a 0 data bit."""
    return ((~byte) & 0xFF) << 8


def load_program(name):
    return assemble_file(PROGRAMS / name)
