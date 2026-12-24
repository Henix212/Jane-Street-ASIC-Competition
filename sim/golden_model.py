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
        self.ena = 0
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
        self.seq_phase = "halt"  # halt | fetch | bits | delay | wait | pull
        self.delay_left = 0
        self.bits_left = 0
        self.cur_insn = 0
        self.next_pc = 0
        self.insn_delay = 0

        self._drive_reset_pads()

    # --- one clk ---
    def step(self, ui_in, uio_in, ena=1):
        """Advance one posedge clk. Drive pads from current state after the edge."""
        self.ena = 1 if ena else 0
        if not self.ena:
            self.power_down()
            return
        if not self.rst_n:
            self._drive_reset_pads()
            return

        self._sync_inputs(ui_in, uio_in)
        self._spi_tick()
        self._update_irq_sources()
        self._sequencer_tick()
        self._update_irq_sources()
        self._pads()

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
            "y": self.y & 0xFFFF,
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
            "seq_phase": self.seq_phase,
        }

    def status(self):
        """SPEC §5.6 STATUS[7:0]."""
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
            running = (self.ui_sync2 >> 3) & 1  # synchronized CORE_RUN
        if running:
            s |= 1 << isa.ST_BUSY
            s |= 1 << isa.ST_RUNNING

        if self.irq_sticky:
            s |= 1 << isa.ST_IRQ
        if self.err_flag:
            s |= 1 << isa.ST_ERR
        return s

    def read_reg(self, addr):
        """SPEC §5.4 READ_REG: return 16-bit RESP_DATA."""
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

    # --- internals ---
    def _sync_inputs(self, ui_in, uio_in):
        """2-FF sync into clk. Consumers must use *_sync2 only. SPEC §3.1."""
        ui_in &= 0xFF
        uio_in &= 0xFF

        old_ui_sync1 = self.ui_sync1
        old_uio_sync1 = self.uio_sync1

        self.ui_sync1 = ui_in
        self.uio_sync1 = uio_in
        self.ui_sync2 = old_ui_sync1
        self.uio_sync2 = old_uio_sync1

        # BANK_SEL is synchronized and consumed; unused by ISA.
        _ = (self.ui_sync2 >> 6) & 0x3

    def _core_run(self):
        return (self.ui_sync2 >> 3) & 1

    def _spi_tick(self):
        """Oversampled SPI Mode 0 slave. SPEC §5.1 / §5.5."""
        clk = (self.ui_sync2 >> 0) & 1
        mosi = (self.ui_sync2 >> 1) & 1
        cs_n = (self.ui_sync2 >> 2) & 1

        cs_fall = self.spi_prev_cs_n == 1 and cs_n == 0
        cs_rise = self.spi_prev_cs_n == 0 and cs_n == 1
        clk_rise = self.spi_prev_clk == 0 and clk == 1
        clk_fall = self.spi_prev_clk == 1 and clk == 0

        if cs_fall:
            self.spi_in_frame = 1
            self.spi_bit_cnt = 0
            self.spi_mosi_shift = 0
            self.spi_miso_shift = self.spi_next_resp & isa.SPI_FRAME_MASK

        if self.spi_in_frame and cs_n == 0:
            if clk_rise:
                self.spi_mosi_shift = (
                    (self.spi_mosi_shift << 1) | mosi
                ) & isa.SPI_FRAME_MASK
                self.spi_bit_cnt += 1
            if clk_fall:
                self.spi_miso_shift = (
                    self.spi_miso_shift << 1
                ) & isa.SPI_FRAME_MASK

        if cs_rise:
            if self.spi_in_frame and self.spi_bit_cnt == isa.SPI_FRAME_BITS:
                cmd, addr, data = isa.decode_spi(self.spi_mosi_shift)
                self._commit_spi(cmd, addr, data)
            self.spi_in_frame = 0
            self.spi_bit_cnt = 0

        self.spi_prev_clk = clk
        self.spi_prev_cs_n = cs_n

    def _tx_push(self, word):
        if self.tx_count == isa.FIFO_DEPTH:
            self.err_flag = 1
            return False
        self.tx_fifo[self.tx_wr] = word & 0xFFFF
        self.tx_wr = (self.tx_wr + 1) % isa.FIFO_DEPTH
        self.tx_count += 1
        return True

    def _tx_pop(self):
        if self.tx_count == 0:
            self.err_flag = 1
            return 0
        word = self.tx_fifo[self.tx_rd] & 0xFFFF
        self.tx_rd = (self.tx_rd + 1) % isa.FIFO_DEPTH
        self.tx_count -= 1
        return word

    def _rx_push(self, word):
        if self.rx_count == isa.FIFO_DEPTH:
            self.err_flag = 1
            return False
        self.rx_fifo[self.rx_wr] = word & 0xFFFF
        self.rx_wr = (self.rx_wr + 1) % isa.FIFO_DEPTH
        self.rx_count += 1
        return True

    def _rx_pop(self):
        if self.rx_count == 0:
            self.err_flag = 1
            return 0
        word = self.rx_fifo[self.rx_rd] & 0xFFFF
        self.rx_rd = (self.rx_rd + 1) % isa.FIFO_DEPTH
        self.rx_count -= 1
        return word

    def _soft_reset(self):
        """SPEC §5.7 SOFT_RESET: keep IMEM, CLK_DIV, CTRL, syncs, SPI."""
        self.pc = 0
        self.imem_ptr = 0
        self.osr = 0
        self.isr = 0
        self.x = 0
        self.y = 0
        self.jmp_pin = 0
        self.pinmode = 0
        self.uio_out_shadow = 0
        self.uio_oe_shadow = 0
        self.osr_empty = 1
        self.isr_full = 0
        self.isr_count = 0
        self.irq_sticky = 0
        self.err_flag = 0
        self.tx_fifo = [0] * isa.FIFO_DEPTH
        self.rx_fifo = [0] * isa.FIFO_DEPTH
        self.tx_wr = self.tx_rd = 0
        self.rx_wr = self.rx_rd = 0
        self.tx_count = 0
        self.rx_count = 0
        self.div_cnt = 0
        self.seq_phase = "halt"
        self.delay_left = 0
        self.bits_left = 0
        self.cur_insn = 0
        self.next_pc = 0
        self.insn_delay = 0

    def _commit_spi(self, cmd, addr, data):
        """Apply one 24-bit host command and load spi_next_resp. SPEC §5.4 / §5.5."""
        cmd &= 0xF
        addr &= 0xF
        data &= 0xFFFF
        core_run = self._core_run()
        err = 0
        resp_addr = addr
        resp_data = 0

        halted_only = cmd in (
            isa.CMD_WRITE_IMEM,
            isa.CMD_SET_IMEM_PTR,
            isa.CMD_WRITE_CLK_DIV,
            isa.CMD_WRITE_X,
            isa.CMD_WRITE_Y,
            isa.CMD_WRITE_PINMODE,
        )
        if halted_only and core_run:
            err = 1
        elif cmd == isa.CMD_STATUS:
            resp_data = self.status() & 0xFF
        elif cmd == isa.CMD_WRITE_IMEM:
            self.imem[self.imem_ptr] = data
            self.imem_ptr = (self.imem_ptr + 1) & 0x1F
            resp_data = data
        elif cmd == isa.CMD_READ_IMEM:
            resp_data = self.imem[self.imem_ptr] & 0xFFFF
            self.imem_ptr = (self.imem_ptr + 1) & 0x1F
        elif cmd == isa.CMD_SET_IMEM_PTR:
            self.imem_ptr = data & 0x1F
            resp_addr = 0
            resp_data = self.imem_ptr
        elif cmd == isa.CMD_WRITE_CLK_DIV:
            self.clk_div = data
            resp_data = data
        elif cmd == isa.CMD_PUSH_TX:
            if not self._tx_push(data):
                err = 1
            else:
                resp_data = self.status() & 0xFF
        elif cmd == isa.CMD_POP_RX:
            if self.rx_count == 0:
                err = 1
            else:
                resp_data = self._rx_pop()
        elif cmd == isa.CMD_WRITE_CTRL:
            ctrl = data & 0x1F
            if ctrl & (1 << isa.CTRL_CLR_ERR):
                self.err_flag = 0
            if ctrl & (1 << isa.CTRL_CLR_IRQ):
                self.irq_sticky = 0
            ctrl &= ~((1 << isa.CTRL_CLR_ERR) | (1 << isa.CTRL_CLR_IRQ))
            self.ctrl = ctrl
            resp_data = self.ctrl & 0xFF
        elif cmd == isa.CMD_READ_REG:
            if addr > isa.REG_PINMODE:
                self.err_flag = 1
                err = 1
            else:
                resp_data = self.read_reg(addr) & 0xFFFF
        elif cmd == isa.CMD_SOFT_RESET:
            if data == isa.SOFT_RESET_MAGIC:
                self._soft_reset()
                resp_data = self.status() & 0xFF
            else:
                err = 1
        elif cmd == isa.CMD_WRITE_X:
            self.x = data
            resp_data = data
        elif cmd == isa.CMD_WRITE_Y:
            self.y = data
            resp_data = data
        elif cmd == isa.CMD_WRITE_PINMODE:
            self.pinmode = data & 0xFF
            resp_data = self.pinmode
        else:
            err = 1

        if err:
            self.err_flag = 1
            resp_code = isa.RESP_ERR
            resp_addr = addr
            resp_data = self.status() & 0xFF
        else:
            resp_code = cmd

        self.spi_next_resp = isa.encode_spi(resp_code, resp_addr, resp_data)

    def _update_irq_sources(self):
        if (self.ctrl & (1 << isa.CTRL_ERR_IRQ_EN)) and self.err_flag:
            self.irq_sticky = 1
        if (self.ctrl & (1 << isa.CTRL_FIFO_IRQ_EN)) and self.rx_count:
            self.irq_sticky = 1

    def _pc_inc(self, pc=None):
        if pc is None:
            pc = self.pc
        return (pc + 1) & 0x1F

    def _div_tick(self):
        """One divided tick every (CLK_DIV+1) clocks. SPEC §3.1."""
        if self.div_cnt == 0:
            self.div_cnt = self.clk_div & 0xFFFF
            return True
        self.div_cnt -= 1
        return False

    def _finish_after_action(self, delay, next_pc):
        self.insn_delay = delay & 0x1F
        self.next_pc = next_pc & 0x1F
        if self.insn_delay:
            self.delay_left = self.insn_delay
            self.seq_phase = "delay"
        else:
            self.pc = self.next_pc
            self.seq_phase = "fetch"

    def _pin_sample(self, pin_sel):
        pin_sel &= 0xF
        if pin_sel <= 7:
            return (self.uio_sync2 >> pin_sel) & 1
        if pin_sel == 8:
            return (self.ui_sync2 >> 4) & 1
        if pin_sel == 9:
            return (self.ui_sync2 >> 5) & 1
        return 0

    def _in_sample(self, src):
        src &= 0x7
        if src == isa.IN_UIO0:
            return (self.uio_sync2 >> 0) & 1
        if src == isa.IN_UIO1:
            return (self.uio_sync2 >> 1) & 1
        if src == isa.IN_UIO_Y:
            return (self.uio_sync2 >> (self.y & 0x7)) & 1
        if src == isa.IN_PROTO0:
            return (self.ui_sync2 >> 4) & 1
        if src == isa.IN_PROTO1:
            return (self.ui_sync2 >> 5) & 1
        if src == isa.IN_UIO_X:
            return (self.uio_sync2 >> (self.x & 0x7)) & 1
        return 0

    def _add_isr_count(self, count):
        total = self.isr_count + count
        if total > 31:
            self.isr_count = 16
            self.isr_full = 1
        elif total >= 16:
            self.isr_full = 1
            self.isr_count = total - 16
        else:
            self.isr_count = total

    def _out_bit(self, dst, bit):
        dst &= 0x7
        if dst == isa.OUT_RESERVED:
            dst = isa.OUT_UIO0
        bit &= 1
        if dst == isa.OUT_UIO0:
            self.uio_out_shadow = (self.uio_out_shadow & ~0x01) | bit
        elif dst == isa.OUT_UIO1:
            self.uio_out_shadow = (self.uio_out_shadow & ~0x02) | (bit << 1)
        elif dst == isa.OUT_UIO_Y:
            idx = self.y & 0x7
            self.uio_out_shadow = (self.uio_out_shadow & ~(1 << idx)) | (bit << idx)
        elif dst == isa.OUT_UIO_X:
            idx = self.x & 0x7
            self.uio_out_shadow = (self.uio_out_shadow & ~(1 << idx)) | (bit << idx)
        elif dst == isa.OUT_OE0:
            self.uio_oe_shadow = (self.uio_oe_shadow & ~0x01) | bit
            self.uio_out_shadow &= ~0x01
        elif dst == isa.OUT_OE_Y:
            idx = self.y & 0x7
            self.uio_oe_shadow = (self.uio_oe_shadow & ~(1 << idx)) | (bit << idx)
            self.uio_out_shadow &= ~(1 << idx)
        elif dst == isa.OUT_OE_X:
            idx = self.x & 0x7
            self.uio_oe_shadow = (self.uio_oe_shadow & ~(1 << idx)) | (bit << idx)
            self.uio_out_shadow &= ~(1 << idx)
        self.osr = ((self.osr << 1) & 0xFFFF)

    def _wait_sample(self):
        """Return True if WAIT pin matches POL. SPEC §4.4."""
        operands = self.cur_insn & 0xFF
        pol = (operands >> 7) & 1
        pin_sel = (operands >> 3) & 0xF
        return self._pin_sample(pin_sel) == pol

    def _exec_insn(self, word):
        """Start / continue one instruction. SPEC §4."""
        opcode, delay, operands = isa.decode_insn(word)
        self.cur_insn = word & 0xFFFF
        self.insn_delay = delay

        if opcode == isa.OP_WAIT:
            self.seq_phase = "wait"
            if self._wait_sample():
                self._finish_after_action(delay, self._pc_inc())
            return

        if opcode == isa.OP_IN:
            src = (operands >> 5) & 0x7
            count = isa.effective_count(operands & 0x1F)
            sample = self._in_sample(src)
            self.isr = ((self.isr << 1) | sample) & 0xFFFF
            self.bits_left = count - 1
            if self.bits_left == 0:
                self._add_isr_count(count)
                self._finish_after_action(delay, self._pc_inc())
            else:
                self.seq_phase = "bits"
            return

        if opcode == isa.OP_OUT:
            dst = (operands >> 5) & 0x7
            count = isa.effective_count(operands & 0x1F)
            bit = (self.osr >> 15) & 1
            self._out_bit(dst, bit)
            self.bits_left = count - 1
            if self.bits_left == 0:
                self.osr_empty = 1
                self._finish_after_action(delay, self._pc_inc())
            else:
                self.seq_phase = "bits"
            return

        if opcode == isa.OP_PULL:
            block = (operands >> 7) & 1
            if self.tx_count:
                self.osr = self._tx_pop()
                self.osr_empty = 0
                self._finish_after_action(delay, self._pc_inc())
            elif block:
                self.seq_phase = "pull"
            else:
                self.osr = 0
                self.err_flag = 1
                self.osr_empty = 1
                self._finish_after_action(delay, self._pc_inc())
            return

        if opcode == isa.OP_JMP:
            cond = (operands >> 5) & 0x7
            addr = operands & 0x1F
            taken = False
            if cond == isa.JMP_ALWAYS:
                taken = True
            elif cond == isa.JMP_X_ZERO:
                taken = self.x == 0
            elif cond == isa.JMP_Y_ZERO:
                taken = self.y == 0
            elif cond == isa.JMP_DJNZ_X:
                if self.x != 0:
                    self.x = (self.x - 1) & 0xFFFF
                    taken = True
            elif cond == isa.JMP_PIN_HIGH:
                taken = self._pin_sample(self.jmp_pin) == 1
            elif cond == isa.JMP_PIN_LOW:
                taken = self._pin_sample(self.jmp_pin) == 0
            elif cond == isa.JMP_OSR_EMPTY:
                taken = self.osr_empty == 1
            elif cond == isa.JMP_DJNZ_Y:
                if self.y != 0:
                    self.y = (self.y - 1) & 0xFFFF
                    taken = True
            next_pc = addr if taken else self._pc_inc()
            self._finish_after_action(delay, next_pc)
            return

        if opcode == isa.OP_PUSH:
            if_full = (operands >> 7) & 1
            clr = (operands >> 6) & 1
            if if_full and not self.isr_full:
                self._finish_after_action(delay, self._pc_inc())
                return
            if self._rx_push(self.isr):
                if clr:
                    self.isr = 0
                    self.isr_full = 0
                    self.isr_count = 0
            self._finish_after_action(delay, self._pc_inc())
            return

        if opcode == isa.OP_SET:
            dest = (operands >> 5) & 0x7
            data = operands & 0x1F
            if dest == isa.SET_OUT_LO:
                self.uio_out_shadow = (self.uio_out_shadow & 0xE0) | data
            elif dest == isa.SET_OE_LO:
                self.uio_oe_shadow = (self.uio_oe_shadow & 0xE0) | data
                self.uio_out_shadow &= 0xE0
            elif dest == isa.SET_OUT_HI:
                self.uio_out_shadow = (self.uio_out_shadow & 0x1F) | (
                    (data & 0x7) << 5
                )
            elif dest == isa.SET_OE_HI:
                self.uio_oe_shadow = (self.uio_oe_shadow & 0x1F) | (
                    (data & 0x7) << 5
                )
                self.uio_out_shadow &= 0x1F
            elif dest == isa.SET_X:
                self.x = data
            elif dest == isa.SET_Y:
                self.y = data
            elif dest == isa.SET_JMP_PIN:
                self.jmp_pin = data & 0xF
            elif dest == isa.SET_POKE:
                idx = data & 0x7
                val = (data >> 3) & 1
                self.uio_out_shadow = (
                    self.uio_out_shadow & ~(1 << idx)
                ) | (val << idx)
            self._finish_after_action(delay, self._pc_inc())
            return

        if opcode == isa.OP_IRQ:
            clr = (operands >> 7) & 1
            set_ = (operands >> 6) & 1
            idx = (operands >> 3) & 0x7
            if clr:
                if idx == isa.IRQ_SOFT:
                    self.irq_sticky = 0
                elif idx == isa.IRQ_ERR:
                    self.err_flag = 0
                elif idx == isa.IRQ_CLR_RX:
                    self.rx_wr = self.rx_rd = 0
                    self.rx_count = 0
                    self.isr_full = 0
                    self.isr_count = 0
                elif idx == isa.IRQ_CLR_TX:
                    self.tx_wr = self.tx_rd = 0
                    self.tx_count = 0
                elif idx == isa.IRQ_CLR_IRQ:
                    self.irq_sticky = 0
            elif set_:
                if idx == isa.IRQ_SOFT:
                    self.irq_sticky = 1
                elif idx == isa.IRQ_ERR:
                    self.err_flag = 1
            self._finish_after_action(delay, self._pc_inc())
            return

        self._finish_after_action(delay, self._pc_inc())

    def _continue_bits(self):
        opcode, delay, operands = isa.decode_insn(self.cur_insn)
        if opcode == isa.OP_IN:
            src = (operands >> 5) & 0x7
            sample = self._in_sample(src)
            self.isr = ((self.isr << 1) | sample) & 0xFFFF
            self.bits_left -= 1
            if self.bits_left == 0:
                self._add_isr_count(isa.effective_count(operands & 0x1F))
                self._finish_after_action(delay, self._pc_inc())
        elif opcode == isa.OP_OUT:
            dst = (operands >> 5) & 0x7
            bit = (self.osr >> 15) & 1
            self._out_bit(dst, bit)
            self.bits_left -= 1
            if self.bits_left == 0:
                self.osr_empty = 1
                self._finish_after_action(delay, self._pc_inc())

    def _sequencer_tick(self):
        """SPEC §3.4 occupancy. WAIT/PULL stall every clk; DELAY on ticks."""
        if not self._core_run():
            return

        if self.seq_phase == "halt":
            self.seq_phase = "fetch"

        # Divider runs while CORE_RUN, including WAIT / blocking PULL stalls.
        tick = self._div_tick()

        if self.seq_phase == "wait":
            if self._wait_sample():
                _, delay, _ = isa.decode_insn(self.cur_insn)
                self._finish_after_action(delay, self._pc_inc())
            return

        if self.seq_phase == "pull":
            if self.tx_count:
                _, delay, _ = isa.decode_insn(self.cur_insn)
                self.osr = self._tx_pop()
                self.osr_empty = 0
                self._finish_after_action(delay, self._pc_inc())
            return

        if not tick:
            return

        if self.seq_phase == "delay":
            self.delay_left -= 1
            if self.delay_left == 0:
                self.pc = self.next_pc
                self.seq_phase = "fetch"
            return

        if self.seq_phase == "bits":
            self._continue_bits()
            return

        # fetch / start instruction at PC
        self._exec_insn(self.imem[self.pc] & 0xFFFF)

    def _pads(self):
        """PINMODE clamp, OE vs data, uo_out mix. SPEC §2 / §5.6."""
        if not self.rst_n:
            self._drive_reset_pads()
            return

        oe = self.uio_oe_shadow & 0xFF
        shadow = self.uio_out_shadow & 0xFF
        pinmode = self.pinmode & 0xFF
        pad_out = 0
        for i in range(8):
            if (pinmode >> i) & 1:
                bit = 0
            else:
                bit = (shadow >> i) & 1
            pad_out |= bit << i

        self.uio_oe = oe
        self.uio_out = pad_out

        miso = (self.spi_miso_shift >> 23) & 1
        irq_out = 1 if (self.irq_sticky and (self.ctrl & (1 << isa.CTRL_IRQ_EN))) else 0
        busy = self._core_run()
        err = 1 if self.err_flag else 0
        debug = self.pc & 0xF

        self.uo_out = (
            (miso << 0)
            | (irq_out << 1)
            | (busy << 2)
            | (err << 3)
            | (debug << 4)
        )

    # pad outputs
    uo_out = 0
    uio_out = 0
    uio_oe = 0
