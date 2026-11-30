// Descriptor arbitration. A granted descriptor owns the shared DMA until its status and final stream beat.
module shared_owner (
    input wire clk, rst,
    input wire ready0, ready1,
    input wire [31:0] age0, age1,
    input wire fire, complete,
    output wire emit_valid, selected,
    output reg active, owner
);
    assign selected = ready1 && (!ready0 || age1 < age0);
    assign emit_valid = !active && (ready0 || ready1);
    always @(posedge clk) begin
        if (rst) begin
            active <= 0;
            owner <= 0;
        end else if (fire) begin
            owner <= selected;
            active <= 1;
        end else if (complete) begin
            active <= 0;
        end
    end
endmodule
