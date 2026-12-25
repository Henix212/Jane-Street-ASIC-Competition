# SPDX-License-Identifier: Apache-2.0
"""Host helpers for golden-model pytest and later cocotb DUT cosim."""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sim import isa
from sim.golden_model import GoldenModel

# PROG_CLK half-period in system clocks. 4 => f_PROG_CLK = clk/8 <= clk/4.
SPI_HALF_CYCLES = 4
SYNC_CYCLES = 4


def pack_ui(
    clk=0,
    mosi=0,
    cs_n=1,
    run=0,
    proto0=0,
    proto1=0,
    bank_sel=0,
):
    return (
        (clk & 1)
        | ((mosi & 1) << 1)
        | ((cs_n & 1) << 2)
        | ((run & 1) << 3)
        | ((proto0 & 1) << 4)
        | ((proto1 & 1) << 5)
        | ((bank_sel & 0x3) << 6)
    )


def nop_image(words):
    image = [isa.NOP] * isa.IMEM_WORDS
    for i, word in enumerate(words):
        if i >= isa.IMEM_WORDS:
            raise ValueError("program longer than 32 words")
        image[i] = word & 0xFFFF
    return image


class GoldenHost:
    """Cycle-stepped host for GoldenModel. No wall-clock sleeps."""

    def __init__(self, model=None):
        self.model = model if model is not None else GoldenModel()
        self.run = 0
        self.uio_in = 0
        self.proto0 = 0
        self.proto1 = 0
        self.bank_sel = 0
        self.spi_clk = 0
        self.mosi = 0
        self.cs_n = 1

    def ui(self):
        return pack_ui(
            self.spi_clk,
            self.mosi,
            self.cs_n,
            self.run,
            self.proto0,
            self.proto1,
            self.bank_sel,
        )

    def step(self, ena=1):
        self.model.step(self.ui(), self.uio_in, ena=ena)
        return self.model.snapshot()

    def clocks(self, n, ena=1):
        snap = None
        for _ in range(n):
            snap = self.step(ena=ena)
        return snap

    def reset(self):
        self.run = 0
        self.uio_in = 0
        self.proto0 = 0
        self.proto1 = 0
        self.bank_sel = 0
        self.spi_clk = 0
        self.mosi = 0
        self.cs_n = 1
        self.model.reset(0)
        self.clocks(SYNC_CYCLES)
        self.model.reset(1)
        self.clocks(SYNC_CYCLES)

    def power_down(self):
        self.model.power_down()

    def set_run(self, run):
        self.run = 1 if run else 0

    def settle(self, n=SYNC_CYCLES):
        return self.clocks(n)

    def _hold(self, cycles):
        return self.clocks(cycles)

    def spi_xfer(self, frame):
        """Shift one 24-bit Mode-0 frame. Returns the lagged MISO frame."""
        frame &= isa.SPI_FRAME_MASK
        self.spi_clk = 0
        self.cs_n = 1
        self.mosi = 0
        self._hold(SPI_HALF_CYCLES)

        self.cs_n = 0
        self.mosi = (frame >> 23) & 1
        self._hold(SPI_HALF_CYCLES)

        resp = 0
        for i in range(isa.SPI_FRAME_BITS):
            bit = (frame >> (23 - i)) & 1
            self.spi_clk = 0
            self.mosi = bit
            self._hold(SPI_HALF_CYCLES)
            self.spi_clk = 1
            self._hold(SPI_HALF_CYCLES)
            resp = (resp << 1) | (self.model.uo_out & 1)
        self.spi_clk = 0
        self._hold(SPI_HALF_CYCLES)
        self.cs_n = 1
        self.mosi = 0
        self._hold(SPI_HALF_CYCLES)
        return resp

    def dummy(self):
        return self.spi_xfer(isa.SPI_DUMMY_FRAME)

    def issue(self, cmd, addr=0, data=0):
        return self.spi_xfer(isa.encode_spi(cmd, addr, data))

    def transact(self, cmd, addr=0, data=0):
        """Issue a command, then STATUS to collect the lagged response."""
        self.issue(cmd, addr, data)
        return isa.decode_spi(self.issue(isa.CMD_STATUS, 0, 0))

    def status(self):
        _, _, data = self.transact(isa.CMD_STATUS)
        return data & 0xFF

    def read_reg(self, addr):
        return self.transact(isa.CMD_READ_REG, addr, 0)

    def load_imem(self, words, ptr=0):
        image = nop_image(words)
        self.transact(isa.CMD_SET_IMEM_PTR, 0, ptr)
        for word in image:
            self.transact(isa.CMD_WRITE_IMEM, 0, word)
        return image

    def load_imem_direct(self, words):
        image = nop_image(words)
        for i, word in enumerate(image):
            self.model.imem[i] = word
        return image

    def load_sequence(
        self,
        words,
        clk_div=0,
        pinmode=0,
        x=None,
        y=None,
        ctrl=None,
        tx_words=None,
    ):
        """SPEC §3.5 host load / reload sequence against the model."""
        self.set_run(0)
        self.settle()
        dummy = self.dummy()
        self.load_imem(words)
        self.transact(isa.CMD_WRITE_CLK_DIV, 0, clk_div)
        if x is not None:
            self.transact(isa.CMD_WRITE_X, 0, x)
        if y is not None:
            self.transact(isa.CMD_WRITE_Y, 0, y)
        self.transact(isa.CMD_WRITE_PINMODE, 0, pinmode)
        if ctrl is not None:
            self.transact(isa.CMD_WRITE_CTRL, 0, ctrl)
        if tx_words:
            for word in tx_words:
                self.transact(isa.CMD_PUSH_TX, 0, word)
        return dummy

    def wait_running(self):
        """Drive CORE_RUN=1 until the 2-FF sample is visible."""
        self.set_run(1)
        guard = 0
        while not self.model._core_run():
            self.step()
            guard += 1
            if guard > 8:
                raise TimeoutError("CORE_RUN did not synchronize")

    def start(self):
        self.wait_running()

    def halt(self):
        self.set_run(0)
        self.settle()


class DutHost:
    """cocotb pin driver with the same SPI/load helpers as GoldenHost.

    Instantiated only from cocotb tests. Golden pytest must not import cocotb.
    """

    def __init__(self, dut):
        self.dut = dut
        self.run = 0
        self.uio_in = 0
        self.proto0 = 0
        self.proto1 = 0
        self.bank_sel = 0
        self.spi_clk = 0
        self.mosi = 0
        self.cs_n = 1
        self.rst_n = 1
        self.bus_hook = None
        self.model = GoldenModel()

    def ui(self):
        return pack_ui(
            self.spi_clk,
            self.mosi,
            self.cs_n,
            self.run,
            self.proto0,
            self.proto1,
            self.bank_sel,
        )

    def _drive(self, ena=1):
        if self.bus_hook is not None:
            self.bus_hook(self)
        self.dut.ena.value = 1 if ena else 0
        self.dut.rst_n.value = 1 if self.rst_n else 0
        self.dut.ui_in.value = self.ui()
        self.dut.uio_in.value = self.uio_in & 0xFF

    def compare_pads(self):
        assert int(self.dut.uo_out.value) == (self.model.uo_out & 0xFF)
        assert int(self.dut.uio_out.value) == (self.model.uio_out & 0xFF)
        assert int(self.dut.uio_oe.value) == (self.model.uio_oe & 0xFF)

    async def step(self, ena=1, check=True):
        from cocotb.triggers import NextTimeStep, ReadOnly, RisingEdge

        self._drive(ena=ena)
        await RisingEdge(self.dut.clk)
        self.model.step(self.ui(), self.uio_in, ena=ena)
        await ReadOnly()
        if check and ena and self.rst_n:
            self.compare_pads()
        await NextTimeStep()

    async def clocks(self, n, ena=1, check=True):
        for _ in range(n):
            await self.step(ena=ena, check=check)

    async def reset(self):
        self.run = 0
        self.uio_in = 0
        self.proto0 = 0
        self.proto1 = 0
        self.bank_sel = 0
        self.spi_clk = 0
        self.mosi = 0
        self.cs_n = 1
        self.rst_n = 0
        self.dut.ena.value = 0
        self.dut.ui_in.value = self.ui()
        self.dut.uio_in.value = 0
        self.dut.rst_n.value = 0
        self.model.power_down()
        await self.clocks(SYNC_CYCLES, ena=0, check=False)
        self.dut.ena.value = 1
        self.model.reset(0)
        await self.clocks(SYNC_CYCLES, check=False)
        self.rst_n = 1
        self.dut.rst_n.value = 1
        self.model.reset(1)
        await self.clocks(SYNC_CYCLES)

    def set_run(self, run):
        self.run = 1 if run else 0

    async def settle(self, n=SYNC_CYCLES):
        return await self.clocks(n)

    async def status(self):
        _, _, data = await self.transact(isa.CMD_STATUS)
        return data & 0xFF

    async def read_reg(self, addr):
        return await self.transact(isa.CMD_READ_REG, addr, 0)

    async def _hold(self, cycles):
        await self.clocks(cycles)

    async def spi_xfer(self, frame):
        frame &= isa.SPI_FRAME_MASK
        self.spi_clk = 0
        self.cs_n = 1
        self.mosi = 0
        await self._hold(SPI_HALF_CYCLES)

        self.cs_n = 0
        self.mosi = (frame >> 23) & 1
        await self._hold(SPI_HALF_CYCLES)

        resp = 0
        for i in range(isa.SPI_FRAME_BITS):
            bit = (frame >> (23 - i)) & 1
            self.spi_clk = 0
            self.mosi = bit
            await self._hold(SPI_HALF_CYCLES)
            self.spi_clk = 1
            await self._hold(SPI_HALF_CYCLES)
            resp = (resp << 1) | (int(self.dut.uo_out.value) & 1)
        self.spi_clk = 0
        await self._hold(SPI_HALF_CYCLES)
        self.cs_n = 1
        self.mosi = 0
        await self._hold(SPI_HALF_CYCLES)
        return resp

    async def dummy(self):
        return await self.spi_xfer(isa.SPI_DUMMY_FRAME)

    async def issue(self, cmd, addr=0, data=0):
        return await self.spi_xfer(isa.encode_spi(cmd, addr, data))

    async def transact(self, cmd, addr=0, data=0):
        await self.issue(cmd, addr, data)
        return isa.decode_spi(await self.issue(isa.CMD_STATUS, 0, 0))

    async def load_imem(self, words, ptr=0):
        image = nop_image(words)
        await self.transact(isa.CMD_SET_IMEM_PTR, 0, ptr)
        for word in image:
            await self.transact(isa.CMD_WRITE_IMEM, 0, word)
        return image

    async def pulse_rst(self):
        """Hard reset. IMEM is kept. SPEC §5.7."""
        self.rst_n = 0
        self.run = 0
        self.spi_clk = 0
        self.cs_n = 1
        self.mosi = 0
        self.model.reset(0)
        await self.clocks(SYNC_CYCLES, check=False)
        self.rst_n = 1
        self.dut.rst_n.value = 1
        self.model.reset(1)
        await self.clocks(SYNC_CYCLES)

    async def load_sequence(
        self,
        words,
        clk_div=0,
        pinmode=0,
        x=None,
        y=None,
        ctrl=None,
        tx_words=None,
    ):
        self.run = 0
        await self.clocks(SYNC_CYCLES)
        dummy = await self.dummy()
        await self.load_imem(words)
        await self.transact(isa.CMD_WRITE_CLK_DIV, 0, clk_div)
        if x is not None:
            await self.transact(isa.CMD_WRITE_X, 0, x)
        if y is not None:
            await self.transact(isa.CMD_WRITE_Y, 0, y)
        await self.transact(isa.CMD_WRITE_PINMODE, 0, pinmode)
        if ctrl is not None:
            await self.transact(isa.CMD_WRITE_CTRL, 0, ctrl)
        if tx_words:
            for word in tx_words:
                await self.transact(isa.CMD_PUSH_TX, 0, word)
        return dummy

    async def start(self):
        self.run = 1
        await self.clocks(SYNC_CYCLES)

    async def halt(self):
        self.run = 0
        await self.clocks(SYNC_CYCLES)

    async def rewind_pc(self):
        """Walk PC to 0 with NOPs. Keeps FIFOs. Halt does not rewind PC."""
        await self.halt()
        _, _, pc = await self.read_reg(isa.REG_PC)
        pc &= 0x1F
        if pc == 0:
            return
        await self.load_imem([isa.NOP] * isa.IMEM_WORDS)
        self.run = 1
        # 2-FF CORE_RUN plus one NOP per remaining address, then wrap margin.
        await self.clocks(SYNC_CYCLES + (32 - pc) + 2)
        await self.halt()
        _, _, now = await self.read_reg(isa.REG_PC)
        if (now & 0x1F) != 0:
            # Halt sync can retire a couple of NOPs; walk the rest.
            self.run = 1
            await self.clocks(SYNC_CYCLES + 32)
            await self.halt()


async def boot_dut(dut):
    """Start clk, reset the DUT, and return a lockstep DutHost."""
    import cocotb
    from cocotb.clock import Clock

    cocotb.start_soon(Clock(dut.clk, 20, unit="ns").start())
    host = DutHost(dut)
    await host.reset()
    return host
