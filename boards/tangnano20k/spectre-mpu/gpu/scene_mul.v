module scene_mul(input clk,input signed [17:0] a,b,output reg signed [35:0] p);
    wire signed [35:0] product;
    always @(posedge clk) p<=product;
    MULT18X18 m(.A(a),.B(b),.DOUT(product),.ASIGN(1'b1),.BSIGN(1'b1),
        .ASEL(1'b0),.BSEL(1'b0),.CLK(1'b0),.CE(1'b0),.RESET(1'b0),
        .SIA(18'b0),.SIB(18'b0));
endmodule
