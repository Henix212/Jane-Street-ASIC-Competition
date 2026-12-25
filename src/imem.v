// SPDX-License-Identifier: Apache-2.0
// Instruction memorie 32 x 16

`default_nettype none

module imem (
    input  wire        clk,
    input  wire [4:0]  raddr,
    output wire [15:0] rdata,
    input  wire        we,
    input  wire [4:0]  waddr,
    input  wire [15:0] wdata
    );

    reg [15:0] mem [0:31];

    assign rdata = mem[raddr];

    always @(posedge clk) begin
        if(we) begin
            mem[waddr] <= wdata;
        end
    end

endmodule