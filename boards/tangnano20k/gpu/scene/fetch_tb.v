// The fast RAM is synchronous. Read hits are valid for a single cycle.
module fetch_tb;
  reg clk=0, rst=1, req=0, wr=0;
  reg [31:0] pc=32'h20000100, address=0, fast;
  wire [13:0] index;
  wire [3:0] mask;
  wire [31:0] data;
  wire ack;
  fabric dut(.clk(clk),.rst(rst),.pc(pc),.bus_valid(req),.bus_write(wr),
    .bus_addr(address),.bus_fetch(1'b0),.bus_mask(4'hf),.bus_wdata(32'd0),
    .boot_data(32'habcdef12),.ram_done(1'b0),.ram_data(32'h88888888),
    .fast_addr(index),.fast_data(fast),.fast_write(mask),.ack(ack),.rdata(data));
  always #5 clk=!clk;
  always @(posedge clk) fast<=32'h20000000+index*4;
  task access(input [31:0] target,input store,input hit,input [31:0] expected);
    begin
      req=1; address=target; wr=store;
      #1;
      if(ack!==hit || mask!==(store?15:0)) $fatal(1,"first cycle %h",target);
      if(!hit) begin
        @(negedge clk);
        if(ack!==1 || mask!==0) $fatal(1,"second cycle %h",target);
      end
      if(!store && data!==expected) $fatal(1,"read %h got %h",target,data);
      @(negedge clk);
      req=0; wr=0;
    end
  endtask
  initial begin
    repeat(2) @(negedge clk);
    rst=0;
    access(pc+4,0,0,pc+4);
    address=32'h80000000; // stale RAM decode must not win a hit
    @(negedge clk);
    access(pc+4,0,1,pc+4);
    @(negedge clk);
    access(pc+20,0,0,pc+20);
    @(negedge clk);
    access(32'h104,0,0,32'habcdef12);
    @(negedge clk);
    access(pc+4,1,0,0);
    access(pc+4,0,0,pc+4);
    $display("PASS: fast RAM hit, miss, branch, ROM alias and store");
    $finish;
  end
endmodule
