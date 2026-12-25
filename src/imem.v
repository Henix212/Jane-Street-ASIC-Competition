// SPDX-License-Identifier: Apache-2.0
// Instruction memorie 32 x 16

`default_nettype none

module imem (
    input  wire        clk,
    input  wire        wipe,
    input  wire [4:0]  raddr,
    output wire [15:0] rdata,
    input  wire [4:0]  haddr,
    output wire [15:0] hrdata,
    input  wire        we,
    input  wire [4:0]  waddr,
    input  wire [15:0] wdata
    );

    reg [15:0] mem [0:31];
    integer i;

    assign rdata = mem[raddr];
    assign hrdata = mem[haddr];

    always @(posedge clk) begin
        if (wipe) begin
            for (i = 0; i < 32; i = i + 1)
                mem[i] <= 16'd0;
        end else if (we) begin
            mem[waddr] <= wdata;
        end
    end

endmodule