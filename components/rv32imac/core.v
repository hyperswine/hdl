// Structural connections between the five modules emitted by core.fpr.
module rv32imac(input clk, rst, ack, fault, input [31:0] rdata,
    output bus_valid, bus_write, output [31:0] bus_addr, bus_wdata,
    output [3:0] bus_mask, output halted, output [3:0] trap_cause, output [31:0] pc);
    wire [31:0] instruction, expanded, memory_word, effective, next_pc, alu_result;
    wire [31:0] a, bdata, wb, load_data, amo_data, store_data, div_result;
    wire [15:0] halfword;
    wire [3:0] mask;
    wire short_insn, valid, atomic_op, lr, sc, store_op, load_op, misaligned;
    wire divide_op, div_start, div_done, write_rd, rf_write;

    rv_expand expand(.halfword(halfword), .expanded(expanded));
    rv_registers regs(.clk(clk), .rst(rst), .we(rf_write), .wd(wb), .rd(instruction[11:7]),
        .rs1(instruction[19:15]), .rs2(instruction[24:20]), .a(a), .bdata(bdata));
    rv_divide divide(.clk(clk), .rst(rst), .start(div_start), .funct(instruction[14:12]),
        .a(a), .b(bdata), .done(div_done), .result(div_result));
    rv_execute execute(.instruction(instruction), .pc(pc), .a(a), .bdata(bdata),
        .short_insn(short_insn), .memory_word(memory_word), .valid(valid), .next_pc(next_pc),
        .result(alu_result), .addr(effective), .load_op(load_op), .store_op(store_op),
        .lr(lr), .sc(sc), .atomic_op(atomic_op), .divide_op(divide_op), .write_rd(write_rd),
        .misaligned(misaligned), .mask(mask), .store_data(store_data),
        .load_data(load_data), .amo_data(amo_data));
    rv_control control(.*);
endmodule
