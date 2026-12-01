// Functional SDR command/data model with CAS 2. This checks board wiring and
// protocol sequencing; it does not model analog delays or retention.
`timescale 1ns/1ps
module sdram_pll #(parameter FBDIV_SEL=8, ODIV_SEL=32)(input clk_27m, output clk_core,clk_sdram,pll_lock);
    assign clk_core=clk_27m;
    reg shifted=0; always @(clk_27m) shifted <= #23 clk_27m; assign clk_sdram=shifted;
    reg locked=0;
    initial #500 locked=1;
    assign pll_lock=locked;
endmodule
module system_tb;
    reg clk_27m=0;
    always #18.5185 clk_27m=!clk_27m;
    wire [5:0] led;
    wire uart_tx,O_sdram_clk,O_sdram_cke,O_sdram_cs_n,O_sdram_cas_n,O_sdram_ras_n,O_sdram_wen_n;
    wire [3:0] O_sdram_dqm;
    wire [10:0] O_sdram_addr;
    wire [1:0] O_sdram_ba;
    wire [31:0] IO_sdram_dq;
    top dut(.*);
    reg [31:0] ram[0:2097151];
    reg [10:0] rowbank[0:3];
    reg [20:0] read1, read2;
    reg valid1=0,valid2=0,driving=0;
    reg [31:0] readbus;
    assign IO_sdram_dq=driving ? readbus : 32'bz;
    wire [20:0] address={O_sdram_ba,rowbank[O_sdram_ba],O_sdram_addr[7:0]};
    integer i;
    always @(posedge O_sdram_clk) begin
        valid1<=0; valid2<=valid1; driving<=valid2;
        read2<=read1; readbus<=ram[read2];
        if (!O_sdram_cs_n && O_sdram_cke)
            case ({O_sdram_ras_n,O_sdram_cas_n,O_sdram_wen_n})
            3'b011: rowbank[O_sdram_ba]<=O_sdram_addr;
            3'b101: begin read1<=address; valid1<=1; end
            3'b100: for(i=0;i<4;i=i+1) if(!O_sdram_dqm[i]) ram[address][i*8+:8]<=IO_sdram_dq[i*8+:8];
            endcase
    end
    initial begin
        wait(dut.status!=0 || dut.halted);
        if(dut.status!==8'h5a) $fatal(1,"board top failed pc=%h status=%h cause=%h",dut.pc,dut.status,dut.trap_cause);
        $display("PASS board boot over SDR command pins"); $finish;
    end
    initial #2000000 $fatal(1,"board top hung pc=%h",dut.pc);
endmodule
