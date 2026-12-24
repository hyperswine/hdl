// DVI video over the Nano 20K HDMI receptacle. See ../README.md for references.
// The board uses true differential pairs. Only primitive wiring runs at 243 MHz.
module video_phy(input clk_27m, output pix, output reset,
                 input [23:0] rgb, input de,hs,vs,hdmi_enabled,
                 output [3:0] hdmi_p,hdmi_n);
    wire serial,locked;
    rPLL #(.FCLKIN("27"),.IDIV_SEL(0),.FBDIV_SEL(8),.ODIV_SEL(4),
           .DEVICE("GW2AR-18C")) video_pll(
        .CLKIN(clk_27m),.CLKOUT(serial),.LOCK(locked),.CLKFB(1'b0),
        .RESET(1'b0),.RESET_P(1'b0),.IDSEL(6'd0),.FBDSEL(6'd0),.ODSEL(6'd0),
        .PSDA(4'd0),.DUTYDA(4'd0),.FDLY(4'd0));
    CLKDIV #(.DIV_MODE("5")) divide(.HCLKIN(serial),.CLKOUT(pix),
                                     .RESETN(locked),.CALIB(1'b0));
    reg [2:0] release_pipe;
    always @(posedge pix or negedge locked)
        if (!locked) release_pipe <= 3'b111;
        else release_pipe <= release_pipe >> 1;
    assign reset = release_pipe[0];
    wire [3:0] pin;
    // Stop only the forwarded clock, on a falling edge in vertical blank.
    // The pixel PLL and scanout keep running while the serializers are idle.
    reg clock_on;
    always @(negedge pix) clock_on <= hdmi_enabled;
    assign pin[3] = pix && clock_on;
    wire serializer_reset = reset || !clock_on;
    genvar i;
    generate for (i=0;i<3;i=i+1) begin: lanes
        wire [9:0] symbol;
        video_encode encode(pix,reset,de,i==0 ? {vs,hs} : 2'b00,rgb[i*8+:8],symbol);
        OSER10 shift(.FCLK(serial),.PCLK(pix),.RESET(serializer_reset),.Q(pin[i]),
          .D0(symbol[0]),.D1(symbol[1]),.D2(symbol[2]),.D3(symbol[3]),.D4(symbol[4]),
          .D5(symbol[5]),.D6(symbol[6]),.D7(symbol[7]),.D8(symbol[8]),.D9(symbol[9]));
    end endgenerate
    generate for (i=0;i<4;i=i+1) begin: pairs
        TLVDS_OBUF pair(.I(pin[i]),.O(hdmi_p[i]),.OB(hdmi_n[i]));
    end endgenerate
endmodule

// First minimize transitions using XOR or XNOR, then choose the polarity
// of the eight payload bits to keep running disparity bounded.
module video_encode(input pix,reset,de,input [1:0] ctrl,input [7:0] value,
                    output reg [9:0] symbol);
    function [3:0] ones(input [7:0] data);
        integer k;
        begin
            ones=0;
            for(k=0;k<8;k=k+1) ones=ones+data[k];
        end
    endfunction
    wire [3:0] n=ones(value);
    wire invert=(n>4)||((n==4)&&!value[0]);
    wire [7:0] transitions;
    assign transitions[0]=value[0];
    genvar i;
    generate for(i=1;i<8;i=i+1) begin: prefix
        assign transitions[i]=(^value[i:0]) ^ (invert && (i%2==1));
    end endgenerate
    reg [7:0] payload;
    reg use_xor,active;
    reg [1:0] control;
    reg signed [5:0] disparity;
    wire signed [5:0] diff=$signed({1'b0,ones(payload),1'b0})-6'sd8;
    wire flip=(disparity==0 || diff==0) ? !use_xor : (disparity[5]==diff[5]);
    wire [9:0] encoded={flip,use_xor,payload^{8{flip}}};
    always @(posedge pix) begin
        active<=de && !reset;
        control<=ctrl;
        payload<=transitions;
        use_xor<=!invert;
        if(reset || !active) begin
            disparity<=0;
            case(control)
                0: symbol<=10'b1101010100;
                1: symbol<=10'b0010101011;
                2: symbol<=10'b0101010100;
                3: symbol<=10'b1010101011;
            endcase
        end else begin
            symbol<=encoded;
            disparity<=disparity+(flip ? -diff : diff)+
                       (flip==use_xor ? (flip ? 6'sd2 : -6'sd2) : 6'sd0);
        end
    end
endmodule
