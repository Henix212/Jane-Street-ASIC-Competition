// SPDX-License-Identifier: Apache-2.0
// 4x16 FIFO. SPEC §3.2.

`default_nettype none

module fifo (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        clear,
    input  wire        push,
    input  wire [15:0] wdata,
    input  wire        pop,
    output wire [15:0] rdata,
    output wire        empty,
    output wire        full,
    output wire [2:0]  count_out,
    output reg         overflow,
    output reg         underflow
);

    reg [15:0] mem [0:3];
    reg [1:0]  wr_ptr, rd_ptr;
    reg [2:0]  count;

    wire do_push = push && !full;
    wire do_pop  = pop  && !empty;
    wire thru    = push && pop && empty;

    assign empty = (count == 3'd0);
    assign full  = (count == 3'd4);
    assign count_out = count;
    assign rdata = empty ? (push ? wdata : 16'b0) : mem[rd_ptr];

    always @(posedge clk) begin
        if (!rst_n || clear) begin
            wr_ptr    <= 2'd0;
            rd_ptr    <= 2'd0;
            count     <= 3'd0;
            overflow  <= 1'b0;
            underflow <= 1'b0;
        end else begin
            overflow  <= push && full && !pop;
            underflow <= pop && empty && !push;

            if (thru) begin
                // Same-cycle push+pop on empty: consume the new word.
            end else if (push && pop && full) begin
                mem[wr_ptr] <= wdata;
                wr_ptr <= wr_ptr + 2'd1;
                rd_ptr <= rd_ptr + 2'd1;
            end else begin
                if (do_push)
                    mem[wr_ptr] <= wdata;

                if (do_push)
                    wr_ptr <= wr_ptr + 2'd1;
                if (do_pop)
                    rd_ptr <= rd_ptr + 2'd1;

                case ({do_push, do_pop})
                    2'b10:   count <= count + 3'd1;
                    2'b01:   count <= count - 3'd1;
                    default: count <= count;
                endcase
            end
        end
    end

endmodule