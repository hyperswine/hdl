// Decode the two-frame benchmark, one byte at a time at two clocks per bit.
module tb;
  reg clk=0, rst=1;
  wire tx;
  system dut(.clk(clk), .rst(rst), .uart_tx(tx));
  always #5 clk=!clk;
  integer cycles=0, start_cycle, last_start, faces=0, frames=0, samples=0;
  integer f, i, j;
  reg [7:0] data;
`ifdef PIPE
  `include "monitor.vh"
`endif
  always @(posedge clk) if (!rst) begin
    cycles<=cycles+1;
    if (dut.halted) $fatal(1,"trap pc=%h cause=%d",dut.pc,dut.trap_cause);
    if ((dut.clear || dut.draw || dut.finish) && dut.busy) $fatal(1,"overlap");
    if (dut.clear) begin
      if (!frames) start_cycle<=cycles;
      last_start<=cycles;
      samples<=0;
      faces<=0;
    end
    if (dut.sample) samples<=samples+1;
    if (dut.draw) begin
      faces<=faces+1;
      if (dut.scale[15:0]<65 || dut.scale[31:16]==0) $fatal(1,"bad scale");
    end
    if (dut.finish) begin
      if (faces!=29) $fatal(1,"face count %d",faces);
      frames<=frames+1;
      $display("frame %0d faces=%0d blocks=%0d clocks=%0d",frames,faces,samples,cycles-last_start);
    end
    if (cycles>2000000) $fatal(1,"timeout pc=%h",dut.pc);
  end
  initial begin
    f=$fopen("sim.bin","wb");
    repeat(5) @(negedge clk);
    rst=0;
    for (j=0; j<65552; j=j+1) begin
      @(negedge tx);
      if (j==0) begin
        if (frames!=2 || dut.clocks!==cycles-start_cycle-2 ||
            dut.last_clocks!==cycles-last_start-2) $fatal(1,"counter discrepancy %d %d",dut.clocks,cycles-start_cycle);
        $display("measured clocks=%0d final=%0d",dut.clocks,dut.last_clocks);
      end
      #30;
      for (i=0; i<8; i=i+1) begin
        if (^tx===1'bx) $fatal(1,"unknown bit at byte %d",j);
        data[i]=tx;
        #20;
      end
      if (tx!==1) $fatal(1,"bad stop bit");
      $fwrite(f,"%c",data);
    end
    $fclose(f);
    $finish;
  end
endmodule
