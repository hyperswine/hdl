// Drive the actual GPU subsystem and its texture and framebuffer RAMs.
// Replace CPU/MMIO and SDRAM only. Stall the read port periodically.
module stream_tb;
  reg clk=0,rst=1,write=0,done=0;
  reg [31:0] addr=0,data=0,response=0;
  reg [31:0] commands[0:102000];
  integer fd,out,i,value,count,accepted=0,draws=0,clears=0,delay=0;
  reg [31:0] expected=32'h80480000; // view 7
  system dut(.clk(clk),.rst(rst),.uart_rx(1'b1),.sd_dat0(1'b1),.dq_in(32'd0));
  always #1 clk=~clk;
  always @(posedge clk) if(!rst) begin
    if(dut.take) draws<=draws+1;
    if(dut.step && dut.blanking) clears<=clears+1;
    if(dut.dma_req) begin
      if(dut.dma_addr!==expected || dut.dma_write!==0 || accepted>=count)
        $fatal(1,"unexpected DMA access %h expected %h",dut.dma_addr,expected);
      if(done) begin
        done<=0;
        accepted<=accepted+1;
        expected<=expected+4;
        delay<=0;
      end else if(delay==((accepted%23==1)?12:6)) begin
        response<=commands[accepted];
        done<=1;
      end else delay<=delay+1;
    end else if(delay!=0) $fatal(1,"DMA request abandoned");
  end
  task store(input integer offset,input integer v);
    begin
      write=1; addr=offset; data=v;
      @(negedge clk);
      write=0; addr=0;
      @(negedge clk);
    end
  endtask
  initial begin
    force dut.io_addr=addr;
    force dut.io_wdata=data;
    force dut.io_mask=4'hf;
    force dut.io_write=write;
    force dut.select_pins=1'b1;
    force dut.ram_done=done;
    force dut.ram_data=response;
    force dut.ram_req=1'b0;
    force dut.bus_write=1'b0;
    fd=$fopen("trace.txt","r");
    out=$fopen("rtl.raw","wb");
    repeat(3) @(negedge clk);
    rst=0;
    for(i=0;i<8192;i=i+1) begin
      if($fscanf(fd,"%h",value)!=1) $fatal;
      store(8,i); store(12,value);
    end
    count=0;
    while($fscanf(fd,"%h",value)==1) begin
      commands[count]=value;
      count=count+1;
    end
    if(!count || count%20) $fatal;
    store(0,(7<<16)|(count/20));
    while(dut.pins_rdata[0]) @(negedge clk);
    if(accepted!=count || draws!=count/20 || clears!=1024)
      $fatal(1,"bad drain %d %d %d",accepted,draws,clears);
    for(i=0;i<16384;i=i+1) begin
      store(8,i);
      addr=8;
      @(negedge clk);
      if(^dut.pins_rdata===1'bx) $fatal;
      $fwrite(out,"%c",dut.pins_rdata[7:0]);
    end
    $display("PASS: %d DMA words, %d draws, %d clear clocks",accepted,draws,clears);
    $fclose(out);
    $finish;
  end
  initial #5000000 $fatal(1,"timeout");
endmodule
