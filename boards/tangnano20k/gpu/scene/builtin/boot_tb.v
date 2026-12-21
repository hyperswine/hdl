// Use the synthesized ROM, fast RAM, improved CPU and prefetch fabric.
// Supply bytes at the device interface. Check failure recovery before
// accepting the full OP-V probe, including a stalled SDRAM read.
module boot_tb;
    reg clk=0,rst=1;
    always #1 clk=!clk;
    system dut(.clk(clk),.rst(rst));
    reg [7:0] payload [0:152];
    reg [8*39-1:0] invalid="QU0000f00100000000U00000002000000001234";
    reg [8*18-1:0] answer="SCENE ROM\nBAD\nBAD\n";
    integer tx=0,rx=0,stores=0,delay=0;
    wire [7:0] byte_in=rx<39 ? invalid[311-rx*8-:8] : payload[rx-39];
    wire [31:0] uart=dut.io_addr[3:0]==4 ? 3 : {24'd0,byte_in};
    wire ready=delay==4;
    initial begin
        $readmemh("upload.hex",payload);
`ifdef SPECTRE_MPU
        // The UART stub must not issue a break or a spurious interrupt.
        force dut.\break =0;
        force dut.line_uart=0;
`endif
        force dut.uart_fault=0;
        force dut.uart_rdata=uart;
        force dut.ram_done=ready;
        force dut.ram_data=32'habcdef01;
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
        delay<=dut.ram_req && !ready ? delay+1 : 0;
        if(ready) begin
            if(!dut.ram_req || dut.bus_addr!==32'h80000000+4*stores ||
               dut.bus_write!==(stores!=0)) $fatal(1,"memory transaction");
            if(stores!=0 && (dut.bus_mask!==15 || dut.vx!==48'h000d00070007 ||
               dut.bus_wdata!==(stores==1 ? 32'habcdef01 : stores==2 ? 21 : stores==3 ? 10 : -7)))
                $fatal(1,"store %h vector %h",dut.bus_wdata,dut.vx);
            stores<=stores+1;
            if(stores==4) begin
                $display("PASS Builtin ROM, length and CRC rejection, UART recovery, prefetch, OP-V and SDRAM stalls");
                $finish;
            end
        end
    end
endmodule
