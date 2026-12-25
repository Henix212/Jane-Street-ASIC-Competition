# SPDX-License-Identifier: Apache-2.0
"""SPI master modes 0-3 via reloaded microcode."""

import cocotb

from host import boot_dut
from prog import load_program, rev8, spi_tx_word
from sim import isa

MODES = {
    0: "spi_master_mode0.asm",
    1: "spi_master_mode1.asm",
    2: "spi_master_mode2.asm",
    3: "spi_master_mode3.asm",
}


class SpiSlave:
    def __init__(self, mode, miso_fixed=None):
        self.mode = mode
        self.cpol = (mode >> 1) & 1
        self.cpha = mode & 1
        self.miso_fixed = miso_fixed
        self.prev_sclk = self.cpol
        self.shift = 0
        self.bits = 0
        self.mosi_byte = 0
        self.rx = []

    def hook(self, host):
        oe = int(host.dut.uio_oe.value)
        out = int(host.dut.uio_out.value)
        sclk = (out >> 2) & 1 if (oe & 0x04) else self.cpol
        cs_n = (out >> 3) & 1 if (oe & 0x08) else 1
        mosi = out & 1 if (oe & 1) else 0
        leading = (self.prev_sclk == self.cpol) and (sclk != self.cpol)
        trailing = (self.prev_sclk != self.cpol) and (sclk == self.cpol)
        sample = leading if self.cpha == 0 else trailing
        launch = trailing if self.cpha == 0 else leading
        if cs_n:
            self.bits = 0
            self.shift = 0
            miso = 1
        else:
            if launch or self.bits == 0:
                bit = 0xA5 >> (7 - (self.bits % 8))
                if self.miso_fixed is not None:
                    bit = (self.miso_fixed >> (7 - (self.bits % 8))) & 1
                miso = bit & 1
            else:
                miso = (host.uio_in >> 1) & 1
            if sample:
                self.shift = ((self.shift << 1) | mosi) & 0xFF
                self.bits += 1
                if self.bits == 8:
                    self.rx.append(self.shift)
                    self.mosi_byte = self.shift
        host.uio_in = (host.uio_in & ~0x02) | ((miso & 1) << 1)
        # Mode 0/1 idle clock low; keep sampled MISO on bit 1. Other uio_in bits unused.
        self.prev_sclk = sclk


async def run_mode(dut, mode, payload, miso_fixed=None):
    host = await boot_dut(dut)
    image, meta, n = load_program(MODES[mode])
    assert n <= 32
    slave = SpiSlave(mode, miso_fixed=miso_fixed if miso_fixed is not None else payload)
    host.bus_hook = slave.hook
    host.uio_in = 0x02
    await host.load_sequence(image, clk_div=meta["clk_div"], pinmode=0)
    await host.transact(isa.CMD_PUSH_TX, 0, spi_tx_word(payload))
    await host.start()
    got = None
    for _ in range(4000):
        await host.step()
        status = await host.status()
        if not (status & (1 << isa.ST_RX_EMPTY)):
            _, _, data = await host.transact(isa.CMD_POP_RX)
            got = rev8(data & 0xFF)
            break
    await host.halt()
    return slave, got


@cocotb.test()
async def test_spi_four_modes_loopback_payloads(dut):
    for mode in range(4):
        for payload in (0x00, 0xFF, 0xA5):
            slave, got = await run_mode(dut, mode, payload)
            assert slave.rx, (mode, hex(payload), slave.rx)
            assert slave.rx[0] == payload, (mode, hex(payload), slave.rx)
            assert got == payload, (mode, hex(payload), None if got is None else hex(got))


@cocotb.test()
async def test_spi_miso_stuck(dut):
    slave, got = await run_mode(dut, 0, 0x3C, miso_fixed=0x00)
    assert got == 0x00
    slave, got = await run_mode(dut, 0, 0x3C, miso_fixed=0xFF)
    assert got == 0xFF
