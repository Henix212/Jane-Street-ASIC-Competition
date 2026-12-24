# SPDX-License-Identifier: Apache-2.0
"""Golden-model host programming SPI. SPEC §3.5 / §5."""

from sim import isa


def test_dummy_frame_returns_zero(host):
    assert host.dummy() == 0


def test_one_frame_miso_lag(host):
    assert host.dummy() == 0
    lagged = host.issue(isa.CMD_STATUS)
    cmd, addr, data = isa.decode_spi(lagged)
    assert cmd == isa.CMD_STATUS
    assert addr == 0
    assert data & 0xFF == 0x05


def test_short_cs_aborts_without_commit(host):
    host.cs_n = 0
    host.spi_clk = 0
    host.settle()
    for _ in range(8):
        host.spi_clk ^= 1
        host.clocks(4)
    host.cs_n = 1
    host.spi_clk = 0
    host.settle()
    assert host.model.imem_ptr == 0
    assert host.model.imem[0] == 0
    assert host.model.err_flag == 0


def test_cs_high_clock_toggle_does_not_shift(host):
    host.cs_n = 1
    for _ in range(8):
        host.spi_clk ^= 1
        host.mosi ^= 1
        host.clocks(4)
    assert host.model.spi_in_frame == 0
    assert host.model.imem_ptr == 0


def test_all_legal_cmds_and_reserved(host):
    host.dummy()
    code, _, data = host.transact(isa.CMD_STATUS)
    assert code == isa.CMD_STATUS
    assert data & 0xFF == 0x05

    code, addr, data = host.transact(isa.CMD_SET_IMEM_PTR, 0xF, 5)
    assert code == isa.CMD_SET_IMEM_PTR
    assert addr == 0  # SPEC §5.3 emit 0
    assert data == 5

    code, _, data = host.transact(isa.CMD_WRITE_IMEM, 0x3, 0xE111)
    assert code == isa.CMD_WRITE_IMEM
    assert data == 0xE111
    assert host.model.imem[5] == 0xE111

    host.transact(isa.CMD_SET_IMEM_PTR, 0, 5)
    code, _, data = host.transact(isa.CMD_READ_IMEM, 0x7, 0)
    assert code == isa.CMD_READ_IMEM
    assert data == 0xE111

    code, _, data = host.transact(isa.CMD_WRITE_CLK_DIV, 0, 0x0012)
    assert data == 0x0012
    assert host.model.clk_div == 0x0012

    code, _, data = host.transact(isa.CMD_PUSH_TX, 0, 0xBEEF)
    assert code == isa.CMD_PUSH_TX
    assert host.model.tx_count == 1

    code, _, data = host.transact(isa.CMD_WRITE_CTRL, 0, 1 << isa.CTRL_IRQ_EN)
    assert data & 0xFF == (1 << isa.CTRL_IRQ_EN)

    for addr, expect in (
        (isa.REG_STATUS, None),
        (isa.REG_CTRL, 1 << isa.CTRL_IRQ_EN),
        (isa.REG_CLK_DIV, 0x0012),
        (isa.REG_PC, 0),
        (isa.REG_PINMODE, 0),
    ):
        code, got_addr, data = host.transact(isa.CMD_READ_REG, addr, 0)
        assert code == isa.CMD_READ_REG
        assert got_addr == addr
        if expect is not None:
            assert data == expect

    code, _, data = host.transact(isa.CMD_WRITE_X, 0, 0xABCD)
    assert data == 0xABCD and host.model.x == 0xABCD
    code, _, data = host.transact(isa.CMD_WRITE_Y, 0, 0x1234)
    assert data == 0x1234 and host.model.y == 0x1234
    code, _, data = host.transact(isa.CMD_WRITE_PINMODE, 0, 0x81)
    assert data == 0x81 and host.model.pinmode == 0x81

    code, _, data = host.transact(isa.CMD_POP_RX, 0, 0)
    assert code == isa.RESP_ERR
    assert host.model.err_flag == 1

    for cmd in range(isa.CMD_RESERVED_MIN, isa.CMD_RESERVED_MAX + 1):
        host.model.err_flag = 0
        code, _, data = host.transact(cmd, 0, 0)
        assert code == isa.RESP_ERR
        assert host.model.err_flag == 1
        assert data & (1 << isa.ST_ERR)


def test_read_reg_reserved_addr_sets_err(host):
    code, _, data = host.transact(isa.CMD_READ_REG, 0xA, 0)
    assert code == isa.RESP_ERR
    assert host.model.err_flag == 1
    assert data & (1 << isa.ST_ERR)


def test_config_writes_refused_while_running(host):
    host.model.imem[0] = 0x1111
    host.start()
    for cmd, data in (
        (isa.CMD_WRITE_IMEM, 0x2222),
        (isa.CMD_SET_IMEM_PTR, 3),
        (isa.CMD_WRITE_CLK_DIV, 4),
        (isa.CMD_WRITE_X, 5),
        (isa.CMD_WRITE_Y, 6),
        (isa.CMD_WRITE_PINMODE, 7),
    ):
        host.model.err_flag = 0
        code, _, _ = host.transact(cmd, 0, data)
        assert code == isa.RESP_ERR
        assert host.model.err_flag == 1
    assert host.model.imem[0] == 0x1111
    assert host.model.clk_div == 0
    assert host.model.pinmode == 0


def test_runtime_cmds_allowed_while_running(host):
    host.load_imem_direct([isa.NOP])
    host.start()
    code, _, _ = host.transact(isa.CMD_PUSH_TX, 0, 0x00AA)
    assert code == isa.CMD_PUSH_TX
    code, _, data = host.transact(isa.CMD_READ_REG, isa.REG_PC, 0)
    assert code == isa.CMD_READ_REG
    code, _, _ = host.transact(isa.CMD_WRITE_CTRL, 0, 0)
    assert code == isa.CMD_WRITE_CTRL
    code, _, _ = host.transact(isa.CMD_STATUS)
    assert code == isa.CMD_STATUS
    host.transact(isa.CMD_SET_IMEM_PTR, 0, 0)  # refused, but READ_IMEM after halt
    host.halt()
    host.transact(isa.CMD_SET_IMEM_PTR, 0, 0)
    host.start()
    code, _, data = host.transact(isa.CMD_READ_IMEM)
    assert code == isa.CMD_READ_IMEM
    assert data == isa.NOP


def test_imem_ptr_wraps(host):
    host.transact(isa.CMD_SET_IMEM_PTR, 0, 31)
    host.transact(isa.CMD_WRITE_IMEM, 0, 0xE001)
    assert host.model.imem[31] == 0xE001
    assert host.model.imem_ptr == 0
    host.transact(isa.CMD_WRITE_IMEM, 0, 0xE002)
    assert host.model.imem[0] == 0xE002


def test_imem_addr_field_ignored(host):
    host.transact(isa.CMD_SET_IMEM_PTR, 0xF, 2)
    host.transact(isa.CMD_WRITE_IMEM, 0xF, 0xE0AA)
    assert host.model.imem[2] == 0xE0AA


def test_push_tx_full_sets_err_no_overwrite(host):
    for i in range(4):
        code, _, _ = host.transact(isa.CMD_PUSH_TX, 0, 0x1000 + i)
        assert code == isa.CMD_PUSH_TX
    assert host.model.tx_count == 4
    snapshot = list(host.model.tx_fifo)
    code, _, data = host.transact(isa.CMD_PUSH_TX, 0, 0xFFFF)
    assert code == isa.RESP_ERR
    assert host.model.tx_count == 4
    assert host.model.tx_fifo == snapshot
    assert data & (1 << isa.ST_TX_FULL)


def test_write_ctrl_clear_bits_self_clear(host):
    host.model.err_flag = 1
    host.model.irq_sticky = 1
    code, _, data = host.transact(
        isa.CMD_WRITE_CTRL,
        0,
        (1 << isa.CTRL_CLR_ERR) | (1 << isa.CTRL_CLR_IRQ) | (1 << isa.CTRL_IRQ_EN),
    )
    assert code == isa.CMD_WRITE_CTRL
    assert host.model.err_flag == 0
    assert host.model.irq_sticky == 0
    assert data & 0xFF == (1 << isa.CTRL_IRQ_EN)
    assert host.model.ctrl == (1 << isa.CTRL_IRQ_EN)


def test_load_sequence_and_imem_readback(host):
    words = [isa.insn_set(isa.SET_X, i) for i in range(8)]
    dummy = host.load_sequence(words, clk_div=3, pinmode=0x02)
    assert dummy == 0
    assert host.model.clk_div == 3
    assert host.model.pinmode == 0x02
    host.transact(isa.CMD_SET_IMEM_PTR, 0, 0)
    for i in range(32):
        code, _, data = host.transact(isa.CMD_READ_IMEM)
        assert code == isa.CMD_READ_IMEM
        expect = words[i] if i < len(words) else isa.NOP
        assert data == expect
