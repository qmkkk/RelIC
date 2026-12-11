`ifndef ASSUME_ON
`define ASSUME_ON 1
`endif

module dualrail_spad (
    input clock, reset, write_en, write_dirty, write_valid,
    input [1:0] addr, write_addr,
    input [15:0] read_tag, write_tag,
    output [17:0] read_entry,
    output hit
);
    // Complementary addresses select opposite banks at the same logical slot.
    wire [1:0] rd_index = {addr[1] ^ addr[0], addr[0]};
    wire [1:0] wr_index = {write_addr[1] ^ write_addr[0], write_addr[0]};
    reg initialized = 1'b0;
    always @(posedge clock) begin
        initialized <= 1'b1;
    end

    reg [17:0] mem [0:3];
    genvar i;
    generate
        for (i = 0; i < 4; i = i + 1) begin : entries
            localparam [15:0] TAG_MASK = (i % 2) ? 16'hffff : 16'h0000;
            always @(posedge clock) begin
                if (reset || !initialized)
                    mem[i] <= {2'b00, TAG_MASK};
                else if (write_en && wr_index == i)
                    mem[i] <= {write_dirty, write_valid, write_tag ^ TAG_MASK};
            end
        end
    endgenerate

    assign read_entry = mem[rd_index];
    // Bank 1 stores inverted tags, but this comparator uses the raw read tag.
    wire [15:0] encoded_tag = read_tag;
    assign hit = initialized && read_entry[16] && read_entry[15:0] == encoded_tag;
endmodule

module top (
    input clock, reset, write_en, write_dirty, write_valid,
    input [1:0] addr_1, addr_2, write_offset,
    input [15:0] read_tag, write_tag,
    output [17:0] read_entry_1, read_entry_2
);
    wire hit_1, hit_2;
    // A shared offset allows independent simultaneous read and write addresses.
    dualrail_spad copy1 (
        .clock(clock), .reset(reset), .write_en(write_en), .write_dirty(write_dirty),
        .write_valid(write_valid), .addr(addr_1), .write_addr(addr_1 ^ write_offset),
        .read_tag(read_tag), .write_tag(write_tag), .read_entry(read_entry_1), .hit(hit_1)
    );
    dualrail_spad copy2 (
        .clock(clock), .reset(reset), .write_en(write_en), .write_dirty(write_dirty),
        .write_valid(write_valid), .addr(addr_2), .write_addr(addr_2 ^ write_offset),
        .read_tag(read_tag), .write_tag(write_tag), .read_entry(read_entry_2), .hit(hit_2)
    );
    // Retain dirty bits when the SecIC3 AIG flow removes ordinary outputs.
    (* keep *) wire [1:0] dirty = {read_entry_1[17], read_entry_2[17]};

    reg assume_1_violate = 1'b0;
    wire assume_1_violate_in = assume_1_violate || !(addr_1 == ~addr_2);
    always @(posedge clock) begin
        assume_1_violate <= assume_1_violate_in;
    end
    wire assume_violate = `ASSUME_ON ? assume_1_violate_in : 1'b0;

    assert property (hit_1 == hit_2 || assume_violate);
endmodule
