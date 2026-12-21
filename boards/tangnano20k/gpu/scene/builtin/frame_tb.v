// Integrate the streamer, real SDRAM pins, four lanes, DMA and scanout.
// Drive just the CPU's MMIO port. Launch view 1 during view 0's raster.
module frame_tb;
    reg clk=0,rst=1,pix=0,wr=0;
    always #9 clk=!clk;
    always #10 pix=!pix;
    reg [31:0] addr=0,data=0,dq=0,stage=0;
    reg [1:0] port=0;
    wire [2:0] cmd;
    wire [1:0] ba;
    wire [10:0] ma;
    wire [31:0] value;
    wire drive;
    system dut(.clk(clk),.rst(rst),.uart_rx(1'b1),.sd_dat0(1'b1),.clk_27m(1'b0),
        .dq_in(dq),.dq_out(value),.dq_drive(drive),.O_sdram_ba(ba),.O_sdram_addr(ma),
        .O_sdram_ras_n(cmd[2]),.O_sdram_cas_n(cmd[1]),.O_sdram_wen_n(cmd[0]));
    reg [31:0] memory [0:2097151];
    reg [7:0] atlas [0:8191];
    reg [10:0] active;
    wire [20:0] address={ba,active,ma[7:0]};
    integer cycles=0,writes=0;
    always @(posedge clk) begin
        cycles<=cycles+1;
        if(cycles>10000000) $fatal(1,"frame timeout");
        dq<=stage;
        if(cmd==3) active<=ma;
        if(cmd==5) stage<=memory[address];
        if(cmd==4) begin
            if(!drive) $fatal(1,"missing write drive");
            memory[address]<=value;
            if(ba==3) writes<=writes+1;
        end
    end
    task store(input integer device,input integer offset,input integer v);
        begin
            port=device; addr=offset; data=v; wr=1;
            @(negedge clk);
            wr=0; addr=0; @(negedge clk);
        end
    endtask
    integer i,v,t,entry,fd,start;
    initial begin
        force dut.pix=pix;
        force dut.video_reset=rst;
        force dut.io_addr=addr; force dut.io_wdata=data;
        force dut.io_mask=4'hf; force dut.io_write=wr;
        force dut.select_pins=(port==0); force dut.select_sound=(port==1);
        force dut.select_plic=(port==2); force dut.ram_req=1'b0;
        $readmemh("vertices.hex",memory,81920,86140);
        $readmemh("atlas.hex",atlas);
        repeat(4) @(negedge clk);
        rst=0;
        for(i=0;i<8192;i=i+1) begin store(0,8,i); store(0,12,atlas[i]); end
        store(2,4,256); store(2,0,1407);
        for(v=0;v<2;v=v+1) begin
            while(dut.plic_rdata[0]) @(negedge clk);
            if(dut.plic_rdata[1]) $fatal(1,"overflow");
            start=cycles;
            for(t=0;t<80;t=t+1) begin
                port=2; addr=1024+v*512+t*4; @(negedge clk);
                entry=dut.plic_rdata;
                store(0,4,((v ? 26624 : 4096)+t*256+
                    (t<24 ? 0 : t>=40 ? 2048 : (t-24)*128))<<7);
                store(0,0,((t&1)<<16)|(entry&511));
                if(v==0 && t==0) begin store(2,4,181*65537); store(2,0,65536+1407); end
                while(dut.pins_rdata[0]) @(negedge clk);
                while(dut.tile_req) @(negedge clk);
                store(1,4,((t&1)<<14)|((1-v)<<13)|(t/8*480)|(t%8));
            end
            while(dut.tile_req) @(negedge clk);
            $display("Frame %d raster and transfer %d clocks",v,cycles-start);
            store(1,0,3-v);
            while(dut.sound_rdata[2:1]!=(3-v)) @(negedge clk);
            addr=8; @(negedge clk);
            if(dut.sound_rdata!==0 || writes!=153600*(v+1)) $fatal(1,"misses or writes");
            addr=4; @(negedge clk);
            $display("RGB %h",dut.sound_rdata);
            if(dut.sound_rdata!==(v ? 32'h8dc049fb : 32'h58b1b708)) $fatal(1,"RGB");
            fd=$fopen(v ? "frame1.raw" : "frame0.raw","wb");
            for(i=0;i<153600;i=i+1) begin
                entry=memory[1572864+(1-v)*262144+i];
                $fwrite(fd,"%c%c%c%c",entry[7:0],entry[15:8],entry[23:16],entry[31:24]);
            end
            $fclose(fd);
            addr=0; @(negedge clk);
        end
        if(!dut.plic.overlap) $fatal(1,"no overlap");
        $finish;
    end
endmodule
