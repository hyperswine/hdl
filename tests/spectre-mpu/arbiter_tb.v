// PINS_REGISTERED: the design samples the data pins through its own register,
// on the port dq_pad.
`ifdef PINS_REGISTERED
`define DQ_PORT dq_pad
`else
`define DQ_PORT dq_in
`endif
// Concurrent vertex/CPU reads and bin/frame writes. Check ownership,
// CAS latency, row/bank selection and the 32-word serialization order.
// The chip answers a READ after the CAS latency: `stage` then `dq` is
// latency 2. Building with CAS3 adds one more clock through `late`.
`ifdef CAS3
`define READ_STAGE late
`else
`define READ_STAGE stage
`endif
module arbiter_tb #(parameter integer CLOCK_MHZ = 54);
    reg clk=0,rst=1;
    always #1 clk=!clk;
    reg cpu=1,vertex=1,bin=1,tile=1;
    wire cpu_done,vertex_done,bin_done,tile_done,drive;
    wire [4:0] col;
    wire [31:0] dout,rdata;
    wire [2:0] cmd;
    wire [10:0] ma;
    wire [1:0] bank;
    wire [3:0] dqm;
    reg [31:0] dq,stage;
    reg [31:0] late=0;
    always @(posedge clk) late<=stage;
    reg [10:0] row;
    integer reads=0,writes=0;
    reg [4:0] delayed;
    always @(posedge clk) delayed<=col;
    sdram dut(.clk(clk),.rst(rst),.vertex_req(vertex),.vertex_addr(32'h80050008),
      .vertex_done(vertex_done),.fill_req(1'b0),.fill_addr(32'd0),.ram_req(cpu),.ram_done(cpu_done),.bus_addr(32'h8004000c),
      .bus_mask(4'hf),.bus_wdata(32'd0),.bus_write(1'b0),.ram_data(rdata),
      .bin_req(bin),.bin_slot(16'ha123),.bin_done(bin_done),.bin_word({27'd123,delayed}),
      .tile_req(tile),.tile_addr(14'h1234),.tile_done(tile_done),.tile_col(col),
      .tile_word({27'd321,delayed}),.`DQ_PORT(dq),.dq_out(dout),.dq_drive(drive),
      .line_req(1'b0),.line_row(11'd0),.cmd_req(1'b0),.cmd_addr(16'd0),
      .O_sdram_ba(bank),.O_sdram_addr(ma),.O_sdram_dqm(dqm),
      .O_sdram_ras_n(cmd[2]),.O_sdram_cas_n(cmd[1]),.O_sdram_wen_n(cmd[0]));
    initial begin
        repeat(4) @(negedge clk); rst=0;
        // Allow the controller's 200 us power-up delay at the selected
        // frequency, then the same 2200-cycle transaction budget.
        repeat(200 * CLOCK_MHZ + 2200) @(negedge clk);
        $fatal(1,"timeout");
    end
    always @(posedge clk) if(!rst) begin
        dq<=`READ_STAGE; stage<='bx;
        if(cmd==3) row<=ma;
        if(cmd==5) begin
            if({bank,row,ma[7:0]}!==(reads ? 21'h10003 : 21'h14002)) $fatal(1,"read address");
            stage<=1234+reads;
            reads<=reads+1;
        end
        if(vertex_done) begin
            if(!vertex || cpu_done || rdata!==1234) $fatal(1,"vertex ack");
            vertex<=0;
        end
        if(cpu_done) begin
            if(vertex || !cpu || rdata!==1235) $fatal(1,"CPU ack");
            cpu<=0;
        end
        if(cmd==4) begin
            if(cpu || !drive || dqm!==0 || ma[10]!==(&ma[4:0])) $fatal(1,"write");
            if({bank,row,ma[7:5]}!==(writes<32 ? 16'ha123 : 16'hd234)) $fatal(1,"slot");
            if(dout!==((writes<32 ? 123 : 321)*32+writes%32)) $fatal(1,"data word %d saw %d at col %d",writes,dout,col);
            writes<=writes+1;
        end
        if(bin_done) begin
            if(!bin || tile_done || writes!=32) $fatal(1,"bin ack");
            bin<=0;
        end
        if(tile_done) begin
            if(bin || writes!=64 || reads!=2) $fatal(1,"tile ack");
            $display("PASS concurrent CPU, vertex, bin and framebuffer traffic");
            $finish;
        end
    end
endmodule
