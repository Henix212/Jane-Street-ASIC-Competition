# SPDX-License-Identifier: Apache-2.0
"""cocotb host programming SPI tests. Not in CI until RTL replaces the echo stub."""

import cocotb

from host import SPI_HALF_CYCLES, boot_dut
from sim import isa


@cocotb.test()
async def test_dummy_frame_and_lag(dut):
    host = await boot_dut(dut)
    assert await host.dummy() == 0
    lagged = await host.issue(isa.CMD_STATUS)
    cmd, addr, data = isa.decode_spi(lagged)
    assert cmd == isa.CMD_STATUS
    assert addr == 0
    assert data & 0xFF == 0x05


@cocotb.test()
async def test_load_sequence_imem_readback(dut):
    host = await boot_dut(dut)
    words = [isa.insn_set(isa.SET_X, i) for i in range(8)]
    dummy = await host.load_sequence(words, clk_div=3, pinmode=0x02)
    assert dummy == 0
    await host.transact(isa.CMD_SET_IMEM_PTR, 0, 0)
    for i in range(32):
        code, _, data = await host.transact(isa.CMD_READ_IMEM)
        assert code == isa.CMD_READ_IMEM
        expect = words[i] if i < len(words) else isa.NOP
        assert data == expect
    code, _, data = await host.transact(isa.CMD_READ_REG, isa.REG_CLK_DIV)
    assert data == 3
    code, _, data = await host.transact(isa.CMD_READ_REG, isa.REG_PINMODE)
    assert data == 0x02


@cocotb.test()
async def test_short_cs_aborts_without_commit(dut):
    host = await boot_dut(dut)
    host.cs_n = 0
    host.spi_clk = 0
    await host.settle()
    for _ in range(8):
        host.spi_clk ^= 1
        await host.clocks(SPI_HALF_CYCLES)
    host.cs_n = 1
    host.spi_clk = 0
    await host.settle()
    await host.transact(isa.CMD_SET_IMEM_PTR, 0, 0)
    code, _, data = await host.transact(isa.CMD_READ_IMEM)
    assert code == isa.CMD_READ_IMEM
    assert data == 0
    assert (int(dut.uo_out.value) >> 3) & 1 == 0


@cocotb.test()
async def test_reserved_cmd_and_read_reg_err(dut):
    host = await boot_dut(dut)
    await host.dummy()
    for cmd in range(isa.CMD_RESERVED_MIN, isa.CMD_RESERVED_MAX + 1):
        code, _, data = await host.transact(cmd, 0, 0)
        assert code == isa.RESP_ERR
        assert data & (1 << isa.ST_ERR)
        await host.transact(
            isa.CMD_WRITE_CTRL, 0, 1 << isa.CTRL_CLR_ERR
        )
    code, _, data = await host.transact(isa.CMD_READ_REG, 0xA, 0)
    assert code == isa.RESP_ERR
    assert data & (1 << isa.ST_ERR)


@cocotb.test()
async def test_config_writes_refused_while_running(dut):
    host = await boot_dut(dut)
    await host.load_sequence([isa.NOP])
    await host.start()
    for cmd, data in (
        (isa.CMD_WRITE_IMEM, 0x2222),
        (isa.CMD_SET_IMEM_PTR, 3),
        (isa.CMD_WRITE_CLK_DIV, 4),
        (isa.CMD_WRITE_X, 5),
        (isa.CMD_WRITE_Y, 6),
        (isa.CMD_WRITE_PINMODE, 7),
    ):
        await host.transact(isa.CMD_WRITE_CTRL, 0, 1 << isa.CTRL_CLR_ERR)
        code, _, _ = await host.transact(cmd, 0, data)
        assert code == isa.RESP_ERR
        assert (int(dut.uo_out.value) >> 3) & 1 == 1
    await host.halt()
    await host.transact(isa.CMD_SET_IMEM_PTR, 0, 0)
    code, _, data = await host.transact(isa.CMD_READ_IMEM)
    assert data == isa.NOP


@cocotb.test()
async def test_runtime_cmds_allowed_while_running(dut):
    host = await boot_dut(dut)
    await host.load_sequence([isa.NOP])
    await host.start()
    code, _, _ = await host.transact(isa.CMD_PUSH_TX, 0, 0x00AA)
    assert code == isa.CMD_PUSH_TX
    code, _, _ = await host.transact(isa.CMD_READ_REG, isa.REG_PC, 0)
    assert code == isa.CMD_READ_REG
    code, _, _ = await host.transact(isa.CMD_WRITE_CTRL, 0, 0)
    assert code == isa.CMD_WRITE_CTRL
    code, _, _ = await host.transact(isa.CMD_STATUS)
    assert code == isa.CMD_STATUS
    code, _, data = await host.transact(isa.CMD_READ_IMEM)
    assert code == isa.CMD_READ_IMEM
    assert data == isa.NOP


@cocotb.test()
async def test_imem_ptr_wraps(dut):
    host = await boot_dut(dut)
    await host.dummy()
    await host.transact(isa.CMD_SET_IMEM_PTR, 0, 31)
    await host.transact(isa.CMD_WRITE_IMEM, 0, 0xE001)
    code, _, data = await host.transact(isa.CMD_READ_REG, isa.REG_IMEM_PTR)
    assert data == 0
    await host.transact(isa.CMD_SET_IMEM_PTR, 0, 31)
    code, _, data = await host.transact(isa.CMD_READ_IMEM)
    assert data == 0xE001
    await host.transact(isa.CMD_WRITE_IMEM, 0, 0xE002)
    await host.transact(isa.CMD_SET_IMEM_PTR, 0, 0)
    code, _, data = await host.transact(isa.CMD_READ_IMEM)
    assert data == 0xE002


@cocotb.test()
async def test_push_tx_full_sets_err(dut):
    host = await boot_dut(dut)
    await host.dummy()
    for i in range(4):
        code, _, _ = await host.transact(isa.CMD_PUSH_TX, 0, 0x1000 + i)
        assert code == isa.CMD_PUSH_TX
    code, _, data = await host.transact(isa.CMD_PUSH_TX, 0, 0xFFFF)
    assert code == isa.RESP_ERR
    assert data & (1 << isa.ST_TX_FULL)
    assert (int(dut.uo_out.value) >> 3) & 1 == 1


@cocotb.test()
async def test_write_ctrl_clear_bits_self_clear(dut):
    host = await boot_dut(dut)
    await host.transact(isa.CMD_POP_RX, 0, 0)  # empty => ERR
    code, _, data = await host.transact(
        isa.CMD_WRITE_CTRL,
        0,
        (1 << isa.CTRL_CLR_ERR) | (1 << isa.CTRL_IRQ_EN),
    )
    assert code == isa.CMD_WRITE_CTRL
    assert data & 0xFF == (1 << isa.CTRL_IRQ_EN)
    assert (int(dut.uo_out.value) >> 3) & 1 == 0


@cocotb.test()
async def test_cs_high_clock_toggle_does_not_shift(dut):
    host = await boot_dut(dut)
    host.cs_n = 1
    for _ in range(8):
        host.spi_clk ^= 1
        host.mosi ^= 1
        await host.clocks(SPI_HALF_CYCLES)
    await host.transact(isa.CMD_SET_IMEM_PTR, 0, 0)
    _, _, ptr = await host.transact(isa.CMD_READ_REG, isa.REG_IMEM_PTR)
    assert ptr == 0


@cocotb.test()
async def test_imem_addr_field_ignored(dut):
    host = await boot_dut(dut)
    await host.dummy()
    code, addr, data = await host.transact(isa.CMD_SET_IMEM_PTR, 0xF, 2)
    assert code == isa.CMD_SET_IMEM_PTR
    assert addr == 0
    assert data == 2
    await host.transact(isa.CMD_WRITE_IMEM, 0xF, 0xE0AA)
    await host.transact(isa.CMD_SET_IMEM_PTR, 0, 2)
    _, _, word = await host.transact(isa.CMD_READ_IMEM, 0x7, 0)
    assert word == 0xE0AA


@cocotb.test()
async def test_pop_rx_empty_resp_data_zero(dut):
    host = await boot_dut(dut)
    await host.dummy()
    code, _, data = await host.transact(isa.CMD_POP_RX, 0, 0)
    assert code == isa.RESP_ERR
    assert data & (1 << isa.ST_ERR)
    assert data & (1 << isa.ST_RX_EMPTY)


@cocotb.test()
async def test_status_bits_and_clr_irq(dut):
    host = await boot_dut(dut)
    status = await host.status()
    assert status & 0x05 == 0x05
    assert not (status & (1 << isa.ST_BUSY))
    await host.load_sequence(
        [isa.insn_irq(set_=1, idx=isa.IRQ_SOFT), isa.insn_jmp(isa.JMP_ALWAYS, 1)]
    )
    await host.start()
    await host.clocks(6)
    status = await host.status()
    assert status & (1 << isa.ST_IRQ)
    assert status & (1 << isa.ST_BUSY)
    assert status & (1 << isa.ST_RUNNING)
    await host.halt()
    await host.transact(
        isa.CMD_WRITE_CTRL, 0, (1 << isa.CTRL_CLR_IRQ) | (1 << isa.CTRL_IRQ_EN)
    )
    status = await host.status()
    assert not (status & (1 << isa.ST_IRQ))
    _, _, ctrl = await host.transact(isa.CMD_READ_REG, isa.REG_CTRL)
    assert ctrl & 0xFF == (1 << isa.CTRL_IRQ_EN)


@cocotb.test()
async def test_read_reg_map_and_success_echo(dut):
    host = await boot_dut(dut)
    await host.dummy()
    await host.transact(isa.CMD_WRITE_X, 0, 0xABCD)
    await host.transact(isa.CMD_WRITE_Y, 0, 0x1234)
    code, addr, data = await host.transact(isa.CMD_READ_REG, isa.REG_X)
    assert code == isa.CMD_READ_REG
    assert addr == isa.REG_X
    assert data == 0xABCD
    _, _, data = await host.transact(isa.CMD_READ_REG, isa.REG_Y)
    assert data == 0x1234
    _, _, data = await host.transact(isa.CMD_READ_REG, isa.REG_OSR)
    assert data == 0
    _, _, data = await host.transact(isa.CMD_READ_REG, isa.REG_ISR)
    assert data == 0
