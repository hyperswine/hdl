// Clock ratio 54:25.2. Supply four synchronous GPU read ports and compare
// every emitted pixel with the source using direct coordinate arithmetic.
module video_tb;
    reg clk=0, pix=0, rst=1, request=0;
    always #7 clk=!clk;
    always #15 pix=!pix;
    wire [13:0] point;
    wire de,hs,vs,fault;
    reg [7:0] image [0:16383];
    reg [23:0] palette [0:255];
    reg [7:0] a,b,c,d;
    always @(posedge clk) begin
        a<=image[point]; b<=image[point+1]; c<=image[point+2]; d<=image[point+3];
        if (dut.copying && de) $fatal(1,"active copy");
    end
    wire [23:0] rgb;
    wire [31:0] status;
    reg [31:0] addr=0;
    scanout dut(clk,rst,pix,rst,request,request,addr,status,fault,14'd0,point,
                {8'hfe,a},{8'hfd,b},{8'hfc,c},{8'hfb,d},rgb,de,hs,vs);

    integer x,y,frame,i;
    reg [23:0] expected;
    reg [31:0] signature=0;
    initial begin
        $readmemh("palette.hex",palette);
        for (i=0;i<16384;i=i+1) image[i]=i^(i>>6);
        #100 rst=0;
        @(negedge clk); request=1;
        @(negedge clk); request=0;
        if (status[0]!==1 || fault!==0) $fatal(1,"present");
        wait(de);
        @(negedge pix);
        for(frame=0;frame<2;frame=frame+1)
            for(y=0;y<525;y=y+1)
                for(x=0;x<800;x=x+1) begin
                    if(de!==(x<640 && y<480) || hs!==!(x>=656 && x<752) ||
                        vs!==!(y>=490 && y<492)) $fatal(1,"timing %d %d",x,y);
                    if(de) begin
                        expected=24'h111d32;
                        if(frame && x>=128 && x<512 && y>=48 && y<432)
                            expected=palette[image[((y-48)/3)*128+(x-128)/3]];
                        if(rgb!==expected) $fatal(1,"RGB %d %d %h expected %h",x,y,rgb,expected);
                        if(frame) signature={signature[26:0],signature[31:27]}+expected;
                    end
                    @(negedge pix);
                end
        if(status!==32'h00020002) $fatal(1,"status %h",status);
        addr=4; #1;
        if(status!==signature) $fatal(1,"signature");
        $display("PASS two frames, timing, RGB and register readback %h",signature);
        $finish;
    end
    initial #26000000 $fatal(1,"video timeout");
endmodule

module encode_tb;
    reg pix=0,reset=1,de=0;
    reg [7:0] data=0;
    reg [1:0] ctrl=0;
    wire [9:0] symbol;
    video_encode dut(pix,reset,de,ctrl,data,symbol);
    always #1 pix=!pix;
    reg [9:0] blank [0:3];
    reg [7:0] decoded,payload;
    integer i,j,balance=0;
    initial begin
        blank[0]=10'b1101010100; blank[1]=10'b0010101011;
        blank[2]=10'b0101010100; blank[3]=10'b1010101011;
        repeat(3) @(negedge pix);
        reset=0;
        for(i=0;i<4;i=i+1) begin
            ctrl=i;
            repeat(2) @(negedge pix);
            if(symbol!==blank[i]) $fatal(1,"control %d",i);
        end
        de=1;
        for(i=0;i<=512;i=i+1) begin
            data=i;
            @(negedge pix);
            if(i!=0) begin
                payload=symbol[7:0]^{8{symbol[9]}};
                decoded[0]=payload[0];
                for(j=1;j<8;j=j+1)
                    decoded[j]=payload[j]^payload[j-1]^(!symbol[8]);
                if(decoded!==((i-1)&255)) $fatal(1,"TMDS round trip");
                for(j=0;j<10;j=j+1) balance=balance+(symbol[j]?1:-1);
                if(balance>8 || balance< -8 || balance!=$signed(dut.disparity))
                    $fatal(1,"disparity %d",balance);
            end
        end
        de=0;
        repeat(2) @(negedge pix);
        if(dut.disparity!==0) $fatal(1,"blanking");
        $display("PASS control symbols, all 256 bytes and running disparity");
        $finish;
    end
endmodule
