// Four engines, five planes per engine, including back-to-back plane transitions.
module tb;
`ifdef PROFILE_max
  localparam planes=21;
  wire extra_shading=dut.raster4.shading;
`else
  localparam planes=20;
  wire extra_shading=1'b1;
`endif
  reg clk=0, rst=1;
  wire tx;
  system dut(.clk(clk),.rst(rst),.uart_tx(tx));
  always #5 clk=!clk;
  integer cycles=0, start_cycle=0, loads=0, macs=0, draws=0;
  integer samples0=0, samples1=0, samples2=0, samples3=0, overlap=0;
  integer f, i, j, ends=0;
  reg [7:0] data;
  always @(posedge clk) if (!rst) begin
    cycles <= cycles+1;
    if (dut.halted) $fatal(1,"trap pc=%h cause=%d",dut.pc,dut.trap_cause);
    if (dut.ext_retire && dut.ext_valid) begin
      if (dut.instruction[6:0]==7'h07) loads <= loads+1;
      if (dut.instruction[31:25]==7'h5b) macs <= macs+1;
    end
    // Once the UART has latched the last byte the buffer can be reused,
    // even though the stop bit has not yet reached the host.
    if (dut.end_frame) begin
      if (dut.sent !== (ends%planes==planes-1)) $fatal(1,"wrong bank release");
      ends <= ends+1;
    end
    if (dut.submit) begin
      if (ends!=planes*draws) $fatal(1,"overwrote live framebuffer");
      if (dut.busy) $fatal(1,"busy submission");
      if (draws==0 && (loads!=4 || macs!=4)) $fatal(1,"unexpected vector counts");
      if ({dut.vx2,dut.vy2} !== 96'h000d001d003d_000d003d001d ||
          {dut.vx3,dut.vy3} !== 96'h003200220002_003200020022)
        $fatal(1,"wrong upper vertices");
      if ({dut.vx0,dut.vy0} !== 96'h001800380008_003800180008 ||
          {dut.vx1,dut.vy1} !== 96'h002700070037_000700270037)
        $fatal(1,"wrong lower vertex transform");
      start_cycle <= cycles;
      draws <= draws+1;
    end
    if (dut.raster2.shading) samples2 <= samples2+1;
    if (dut.raster3.shading) samples3 <= samples3+1;
    if (dut.raster0.shading) samples0 <= samples0+1;
    if (dut.raster1.shading) samples1 <= samples1+1;
    if (dut.raster0.shading && dut.raster1.shading && dut.raster2.shading && dut.raster3.shading && extra_shading) overlap <= overlap+1;
    if (cycles>2000000) $fatal(1,"timeout pc=%h",dut.pc);
  end
  initial begin
    f=$fopen("frames.bin","wb");
    repeat(5) @(negedge clk);
    rst=0;
    for (j=0; j<planes*4097; j=j+1) begin
      @(negedge tx);
      if (j==0) begin
        $display("batch ready in %0d clocks, samples %0d/%0d/%0d/%0d, simultaneous %0d",cycles-start_cycle,samples0,samples1,samples2,samples3,overlap);
        if (samples2!=1856 || samples3!=1856 || samples0!=1920 || samples1!=1920 || overlap==0)
          $fatal(1,"independent tile traversal");
        if (macs!=8) $fatal(1,"second transform did not overlap");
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
    if (ends!=planes || draws<1) $fatal(1,"incomplete batch");
    $fclose(f);
    $finish;
  end
endmodule
