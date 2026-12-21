// Simulate the actual SDRAM command pins, including a two-cycle read
// latency. Verify one tile's writes and a complete native scan.
module wide_tb;
    reg clk=0,pix=0,rst=1,wr=0;
`ifdef SPLIT
    always #81 clk=!clk;
    always #80 pix=!pix;
`else
    always #9 clk=!clk;
    always #10 pix=!pix;
`endif
    wire [31:0] status,addr,wdata,dq_out;
    wire [3:0] mask,dqm;
    wire req,wren,done,drive;
    wire [10:0] row,ma;
    wire [1:0] ba;
    wire line_req,ack,valid;
    wire [7:0] col;
    wire [2:0] cmd;
    wire [13:0] point;
    wire [23:0] rgb;
    wire de,hs,vs,fault;
    reg [31:0] mmio=0,data=0,dq=0,stage=0;
    reg [15:0] sample;
    always @(posedge clk) sample<={4'h0,point[13:2]};

`ifdef PIPE
    wire tile_req,tile_done;
    wire [13:0] tile_addr;
    wire [4:0] tile_col;
    wire [31:0] tile_word;
    assign req=0;
    assign addr=0;
    assign wdata=0;
    assign mask=0;
    assign wren=0;
`endif
    wide_scanout dut(.clk(clk),.pix(pix),.rst(rst),.video_reset(rst),
        .select_sound(wr),.io_write(wr),.io_addr(mmio),.io_wdata(data),
        .sound_rdata(status),.sound_fault(fault),.point(point),.cpu_point(14'd0),
        .read0(sample),.read1(sample+16'd1),.read2(sample+16'd2),.read3(sample+16'd3),
`ifdef PIPE
        .tile_req(tile_req),.tile_done(tile_done),.tile_addr(tile_addr),.scanning(1'b0),
        .tile_col(tile_col),.tile_word(tile_word),.dq_in(dq),
`else
        .dma_req(1'b0),.dma_write(1'b0),.dma_addr(32'd0),.bus_wdata(32'd0),.bus_mask(4'd0),
        .mem_done(done),.mem_req(req),.mem_write(wren),.mem_addr(addr),
        .mem_mask(mask),.mem_data(wdata),.dq_in(dq),
`endif
        .line_row(row),.line_req(line_req),.line_ack(ack),.line_valid(valid),.line_col(col),
        .rgb(rgb),.de(de),.hs(hs),.vs(vs));
    sdram mem(
`ifdef PIPE
        .tile_req(tile_req),.tile_done(tile_done),.tile_addr(tile_addr),.cmd_req(1'b0),
        .tile_col(tile_col),.tile_word(tile_word),.cmd_addr(16'd0),
`endif
        .clk(clk),.rst(rst),.line_req(line_req),.line_row(row),.line_ack(ack),
        .line_valid(valid),.line_col(col),.ram_req(req),.ram_done(done),.bus_addr(addr),
        .bus_write(wren),.bus_mask(mask),.bus_wdata(wdata),.dq_in(dq),
        .dq_drive(drive),.dq_out(dq_out),.O_sdram_ba(ba),.O_sdram_addr(ma),.O_sdram_dqm(dqm),
        .O_sdram_ras_n(cmd[2]),.O_sdram_cas_n(cmd[1]),.O_sdram_wen_n(cmd[0]));

`ifdef PIPE
    wire close_row=(&ma[4:0]);
`else
    wire close_row=1'b1;
`endif
    integer writes=0,reads=0,j,x,y;
    reg [10:0] active;
    reg [23:0] palette[0:255];
    reg [31:0] signature=0;
    always @(posedge clk) begin
        dq<=stage; stage<=32'hxxxxxxxx;
        if(cmd==3) active<=ma;
        if(cmd==4) begin
            if(ba!=3 || active!=1024+480+writes/32 || ma[10]!=close_row || ma[9:0]!=224+writes%32 ||
               !drive || dqm!=0) $fatal(1,"tile address");
            for(j=0;j<4;j=j+1)
                if(dq_out[j*8+:8]!==((writes+j)&255)) $fatal(1,"tile contents");
            writes<=writes+1;
        end
        if(cmd==5) begin
            if(ba!=3 || active!=reads/256 || ma[7:0]!=reads%256 ||
                ma[10]!=(&ma[7:0])) $fatal(1,"read address %d",reads);
            for(j=0;j<4;j=j+1) stage[j*8+:8]<=(reads*4+j)^(reads/256);
            reads<=reads+1;
        end
    end
    initial begin
        $readmemh("palette.hex",palette);
        repeat(4) @(negedge clk);
        rst=0;
        // Enable page 0. Write the last tile of page 1 during active scan.
        wr=1; data=2; @(negedge clk); wr=0;
        wait(dut.front==2);
        wait(de); @(negedge pix);
        for(y=0;y<600;y=y+1)
            for(x=0;x<1312;x=x+1) begin
                if(de!==(x<1024) || hs!==!(x>=1072 && x<1168) || vs!==0)
                    $fatal(1,"sync %d %d",x,y);
                if(de) begin
                    if(rgb!==palette[(x^y)&255]) $fatal(1,"pixel %d %d %h",x,y,rgb);
                    signature={signature[26:0],signature[31:27]}+rgb;
                end
                @(negedge pix);
            end
        repeat(10) @(negedge clk);
`ifdef PIPE
        if(status!==32'h20014 || reads!=153600 || writes!=1920)
`else
        if(status!==32'h20004 || reads!=153600 || writes!=3840)
`endif
            $fatal(1,"frame status %h %d %d",status,reads,writes);
        mmio=4; #1;
        if(status!==signature) $fatal(1,"hash");
        mmio=8; #1;
        if(status!==0) $fatal(1,"late lines");
        $display("PASS 614400 pixels, 600 SDRAM rows and concurrent tile DMA");
        $finish;
    end
    initial begin
        wait(dut.front==2 && de);
        @(negedge clk); wr=1; mmio=4; data=(1<<13)|(480<<3)|7;
        @(negedge clk); wr=0; mmio=0;
    end
    initial begin repeat(1700000) @(posedge pix); $fatal(1,"timeout"); end
endmodule
