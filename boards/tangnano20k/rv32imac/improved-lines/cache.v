// 64 KiB, two ways, 2048 sets, 16-byte lines. The CPU holds a request
// through the registered fabric response. ROM accesses bypass allocation.
module cache(input clk,rst,enable,req,wr,input [22:0] addr,
 input [31:0] wdata,input [3:0] mask,input ready,done,input [127:0] mem,
 output issue,ack,output [31:0] data);
reg [136:0] bank0[0:2047], bank1[0:2047];
reg [136:0] a,b;
reg [11:0] clear;
reg lookup,waiting,victim;
wire init=!clear[11];
wire [10:0] index=init?clear[10:0]:addr[14:4];
wire [7:0] tag=addr[22:15];
wire hit0=a[136:128]=={1'b1,tag};
wire hit1=b[136:128]=={1'b1,tag};
wire hit=hit0||hit1;
wire use1=a[136]&&(!b[136]||victim);
wire check=req&&!init&&lookup;
wire readhit=check&&enable&&!wr&&hit;
// Only the bridge may accept a new transaction. A miss after a posted
// store therefore cannot fetch stale SDRAM data, even after eviction.
assign issue=check&&!waiting&&ready&&!readhit;
wire store=issue&&wr;
wire fill=done&&waiting&&enable;
assign ack=readhit||store||(done&&waiting);
wire [127:0] line=hit0?a[127:0]:b[127:0];
wire [127:0] result=readhit?line:mem;
assign data=result[addr[3:2]*32+:32];
wire [127:0] updated;
genvar i;
generate for(i=0;i<16;i=i+1) begin: bytes
 assign updated[i*8+:8]=(addr[3:2]==i/4 && mask[i%4]) ?
     wdata[(i%4)*8+:8] : line[i*8+:8];
end endgenerate
// No write allocation. Invalidate any matching line on a bypass write.
wire [136:0] entry={!init&&enable,tag,store?updated:mem};
always @(posedge clk) begin
 if(rst) begin clear<=0;lookup<=0;waiting<=0;victim<=0;end
 else begin
  if(init)clear<=clear+1;
  lookup<=req&&!init&&!ack;
  if(done)waiting<=0;
  else if(issue&&!wr)waiting<=1;
  if(fill)victim<=!victim;
 end
 if(init||(fill&&!use1)||(store&&hit0))bank0[index]<=entry;
 else a<=bank0[index];
 if(init||(fill&&use1)||(store&&hit1))bank1[index]<=entry;
 else b<=bank1[index];
end
endmodule
