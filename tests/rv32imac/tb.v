module tb;
    reg clk=0, rst=1;
    always #5 clk=!clk;
    initial #24 rst=0;
    wire bus_valid, bus_write, halted;
    wire [31:0] bus_addr, bus_wdata, pc;
    wire [3:0] bus_mask, trap_cause;
    reg [31:0] boot [0:2047], ram [0:2097151];
    reg [2047:0] image;
    integer expected_cause=-1;
    initial begin
        if ($value$plusargs("image=%s",image)) begin
            boot[0]=32'h800002b7; // lui t0,0x80000
            boot[1]=32'h00028067; // jr t0
            $readmemh(image,ram);
        end else $readmemh("boot.hex",boot);
        if ($value$plusargs("cause=%d",expected_cause)) $display("expect trap %d",expected_cause);
    end
    integer cycle=0, k;
    wire ack=bus_valid && cycle%5==2;
    wire rom=bus_addr[31:13]==0, mem=bus_addr[31:23]==9'h100;
    wire mmio=bus_addr==32'h10000000;
    wire fault=(!rom && !mem && !mmio) || (rom && bus_write);
    wire [31:0] rdata=rom ? boot[bus_addr[12:2]] : ram[bus_addr[22:2]];
    rv32imac cpu(.*);
    always @(posedge clk) begin
        cycle<=cycle+1;
        if (ack && bus_write && mem)
            for (k=0;k<4;k=k+1)
                if (bus_mask[k]) ram[bus_addr[22:2]][8*k+:8]<=bus_wdata[8*k+:8];
        if (ack && bus_write && mmio) begin
            if (expected_cause != -1 || bus_wdata!==32'h5a) $fatal(1,"failed group %h pc=%h",bus_wdata,pc);
            $display("PASS RV32IMAC boot diagnostic in %d clocks",cycle);
            $finish;
        end
        if (halted && expected_cause>=0 && trap_cause===expected_cause[3:0]) begin
            $display("PASS expected trap %d at %h",trap_cause,pc);
            $finish;
        end
        if (halted || cycle>250000) $fatal(1,"core stopped pc=%h cause=%h cycle=%d",pc,trap_cause,cycle);
    end
endmodule
