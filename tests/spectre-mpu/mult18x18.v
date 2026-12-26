// Gowin DSP model for the MPU tests (supports combinational or OUT_REG=1).
module MULT18X18 #(parameter OUT_REG = 1'b0) (input [17:0] A,B,SIA,SIB,
    input ASIGN,BSIGN,ASEL,BSEL,CE,CLK,RESET,output [35:0] DOUT);
    wire signed [18:0] a={ASIGN && A[17],A}, b={BSIGN && B[17],B};
    wire signed [35:0] product=a*b;
    reg signed [35:0] out_q=36'sd0;
    always @(posedge CLK) begin
        if(RESET) out_q<=36'sd0;
        else if(CE) out_q<=product;
    end
    assign DOUT=OUT_REG ? out_q : product;
endmodule
