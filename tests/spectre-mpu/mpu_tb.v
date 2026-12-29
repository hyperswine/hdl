// The probe stores three times to one SDRAM word, the last time 24. With
// stores kept in the cache (CACHE_KEEP) none of them reaches the chip here:
// nothing pushes the line out. The program's own checks still read 24 back.
// When only stores that find their line are kept (CACHE_KEEP_HIT), the
// first of the three finds none and goes to the chip; the read after it
// brings the line in and the other two stay.
`ifdef CACHE_KEEP_HIT
`define STORES_SEEN stores!=1
`elsif CACHE_KEEP
`define STORES_SEEN stores!=0
`else
`define STORES_SEEN stores!=3 || word!==24
`endif
// PINS_REGISTERED: the design samples the data pins through its own register,
// on the port dq_pad.
`ifdef PINS_REGISTERED
`define DQ_PORT dq_pad
`else
`define DQ_PORT dq_in
`endif
// Run the probe through the real CPU, fabric, peripherals and GPU. Only
// replace the boot contents, HDMI PHY and external SDRAM chip.
// The chip answers a READ after the CAS latency: `stage` then `dq` is
// latency 2. Building with CAS3 adds one more clock through `late`.
`ifdef CAS3
`define READ_STAGE late
`else
`define READ_STAGE stage
`endif
module mpu_tb;
    reg clk=0, rst=1;
    always #1 clk=!clk;
    wire [2:0] cmd;
    wire [1:0] bank;
    wire [10:0] ma;
    wire [31:0] dout;
    reg [31:0] dq=0,stage=0,word=0;
    reg [31:0] late=0;
    always @(posedge clk) late<=stage;
    reg [10:0] row;
    system dut(.clk(clk),.rst(rst),.uart_rx(1'b1),.sd_dat0(1'b1),.clk_27m(1'b0),
        .O_sdram_ras_n(cmd[2]),.O_sdram_cas_n(cmd[1]),.O_sdram_wen_n(cmd[0]),
        .O_sdram_ba(bank),.O_sdram_addr(ma),.dq_out(dout),.`DQ_PORT(dq));
    integer traps=0,sleeping=0,claims=0,stores=0;
`ifdef PERF
    // The bench's own tallies of what the core's counters count
    // (components/improved-rv32imac/perf.fpr), kept from signals outside
    // the counter module.
    integer fetching=0,fetch_fills=0,data_fills=0,fills=0,accesses=0,branches=0,jumps=0,indirect=0,waiting=0;
    reg filling=0;
    always @(posedge clk) if(!dut.cpu_rst) begin
        if(dut.bus_fetch) fetching<=fetching+1;
        if(dut.cpu.retire) case(dut.instruction[6:0])
            7'h63: branches<=branches+1;
            7'h6f: jumps<=jumps+1;
            7'h67: indirect<=indirect+1;
            default: ;
        endcase
        if(dut.fill_req) waiting<=waiting+1;
        filling<=dut.fill_req;
        if(dut.fill_req && !filling) begin
            fills<=fills+1;
        end
        if(dut.perf_miss) begin
            if(dut.bus_fetch) fetch_fills<=fetch_fills+1; else data_fills<=data_fills+1;
        end
    end
`endif
`include "trace.vh"
    reg was_valid=0;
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
        dq<=`READ_STAGE;
        if(cmd==3) row<=ma;
        if(cmd==4 || cmd==5) begin
            // One word is in use. A cache fill also reads the rest of its line.
            if({bank,row,ma[7:3]}!==18'h2000 || (cmd==4 && ma[2:0]!==0)) $fatal(1,"unexpected SDRAM address");
            if(cmd==4) begin word<=dout; stores<=stores+1; end
            else stage<=ma[2:0]==0 ? word : 0;
        end
        was_valid<=dut.bus_valid;
        if(dut.cpu.trap_enter) begin
            $display("trap irq=%b cause=%d pc=%h value=%h",dut.cpu.trap_interrupt,
                dut.trap_cause,dut.pc,dut.cpu.trap_value);
            traps<=traps+1;
        end
        if(dut.instruction==32'h10500073 && dut.cpu.exec && !dut.cpu.irq_wake) begin
            // Asleep, the processor starts nothing. A core that fetches
            // ahead may still be waiting for a fetch it began before.
            if((dut.bus_valid && (!was_valid || !dut.bus_fetch)) || dut.ext_retire) $fatal(1,"WFI issued a transaction");
            sleeping<=sleeping+1;
        end
        if(dut.select_irqctrl && dut.io_addr==32'h0c200004 && !dut.io_write) claims<=claims+1;
        if(dut.select_supervisor && dut.io_addr==32'h00100000 && dut.io_write) begin
            if(dut.io_wdata!==32'h5555 || traps!=10 || claims!=2 || sleeping<400 ||
               `STORES_SEEN) $fatal(1,"exit=%h traps=%d claims=%d sleep=%d stores=%d",
                    dut.io_wdata,traps,claims,sleeping,stores);
`ifdef PERF
            // This is the clock of the exit store: the counters hold what
            // happened before it, the tallies one clock less of this access.
            // In the core that fetches ahead, counter 3 is clocks with
            // nothing to run and counter 9 the times its fetch unit was
            // emptied: at least once a trap.
`ifdef PIPE
            if(dut.cpu.hpm3==0 || dut.cpu.hpm3>=fetching+sleeping+3000 || dut.cpu.hpm9<traps ||
               dut.cpu.hpm6!==fetch_fills || dut.cpu.hpm7!==data_fills ||
`else
            if(dut.cpu.hpm3!==fetching || dut.cpu.hpm9==0 || dut.cpu.hpm6!==fetch_fills || dut.cpu.hpm7!==data_fills ||
`endif
               dut.cpu.hpm6+dut.cpu.hpm7!==fills || fills==0 || dut.cpu.hpm10!==sleeping ||
               dut.cpu.hpm8<stores || dut.cpu.hpm4<2*dut.cpu.hpm8 || dut.cpu.hpm5<3 ||
               dut.cpu.hpm11!==branches || dut.cpu.hpm13!==jumps || dut.cpu.hpm14!==indirect ||
               dut.cpu.hpm12>dut.cpu.hpm11 || dut.cpu.hpm12==0 ||
               dut.cpu.hpm15+dut.cpu.hpm16!==waiting || waiting==0 ||
               dut.cpu.hpm18==0 || dut.cpu.hpm18>dut.cpu.hpm8 || dut.cpu.hpm17<dut.cpu.hpm18 || dut.cpu.hpm17>dut.cpu.hpm4)
                $fatal(1,"counters: fetch %0d/%0d fills %0d+%0d/%0d sleep %0d/%0d split %0d access %0d data %0d long %0d",
                    dut.cpu.hpm3,fetching,dut.cpu.hpm6,dut.cpu.hpm7,fills,dut.cpu.hpm10,sleeping,
                    dut.cpu.hpm9,dut.cpu.hpm8,dut.cpu.hpm4,dut.cpu.hpm5);
            $display("PASS kinds: %0d branches (%0d taken), %0d direct and %0d indirect jumps",
                dut.cpu.hpm11,dut.cpu.hpm12,dut.cpu.hpm13,dut.cpu.hpm14);
            $display("PASS waits: %0d+%0d clocks for SDRAM to accept a fill; %0d writing accesses in %0d clocks",
                dut.cpu.hpm15,dut.cpu.hpm16,dut.cpu.hpm18,dut.cpu.hpm17);
            $display("PASS counters: fetch %0d clocks, %0d+%0d fills, %0d accesses in %0d clocks, %0d long, %0d asleep",
                dut.cpu.hpm3,dut.cpu.hpm6,dut.cpu.hpm7,dut.cpu.hpm8,dut.cpu.hpm4,dut.cpu.hpm5,dut.cpu.hpm10);
`endif
            $display("PASS spectre-mpu RV32IMAC, CSRs, traps, CLINT, WFI, UART PLIC and GPU");
            $finish;
        end
    end
endmodule
