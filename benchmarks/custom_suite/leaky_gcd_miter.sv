// Compact form of the SecIC3 8-bit subtractive GCD miter with assumptions disabled.
`ifdef ASSUME_ON
`undef ASSUME_ON
`endif
`define ASSUME_ON 0

module leaky_gcd (
    input clock, reset, gcd_start,
    input [7:0] A_in, B_in,
    output res_valid,
    output reg [7:0] result
);
    localparam [2:0] IDLE = 0, LOAD = 1, CMP = 2, SUB_A = 3, SUB_B = 4, DONE = 5;
    reg [2:0] state;
    reg [7:0] a_q, b_q;
    assign res_valid = state == DONE;

    always @(posedge clock) begin
        if (reset) begin
            state <= IDLE;
            a_q <= 0;
            b_q <= 0;
            result <= 0;
        end else begin
            case (state)
                IDLE: if (gcd_start)
                    state <= LOAD;
                LOAD: begin
                    a_q <= A_in;
                    b_q <= B_in;
                    state <= CMP;
                end
                CMP: begin
                    if (a_q == b_q)
                        state <= DONE;
                    else if (a_q > b_q)
                        state <= SUB_A;
                    else
                        state <= SUB_B;
                end
                SUB_A: begin
                    a_q <= a_q - b_q;
                    state <= CMP;
                end
                SUB_B: begin
                    b_q <= b_q - a_q;
                    state <= CMP;
                end
                DONE: begin
                    result <= a_q;
                    state <= IDLE;
                end
                default: state <= IDLE;
            endcase
        end
    end
endmodule

module top (
    input clock, reset, gcd_start,
    input [7:0] A_in, B_in_1, B_in_2,
    output [7:0] result_1, result_2
);
    wire finish_1, finish_2;
    leaky_gcd copy1 (
        .clock(clock), .reset(reset), .gcd_start(gcd_start), .A_in(A_in), .B_in(B_in_1),
        .res_valid(finish_1), .result(result_1)
    );
    leaky_gcd copy2 (
        .clock(clock), .reset(reset), .gcd_start(gcd_start), .A_in(A_in), .B_in(B_in_2),
        .res_valid(finish_2), .result(result_2)
    );

    wire a_twice_b1 = A_in > B_in_1 && A_in == (B_in_1 << 1);
    wire a_twice_b2 = A_in > B_in_2 && A_in == (B_in_2 << 1);
    wire b1_twice_a = A_in < B_in_1 && B_in_1 == (A_in << 1);
    wire b2_twice_a = A_in < B_in_2 && B_in_2 == (A_in << 1);
    reg assume_1_violate = 1'b0;
    wire assume_1_violate_in = assume_1_violate || !((a_twice_b1 && b2_twice_a) ||
                                                    (a_twice_b2 && b1_twice_a));
    always @(posedge clock) begin
        assume_1_violate <= assume_1_violate_in;
    end
    wire assume_violate = `ASSUME_ON ? assume_1_violate_in : 1'b0;

    assert property (finish_1 == finish_2 || assume_violate);
endmodule
