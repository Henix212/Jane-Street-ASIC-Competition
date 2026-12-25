// SPDX-License-Identifier: Apache-2.0
// Formal: FIFO push-on-full / pop-on-empty raise overflow/underflow and do not
// silently change occupancy. SPEC §3.2 / §7.

`default_nettype none

module fifo_err_formal (
    input wire        clk,
    input wire        rst_n,
    input wire        clear,
    input wire        push,
    input wire [15:0] wdata,
    input wire        pop
);
    wire [15:0] rdata;
    wire        empty, full, overflow, underflow;
    wire [2:0]  count;

    fifo u_fifo (
        .clk(clk),
        .rst_n(rst_n),
        .clear(clear),
        .push(push),
        .wdata(wdata),
        .pop(pop),
        .rdata(rdata),
        .empty(empty),
        .full(full),
        .count_out(count),
        .overflow(overflow),
        .underflow(underflow)
    );

    reg        past_valid;
    reg        seen_reset;
    reg        past_rst_n, past_clear, past_push, past_pop, past_full, past_empty;
    reg [2:0]  past_count;
    reg [15:0] past_rdata;

    initial past_valid = 1'b0;
    initial seen_reset = 1'b0;

    // Combinational: first SAT timestep must hold rst_n low before any clock.
    always @(*) begin
        if (!past_valid)
            assume (!rst_n);
    end

    always @(posedge clk) begin
        past_valid <= 1'b1;
        if (!rst_n)
            seen_reset <= 1'b1;
        past_rst_n <= rst_n;
        past_clear <= clear;
        past_push  <= push;
        past_pop   <= pop;
        past_full  <= full;
        past_empty <= empty;
        past_count <= count;
        past_rdata <= rdata;

        if (seen_reset && rst_n && past_rst_n && !clear && !past_clear) begin
            if (past_push && past_full && !past_pop) begin
                assert (overflow);
                assert (count == past_count);
            end
            if (past_pop && past_empty && !past_push) begin
                assert (underflow);
                assert (count == 3'd0);
            end
        end
        if (seen_reset && rst_n && count > 3'd4)
            assert (1'b0);
    end

    wire _unused = &{1'b0, rdata, past_rdata};
endmodule
