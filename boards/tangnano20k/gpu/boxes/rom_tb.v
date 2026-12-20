// Exercise hits, redirects and MMIO aliases with a synchronous test ROM.
module rom_tb;
  reg clk=0, rst=1, request=0, wr=0, full=0;
  reg [31:0] pc=0, addr=0, boot;
  wire [7:0] index;
  wire hit, ack, fault, clear, draw, finish;
  reg [31:0] wdata=0;
  wire [31:0] data;
  always #5 clk=!clk;
  always @(posedge clk) boot <= 32'hcafe0000+index;
  fabric dut(.clk(clk),.rst(rst),.bus_valid(request),.bus_write(wr),
    .bus_addr(addr),.bus_wdata(wdata),.clear(clear),.draw(draw),.finish(finish),.busy(full),.pc(pc),.boot_data(boot),
    .rom_addr(index),.lookahead_hit(hit),.ack(ack),.fault(fault),.rdata(data));

  task access(input [31:0] at, input write_op, expected_hit, expected_fault);
    begin
      addr=at; wr=write_op; request=1;
      #1;
      if (hit!==expected_hit || ack!==expected_hit) $fatal(1,"first cycle %h",at);
      if (!expected_hit) begin
        @(negedge clk);
        if (!ack || hit) $fatal(1,"miss handshake %h",at);
      end
      if (write_op && at==32'h10000000 && !expected_fault && wdata<3) begin
        if ({finish,draw,clear} !== (3'b001 << wdata)) $fatal(1,"wrong command");
      end else if ({finish,draw,clear} !== 0) $fatal(1,"spurious command");
      if (fault!==expected_fault) $fatal(1,"fault %h",at);
      if (!expected_fault && !write_op && at<1024 && data!==32'hcafe0000+at[9:2])
        $fatal(1,"stale ROM data at %h",at);
      if (at==32'h10000000 && !write_op && data!=={31'b0,full})
        $fatal(1,"MMIO read returned ROM data");
      @(negedge clk);
      request=0; wr=0;
    end
  endtask
  initial begin
    repeat(3) @(negedge clk);
    rst=0;
    access(0,0,0,0);                      // cold
    pc=0; @(negedge clk); access(4,0,1,0);
    pc=4; @(negedge clk); access(84,0,0,0); // branch
    pc=84; @(negedge clk); access(88,1,0,1);
    pc=1020; @(negedge clk); access(1024,0,0,1);
    full=1;
    @(negedge clk); access(32'h10000000,0,0,0);
    @(negedge clk); access(32'h10000000,1,0,1);
    full=0;
    @(negedge clk); access(32'h10000000,1,0,0);
    wdata=1;
    @(negedge clk); access(32'h10000000,1,0,0);
    wdata=2;
    @(negedge clk); access(32'h10000000,1,0,0);
    @(negedge clk); access(32'h10000004,1,0,0);
    wdata=3;
    @(negedge clk); access(32'h10000000,1,0,0);
    $display("ROM cold, sequential, branch, range, write and MMIO checks passed");
    $finish;
  end
endmodule
