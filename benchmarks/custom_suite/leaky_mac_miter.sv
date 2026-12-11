`ifndef ASSUME_ON
`define ASSUME_ON 1
`endif

module ct_mac_pipe #(parameter W = 16) (
    input clock, reset, start,
    input [W-1:0] a, b,
    output out_valid,
    output reg [2*W-1:0] result
);
    localparam [2:0] IDLE = 0, LOAD = 1, MUL = 2, ACC = 3, DONE = 4;
    reg [2:0] state;
    reg [W-1:0] a_q, b_q;
    reg [2*W-1:0] product;
    reg [2*W-1:0] accumulator;

    // The zero lane commits only a zero product.
    assign out_valid = state == DONE && (a_q != 0 || product == 0);

    always @(posedge clock) begin
        if (reset) begin
            state <= IDLE;
            a_q <= 0;
            b_q <= 0;
            product <= 0;
            accumulator <= 0;
            result <= 0;
        end else begin
            case (state)
                IDLE: if (start) begin
                    a_q <= a;
                    b_q <= b;
                    state <= LOAD;
                end
                LOAD: state <= MUL;
                MUL: begin
                    product <= a_q == 0 ? {2*W{1'b0}} : a_q * b_q;
                    // A zero multiplier wrongly skips ACC, even on the secret zero lane.
                    if (b_q == 0) begin
                        result <= accumulator;
                        state <= DONE;
                    end else begin
                        state <= ACC;
                    end
                end
                ACC: begin
                    accumulator <= accumulator + product;
                    result <= accumulator + product;
                    state <= DONE;
                end
                DONE: state <= IDLE;
                default: state <= IDLE;
            endcase
        end
    end
endmodule

module top #(parameter W = 16) (
    input clock, reset, start,
    input [W-1:0] input_a, input_b_1, input_b_2,
    output [2*W-1:0] result_1, result_2
);
    wire out_valid_1, out_valid_2;
    ct_mac_pipe #(.W(W)) copy1 (
        .clock(clock), .reset(reset), .start(start), .a(input_a), .b(input_b_1),
        .out_valid(out_valid_1), .result(result_1)
    );
    ct_mac_pipe #(.W(W)) copy2 (
        .clock(clock), .reset(reset), .start(start), .a(input_a), .b(input_b_2),
        .out_valid(out_valid_2), .result(result_2)
    );

    reg assume_1_violate = 1'b0;
    wire assume_1_violate_in = assume_1_violate || (input_a != 0 && input_b_1 != input_b_2);
    always @(posedge clock) begin
        assume_1_violate <= assume_1_violate_in;
    end
    wire assume_violate = `ASSUME_ON ? assume_1_violate_in : 1'b0;

    assert property (out_valid_1 == out_valid_2 || assume_violate);
endmodule
