# SPDX-License-Identifier: Apache-2.0
"""Cycle-accurate golden model for SPEC.md rev 0.5. Oracle for cocotb."""

from sim import isa


class GoldenModel:
    def __init__(self):
        self.power_down()

    # --- lifecycle ---
    def power_down(self):
        """Deselect: wipe all state, IMEM included."""
        self.rst_n = 0
        self._init_state(clear_imem=True)

    def reset(self, rst_n):
        """Hard reset. IMEM is not cleared."""
        self.rst_n = 1 if rst_n else 0
        if not self.rst_n:
            self._init_state(clear_imem=False)

    def _init_state(self, clear_imem):
        # SPEC §5.7: rst_n keeps IMEM; power-down / first boot does not.
        if clear_imem or not hasattr(self, "imem"):
            self.imem = [0] * isa.IMEM_WORDS

        # Sequencer / host regs
        self.pc = 0
        self.imem_ptr = 0
        self.osr = 0
        self.isr = 0
        self.x = 0
        self.y = 0
        self.clk_div = 0
        self.ctrl = 0
        self.jmp_pin = 0
        self.pinmode = 0
        self.uio_out_shadow = 0
        self.uio_oe_shadow = 0
        self.osr_empty = 1
        self.isr_full = 0
        self.isr_count = 0
        self.irq_sticky = 0
        self.err_flag = 0

        # FIFOs: empty, ptrs 0
        self.tx_fifo = [0] * isa.FIFO_DEPTH
        self.rx_fifo = [0] * isa.FIFO_DEPTH
        self.tx_wr = self.tx_rd = 0
        self.rx_wr = self.rx_rd = 0
        self.tx_count = 0
        self.rx_count = 0

        # 2-FF syncs start at 0 until pins propagate
        self.ui_sync1 = self.ui_sync2 = 0
        self.uio_sync1 = self.uio_sync2 = 0

        # SPI shifter idle, first MISO response = 0
        self.spi_bit_cnt = 0
        self.spi_mosi_shift = 0
        self.spi_miso_shift = 0
        self.spi_next_resp = 0
        self.spi_prev_clk = 0
        self.spi_prev_cs_n = 1
        self.spi_in_frame = 0

        # Sequencer occupancy
        self.div_cnt = 0
        self.seq_phase = "halt"   # halt | action | delay | wait | pull
        self.delay_left = 0
        self.bits_left = 0
        self.cur_insn = 0

        self._drive_reset_pads()

    # --- one clk ---
    def step(self, ui_in, uio_in, ena=1):
        """Advance one posedge clk. Drive pads from current state after the edge."""
        if not self.rst_n:
            self._drive_reset_pads()
            return
        # TODO: 2-FF sync, SPI slave, sequencer, pads
        raise NotImplementedError

    def _drive_reset_pads(self):
        self.uo_out = 0
        self.uio_out = 0
        self.uio_oe = 0

    # --- observation ---
    def snapshot(self):
        """Debug/compare dict for cocotb."""
        return {
            "pc": self.pc & 0x1F,
            "x": self.x & 0xFFFF,
            "y": self.x & 0xFFFF,
            "osr": self.osr & 0xFFFF,
            "isr": self.isr & 0xFFFF,
            "clk_div": self.clk_div & 0xFFFF,
            "imem_ptr": self.imem_ptr & 0x1F,
            "ctrl": self.ctrl & 0xFF,
            "pinmode": self.pinmode & 0xFF,
            "jmp_pin": self.jmp_pin & 0xF,
            "osr_empty": self.osr_empty & 1,
            "isr_full": self.isr_full & 1,
            "isr_count": self.isr_count & 0x1F,
            "irq_sticky": self.irq_sticky & 1,
            "err_flag": self.err_flag & 1,
            "tx_count": self.tx_count,
            "rx_count": self.rx_count,
            "tx_fifo": list(self.tx_fifo),
            "rx_fifo": list(self.rx_fifo),
            "status": self.status(),
            "uo_out": self.uo_out & 0xFF,
            "uio_out": self.uio_out & 0xFF,
            "uio_oe": self.uio_oe & 0xFF,
        }


    def status(self):
        """""SPEC §5.6 STATUS[7:0]"""""
        s = 0
        if self.tx_count == 0:
            s |= 1 << isa.ST_TX_EMPTY
        if self.tx_count == isa.FIFO_DEPTH:
            s |= 1 << isa.ST_TX_FULL
        if self.rx_count == 0:
            s |= 1 << isa.ST_RX_EMPTY
        if self.rx_count == isa.FIFO_DEPTH:
            s |= 1 << isa.ST_RX_FULL

        running = 0
        if self.rst_n:
            running = (self.ui_sync2 >> 3) & 1 # synchronized CORE_RUN
        if running:
            s |= 1 << isa.ST_BUSY
            s |= 1 << isa.ST_RUNNING

        if self.irq_sticky:
            s |= 1 << isa.ST_IRQ
        if self.err_flag:
            s |= 1 << isa.ST_ERR
        return s

    def read_reg(self, addr):
        """SPEC §5.4 READ_REG: return 16-bit RESP_DATA"""
        addr &= 0xF

        if addr == isa.REG_STATUS:
            return self.status() & 0xFF
        if addr == isa.REG_CTRL:
            return self.ctrl & 0xFF
        if addr == isa.REG_CLK_DIV:
            return self.clk_div & 0xFFFF
        if addr == isa.REG_IMEM_PTR:
            return self.imem_ptr & 0x1F
        if addr == isa.REG_PC:
            return self.pc & 0x1F
        if addr == isa.REG_X:
            return self.x & 0xFFFF
        if addr == isa.REG_Y:
            return self.y & 0xFFFF
        if addr == isa.REG_OSR:
            return self.osr & 0xFFFF
        if addr == isa.REG_ISR:
            return self.isr & 0xFFFF
        if addr == isa.REG_PINMODE:
            return self.pinmode & 0xFF

        self.err_flag = 1
        return 0

    # --- internals (stubs) ---
    def _sync_inputs(self, ui_in, uio_in):
        raise NotImplementedError

    def _spi_tick(self):
        raise NotImplementedError

    def _commit_spi(self, cmd, addr, data):
        raise NotImplementedError

    def _sequencer_tick(self):
        raise NotImplementedError

    def _exec_insn(self, word):
        raise NotImplementedError

    def _wait_sample(self):
        raise NotImplementedError

    def _pads(self):
        """PINMODE clamp, OE vs data, uo_out mix."""
        raise NotImplementedError

    # pad outputs
    uo_out = 0
    uio_out = 0
    uio_oe = 0
