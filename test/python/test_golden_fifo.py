# SPDX-License-Identifier: Apache-2.0
"""Golden-model TX/RX FIFOs. SPEC §3.2 / §4.7 / §4.8 / §5.4."""

from sim import isa


def test_fifo_depth_and_flags(host):
    assert host.model.status() & (1 << isa.ST_TX_EMPTY)
    assert host.model.status() & (1 << isa.ST_RX_EMPTY)
    for i in range(4):
        host.transact(isa.CMD_PUSH_TX, 0, 0xA000 + i)
    assert host.model.tx_count == 4
    assert host.model.status() & (1 << isa.ST_TX_FULL)
    assert not (host.model.status() & (1 << isa.ST_TX_EMPTY))


def _arm(host):
    host.set_run(1)
    host.step()
    assert host.model._core_run() == 0


def _pull_one(host):
    """Halt, rewind PC, execute one non-blocking PULL, return OSR."""
    host.halt()
    host.model.pc = 0
    host.load_imem_direct([isa.insn_pull(0)])
    _arm(host)
    host.clocks(1)
    word = host.model.osr
    host.halt()
    return word


def test_fifo_order_and_pointer_wrap(host):
    pulled = []
    for i in range(8):
        word = 0x0100 + i
        if host.model.tx_count == isa.FIFO_DEPTH:
            pulled.append(_pull_one(host))
        host.transact(isa.CMD_PUSH_TX, 0, word)
    while host.model.tx_count:
        pulled.append(_pull_one(host))
    assert pulled == [0x0100 + i for i in range(8)]


def test_fifo_order_simple(host):
    words = [0x1111, 0x2222, 0x3333, 0x4444]
    for w in words:
        host.transact(isa.CMD_PUSH_TX, 0, w)
    pulled = [_pull_one(host) for _ in words]
    assert pulled == words


def test_drain_empty_pop_sets_err(host):
    host.model.isr = 0x55AA
    host.load_imem_direct([isa.insn_push(0, 0)])
    _arm(host)
    host.clocks(1)
    host.halt()
    code, _, data = host.transact(isa.CMD_POP_RX)
    assert code == isa.CMD_POP_RX
    assert data == 0x55AA
    code, _, data = host.transact(isa.CMD_POP_RX)
    assert code == isa.RESP_ERR
    assert host.model.rx_count == 0
    assert host.model.err_flag == 1


def test_block_pull_unblocked_by_host_push(host):
    host.load_imem_direct([isa.insn_pull(1), isa.NOP])
    _arm(host)
    host.clocks(6)
    assert host.model.seq_phase == "pull"
    host.transact(isa.CMD_PUSH_TX, 0, 0xBEEF)
    host.clocks(2)
    assert host.model.osr == 0xBEEF
    assert host.model.tx_count == 0


def test_host_push_and_core_pull_same_window(host):
    host.load_imem_direct([isa.insn_pull(1)])
    _arm(host)
    host.clocks(4)
    assert host.model.seq_phase == "pull"
    host.transact(isa.CMD_PUSH_TX, 0, 0x7777)
    host.clocks(2)
    assert host.model.osr == 0x7777
    assert host.model.tx_count == 0


def test_core_push_and_host_pop(host):
    host.model.isr = 0x8888
    host.load_imem_direct([isa.insn_push(0, 0)])
    _arm(host)
    host.clocks(1)
    host.halt()
    assert host.model.rx_count == 1
    code, _, data = host.transact(isa.CMD_POP_RX)
    assert code == isa.CMD_POP_RX
    assert data == 0x8888
    assert host.model.rx_count == 0


def test_fifo_irq_en_raises_sticky(host):
    host.transact(isa.CMD_WRITE_CTRL, 0, 1 << isa.CTRL_FIFO_IRQ_EN)
    host.model.isr = 0x1
    host.load_imem_direct([isa.insn_push(0, 0)])
    _arm(host)
    host.clocks(2)
    assert host.model.rx_count == 1
    assert host.model.irq_sticky == 1
    assert host.model.status() & (1 << isa.ST_IRQ)


def test_irq_clear_only_selected_fifo(host):
    host.transact(isa.CMD_PUSH_TX, 0, 1)
    host.model._rx_push(2)
    host.load_imem_direct([isa.insn_irq(clr=1, idx=isa.IRQ_CLR_RX)])
    _arm(host)
    host.clocks(1)
    assert host.model.rx_count == 0
    assert host.model.tx_count == 1
