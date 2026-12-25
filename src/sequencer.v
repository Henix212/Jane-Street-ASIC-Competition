// SPDX-License-Identifier: Apache-2.0
// Cycle-accurate sequencer. SPEC §3.4 / §4.

`default_nettype none

module sequencer (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        core_run,
    input  wire        soft_reset,
    input  wire [15:0] clk_div,
    input  wire [15:0] insn,
    input  wire [7:0]  ui_sync,
    input  wire [7:0]  uio_sync,
    input  wire        tx_empty,
    input  wire [15:0] tx_rdata,
    input  wire        rx_full,
    input  wire        host_wr_x,
    input  wire [15:0] host_x,
    input  wire        host_wr_y,
    input  wire [15:0] host_y,
    output reg  [4:0]  pc,
    output reg  [15:0] osr,
    output reg  [15:0] isr,
    output reg  [15:0] x,
    output reg  [15:0] y,
    output reg  [3:0]  jmp_pin,
    output reg  [7:0]  uio_out_shadow,
    output reg  [7:0]  uio_oe_shadow,
    output reg         osr_empty,
    output reg         isr_full,
    output reg  [4:0]  isr_count,
    output wire        tx_pop,
    output wire        rx_push,
    output wire [15:0] rx_wdata,
    output wire        tx_clear,
    output wire        rx_clear,
    output wire        irq_set_soft,
    output wire        irq_clr,
    output wire        err_set,
    output wire        err_clr
);

    localparam PH_HALT  = 3'd0;
    localparam PH_FETCH = 3'd1;
    localparam PH_BITS  = 3'd2;
    localparam PH_DELAY = 3'd3;
    localparam PH_WAIT  = 3'd4;
    localparam PH_PULL  = 3'd5;

    localparam OP_JMP  = 3'b000;
    localparam OP_WAIT = 3'b001;
    localparam OP_IN   = 3'b010;
    localparam OP_OUT  = 3'b011;
    localparam OP_PUSH = 3'b100;
    localparam OP_PULL = 3'b101;
    localparam OP_SET  = 3'b110;
    localparam OP_IRQ  = 3'b111;

    reg [2:0]  phase;
    reg [15:0] div_cnt;
    reg [4:0]  delay_left;
    reg [4:0]  bits_left;
    reg [15:0] cur_insn;
    reg [4:0]  next_pc;

    assign rx_wdata = isr;

    wire tick = (div_cnt == 16'd0) || soft_reset;
    wire [2:0] phase_now = (soft_reset || (phase == PH_HALT)) ? PH_FETCH : phase;
    wire fetch_cycle = core_run && tick && (phase_now == PH_FETCH);
    wire pull_wake = core_run && (phase_now == PH_PULL) && !tx_empty;

    wire [15:0] isr_next;
    wire [15:0] osr_next;
    wire [7:0]  out_shadow_next;
    wire [7:0]  oe_shadow_next;
    wire [2:0]  sh_sel = (phase == PH_BITS) ? cur_insn[7:5] : insn[7:5];

    shifter u_shifter (
        .src(sh_sel),
        .dst(sh_sel),
        .isr(isr),
        .osr(osr),
        .uio_in_sync(uio_sync),
        .proto0(ui_sync[4]),
        .proto1(ui_sync[5]),
        .x(x),
        .y(y),
        .uio_out_shadow(uio_out_shadow),
        .uio_oe_shadow(uio_oe_shadow),
        .isr_next(isr_next),
        .osr_next(osr_next),
        .out_shadow_next(out_shadow_next),
        .oe_shadow_next(oe_shadow_next)
    );

    function [4:0] effective_count;
        input [4:0] count;
        begin
            if ((count == 5'd0) || (count > 5'd16))
                effective_count = 5'd16;
            else
                effective_count = count;
        end
    endfunction

    function pin_sample;
        input [3:0] pin_sel;
        input [7:0] uio;
        input [7:0] ui;
        begin
            if (pin_sel <= 4'd7)
                pin_sample = uio[pin_sel[2:0]];
            else if (pin_sel == 4'd8)
                pin_sample = ui[4];
            else if (pin_sel == 4'd9)
                pin_sample = ui[5];
            else
                pin_sample = 1'b0;
        end
    endfunction

    function wait_match;
        input [15:0] word;
        input [7:0] uio;
        input [7:0] ui;
        begin
            wait_match = (pin_sample(word[6:3], uio, ui) == word[7]);
        end
    endfunction

    function [4:0] pc_inc;
        input [4:0] cur;
        begin
            pc_inc = cur + 5'd1;
        end
    endfunction

    function [5:0] isr_count_next_full;
        input [4:0] cur_count;
        input [4:0] add;
        input       cur_full;
        reg [5:0] total;
        begin
            total = {1'b0, cur_count} + {1'b0, add};
            if (total > 6'd31)
                isr_count_next_full = {1'b1, 5'd16};
            else if (total >= 6'd16)
                isr_count_next_full = {1'b1, total[4:0] - 5'd16};
            else
                isr_count_next_full = {cur_full, total[4:0]};
        end
    endfunction

    assign tx_pop = pull_wake || (fetch_cycle && (insn[15:13] == OP_PULL) && !tx_empty);
    assign rx_push = fetch_cycle && (insn[15:13] == OP_PUSH) &&
                     !(insn[7] && !isr_full) && !rx_full;
    assign tx_clear = fetch_cycle && (insn[15:13] == OP_IRQ) && insn[7] &&
                      (insn[5:3] == 3'b011);
    assign rx_clear = fetch_cycle && (insn[15:13] == OP_IRQ) && insn[7] &&
                      (insn[5:3] == 3'b010);
    assign irq_clr = fetch_cycle && (insn[15:13] == OP_IRQ) && insn[7] &&
                     ((insn[5:3] == 3'b000) || (insn[5:3] == 3'b100));
    assign irq_set_soft = fetch_cycle && (insn[15:13] == OP_IRQ) && !insn[7] &&
                          insn[6] && (insn[5:3] == 3'b000);
    assign err_clr = fetch_cycle && (insn[15:13] == OP_IRQ) && insn[7] &&
                     (insn[5:3] == 3'b001);
    assign err_set = (fetch_cycle && (insn[15:13] == OP_PULL) && tx_empty && !insn[7]) ||
                     (fetch_cycle && (insn[15:13] == OP_PUSH) &&
                      !(insn[7] && !isr_full) && rx_full) ||
                     (fetch_cycle && (insn[15:13] == OP_IRQ) && !insn[7] &&
                      insn[6] && (insn[5:3] == 3'b001));

    task finish_action;
        input [4:0] delay;
        input [4:0] npc;
        begin
            next_pc <= npc;
            if (delay != 5'd0) begin
                delay_left <= delay;
                phase <= PH_DELAY;
            end else begin
                pc <= npc;
                phase <= PH_FETCH;
            end
        end
    endtask

    reg [15:0] word;
    reg [2:0]  opcode;
    reg [4:0]  delay;
    reg [7:0]  opr;
    reg [4:0]  count;
    reg        taken;
    reg [4:0]  npc;
    reg [5:0]  cntpack;
    reg [15:0] x_now;
    reg [15:0] y_now;
    reg [4:0]  pc_now;
    reg        osr_empty_now;

    always @(posedge clk) begin
        if (!rst_n) begin
            pc             <= 5'd0;
            osr            <= 16'd0;
            isr            <= 16'd0;
            x              <= 16'd0;
            y              <= 16'd0;
            jmp_pin        <= 4'd0;
            uio_out_shadow <= 8'd0;
            uio_oe_shadow  <= 8'd0;
            osr_empty      <= 1'b1;
            isr_full       <= 1'b0;
            isr_count      <= 5'd0;
            phase          <= PH_HALT;
            div_cnt        <= 16'd0;
            delay_left     <= 5'd0;
            bits_left      <= 5'd0;
            cur_insn       <= 16'd0;
            next_pc        <= 5'd0;
        end else begin
            x_now = x;
            y_now = y;
            pc_now = pc;
            osr_empty_now = osr_empty;
            if (host_wr_x) begin
                x <= host_x;
                x_now = host_x;
            end
            if (host_wr_y) begin
                y <= host_y;
                y_now = host_y;
            end

            if (soft_reset) begin
                x_now = 16'd0;
                y_now = 16'd0;
                pc_now = 5'd0;
                osr_empty_now = 1'b1;
                osr            <= 16'd0;
                isr            <= 16'd0;
                x              <= 16'd0;
                y              <= 16'd0;
                jmp_pin        <= 4'd0;
                uio_out_shadow <= 8'd0;
                uio_oe_shadow  <= 8'd0;
                osr_empty      <= 1'b1;
                isr_full       <= 1'b0;
                isr_count      <= 5'd0;
                delay_left     <= 5'd0;
                bits_left      <= 5'd0;
                cur_insn       <= 16'd0;
                next_pc        <= 5'd0;
                div_cnt        <= 16'd0;
                pc             <= 5'd0;
                phase          <= PH_HALT;
            end

            if (core_run) begin
                if (div_cnt == 16'd0)
                    div_cnt <= clk_div;
                else
                    div_cnt <= div_cnt - 16'd1;

                if (phase_now == PH_WAIT) begin
                    if (wait_match(cur_insn, uio_sync, ui_sync))
                        finish_action(cur_insn[12:8], pc_inc(pc_now));
                end else if (phase_now == PH_PULL) begin
                    if (!tx_empty) begin
                        osr <= tx_rdata;
                        osr_empty <= 1'b0;
                        finish_action(cur_insn[12:8], pc_inc(pc_now));
                    end
                end else if (tick) begin
                    if (phase_now == PH_DELAY) begin
                        if (delay_left == 5'd1) begin
                            pc <= next_pc;
                            phase <= PH_FETCH;
                            delay_left <= 5'd0;
                        end else begin
                            delay_left <= delay_left - 5'd1;
                        end
                    end else if (phase_now == PH_BITS) begin
                        if (cur_insn[15:13] == OP_IN) begin
                            isr <= isr_next;
                            if (bits_left == 5'd1) begin
                                cntpack = isr_count_next_full(
                                    isr_count,
                                    effective_count(cur_insn[4:0]),
                                    isr_full
                                );
                                isr_full  <= cntpack[5];
                                isr_count <= cntpack[4:0];
                                finish_action(cur_insn[12:8], pc_inc(pc_now));
                            end else begin
                                bits_left <= bits_left - 5'd1;
                            end
                        end else if (cur_insn[15:13] == OP_OUT) begin
                            osr <= osr_next;
                            uio_out_shadow <= out_shadow_next;
                            uio_oe_shadow  <= oe_shadow_next;
                            if (bits_left == 5'd1) begin
                                osr_empty <= 1'b1;
                                finish_action(cur_insn[12:8], pc_inc(pc_now));
                            end else begin
                                bits_left <= bits_left - 5'd1;
                            end
                        end
                    end else begin
                        word   = insn;
                        opcode = word[15:13];
                        delay  = word[12:8];
                        opr    = word[7:0];
                        cur_insn <= word;

                        if (opcode == OP_WAIT) begin
                            phase <= PH_WAIT;
                            if (wait_match(word, uio_sync, ui_sync))
                                finish_action(delay, pc_inc(pc_now));
                        end else if (opcode == OP_IN) begin
                            count = effective_count(opr[4:0]);
                            isr <= isr_next;
                            if (count == 5'd1) begin
                                cntpack = isr_count_next_full(isr_count, count, isr_full);
                                isr_full  <= cntpack[5];
                                isr_count <= cntpack[4:0];
                                finish_action(delay, pc_inc(pc_now));
                            end else begin
                                bits_left <= count - 5'd1;
                                phase <= PH_BITS;
                            end
                        end else if (opcode == OP_OUT) begin
                            count = effective_count(opr[4:0]);
                            osr <= osr_next;
                            uio_out_shadow <= out_shadow_next;
                            uio_oe_shadow  <= oe_shadow_next;
                            if (count == 5'd1) begin
                                osr_empty <= 1'b1;
                                finish_action(delay, pc_inc(pc_now));
                            end else begin
                                bits_left <= count - 5'd1;
                                phase <= PH_BITS;
                            end
                        end else if (opcode == OP_PULL) begin
                            if (!tx_empty) begin
                                osr <= tx_rdata;
                                osr_empty <= 1'b0;
                                finish_action(delay, pc_inc(pc_now));
                            end else if (opr[7]) begin
                                phase <= PH_PULL;
                            end else begin
                                osr <= 16'd0;
                                osr_empty <= 1'b1;
                                finish_action(delay, pc_inc(pc_now));
                            end
                        end else if (opcode == OP_JMP) begin
                            taken = 1'b0;
                            case (opr[7:5])
                                3'b000: taken = 1'b1;
                                3'b001: taken = (x_now == 16'd0);
                                3'b010: taken = (y_now == 16'd0);
                                3'b011: begin
                                    if (x_now != 16'd0) begin
                                        x <= x_now - 16'd1;
                                        taken = 1'b1;
                                    end
                                end
                                3'b100: taken = pin_sample(soft_reset ? 4'd0 : jmp_pin, uio_sync, ui_sync);
                                3'b101: taken = !pin_sample(soft_reset ? 4'd0 : jmp_pin, uio_sync, ui_sync);
                                3'b110: taken = osr_empty_now;
                                3'b111: begin
                                    if (y_now != 16'd0) begin
                                        y <= y_now - 16'd1;
                                        taken = 1'b1;
                                    end
                                end
                                default: taken = 1'b0;
                            endcase
                            npc = taken ? opr[4:0] : pc_inc(pc_now);
                            finish_action(delay, npc);
                        end else if (opcode == OP_PUSH) begin
                            if (!(opr[7] && !isr_full)) begin
                                if (!rx_full && opr[6]) begin
                                    isr <= 16'd0;
                                    isr_full <= 1'b0;
                                    isr_count <= 5'd0;
                                end
                            end
                            finish_action(delay, pc_inc(pc_now));
                        end else if (opcode == OP_SET) begin
                            case (opr[7:5])
                                3'b000: uio_out_shadow <= {uio_out_shadow[7:5], opr[4:0]};
                                3'b001: begin
                                    uio_oe_shadow  <= {uio_oe_shadow[7:5], opr[4:0]};
                                    uio_out_shadow <= {uio_out_shadow[7:5], 5'd0};
                                end
                                3'b010: uio_out_shadow <= {opr[2:0], uio_out_shadow[4:0]};
                                3'b011: begin
                                    uio_oe_shadow  <= {opr[2:0], uio_oe_shadow[4:0]};
                                    uio_out_shadow <= {3'd0, uio_out_shadow[4:0]};
                                end
                                3'b100: x <= {11'd0, opr[4:0]};
                                3'b101: y <= {11'd0, opr[4:0]};
                                3'b110: jmp_pin <= opr[3:0];
                                3'b111: uio_out_shadow[opr[2:0]] <= opr[3];
                                default: begin
                                end
                            endcase
                            finish_action(delay, pc_inc(pc_now));
                        end else begin
                            if ((opcode == OP_IRQ) && opr[7] && (opr[5:3] == 3'b010)) begin
                                isr_full <= 1'b0;
                                isr_count <= 5'd0;
                            end
                            finish_action(delay, pc_inc(pc_now));
                        end
                    end
                end
            end
        end
    end

endmodule
