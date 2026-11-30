// Local output-stationary test tile with public HardFloat FP32 arithmetic.
// Inputs and last tokens cross one register per PE. Accumulators stay at
// the destination, where the final token raises the lane completion.
module os_reference #(
    parameter FP_ROWS = 0
) (
    input wire clk,
    input wire clear,
    input wire advance,
    input wire [15:0] a_valid, a_last, b_valid, b_last,
    input wire [511:0] a_data, b_data,
    output wire [255:0] done,
    output wire [4095:0] accepted,
    output wire [8191:0] result
);
    wire [15:0] av [0:16], al [0:16], bv [0:16], bl [0:16];
    wire [511:0] ad [0:16], bd [0:16];
    assign av[0] = a_valid;
    assign al[0] = a_last;
    assign ad[0] = a_data;
    assign bv[0] = b_valid;
    assign bl[0] = b_last;
    assign bd[0] = b_data;

    genvar i, j;
    generate
        for (i=0; i<16; i=i+1) begin: row
            for (j=0; j<16; j=j+1) begin: col
                localparam IDX = i*16+j;
                reg av_next, al_next, bv_next, bl_next;
                reg [31:0] ad_next, bd_next;
                reg finished;
                reg [15:0] count;
                wire fire = av[j][i] && bv[i][j];

                always @(posedge clk) begin
                    if (clear) begin
                        {av_next, al_next, bv_next, bl_next} <= 0;
                        {ad_next, bd_next} <= 0;
                        finished <= 0;
                        count <= 0;
                    end else if (advance) begin
                        av_next <= av[j][i];
                        al_next <= al[j][i];
                        bv_next <= bv[i][j];
                        bl_next <= bl[i][j];
                        if (fire) begin
                            if (al[j][i] !== bl[i][j] || finished)
                                $fatal(1, "Invalid FP32 token rendezvous (%0d,%0d)", i, j);
                            count <= count+1;
                            if (al[j][i]) finished <= 1;
                        end
                        if (i < FP_ROWS) begin
                            ad_next <= ad[j][i*32+:32];
                            bd_next <= bd[i][j*32+:32];
                        end
                    end
                end

                assign av[j+1][i] = av_next;
                assign al[j+1][i] = al_next;
                assign ad[j+1][i*32+:32] = ad_next;
                assign bv[i+1][j] = bv_next;
                assign bl[i+1][j] = bl_next;
                assign bd[i+1][j*32+:32] = bd_next;
                assign done[IDX] = finished;
                assign accepted[IDX*16+:16] = count;

                if (i < FP_ROWS) begin: fp32
                    reg [32:0] acc;
                    wire [32:0] x, y, next_acc;
                    fNToRecFN #(8,24) a_rec(ad[j][i*32+:32], x);
                    fNToRecFN #(8,24) b_rec(bd[i][j*32+:32], y);
                    mulAddRecFN #(8,24) mac(
                        .control(1'b1), .op(2'b00), .a(x), .b(y), .c(acc),
                        .roundingMode(3'b000), .out(next_acc), .exceptionFlags()
                    );
                    always @(posedge clk) begin
                        if (clear) acc <= 0;
                        else if (advance && fire) acc <= next_acc;
                    end
                    recFNToFN #(8,24) to_fp(acc, result[IDX*32+:32]);
                end else begin: timing_tokens
                    assign result[IDX*32+:32] = 0;
                end
            end
        end
    endgenerate
endmodule

