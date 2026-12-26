// SPDX-License-Identifier: Apache-2.0
// LUMEN core. Current RTL is the rev 0.6 sequencer; SPEC rev 1.0 is the lock.

`default_nettype none

module lumen_core (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);

    wire rst_n_int = rst_n && ena;

    wire [7:0] ui_sync;
    wire [7:0] uio_sync;
    wire [7:0] ui_mid;
    wire [7:0] uio_mid;

    sync_2ff #(.WIDTH(8)) u_sync_ui (
        .clk(clk),
        .rst_n(rst_n_int),
        .async_in(ui_in),
        .sync_out(ui_sync),
        .stage1(ui_mid)
    );

    sync_2ff #(.WIDTH(8)) u_sync_uio (
        .clk(clk),
        .rst_n(rst_n_int),
        .async_in(uio_in),
        .sync_out(uio_sync),
        .stage1(uio_mid)
    );

    // Clocked SPI / sequencer sample stage1 so the posedge sees the same pin
    // value that sync_out holds after the edge, matching golden_model.step().
    wire spi_clk = ui_mid[0];
    wire mosi    = ui_mid[1];
    wire cs_n    = ui_mid[2];
    wire core_run = ui_mid[3];
    wire _unused_bank = &{1'b0, ui_sync[7:6], ui_mid[7:6]};
    wire _unused_sync = &{1'b0, ui_sync[5:0], uio_sync};

    wire        miso;
    wire        frame_commit;
    wire [3:0]  cmd_now;
    wire [3:0]  addr_now;
    wire [15:0] data_now;
    wire        frame_valid;
    wire [3:0]  spi_cmd;
    wire [3:0]  spi_addr;
    wire [15:0] spi_data;
    reg  [23:0] resp_frame;
    reg         resp_valid;

    spi_slave u_spi (
        .clk(clk),
        .rst_n(rst_n_int),
        .spi_clk(spi_clk),
        .mosi(mosi),
        .cs_n(cs_n),
        .resp_frame(resp_frame),
        .resp_valid(resp_valid),
        .miso(miso),
        .frame_commit(frame_commit),
        .cmd_now(cmd_now),
        .addr_now(addr_now),
        .data_now(data_now),
        .frame_valid(frame_valid),
        .cmd(spi_cmd),
        .addr(spi_addr),
        .data(spi_data)
    );

    wire _unused_spi = &{1'b0, frame_valid, spi_cmd, spi_addr, spi_data};

    reg  [15:0] clk_div;
    reg  [7:0]  ctrl;
    reg  [7:0]  pinmode;
    reg  [4:0]  imem_ptr;
    reg         err_flag;
    reg         irq_sticky;

    wire [4:0]  pc;
    wire [15:0] osr, isr, x, y;
    wire [3:0]  jmp_pin;
    wire [7:0]  uio_out_shadow, uio_oe_shadow;
    wire        osr_empty, isr_full;
    wire [4:0]  isr_count;
    wire        tx_pop, rx_push, tx_clear, rx_clear;
    wire [15:0] rx_wdata;
    wire        seq_irq_set, seq_irq_clr, seq_err_set, seq_err_clr;

    wire        soft_reset = frame_commit && (cmd_now == 4'h9) && (data_now == 16'hA5A5);
    wire        host_wr_x = frame_commit && (cmd_now == 4'hA) && !core_run;
    wire        host_wr_y = frame_commit && (cmd_now == 4'hB) && !core_run;

    wire [15:0] imem_rdata, imem_hrdata;
    wire        imem_we = frame_commit && (cmd_now == 4'h1) && !core_run;
    wire [4:0]  imem_raddr = soft_reset ? 5'd0 : pc;

    imem u_imem (
        .clk(clk),
        .wipe(!ena),
        .raddr(imem_raddr),
        .rdata(imem_rdata),
        .haddr(imem_ptr),
        .hrdata(imem_hrdata),
        .we(imem_we),
        .waddr(imem_ptr),
        .wdata(data_now)
    );

    wire tx_empty, tx_full, rx_empty, rx_full;
    wire [2:0] tx_count, rx_count;
    wire [15:0] tx_rdata, rx_rdata;
    wire tx_ovf, tx_udf, rx_ovf, rx_udf;

    wire host_tx_push = frame_commit && (cmd_now == 4'h5) && !tx_full;
    wire host_rx_pop  = frame_commit && (cmd_now == 4'h6) && !rx_empty;
    wire tx_empty_seq = tx_empty && !host_tx_push;
    wire [15:0] tx_rdata_seq = tx_empty ? data_now : tx_rdata;
    wire rx_full_seq = rx_full && !host_rx_pop;

    wire fifo_rst_n = rst_n_int && !soft_reset;

    fifo u_tx (
        .clk(clk),
        .rst_n(fifo_rst_n),
        .clear(tx_clear),
        .push(host_tx_push),
        .wdata(data_now),
        .pop(tx_pop),
        .rdata(tx_rdata),
        .empty(tx_empty),
        .full(tx_full),
        .count_out(tx_count),
        .overflow(tx_ovf),
        .underflow(tx_udf)
    );

    fifo u_rx (
        .clk(clk),
        .rst_n(fifo_rst_n),
        .clear(rx_clear),
        .push(rx_push && !rx_full_seq),
        .wdata(rx_wdata),
        .pop(host_rx_pop),
        .rdata(rx_rdata),
        .empty(rx_empty),
        .full(rx_full),
        .count_out(rx_count),
        .overflow(rx_ovf),
        .underflow(rx_udf)
    );

    sequencer u_seq (
        .clk(clk),
        .rst_n(rst_n_int),
        .core_run(core_run),
        .soft_reset(soft_reset),
        .clk_div(clk_div),
        .insn(imem_rdata),
        .ui_sync(ui_mid),
        .uio_sync(uio_mid),
        .tx_empty(tx_empty_seq),
        .tx_rdata(tx_rdata_seq),
        .rx_full(rx_full_seq),
        .host_wr_x(host_wr_x),
        .host_x(data_now),
        .host_wr_y(host_wr_y),
        .host_y(data_now),
        .pc(pc),
        .osr(osr),
        .isr(isr),
        .x(x),
        .y(y),
        .jmp_pin(jmp_pin),
        .uio_out_shadow(uio_out_shadow),
        .uio_oe_shadow(uio_oe_shadow),
        .osr_empty(osr_empty),
        .isr_full(isr_full),
        .isr_count(isr_count),
        .tx_pop(tx_pop),
        .rx_push(rx_push),
        .rx_wdata(rx_wdata),
        .tx_clear(tx_clear),
        .rx_clear(rx_clear),
        .irq_set_soft(seq_irq_set),
        .irq_clr(seq_irq_clr),
        .err_set(seq_err_set),
        .err_clr(seq_err_clr)
    );

    wire [7:0] status = {
        core_run,
        err_flag,
        irq_sticky,
        core_run,
        rx_full,
        rx_empty,
        tx_full,
        tx_empty
    };

    wire [2:0] tx_count_push = tx_count + 3'd1;
    wire [7:0] status_after_tx_push = {
        core_run,
        err_flag,
        irq_sticky,
        core_run,
        rx_full,
        rx_empty,
        (tx_count_push == 3'd4),
        1'b0
    };

    io_mux u_pads (
        .rst_n(rst_n_int),
        .pinmode(pinmode),
        .uio_out_shadow(uio_out_shadow),
        .uio_oe_shadow(uio_oe_shadow),
        .miso(miso),
        .irq_sticky(irq_sticky),
        .irq_en(ctrl[0]),
        .core_run_sync(ui_sync[3]),
        .err_flag(err_flag),
        .pc(pc[3:0]),
        .uio_out(uio_out),
        .uio_oe(uio_oe),
        .uo_out(uo_out)
    );

    wire _unused_seq = &{1'b0, jmp_pin, osr_empty, isr_full, isr_count, tx_ovf, tx_udf,
                         rx_ovf, rx_udf, rx_rdata, _unused_bank, _unused_spi, _unused_sync};

    reg        err_n;
    reg        irq_n;
    reg [7:0]  status_n;
    reg [15:0] resp_data_n;
    reg [3:0]  resp_code_n;
    reg [3:0]  resp_addr_n;
    reg        cmd_err;
    reg [15:0] rd_data;

    always @(*) begin
        rd_data = 16'd0;
        case (addr_now)
            4'h0: rd_data = {8'd0, status};
            4'h1: rd_data = {8'd0, ctrl};
            4'h2: rd_data = clk_div;
            4'h3: rd_data = {11'd0, imem_ptr};
            4'h4: rd_data = {11'd0, pc};
            4'h5: rd_data = x;
            4'h6: rd_data = y;
            4'h7: rd_data = osr;
            4'h8: rd_data = isr;
            4'h9: rd_data = {8'd0, pinmode};
            default: rd_data = 16'd0;
        endcase
    end

    always @(posedge clk) begin
        resp_valid <= 1'b0;
        if (!rst_n_int) begin
            clk_div    <= 16'd0;
            ctrl       <= 8'd0;
            pinmode    <= 8'd0;
            imem_ptr   <= 5'd0;
            err_flag   <= 1'b0;
            irq_sticky <= 1'b0;
            resp_frame <= 24'd0;
        end else begin
            err_n = err_flag;
            irq_n = irq_sticky;

            if (frame_commit) begin
                cmd_err = 1'b0;
                resp_addr_n = addr_now;
                resp_data_n = 16'd0;
                resp_code_n = cmd_now;

                if (((cmd_now == 4'h1) || (cmd_now == 4'h3) || (cmd_now == 4'h4) ||
                     (cmd_now == 4'hA) || (cmd_now == 4'hB) || (cmd_now == 4'hC)) &&
                    core_run) begin
                    cmd_err = 1'b1;
                end else if (cmd_now == 4'h0) begin
                    resp_data_n = {8'd0, status};
                end else if (cmd_now == 4'h1) begin
                    imem_ptr <= imem_ptr + 5'd1;
                    resp_data_n = data_now;
                end else if (cmd_now == 4'h2) begin
                    resp_data_n = imem_hrdata;
                    imem_ptr <= imem_ptr + 5'd1;
                end else if (cmd_now == 4'h3) begin
                    imem_ptr <= data_now[4:0];
                    resp_addr_n = 4'd0;
                    resp_data_n = {11'd0, data_now[4:0]};
                end else if (cmd_now == 4'h4) begin
                    clk_div <= data_now;
                    resp_data_n = data_now;
                end else if (cmd_now == 4'h5) begin
                    if (tx_full)
                        cmd_err = 1'b1;
                    else
                        resp_data_n = {8'd0, status_after_tx_push};
                end else if (cmd_now == 4'h6) begin
                    if (rx_empty)
                        cmd_err = 1'b1;
                    else
                        resp_data_n = rx_rdata;
                end else if (cmd_now == 4'h7) begin
                    if (data_now[3])
                        err_n = 1'b0;
                    if (data_now[4])
                        irq_n = 1'b0;
                    ctrl <= {3'd0, data_now[2:0]};
                    resp_data_n = {8'd0, 3'd0, data_now[2:0]};
                end else if (cmd_now == 4'h8) begin
                    if (addr_now > 4'h9) begin
                        err_n = 1'b1;
                        cmd_err = 1'b1;
                    end else begin
                        resp_data_n = rd_data;
                    end
                end else if (cmd_now == 4'h9) begin
                    if (data_now == 16'hA5A5) begin
                        pinmode  <= 8'd0;
                        imem_ptr <= 5'd0;
                        err_n = 1'b0;
                        irq_n = 1'b0;
                        resp_data_n = {8'd0, core_run, 1'b0, 1'b0, core_run,
                                       1'b0, 1'b1, 1'b0, 1'b1};
                    end else begin
                        cmd_err = 1'b1;
                    end
                end else if (cmd_now == 4'hA) begin
                    resp_data_n = data_now;
                end else if (cmd_now == 4'hB) begin
                    resp_data_n = data_now;
                end else if (cmd_now == 4'hC) begin
                    pinmode <= data_now[7:0];
                    resp_data_n = {8'd0, data_now[7:0]};
                end else begin
                    cmd_err = 1'b1;
                end

                if (cmd_err) begin
                    err_n = 1'b1;
                    resp_code_n = 4'hF;
                    resp_addr_n = addr_now;
                    resp_data_n = {8'd0, core_run, 1'b1, irq_n, core_run,
                                   rx_full, rx_empty, tx_full, tx_empty};
                end

                resp_frame <= {resp_code_n, resp_addr_n, resp_data_n};
                resp_valid <= 1'b1;
            end

            if (seq_irq_clr)
                irq_n = 1'b0;
            if (seq_irq_set)
                irq_n = 1'b1;
            if (seq_err_clr)
                err_n = 1'b0;
            if (seq_err_set)
                err_n = 1'b1;

            if (ctrl[1] && err_n)
                irq_n = 1'b1;
            if (ctrl[2] && (!rx_empty || rx_push))
                irq_n = 1'b1;

            err_flag   <= err_n;
            irq_sticky <= irq_n;
        end
    end

endmodule
