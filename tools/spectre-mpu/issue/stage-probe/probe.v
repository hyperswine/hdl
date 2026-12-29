// Intent: size and time the execute loop of a staged pipeline on the Tang
// Nano 20K before one is built: the register file, the operand forwarding
// and the ALU between two registers, for one instruction a clock (WIDE=0)
// and for two (WIDE=1). The plan that uses the figures is
// docs/2026-12-28-SPECTRE-MPU-STAGED-PIPELINE-PLAN.md.
//
// Not a processor: instruction fields come from a shift register and the
// results are folded onto one pin, so that nothing is optimised away and
// every path starts and ends at a register. Stages as in the plan:
//   R  read both operands from the register file (distributed RAM, read
//      without a clock), take the value being written this clock instead
//      when the index matches, register them with the indices;
//   X  replace an operand by the result of the instruction one or two
//      clocks ahead when the index matches, run the ALU, register;
//   M  register again (the data access would be here);
//   W  write the register file.
// EARLY=1 finds what to forward a clock before it is used. SHIFTS=0 leaves
// the shifter out of X (it would sit in M, and a shift's result would be
// ready a clock later, as a load's is).
// Two a clock doubles R, X, M and W, lets every operand take any of the four
// results ahead of it, and needs a register file with four reads and two
// writes. Distributed RAM has one write port, so that file is two banks of
// four copies and a 32-bit table saying which bank wrote each register last.

// One instruction's operand read stage. `wr*` are the writes of this clock.
module readstage #(parameter WRITES = 1) (
  input clk,
  input [4:0] ra, rb,
  input [WRITES-1:0] wen, input [WRITES*5-1:0] wreg, input [WRITES*32-1:0] wval,
  output reg [31:0] a, b, output reg [4:0] ia, ib);
  // banks: one per write port, each read twice
  // (both attributes: the first is read by yosys, the second by Gowin,
  // which otherwise moves the file into block RAM and the read a clock on)
  (* ram_style = "distributed" *) reg [31:0] bank0a [0:31] /* synthesis syn_ramstyle = "distributed_ram" */;
  (* ram_style = "distributed" *) reg [31:0] bank0b [0:31] /* synthesis syn_ramstyle = "distributed_ram" */;
  (* ram_style = "distributed" *) reg [31:0] bank1a [0:31] /* synthesis syn_ramstyle = "distributed_ram" */;
  (* ram_style = "distributed" *) reg [31:0] bank1b [0:31] /* synthesis syn_ramstyle = "distributed_ram" */;
  reg [31:0] newest;          // which bank holds each register (two writes only)
  wire [31:0] rawa = (WRITES == 2 && newest[ra]) ? bank1a[ra] : bank0a[ra];
  wire [31:0] rawb = (WRITES == 2 && newest[rb]) ? bank1b[rb] : bank0b[rb];
  reg [31:0] va, vb; integer k;
  always @* begin
    va = rawa; vb = rawb;
    for (k = 0; k < WRITES; k = k + 1) begin
      if (wen[k] && wreg[k*5 +: 5] == ra) va = wval[k*32 +: 32];
      if (wen[k] && wreg[k*5 +: 5] == rb) vb = wval[k*32 +: 32];
    end
    if (ra == 0) va = 0;
    if (rb == 0) vb = 0;
  end
  always @(posedge clk) begin
    a <= va; b <= vb; ia <= ra; ib <= rb;
    if (wen[0]) begin bank0a[wreg[4:0]] <= wval[31:0]; bank0b[wreg[4:0]] <= wval[31:0]; end
    if (WRITES == 2) begin
      if (wen[0]) newest[wreg[4:0]] <= 1'b0;
      if (wen[1]) begin bank1a[wreg[9:5]] <= wval[63:32]; bank1b[wreg[9:5]] <= wval[63:32]; newest[wreg[9:5]] <= 1'b1; end
    end
  end
endmodule

// One instruction's execute stage: forward from AHEAD older results, ALU.
// With EARLY the choice of what to forward comes in registers (`pa`, `pb`,
// one bit a source): it was worked out a clock before, in the read stage,
// from the destinations that were then one stage further back.
module execstage #(parameter AHEAD = 2, parameter SHIFTS = 1, parameter EARLY = 0) (
  input clk,
  input [31:0] a, b, imm, input [4:0] ia, ib, input useimm, input [3:0] op,
  input [AHEAD-1:0] fen, input [AHEAD*5-1:0] freg, input [AHEAD*32-1:0] fval,   // youngest first
  input [AHEAD-1:0] pa, pb,
  output reg [31:0] result, output reg taken);
  reg [31:0] x, y; integer k;
  always @* begin
    x = a; y = b;
    for (k = AHEAD - 1; k >= 0; k = k - 1) begin
      if (EARLY ? pa[k] : (fen[k] && freg[k*5 +: 5] == ia && ia != 0)) x = fval[k*32 +: 32];
      if (EARLY ? pb[k] : (fen[k] && freg[k*5 +: 5] == ib && ib != 0)) y = fval[k*32 +: 32];
    end
  end
  wire [31:0] z = useimm ? imm : y;
  wire [32:0] diff = {1'b0, x} - {1'b0, z};
  wire less = (x[31] ^ z[31]) ? (op[0] ? z[31] : x[31]) : diff[32];
  reg [31:0] r;
  always @* case (op[3:1])
    3'd0: r = op[0] ? diff[31:0] : x + z;
    3'd1: r = x & z;
    3'd2: r = x | z;
    3'd3: r = x ^ z;
    3'd4: r = {31'b0, less};
    3'd5: r = SHIFTS ? x << z[4:0] : x + z;
    3'd6: r = SHIFTS ? (op[0] ? $signed(x) >>> z[4:0] : x >> z[4:0]) : x + z;
    default: r = z;
  endcase
  always @(posedge clk) begin result <= r; taken <= op[0] ? less : (diff[31:0] == 0); end
endmodule

module top #(parameter WIDE = 0, parameter EARLY = 0, parameter SHIFTS = 1) (input clk, input din, output reg dout);
  localparam N = WIDE ? 2 : 1;
  // instruction fields from a shift register
  reg [N*64-1:0] feed;
  always @(posedge clk) feed <= {feed[N*64-2:0], din};
  wire [31:0] ra [0:1], rb [0:1]; wire [4:0] ria [0:1], rib [0:1];
  // pipeline registers of each lane: destination, enable, result
  reg [4:0] xd [0:1], md [0:1], wd [0:1]; reg xe [0:1], me [0:1], we [0:1];
  wire [31:0] xr [0:1]; reg [31:0] mr [0:1], wr [0:1];
  reg [31:0] ximm [0:1]; reg [3:0] xop [0:1]; reg xuse [0:1];
  wire xt [0:1];
  // EARLY: which results each operand will take, found in the read stage.
  // The instruction now in X will be in M when this one executes, and the
  // one in M will be in W. With two lanes, lane 1 of this very clock is
  // older than nothing here: pairs never depend on each other.
  reg [2*N-1:0] pa [0:1], pb [0:1];
  wire [N-1:0] wen; wire [N*5-1:0] wreg; wire [N*32-1:0] wval;
  genvar g;
  generate for (g = 0; g < N; g = g + 1) begin : lane
    wire [63:0] f = feed[g*64 +: 64];
    assign wen[g] = we[g]; assign wreg[g*5 +: 5] = wd[g]; assign wval[g*32 +: 32] = wr[g];
    readstage #(.WRITES(N)) rd (.clk(clk), .ra(f[4:0]), .rb(f[9:5]), .wen(wen), .wreg(wreg), .wval(wval),
      .a(ra[g]), .b(rb[g]), .ia(ria[g]), .ib(rib[g]));
    always @(posedge clk) begin
      xd[g] <= f[14:10]; xe[g] <= f[15]; xop[g] <= f[19:16]; xuse[g] <= f[20]; ximm[g] <= {{20{f[32]}}, f[32:21]};
      md[g] <= xd[g]; me[g] <= xe[g]; mr[g] <= xr[g];
      pa[g] <= WIDE ? {me[0] && md[0] == f[4:0] && f[4:0] != 0, me[1] && md[1] == f[4:0] && f[4:0] != 0,
                       xe[0] && xd[0] == f[4:0] && f[4:0] != 0, xe[1] && xd[1] == f[4:0] && f[4:0] != 0}
                    : {me[0] && md[0] == f[4:0] && f[4:0] != 0, xe[0] && xd[0] == f[4:0] && f[4:0] != 0};
      pb[g] <= WIDE ? {me[0] && md[0] == f[9:5] && f[9:5] != 0, me[1] && md[1] == f[9:5] && f[9:5] != 0,
                       xe[0] && xd[0] == f[9:5] && f[9:5] != 0, xe[1] && xd[1] == f[9:5] && f[9:5] != 0}
                    : {me[0] && md[0] == f[9:5] && f[9:5] != 0, xe[0] && xd[0] == f[9:5] && f[9:5] != 0};
      wd[g] <= md[g]; we[g] <= me[g]; wr[g] <= mr[g];
    end
  end endgenerate
  // results ahead of an instruction in execute, youngest first: the M stage
  // of both lanes (lane 1 is the younger of a pair), then the W stage.
  generate if (WIDE) begin : two
    wire [3:0] fen = {we[0], we[1], me[0], me[1]};
    wire [19:0] freg = {wd[0], wd[1], md[0], md[1]};
    wire [127:0] fval = {wr[0], wr[1], mr[0], mr[1]};
    execstage #(.AHEAD(4), .SHIFTS(SHIFTS), .EARLY(EARLY)) x0 (.clk(clk), .a(ra[0]), .b(rb[0]), .imm(ximm[0]), .ia(ria[0]), .ib(rib[0]),
      .useimm(xuse[0]), .op(xop[0]), .fen(fen), .freg(freg), .fval(fval), .pa(pa[0]), .pb(pb[0]), .result(xr[0]), .taken(xt[0]));
    // the second lane is plain arithmetic: no shifter
    execstage #(.AHEAD(4), .SHIFTS(0), .EARLY(EARLY)) x1 (.clk(clk), .a(ra[1]), .b(rb[1]), .imm(ximm[1]), .ia(ria[1]), .ib(rib[1]),
      .useimm(xuse[1]), .op(xop[1]), .fen(fen), .freg(freg), .fval(fval), .pa(pa[1]), .pb(pb[1]), .result(xr[1]), .taken(xt[1]));
    always @(posedge clk) dout <= ^{wr[0], wr[1], xt[0], xt[1]};
  end else begin : one
    wire [1:0] fen = {we[0], me[0]};
    wire [9:0] freg = {wd[0], md[0]};
    wire [63:0] fval = {wr[0], mr[0]};
    execstage #(.AHEAD(2), .SHIFTS(SHIFTS), .EARLY(EARLY)) x0 (.clk(clk), .a(ra[0]), .b(rb[0]), .imm(ximm[0]), .ia(ria[0]), .ib(rib[0]),
      .useimm(xuse[0]), .op(xop[0]), .fen(fen), .freg(freg), .fval(fval), .pa(pa[0]), .pb(pb[0]), .result(xr[0]), .taken(xt[0]));
    always @(posedge clk) dout <= ^{wr[0], xt[0]};
  end endgenerate
endmodule
