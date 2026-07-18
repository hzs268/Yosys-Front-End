module top_design (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        valid_i,
    input  wire [31:0] a_i,
    input  wire [31:0] b_i,
    input  wire [1:0]  op_i,
    input  wire        sram_en_i,
    input  wire        sram_re_i,
    input  wire        sram_we_i,
    input  wire [7:0]  sram_addr_i,
    input  wire [31:0] sram_wdata_i,
    output reg         valid_o,
    output reg  [31:0] result_o,
    output wire [31:0] sram_rdata_o
);

    reg [31:0] result_next;

    always @* begin
        case (op_i)
            2'b00: result_next = a_i + b_i;
            2'b01: result_next = a_i - b_i;
            2'b10: result_next = a_i ^ b_i;
            2'b11: result_next = a_i & b_i;
            default: result_next = 32'b0;
        endcase
    end

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            valid_o  <= 1'b0;
            result_o <= 32'b0;
        end else begin
            valid_o <= valid_i;
            if (valid_i)
                result_o <= result_next;
        end
    end

    // ASAP7 single-port synchronous SRAM macro: 256 words x 32 bits.
    srambank_64x4x32_6t122 u_sram (
        .clk     (clk),
        .ADDRESS (sram_addr_i),
        .wd      (sram_wdata_i),
        .banksel (sram_en_i),
        .read    (sram_re_i),
        .write   (sram_we_i),
        .dataout (sram_rdata_o)
    );

endmodule
