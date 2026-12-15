// Blocking 64 KiB unified two-way cache. One 32-bit word per entry.
// Each bank stores {valid,tag,data}. No write allocation on store miss.
// One outstanding request; CPU holds addr/data until ack.
module cache(input clk,rst,enable,req,wr,input [22:0] addr,input [31:0] wdata,input [3:0] mask,
             input done,input [31:0] mem,output issue,ack,output [31:0] data);
reg [40:0] bank0[0:8191],bank1[0:8191];
reg [40:0] a,b;
reg [13:0] clear;
reg lookup,miss,victim;
wire init=!clear[13];
wire [12:0] set=addr[14:2], index=init?clear[12:0]:set;
wire [7:0] tag=addr[22:15];
wire hit0=a[40:32]=={1'b1,tag};
wire hit1=b[40:32]=={1'b1,tag};
wire hit=hit0||hit1;
wire use1=a[40]&&(!b[40]||victim);
wire check=req&&enable&&!init;
wire readhit=check&&lookup&&hit&&!wr;
assign issue=req&&(!enable||wr||miss);
assign ack=done||readhit;
assign data=readhit?(hit0?a[31:0]:b[31:0]):mem;
wire fill=check&&done&&!wr;
wire store=check&&done&&wr;
wire write0=init||(fill&&!use1)||(store&&hit0);
wire write1=init||(fill&&use1)||(store&&hit1);
// Invalidate partial writes, update complete word writes.
wire [40:0] entry={(!init&&(!wr||(&mask))),tag,wr?wdata:mem};
always @(posedge clk) begin
 if(rst)begin clear<=0;lookup<=0;miss<=0;victim<=0;end
 else begin
  if(init)clear<=clear+1;
  lookup<=check&&!ack;
  if(ack)miss<=0;
  else if(check&&lookup&&!hit&&!wr)miss<=1;
  if(fill)victim<=!victim;
 end
 if(write0)bank0[index]<=entry;else a<=bank0[index];
 if(write1)bank1[index]<=entry;else b<=bank1[index];
end
endmodule
