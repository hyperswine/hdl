// Exercise the real scanout and PHY wiring. These primitive models check
// whether the serializers are in reset, not bit timing on the cable.
module rPLL #(parameter FCLKIN="",IDIV_SEL=0,FBDIV_SEL=0,ODIV_SEL=0,DEVICE="")
    (input CLKIN,CLKFB,RESET,RESET_P,input [5:0] IDSEL,FBDSEL,ODSEL,
     input [3:0] PSDA,DUTYDA,FDLY,output CLKOUT,LOCK);
    assign CLKOUT=CLKIN;
    assign LOCK=1'b1;
endmodule
module CLKDIV #(parameter DIV_MODE="")(input HCLKIN,RESETN,CALIB,output CLKOUT);
    assign CLKOUT=HCLKIN;
endmodule
module OSER10(input FCLK,PCLK,RESET,D0,D1,D2,D3,D4,D5,D6,D7,D8,D9,output Q);
    assign Q=RESET ? 1'b0 : PCLK;
endmodule
module TLVDS_OBUF(input I,output O,OB);
    assign O=I;
    assign OB=!I;
endmodule

module hdmi_tb;
    reg clk=0,pixel=0,rst=1,wr=0;
    always #3 clk=!clk;
    always #5 pixel=!pixel;
    reg [31:0] addr=0,data=0;
    wire [31:0] result;
    wire fault,enabled,pix,reset,de,hs,vs,busy;
    wire [23:0] rgb;
    wire [3:0] p,n;
    video_phy phy(pixel,pix,reset,rgb,de,hs,vs,enabled,p,n);
    wide_scanout dut(.clk(clk),.rst(rst),.pix(pix),.video_reset(reset),
        .select_sound(1'b1),.io_write(wr),.io_addr(addr),.io_wdata(data),
        .sound_rdata(result),.sound_fault(fault),.hdmi_enabled(enabled),
        .de(de),.hs(hs),.vs(vs),.rgb(rgb),.tile_req(busy),
        .scanning(1'b0),.line_ack(1'b0),.line_valid(1'b0),.tile_done(1'b0));

    task write(input integer offset,value);
        begin
            @(negedge clk); addr=offset; data=value; wr=1;
            #1; if(fault!==0) $fatal(1,"unexpected write fault");
            @(negedge clk); wr=0;
        end
    endtask
    task blank;
        begin
            // Skip the visible rows, then cross the real vertical boundary.
            @(negedge pix); dut.x=1310; dut.y=599;
            repeat(7) @(negedge pix);
        end
    endtask
    task check_output(input on);
        begin
            repeat(6) begin
                @(posedge pix); #1;
                if(p!=={4{on}} || n!==~p) $fatal(1,"wrong output state");
                @(negedge pix); #1;
                if(p!==0 || n!==15) $fatal(1,"clock or data stuck high");
            end
        end
    endtask
    initial begin
        // Model the low period before PLL lock.
        force phy.locked=0;
        repeat(4) @(negedge pix);
        release phy.locked;
        repeat(6) @(negedge pix); rst=0;
        if(result[5:0]!==32) $fatal(1,"capability or default page");
        check_output(1);
        addr=20; #1; if(!fault) $fatal(1,"invalid address");
        addr=8; wr=1; #1; if(!fault) $fatal(1,"write to counters");
        wr=0;
        write(0,2);
        write(16,0);
        check_output(1);
        if(result!==2) $fatal(1,"request changed pins mid-frame");
        blank;
        check_output(0);
        if(result!==0) $fatal(1,"off acknowledgement");
        write(0,3);
        write(4,0);
        write(16,0);
        blank;
        check_output(0);
        addr=0; #1;
        if(!busy || result[4:1]!==4'b1110 || result[31:16]!==2)
            $fatal(1,"headless flip, scan count or tile transfer");
        wr=1; #1; if(!fault) $fatal(1,"page write accepted while busy");
        wr=0;
        write(16,1);
        check_output(0);
        blank;
        check_output(1);
        if(result!==3 || !busy) $fatal(1,"resume or transfer ownership");
        $display("PASS HDMI default, blanking, headless flip, busy tile and resume");
        $finish;
    end
    initial #5000 $fatal(1,"timeout");
endmodule
