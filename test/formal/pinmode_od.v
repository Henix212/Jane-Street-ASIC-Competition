// SPDX-License-Identifier: Apache-2.0
// Formal: PINMODE[i]=1 forces pad uio_out[i]=0. SPEC §2 / §7.

`default_nettype none

module pinmode_od_formal (
    input wire       rst_n,
    input wire [7:0] pinmode,
    input wire [7:0] uio_out_shadow,
    input wire [7:0] uio_oe_shadow,
    input wire       miso,
    input wire       irq_sticky,
    input wire       irq_en,
    input wire       core_run_sync,
    input wire       err_flag,
    input wire [3:0] pc
);
    wire [7:0] uio_out;
    wire [7:0] uio_oe;
    wire [7:0] uo_out;

    io_mux u_mux (
        .rst_n(rst_n),
        .pinmode(pinmode),
        .uio_out_shadow(uio_out_shadow),
        .uio_oe_shadow(uio_oe_shadow),
        .miso(miso),
        .irq_sticky(irq_sticky),
        .irq_en(irq_en),
        .core_run_sync(core_run_sync),
        .err_flag(err_flag),
        .pc(pc),
        .uio_out(uio_out),
        .uio_oe(uio_oe),
        .uo_out(uo_out)
    );

    always @(*) begin
        if (rst_n) begin
            if (pinmode[0]) assert (uio_out[0] == 1'b0);
            if (pinmode[1]) assert (uio_out[1] == 1'b0);
            if (pinmode[2]) assert (uio_out[2] == 1'b0);
            if (pinmode[3]) assert (uio_out[3] == 1'b0);
            if (pinmode[4]) assert (uio_out[4] == 1'b0);
            if (pinmode[5]) assert (uio_out[5] == 1'b0);
            if (pinmode[6]) assert (uio_out[6] == 1'b0);
            if (pinmode[7]) assert (uio_out[7] == 1'b0);
        end
    end
endmodule
