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
        # TODO: SPEC §5.7 defaults; keep IMEM unless clear_imem
        raise NotImplementedError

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
        """Debug/compare dict: PC, X, Y, FIFOs, STATUS, pins, ..."""
        raise NotImplementedError

    def status(self):
        raise NotImplementedError

    def read_reg(self, addr):
        raise NotImplementedError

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