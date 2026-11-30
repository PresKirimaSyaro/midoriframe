module MDU #(parameter LAG_BITS = 32)(
    input clk, reset, start,
    input write_hi, write_lo,
    input [31:0] hi_data, lo_data,
    input [LAG_BITS-1:0] hi_lag, lo_lag,
    output reg [31:0] HI, LO,
    output buzy
);
    reg [LAG_BITS-1:0] hi_remaining, lo_remaining;
    reg [31:0] pending_hi, pending_lo;

    assign buzy = (|hi_remaining) || (|lo_remaining);

    always @(posedge clk) begin
        if (reset) begin
            HI <= 0;
            LO <= 0;
            hi_remaining <= 0;
            lo_remaining <= 0;
            pending_hi <= 0;
            pending_lo <= 0;
        end else begin
            if (|hi_remaining) begin
                hi_remaining <= hi_remaining - 1'b1;
                if (hi_remaining == 1) HI <= pending_hi;
            end
            if (|lo_remaining) begin
                lo_remaining <= lo_remaining - 1'b1;
                if (lo_remaining == 1) LO <= pending_lo;
            end
            if (!buzy) begin
                if (write_hi && (start || !(|hi_lag))) begin
                    hi_remaining <= hi_lag;
                    if (|hi_lag) pending_hi <= hi_data;
                    else HI <= hi_data;
                end
                if (write_lo && (start || !(|lo_lag))) begin
                    lo_remaining <= lo_lag;
                    if (|lo_lag) pending_lo <= lo_data;
                    else LO <= lo_data;
                end
            end
        end
    end
endmodule
