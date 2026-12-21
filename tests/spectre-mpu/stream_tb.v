// Compare all six planes after tile translation. Model variable delays
// and use an independent slot computation to detect bin collisions.
module stream_tb;
    reg clk=0,rst=1,wr=0;
    always #1 clk=!clk;
    reg [31:0] addr=0,data;
    wire [31:0] result,va,word;
    wire req,send,fault;
    wire [15:0] slot;
    reg [31:0] vertices[0:4220];
    reg [31:0] records[0:450559];
    reg [5:0] col=0;
    integer cycles=0,writes=0;
    wire accept=req && cycles%5==0;
    wire done=send && col==36;
    triangle_stream dut(clk,rst,1'b1,wr,addr,data,4'hf,result,fault,
        req,va,accept,vertices[va[15:2]],send,slot,word,done,col[4:0],1'b1);
    integer v,j,k,t,n,total,base,fd,got,want,mask,offset;
    integer sine[0:7];
    always @(posedge clk) begin
        cycles<=cycles+1;
        if(cycles>5000000) $fatal(1,"timeout");
        if(send) begin
            if(col>=1 && col<=20) records[(slot-offset)*20+col-1]<=word;
            if(done) writes<=writes+1;
            col<=done ? 0 : col+1;
        end
    end
    task store(input integer a,input integer d);
        begin
            addr=a; data=d; wr=1;
            @(posedge clk);
            if(fault) $fatal(1,"fault");
            @(negedge clk);
            wr=0; addr=0; @(negedge clk);
        end
    endtask
    task read_expected;
        begin
            if($fscanf(fd,"%h",want)!=1) $fatal(1,"golden file");
        end
    endtask
    initial begin
        $readmemh("vertices.hex",vertices);
        fd=$fopen("expected.hex","r");
        sine[0]=0;sine[1]=181;sine[2]=256;sine[3]=181;
        sine[4]=0;sine[5]=-181;sine[6]=-256;sine[7]=-181;
        repeat(4) @(negedge clk);
        rst=0;
        for(v=0;v<8;v=v+1) begin
            offset=(v&1) ? 26624 : 4096;
            store(4,(sine[v]<<16)|(sine[(v+2)%8]&65535));
            store(0,((v&1)<<16)|1407);
            while(result[0]) @(negedge clk);
            if(result[1]) $fatal(1,"overflow");
            read_expected;
            if(dut.draws!==want) $fatal(1,"view %d draws %d expected %d",v,dut.draws,want);
            total=0; base=0;
            for(t=0;t<80;t=t+1) begin
                read_expected; n=want;
                addr=1024+(v&1)*512+t*4; @(negedge clk);
                if(result!==n)
                    $fatal(1,"view %d tile %d bin %h expected %d at %d",v,t,result,n,offset+base);
                for(j=0;j<n;j=j+1) for(k=0;k<20;k=k+1) begin
                    read_expected;
                    mask=k==0 ? 31 : k==1 ? -1 : k<11 ? 8388607 : k<14 ? 65535 : 8191;
                    got=records[(base+j)*20+k]&mask;
                    if(got!==want) $fatal(1,"v%d tile%d j%d k%d got %h expected %h",v,t,j,k,got,want);
                end
                base=base+((t>=24 && t<40) ? 384 : 256);
                total=total+n;
            end
            if(dut.commands!==total || dut.elapsed!==dut.overlap) $fatal(1,"counters");
            $display("PASS view %d: %d commands %d rejected %d clocks",v,total,dut.rejected,dut.elapsed);
            if($test$plusargs("quick")) $finish;
        end
        store(0,5101);
        if(result[1:0]!==2) $fatal(1,"unsafe size accepted");
        $finish;
    end
endmodule
