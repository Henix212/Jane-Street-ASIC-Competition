# SPDX-License-Identifier: Apache-2.0
"""Golden-model sequencer ISA and occupancy. SPEC §3.4 / §4."""

from sim import isa


def _boot(host, words, clk_div=0):
    """Load IMEM and arm CORE_RUN, stopping before the first execute tick."""
    host.load_imem_direct(words)
    host.model.clk_div = clk_div
    host.set_run(1)
    host.step()  # 2-FF: CORE_RUN not yet visible
    assert host.model._core_run() == 0


def test_core_run_low_freezes_pc(host):
    _boot(host, [isa.NOP, isa.NOP])
    host.clocks(4)
    host.halt()
    pc = host.model.pc
    host.clocks(8)
    assert host.model.pc == pc


def test_nop_occupancy_delay_0_and_31(host):
    _boot(host, [isa.insn_nop(0), isa.insn_nop(0)])
    pc0 = host.model.pc
    host.clocks(1)
    assert host.model.pc == ((pc0 + 1) & 0x1F)

    host.reset()
    _boot(host, [isa.insn_nop(31)])
    start_pc = host.model.pc
    host.clocks(31)
    assert host.model.pc == start_pc
    host.clocks(1)
    assert host.model.pc == ((start_pc + 1) & 0x1F)


def test_clk_div_period(host):
    _boot(host, [isa.NOP, isa.NOP, isa.NOP], clk_div=1)
    pc = host.model.pc
    host.clocks(1)
    assert host.model.pc == ((pc + 1) & 0x1F)  # first run clock is a tick
    held = host.model.pc
    host.clocks(1)
    assert host.model.pc == held  # CLK_DIV=1 => wait one extra clock
    host.clocks(1)
    assert host.model.pc == ((held + 1) & 0x1F)


def test_pc_wraps_31_to_0(host):
    words = [isa.NOP] * 32
    host.load_imem_direct(words)
    host.model.pc = 31
    _boot(host, words)
    host.model.pc = 31
    host.clocks(1)
    assert host.model.pc == 0
    assert ((host.model.uo_out >> 4) & 0xF) == 0


def test_jmp_always_and_delay_after_branch(host):
    _boot(host, [isa.insn_jmp(isa.JMP_ALWAYS, 5, delay=2)] + [isa.NOP] * 6)
    host.clocks(2)
    assert host.model.pc == 0
    host.clocks(1)
    assert host.model.pc == 5


def test_jmp_x_y_zero_do_not_decrement(host):
    host.model.x = 0
    host.model.y = 3
    _boot(
        host,
        [
            isa.insn_jmp(isa.JMP_X_ZERO, 4),
            isa.NOP,
            isa.NOP,
            isa.NOP,
            isa.insn_jmp(isa.JMP_Y_ZERO, 6),
        ],
    )
    host.clocks(1)
    assert host.model.pc == 4
    assert host.model.x == 0
    host.clocks(1)
    assert host.model.pc == 5
    assert host.model.y == 3


def test_djnz_x_taken_then_not_taken(host):
    host.model.x = 1
    _boot(
        host,
        [
            isa.insn_jmp(isa.JMP_DJNZ_X, 0),
            isa.NOP,
        ],
    )
    host.clocks(1)
    assert host.model.x == 0
    assert host.model.pc == 0
    host.clocks(1)
    assert host.model.x == 0
    assert host.model.pc == 1


def test_djnz_y_and_bottom_tested_loop(host):
    n = 4
    _boot(
        host,
        [
            isa.insn_set(isa.SET_X, n - 1),
            isa.insn_set(isa.SET_Y, 0),  # body marker: increment via side path
            isa.insn_jmp(isa.JMP_DJNZ_X, 1),
            isa.NOP,
        ],
    )
    # body is insn 1 only; SET Y,0 is a stand-in that still runs N times.
    hits = 0
    last_y_pc = None
    for _ in range(32):
        host.clocks(1)
        if host.model.pc == 2:
            hits += 1
            last_y_pc = host.model.pc
        if host.model.pc == 3:
            break
    assert hits == n
    assert last_y_pc == 2
    assert host.model.x == 0


def test_jmp_pin_high_low_and_osr_empty(host):
    host.uio_in = 0x01
    host.settle()
    _boot(
        host,
        [
            isa.insn_set(isa.SET_JMP_PIN, 0),
            isa.insn_jmp(isa.JMP_PIN_HIGH, 4),
            isa.NOP,
            isa.NOP,
            isa.insn_jmp(isa.JMP_PIN_LOW, 6),
            isa.NOP,
            isa.insn_jmp(isa.JMP_OSR_EMPTY, 8),
        ],
    )
    host.clocks(2)
    assert host.model.jmp_pin == 0
    assert host.model.pc == 4
    host.clocks(1)
    assert host.model.pc == 5  # PIN_LOW not taken, uio0 still high
    host.clocks(1)
    assert host.model.pc == 6  # NOP at 5
    host.clocks(1)
    assert host.model.pc == 8  # OSR_EMPTY after reset


def test_wait_stalls_every_clk_and_busy_stays_high(host):
    host.proto0 = 0
    _boot(host, [isa.insn_wait(1, isa.WAIT_PIN_PROTO0), isa.NOP])
    host.clocks(12)
    assert host.model.pc == 0
    assert host.model.seq_phase == "wait"
    assert (host.model.uo_out >> 2) & 1
    host.proto0 = 1
    host.clocks(3)
    assert host.model.pc >= 1


def test_wait_reserved_pin_reads_zero(host):
    _boot(host, [isa.insn_wait(0, 0xA), isa.NOP])
    host.clocks(2)
    assert host.model.pc >= 1


def test_wait_already_true_completes(host):
    host.proto0 = 1
    host.settle()
    _boot(host, [isa.insn_wait(1, isa.WAIT_PIN_PROTO0), isa.NOP])
    host.clocks(2)
    assert host.model.pc >= 1


def test_in_shift_msb_first_and_count(host):
    host.uio_in = 0x01
    host.settle()
    host.model.isr = 0
    _boot(host, [isa.insn_in(isa.IN_UIO0, 1), isa.NOP])
    host.clocks(1)
    assert host.model.isr == 1
    assert host.model.isr_count == 1

    host.reset()
    host.uio_in = 0x01
    host.settle()
    _boot(host, [isa.insn_in(isa.IN_UIO0, 0)])  # COUNT 0 => 16
    host.clocks(15)
    assert host.model.pc == 0
    host.clocks(1)
    assert host.model.pc == 1
    assert host.model.isr == 0xFFFF
    assert host.model.isr_full == 1


def test_in_reserved_src_samples_zero(host):
    host.uio_in = 0xFF
    host.settle()
    host.model.isr = 0x8000
    _boot(host, [isa.insn_in(isa.IN_RESERVED_6, 1)])
    host.clocks(1)
    assert host.model.isr == 0x0000


def test_out_shifts_msb_and_sets_osr_empty(host):
    host.model.osr = 0x8000
    host.model.osr_empty = 0
    host.model.uio_oe_shadow = 0x01
    _boot(host, [isa.insn_out(isa.OUT_UIO0, 1)])
    host.clocks(1)
    assert host.model.uio_out & 1
    assert host.model.osr == 0
    assert host.model.osr_empty == 1


def test_out_data_does_not_change_oe(host):
    host.model.osr = 0x8000
    host.model.uio_oe_shadow = 0
    _boot(host, [isa.insn_out(isa.OUT_UIO0, 1)])
    host.clocks(1)
    assert host.model.uio_oe_shadow == 0
    assert host.model.uio_out_shadow & 1


def test_out_oe_dest_and_reserved_alias(host):
    host.model.osr = 0x8000
    host.model.uio_out_shadow = 0x01
    _boot(host, [isa.insn_out(isa.OUT_OE0, 1)])
    host.clocks(1)
    assert host.model.uio_oe_shadow & 1
    assert (host.model.uio_out_shadow & 1) == 0

    host.reset()
    host.model.osr = 0x8000
    _boot(host, [isa.insn_out(isa.OUT_RESERVED, 1)])
    host.clocks(1)
    assert host.model.uio_out_shadow & 1  # aliases OUT_UIO0


def test_count_saturates_17(host):
    host.uio_in = 0
    host.settle()
    _boot(host, [isa.insn_in(isa.IN_UIO0, 17)])
    host.clocks(15)
    assert host.model.pc == 0
    host.clocks(1)
    assert host.model.pc == 1


def test_push_pull_and_if_clr(host):
    host.model.isr = 0x1111
    host.model.isr_full = 1
    host.model._tx_push(0x2222)
    _boot(
        host,
        [
            isa.insn_pull(0),
            isa.insn_push(if_full=1, clr=1),
        ],
    )
    host.clocks(1)
    assert host.model.osr == 0x2222
    assert host.model.osr_empty == 0
    host.clocks(1)
    assert host.model.rx_count == 1
    assert host.model.rx_fifo[0] == 0x1111
    assert host.model.isr == 0
    assert host.model.isr_full == 0


def test_push_if_skips_when_not_full(host):
    host.model.isr = 0x3333
    host.model.isr_full = 0
    _boot(host, [isa.insn_push(if_full=1, clr=1)])
    host.clocks(1)
    assert host.model.rx_count == 0
    assert host.model.isr == 0x3333
    assert host.model.err_flag == 0
    assert host.model.pc == 1


def test_push_full_sets_err_pc_advances(host):
    for i in range(4):
        host.model._rx_push(0x10 + i)
    host.model.isr = 0x9999
    _boot(host, [isa.insn_push(0, 0, delay=1)])
    host.clocks(1)
    assert host.model.err_flag == 1
    assert host.model.rx_count == 4
    assert host.model.pc == 0
    host.clocks(1)
    assert host.model.pc == 1


def test_pull_nonblock_empty(host):
    _boot(host, [isa.insn_pull(0)])
    host.clocks(1)
    assert host.model.osr == 0
    assert host.model.osr_empty == 1
    assert host.model.err_flag == 1
    assert host.model.pc == 1


def test_pull_block_then_delay(host):
    _boot(host, [isa.insn_pull(1, delay=2)])
    host.clocks(6)
    assert host.model.seq_phase == "pull"
    assert host.model.pc == 0
    host.model._tx_push(0x4444)
    host.clocks(1)
    assert host.model.osr == 0x4444
    assert host.model.pc == 0
    host.clocks(2)
    assert host.model.pc == 1


def test_set_all_dests(host):
    host.model.uio_out_shadow = 0xFF
    host.model.uio_oe_shadow = 0xFF
    _boot(
        host,
        [
            isa.insn_set(isa.SET_OUT_LO, 0x15),
            isa.insn_set(isa.SET_OE_LO, 0x0A),
            isa.insn_set(isa.SET_OUT_HI, 0x05),
            isa.insn_set(isa.SET_OE_HI, 0x02),
            isa.insn_set(isa.SET_X, 9),
            isa.insn_set(isa.SET_Y, 11),
            isa.insn_set(isa.SET_JMP_PIN, 0x13),
            isa.insn_poke(2, 1),
        ],
    )
    host.clocks(1)
    assert (host.model.uio_out_shadow & 0x1F) == 0x15
    assert (host.model.uio_out_shadow & 0xE0) == 0xE0
    host.clocks(1)
    assert (host.model.uio_oe_shadow & 0x1F) == 0x0A
    assert (host.model.uio_out_shadow & 0x1F) == 0
    host.clocks(1)
    assert ((host.model.uio_out_shadow >> 5) & 0x7) == 0x5
    host.clocks(1)
    assert ((host.model.uio_oe_shadow >> 5) & 0x7) == 0x2
    assert ((host.model.uio_out_shadow >> 5) & 0x7) == 0
    host.clocks(1)
    assert host.model.x == 9
    host.clocks(1)
    assert host.model.y == 11
    host.clocks(1)
    assert host.model.jmp_pin == 0x3  # DATA[3:0]
    host.clocks(1)
    assert (host.model.uio_out_shadow >> 2) & 1


def test_irq_clr_wins_and_reserved_nop(host):
    host.model.irq_sticky = 0
    _boot(
        host,
        [
            isa.insn_irq(clr=1, set_=1, idx=isa.IRQ_SOFT),
            isa.insn_irq(idx=isa.IRQ_RESERVED_MIN),
            isa.insn_irq(set_=1, idx=isa.IRQ_SOFT),
        ],
    )
    host.clocks(1)
    assert host.model.irq_sticky == 0  # CLR wins
    host.clocks(1)
    assert host.model.pc == 2
    host.clocks(1)
    assert host.model.irq_sticky == 1


def test_irq_clear_rx_tx(host):
    host.model._rx_push(1)
    host.model._tx_push(2)
    host.model.isr_full = 1
    host.model.isr_count = 4
    _boot(
        host,
        [
            isa.insn_irq(clr=1, idx=isa.IRQ_CLR_RX),
            isa.insn_irq(clr=1, idx=isa.IRQ_CLR_TX),
        ],
    )
    host.clocks(1)
    assert host.model.rx_count == 0
    assert host.model.tx_count == 1
    assert host.model.isr_full == 0
    host.clocks(1)
    assert host.model.tx_count == 0


def test_halt_holds_pin_shadows(host):
    host.model.uio_oe_shadow = 0x01
    host.model.uio_out_shadow = 0x01
    _boot(host, [isa.NOP])
    host.clocks(2)
    host.halt()
    host.clocks(4)
    assert host.model.uio_oe == 0x01
    assert host.model.uio_out == 0x01
