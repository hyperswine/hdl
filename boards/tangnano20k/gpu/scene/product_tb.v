// Only the unsigned, combinational configuration emitted for E16 MACs.
// Check the actual shader netlist with the existing retirement test.
module MULT18X18(input [17:0] A,B,SIA,SIB,
  input ASIGN,BSIGN,ASEL,BSEL,CE,CLK,RESET,output [35:0] DOUT);
  assign DOUT = A * B;
  initial begin
    #1;
    if ({ASIGN,BSIGN,ASEL,BSEL,CE,CLK,RESET,SIA,SIB} !== 43'd0)
      $fatal(1,"unmodelled DSP configuration");
  end
endmodule
