module raster_tb;
  reg clk=0,rst=1,sel=0;
  reg [31:0] addr=0,data=0;
  reg [15:0] pixels[0:16383],q;
  reg [7:0] atlas[0:8191],tex;
  wire [31:0] reply;
  wire fault,tw;
  wire [1:0] we;
  wire [13:0] fa;
  wire [12:0] ta;
  wire [15:0] pixel;
  wire [7:0] tin;
  raster dut(clk,rst,data,sel,1'b1,4'hf,addr,q,tex,reply,fault,fa,we,pixel,ta,tw,tin);
  always #1 clk=~clk;
  always @(posedge clk) begin
    q<=pixels[fa]; tex<=atlas[ta];
    if(we==3) pixels[fa]<=pixel;
    if(tw) atlas[ta]<=tin;
    if(sel && fault) $fatal(1,"invalid store");
  end
  task store(input integer offset,input integer value);
    begin
      sel=1; addr=offset; data=value;
      @(negedge clk);
      sel=0; addr=0;
      @(negedge clk);
    end
  endtask
  integer fd,out,i,j,value;
  initial begin
    fd=$fopen("trace.txt","r");
    out=$fopen("rtl.raw","wb");
    repeat(3) @(negedge clk);
    rst=0;
    for(i=0;i<8192;i=i+1) begin
      if($fscanf(fd,"%h",value)!=1) $fatal;
      store(8,i); store(12,value);
    end
    while($fscanf(fd,"%h",value)==1) begin
      store(4,value);
      for(j=0;j<18;j=j+1) begin
        if($fscanf(fd,"%h",value)!=1) $fatal;
        store(32+j*4,value);
      end
      if($fscanf(fd,"%h",value)!=1) $fatal;
      store(0,value);
      while(reply[0]) @(negedge clk);
    end
    for(i=0;i<16384;i=i+1) begin
      if(^pixels[i]===1'bx) $fatal;
      $fwrite(out,"%c",pixels[i][7:0]);
    end
    $fclose(out);
    $finish;
  end
  initial #5000000 $fatal(1,"timeout");
endmodule
