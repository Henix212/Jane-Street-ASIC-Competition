// SPDX-License-Identifier: Apache-2.0
// Pad mux: PINMODE clamp, OE vs data, uo_out pack. SPEC §2 / §5.6.

`default_nettype none

module io_mux (
    input  wire       rst_n,
    input  wire [7:0] pinmode,
    input  wire [7:0] uio_out_shadow,
    input  wire [7:0] uio_oe_shadow,
    input  wire       miso,
    input  wire       irq_sticky,
    input  wire       irq_en,
    input  wire       core_run_sync,
    input  wire       err_flag,
    input  wire [3:0] pc,
    output reg  [7:0] uio_out,
    output reg  [7:0] uio_oe,
    output reg  [7:0] uo_out
);

    integer i;

    always @(*) begin
        uio_out = 8'b0;
        uio_oe  = 8'b0;
        uo_out  = 8'b0;

        if (rst_n) begin
            for (i = 0; i < 8; i = i + 1) begin
                uio_oe[i] = uio_oe_shadow[i];
                if (pinmode[i])
                    uio_out[i] = 1'b0;
                else
                    uio_out[i] = uio_out_shadow[i];
            end

            uo_out[0]   = miso;
            uo_out[1]   = irq_sticky & irq_en;
            uo_out[2]   = core_run_sync;
            uo_out[3]   = err_flag;
            uo_out[7:4] = pc;
        end
    end

endmodule