// One queue transition, with arbitrary bus data and arbitrary controller
// state subject only to the occupancy, pending and padding invariants.
// The model shifts a single packed FIFO and keeps parallel fault marks.
module queue(input clk, ack, fault, input [31:0] data,
             output legal, safe, split, output [63:0] q, output [2:0] n,
             output reg [63:0] expected, output reg [3:0] count);
  wire advance, clear, upper, drop, pending;
  wire [3:0] faults;
  pipe_control dut(.clk(clk), .rst(1'b0), .ack(ack), .fault(fault), .rdata(data),
      .q_low(q[31:0]), .q_high(q[63:32]), .q_count(n), .q_faults(faults),
      .q_move(advance), .q_refill(clear), .q_upper(upper),
      .q_drop(drop), .q_pending(pending));

  wire push = pending && ack && !clear;
  wire [2:0] removed = advance ? (q[1:0] == 3 ? 2 : 1) : 0;
  wire [2:0] left = n - removed;
  wire [63:0] incoming = !push ? 0 : (upper ? data[31:16] : data);
  wire [3:0] marks = (push && fault) ? (upper ? 1 : 3) : 0;
  wire [3:0] size = clear ? 0 : left + (push ? (upper ? 1 : 2) : 0);
  reg [3:0] expected_faults;
  reg bounds;
  always @(posedge clk) begin
    expected <= clear ? 0 : (q >> {removed,4'd0}) | (incoming << {left,4'd0});
    expected_faults <= clear ? 0 : (faults >> removed) | (marks << left);
    count <= size;
    bounds <= removed <= n && size <= 4;
  end

  assign legal = n <= 4 && (!pending || n <= 2)
      && (!drop || (n >= 2 && q[1:0] == 3))
      && (q >> {n,4'd0}) == 0 && (faults >> n) == 0;
  assign safe = bounds && legal && count == n && q == expected && faults == expected_faults;
  // Require the precise split ADDI join to be admissible in the model.
  assign split = n == 1 && !advance && push && !upper && !fault && !faults
      && q[15:0] == 16'h8793 && data[15:0] == 16'h3287;
endmodule
