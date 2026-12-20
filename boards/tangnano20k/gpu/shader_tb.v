// Directed decoder and lane checks, including high bits hidden by the viewport.
module shader_tb;
  reg clk=0, rst=1, commit=0;
  reg [31:0] ins=0, scalar=0;
  wire valid;
  wire [47:0] x,y;
  shader dut(.clk(clk),.rst(rst),.instruction(ins),.a(scalar),
             .ext_retire(commit),.ext_valid(valid),.vx(x),.vy(y));
  always #5 clk=!clk;
  task issue(input [31:0] op,input [31:0] value,input accepted,input retire);
    begin
      ins=op; scalar=value; commit=retire;
      #1;
      if (valid!==accepted) $fatal(1,"decode %h",op);
      @(negedge clk);
    end
  endtask
  initial begin
    repeat (2) @(negedge clk);
    rst=0;
    issue(32'hb613e1d7,0,0,0); // unconfigured
    issue(32'hcc81f057,0,1,1);
    issue(32'hb413e1d7,0,0,0); // masked
    issue(32'hb613e2d7,0,0,0); // v5 destination
    issue(32'h00000013,0,0,0); // scalar NOP
    issue(32'h3e12e0d7,16'h8000,1,1);
    issue(32'h3e12e0d7,16'hffff,1,1);
    issue(32'h3e12e0d7,16'h0003,1,1);
    issue(32'h5e0341d7,7,1,1);
    issue(32'hb613e1d7,-2,1,0);
    if (x!==48'h0007_0007_0007) $fatal(1,"changed before retire");
    issue(32'hb613e1d7,-2,1,1);
    if (x!==48'h0001_0009_0007 || y!==0) $fatal(1,"MAC %h %h",x,y);
    $display("shader decode, retirement, wrap and negative MAC passed");
    $finish;
  end
endmodule
