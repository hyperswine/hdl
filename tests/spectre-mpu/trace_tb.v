// PINS_REGISTERED: the design samples the data pins through its own register,
// on the port dq_pad.
`ifdef PINS_REGISTERED
`define DQ_PORT dq_pad
`else
`define DQ_PORT dq_in
`endif
`ifdef CAS3
`define READ_STAGE late
`else
`define READ_STAGE stage
`endif
// Intent: run any bare-metal program on the whole system and write its
// retirement trace, so two processors can be compared on the same program
// (tests/spectre-mpu/pipe-compare.sh, tools/spectre-mpu/trace_compare.py).
// mpu_tb.v does this for the probe with a chip of one word; here the SDRAM
// chip is whole, so the program can live in SDRAM and miss the cache.
//
//   rom.hex    the boot ROM, 1024 words
//   ram.hex    SDRAM words, with @index lines ($readmemh)
//   +trace=FILE            the trace (trace.vh)
//   +irq=FILE              one number a line: raise the software interrupt
//                          line once that many instructions have retired,
//                          until the interrupt is taken. Both processors
//                          then take it after the same instruction, however
//                          long an instruction takes them.
// The program ends by writing to the finisher at 0x00100000.
`timescale 1ns/1ps
module trace_tb #(parameter integer CLOCK_MHZ = 54);
    reg clk=0,rst=1;
    always #1 clk=!clk;
    wire [2:0] cmd; wire [1:0] bank; wire [10:0] ma; wire [3:0] dqm; wire [31:0] dout; wire drive;
    reg [31:0] dq=0,stage=0;
    reg [31:0] late=0;
    always @(posedge clk) late<=stage;
    // HEADLESS: the Spectre-SPU's system, which has no pixel clock.
    // LOOPBACK: the UART hears what it sends (tests/spectre-spu/uart.sh).
`ifdef LOOPBACK
    wire heard=dut.uart_tx;
`else
    wire heard=1'b1;
`endif
    system dut(.clk(clk),.rst(rst),.uart_rx(heard),.sd_dat0(1'b1),
`ifndef HEADLESS
        .clk_27m(1'b0),
`endif
        .O_sdram_ras_n(cmd[2]),.O_sdram_cas_n(cmd[1]),.O_sdram_wen_n(cmd[0]),
        .O_sdram_ba(bank),.O_sdram_addr(ma),.O_sdram_dqm(dqm),.dq_out(dout),.dq_drive(drive),.`DQ_PORT(dq));

    // The chip, as in cache_tb.v: one open row a bank, precharge with A10.
    reg [31:0] chip [0:2097151];
    reg [10:0] row [0:3]; reg [3:0] open=0; integer since [0:3];
    integer i,closed [0:3];
    wire [20:0] place={bank,row[bank],ma[7:0]};
    always @(posedge clk) begin
        for(i=0;i<4;i=i+1) begin since[i]<=since[i]+1; closed[i]<=closed[i]+1; end
        dq<=`READ_STAGE; stage<=32'hdeadbeef;
        if(!rst) case(cmd)
          3: begin
            if(open[bank]) $fatal(1,"activate on an open bank");
            if(closed[bank]<1) $fatal(1,"precharge time");
            row[bank]<=ma; open[bank]<=1; since[bank]<=0;
          end
          4: begin
            if(!open[bank] || !drive) $fatal(1,"write without a row or drive");
            for(i=0;i<4;i=i+1) if(!dqm[i]) chip[place][8*i+:8]<=dout[8*i+:8];
            if(ma[10]) begin open[bank]<=0; closed[bank]<=0; end
          end
          5: begin
            if(!open[bank] || since[bank]<0) $fatal(1,"read without a row");
            stage<=chip[place];
            if(ma[10]) begin open[bank]<=0; closed[bank]<=0; end
          end
          2: open<=0;
          1: if(open!=0) $fatal(1,"refresh with an open row");
          default: ;
        endcase
    end
`include "trace.vh"
    // A request can be followed immediately by another, but a stalled
    // one cannot change its address or become a different transaction.
    // In particular, a redirect must drain an outstanding fetch.
    reg stalled = 0;
    reg [34:0] held_request;
    reg [35:0] held_payload;
    wire [34:0] request = {dut.bus_addr, dut.bus_fetch, dut.bus_atomic, dut.bus_write};
    wire [35:0] payload = {dut.bus_mask, dut.bus_wdata};
    always @(posedge clk) begin
        if (dut.cpu_rst) stalled <= 0;
        else begin
            if (stalled && (dut.bus_valid !== 1'b1 || request !== held_request ||
                (held_request[0] && payload !== held_payload)))
                $fatal(1,"stalled request changed at %t", $time);
            stalled <= dut.bus_valid && !dut.ack;
            held_request <= request;
            held_payload <= payload;
        end
    end
    // Interrupts by retirement count.
    integer irqs=0,next_irq=-1,retirements=0,taken=0,code;
    reg [8*256-1:0] irq_name;
    reg raised=0;
    initial if($value$plusargs("irq=%s",irq_name)) begin
        irqs=$fopen(irq_name,"r");
        if(irqs==0) $fatal(1,"no interrupt file");
        code=$fscanf(irqs,"%d",next_irq);
    end
    integer clocks=0;
    always @(posedge clk) if(!dut.cpu_rst) begin
        clocks=clocks+1;
        if(dut.cpu.retire) begin
            retirements=retirements+1;
            if(retirements==next_irq) begin
                raised=1; force dut.irq_software=1'b1;
                if($fscanf(irqs,"%d",next_irq)!=1) next_irq=-1;
            end
        end
        if(raised && dut.cpu.trap_enter && dut.cpu.trap_interrupt) begin
            raised=0; release dut.irq_software; taken=taken+1;
        end
        if(dut.select_supervisor && dut.io_addr==32'h00100000 && dut.io_write) begin
            $display("PASS program ended: %0d retired in %0d clocks, %0d interrupts taken, exit %h",retirements,clocks,taken,dut.io_wdata);
            $finish;
        end
    end
    integer limit=4000000,fill;
    initial begin
        // What the program has not written is noise, as on a board: a
        // processor that fetches ahead meets it on the wrong path, and
        // must not let it show. +fill=0 makes it zero instead.
        if(!$value$plusargs("fill=%d",fill)) fill=1;
        for(i=0;i<2097152;i=i+1) chip[i]=fill ? $random : 32'h00000000;
        $readmemh("ram.hex",chip);
        for(i=0;i<4;i=i+1) begin since[i]=0; closed[i]=9; end
`ifndef HEADLESS
        force dut.pix=clk; force dut.video_reset=rst;
`endif
        @(negedge clk);
        $readmemh("rom.hex",dut.\$boot_rom ,0,1023);
        repeat(4) @(negedge clk); rst=0;
        // +uart=1: the UART always reads "ready", so a program that prints
        // does the same on a fast processor as on a slow one.
        if($test$plusargs("uart")) begin force dut.uart_rdata=32'd1; force dut.uart_fault=1'b0; end
        // +clock=1: the timer page reads the number of instructions retired
        // and raises no interrupt, so time is the same on every processor.
        if($test$plusargs("clock")) begin force dut.supervisor_rdata=dut.io_addr[2] ? 32'd0 : retirements<<6; force dut.irq_timer=1'b0; end
        code=$value$plusargs("limit=%d",limit);
        repeat(limit) @(negedge clk);
        $fatal(1,"timeout pc=%h after %0d retired",dut.pc,retirements);
    end
endmodule
