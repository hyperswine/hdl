// Combinational Gowin DSP model for the MPU tests.
module MULT18X18(input [17:0] A,B,SIA,SIB,
    input ASIGN,BSIGN,ASEL,BSEL,CE,CLK,RESET,output [35:0] DOUT);
    wire signed [18:0] a={ASIGN && A[17],A}, b={BSIGN && B[17],B};
    assign DOUT=a*b;
endmodule
