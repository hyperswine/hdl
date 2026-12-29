// PINS_REGISTERED: the design samples the data pins through its own register,
// on the port dq_pad.
`ifdef PINS_REGISTERED
`define DQ_PORT dq_pad
`else
`define DQ_PORT dq_in
`endif
// Use the synthesized ROM, fast RAM, improved CPU and prefetch fabric.
// Supply bytes at the device interface. Check failure recovery before
// accepting the full OP-V probe, including a stalled SDRAM read.
module boot_tb;
    reg clk=0,rst=1;
    always #1 clk=!clk;
    reg [31:0] dq=0;
    system dut(.clk(clk),.rst(rst),.`DQ_PORT(dq));
    // This bench removes the memory controller, which owns the pin register.
`ifdef PINS_REGISTERED
    initial force dut.dq_in=dq;
`endif
    reg [7:0] payload [0:152];
    reg [8*39-1:0] invalid="QU0000f00100000000U00000002000000001234";
    reg [8*18-1:0] answer="SCENE ROM\nBAD\nBAD\n";
    integer tx=0,rx=0,stores=0,delay=0;
    wire [7:0] byte_in=rx<39 ? invalid[311-rx*8-:8] : payload[rx-39];
    wire [31:0] uart=dut.io_addr[3:0]==4 ? 3 : {24'd0,byte_in};
    wire ready=delay==4;
    // One cache fill: accepted after four clocks, then eight words.
    reg taken=0,beat=0; reg [2:0] word=0; integer hold=0,fills=0;
    // Fast RAM starts as the bitstream leaves it, all zero, not unknown. A
    // processor that reads ahead and guesses looks at words past the end of
    // the uploaded program, and an unknown word there would make the bench's
    // fetch unit unknown, which no board's can be.
    integer place;
`ifdef CACHE_WIDE
    // 2 KiB of fast RAM in one memory of words (system.fpr, `wide`).
    initial for (place=0; place<512; place=place+1) dut.\$fast_ram [place]=0;
`else
    initial for (place=0; place<4096; place=place+1) begin
        dut.\$fast_ram_0 [place]=0; dut.\$fast_ram_1 [place]=0; dut.\$fast_ram_2 [place]=0; dut.\$fast_ram_3 [place]=0;
    end
`endif
    initial begin
        $readmemh("upload.hex",payload);
        // The UART stub must not issue a break or a spurious interrupt.
        force dut.\break =0;
        force dut.line_uart=0;
        force dut.uart_fault=0;
        force dut.uart_rdata=uart;
        force dut.ram_done=ready;
        force dut.ram_data=32'habcdef01;
        force dut.fill_ack=taken; force dut.fill_valid=beat; force dut.fill_col=word;
        repeat(4) @(negedge clk);
        rst=0;
        repeat(1200000) @(negedge clk);
        $fatal(1,"timeout pc=%h tx=%d rx=%d",dut.pc,tx,rx);
    end
    always @(posedge clk) if (!rst) begin
        if(dut.halted) $fatal(1,"trap pc=%h",dut.pc);
        if(dut.pc>=32'h20000000 && (tx!=18 || rx!=192)) $fatal(1,"unchecked jump");
        if(dut.select_uart) case(dut.io_addr[3:0])
          0: begin
            if(!dut.io_write || tx>=18 || dut.io_wdata[7:0]!==answer[143-tx*8-:8])
                $fatal(1,"tx %d at %d",dut.io_wdata,tx);
            tx<=tx+1;
          end
          4: if(dut.io_write) $fatal(1,"status write");
          8: begin
            if(dut.io_write || rx>=192) $fatal(1,"unexpected RX");
            rx<=rx+1;
          end
          default: $fatal(1,"unexpected UART register");
        endcase
        taken<=0;
        if(beat) begin word<=word+1; dq<=0; beat<=word!=7; end
        else if(dut.fill_req && !taken) begin
            if(dut.fill_addr!==32'h80000000 || fills!=0) $fatal(1,"unexpected fill %h",dut.fill_addr);
            hold<=hold+1;
            if(hold==4) begin taken<=1; fills<=1; stores<=1; end
        end
        if(taken) begin beat<=1; word<=0; dq<=32'habcdef01; end
`ifdef CACHE_KEEP
        // Stores kept in the cache: the four stores land in the line the
        // load filled and none asks for memory, so they are checked where
        // the cache takes them.
        if(dut.mem_req) $fatal(1,"a kept store asked for memory");
        if(dut.bus_valid && dut.bus_write && dut.ack && dut.bus_addr[31]) begin
            if(dut.bus_addr!==32'h80000000+4*stores || fills!=1 || dut.bus_mask!==15 || dut.vx!==48'h000d00070007 ||
               dut.bus_wdata!==(stores==1 ? 32'habcdef01 : stores==2 ? 21 : stores==3 ? 10 : -7))
                $fatal(1,"kept store %h at %h vector %h",dut.bus_wdata,dut.bus_addr,dut.vx);
            stores<=stores+1;
            if(stores==4) begin
                $display("PASS Builtin ROM, length and CRC rejection, UART recovery, prefetch, OP-V, a stalled fill and kept stores");
                $finish;
            end
        end
`endif
        delay<=dut.mem_req && !ready ? delay+1 : 0;
        if(ready) begin
            if(!dut.mem_req || dut.mem_addr!==32'h80000000+4*stores ||
               !dut.mem_write || fills!=1) $fatal(1,"memory transaction");
            if((dut.mem_mask!==15 || dut.vx!==48'h000d00070007 ||
               dut.mem_wdata!==(stores==1 ? 32'habcdef01 : stores==2 ? 21 : stores==3 ? 10 : -7)))
                $fatal(1,"store %h vector %h",dut.mem_wdata,dut.vx);
            stores<=stores+1;
            if(stores==4) begin
                $display("PASS Builtin ROM, length and CRC rejection, UART recovery, prefetch, OP-V and SDRAM stalls");
                $finish;
            end
        end
    end
endmodule
