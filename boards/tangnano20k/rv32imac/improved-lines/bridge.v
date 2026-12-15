// Single outstanding bundled-data toggle handshake. Source payloads stay
// registered and stable through two synchronizer stages and an extra edge.
module split_memory(input clk,rst,mclk,mrst,ram_req,bus_write,
 input [31:0] bus_addr,bus_wdata,dq_in,input [3:0] bus_mask,
 output ready,output reg ram_done,output reg [127:0] ram_data,
 output dq_drive,output [31:0] dq_out,output [3:0] O_sdram_dqm,
 output [10:0] O_sdram_addr,output [1:0] O_sdram_ba,
 output O_sdram_ras_n,O_sdram_cas_n,O_sdram_wen_n);
reg req,ack,active,busy;
(* async_reg="true",keep=1 *) reg [1:0] rq,ak;
reg [68:0] payload,local_bus;
reg [127:0] reply;
// The request register doubles as a one-entry posted write buffer.
assign ready=!busy && !ram_done;
wire done;
wire [127:0] data;
always @(posedge clk) begin
 if(rst) begin req<=0;ak<=0;ram_done<=0;end
 else begin
  ak<={ak[0],ack};
  ram_done<=0;
  if(ram_req && ready) begin
   payload<={bus_addr,bus_wdata,bus_mask,bus_write};
   req<=!req;
  end
  if(busy && req==ak[1]) begin ram_data<=reply;ram_done<=!payload[0];end
 end
end
always @(posedge clk)
 if(rst) busy<=0;
 else if(busy) busy<=req!=ak[1];
 else busy<=ram_req&&!ram_done;
always @(posedge mclk) begin
 if(mrst) begin rq<=0;ack<=0;active<=0;end
 else begin
  rq<={rq[0],req};
  if(!active && rq[1]!=ack) begin local_bus<=payload;active<=1;end
  if(done) begin active<=0;ack<=rq[1];reply<=data;end
 end
end
sdram ram(mclk,mrst,active,local_bus[68:37],local_bus[0],local_bus[36:5],
 local_bus[4:1],dq_in,done,data[31:0],data[63:32],data[95:64],data[127:96],dq_drive,dq_out,O_sdram_dqm,O_sdram_addr,
 O_sdram_ba,O_sdram_ras_n,O_sdram_cas_n,O_sdram_wen_n);
endmodule
