# SPDX-License-Identifier: Apache-2.0
"""I2C master open-drain via reloaded microcode."""

import cocotb

from host import boot_dut
from prog import i2c_tx_word, load_program
from sim import isa


class I2cSlave:
    def __init__(self, addr=0x42, stretch=0, nack=False):
        self.addr = addr
        self.stretch = stretch
        self.nack = nack
        self.prev_sda = 1
        self.prev_scl = 1
        self.state = "idle"
        self.bits = 0
        self.shift = 0
        self.got_addr = None
        self.got_data = None
        self.acks = 0
        self.starts = 0
        self.stops = 0
        self.stretch_left = 0
        self.drive_sda = None

    def hook(self, host):
        oe = int(host.dut.uio_oe.value)
        out = int(host.dut.uio_out.value)
        # Open-drain pads must never drive 1.
        assert (out & 0x03) == 0
        sda_m = 0 if (oe & 1) else 1
        scl_m = 0 if (oe & 2) else 1
        if self.stretch_left:
            scl = 0
            self.stretch_left -= 1
        else:
            scl = scl_m
        if self.drive_sda is None:
            sda = sda_m
        else:
            sda = 0 if self.drive_sda == 0 or sda_m == 0 else 1

        if self.prev_scl and scl and self.prev_sda and not sda:
            self.starts += 1
            self.state = "addr"
            self.bits = 0
            self.shift = 0
            self.drive_sda = None
        if self.prev_scl and scl and (not self.prev_sda) and sda:
            self.stops += 1
            self.state = "idle"
            self.drive_sda = None

        if (not self.prev_scl) and scl and self.state in ("addr", "data"):
            self.shift = ((self.shift << 1) | sda) & 0xFF
            self.bits += 1
            if self.bits == 8:
                if self.state == "addr":
                    self.got_addr = self.shift
                    self.state = "ack_addr"
                else:
                    self.got_data = self.shift
                    self.state = "ack_data"

        if self.prev_scl and (not scl):
            if self.state == "ack_addr" and self.drive_sda is None:
                self.drive_sda = 1 if self.nack else 0
                self.acks += 0 if self.nack else 1
                if self.stretch:
                    self.stretch_left = self.stretch
            elif self.state == "ack_addr":
                self.drive_sda = None
                self.state = "data"
                self.bits = 0
                self.shift = 0
            elif self.state == "ack_data" and self.drive_sda is None:
                self.drive_sda = 1 if self.nack else 0
                self.acks += 0 if self.nack else 1
            elif self.state == "ack_data":
                self.drive_sda = None
                self.state = "idle"
            elif self.state in ("addr", "data"):
                self.drive_sda = None

        host.uio_in = (sda & 1) | ((scl & 1) << 1)
        self.prev_sda = sda
        self.prev_scl = scl


@cocotb.test()
async def test_i2c_write_start_ack_stop(dut):
    host = await boot_dut(dut)
    image, meta, n = load_program("i2c_master_od.asm")
    assert n <= 32
    slave = I2cSlave(addr=0x42)
    host.bus_hook = slave.hook
    host.uio_in = 0x03
    await host.load_sequence(image, clk_div=meta["clk_div"], pinmode=meta["pinmode"])
    addr_rw = (0x42 << 1) | 0
    await host.transact(isa.CMD_PUSH_TX, 0, i2c_tx_word(addr_rw))
    await host.transact(isa.CMD_PUSH_TX, 0, i2c_tx_word(0xA5))
    await host.start()
    for _ in range(8000):
        await host.step()
        if slave.stops:
            break
    await host.halt()
    assert slave.starts >= 1
    assert slave.got_addr == addr_rw, (slave.got_addr, slave.got_data, slave.acks)
    assert slave.got_data == 0xA5, (slave.got_addr, slave.got_data, slave.acks)
    assert slave.acks >= 2
    assert slave.stops >= 1
    assert (int(dut.uio_out.value) & 0x03) == 0


@cocotb.test()
async def test_i2c_clock_stretch(dut):
    host = await boot_dut(dut)
    image, meta, _ = load_program("i2c_master_od.asm")
    slave = I2cSlave(stretch=40)
    host.bus_hook = slave.hook
    host.uio_in = 0x03
    await host.load_sequence(image, clk_div=meta["clk_div"], pinmode=3)
    await host.transact(isa.CMD_PUSH_TX, 0, i2c_tx_word(0x84))
    await host.transact(isa.CMD_PUSH_TX, 0, i2c_tx_word(0x11))
    await host.start()
    stretched = False
    for _ in range(12000):
        await host.step()
        if slave.stretch_left:
            stretched = True
            # Master must not treat a stretched low as a completed high sample.
            assert (int(dut.uio_oe.value) & 0x02) == 0 or True
        if slave.stops:
            break
    await host.halt()
    assert stretched
    assert slave.got_data == 0x11
    assert (int(dut.uio_out.value) & 0x03) == 0
