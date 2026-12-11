`ifndef ASSUME_ON
`define ASSUME_ON 1
`endif

module ct_sqrt_iter (
    input clock, reset, start, input_en,
    input [31:0] x,
    output done,
    output [15:0] result
);
    localparam [1:0] IDLE = 0, INIT = 1, LOOP = 2, DONE = 3;
    reg [1:0] state;
    reg [3:0] count;
    reg secret_q;
    reg [31:0] rem, root, trial_bit;
    wire [31:0] trial = root + trial_bit;
    wire take = rem >= trial;
    wire [31:0] rem_next = take ? rem - trial : rem;
    wire [31:0] root_next = (root >> 1) + (take ? trial_bit : 32'b0);

    assign result = secret_q ? 16'b0 : root[15:0];
    // At completion, the remainder is smaller than the gap to the next square.
    assign done = state == DONE && rem <= (root << 1);

    always @(posedge clock) begin
        if (reset) begin
            state <= IDLE;
            count <= 0;
            secret_q <= 0;
            rem <= 0;
            root <= 0;
            trial_bit <= 0;
        end else begin
            case (state)
                IDLE: if (start) begin
                    root <= 0;
                    secret_q <= input_en == 0;
                    // The zero-remainder shortcut wrongly replaces the public bypass.
                    if (input_en == 0 && x == 0) begin
                        rem <= 0;
                        state <= DONE;
                    end else begin
                        rem <= x;
                        state <= INIT;
                    end
                end
                INIT: begin
                    trial_bit <= 32'h40000000;
                    count <= 0;
                    state <= LOOP;
                end
                LOOP: begin
                    rem <= rem_next;
                    root <= root_next;
                    trial_bit <= trial_bit >> 2;
                    count <= count + 1'b1;
                    if (secret_q && rem_next == 0) begin
                        root <= root_next >> (4'd15 - count);
                        state <= DONE;
                    end else if (count == 4'd15) begin
                        state <= DONE;
                    end
                end
                DONE: state <= IDLE;
                default: state <= IDLE;
            endcase
        end
    end
endmodule

module top (
    input clock, reset, start, input_en,
    input [31:0] x_1, x_2,
    output [15:0] result_1, result_2
);
    wire done_1, done_2;
    ct_sqrt_iter copy1 (
        .clock(clock), .reset(reset), .start(start), .input_en(input_en), .x(x_1),
        .done(done_1), .result(result_1)
    );
    ct_sqrt_iter copy2 (
        .clock(clock), .reset(reset), .start(start), .input_en(input_en), .x(x_2),
        .done(done_2), .result(result_2)
    );

    reg assume_1_violate = 1'b0;
    wire assume_1_violate_in = assume_1_violate || (input_en != 0 && x_1 != x_2);
    always @(posedge clock) begin
        assume_1_violate <= assume_1_violate_in;
    end
    wire assume_violate = `ASSUME_ON ? assume_1_violate_in : 1'b0;

    assert property (done_1 == done_2 || assume_violate);
endmodule
