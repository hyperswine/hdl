// Feed the actual Graphics.qa compact stream to QGS1. Check every DMA
// word against the scalar encoder, including the 1-cycle burst latency.
module qos_stream_tb;
    reg clk=0,rst=1,wr=0,rd_done=0,done=0;
    always #5 clk=~clk;
    reg [31:0] addr,data,ram;
    reg [4:0] col=0;
    wire [31:0] status,src,word;
    wire [15:0] slot;
    wire fault,fetch,emit;
    triangle_stream dut(clk,rst,wr,wr,addr,data,4'hf,status,fault,
        fetch,src,rd_done,ram,emit,slot,word,done,col,1'b0);
    reg [31:0] mem[0:6143];
    integer file,groups,i,tile,n,j,beat,draws;
    reg [31:0] expected,base;
    function [31:0] get(input integer fd);
        reg [31:0] v;
        begin
            if($fscanf(fd,"%h",v)!=1) $fatal(1,"truncated vector");
            get=v;
        end
    endfunction
    task put(input integer port,input [31:0] v);
        begin
            @(negedge clk); addr=port*4; data=v; wr=1;
            @(negedge clk); if(fault && port!=0) $fatal(1,"fault"); wr=0; addr=0;
        end
    endtask
    initial begin
        file=$fopen("qgs.txt","r");
        groups=get(file);
        repeat(3) @(negedge clk); rst=0;
        put(1,32'h80050000); put(2,32'h807a0000); put(0,65536);
        if(status!==2) $fatal(1,"source not bounded");
        put(1,32'h80796000); put(2,32'h807b0000); put(0,65536);
        if(status!==2) $fatal(1,"save not protected");
        put(2,32'h807a0000); put(512,(1535<<20)|(2<<14)); put(0,65536);
        repeat(5) @(negedge clk);
        if(status!==2) $fatal(1,"group not bounded");
        for(i=0;i<groups;i=i+1) put(512+i,get(file));
        for(i=0;i<6144;i=i+1) mem[i]=get(file);
        for(tile=0;tile<80;tile=tile+1) begin
            n=get(file); draws=0;
            base=32'h807a0000+(tile%2)*32768;
            put(2,base); put(0,(groups<<16)|tile);
            while(status[0]) begin
                if(fetch) begin
                    if(src<32'h80796000 || src>=32'h8079c000) $fatal(1,"read bounds");
                    ram=mem[(src-32'h80796000)>>2];
                    repeat(3) @(negedge clk);
                    rd_done=1; @(negedge clk); rd_done=0;
                end else if(emit) begin
                    if(slot!==base[22:7]+draws || draws>=n) $fatal(1,"write bounds");
                    for(beat=0;beat<32;beat=beat+1) begin
                        col=beat; @(negedge clk);
                        if(beat<20) begin
                            expected=get(file);
                            if(word!==expected) $fatal(1,"tile=%d draw=%d word=%d got %h expected %h",tile,draws,beat,word,expected);
                        end
                    end
                    col=0; done=1; @(negedge clk); done=0; draws=draws+1;
                end else @(negedge clk);
            end
            if(status!==n*4 || draws!=n) $fatal(1,"count tile %d",tile);
        end
        // Empty and overfull tiles. Never wrap the local depth byte or
        // issue a 256th write, even when more commands fit in the bank.
        put(0,0);
        if(status!==0) $fatal(1,"empty");
        for(i=0;i<256;i=i+1) put(512+i,1<<14);
        put(0,256<<16);
        draws=0;
        while(status[0]) begin
            if(fetch) begin
                ram=mem[(src-32'h80796000)>>2];
                rd_done=1; @(negedge clk); rd_done=0;
            end else if(emit) begin
                draws=draws+1; done=1; @(negedge clk); done=0;
            end else @(negedge clk);
        end
        if(status!==1022 || draws!=255) $fatal(1,"overflow");
        $display("QGS1: all 80 tiles match the CPU encoder, overflow bounded"); $finish;
    end
    initial #5000000 $fatal(1,"timeout");
endmodule
