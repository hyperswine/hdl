// Compare the early write port with the normal execute unit. The controller
// state at this edge is symbolic. Restrict it to a legal early instruction.
module short_alu(input clk, input [31:0] a, b,
                 output eligible, output equal, output [31:0] insn, fast, full);
  wire exec, retire;
  pipe_control control(.clk(clk), .rst(1'b0), .a(a), .bdata(b),
      .instruction(insn), .exec(exec), .retire(retire),
      .alu_result(full), .wb_now(fast));
  pipe_execute execute(.instruction(insn), .a(a), .bdata(b), .result(full));
  wire [6:0] op = insn[6:0];
  wire [2:0] f = insn[14:12];
  wire basic = f == 0 || f == 4 || f == 6 || f == 7;
  wire regop = op == 7'h33 && (insn[31:25] == 0 || (f == 0 && insn[31:25] == 32));
  assign eligible = exec && retire && (op == 7'h37 || (basic && (regop || op == 7'h13)));
  assign equal = fast == full;
endmodule
