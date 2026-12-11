`ifndef ASSUME_ON
`define ASSUME_ON 1
`endif

module ct_gf_round (
    input clock, reset, start, mode,
    input [31:0] data, key,
    output ready,
    output [31:0] result
);
    localparam [1:0] IDLE = 0, ROUND = 1, DONE = 2;
    reg [1:0] state;
    reg [2:0] round_q;
    reg mode_q;
    reg [31:0] word_q, key_q;
    reg [7:0] column_check;

    // Nonlinear invertible byte substitution using two nibble Feistel steps.
    function [7:0] substitute;
        input [7:0] byte_in;
        reg [3:0] left, right;
        begin
            right = byte_in[3:0];
            left = byte_in[7:4] ^ {right[0], right[1] & right[2], right[2], right[3]};
            right = right ^ {left[1], left[0], left[3] & left[2], left[2]};
            substitute = {left, right};
        end
    endfunction

    function [7:0] xtime;
        input [7:0] byte_in;
        begin
            xtime = (byte_in << 1) ^ (byte_in[7] ? 8'h1b : 8'h00);
        end
    endfunction

    wire [31:0] keyed = word_q ^ key_q;
    wire [7:0] s0 = substitute(keyed[23:16]);
    wire [7:0] s1 = substitute(keyed[15:8]);
    wire [7:0] s2 = substitute(keyed[7:0]);
    wire [7:0] s3 = substitute(keyed[31:24]);
    wire [7:0] column_xor = s0 ^ s1 ^ s2 ^ s3;
    wire [7:0] m0 = s0 ^ column_xor ^ xtime(s0 ^ s1);
    wire [7:0] m1 = s1 ^ column_xor ^ xtime(s1 ^ s2);
    wire [7:0] m2 = s2 ^ column_xor ^ xtime(s2 ^ s3);
    wire [7:0] m3 = s3 ^ column_xor ^ xtime(s3 ^ s0);

    wire [7:0] output_xor = word_q[31:24] ^ word_q[23:16] ^ word_q[15:8] ^ word_q[7:0];
    assign result = word_q;
    assign ready = state == DONE && (mode_q == 0 || output_xor == column_check);

    always @(posedge clock) begin
        if (reset) begin
            state <= IDLE;
            round_q <= 0;
            mode_q <= 0;
            word_q <= 0;
            key_q <= 0;
            column_check <= 0;
        end else begin
            case (state)
                IDLE: if (start) begin
                    mode_q <= mode;
                    word_q <= data;
                    key_q <= key;
                    round_q <= 0;
                    state <= ROUND;
                end
                ROUND: begin
                    // MixColumns preserves the XOR of the four input bytes.
                    column_check <= column_xor;
                    word_q <= {m0, m1, m2, m3};
                    key_q <= {key_q[23:0], key_q[31:24]} ^ {29'b0, round_q};
                    round_q <= round_q + 1'b1;
                    if (round_q == 3'd7)
                        state <= DONE;
                end
                DONE: state <= IDLE;
                default: state <= IDLE;
            endcase
        end
    end
endmodule

module top (
    input clock, reset, start, mode,
    input [31:0] data, key_1, key_2,
    output [31:0] result_1, result_2
);
    wire ready_1, ready_2;
    ct_gf_round copy1 (
        .clock(clock), .reset(reset), .start(start), .mode(mode), .data(data), .key(key_1),
        .ready(ready_1), .result(result_1)
    );
    ct_gf_round copy2 (
        .clock(clock), .reset(reset), .start(start), .mode(mode), .data(data), .key(key_2),
        .ready(ready_2), .result(result_2)
    );

    reg assume_1_violate = 1'b0;
    wire assume_1_violate_in = assume_1_violate || (mode != 0 && key_1 != key_2);
    always @(posedge clock) begin
        assume_1_violate <= assume_1_violate_in;
    end
    wire assume_violate = `ASSUME_ON ? assume_1_violate_in : 1'b0;

    assert property (ready_1 == ready_2 || assume_violate);
endmodule
