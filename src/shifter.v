// SPDX-License-Identifier: Apache-2.0
// Combinational 1-bit IN/OUT shifter. SPEC §4.5 / §4.6.

`default_nettype none

module shifter (
    input  wire [2:0]  src,
    input  wire [2:0]  dst,
    input  wire [15:0] isr,
    input  wire [15:0] osr,
    input  wire [7:0]  uio_in_sync,
    input  wire        proto0,
    input  wire        proto1,
    input  wire [15:0] x,
    input  wire [15:0] y,
    input  wire [7:0]  uio_out_shadow,
    input  wire [7:0]  uio_oe_shadow,
    output reg  [15:0] isr_next,
    output reg  [15:0] osr_next,
    output reg  [7:0]  out_shadow_next,
    output reg  [7:0]  oe_shadow_next
);

    reg sample;
    reg out_bit;
    reg [2:0] dst_eff;
    reg [2:0] idx;

    always @(*) begin
        sample = 1'b0;
        case (src)
            3'b000: sample = uio_in_sync[0];
            3'b001: sample = uio_in_sync[1];
            3'b010: sample = uio_in_sync[y[2:0]];
            3'b011: sample = proto0;
            3'b100: sample = proto1;
            3'b101: sample = uio_in_sync[x[2:0]];
            default: sample = 1'b0;
        endcase
        isr_next = {isr[14:0], sample};

        out_bit = osr[15];
        osr_next = {osr[14:0], 1'b0};
        out_shadow_next = uio_out_shadow;
        oe_shadow_next = uio_oe_shadow;
        dst_eff = (dst == 3'b111) ? 3'b000 : dst;
        idx = 3'd0;

        case (dst_eff)
            3'b000: out_shadow_next[0] = out_bit;
            3'b001: out_shadow_next[1] = out_bit;
            3'b010: begin
                idx = y[2:0];
                out_shadow_next[idx] = out_bit;
            end
            3'b011: begin
                oe_shadow_next[0] = out_bit;
                out_shadow_next[0] = 1'b0;
            end
            3'b100: begin
                idx = y[2:0];
                oe_shadow_next[idx] = out_bit;
                out_shadow_next[idx] = 1'b0;
            end
            3'b101: begin
                idx = x[2:0];
                out_shadow_next[idx] = out_bit;
            end
            3'b110: begin
                idx = x[2:0];
                oe_shadow_next[idx] = out_bit;
                out_shadow_next[idx] = 1'b0;
            end
            default: begin
                out_shadow_next = uio_out_shadow;
                oe_shadow_next = uio_oe_shadow;
            end
        endcase
    end

endmodule
