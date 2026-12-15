module fabric(input [31:0] pc,input clk,rst,radio_miso,radio_busy,radio_dio1,uart_rx,bus_valid,bus_write,input [3:0] bus_mask,input [31:0] bus_addr,bus_wdata,input ready,ram_done,input [127:0] ram_data,input [31:0] boot_data,input halted,input [3:0] trap_cause, output ack,ram_req,fault,output [31:0] rdata,output radio_sck,radio_mosi,radio_nss,radio_nrst,radio_rf_sw,output [7:0] code,output [5:0] led,output uart_tx);
assign {radio_sck,radio_mosi,radio_nss,radio_nrst,radio_rf_sw}=5'b00100;
assign led=63;
assign code=0;
wire ram=bus_addr[31:23]==256,rom=bus_addr[31:15]==0,io=bus_addr[31:4]==28'h1000000;
reg local_ack;
always @(posedge clk) local_ack<=!rst && bus_valid && !ram && (!io || ready) && !local_ack;
wire [31:0] cached;
wire cache_ack;
reg response;
reg [31:0] captured;
always @(posedge clk) begin
 response<=!rst && cache_ack;
 if(cache_ack) captured<=cached;
end
cache unified(clk,rst,pc[31],bus_valid&&ram&&!response,bus_write,bus_addr[22:0],bus_wdata,bus_mask,ready,ram_done,ram_data,ram_req,cache_ack,cached);
assign ack=ram?response:local_ack;
assign fault=!(rom||ram||io)||(rom&&bus_write);
reg [9:0] shift;
reg [3:0] nt,nr;
reg [9:0] ct,cr;
reg [7:0] rx;
reg valid;
reg [1:0] sync;
assign uart_tx=shift[0];
assign rdata=ram?captured:rom?boot_data:bus_addr[3:2]==1?{30'd0,valid,nt==0}:{24'd0,rx};
always @(posedge clk) begin
 if(rst) begin sync<=3;nt<=0;nr<=0;shift<=1023;valid<=0;end
 else begin
 sync<={sync[0],uart_rx};
 if(nt==0) begin
 if(bus_valid&&local_ack&&bus_write&&io&&bus_addr[3:2]==0) begin shift<={1'b1,bus_wdata[7:0],1'b0};ct<=546;nt<=10;end
 end else if(ct==0) begin ct<=546;nt<=nt-1;shift<={1'b1,shift[9:1]};end else ct<=ct-1;
 if(bus_valid&&local_ack&&!bus_write&&io&&bus_addr[3:2]==2)valid<=0;
 if(nr==0) begin if(!sync[1]) begin nr<=10;cr<=273;end end
 else if(cr==0) begin cr<=546;nr<=nr-1;
 if(nr<=9&&nr>=2)rx<={sync[1],rx[7:1]};
 if(nr==1)valid<=sync[1];
 end else cr<=cr-1;
 end
end
endmodule
