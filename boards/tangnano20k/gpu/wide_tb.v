// One execute cycle followed by one retire cycle per issued instruction.
module wide_tb;
  reg clk=0, rst=1, retire=0;
  reg [31:0] ins=0, a=0;
  wire valid;
  wire [47:0] x0,x1,y0,y1;
  wide dut(.clk(clk),.rst(rst),.instruction(ins),.a(a),.ext_valid(valid),
    .ext_retire(retire),.vx0(x0),.vx1(x1),.vy0(y0),.vy1(y1));
  always #5 clk=!clk;
  task issue(input [31:0] op,input [31:0] value,input expected);
    reg [191:0] before_exec;
    begin
      before_exec={x0,x1,y0,y1};
      ins=op; a=value;
      @(negedge clk);
      if (valid!==expected) $fatal(1,"decode %h address/scalar %h",op,value);
      if ({x0,x1,y0,y1}!==before_exec) $fatal(1,"early write");
      retire=expected;
      @(negedge clk);
      retire=0;
    end
  endtask
  initial begin
    repeat (3) @(negedge clk);
    rst=0;
    issue(32'h0204d087,32'h20000000,0); // before configuration
    issue(32'hcc81f057,0,0); // VL=3
    issue(32'hcc837057,0,1);
    issue(32'h0204d087,32'h20000002,0); // not a row start
    issue(32'h0204d087,32'h20000030,0); // outside ROM
    issue(32'h0004d087,32'h20000000,0); // masked
    issue(32'h0204d087,32'h20000000,1);
    issue(32'h0209d187,32'h20000020,1);
    if (x0!==48'h0008_0008_0008 || x1!==48'h0037_0037_0037)
      $fatal(1,"load dropped a bank");
    issue(32'hb613e1d7,-2,1);
    if (x0!==48'h0008_ffe8_0008 || x1!==48'h0037_0057_0037)
      $fatal(1,"wrong signed products or lane order");
    issue(32'hb613e1d7,4096,1); // 16*4096 wraps to zero
    if (x0!==48'h0008_ffe8_0008 || x1!==48'h0037_0057_0037 || {y0,y1}!==0)
      $fatal(1,"lane overflow or register corruption");
    $display("six-lane ROM, decode, retirement, negative MAC and wrap passed");
    $finish;
  end
endmodule
