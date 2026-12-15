// Run against the emitted controller. This models command order and data,
// not electrical setup/hold. Clocks have the 84:48 ratio.
module test;
reg clk=0,mclk=0,rst=1,req=0,wr=0,enable=1;
always #4 clk=!clk;
always #7 mclk=!mclk;
reg [31:0] addr,wdata,dq;
reg [3:0] mask;
wire ready,done,issue,ack,drive,ras,cas,we;
wire [127:0] line;
wire [31:0] rdata,out;
wire [10:0] pin;
wire [1:0] bank;
wire [3:0] dqm;
cache c(clk,rst,enable,req,wr,addr[22:0],wdata,mask,ready,done,line,issue,ack,rdata);
split_memory b(clk,rst,mclk,rst,issue,wr,addr,wdata,dq,mask,ready,done,line,drive,out,dqm,pin,bank,ras,cas,we);
reg [31:0] mem[0:32767], model[0:32767];
integer row,base,beat=-1,j,reads=0,writes=0,expected=0;
always @(negedge mclk) if(!rst) begin
 dq='x;
 if(beat>=0) begin
  if(beat>=2)dq=mem[base+beat-2];
  beat=(beat==5)?-1:beat+1;
 end
 case({ras,cas,we})
  0: if(pin!==546)$fatal(1,"bad mode");
  3: row=pin;
  4: begin
   writes=writes+1;
   if(!drive)$fatal(1,"undriven write");
   for(j=0;j<4;j=j+1)if(!dqm[j])mem[row*256+pin[7:0]][8*j+:8]=out[8*j+:8];
  end
  5: begin
   if(pin[1:0]!=0 || beat!=-1)$fatal(1,"invalid burst");
   reads=reads+1; base=row*256+pin[7:0];beat=1;
  end
 endcase
end
task automatic access(input integer wordno,input [3:0] lanes,input [31:0] value);
 integer k;
 begin
 @(negedge clk);addr=wordno*4;req=1;wr=|lanes;mask=lanes;wdata=value;
 @(posedge clk);while(!ack)@(posedge clk);
 if(wr)begin
  expected=expected+1;
  for(k=0;k<4;k=k+1)if(lanes[k])model[wordno][8*k+:8]=value[8*k+:8];
 end else if(rdata!==model[wordno])$fatal(1,"word %d got %h expected %h",wordno,rdata,model[wordno]);
 @(negedge clk);req=0;
 end
endtask
integer i,x;
initial begin
 for(i=0;i<32768;i=i+1)begin mem[i]=$random;model[i]=mem[i];end
 #100 rst=0;
 access(3,0,0);access(0,0,0);access(2,0,0);access(1,0,0);
 if(reads!=1)$fatal(1,"missing spatial hits");
 access(2,5,32'hcafef00d);access(2,0,0);
 if(ready||reads!=1)$fatal(1,"expected hit before write drain");
 access(8192,15,123);access(8192,0,0);access(16384,0,0);access(2,0,0);
 for(i=0;i<4000;i=i+1)begin
  x=$urandom_range(3)*8192+$urandom_range(127);
  access(x,$urandom_range(1)?$urandom_range(15):0,$random);
  if(i%5==0)access(x,0,0);
 end
 wait(ready);enable=0;
 access(1,15,1234);access(1,0,0);enable=1;access(1,0,0);
 if(writes!=expected)$fatal(1,"store count");
 for(i=0;i<32768;i=i+1)if(mem[i]!==model[i])$fatal(1,"drain mismatch");
 $display("PASS %d bursts %d writes",reads,writes);$finish;
end
initial #10000000 $fatal(1,"timeout");
endmodule
