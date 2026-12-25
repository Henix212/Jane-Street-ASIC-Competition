// SPDX-License-Identifier: Apache-2.0
// 2-FF synchronizer into clk. Combo consumers use sync_out (ff2).
// Clocked consumers that must match the golden same-cycle sample use stage1,
// which is the value sync_out takes after the current posedge. SPEC §3.1.

`default_nettype none

module sync_2ff #(
    parameter WIDTH = 8
) (
    input wire clk,
    input wire rst_n,
    input wire [WIDTH-1:0] async_in,
    output wire [WIDTH-1:0] sync_out,
    output wire [WIDTH-1:0] stage1
);

    reg [WIDTH-1:0] ff1;
    reg [WIDTH-1:0] ff2;

    always @(posedge clk) begin
        if (!rst_n) begin
            ff1 <= {WIDTH{1'b0}};
            ff2 <= {WIDTH{1'b0}};
        end else begin
            ff1 <= async_in;
            ff2 <= ff1;
        end
    end

    assign sync_out = ff2;
    assign stage1 = ff1;

endmodule
