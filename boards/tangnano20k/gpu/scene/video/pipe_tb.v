// Exercise the generated walker, depth/colour RAMs and SDRAM controller.
// Replace the CPU, fabric and PHY. Model CAS latency at the actual pins.
module pipe_tb;
    reg clk=0, rst=1, pix=0;
`ifdef SPLIT
    always #81 clk=!clk;
    always #80 pix=!pix;
`else
    always #9 clk=!clk;
    always #10 pix=!pix;
`endif
    reg [31:0] addr=0, data=0, stage=0, dq=0;
    reg wr=0, screen=0;
    wire select_gpu=!screen;
    wire [2:0] cmd;
    wire [1:0] ba;
    wire [10:0] ma;
    wire [31:0] value;
    wire drive;
    system dut(.clk(clk),.rst(rst),.uart_rx(1'b1),.sd_dat0(1'b1),.clk_27m(1'b0),
        .dq_in(dq),.dq_out(value),.dq_drive(drive),.O_sdram_ba(ba),.O_sdram_addr(ma),
        .O_sdram_ras_n(cmd[2]),.O_sdram_cas_n(cmd[1]),.O_sdram_wen_n(cmd[0]));
    reg [31:0] list [0:255];
    integer i,j,reads=0,writes=0,overlap=0;
    reg [10:0] active;
    reg [7:0] colour;
    always @(posedge clk) begin
        dq<=stage; stage<=32'hxxxxxxxx;
        if(dut.scanning && dut.tile_req) overlap<=overlap+1;
        if(cmd==3) active<=ma;
        if(cmd==5) begin
            if(ba!=1 || active!=5 || ma[10]!=(ma[4:0]==19) || ma[4:0]>=20)
                $fatal(1,"descriptor address %d %d %d",ba,active,ma);
            stage<=list[ma[7:0]];
            reads<=reads+1;
        end
        if(cmd==4) begin
            if(!drive || ba!=3 || active!=1024+120+(writes%1920)/32 ||
               ma[7:0]!=64+(writes/1920)*32+writes%32 || ma[10]!=(&ma[4:0]))
                $fatal(1,"bad tile write %d %d %d",writes,active,ma);
            for(j=0;j<4;j=j+1) begin
                colour=(writes<1920 ? 64 : 128) | ((writes*4+j)%32);
                if(writes%1920==0 && j<2) colour=colour|192;
                if(value[8*j+:8]!==colour)
                    $fatal(1,"bad colour group %d lane %d got %h expected %h",writes,j,value,colour);
            end
            writes<=writes+1;
        end
    end
    task store(input integer page,input integer offset,input integer v);
        begin
            screen=page; addr=offset; data=v; wr=1;
            @(negedge clk);
            wr=0; @(negedge clk);
        end
    endtask
    task draw(input integer first,input integer mode);
        begin
            store(0,4,32'h80201400+first*128);
            store(0,0,mode|3);
            while(dut.pins_rdata[0]) @(negedge clk);
        end
    endtask
    task drain;
        begin
            while(dut.tile_req) @(negedge clk);
        end
    endtask
    initial begin
        force dut.pix=pix;
        force dut.video_reset=rst;
        force dut.io_addr=addr; force dut.io_wdata=data;
        force dut.io_mask=4'hf; force dut.io_write=wr;
        force dut.select_pins=select_gpu;
        force dut.select_sound=screen;
        force dut.ram_req=1'b0;
        for(i=0;i<256;i=i+1) list[i]=0;
        // Two sets of 3 draws. A full tile, a two-pixel edge at a
        // closer depth and an equal-depth tie that must not overwrite it.
        for(i=0;i<6;i=i+1) begin
            list[32*i]=i%3==0 ? (i<3 ? 8 : 16) : (i%3==1 ? 24 : 0);
            list[32*i+1]=i%3==0 ? 32'h3b7f0000 : 32'h00030000;
            list[32*i+2]=1; list[32*i+3]=i%3==0 ? 0 : -1;
            list[32*i+11]=i%3==0 ? 256 : 512;
            list[32*i+15]=256;
        end
        repeat(4) @(negedge clk);
        rst=0;
        for(i=0;i<32;i=i+1) begin store(0,8,i); store(0,12,i); end
        draw(0,0);
        store(1,4,(1<<13)|(120<<3)|2);
        draw(3,1<<16);
        drain();
        store(1,4,(1<<14)|(1<<13)|(120<<3)|3);
        drain();
        draw(0,2<<16);
        for(i=0;i<7680;i=i+1) begin
            store(0,8,i);
            @(negedge clk);
            if(dut.pins_rdata!==(i<2 ? 2 : 3)) $fatal(1,"owner %d %h",i,dut.pins_rdata);
        end
        if(reads!=180 || writes!=3840 || overlap<1000) $fatal(1,"counters");
        $display("PASS 9 descriptors, 2 tile transfers, 7680 visibility IDs and %d overlap cycles",overlap);
        $finish;
    end
    initial begin repeat(170000) @(posedge clk); $fatal(1,"pipeline timeout"); end
endmodule
