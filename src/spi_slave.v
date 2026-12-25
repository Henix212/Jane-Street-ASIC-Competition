// SPDX-License-Identifier: Apache-2.0
// SPI Mode 0 slave, oversampled on clk. SPEC §5.1 / §5.5.

`default_nettype none

module spi_slave (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        spi_clk,
    input  wire        mosi,
    input  wire        cs_n,
    input  wire [23:0] resp_frame,
    input  wire        resp_valid,
    output wire        miso,
    output wire        frame_commit,
    output wire [3:0]  cmd_now,
    output wire [3:0]  addr_now,
    output wire [15:0] data_now,
    output reg         frame_valid,
    output reg  [3:0]  cmd,
    output reg  [3:0]  addr,
    output reg  [15:0] data
);

    reg        in_frame;
    reg [4:0]  bit_cnt;
    reg [23:0] mosi_shift;
    reg [23:0] miso_shift;
    reg [23:0] next_resp;
    reg        prev_clk;
    reg        prev_cs_n;

    wire cs_fall  =  prev_cs_n && !cs_n;
    wire cs_rise  = !prev_cs_n &&  cs_n;
    wire clk_rise = !prev_clk  &&  spi_clk;
    wire clk_fall =  prev_clk  && !spi_clk;

    assign miso = miso_shift[23];
    assign frame_commit = cs_rise && in_frame && (bit_cnt == 5'd24);
    assign cmd_now  = mosi_shift[23:20];
    assign addr_now = mosi_shift[19:16];
    assign data_now = mosi_shift[15:0];

    always @(posedge clk) begin
        if (!rst_n) begin
            in_frame    <= 1'b0;
            bit_cnt     <= 5'd0;
            mosi_shift  <= 24'd0;
            miso_shift  <= 24'd0;
            next_resp   <= 24'd0;
            prev_clk    <= 1'b0;
            prev_cs_n   <= 1'b1;
            frame_valid <= 1'b0;
            cmd         <= 4'd0;
            addr        <= 4'd0;
            data        <= 16'd0;
        end else begin
            frame_valid <= 1'b0;

            if (resp_valid)
                next_resp <= resp_frame;

            if (cs_fall) begin
                in_frame   <= 1'b1;
                bit_cnt    <= 5'd0;
                mosi_shift <= 24'd0;
                miso_shift <= next_resp;
            end

            if (in_frame && !cs_n) begin
                if (clk_rise) begin
                    mosi_shift <= {mosi_shift[22:0], mosi};
                    bit_cnt    <= bit_cnt + 5'd1;
                end
                if (clk_fall)
                    miso_shift <= {miso_shift[22:0], 1'b0};
            end

            if (cs_rise) begin
                if (in_frame && (bit_cnt == 5'd24)) begin
                    frame_valid <= 1'b1;
                    cmd  <= mosi_shift[23:20];
                    addr <= mosi_shift[19:16];
                    data <= mosi_shift[15:0];
                end
                in_frame <= 1'b0;
                bit_cnt  <= 5'd0;
            end

            prev_clk  <= spi_clk;
            prev_cs_n <= cs_n;
        end
    end

endmodule