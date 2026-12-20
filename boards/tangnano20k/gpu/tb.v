// Receive the actual serial bit stream at two clocks per bit.
module tb;
  reg clk=0, rst=1;
  wire tx;
  system dut(.clk(clk),.rst(rst),.uart_tx(tx));
  always #5 clk = !clk;
  integer cycles=0, probes=0, samples=0, start_cycle=0, draws=0;
  integer f, i, j;
  reg [7:0] data;
  always @(posedge clk) if (!rst) begin
    cycles <= cycles+1;
    if (dut.halted) $fatal(1,"trap pc=%h cause=%d",dut.pc,dut.trap_cause);
    if (dut.submit) begin
      if (dut.busy) $fatal(1,"busy submission");
      if (draws==0 && {dut.vx,dut.vy} !== 96'h001800380008_003800180008)
        $fatal(1,"first vertex transform");
      if (draws==1 && {dut.vx,dut.vy} !== 96'h002700070037_000700270037)
        $fatal(1,"second vertex transform");
      probes <= 0; samples <= 0; start_cycle <= cycles; draws <= draws+1;
      $display("submit %d x=%h y=%h",cycles,dut.vx,dut.vy);
    end
    if (dut.coarse) probes <= probes+1;
    if (dut.shading) samples <= samples+1;
    if (cycles>210000) $fatal(1,"timeout pc=%h",dut.pc);
  end
  initial begin
    f=$fopen("frames.bin","wb");
    repeat(5) @(negedge clk);
    rst=0;
    for (j=0; j<8194; j=j+1) begin
      @(negedge tx);
      if (j%4097==0) begin
        $display("first start bit at %0d clocks after submit, %0d probes, %0d samples",cycles-start_cycle,probes,samples);
        if (probes!=64 || samples!=1920) $fatal(1,"tile traversal");
        // Firmware must finish the next transform during this render.
        if (draws==1 && {dut.vx,dut.vy} !== 96'h002700070037_000700270037)
          $fatal(1,"no CPU/GPU overlap");
      end
      #30;
      for (i=0; i<8; i=i+1) begin
        if (^tx===1'bx) $fatal(1,"unknown bit");
        data[i]=tx;
        #20;
      end
      if (tx!==1) $fatal(1,"bad stop bit");
      $fwrite(f,"%c",data);
    end
    if (draws!=2) $fatal(1,"wrong number of draws");
    $fclose(f);
    $finish;
  end
endmodule
