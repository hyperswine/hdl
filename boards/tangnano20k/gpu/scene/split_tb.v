// Run the actual loader against a stalling UART model. Supply a tiny
// vector program via its hex protocol and check a remote store/load pair.
module split_tb;
    reg clk=0,cpu_clk=0,rst=1,cpu_rst=1;
    always #5 cpu_clk=!cpu_clk;
    always #10 clk=!clk;
    wire [31:0] addr,data,pc;
    wire [47:0] vx;
    wire [3:0] mask;
    wire request,wr,halted;
    integer age=0, tx=0, rx=0, stores=0;
    localparam SIZE=17+8*17; // header plus 17 hex-encoded instructions
    reg [7:0] bytes [0:SIZE-1];
    reg [79:0] banner="SCENE ROM\n";
    reg [68:0] saved;
    wire ack=request && age==5;
    wire [31:0] value=addr==32'h10000004 ? 3 :
                      addr==32'h10000008 ? bytes[rx] : 32'habcdef01;
    split_master dut(.clk(clk),.cpu_clk(cpu_clk),.rst(rst),.cpu_rst(cpu_rst),
        .ack(ack),.fault(1'b0),.rdata(value),.bus_addr(addr),.bus_wdata(data),
        .bus_mask(mask),.bus_valid(request),.bus_write(wr),.halted(halted),.pc(pc),.vx(vx));
    initial begin
        $readmemh("upload.hex",bytes);
        #42 cpu_rst=0;
        #10 rst=0;
        #2000000 $fatal(1,"timeout pc=%h tx=%d rx=%d",pc,tx,rx);
    end
    always @(posedge clk) if(!rst) begin
        if(halted) $fatal(1,"trap pc=%h",pc);
        if(age!=0 && (!request || saved!=={addr,data,mask,wr})) $fatal(1,"unstable request");
        saved<={addr,data,mask,wr};
        age<=ack ? 0 : request ? age+1 : 0;
        if(ack) case(addr)
          32'h10000000: begin
              if(!wr || tx>=10 || data[7:0]!==banner[79-tx*8-:8]) $fatal(1,"banner");
              tx<=tx+1;
          end
          32'h10000004: if(wr) $fatal(1,"status");
          32'h10000008: begin
              if(wr || tx!=10 || rx>=SIZE) $fatal(1,"unexpected RX");
              rx<=rx+1;
          end
          32'h80000000: begin
              if(stores!=0 || wr || rx!=SIZE) $fatal(1,"read");
              stores<=1;
          end
          32'h80000004: begin
              if(stores!=1 || !wr || mask!=15 || data!==32'habcdef01 || vx!==48'h000d00070007)
                  $fatal(1,"store %h vector %h",data,vx);
              stores<=2;
          end
          32'h80000008,32'h8000000c,32'h80000010: begin
              if(!wr || mask!=15 || addr[7:0]!=4*stores ||
                 data!==(stores==2 ? 21 : stores==3 ? 10 : -7))
                  $fatal(1,"arithmetic store %h: %h",addr,data);
              stores<=stores+1;
              if(stores==4) begin
                  $display("split loader, RAM, MAC, multiply/divide and stalled MMIO passed");
                  $finish;
              end
          end
          default: $fatal(1,"unexpected address %h",addr);
        endcase
    end
endmodule
