module bench;
 reg clk=0, rst=1;
 wire tx;
 system dut(.clk(clk),.rst(rst),.uart_tx(tx));
 always #5 clk=!clk;
 integer n=0, prev, first, cycle=0, faces=0, samples=0;
`ifdef PIPE
 localparam interval=25288, duration=25286, blocks=25221;
 wire [31:0] frames=n;
 `include "monitor.vh"
`else
 localparam interval=42629, duration=42605, blocks=37509;
`endif
 always @(posedge clk) if(!rst) begin
    cycle<=cycle+1;
    if(dut.halted||cycle>2800000) $fatal(1,"trap or timeout");
    if(dut.clear) begin
        if(n==0) first<=cycle;
        else if(cycle-prev!=interval) $fatal(1,"cycle drift");
        prev<=cycle;
        faces<=0; samples<=0;
    end
    if(dut.sample) samples<=samples+1;
    if(dut.draw) faces<=faces+1;
    if(dut.finish) begin
        if(cycle-prev!=duration || faces!=29 || samples!=blocks) $fatal(1,"mismatch");
        n<=n+1;
    end
    if(dut.sending) begin
        if(n!=64 || dut.clocks!==cycle-first-1 || dut.last_clocks!==duration) $fatal(1,"timing");
        $display("PASS: %d frames %d cycles, %d final, %d blocks per frame",n,dut.clocks,dut.last_clocks,samples);
        $finish;
    end
 end
 initial begin repeat(5) @(negedge clk); rst=0; end
endmodule
