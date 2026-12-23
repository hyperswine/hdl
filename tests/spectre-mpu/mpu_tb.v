// Run the probe through the real CPU, fabric, peripherals and GPU. Only
// replace the boot contents, HDMI PHY and external SDRAM chip.
module mpu_tb;
    reg clk=0, rst=1;
    always #1 clk=!clk;
    wire [2:0] cmd;
    wire [1:0] bank;
    wire [10:0] ma;
    wire [31:0] dout;
    reg [31:0] dq=0,stage=0,word=0;
    reg [10:0] row;
    system dut(.clk(clk),.rst(rst),.uart_rx(1'b1),.sd_dat0(1'b1),.clk_27m(1'b0),
        .O_sdram_ras_n(cmd[2]),.O_sdram_cas_n(cmd[1]),.O_sdram_wen_n(cmd[0]),
        .O_sdram_ba(bank),.O_sdram_addr(ma),.dq_out(dout),.dq_in(dq));
    integer traps=0,sleeping=0,claims=0,stores=0;
    initial begin
        force dut.pix=clk;
        force dut.video_reset=rst;
        @(negedge clk);
        $readmemh("probe.hex",dut.\$boot_rom ,0,1023);
        repeat(4) @(negedge clk);
        rst=0;
        repeat(30000) @(negedge clk);
        $fatal(1,"timeout pc=%h traps=%d",dut.pc,traps);
    end
    always @(posedge clk) if(!rst) begin
        dq<=stage;
        if(cmd==3) row<=ma;
        if(cmd==4 || cmd==5) begin
            // One word is in use. A cache fill also reads the rest of its line.
            if({bank,row,ma[7:3]}!==18'h2000 || (cmd==4 && ma[2:0]!==0)) $fatal(1,"unexpected SDRAM address");
            if(cmd==4) begin word<=dout; stores<=stores+1; end
            else stage<=ma[2:0]==0 ? word : 0;
        end
        if(dut.cpu.trap_enter) begin
            $display("trap irq=%b cause=%d pc=%h value=%h",dut.cpu.trap_interrupt,
                dut.trap_cause,dut.pc,dut.cpu.trap_value);
            traps<=traps+1;
        end
        if(dut.instruction==32'h10500073 && dut.cpu.exec && !dut.cpu.irq_wake) begin
            if(dut.bus_valid || dut.ext_retire) $fatal(1,"WFI issued a transaction");
            sleeping<=sleeping+1;
        end
        if(dut.select_irqctrl && dut.io_addr==32'h0c200004 && !dut.io_write) claims<=claims+1;
        if(dut.select_supervisor && dut.io_addr==32'h00100000 && dut.io_write) begin
            if(dut.io_wdata!==32'h5555 || traps!=10 || claims!=2 || sleeping<400 ||
               stores!=3 || word!==24) $fatal(1,"exit=%h traps=%d claims=%d sleep=%d stores=%d",
                    dut.io_wdata,traps,claims,sleeping,stores);
            $display("PASS spectre-mpu RV32IMAC, CSRs, traps, CLINT, WFI, UART PLIC and GPU");
            $finish;
        end
    end
endmodule
