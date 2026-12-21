// Signed / unsigned combinational Gowin multiplier mode used in setup.fpr.
module MULT18X18(input [17:0] A,B,SIA,SIB,
    input ASIGN,BSIGN,ASEL,BSEL,CE,CLK,RESET,output [35:0] DOUT);
    wire signed [18:0] a={ASIGN && A[17],A}, b={BSIGN && B[17],B};
    assign DOUT=a*b;
endmodule

module setup_tb;
    reg clk=0,rst=1,wr=0;
    always #1 clk=!clk;
    reg [31:0] data,addr;
    wire [31:0] result;
    wire fault;
    setup dut(clk,rst,data,1'b1,wr,4'hf,addr,result,fault);
    task put(input integer slot,input integer value);
        begin
            addr=slot*4; data=value; wr=1;
            @(negedge clk);
            if(fault) $fatal(1,"setup store");
            wr=0;
        end
    endtask
    integer trial,i,j,k;
    integer dx,dy,edge_value,f;
    integer expected[0:8];
    reg [23:0] attrs;
    initial begin
        repeat(3) @(negedge clk);
        rst=0;
        for(trial=0;trial<200;trial=trial+1) begin
            for(k=0;k<9;k=k+1) expected[k]=0;
            for(i=0;i<3;i=i+1) begin
                dx=($random & 4095)-2048;
                dy=($random & 4095)-2048;
                edge_value=($random & 8388607)-4194304;
                attrs=$random;
                put(i,(dx & 4095) | (dy<<12));
                put(i+3,edge_value);
                put(i+6,attrs);
                for(j=0;j<3;j=j+1) begin
                    f=attrs[8*j+:8];
                    if(j!=0 && f>=128) f=f-256;
                    expected[3*j]=expected[3*j]+dx*f;
                    expected[3*j+1]=expected[3*j+1]+dy*f;
                    expected[3*j+2]=expected[3*j+2]+edge_value*f;
                end
            end
            repeat(3) @(negedge clk);
            for(k=0;k<9;k=k+1) begin
                addr=k*4;
                @(negedge clk);
                if(fault || result!==expected[k])
                    $fatal(1,"product %d expected %h got %h",k,expected[k],result);
            end
        end
        $display("PASS 1800 DSP dot products");
        $finish;
    end
endmodule
